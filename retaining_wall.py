"""
retaining_wall.py

A reinforced concrete cantilever retaining wall (an upside-down T), designed
for one metre of its length. IS 456:2000, with the safety factors of
IS 14458 (Part 2):1997 and IS 456 Cl. 20.

Inputs: height (m, from the ground in front to the ground behind), depth (m,
from the ground in front to the underside of the base); soil: gamma (kN/m3),
phi (degrees), mu (friction under the base), sbc (kN/m2); surcharge (kN/m2 on
the ground behind), water (m, standing behind the wall, above the underside of
the base); zone ("II" to "V", or None to leave earthquakes out); fck, fy,
cover, exposure. Sizes in mm: stem (thickness at the foot), base (thickness),
B (width), toe, key (depth below the base, 0 for none). Each one left out is
chosen here, for the lowest cost that passes.

drain ("yes" or None): a gravel layer, filter cloth and weep holes are built to
let that water out; see standing_water().

Method
- Rankine pressure with level ground behind. The back of the stem is upright;
  a stem thicker than TOP gets thinner upwards on the front.
- Overturning and sliding: the load on the ground behind pushes, but is not
  counted as helping. Earth on the toe is left out too.
- Water: full water pressure behind, the earth below it at its floating
  weight, and lift under the base falling to nothing at the toe.
- Earthquake: Mononobe-Okabe with kh = Z/2 and kv = kh/2 up or down; the added
  push acts at half the height, and the wall and the earth on the heel push too.
- The soil limit is not raised for earthquakes and the heel may never lift.
  Both are on the safe side.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

from code_limits import EXPOSURE, MIN_RC_GRADE, _check
from column_design_rc import breakdown, verdict
from database import get_development_length, interpolate_tau_c
from slab_panel import _spacing, bar_area, min_steel_percent, moment_capacity, steel_for

CONCRETE_UNIT, WATER_UNIT = 25.0, 10.0
ZONES = {"II": 0.10, "III": 0.16, "IV": 0.24, "V": 0.36}
BARS = (10, 12, 16, 20, 25)
GRADES = (20, 25, 30, 35, 40)
TOP = 200
MIN_STEM, MAX_STEM, MIN_BASE, MAX_BASE, MAX_WIDTH = 200, 900, 250, 1200, 9000
MIN_SPACING, MAX_SPACING = 100, 300
KEYS = (300, 400, 500, 600)
STEP = 50
TOO_HARD = -1
# IS 14458-2 asks 2.0 and 1.5; IS 456 Cl. 20.2 asks 1.4 with 0.9 of the weight.
OVERTURNING, SLIDING = 2.0, 1.4 / 0.9
OVERTURNING_EQ, SLIDING_EQ = 1.5, 1.33
FACTOR = 1.5
WATER_KEPT = 0.30  # share of the water's effect left behind a wall with working drains
WEEP = 0.3  # lowest weep holes above the ground in front, m
# For choosing between sizes: per m3, kg, m2 of shuttering and m3 of digging
# (gravel with filter cloth and pipes, placed: a rough figure like the others)
CONCRETE_COST, STEEL_COST, FORM_COST, DIG_COST, DRAIN_COST = 5000.0, 70.0, 350.0, 250.0, 2000.0
GRAVEL = 0.3  # thickness of the gravel layer, m


def validate(i: dict[str, Any]) -> list[dict[str, str]]:
    e: list[dict[str, str]] = []

    def err(field, message):
        e.append({"field": field, "message": message})

    for f in ("height", "depth", "gamma", "phi", "mu", "sbc", "cover"):
        if not i.get(f) or i[f] <= 0:
            err(f, "Enter a value above 0.")
    if e:
        return e
    if i.get("fck") not in GRADES:
        err("fck", "Choose M20 to M40.")
    if i.get("fy") not in (415, 500, 550):
        err("fy", "Choose Fe415, Fe500 or Fe550.")
    if i.get("exposure") and i["exposure"] not in EXPOSURE:
        err("exposure", "Unknown exposure condition.")
    if i.get("zone") and i["zone"] not in ZONES:
        err("zone", "Choose zone II to V.")
    if i.get("drain") not in (None, "yes"):
        err("drain", "Choose whether drains are built.")
    if (i.get("water") or 0) > i["height"] + i["depth"]:
        err("water", f"The water cannot stand higher than the ground behind, {i['height'] + i['depth']:g} m above the underside.")
    if i.get("base") and i["base"] > i["depth"] * 1000 + 1e-6:
        err("base", "The base would stick out of the ground in front. Go deeper or make it thinner.")
    if i.get("base") and i["base"] < MIN_BASE:
        err("base", f"Make the base at least {MIN_BASE} mm thick.")
    if i.get("stem") and i["stem"] < MIN_STEM:
        err("stem", f"Make the wall at least {MIN_STEM} mm thick.")
    if i.get("B") and i.get("toe") is not None and i["toe"] + (i.get("stem") or MIN_STEM) > i["B"]:
        err("toe", "The part in front and the wall together are wider than the base.")
    if i["depth"] * 1000 < MIN_BASE:
        err("depth", f"The base needs at least {MIN_BASE / 1000:g} m of depth.")
    return e


# ---------------------------------------------------------------- pressures

def _ka(phi: float) -> float:
    s = math.sin(math.radians(phi))
    return (1 - s) / (1 + s)


@lru_cache(maxsize=256)
def _kae(phi: float, kh: float, kv: float, side: int = 1) -> float:
    """Mononobe-Okabe, upright smooth wall, level ground; kv is positive up.
    side -1 gives the ground's resistance instead of its push."""
    p, a = math.radians(phi), math.atan(kh / (1 - kv))
    root = math.sqrt(max(math.sin(p) * math.sin(p - a), 0.0) / math.cos(a)) if p > a else 0.0
    return math.cos(p - a) ** 2 / (math.cos(a) ** 2 * (1 + side * root) ** 2)


