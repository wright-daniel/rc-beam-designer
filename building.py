"""
building.py

The loads of a whole regular building, from its column grid, and a simple
description in words turned into such a grid.

Everything is a first estimate with quick sizes, so it can run on every
change. Each member can then be opened in its own design page: the "send"
fields are the form fields of that page.

Inputs: xs, ys (m, gaps between column lines), off (bays [i, j] without a
slab), floors (the roof counts as one: a house with one storey has floors = 1),
storeyHeight (m), use, walls, zone, soil, sbc (kN/m2).

Load path
- Slab: own weight, finishes and live load (IS 875-2 Table 1; no reduction for
  many floors, on the safe side).
- Beam: the slab at 45 degree lines (IS 456 Cl. 24.5), walls without any
  deduction for doors and windows, own weight.
- Column: half of every beam that meets it. Continuity moves some load to the
  first inner columns; only a frame analysis shows how much.
- Footing: the lowest column plus the ground floor walls and their tie beams.
  The ground floor slab rests on the soil.
- Earthquake: IS 1893 static method on the dead load and part of the live load
  (Table 10), none on the roof.
"""

from __future__ import annotations

import math
import re
from typing import Any

import earthquake as quake
from limits import range_errors
from load_path import slab_share

FCK, FY = 25, 500
CONCRETE = 25.0
FINISH, ROOF_FINISH, ROOF_LIVE = 1.5, 2.0, 1.5  # kN/m2; the roof has waterproofing and people can walk on it
PARAPET = 1.0  # m
MAX_BAYS = 8
USES = {  # kN/m2, IS 875-2 Table 1
    "home": ("Home", 2.0), "office": ("Office", 4.0), "shop": ("Shop", 4.0), "school": ("School", 3.0), "hospital": ("Hospital wards", 2.0)}
WALLS = {  # kN per m2 of wall with plaster: (outer, inner)
    "brick": ("Brick, 230 mm outside and 115 mm inside", 5.2, 3.0), "block": ("Light blocks, 200 mm outside and 100 mm inside", 2.4, 1.6),
    "none": ("No walls", 0.0, 0.0)}
TIE_BEAM = CONCRETE * 0.23 * 0.3  # kN/m at the ground


def validate(b: dict[str, Any]) -> list[dict[str, str]]:
    e = range_errors("building", b)

    def err(field, message):
        e.append({"field": field, "message": message})

    for k in ("xs", "ys"):
        gaps = b.get(k)
        if not isinstance(gaps, list) or not 1 <= len(gaps) <= MAX_BAYS:
            err(k, f"Use 1 to {MAX_BAYS} gaps between columns")
        else:
            for g in gaps:
                e += range_errors("building", {"gap": g})
    for k in ("floors", "storeyHeight", "sbc"):
        if b.get(k) is None:
            err(k, "Needed")
    if b.get("floors") is not None and b["floors"] != int(b["floors"]):
        err("floors", "Use a whole number")
    for k, known in (("use", USES), ("walls", WALLS), ("zone", quake.ZONE_FACTOR), ("soil", quake.SOIL)):
        if b.get(k) not in known:
            err(k, "Choose one from the list")
    if not e and not _bays(b):
        err("off", "Leave at least one room")
    return e


def _bays(b) -> set[tuple[int, int]]:
    off = {tuple(o) for o in b.get("off") or []}
    return {(i, j) for i in range(len(b["xs"])) for j in range(len(b["ys"]))} - off


def _up(x: float, step: float) -> int:
    return int(math.ceil(x / step - 1e-9) * step)


def node(i: int, j: int) -> str:
    return f"{chr(65 + i)}{j + 1}"


def _sizes(b, bays) -> dict[str, int]:
    """Usual span-to-depth ratios, one slab and one beam size for the building."""
    short = max(min(b["xs"][i], b["ys"][j]) for i, j in bays)
    span = max(max(b["xs"][i] for i, _ in bays), max(b["ys"][j] for _, j in bays))
    depth = max(_up(span * 1000 / 12, 50), 300)
    return {"slab": max(_up(short * 1000 / 30, 10), 125), "beamD": depth, "beamB": 230 if depth <= 600 else 300}


