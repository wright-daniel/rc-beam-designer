"""
piles.py

Bored cast-in-place piles with a cap under every column, for soil that is too
weak near the surface. IS 2911 (Part 1/Sec 2):2010 and IS 456:2000.

One diameter and one length are used for the whole building, as a piling rig
would do it. What changes from column to column is the number of piles (3 to
12) and the thickness of the cap.

What one pile carries
- With a soil report: the safe load the report gives for that size.
- Without one, from the soil at the surface, taken to be no better further
  down (soil()):
  clay, Annex B-2: Q = 9 cu Ap + alpha cu As. cu is taken as 0.35 of the safe
  bearing capacity. Because that is a guess, alpha is the lower of Fig. 2 and
  the older, more careful values 0.7, 0.5, 0.4 and 0.3 (IS 2911:1979);
  sand, Annex B-1: Q = Ap (0.5 g D Ng + pd Nq) + K pd tan(phi) As. The earth
  pressure stops growing 15 diameters down, water stands at the surface unless
  given, and Nq is Prandtl's, below the values in the code's figure for piles.
  The safe load is Q / 2.5 (Cl. 6.8.2), and Q / 3 of the skin alone in pull
  (Cl. 6.3.2). The load on the concrete stays within 0.25 fck (Cl. 7.3.5).
- A group in clay can also sink as one block: checked with the same alpha on its
  sides.
- With the layers of a borehole (borehole.py): every layer with its own strength.
- No increase for earthquakes, on the safe side. Loads from the soil report for
  pull and for a sideways push are used in place of the ones here.

Sideways push: the pile is a long bar in springy soil with its head held by
the cap (Reese and Matlock; beam on springs). Clay, a constant spring:
M = 0.707 H R and y = 0.707 H R^3 / EI; sand, a spring that grows with depth:
M = 0.93 H T and y = 0.93 H T^3 / EI. R and T as in Annex C, with half the
spring because the piles stand close together. The earth in front of the cap is
not counted.

Not worked out: how much the building settles, and soil that sinks by itself
and hangs on the piles (new fill). The app says so.

design() gives the piles of the whole building, the cheapest size with which
every column passes and no two caps touch, or the one that comes nearest.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import borehole
import column_section
import earthquake as quake
import foundations
from code_limits import _check
from cuts import cut, weigh
from column_design_rc import breakdown, verdict
from database import get_development_length
from footing_pad import CONCRETE_COST, CONCRETE_UNIT, MIN_SPACING, SOIL_UNIT, STEEL_COST, _cases, _transfer
from footing_shared import _bars, _closer

DIAMETERS = (450, 500, 600, 750)  # mm, those with a CPWD rate
NEAR_ROCK = 1.5  # m
LENGTHS = (6, 8, 10, 12, 15, 18, 21, 24, 27, 30)  # m below the cap
APART = 3.0  # middle to middle, in diameters (Cl. 6.6.2)
EDGE = 150  # mm of cap past the outer piles (Cl. 6.12)
CAP_COVER, PILE_COVER = 60, 50
THIN, THICK, STEP = 500, 1500, 50
SLENDER = 60  # longest pile, in diameters
SAFETY, SAFETY_PULL = 2.5, 3.0
MOVE = 5.0  # mm sideways at the ground
BARS = (12, 16, 20, 25)
BORING = {450: 620.0, 500: 680.0, 600: 2180.0, 750: 2880.0}  # rupees per m for the hole alone: CPWD 2023 (DAR 20.2) without the concrete, with 15%
WATER = 9.81
AIM = 2.5
LEAST = 25  # N/mm2 (Cl. 7.3.3)

SAND = {"looseSand": 28.0, "sand": 32.0, "gravel": 34.0}
SPRING = {"looseSand": 200.0, "sand": 1400.0, "gravel": 3000.0}  # kN/m3 per m, IS 2911 Table 3, low ends under water; gravel is not in the table

_R2 = math.sqrt(2)
_ROW = lambda n: [k - (n - 1) / 2 for k in range(n)]  # noqa: E731
LAYOUTS: list[tuple[str, tuple[tuple[float, float], ...]]] = [
    ("3 in a triangle", ((-0.5, -1 / (2 * math.sqrt(3))), (0.5, -1 / (2 * math.sqrt(3))), (0.0, 1 / math.sqrt(3)))),
    ("4 in a square", tuple((x, y) for x in _ROW(2) for y in _ROW(2))),
    ("5, one in the middle", (*((x * _R2, y * _R2) for x in _ROW(2) for y in _ROW(2)), (0.0, 0.0))),
    *((f"{a} × {b}", tuple((x, y) for x in _ROW(a) for y in _ROW(b))) for a, b in ((3, 2), (2, 3), (4, 2), (2, 4), (3, 3), (5, 2), (2, 5), (4, 3), (3, 4))),
]

GROUPS = [
    ("Load on the piles", ("load", "pull", "block", "stress")),
    ("Sideways push", ("sideways", "pileBending", "long")),
    ("Bending of the cap", ("bendingX", "bendingY", "topBars")),
    ("Shear and punching", ("shear", "punching", "punchingPile")),
    ("Bars", ("spacingMin", "anchorage", "transferBearing", "transferLength")),
    ("Durability", ("concreteGrade",)),
]


# ---- The soil and one pile ----

def soil(kind: str | None, sbc: float, water: float | None) -> dict[str, Any]:
    """Strength of the ground along the pile, from what is known at the surface."""
    if kind in SAND:
        return {"type": "sand", "phi": SAND[kind], "spring": SPRING[kind], "water": water or 0.0}
    cu = 0.35 * sbc
    return {"type": "clay", "cu": cu, "alpha": min(borehole.alpha(cu), 0.7 if cu < 25 else 0.5 if cu < 50 else 0.4 if cu < 100 else 0.3)}


def lengths(s: dict[str, Any], dia: float, top: float, asked: float | None) -> list[float]:
    """Lengths to try, m. With a borehole also the longest it allows: down to the top of rock, or three widths above its end."""
    if asked:
        return [asked]
    if s["type"] != "layers":
        return list(LENGTHS)
    ends = [next((r["top"] for r in known if r["kind"] == "rock"), known[-1]["bottom"] - borehole.BELOW * dia / 1000) for known in s["bores"]]
    deepest = math.floor(10 * (min(ends) - top) + 1e-6) / 10
    rock = any(known[-1]["kind"] == "rock" and known[-1]["top"] == min(ends) for known in s["bores"])
    # A pile that ends just above rock is worth taking down to it, where it hardly sinks.
    return [n for n in LENGTHS if n < deepest - (NEAR_ROCK if rock else 0)] + ([deepest] if deepest >= 4 else []) or [LENGTHS[0]]


def volume(dia: float, length: float) -> float:
    """m3 of concrete in one pile."""
    return math.pi / 4 * (dia / 1000) ** 2 * length


def _sand_pressure(s, z: float, D: float) -> float:
    """Pressure of the earth above, z m below the ground, kN/m2; it stops growing 15 diameters down."""
    z = min(z, 15 * D)
    dry = min(z, s["water"])
    return SOIL_UNIT * dry + (SOIL_UNIT - WATER) * (z - dry)


def capacity(s: dict[str, Any], dia: float, length: float, top: float) -> dict[str, float]:
    """Safe loads of one pile in kN, down and up. dia mm; length and top (depth of the cap's underside) m."""
    D = dia / 1000
    tip, side = math.pi / 4 * D * D, math.pi * D
    if s["type"] == "layers":
        _, got = borehole.weakest(s["bores"], s["water"], D, top, length)
        weight = (CONCRETE_UNIT - WATER) * tip * length
        return {"skin": got["skin"], "end": got["end"], "safe": got["safe"], "pull": s.get("pull") or min(borehole.one_pile(known, s["water"], D, top, length)["skin"] for known in s["bores"]) / SAFETY_PULL + weight, "weight": weight}
    if s["type"] == "clay":
        skin, end = s["alpha"] * s["cu"] * side * length, 9 * s["cu"] * tip
    else:
        phi = math.radians(s["phi"])
        nq = math.exp(math.pi * math.tan(phi)) * math.tan(math.pi / 4 + phi / 2) ** 2
        ny = 2 * (nq + 1) * math.tan(phi)
        n = 40
        k = 1.0 if s["phi"] >= 30 else 0.8
        skin = sum(k * _sand_pressure(s, top + (j + 0.5) * length / n, D) * math.tan(phi) * side * length / n for j in range(n))
        end = tip * (0.5 * (SOIL_UNIT - WATER) * D * ny + _sand_pressure(s, top + length, D) * nq)
    weight = (CONCRETE_UNIT - WATER) * tip * length
    return {"skin": skin, "end": end, "safe": (skin + end) / SAFETY, "pull": s.get("pull") or skin / SAFETY_PULL + weight, "weight": weight}


def hoped(s: dict[str, Any], one: dict[str, float], dia: float, fck: float) -> dict[str, float]:
    """With "aim" in the soil: what a pile is sized for when firmer ground further down has yet to be proven, up to AIM times the load known now."""
    return {**one, "safe": min(AIM * one["safe"], 0.2 * fck * math.pi / 4 * dia ** 2 / 1000)} if s.get("aim") else one


def mass(s, area: float, around: float, top: float, length: float) -> float | None:
    """Safe load in kN of a group that sinks as one block of clay with this area (m2) and edge (m). None where it does not stand on clay."""
    if s.get("aim"):
        return None
    if s["type"] == "layers":
        return min((m for known in s["bores"] if (m := borehole.mass(known, s["water"], area, around, top, length)) is not None), default=None)
    return s["cu"] * (9 * area + s["alpha"] * around * length) / SAFETY if s["type"] == "clay" else None


def sideways(s, dia: float, length: float, fck: float) -> dict[str, float]:
    """Per kN of push on one pile: bending in kN.m and movement in mm. least: length in m for it to act as a long pile."""
    s = s.get("near") or s
    D = dia / 1000
    ei = 5000 * math.sqrt(fck) * 1000 * math.pi / 64 * D ** 4
    if s["type"] == "clay":
        spring = 0.5 * 180 * 2 * s["cu"] / 1.5 * 0.3  # K B: k1 = 180 qu (Table 4), K = k1 / 1.5 x 0.3 / B
        r = (ei / spring) ** 0.25
        return {"m": r / _R2, "y": 1000 * r ** 3 / (_R2 * ei), "least": 3.5 * r}
    t = (ei / (0.5 * s["spring"])) ** 0.2
    return {"m": 0.93 * t, "y": 1000 * 0.93 * t ** 3 / ei, "least": 4 * t}


@lru_cache(maxsize=512)
def _pile_bars(dia: int, fck: float, fy: float) -> tuple[dict[str, Any], ...]:
    """Sets of bars for the pile, the lightest first, each with its strength curve."""
    gross = math.pi / 4 * dia ** 2
    out = []
    for bar in BARS[:3] + (25,):
        for n in range(6, 17):
            area = n * math.pi / 4 * bar ** 2
            ring = dia - 2 * (PILE_COVER + 8) - bar
            if area < 0.004 * gross or area > 0.04 * gross or math.pi * ring / n - bar < 80:
                continue
            layers = tuple(sorted((round(dia / 2 - ring / 2 * math.cos(2 * math.pi * (k + 0.5) / n), 1), math.pi / 4 * bar ** 2) for k in range(n)))
            out.append({"n": n, "dia": bar, "area": area, "curve": column_section.interaction("circ", dia, dia, list(layers), fck, fy)})
    return tuple(sorted(out, key=lambda x: x["area"]))


# ---- One cap ----

def _reactions(at, p, mx, my) -> list[float]:
    n, xx, yy = len(at), sum(x * x for x, _ in at), sum(y * y for _, y in at)
    return [p / n + mx * x / xx + my * y / yy for x, y in at]


def _spread(cases, at, thick, extra=0.0) -> list[dict[str, Any]]:
    """The load on every pile in every case, with the moments both ways round."""
    out = []
    for c in {(quake.way_of(c["name"]), *(v for k, v in c.items() if k != "name")): c for c in cases}.values():
        mx, my = abs(c["mx"]) + abs(c["hx"]) * thick, abs(c["my"]) + abs(c["hy"]) * thick
        for a, b in {(1, 1), (1, -1), (-1, 1), (-1, -1)}:
            out.append({"name": c["name"], "p": c["p"], "mx": mx, "my": my, "r": _reactions(at, c["p"] + extra, a * mx, b * my), "push": math.hypot(c["hx"], c["hy"]) / len(at)})
    return out


def _reaching(x: float, at: float, dp: float) -> float:
    """Share of a pile that counts for the shear at a section `at` from the column's middle, Cl. 34.2.4.2."""
    return min(max((x - at) / dp + 0.5, 0.0), 1.0)


def cap(col: dict[str, Any], layout: tuple[tuple[float, float], ...], dia: int) -> dict[str, Any]:
    """The thinnest cap that passes for this column. Does not depend on the soil."""
    at = [(x * APART * dia / 1000, y * APART * dia / 1000) for x, y in layout]
    lip = dia / 2 + EDGE
    L, B = (50 * math.ceil((max(p[k] for p in at) - min(p[k] for p in at)) * 20 + 2 * lip / 50 - 1e-9) for k in (0, 1))
    mid = [(max(p[k] for p in at) + min(p[k] for p in at)) / 2 for k in (0, 1)]
    deepest = min(THICK, STEP * math.floor(col["depth"] * 1000 / STEP + 1e-9))
    failed = None
    for D in range(THIN, max(deepest, THIN) + 1, STEP):
        for bar in BARS:
            r = _cap(col, at, mid, L, B, D, bar, dia)
            if r["verdict"] == "SAFE":
                return r
            bad = sum(c["status"] == "UNSAFE" for c in r["checks"].values())
            if failed is None or bad <= failed[0]:
                failed = (bad, r)
            if any(r["checks"][k]["status"] == "UNSAFE" for k in ("punching", "punchingPile", "transferLength")):
                break  # other bars do not help
    return failed[1]


def _cap(col, at, mid, L, B, D, bar, dia) -> dict[str, Any]:
    i, half, dp = {**col, "cover": CAP_COVER}, [v / 2000 for v in col["sides"]], dia / 1000
    thick = D / 1000
    loads = _spread(col["strength"], at, thick)
    d = D - max(CAP_COVER, 75 + 10) - 1.5 * bar  # the bars lie on the pile heads, which reach 75 mm into the cap
    sets, c = {}, {}
    need_top, shear = 0.0, (0.0, 1.0, "")
    for k, name, wide in ((0, "x", B), (1, "y", L)):
        mu = top = vu = 0.0
        for case in loads:
            for side in (1, -1):
                beyond = [(r, side * p[k]) for r, p in zip(case["r"], at)]
                m = sum(r * max(x - half[k], 0.0) for r, x in beyond)
                mu, top = max(mu, m), max(top, -m)
                vu = max(vu, abs(sum(r * _reaching(x, half[k] + d / 1000, dp) for r, x in beyond)))
        w = wide / 1000
        tau = vu / w / d
        s = _closer(_bars(mu / w, d, D, bar, i), tau, i)
        sets[name] = s
        need_top = max(need_top, top / w)
        if tau / s["tauC"] >= shear[0] / shear[1]:
            shear = (tau, s["tauC"], name)
    upper = _bars(need_top, d, D, 12, i, 0.5)
    grip = get_development_length(col["fck"], col["fy"], bar)
    # Punching round the column, less the piles inside the zone, and with the moment.
    zone = [v + d for v in col["sides"]]
    around = 2 * sum(zone)
    area = around * d
    # Cl. 31.6.2.2 and 31.6.3.3: the share of a moment that goes in by shear, over the section around the column.
    turn = [(1 - 1 / (1 + 2 / 3 * math.sqrt(a / o))) * (a / 2) / (d * a ** 3 / 6 + a * d ** 3 / 6 + d * o * a ** 2 / 2) for a, o in (zone, zone[::-1])]
    allowed = 0.25 * math.sqrt(col["fck"])
    punch, corner = (0.0, ""), (0.0, "")
    ring = math.pi * (dia + d)
    # A corner pile can also break out to the two edges.
    ring = min(ring, math.pi * (dia + d) / 4 + 2 * (dia / 2 + EDGE))
    for case in loads:
        out = sum(r * max(_reaching(abs(x), zone[0] / 2000, dp), _reaching(abs(y), zone[1] / 2000, dp)) for r, (x, y) in zip(case["r"], at))
        tau = max(out, 0.0) * 1000 / area + 1e6 * (turn[0] * case["mx"] + turn[1] * case["my"])
        punch = max(punch, (tau, case["name"]))
        corner = max(corner, (max(map(abs, case["r"])) * 1000 / (ring * d), case["name"]))
    t = _transfer(i, [{"p": x["p"], "mx": x["mx"], "my": x["my"]} for x in col["strength"]], L, B, col["sides"][1], col["sides"][0], D, d)
    thicker = "Make the cap thicker."
    for name, way in (("x", "across"), ("y", "down")):
        s = sets[name]
        c["bending" + name.upper()] = _check(f"Bending {way} the plan at the column face (Cl. 34.2.3)", "Bending", s["mu"], s["muR"], not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN·m/m", "≥", s["notation"], thicker)
    c["topBars"] = _check("Bending where piles pull in an earthquake, top bars", "Top bars", upper["mu"], upper["muR"], not upper["tooThin"] and upper["muR"] >= upper["mu"] * (1 - 1e-9), "kN·m/m", "≥", upper["notation"], thicker)
    c["shear"] = _check("One-way shear, without stirrups (Cl. 34.2.4.2)", "Shear", shear[1], shear[0], shear[0] <= shear[1], "N/mm²", "≤", None, thicker)
    c["punching"] = _check("Punching around the column (Cl. 31.6.3)", "Punching", allowed, punch[0], punch[0] <= allowed, "N/mm²", "≤", f"Worst case: {punch[1]}.", thicker)
    c["punchingPile"] = _check("Punching around a corner pile (Cl. 31.6.3)", "Punching at a pile", allowed, corner[0], corner[0] <= allowed, "N/mm²", "≤", f"Worst case: {corner[1]}.", thicker)
    tight = min(sets["x"]["spacing"], sets["y"]["spacing"], upper["spacing"])
    c["spacingMin"] = _check("Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, tight, tight >= MIN_SPACING, "mm", "≥", None, thicker)
    run = min(L - col["sides"][0], B - col["sides"][1]) / 2 - 1000 * max(abs(mid[0]), abs(mid[1])) - CAP_COVER + 4 * bar + max(D - 2 * CAP_COVER - 100, 0)
    c["anchorage"] = _check("Bars grip past the column face (Cl. 34.2.4.3)", "Anchorage", grip, run, run >= grip, "mm", "≥", "The ends are bent up to the top of the cap.", "Use thinner bars or a larger cap.")
    full = t["bearing"] + 0.67 * col["fy"] * (t["have"] + t["extra"] * math.pi / 4 * col["colBarDia"] ** 2) / 1000
    c["transferBearing"] = _check("Column loads pass into the cap (Cl. 34.4)", "Load transfer", t["pu"], full, full >= t["pu"], "kN", "≥", f"Add {t['extra']} dowels of {col['colBarDia']} mm beside the column bars." if t["extra"] else "Concrete bearing plus the column bars.")
    c["transferLength"] = _check("Column bars grip in the cap (Cl. 26.2, 34.4)", "Column bar length", t["ldCompression"], d, d >= t["ldCompression"], "mm", "≥", None, thicker)
    c["concreteGrade"] = _check("Concrete grade for piles (IS 2911 Cl. 7.3.3)", "Concrete grade", LEAST, col["fck"], col["fck"] >= LEAST, "N/mm²", "≥", None, "Use M25 concrete or stronger.")
    # Bars bent up at both ends, and a mesh at the top.
    up = 2 * (D - 2 * CAP_COVER) / 1000
    l, b = L / 1000, B / 1000
    bent = [cut(f"Bottom bars {way} the plan", "Bent up at both ends", bar, over * 1000 / max(s["spacing"], 10), long + up) for way, s, over, long in (("across", sets["x"], b, l), ("down", sets["y"], l, b))]
    bent += [cut("Top bars", "Straight", 12, over * 1000 / max(upper["spacing"], 10), long) for over, long in ((b, l), (l, b))]
    steel = weigh(bent)
    r = {"L": L, "B": B, "D": D, "at": at, "mid": mid, "sets": sets, "upper": upper, "checks": c, "kg": steel, "cuts": bent, "cost": l * b * thick * CONCRETE_COST + sum(steel.values()) * STEEL_COST}
    r["verdict"] = verdict(breakdown(c, GROUPS), "pile cap")[0]
    return r


# ---- The piles under one cap ----

def _weight(col, L, B, D) -> float:
    """The cap and the earth on it, kN."""
    return L * B / 1e6 * (CONCRETE_UNIT * D / 1000 + SOIL_UNIT * max(col["depth"] - D / 1000, 0.0))


def under(col, g, s, one, dia, length) -> dict[str, Any]:
    """The checks of the piles under a cap g. one: what a pile carries."""
    w = _weight(col, g["L"], g["B"], g["D"])
    thick = g["D"] / 1000
    x, y = (max(p[k] for p in g["at"]) - min(p[k] for p in g["at"]) + dia / 1000 for k in (0, 1))
    held = mass(s, x * y, 2 * (x + y), col["depth"], length)
    held = held and (held, {way: {**x, "need": x["need"] + w} for way, x in quake.by_way(col["soil"], lambda x: x["p"]).items()})
    return bear(col, s, one, dia, length, _spread(col["soil"], g["at"], thick, w), _spread(col["strength"], g["at"], thick), w / len(g["at"]), len(g["at"]), held, "cap")


def bear(col, s, one, dia, length, calm, hard, w, n, held, name) -> dict[str, Any]:
    """
    The checks of n piles under one cap or slab. calm and hard: the load "r" of every pile and the push on each, in the cases
    for the soil (with the weight w of the cap on each) and the factored ones (without it). held: (safe, by_way()) kN as one block of clay.
    """
    high, low = max(calm, key=lambda x: max(x["r"])), min(calm, key=lambda x: min(x["r"]))
    c: dict[str, dict[str, Any]] = {}
    most, least = max(high["r"]), min(low["r"])
    c["load"] = _check("Load on the pile that carries most (IS 2911 Cl. 6.8)", "Load on a pile", one["safe"], most, most <= one["safe"] * (1 + 1e-9), "kN", "≤", f"Worst case: {high['name']}. Includes the {name} and the earth on it.", "Use longer, thicker or more piles.")
    if least < 0:
        c["pull"] = _check("Pull on the pile that is lifted (IS 2911 Cl. 6.3.2)", "Pull on a pile", one["pull"], -least, -least <= one["pull"], "kN", "≤", f"Worst case: {low['name']}.", "Use longer or more piles.")
    if held:
        block = max(x["need"] for x in held[1].values())
        c["block"] = _check("The group sinking as one block of clay (IS 2911 Cl. 6.7)", "Group of piles", held[0], block, block <= held[0], "kN", "≤", None, "Use longer piles.")
    stress = most * 1000 / (math.pi / 4 * dia ** 2)
    c["stress"] = _check("Squeeze in the pile's concrete (IS 2911 Cl. 7.3.5)", "Pile concrete", 0.25 * col["fck"], stress, stress <= 0.25 * col["fck"], "N/mm²", "≤", None, "Use thicker or more piles.")
    lean = sideways(s, dia, length, col["fck"])
    push = max(x["push"] for x in calm)
    c["sideways"] = _check("Sideways push on a pile (soil report)", "Sideways push", s["push"], push, push <= s["push"], "kN", "≤", None, "Use thicker or more piles.") if s.get("push") else _check("Sideways movement at the ground (IS 2911 Annex C)", "Sideways movement", MOVE, push * lean["y"], push * lean["y"] <= MOVE, "mm", "≤", f"{push:.0f} kN on each pile.", "Use thicker or more piles.")
    c["long"] = _check("Long enough to be held by the soil (IS 2911 Annex C)", "Pile length", lean["least"], length, length >= lean["least"], "m", "≥", None, "Use longer piles.")
    # Strength of the pile with its load and the bending from the push.
    asks = []
    for x in hard:
        m = x["push"] * lean["m"]
        asks += [(max(x["r"]) + 1.5 * w, m, x["name"]), (min(x["r"]) + 0.9 * w, m, x["name"])]
    asks = sorted({(round(p, 1), round(m, 1), name) for p, m, name in asks})
    chosen = worst = None
    for bars in _pile_bars(dia, col["fck"], col["fy"]):
        rows = [((column_section.moment_at(bars["curve"], p) or 0.0), m, name) for p, m, name in asks]
        weak = min(rows, key=lambda r: r[0] - r[1] if not r[1] else r[0] / r[1])
        chosen, worst = bars, weak
        if all(cap_ >= m and (cap_ > 0 or not m) for cap_, m, _ in rows):
            break
    c["pileBending"] = _check("Bending of the pile with its load (IS 456 Cl. 39.6)", "Pile bending", worst[1], worst[0], worst[0] >= worst[1], "kN·m", "≥", f"Worst case: {worst[2]}.", "Use thicker or more piles.")
    curve = lambda p: column_section.moment_at(chosen["curve"], p) or 0.0  # noqa: E731
    bend = lambda x: max((m / cap_ if cap_ > 0 else 9.0 if m else 0.0) for p in (max(x["r"]) + 1.5 * w, min(x["r"]) + 0.9 * w) for m, cap_ in ((x["push"] * lean["m"], curve(p)),))  # noqa: E731
    asked = [quake.ask("Load on a pile", "kN", "what a pile may carry", one["safe"], quake.by_way(calm, lambda x: max(x["r"]))),
             quake.ask("Pull on a pile", "kN", "what a pile can hold down", one["pull"], quake.by_way(calm, lambda x: max(-min(x["r"]), 0.0))),
             quake.ask("Sideways push on a pile", "kN", "what a pile may take", s.get("push") or MOVE / lean["y"], quake.by_way(calm, lambda x: x["push"])),
             quake.ask("Bending of a pile", "", "the strength", 1.0, quake.by_way(hard, bend))]
    if held:
        asked.append(quake.ask("Load on the piles and the clay between them", "kN", "what the clay may carry", *held))
    # Rings close together near the cap, where the bending is.
    near, grow = 1.5 * lean["least"] / 3.5, 0.6
    turns = near / 0.1 + max(length - near, 0) / 0.2
    d = dia / 1000
    steel = [cut("Bars of the piles", "Straight", chosen["dia"], n * chosen["n"], length + grow), cut("Rings of the piles", "Round", 8, n * turns, math.pi * (d - 2 * PILE_COVER / 1000))]
    return {"asks": asked, "checks": c, "bars": f"{chosen['n']}-{chosen['dia']} mm over the full length", "rings": f"8 mm @ 100 mm over the top {near:.1f} m, then @ 200 mm", "cuts": steel, "kg": weigh(steel), "most": most, "least": least, "push": push}


@lru_cache(maxsize=256)
def _shape(k: int, dia: int) -> tuple[int, tuple[tuple[float, float], ...], float, float]:
    """Layout k: number of piles, what a moment of 1 kN.m each way adds to the piles furthest out, and the sides of the cap in m."""
    at = [(x * APART * dia / 1000, y * APART * dia / 1000) for x, y in LAYOUTS[k][1]]
    xx, yy = sum(x * x for x, _ in at), sum(y * y for _, y in at)
    a = _outline(k, dia)
    return len(at), tuple({(round(abs(x) / xx, 9), round(abs(y) / yy, 9)) for x, y in at}), a[2] - a[0], a[3] - a[1]


def _count(col, s, one, dia, length) -> list[int]:
    """Numbers of the layouts that can carry this column, the fewest piles first."""
    lean = sideways(s, dia, length, col["fck"])
    if length < lean["least"]:
        return []
    out = []
    push = max(math.hypot(c["hx"], c["hy"]) for c in col["soil"]) * (1 if s.get("push") else lean["y"])
    for k in range(len(LAYOUTS)):
        n, far, long, wide = _shape(k, dia)
        if push > (s["push"] if s.get("push") else MOVE) * n:
            continue
        w = _weight(col, long * 1000, wide * 1000, 700)
        for c in col["soil"]:
            mx, my = abs(c["mx"]) + abs(c["hx"]) * 0.7, abs(c["my"]) + abs(c["hy"]) * 0.7
            each, more = (c["p"] + w) / n, max(mx * x + my * y for x, y in far)
            if each + more > one["safe"] or more - each > one["pull"]:
                break
        else:
            out.append(k)
    return out


def _outline(k: int, dia: int) -> tuple[float, float, float, float]:
    """The cap of layout k around its column, m."""
    at, lip = [(x * APART * dia / 1000, y * APART * dia / 1000) for x, y in LAYOUTS[k][1]], (dia / 2 + EDGE) / 1000
    mid = [(max(p[n] for p in at) + min(p[n] for p in at)) / 2 for n in (0, 1)]
    half = [0.025 * math.ceil((max(p[n] for p in at) - min(p[n] for p in at) + 2 * lip) * 20 - 1e-9) for n in (0, 1)]
    return mid[0] - half[0], mid[1] - half[1], mid[0] + half[0], mid[1] + half[1]


def _place(cols, limits, fit, dia) -> tuple[dict[str, int], int]:
    """A layout for every column, few piles but no caps that touch or cross the plot line, and how many still do."""
    rect = {(c["id"], k): tuple(v + c["at"][n % 2] for n, v in enumerate(_outline(k, dia))) for c in cols for k in fit[c["id"]]}
    past = lambda r: sum(max(0.0, limits[j] - r[j] if limits[j] is not None else 0.0, r[j + 2] - limits[j + 2] if limits[j + 2] is not None else 0.0) for j in (0, 1))  # noqa: E731
    names = list(fit)
    pick = {name: fit[name][0] for name in names}

    def tight(name, k):
        r = rect[name, k]
        return round(past(r) + sum(max(foundations.CLEAR - _gap(r, rect[n, pick[n]]), 0.0) for n in names if n != name), 4)

    for _ in range(4):
        moved = False
        for name in names:
            now = tight(name, pick[name])
            if not now:
                continue
            k = min(fit[name], key=lambda k: tight(name, k))
            if tight(name, k) < now:
                pick[name], moved = k, True
        if not moved:
            break
    return pick, sum(tight(name, pick[name]) > 0 for name in names)


def _plans(cols, ground, limits, dia, length, safe) -> list[tuple]:
    """Every width and length, by how many columns it leaves without piles that fit and then by a rough cost."""
    plans = []
    for D in (dia,) if dia else DIAMETERS:
        for n in lengths(ground, D, cols[0]["depth"], length):
            if not length and n > SLENDER * D / 1000:
                continue
            one = hoped(ground, capacity(ground, D, n, cols[0]["depth"]), D, cols[0]["fck"])
            if safe:
                one = {**one, "safe": safe, "pull": ground.get("pull") or min(one["pull"], safe / 2)}
            fit = {c["id"]: _count(c, ground, one, D, n) for c in cols}
            short = sum(not v for v in fit.values())
            fit = {k: v or [len(LAYOUTS) - 1] for k, v in fit.items()}
            pick, tight = _place(cols, limits, fit, D)
            piles = sum(len(LAYOUTS[k][1]) for k in pick.values())
            each = n * (math.pi / 4 * (D / 1000) ** 2 * (CONCRETE_COST + 60 * STEEL_COST) + BORING.get(D, BORING[750])) + (APART * D / 1000) ** 2 * 0.7 * (CONCRETE_COST + 80 * STEEL_COST)
            plans.append((short + tight, piles * each, D, n, one, fit, pick))
    plans.sort(key=lambda p: p[:4])
    return plans


def design(cols: list[dict[str, Any]], ground: dict[str, Any], limits, dia: int | None = None, length: float | None = None, safe: float | None = None, check=lambda: None, made: dict | None = None) -> dict[str, Any]:
    """
    cols: each with id, at (x, y m), size (mm), colB, colD, colFck, colBarDia, colBars, fck, fy, depth (m), and the
    cases "soil" and "strength" (p, mx, my, hx, hy). dia, length (m) and safe (kN, from a soil report) if they are given.
    made: what is finished, so that a call that check() stopped goes on from there.
    Returns {"dia", "length", "safe", "pull", "feet": {id: ...}, "bad": how many do not pass}.
    """
    made = {} if made is None else made
    if "plans" not in made:
        made["plans"] = _plans(cols, ground, limits, dia, length, safe)
    best = None
    for _, _, D, n, one, fit, pick in made["plans"][:6]:
        got = _whole(cols, ground, limits, D, n, one, fit, pick, made, check)
        if best is None or (got["bad"], got["cost"]) < (best["bad"], best["cost"]):
            best = got
        if best["bad"] == 0 and got is not best:
            break
    return best


def _foot(c, k, s, limits, dia, length, one, made, check) -> dict[str, Any]:
    """Column c on layout k, with its checks."""
    if (c["id"], k, dia) not in made:
        check()  # the cap does not depend on the length of the piles
        made[c["id"], k, dia] = cap(c, LAYOUTS[k][1], dia)
    g = made[c["id"], k, dia]
    u = under(c, g, s, one, dia, length)
    checks = {**u["checks"], **g["checks"]}
    x0, y0 = c["at"][0] + g["mid"][0], c["at"][1] + g["mid"][1]
    rect = (x0 - g["L"] / 2000, y0 - g["B"] / 2000, x0 + g["L"] / 2000, y0 + g["B"] / 2000)
    over = any((limits[j] is not None and rect[j] < limits[j] - 1e-6) or (limits[j + 2] is not None and rect[j + 2] > limits[j + 2] + 1e-6) for j in (0, 1))
    n = len(g["at"])
    return {"cap": g, "under": u, "checks": checks, "bad": sum(x["status"] == "UNSAFE" for x in checks.values()) + over, "rect": rect, "n": n, "layout": LAYOUTS[k][0],
            "piles": [[round(c["at"][0] + x, 3), round(c["at"][1] + y, 3)] for x, y in g["at"]],
            "cost": g["cost"] + n * length * (math.pi / 4 * (dia / 1000) ** 2 * CONCRETE_COST + BORING.get(dia, BORING[750])) + sum(u["kg"].values()) * STEEL_COST}


def _whole(cols, s, limits, dia, length, one, fit, pick, made, check) -> dict[str, Any]:
    feet = {c["id"]: _foot(c, pick[c["id"]], s, limits, dia, length, one, made, check) for c in cols}
    for c in cols:  # more piles where the chosen number does not pass
        name, room = c["id"], [f["rect"] for n, f in feet.items() if n != c["id"]]
        if feet[name]["bad"]:
            for k in [k for k in fit[name] if k > pick[name]][:4]:
                f = _foot(c, k, s, limits, dia, length, one, made, check)
                if f["bad"] < feet[name]["bad"] and all(_gap(f["rect"], r) >= foundations.CLEAR for r in room):
                    feet[name] = f
                if not f["bad"]:
                    break
    names = list(feet)
    touching = {names[k] for _, i, j in foundations.clashes(list(feet.values())) for k in (i, j)}
    bad = sum(bool(f["bad"]) or k in touching for k, f in feet.items())
    return {"dia": dia, "length": length, "safe": one["safe"], "pull": one["pull"], "feet": feet, "bad": bad, "cost": sum(f["cost"] for f in feet.values())}


def _gap(a, b) -> float:
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])


def cases(need: dict[str, Any], push: dict[str, float]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The load cases of a footing with the sideways push of the column. push: xDead, xLive, xEq, yDead, yLive, yEq in kN."""
    eq = need.get("earthquake") or {}
    also = {**need, "mxDead": push["xDead"], "mxLive": push["xLive"], "myDead": push["yDead"], "myLive": push["yLive"]}
    if eq:
        also["earthquake"] = {**eq, **{f"m{k}": push[f"{k}Eq"] if eq.get(f"m{k}") else None for k in "xy"}}
    out = []
    for one, two in zip(_cases(need), _cases(also)):
        out.append([{**a, "hx": b["mx"], "hy": b["my"]} for a, b in zip(one, two)])
    return out[0], out[1]