def _cases(i) -> list[dict[str, Any]]:
    ka = _ka(i["phi"])
    out = [{"name": "everyday loads", "eq": False, "k": ka, "kp": 1 / ka, "kh": 0.0, "kv": 0.0}]
    if i.get("zone"):
        kh = ZONES[i["zone"]] / 2
        for kv, way in ((kh / 2, "up"), (-kh / 2, "down")):
            out.append({"name": f"earthquake, shaking {way}", "eq": True, "k": _kae(i["phi"], kh, kv) * (1 - kv), "kp": _kae(i["phi"], kh, kv, -1) * (1 - kv), "kh": kh, "kv": kv})
    return out


def _push(i, case, h: float, top: float) -> tuple[float, float]:
    """Push (kN) and its moment (kN.m) at depth h below the ground behind;
    `top` is the depth of the water there."""
    g, q, ka = i["gamma"], i.get("surcharge") or 0.0, _ka(i["phi"])
    wet = max(h - top, 0.0)
    less = g - _floating(g)
    p = 0.5 * ka * g * h * h - 0.5 * ka * less * wet * wet + 0.5 * WATER_UNIT * wet * wet + ka * q * h
    m = ka * g * h**3 / 6 - ka * less * wet**3 / 6 + WATER_UNIT * wet**3 / 6 + ka * q * h * h / 2
    if case["eq"]:
        more = case["k"] - ka
        p += more * (0.5 * g * h * h + q * h)
        m += more * (0.5 * g * h * h * h / 2 + q * h * h * 2 / 3)
    return p, m


def _floating(g: float) -> float:
    """Weight of the earth under water: its wet weight (about 2 more than as
    it lies) less the water."""
    return g + 2.0 - WATER_UNIT


def standing_water(i) -> float:
    """Height of water the wall is designed for, above the underside of the base.

    Drains never take all of it. Water below the lowest weep holes has no way
    out, and above them at least 30% of the water's effect is kept (draft IS
    14458-8:2024, 5.1.1): of its moment, which grows with the cube of the
    height, and so more than 30% of its push and lift."""
    hw = i.get("water") or 0.0
    if i.get("drain") != "yes":
        return hw
    return max(hw * WATER_KEPT ** (1 / 3), min(hw, i["depth"] + WEEP))


def _shape(i, s) -> dict[str, float]:
    """The sizes in metres and the depth of the water below the ground behind."""
    H = i["height"] + i["depth"]
    return {"H": H, "stem": s["stem"] / 1000, "top": min(s["stem"], TOP if s["stem"] > 250 else s["stem"]) / 1000, "base": s["base"] / 1000, "B": s["B"] / 1000,
            "toe": s["toe"] / 1000, "heel": (s["B"] - s["toe"] - s["stem"]) / 1000, "hs": H - s["base"] / 1000, "key": s["key"] / 1000,
            "dry": H - standing_water(i)}