def _beams(b, bays) -> dict[tuple[str, int, int], list[tuple[int, int]]]:
    """(direction, i, j of the first column) -> the bays it carries."""
    out: dict[tuple[str, int, int], list[tuple[int, int]]] = {}
    for i, j in sorted(bays):
        for key in (("x", i, j), ("x", i, j + 1), ("y", i, j), ("y", i + 1, j)):
            out.setdefault(key, []).append((i, j))
    return out


def _ends(key) -> tuple[tuple[int, int], tuple[int, int]]:
    d, i, j = key
    return (i, j), (i + 1, j) if d == "x" else (i, j + 1)


def _line(key, b, beams) -> list[float]:
    """Spans of the unbroken line of beams that this one belongs to, and its place in it."""
    d, i, j = key
    at = i if d == "x" else j
    other = lambda k: (d, k, j) if d == "x" else (d, i, k)  # noqa: E731
    gaps = b["xs"] if d == "x" else b["ys"]
    first = last = at
    while other(first - 1) in beams:
        first -= 1
    while other(last + 1) in beams:
        last += 1
    return gaps[first:last + 1], at - first


def _beam_loads(b, key, on, size, roof) -> dict[str, float]:
    """Totals in kN (slab as it is) and even loads in kN/m (same mid-span moment)."""
    d = key[0]
    span = b["xs"][key[1]] if d == "x" else b["ys"][key[2]]
    g = CONCRETE * size["slab"] / 1000 + (ROOF_FINISH if roof else FINISH)
    q = ROOF_LIVE if roof else USES[b["use"]][1]
    area = even = 0.0
    for i, j in on:
        across = b["ys"][j] if d == "x" else b["xs"][i]
        lx, ly = min(span, across), max(span, across)
        share, true = slab_share(lx, ly, span >= across)
        area += true * span
        even += share
    outer = len(on) == 1
    wall = WALLS[b["walls"]]
    height = PARAPET if roof else b["storeyHeight"] - size["beamD"] / 1000
    per_m2 = (wall[2] if roof else wall[1]) if outer else 0.0 if roof else wall[2]
    walls = per_m2 * height
    own = CONCRETE * size["beamB"] / 1000 * (size["beamD"] - size["slab"]) / 1000
    return {"span": span, "dead": g * area + (walls + own) * span, "live": q * area, "slab": g * area, "wall": walls, "own": own,
            "evenDead": g * even + walls, "evenLive": q * even}


def _least_column(ductile: bool) -> int:
    return 350 if ductile else 300  # IS 13920 asks for 20 x the beam bar, 320 mm for a 16 mm bar


def _column_size(pu: float, least: int) -> int:
    """Square side for about 1% steel, with half as much again for bending."""
    stress = 0.4 * FCK * 0.99 + 0.67 * FY * 0.01
    return max(_up(math.sqrt(1.5 * pu * 1000 / stress), 50), least)


def _quake(b, weight, lx, ly) -> dict[str, Any]:
    n = int(b["floors"])
    out = {"weight": weight, "zone": b["zone"]}
    for axis, along, across, bays in (("x", lx, ly, len(b["xs"])), ("y", ly, lx, len(b["ys"]))):
        eq = {"zone": b["zone"], "soil": b["soil"], "importance": importance(b), "storeys": n, "storeyHeight": b["storeyHeight"], "bays": bays,
              "frameSpacing": across, "floorWeight": weight / (n * along * across)}
        est = quake.estimate(eq, along / bays)
        out[axis] = {"force": est["vb"], "share": est["ahUsed"]}
    return out


def importance(b) -> float:
    return 1.5 if b["use"] in ("school", "hospital") else 1.0  # IS 1893 Table 8


