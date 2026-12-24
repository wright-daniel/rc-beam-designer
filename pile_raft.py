"""
pile_raft.py

One slab under the whole building, standing on bored piles: for soil that is too
weak for a raft, where the columns stand so close that caps under single columns
would touch. raft.py designs the slab and piles.py the piles.

- The piles stand in rows under the slab, at least 3 diameters apart.
- The slab is taken as stiff, so the load of every pile comes from one flat
  plane through all column loads and moments (IS 2911 Part 1/Sec 2 Cl. 6.12.2).
  The moment of the sideways push over the thickness of the slab is added.
- The soil between the piles is not counted, on the safe side.
- In clay all piles can also sink as one block: the outline of the slab.
- The slab is bent, sheared and punched by the columns from above and by the
  piles from below, each where it stands.
- The piles press as evenly as a raft on soil with their safe load over the area
  would, so the same limit on the spacing of the columns holds (IS 2950 Cl. 5.1.1).

design() tries the cheapest widths, lengths and spacings of the piles and
returns the cheapest slab that passes, or the one that comes nearest.
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
import piles
import raft
from code_limits import _check
from footing_pad import CONCRETE_COST, STEEL_COST, _cover_weight

REACH = (0.5, 0.9, 1.3, 1.8)  # m past the outer column lines
WIDEST = 3.0  # m between piles
TRIES = 4  # plans worked out in full

GROUPS = [
    ("Load on the piles", ("load", "pull", "block", "stress")),
    ("Sideways push", ("sideways", "pileBending", "long")),
    ("Bending of the slab", ("bottomX", "bottomY", "topX", "topY")),
    ("Shear and punching", ("shear", "punching", "punchingPile")),
    ("Stiffness", ("water", "stiff")),
    ("Bars", ("spacingMin", "anchorage", "transferBearing", "transferLength")),
    ("Durability", ("nominalCover", "concreteGrade")),
]


def grid(shape: list[raft.Rect], apart: float, lip: float) -> list[tuple[float, float]]:
    """Places for piles in rows down the slab, no closer than `apart`, whose middles stay `lip` m inside its edge."""
    top, bottom = min(r[1] for r in shape) + lip, max(r[3] for r in shape) - lip
    rows = max(math.floor((bottom - top) / apart + 1e-9), 0)
    out = []
    for n in range(rows + 1):
        y = top + (bottom - top) * n / rows if rows else (top + bottom) / 2
        # The slab over this row: covered at both edges of the strip the piles need.
        spans = _overlap(_row(shape, y - lip), _row(shape, y + lip))
        for r in shape:  # and at every step of the outline between them
            for edge in (r[1], r[3]):
                if y - lip + 1e-6 < edge < y + lip - 1e-6:
                    spans = _overlap(spans, _overlap(_row(shape, edge - 1e-6), _row(shape, edge + 1e-6)))
        for a, z in spans:
            a, z = a + lip, z - lip
            if z < a - 1e-6:
                continue
            many = math.floor((z - a) / apart + 1e-9)
            out += [(a + (z - a) * k / many, y) for k in range(many + 1)] if many else [((a + z) / 2, y)]
    return out


def _row(shape, y: float) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, z in sorted((r[0], r[2]) for r in shape if r[1] - 1e-6 <= y <= r[3] + 1e-6):
        if out and a <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], z)
        else:
            out.append([a, z])
    return [(a, z) for a, z in out]


def _overlap(one, two) -> list[tuple[float, float]]:
    return [(max(a, p), min(z, q)) for a, z in one for p, q in two if min(z, q) > max(a, p)]


def _section(at) -> dict[str, Any] | None:
    """The piles as raft.py wants the ground: with a pile as the unit of area, its plane gives the load of each."""
    n = len(at)
    if n < 4:
        return None
    x, y = (sum(p[k] for p in at) / n for k in (0, 1))
    ix, iy, ixy = sum((p[0] - x) ** 2 for p in at), sum((p[1] - y) ** 2 for p in at), sum((p[0] - x) * (p[1] - y) for p in at)
    if ix * iy - ixy ** 2 < 1e-6:
        return None
    return {"area": n, "x": x, "y": y, "ix": ix, "iy": iy, "ixy": ixy, "piles": at}


def _loads(cols, cases, s, thick: float, more: float = 0.0) -> list[dict[str, Any]]:
    """The load of every pile in every case, the slab `thick` m, with `more` kN on each."""
    out = []
    for case in cases:
        a, bx, by = raft._plane({"p": case["p"], "mx": [case["mx"][0] + case["push"][0] * thick, *case["mx"][1:]], "my": [case["my"][0] + case["push"][1] * thick, *case["my"][1:]]}, cols, s)
        out.append({"name": case["name"], "r": [a + bx * (x - s["x"]) + by * (y - s["y"]) + more for x, y in s["piles"]], "push": math.hypot(*case["push"]) / s["area"]})
    return out


def _block(ground, i, cols, reach: float, length: float) -> float | None:
    """Safe load in kN of all piles and the clay between them as one block."""
    shape = raft.outline(i, reach - piles.EDGE / 1000)
    return piles.mass(ground, raft._section(shape)["area"], raft.around(shape), i["depth"], length)


def _plans(i, cols, ground, reach, D, length, safe) -> list[dict[str, Any]]:
    """Every length of piles D mm wide, with as few of them as carry the building."""
    out = []
    thick = 1.1  # m, about what they come to
    cover = _cover_weight(i, 1000 * thick)
    lip = D / 2000 + piles.EDGE / 1000
    grounds: dict[float, Any] = {}

    def at(apart):
        if apart not in grounds:
            grounds[apart] = raft._ground(i, cols, reach, lambda shape: _section(grid(shape, apart, lip)))
        return grounds[apart]

    least = piles.APART * D / 1000
    if not at(least):
        return []
    for n in piles.lengths(ground, D, i["depth"], length):
        if not length and n > piles.SLENDER * D / 1000:
            continue
        one = piles.hoped(ground, piles.capacity(ground, D, n, i["depth"]), D, i["fck"])
        if safe:
            one = {**one, "safe": safe, "pull": ground.get("pull") or min(one["pull"], safe / 2)}
        if one["safe"] <= 0:
            continue  # the borehole does not say what carries it
        lean = piles.sideways(ground, D, n, i["fck"])
        if not length and n < lean["least"]:
            continue
        held = _block(ground, i, cols, reach, n)
        steps = max(math.floor((WIDEST - least) / 0.15 + 1e-9), 0)
        short = 0.0
        for k in range(steps, -1, -1):
            g = at(least + 0.15 * k)
            if not g:
                continue
            s, weight = g["section"], cover * g["slab"]["area"]
            rows = _loads(cols, g["soil"], s, thick, weight / s["area"])
            short = max(max(max(x["r"]) for x in rows) / one["safe"], max(-min(x["r"]) for x in rows) / one["pull"], max(x["push"] for x in rows) * (1 / ground["push"] if ground.get("push") else lean["y"] / piles.MOVE),
                        (max(sum(c["p"]) for c in g["soil"]) + weight) / held if held else 0.0)
            if short <= 1:
                break
        else:
            g = at(least)
        rate = n * (math.pi / 4 * (D / 1000) ** 2 * (CONCRETE_COST + 60 * STEEL_COST) + piles.BORING.get(D, piles.BORING[750]))
        out.append({"short": max(short - 1, 0.0), "cost": g["section"]["area"] * rate + g["slab"]["area"] * thick * (CONCRETE_COST + 100 * STEEL_COST), "g": g, "dia": D, "length": n, "one": one, "held": held})
    return out


def _finish(i, cols, ground, plan) -> dict[str, Any]:
    """The slab over the piles of a plan, with every check."""
    g, dia, length, one = dict(plan["g"]), plan["dia"], plan["length"], plan["one"]
    s = g["section"]
    n = s["area"]
    known: dict[int, dict[str, Any]] = {}

    def more(_, r):
        D = r["D"]
        if D not in known:
            w = r["soil"]["cover"] * g["slab"]["area"]
            hard = _loads(cols, g["strength"], s, D / 1000)
            held = plan["held"] and (plan["held"], {way: {**x, "need": x["need"] + w} for way, x in quake.by_way(g["soil"], lambda c: sum(c["p"])).items()})
            known[D] = {**piles.bear(i, ground, one, dia, length, _loads(cols, g["soil"], s, D / 1000, w / n), hard, w / n, n, held, "slab"), "hard": max((max(map(abs, x["r"])), x["name"]) for x in hard)}
        d = D - max(i["cover"], 85) - 1.5 * r["barDia"]  # the bars lie on the pile heads
        # An outer pile can also break out to one edge, or to two at a corner.
        ring = min(math.pi * (dia + d), math.pi * (dia + d) / 4 + 2 * (dia / 2 + piles.EDGE))
        tau, allowed = known[D]["hard"][0] * 1000 / (ring * d), 0.25 * math.sqrt(i["fck"])
        c = r["checks"]
        del c["soilPressure"], c["uplift"]
        c.update(known[D]["checks"])
        c["punchingPile"] = _check("Punching around an outer pile (Cl. 31.6.3)", "Punching at a pile", allowed, tau, tau <= allowed, "N/mm²", "≤", f"Worst case: {known[D]['hard'][1]}.", "Make the slab thicker.")
        c["concreteGrade"] = _check("Concrete grade for piles (IS 2911 Cl. 7.3.3)", "Concrete grade", piles.LEAST, i["fck"], i["fck"] >= piles.LEAST, "N/mm²", "≥", None, "Use M25 concrete or stronger.")
        r["under"], r["asks"] = known[D], known[D]["asks"]

    g.update(more=more, groups=GROUPS, name="slab on piles")
    even = {**i, "sbc": one["safe"] * n / g["slab"]["area"]}
    if not raft._carried(even, cols, g):
        return None
    deepest = max(raft.THIN, min(raft.THICK, raft.STEP * math.floor(i["depth"] * 1000 / raft.STEP + 1e-9)))
    best, failed = raft._thinnest(even, cols, g, deepest, None, None)
    r = best or failed
    r["cost"] += n * length * (math.pi / 4 * (dia / 1000) ** 2 * CONCRETE_COST + piles.BORING.get(dia, piles.BORING[750])) + sum(r["under"]["kg"].values()) * STEEL_COST
    return {**r, "dia": dia, "length": length, "safe": one["safe"], "piles": [[round(v, 3) for v in p] for p in s["piles"]]}


def design(inputs: dict[str, Any], ground: dict[str, Any], dia: int | None = None, length: float | None = None, safe: float | None = None, check=lambda: None, made: dict | None = None) -> dict[str, Any] | None:
    """
    inputs: as raft.design(), with the sideways push hxDead, hxLive, hxEq, hyDead, ... of every column in kN and
    its sign. ground: piles.soil(). dia, length (m) and safe (kN, from a soil report) if they are given.
    made: what is finished, so that a call that check() stopped goes on from there.
    """
    made = {} if made is None else made
    i = dict(inputs)
    cols = [{**c, "place": tuple(c.get("place") or (i["xs"][c["at"][0]], i["ys"][c["at"][1]]))} for c in i["columns"]]
    if any(len({c["at"][k] for c in cols}) < 2 for k in (0, 1)):
        return None
    for reach in REACH:
        for D in (dia,) if dia else piles.DIAMETERS:
            if (reach, D) not in made:
                check()
                made[reach, D] = _plans(i, cols, ground, reach, D, length, safe)
    # The cheapest first, and those that fall short last.
    plans = sorted((p for k, found in made.items() if isinstance(k, tuple) for p in found), key=lambda p: (round(p["short"], 3), p["cost"]))
    best = None
    for n, plan in enumerate(plans[:TRIES]):
        if n not in made:
            check()
            made[n] = _finish(i, cols, ground, plan)
        got = made[n]
        if got and (best is None or raft._bad(got) < raft._bad(best)):
            best = got
        if best and best["verdict"] == "SAFE" and n:
            break
    return best