def _weights(i, g) -> list[dict[str, Any]]:
    """Weights that hold the wall down, with their distance from the toe and
    their height above the underside."""
    back = g["toe"] + g["stem"]
    slope = g["stem"] - g["top"]
    wet = min(max(g["H"] - g["dry"] - g["base"], 0.0), g["hs"])
    earth = i["gamma"] * (g["hs"] - wet) + (i["gamma"] + 2.0) * wet
    out = [{"name": "Wall", "w": CONCRETE_UNIT * g["top"] * g["hs"], "x": back - g["top"] / 2, "y": g["base"] + g["hs"] / 2},
           {"name": "Wall, sloping part", "w": CONCRETE_UNIT * slope * g["hs"] / 2, "x": back - g["top"] - slope / 3, "y": g["base"] + g["hs"] / 3},
           {"name": "Base", "w": CONCRETE_UNIT * g["base"] * g["B"], "x": g["B"] / 2, "y": g["base"] / 2},
           {"name": "Earth on the heel", "w": earth * g["heel"], "x": g["B"] - g["heel"] / 2, "y": g["base"] + g["hs"] / 2}]
    if g["key"]:
        out.append({"name": "Key", "w": CONCRETE_UNIT * g["key"] * g["stem"], "x": back - g["stem"] / 2, "y": 0.0})
    return [x for x in out if x["w"] > 0]


def _stability(i, g, case) -> dict[str, Any]:
    ws = _weights(i, g)
    lift = 1 - case["kv"]
    W, Ms = lift * sum(x["w"] for x in ws), lift * sum(x["w"] * x["x"] for x in ws)
    P, Mo = _push(i, case, g["H"], g["dry"])
    if case["eq"]:
        P += case["kh"] * sum(x["w"] for x in ws)
        Mo += case["kh"] * sum(x["w"] * x["y"] for x in ws)
    hw = g["H"] - g["dry"]
    up = 0.5 * WATER_UNIT * hw * g["B"]
    upM = up * 2 * g["B"] / 3
    d0 = g["base"]
    passive = 0.5 * case["kp"] * i["gamma"] * ((d0 + g["key"]) ** 2 - d0 * d0) if g["key"] else 0.0
    over = Ms / (Mo + upM)
    slide = (i["mu"] * (W - up) + passive) / P
    # On the soil: everything that can stand there
    cover = i["gamma"] * max(i["depth"] - g["base"], 0.0) * g["toe"]
    q = (i.get("surcharge") or 0.0) * g["heel"]
    soil = []
    for load in ((0.0, q) if q else (0.0,)):
        N = W + cover + load - up
        x = (Ms + cover * g["toe"] / 2 + load * (g["B"] - g["heel"] / 2) - upM - Mo) / N if N > 0 else -1.0
        e = g["B"] / 2 - x
        a, b = N / g["B"] * (1 + 6 * e / g["B"]), N / g["B"] * (1 - 6 * e / g["B"])
        soil.append({"N": N, "x": x, "e": e, "qToe": a, "qHeel": b, "load": load, "case": case["name"]})
    return {"case": case["name"], "eq": case["eq"], "kv": case["kv"], "W": W, "Ms": Ms, "P": P, "Mo": Mo, "uplift": up, "upliftM": upM, "passive": passive, "over": over, "slide": slide,
            "needOver": OVERTURNING_EQ if case["eq"] else OVERTURNING, "needSlide": SLIDING_EQ if case["eq"] else SLIDING, "soil": soil}


def _stands(i, rows) -> bool:
    return all(r["over"] >= r["needOver"] and r["slide"] >= r["needSlide"] and
               all(min(s["qToe"], s["qHeel"]) >= 0 and max(s["qToe"], s["qHeel"]) <= i["sbc"] for s in r["soil"]) for r in rows)


# ---------------------------------------------------------------- strength