def loads(b: dict[str, Any]) -> dict[str, Any]:
    bays, n, h = _bays(b), int(b["floors"]), b["storeyHeight"]
    size, beams = _sizes(b, bays), _beams(b, bays)
    ductile = b["zone"] != "II"
    least = _least_column(ductile)
    zero = lambda: {"dead": 0.0, "live": 0.0}  # noqa: E731
    floor, roof, ground = {}, {}, {}
    beam_out = []
    fixed: dict[tuple[int, int], dict[str, list[tuple[float, float]]]] = {}
    for key, on in beams.items():
        a, c = _ends(key)
        f, r = _beam_loads(b, key, on, size, False), _beam_loads(b, key, on, size, True)
        base = (f["wall"] + TIE_BEAM) * f["span"]
        for col in (a, c):
            for store, item in ((floor, f), (roof, r)):
                at = store.setdefault(col, zero())
                at["dead"] += item["dead"] / 2
                at["live"] += item["live"] / 2
            ground[col] = ground.get(col, 0.0) + base / 2
        use = f if n > 1 else r
        for col, sign in ((a, 1), (c, -1)):
            m = [w * use["span"] ** 2 / 12 for w in (use["evenDead"] + use["own"], use["evenLive"])]
            fixed.setdefault(col, {"x": [], "y": []})[key[0]].append((sign * m[0], m[1]))
        beam_out.append({"id": f"{node(*a)}-{node(*c)}", "from": a, "to": c, "span": f["span"], "outer": len(on) == 1,
                         "floor": f if n > 1 else None, "roof": r, "send": _send_beam(b, key, beams, size, use, ductile)})

    columns = []
    total = zero()
    weight = 0.0
    counted = 0.25 if USES[b["use"]][1] <= 3 else 0.5  # IS 1893 Table 10
    heavy: list[float] = []
    for col in sorted(floor):
        side = least
        for _ in range(3):  # the column's own weight depends on its size
            own = CONCRETE * (side / 1000) ** 2 * (h - size["beamD"] / 1000)
            storeys = []
            dead = live = 0.0
            for level in range(n, 0, -1):  # from the top down
                part = roof[col] if level == n else floor[col]
                dead += part["dead"] + own
                live += part["live"]
                storeys.insert(0, {"level": level, "dead": dead, "live": live})
            side = _column_size(1.5 * (dead + live), least)
        own = CONCRETE * (side / 1000) ** 2 * (h - size["beamD"] / 1000)
        foot = {"dead": dead + ground[col], "live": live}
        need = math.sqrt(1.1 * (foot["dead"] + live) / b["sbc"]) * 1000  # 10% for the footing and earth
        foot["side"] = max(_up(need, 50), 900)
        total["dead"] += foot["dead"]
        total["live"] += live
        weight += dead + counted * (live - roof[col]["live"])
        heavy.append(dead)
        columns.append({"id": node(*col), "at": col, "size": side, "own": own, "storeys": storeys, "footing": foot,
                        "moments": _moments(fixed[col], n)})
    lx, ly = sum(b["xs"]), sum(b["ys"])
    eq = _quake(b, weight, lx, ly)
    for c in columns:
        c["send"] = _send_column(b, c, size, ductile, weight, lx, ly)
        c["footing"]["send"] = _send_footing(b, c)
    slabs = [_slab(b, bays, i, j, size, n) for i, j in sorted(bays)]
    area = sum(b["xs"][i] * b["ys"][j] for i, j in bays)
    return {"sizes": size, "slabs": slabs, "beams": beam_out, "columns": columns, "earthquake": eq,
            "total": {**total, "area": area * n, "perArea": (total["dead"] + total["live"]) / (area * n)},
            "warnings": _warnings(b, bays, columns, size), "assumptions": _assumptions(b, size)}


def _moments(sides, n) -> dict[str, float]:
    """Joint moments from the fixed-end moments of the beams at a floor; the
    column above takes half. Live load may stand on one side only."""
    share = 0.5 if n > 1 else 1.0
    out = {}
    for axis in ("x", "y"):
        rows = sides[axis]
        out[f"{axis}Dead"] = abs(sum(m for m, _ in rows)) * share
        out[f"{axis}Live"] = max((q for _, q in rows), default=0.0) * share
    return out


def _r(v: float) -> float:
    return round(v, 2)


def _slab(b, bays, i, j, size, n) -> dict[str, Any]:
    x, y = b["xs"][i], b["ys"][j]
    beside = {"x": sum((k, j) in bays for k in (i - 1, i + 1)), "y": sum((i, k) in bays for k in (j - 1, j + 1))}
    # Neighbours across x share the edges that run along y.
    long_edges, short_edges = (beside["x"], beside["y"]) if y >= x else (beside["y"], beside["x"])
    own = CONCRETE * size["slab"] / 1000
    kinds = {"floor": (own + FINISH, USES[b["use"]][1]), "roof": (own + ROOF_FINISH, ROOF_LIVE)}
    one = n == 1
    finish, live = (ROOF_FINISH, ROOF_LIVE) if one else (FINISH, USES[b["use"]][1])
    return {"id": f"{node(i, j)}-{node(i + 1, j + 1)}", "bay": (i, j), "lx": min(x, y), "ly": max(x, y),
            "floor": None if one else {"dead": kinds["floor"][0], "live": kinds["floor"][1]}, "roof": {"dead": kinds["roof"][0], "live": kinds["roof"][1]},
            "send": {"type": "panel", "lx": _r(min(x, y)), "ly": _r(max(x, y)), "D": size["slab"], "floorFinish": finish, "liveLoad": live,
                     "longEdges": str(long_edges), "shortEdges": str(short_edges), "cornersFree": "", "supportWidth": size["beamB"], "fck": FCK, "fy": FY}}


def _send_beam(b, key, beams, size, load, ductile) -> dict[str, Any]:
    spans, at = _line(key, b, beams)
    even = len(spans) >= 3 and min(spans) >= 0.85 * max(spans)  # what Tables 12 and 13 cover
    out = {"from": "loads", "span": _r(load["span"]), "b": size["beamB"], "D": size["beamD"], "sectionType": "rectangular", "dead": _r(load["evenDead"]),
           "live": _r(load["evenLive"]), "selfWeight": "yes", "torsion": "", "points": "0", "supportType": "continuous" if even else "simply_supported",
           "ductile": "yes" if ductile and even else "",
           "supportWidth": _least_column(ductile), "fck": FCK, "fy": FY}
    if even:
        out["spanPosition"] = "end" if at in (0, len(spans) - 1) else "interior"
        if ductile:
            out.update(_eq_fields(b, len(spans), _spacing(b["ys"] if key[0] == "x" else b["xs"]), 12))
    return out


def _spacing(gaps) -> float:
    """Width of building that the busiest inner frame looks after."""
    return max((p + q) / 2 for p, q in zip(gaps, gaps[1:])) if len(gaps) > 1 else gaps[0] / 2


def _eq_fields(b, bays, spacing, floor_weight) -> dict[str, Any]:
    return {"eqMode": "estimate", "eqZone": b["zone"], "eqSoil": b["soil"], "eqImportance": f"{importance(b):g}", "eqStoreys": int(b["floors"]),
            "eqStoreyHeight": b["storeyHeight"], "eqBays": bays, "eqFrameSpacing": _r(max(spacing, 2.0)), "eqFloorWeight": _r(floor_weight)}


def _send_column(b, c, size, ductile, weight, lx, ly) -> dict[str, Any]:
    i, j = c["at"]
    low, m = c["storeys"][0], c["moments"]
    # Whichever direction has fewer columns to share the earthquake decides.
    gaps, cross, at = (b["xs"], b["ys"], i) if len(b["xs"]) <= len(b["ys"]) else (b["ys"], b["xs"], j)
    per_floor = max(5.0, min(weight / (lx * ly * b["floors"]), 30.0))
    text = lambda v: _r(v) if v > 0.005 else ""  # noqa: E731
    return {"shape": "rect", "b": c["size"], "D": c["size"], "height": _r(b["storeyHeight"] - size["beamD"] / 1000), "ends": "fixed",
            "pDead": _r(low["dead"] - c["own"]), "pLive": _r(low["live"]), "mxDead": text(m["xDead"]), "mxLive": text(m["xLive"]),
            "myDead": text(m["yDead"]), "myLive": text(m["yLive"]), "fck": FCK, "fy": FY, "ductile": "yes" if ductile else "", "beamStrength": "",
            "eqBoth": "yes", "eqPosition": "outer" if i in (0, len(b["xs"])) or j in (0, len(b["ys"])) else "inner",
            "eqBeamSpan": _r(sum(gaps) / len(gaps)), **_eq_fields(b, len(gaps), _spacing(cross), per_floor)}