def _element(i, mu: float, vu: float, thick: float) -> dict[str, Any]:
    """The lightest bars that carry mu and vu (per metre) in a slab this thick."""
    fck, fy = i["fck"], i["fy"]
    best = None
    for dia in BARS:
        d = thick - i["cover"] - dia / 2
        ast_min = min_steel_percent(fy) / 100 * 1000 * thick
        need = steel_for(mu, d, fck, fy)
        limit = min(MAX_SPACING, 3 * d)
        sp = max(_spacing(max(need or 0.0, ast_min), dia, limit), 1)
        tau = vu * 1000 / (1000 * d)
        tau_c = lambda s: interpolate_tau_c(fck, 100 * bar_area(dia) * 1000 / s / (1000 * d))  # noqa: B023,E731
        if tau_c(sp) < tau:  # closer bars, if that can help at all
            if sp > MIN_SPACING and tau_c(MIN_SPACING) < tau:
                sp = MIN_SPACING
            while sp - 10 >= MIN_SPACING and tau_c(sp) < tau:
                sp -= 10
        area = bar_area(dia) * 1000 / sp
        ok = need is not None and sp >= MIN_SPACING and tau_c(sp) >= tau
        row = {"dia": dia, "spacing": sp, "d": d, "mu": mu, "vu": vu, "tooThin": need is None, "astRequired": need or 0.0, "astMin": ast_min, "astProvided": area,
               "muR": moment_capacity(area, d, fck, fy), "tauV": tau, "tauC": tau_c(sp), "ok": ok, "thick": thick, "notation": f"{dia} mm at {sp} mm"}
        # passing first; then least steel; if none passes, the strongest
        rank = (0, area) if ok else (1, -row["muR"])
        if best is None or rank < best[0]:
            best = (rank, row)
    return best[1]


def _spread(i, thick: float, percent: float, faces: int = 1) -> dict[str, Any]:
    """Small bars across the main ones, `percent` of the section in all."""
    area = percent / 100 * 1000 * thick / faces
    for dia in (8, 10, 12, 16):
        sp = _spacing(area, dia, MAX_SPACING)
        if sp >= 150 or dia == 16:
            break
    return {"dia": dia, "spacing": max(sp, 1), "astRequired": area, "astProvided": bar_area(dia) * 1000 / max(sp, 1), "notation": f"{dia} mm at {max(sp, 1)} mm"}


def _stem_forces(i, g, case, z: float) -> tuple[float, float]:
    """Unfactored moment and shear in the wall, z m below its top."""
    p, m = _push(i, case, z, g["dry"])
    if case["eq"]:  # the wall's own shaking
        t = g["top"] + (g["stem"] - g["top"]) * z / g["hs"]
        w1, w2 = CONCRETE_UNIT * g["top"] * z, CONCRETE_UNIT * (t - g["top"]) * z / 2
        p += case["kh"] * (w1 + w2)
        m += case["kh"] * (w1 * z / 2 + w2 * z / 3)
    return m, p


def _stem(i, g) -> dict[str, Any]:
    cases = _cases(i)
    thick = g["stem"] * 1000
    d = (thick - i["cover"] - 10) / 1000
    mu = FACTOR * max(_stem_forces(i, g, c, g["hs"])[0] for c in cases)
    vu = FACTOR * max(_stem_forces(i, g, c, g["hs"] - d)[1] for c in cases)
    r = _element(i, mu, vu, thick)
    r["stop"] = _stop_height(i, g, cases, r)
    return r


def _stop_height(i, g, cases, r) -> int | None:
    """Height above the base (mm) where every second bar may end, Cl. 26.2.3."""
    if not r["ok"] or 2 * r["spacing"] > MAX_SPACING or g["hs"] < 2.0:
        return None
    half = r["astProvided"] / 2
    for step in range(5, 20):
        z = g["hs"] * (1 - step / 20)
        t = 1000 * (g["top"] + (g["stem"] - g["top"]) * z / g["hs"])
        d = t - i["cover"] - r["dia"] / 2
        m, v = (FACTOR * max(x) for x in zip(*(_stem_forces(i, g, c, z) for c in cases)))
        enough = moment_capacity(half, d, i["fck"], i["fy"]) >= m and half >= min_steel_percent(i["fy"]) * 10 * t
        if enough and v / d <= 2 / 3 * interpolate_tau_c(i["fck"], 100 * half / (1000 * d)):
            up = g["hs"] * step / 20 * 1000 + max(d, 12 * r["dia"])
            up = max(math.ceil(up / STEP) * STEP, math.ceil(get_development_length(i["fck"], i["fy"], r["dia"]) / STEP) * STEP)
            return up if up <= 0.75 * g["hs"] * 1000 else None
    return None