def _send_footing(b, c) -> dict[str, Any]:
    m = c["moments"]
    text = lambda v: _r(v) if v > 0.005 else ""  # noqa: E731
    return {"colShape": "rect", "colB": c["size"], "colD": c["size"], "colFck": FCK, "colBarDia": 16, "colBars": 8, "pDead": _r(c["footing"]["dead"]),
            "pLive": _r(c["footing"]["live"]), "mxDead": text(m["xDead"]), "mxLive": text(m["xLive"]), "myDead": text(m["yDead"]),
            "myLive": text(m["yLive"]), "sbc": b["sbc"], "L": "", "B": "", "D": "", "quake": "", "eqAxial": "", "eqMx": "", "eqMy": ""}


def _warnings(b, bays, columns, size) -> list[str]:
    out = []
    if max(max(b["xs"]), max(b["ys"])) > 6:
        out.append("A gap over 6 m needs deep beams and thick slabs. Another line of columns is usually cheaper.")
    if b["floors"] > (2 if b["zone"] == "V" else 4) and b["zone"] != "II":
        out.append("For this height and earthquake zone, the first sizes of beams and columns are often too small. Design the lowest ones before trusting them.")
    where = {tuple(c["at"]): c for c in columns}
    gap = min((g - (where[(i, j)]["footing"]["side"] + where[e]["footing"]["side"]) / 2000
               for (i, j) in where for g, e in (((b["xs"] + [0])[i], (i + 1, j)), ((b["ys"] + [0])[j], (i, j + 1))) if e in where), default=1.0)
    if gap <= 0:
        out.append("Some footings would touch each other. This soil may need one shared footing or a raft.")
    if len(bays) < len(b["xs"]) * len(b["ys"]) and b["zone"] != "II":
        out.append("A building that is not a full rectangle twists in an earthquake. An engineer must check that.")
    if size["slab"] >= 200:
        out.append("The slab is thick for these rooms. A beam across the widest room would make it thinner.")
    return out


def _assumptions(b, size) -> list[str]:
    wall = WALLS[b["walls"]]
    return [f"Slab {size['slab']} mm, beams {size['beamB']} × {size['beamD']} mm, concrete M{FCK}. These are first sizes; the design pages check them.",
            f"Live load {USES[b['use']][1]:g} kN/m² on floors and {ROOF_LIVE:g} on the roof (IS 875-2). Finishes {FINISH:g} and {ROOF_FINISH:g} kN/m².",
            f"{wall[0]}, on every beam, with no deduction for doors and windows.",
            "Each beam gives half its load to each column. Stairs, water tanks, lifts and wind are not included yet.",
            f"Safe soil pressure {b['sbc']:g} kN/m² must come from a soil report."]


# ---- A description in words ----

_WORDS = {"single": 1, "one": 1, "double": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUMBER = r"(\d+(?:\.\d+)?)"
_FEET = r"(?:feet|foot|ft|'|′)"
# IS 1893 (Part 1):2016, Annex E
CITIES = {
    "II": "bengaluru bangalore hyderabad nagpur jaipur bhopal indore visakhapatnam vizag mysuru mysore ranchi raipur madurai aurangabad jodhpur udaipur",
    "III": "mumbai pune chennai kolkata ahmedabad surat vadodara kochi lucknow kanpur agra varanasi bhubaneswar coimbatore goa thane nashik vijayawada "
           "thiruvananthapuram mangaluru mangalore kozhikode",
    "IV": "delhi noida gurugram gurgaon chandigarh dehradun patna amritsar shimla ludhiana nainital roorkee gangtok darjeeling",
    "V": "guwahati srinagar bhuj shillong imphal kohima aizawl agartala itanagar",
}
_USE_WORDS = {"hospital": "hospital|clinic|nursing", "school": "school|college|classroom|coaching", "office": "office", "shop": "shop|store|showroom|retail|market",
              "home": "house|home|villa|bungalow|flat|apartment|residen"}


def _gaps(length: float) -> list[float]:
    """Equal gaps of about 4 m or a little less, adding up to the length."""
    n = min(max(1, math.ceil(length / 4.5 - 1e-9)), MAX_BAYS)
    each = round(length / n, 2)
    return [each] * (n - 1) + [round(length - each * (n - 1), 2)]


def describe(text: str) -> dict[str, Any]:
    """The inputs named in a plain sentence, and what was understood."""
    t = f" {text.lower()} "
    out: dict[str, Any] = {}
    seen: list[str] = []
    ground_plus = re.search(r"\bg\s*\+\s*(\d+)", t)
    count = re.search(r"\b(\d+|" + "|".join(_WORDS) + r")[\s-]*(?:floor|store?y|storied|storeyed|level)", t)
    if ground_plus or count:
        n = int(ground_plus[1]) + 1 if ground_plus else int(_WORDS.get(count[1], 0) or count[1])
        out["floors"] = max(1, min(n, 10))
        seen.append(f"{out['floors']} {'floor' if out['floors'] == 1 else 'floors'}" + (" (10 is the most)" if n > 10 else ""))
    size = re.search(_NUMBER + rf"\s*(m\b|metres?|meters?|{_FEET})?\s*(?:x|×|by|\*)\s*" + _NUMBER + rf"\s*(m\b|metres?|meters?|{_FEET})?", t)
    area = re.search(_NUMBER.replace(r"\d+(", r"[\d,]+(") + r"\s*(sq\.?\s*(?:ft|feet|foot|m|metres?|meters?)|sqft|sqm)", t)
    plan = None
    if size:
        unit = size[4] or size[2] or ""
        a, c = float(size[1]), float(size[3])
        # Plots are often given in feet without saying so: 30 x 40.
        feet = bool(re.fullmatch(_FEET, unit)) or (not unit and min(a, c) >= 20)
        plan = (a * 0.3048, c * 0.3048) if feet else (a, c)
        named = f"{a:g} × {c:g} feet, " if feet else ""
    elif area:
        value = float(area[1].replace(",", ""))
        value *= 0.0929 if "f" in area[2] else 1.0
        plan = (math.sqrt(value * 4 / 3), math.sqrt(value * 3 / 4))
        named = f"{area[1]} {area[2]}, taken as "
    if plan:
        plan = tuple(round(max(2.0, min(p, 36.0)) * 20) / 20 for p in plan)
        out["xs"], out["ys"], out["off"] = _gaps(plan[0]), _gaps(plan[1]), []
        seen.append(f"{named}{plan[0]:g} × {plan[1]:g} m")
    zone = re.search(r"\bzone\s*[-:]?\s*(iii|ii|iv|v|[2-5])\b", t)
    if zone:
        out["zone"] = {"2": "II", "3": "III", "4": "IV", "5": "V"}.get(zone[1], zone[1].upper())
        seen.append(f"earthquake zone {out['zone']}")
    else:
        for z, names in CITIES.items():
            city = next((c for c in names.split() if re.search(rf"\b{c}\b", t)), None)
            if city:
                out["zone"] = z
                seen.append(f"{city.title()}, earthquake zone {z}")
                break
    for use, words in _USE_WORDS.items():
        if re.search(rf"\b(?:{words})", t):
            out["use"] = use
            seen.append(USES[use][0].lower())
            break
    for soil, words in (("soft", r"soft|loose|black cotton"), ("hard", r"rock|hard"), ("medium", "medium")):
        if re.search(rf"\b(?:{words})\w*\s+(?:soil|ground|clay)|\brock", t) and re.search(rf"\b(?:{words})", t):
            out["soil"] = soil
            seen.append(f"{soil} soil")
            break
    tall = re.search(r"(?:height|high|ceiling|storey height)\D{0,12}" + _NUMBER + r"\s*m\b", t) or re.search(_NUMBER + r"\s*m(?:etres?|eters?)?\s*(?:high|tall|height|ceiling)", t)
    if tall and 2.4 <= float(tall[1]) <= 6:
        out["storeyHeight"] = float(tall[1])
        seen.append(f"{out['storeyHeight']:g} m floor to floor")
    if re.search(r"\b(?:aac|light\s*(?:weight)?\s*block|block wall)", t):
        out["walls"] = "block"
        seen.append("light block walls")
    return {"changes": out, "understood": seen}