def _base_forces(i, g, rows) -> dict[str, float]:
    """Factored moments and shears per metre: the toe bends up, the heel down."""
    out = {"toeM": 0.0, "toeV": 0.0, "heelM": 0.0, "heelV": 0.0}
    own = CONCRETE_UNIT * g["base"]
    d = max(g["base"] - i["cover"] / 1000 - 0.008, 0.05)
    wet = min(max(g["H"] - g["dry"] - g["base"], 0.0), g["hs"])
    earth = i["gamma"] * (g["hs"] - wet) + (i["gamma"] + 2.0) * wet
    hw = g["H"] - g["dry"]
    for r in rows:
        kv = r["kv"]
        for s in r["soil"]:
            # pressure upward at x from the toe, with the water's lift
            at = lambda x: s["qToe"] + (s["qHeel"] - s["qToe"]) * x / g["B"] + WATER_UNIT * hw * x / g["B"]  # noqa: B023,E731
            L = g["toe"]
            down = own * (1 - kv)
            a, b = at(0.0) - down, at(L) - down
            out["toeM"] = max(out["toeM"], b * L * L / 2 + (a - b) * L * L / 3)
            n = max(L - d, 0.0)
            c = at(n) - down
            out["toeV"] = max(out["toeV"], (a + c) / 2 * n)
            L = g["heel"]
            top = (earth + own) * (1 - kv) + (i.get("surcharge") or 0.0 if s["load"] else 0.0)
            a, b = top - at(g["B"]), top - at(g["B"] - L)
            out["heelM"] = max(out["heelM"], b * L * L / 2 + (a - b) * L * L / 3)
            out["heelV"] = max(out["heelV"], (a + b) / 2 * L)
    return {k: FACTOR * v for k, v in out.items()}


def _steel(i, g, r) -> float:
    """kg of bars in a metre of wall, laps not counted."""
    kg = lambda dia, sp, length: 1000 / sp * length * dia * dia / 162.2  # noqa: E731
    st, long = r["stemBars"], lambda b, width: width * 1000 / b["spacing"] * b["dia"] ** 2 / 162.2
    grip = 1.0
    out = kg(st["dia"], st["spacing"] * (2 if st["stop"] else 1), g["hs"] + g["base"] + grip)
    if st["stop"]:
        out += kg(st["dia"], st["spacing"] * 2, st["stop"] / 1000 + g["base"] + grip)
    out += kg(r["front"]["dia"], r["front"]["spacing"], g["hs"] + g["base"])
    out += 2 * long(r["along"], g["hs"])
    for k in ("toeBars", "heelBars"):
        out += kg(r[k]["dia"], r[k]["spacing"], g["B"])
    out += 2 * long(r["baseAlong"], g["B"])
    if g["key"]:
        out += kg(st["dia"], st["spacing"], 2 * g["key"] + g["stem"])
    return out


def _cost(i, g, steel: float) -> float:
    volume = (g["stem"] + g["top"]) / 2 * g["hs"] + g["base"] * g["B"] + g["key"] * g["stem"]
    return volume * (CONCRETE_COST + 100 * (i["fck"] - 25)) + steel * STEEL_COST + 2 * (g["hs"] + g["base"]) * FORM_COST + \
        (g["B"] * i["depth"] + g["key"] * g["stem"]) * DIG_COST + (GRAVEL * g["hs"] * DRAIN_COST if i.get("drain") == "yes" else 0.0)


def _build(i, s, stem=None) -> dict[str, Any]:
    g = _shape(i, s)
    rows = [_stability(i, g, c) for c in _cases(i)]
    f = _base_forces(i, g, rows)
    thick = g["base"] * 1000
    r = {**s, "top": round(g["top"] * 1000), "heel": round(g["heel"] * 1000), "geometry": g, "rows": rows, "stemBars": stem or _stem(i, g),
         "toeBars": _element(i, f["toeM"], f["toeV"], thick), "heelBars": _element(i, f["heelM"], f["heelV"], thick),
         "front": _spread(i, g["stem"] * 1000, min_steel_percent(i["fy"])), "along": _spread(i, g["stem"] * 1000, 0.20, 2), "baseAlong": _spread(i, thick, min_steel_percent(i["fy"]))}
    r["steel"] = _steel(i, g, r)
    r["concrete"] = (g["stem"] + g["top"]) / 2 * g["hs"] + g["base"] * g["B"] + g["key"] * g["stem"]
    r["cost"] = _cost(i, g, r["steel"])
    return r


def _grips(i, r) -> list[tuple[str, str, float, float, str]]:
    """Room for each bar to grip past the point where it works hardest."""
    out = []
    ld = lambda b: get_development_length(i["fck"], i["fy"], b["dia"]) * min(max(b["astRequired"] / b["astProvided"], 0.3), 1.0)  # noqa: E731
    st = r["stemBars"]
    down = r["base"] - i["cover"] - 20
    room = r["toe"] + r["stem"] - 2 * i["cover"]
    out.append(("Stem", "wall bars into the base", get_development_length(i["fck"], i["fy"], st["dia"]), down + room, "Make the base thicker or the toe longer."))
    for key, name, side in (("Toe", "bottom bars in the toe", "toe"), ("Heel", "top bars in the heel", "heel")):
        b = r[f"{side}Bars"]
        out.append((key, name, ld(b), r[side] - i["cover"] + 8 * b["dia"], f"Make the {side} longer."))
    return out


def _passes(i, r) -> bool:
    return _stands(i, r["rows"]) and all(r[k]["ok"] for k in ("stemBars", "toeBars", "heelBars")) and all(have >= need for _, _, need, have, _ in _grips(i, r)) \
        and _key_strength(i, r)[0] <= _key_strength(i, r)[1]


def _key_strength(i, r) -> tuple[float, float]:
    """Moment on the key and what the wall bars carried down into it resist."""
    if not r["key"]:
        return 0.0, 0.0
    st = r["stemBars"]
    return FACTOR * r["rows"][0]["passive"] * r["key"] / 1000 * 0.6, moment_capacity(st["astProvided"], st["d"], i["fck"], i["fy"])


# ---------------------------------------------------------------- sizes

def _choices(i, key: str, low: int, high: int) -> list[int]:
    return [int(i[key])] if i.get(key) else list(range(low, high + 1, STEP))


def _choose(i) -> dict[str, Any]:
    """The cheapest wall that passes: every second size first, then the sizes
    next to the best one."""
    H = i["height"] + i["depth"]
    bases = _choices(i, "base", MIN_BASE, max(MIN_BASE, min(MAX_BASE, int(i["depth"] * 1000 / STEP + 1e-9) * STEP, int(H * 200 / STEP) * STEP + 150)))
    toes = [int(i["toe"])] if i.get("toe") is not None else list(range(300, int(H * 350) + 100, 100))
    stems = {b: _stems(i, b) for b in bases}
    best = _search(i, bases[::2], toes[::2], stems, None)
    if best:
        near = [b for b in bases if abs(b - best["base"]) <= STEP], [t for t in toes if abs(t - best["toe"]) <= 100]
    else:
        near = bases, toes
    return _search(i, *near, stems, best) or _build(i, _nearest(i))


def _stems(i, base: int) -> list[tuple[int, dict[str, Any]]]:
    """The three thinnest walls strong enough on this base, with their bars."""
    good, last = [], None
    for stem in _choices(i, "stem", MIN_STEM, MAX_STEM):
        last = (stem, _stem(i, _shape(i, {"stem": stem, "base": base, "B": stem + 1000, "toe": 500, "key": 0})))
        if last[1]["ok"]:
            good.append(last)
        if len(good) == 3:
            break
    return good


def _search(i, bases, toes, stems, best) -> dict[str, Any] | None:
    H = i["height"] + i["depth"]
    keys = [int(i["key"])] if i.get("key") is not None else [0, *KEYS]
    cases = _cases(i)
    for base in bases:
        for stem, bars in stems[base]:
            for toe in toes:
                for key in keys:
                    B = _width(i, cases, stem, base, toe, key, best["cost"] if best else None)
                    if B == TOO_HARD:
                        break  # a key would only add weight
                    if B is None:
                        continue
                    for wide in ([B] if i.get("B") else (B, B + 200)):
                        size = {"stem": stem, "base": base, "B": wide, "toe": toe, "key": key}
                        if best and _cost(i, _shape(i, size), 0.0) >= best["cost"]:
                            break  # dearer even before its steel
                        r = _build(i, size, bars)
                        if _passes(i, r):
                            if best is None or r["cost"] < best["cost"]:
                                best = r
                            break
                    if key == 0 and B <= stem + toe + 0.5 * H * 1000 and i.get("key") is None:
                        break  # already short enough without a key
    return best


def _nearest(i) -> dict[str, Any]:
    """Nothing passes: show a well-proportioned wall that keeps what was typed."""
    H = (i["height"] + i["depth"]) * 1000
    up = lambda x: int(math.ceil(x / STEP) * STEP)  # noqa: E731
    stem = int(i.get("stem") or min(MAX_STEM, max(MIN_STEM, up(H / 11))))
    base = int(i.get("base") or min(max(MIN_BASE, up(H / 11)), int(i["depth"] * 1000 / STEP) * STEP))
    B = int(i.get("B") or max(up(0.7 * H), (i.get("toe") or 0) + stem + 300))
    toe = int(i["toe"] if i.get("toe") is not None else max(0, min(up(0.3 * B), B - stem - 300)))
    return {"stem": stem, "base": base, "B": B, "toe": toe, "key": int(i.get("key") if i.get("key") is not None else 0)}


def _width(i, cases, stem, base, toe, key, budget: float | None = None) -> int | None:
    """The smallest base width that stands for less than `budget`, or None;
    TOO_HARD if even the widest base presses clearly too hard on the ground."""

    def rows(B):
        g = _shape(i, {"stem": stem, "base": base, "B": B, "toe": toe, "key": key})
        return (_stability(i, g, c) for c in cases)

    def ok(B):
        return _stands(i, rows(B))

    if i.get("B"):
        return int(i["B"]) if i["B"] >= toe + stem and ok(int(i["B"])) else None
    low, high = toe + stem + 300, int(min(MAX_WIDTH, 2.5 * (i["height"] + i["depth"]) * 1000 + toe))
    high = low + (max(high - low, 0) // STEP) * STEP
    if budget:
        cost = lambda B: _cost(i, _shape(i, {"stem": stem, "base": base, "B": B, "toe": toe, "key": key}), 0.0)  # noqa: E731
        first = cost(low)
        if first >= budget:
            return None
        high = min(high, low + int((budget - first) / (cost(low + 1000) - first) * 1000 / STEP) * STEP)
    if not ok(high):
        return TOO_HARD if any(max(x["qToe"], x["qHeel"]) > 1.02 * i["sbc"] for r in rows(high) for x in r["soil"]) else None
    while high - low > STEP / 2:
        mid = low + (high - low) // STEP // 2 * STEP
        if ok(mid):
            high = mid
        else:
            low = mid + STEP
    return high


def design_wall(inputs: dict[str, Any]) -> dict[str, Any]:
    i = {"water": 0.0, "surcharge": 0.0, **inputs}
    r = _choose(i)
    ld = get_development_length(i["fck"], i["fy"], r["stemBars"]["dia"])
    r["leg"] = max(math.ceil((ld - (r["base"] - i["cover"] - 20)) / STEP) * STEP, 12 * r["stemBars"]["dia"])
    r.update(ka=_ka(i["phi"]), kp=1 / _ka(i["phi"]), kae=max((c["k"] for c in _cases(i) if c["eq"]), default=None), weights=_weights(i, r["geometry"]),
             ld=ld, earthquake=bool(i.get("zone")), water=standing_water(i))
    r["checks"] = _checks(i, r)
    r["verdictBreakdown"] = breakdown(r["checks"], _GROUPS)
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], "wall")
    if r["verdict"] == "SAFE" and not r["earthquake"]:
        r["verdictReason"] = "All checks satisfied for the loads entered. Earthquake forces are not included."
    return r


def _checks(i, r) -> dict[str, dict[str, Any]]:
    c: dict[str, dict[str, Any]] = {}
    for key, name, short, clause, text in (("over", "Safety against tipping over", "Tipping over", "IS 456 Cl. 20.1, IS 14458-2", "Make the base wider."),
                                           ("slide", "Safety against sliding", "Sliding", "IS 456 Cl. 20.2, IS 14458-2", "Make the base wider or add a key under it.")):
        need = "needOver" if key == "over" else "needSlide"
        w = min(r["rows"], key=lambda x: x[key] / x[need])
        c["overturning" if key == "over" else "sliding"] = _check(f"{name} ({clause})", short, w[need], w[key], w[key] >= w[need] - 1e-9, "times", "\u2265",
                                                                  f"Worst case: {w['case']}.", text)
    soil = [s for x in r["rows"] for s in x["soil"]]
    hi = max(soil, key=lambda s: max(s["qToe"], s["qHeel"]))
    lo = min(soil, key=lambda s: min(s["qToe"], s["qHeel"]))
    high, low = max(hi["qToe"], hi["qHeel"]), min(lo["qToe"], lo["qHeel"])
    r["pressure"] = {"high": high, "low": low, "case": hi["case"], "toe": hi["qToe"], "heel": hi["qHeel"]}
    c["soilPressure"] = _check("Pressure on the soil \u2264 safe bearing capacity", "Soil pressure", i["sbc"], high, high <= i["sbc"] * (1 + 1e-9), "kN/m\u00b2", "\u2264",
                               f"Worst case: {hi['case']}.", "Make the base wider.")
    c["uplift"] = _check("The whole base presses on the soil", "No lifting", 0.0, low, low >= -1e-9, "kN/m\u00b2", "\u2265", f"Lowest pressure, {lo['case']}.", "Make the base wider.")
    parts = (("Stem", "wall", "stemBars", "Make the wall thicker."), ("Toe", "toe", "toeBars", "Make the base thicker."), ("Heel", "heel", "heelBars", "Make the base thicker."))
    for key, name, bars, text in parts:
        b = r[bars]
        fine = not b["tooThin"] and b["muR"] >= b["mu"] * (1 - 1e-9)
        c[f"bending{key}"] = _check(f"Bending strength of the {name} (Annex G-1.1)", f"Bending, {name}", b["mu"], b["muR"], fine, "kN\u00b7m/m", "\u2265", b["notation"], text)
        c[f"shear{key}"] = _check(f"Shear in the {name} (Cl. 40.2)", f"Shear, {name}", b["tauC"], b["tauV"], b["tauV"] <= b["tauC"], "N/mm\u00b2", "\u2264", None, text)
    if r["key"]:
        need, have = _key_strength(i, r)
        c["bendingKey"] = _check("Bending strength of the key (Annex G-1.1)", "Bending, key", need, have, have >= need, "kN\u00b7m/m", "\u2265", "The wall bars run down into it.",
                                 "Make the wall thicker or the key shallower.")
    b = min((r[k] for _, _, k, _ in parts), key=lambda b: b["spacing"])
    c["spacingMin"] = _check("Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, b["spacing"], b["spacing"] >= MIN_SPACING, "mm", "\u2265", None,
                             "Make that part thicker.")
    b = min((r[k] for _, _, k, _ in parts), key=lambda b: b["astProvided"] / b["astMin"])
    c["minimumSteel"] = _check(f"Minimum steel {min_steel_percent(i['fy']):g}% (Cl. 26.5.2.1)", "Minimum steel", b["astMin"], b["astProvided"],
                               b["astProvided"] >= b["astMin"] * (1 - 1e-9), "mm\u00b2/m", "\u2265")
    for key, name, need, have, text in _grips(i, r):
        c[f"anchorage{key}"] = _check(f"Grip of the {name} (Cl. 26.2.1)", f"Grip, {key.lower()}", need, have, have >= need, "mm", "\u2265", None, text)
    grade, need = MIN_RC_GRADE, 50.0
    if i.get("exposure"):
        table, grade = EXPOSURE[i["exposure"]]
        need = max(need, table)
    c["nominalCover"] = _check("Nominal cover against earth (Cl. 26.4.2.2)", "Cover", need, i["cover"], i["cover"] >= need, "mm", "\u2265", None, f"Increase the cover to at least {need:.0f} mm.")
    c["concreteGrade"] = _check("Concrete grade (Table 5)" if i.get("exposure") else "Concrete grade (Cl. 6.1.2)", "Concrete grade", grade, i["fck"], i["fck"] >= grade, "N/mm\u00b2",
                                "\u2265", None, f"Use M{grade} or better.")
    return c


_GROUPS = [("Tipping over", "overturning"), ("Sliding", "sliding"), ("Soil", ("soil", "uplift")), ("Bending", "bending"), ("Shear", "shear"),
           ("Bars", ("spacing", "minimumSteel", "anchorage")), ("Durability", ("nominalCover", "concreteGrade"))]
