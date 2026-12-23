"""
building.py

The loads of a whole regular building, from its column grid, and a simple
description in words turned into such a grid.

Everything is a first estimate with quick sizes, so it can run on every
change. Each member can then be opened in its own design page: the "send"
fields are the form fields of that page.

Inputs: xs, ys (m, gaps between column lines), off (bays [i, j] with no room, or
[i, j, k] with rooms on the lowest k storeys only), floors (storeys; a house
with one storey has floors = 1), storeyHeight (m), use, walls, zone, soil,
sbc (kN/m2), sizes ({beam name: [b, D], column name: [side]} in mm, for members
sized by hand).

A room always stands on rooms, never on air, so each bay is fully described by
how many storeys it has. Level k is the slab over storey k. Where the storey
above has no room, that slab is a roof.

Load path
- Slab: own weight, finishes and live load (IS 875-2 Table 1; no reduction for
  many floors, on the safe side).
- Beam: the slab at 45 degree lines (IS 456 Cl. 24.5), walls without any
  deduction for doors and windows, own weight.
- Sizes: the smallest usual beam and column that carry the load, with the
  earthquake moments of a portal frame. Rules of thumb for bending and shear;
  the design pages do the full checks.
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
    for name, size in (b.get("sizes") or {}).items():
        rows = range_errors("building", dict(zip(("beamB", "beamD") if "-" in name else ("columnSide",), size)))
        e += [{"field": "sizes", "message": f"{name}: {r['message']}"} for r in rows]
    if not e and not _heights(b):
        err("off", "Leave at least one room")
    return e


def _heights(b) -> dict[tuple[int, int], int]:
    """Storeys of each bay that has any."""
    n = int(b["floors"])
    low = {(o[0], o[1]): o[2] if len(o) > 2 else 0 for o in b.get("off") or []}
    every = {(i, j): min(low.get((i, j), n), n) for i in range(len(b["xs"])) for j in range(len(b["ys"]))}
    return {bay: h for bay, h in every.items() if h > 0}


def _up(x: float, step: float) -> int:
    return int(math.ceil(x / step - 1e-9) * step)


def node(i: int, j: int) -> str:
    return f"{chr(65 + i)}{j + 1}"


def _slab_depth(b, bays) -> int:
    short = max(min(b["xs"][i], b["ys"][j]) for i, j in bays)
    return max(_up(short * 1000 / 30, 10), 125)


BEAMS = [(w, d) for w, low, high in ((230, 300, 600), (300, 500, 750), (400, 650, 900), (500, 800, 1200)) for d in range(low, high + 1, 50)]


def _beam_ok(size, span, even, me) -> bool:
    """Rough bending and shear for an even load (kN/m) and an earthquake end moment (kN.m)."""
    width, depth = size
    w = even + CONCRETE * width * depth / 1e6
    d = depth - 50
    mu = max(1.5 * w * span ** 2 / 10, 1.2 * w * span ** 2 / 10 + 1.2 * me, 1.5 * 0.75 * w * span ** 2 / 10 + 1.5 * me)
    vu = max(0.6 * 1.5 * w * span, 0.6 * 1.2 * w * span + 1.4 * 2 * mu / span if me else 0.0)
    return depth >= span * 1000 / 15 and mu * 1e6 <= 0.11 * FCK * width * d * d and vu * 1000 <= 2.2 * width * d


def _beam_size(span, even, me) -> tuple[int, int]:
    return next((s for s in BEAMS if _beam_ok(s, span, even, me)), BEAMS[-1])


def _column_ok(side, dead, live, m, me) -> bool:
    """Rough axial load with bending, for up to about 2% steel."""
    for pu, mu in ((1.5 * (dead + live), 1.5 * m), (1.2 * (dead + live), 1.2 * m + 1.2 * me), (1.5 * dead, 1.5 * m + 1.5 * me)):
        p, bend = pu * 1000 / (FCK * side ** 2), max(mu * 1e6, pu * 1000 * 20) / (FCK * side ** 3)
        if p > 0.4 or bend > 0.1 * min(1.0, (0.55 - p) / 0.25):
            return False
    return True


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


def _beam_loads(b, key, on, level, heights, slab, size) -> dict[str, Any]:
    """Loads on the beam under slab `level`: totals in kN (slab as it is) and
    even loads in kN/m (same mid-span moment)."""
    d, i0, j0 = key
    span = b["xs"][i0] if d == "x" else b["ys"][j0]
    out = {"level": level, "dead": 0.0, "live": 0.0, "count": 0.0, "evenDead": 0.0, "evenLive": 0.0}
    for i, j in on:
        roof = heights[(i, j)] == level
        g = CONCRETE * slab / 1000 + (ROOF_FINISH if roof else FINISH)
        q = ROOF_LIVE if roof else USES[b["use"]][1]
        across = b["ys"][j] if d == "x" else b["xs"][i]
        even, true = slab_share(min(span, across), max(span, across), span >= across)
        out["dead"] += g * true * span
        out["live"] += q * true * span
        out["count"] += 0.0 if roof else q * true * span
        out["evenDead"] += g * even
        out["evenLive"] += q * even
    # What stands on this beam: the walls of the storey above, or a parapet at the edge of a roof.
    above = sum(heights[bay] > level for bay in on)
    clear = b["storeyHeight"] - size[1] / 1000
    _, outer, inner = WALLS[b["walls"]]
    wall = {0: inner * PARAPET if len(on) == 1 else 0.0, 1: outer * clear, 2: inner * clear}[above]
    own = CONCRETE * size[0] / 1000 * (size[1] - slab) / 1000
    out["wall"], out["own"], out["roof"] = wall, own, above == 0
    out["dead"] += (wall + own) * span
    out["evenDead"] += wall
    return out


def _least_column(ductile: bool) -> int:
    return 350 if ductile else 300  # IS 13920 asks for 20 x the beam bar, 320 mm for a 16 mm bar


def _quake(b, weight, lx, ly) -> dict[str, Any]:
    n = int(b["floors"])
    out: dict[str, Any] = {"weight": weight, "zone": b["zone"]}
    for axis, along, across, bays in (("x", lx, ly, len(b["xs"])), ("y", ly, lx, len(b["ys"]))):
        eq = {"zone": b["zone"], "soil": b["soil"], "importance": importance(b), "storeys": n, "storeyHeight": b["storeyHeight"], "bays": bays,
              "frameSpacing": across, "floorWeight": weight / (n * along * across)}
        est = quake.estimate(eq, along / bays)
        out[axis] = {"force": est["vb"], "share": est["ahUsed"]}
    return out


def importance(b) -> float:
    return 1.5 if b["use"] in ("school", "hospital") else 1.0  # IS 1893 Table 8


def _frame_moments(b, per_floor) -> dict[str, float]:
    """Earthquake end moment (kN.m) in the beams of the busiest inner frame each way."""
    out = {}
    for axis, gaps, cross in (("x", b["xs"], b["ys"]), ("y", b["ys"], b["xs"])):
        eq = {"zone": b["zone"], "soil": b["soil"], "importance": importance(b), "storeys": b["floors"], "storeyHeight": b["storeyHeight"],
              "bays": len(gaps), "frameSpacing": max(_spacing(cross), 2.0), "floorWeight": per_floor}
        out[axis] = quake.estimate(eq, sum(gaps) / len(gaps))["me"]
    return out


def loads(b: dict[str, Any]) -> dict[str, Any]:
    heights, n, h = _heights(b), int(b["floors"]), b["storeyHeight"]
    top = max(heights.values())
    b = {**b, "floors": top}  # empty storeys at the top do not count
    slab = _slab_depth(b, heights)
    levels = {k: _beams(b, {bay for bay, tall in heights.items() if tall >= k}) for k in range(1, top + 1)}
    ductile = b["zone"] != "II"
    area = sum(b["xs"][i] * b["ys"][j] * tall for (i, j), tall in heights.items())
    mine = b.get("sizes") or {}
    names = {key: "-".join(node(*e) for e in _ends(key)) for key in levels[1]}
    auto = {key: BEAMS[0] for key in levels[1]}
    sides: dict[tuple[int, int], int] = {}
    per_floor = 12.0
    # Sizes depend on the loads, and the loads on the weight of the sizes.
    for _ in range(4):
        me = _frame_moments(b, per_floor)
        size = {key: tuple(mine[name]) if (name := names[key]) in mine else auto[key] for key in auto}
        rows = {key: [_beam_loads(b, key, on[key], k, heights, slab, size[key]) for k, on in levels.items() if key in on] for key in auto}
        worst = {key: max(r, key=lambda x: x["evenDead"] + x["evenLive"]) for key, r in rows.items()}
        spans = {key: b["xs"][key[1]] if key[0] == "x" else b["ys"][key[2]] for key in auto}
        columns = _columns(b, rows, levels[1], size, spans, me, mine, ductile, sides)
        weight = sum(c["storeys"][0]["dead"] + c["counted"] for c in columns)
        per_floor = max(5.0, min(weight / area, 30.0))
        auto = {key: _beam_size(spans[key], worst[key]["evenDead"] + worst[key]["evenLive"], me[key[0]]) for key in auto}
    beam_out = [{"id": names[key], "from": _ends(key)[0], "to": _ends(key)[1], "span": spans[key], "b": size[key][0], "D": size[key][1],
                 "auto": auto[key], "mine": names[key] in mine,
                 "small": names[key] in mine and not _beam_ok(size[key], spans[key], worst[key]["evenDead"] + worst[key]["evenLive"], me[key[0]]),
                 "levels": rows[key],
                 "send": _send_beam(b, key, levels[worst[key]["level"]], size[key], spans[key], worst[key], ductile, per_floor)} for key in auto]
    for c in columns:
        c["send"] = _send_column(b, c, ductile, per_floor)
        c["footing"]["send"] = _send_footing(b, c)
    slabs = [_slab(b, heights, bay, slab) for bay in sorted(heights)]
    total = {"dead": sum(c["footing"]["dead"] for c in columns), "live": sum(c["footing"]["live"] for c in columns)}
    return {"slab": slab, "slabs": slabs, "beams": beam_out, "columns": columns, "earthquake": _quake(b, weight, sum(b["xs"]), sum(b["ys"])),
            "total": {**total, "area": area, "perArea": (total["dead"] + total["live"]) / area},
            "warnings": _warnings(b, heights, columns, slab, beam_out), "assumptions": _assumptions(b, slab)}


def _columns(b, rows, first, size, spans, me, mine, ductile, sides) -> list[dict[str, Any]]:
    """Loads added up from the top. `first` holds the rooms beside each beam
    line on the ground; `sides` keeps the automatic sizes between passes."""
    h, least = b["storeyHeight"], _least_column(ductile)
    part = 0.25 if USES[b["use"]][1] <= 3 else 0.5  # of the live load moves with an earthquake, IS 1893 Table 10
    at: dict[tuple[int, int], dict[int, dict[str, Any]]] = {}
    ground: dict[tuple[int, int], float] = {}
    deep: dict[tuple[int, int], int] = {}
    _, outer, inner = WALLS[b["walls"]]
    for key, levels in rows.items():
        span, depth = spans[key], size[key][1]
        base = ((outer if len(first[key]) == 1 else inner) * (h - depth / 1000) + TIE_BEAM) * span
        for col, sign in zip(_ends(key), (1, -1)):
            deep[col] = max(deep.get(col, 0), depth)
            ground[col] = ground.get(col, 0.0) + base / 2
            for r in levels:
                to = at.setdefault(col, {}).setdefault(r["level"], {"dead": 0.0, "live": 0.0, "count": 0.0, "x": [], "y": []})
                for k in ("dead", "live", "count"):
                    to[k] += r[k] / 2
                to[key[0]].append((sign * (r["evenDead"] + r["own"]) * span ** 2 / 12, r["evenLive"] * span ** 2 / 12))
    out = []
    for col in sorted(at):
        name, top = node(*col), max(at[col])
        by_hand = name in mine
        side = int(mine[name][0]) if by_hand else sides.get(col, least)
        clear = h - deep[col] / 1000
        own = CONCRETE * (side / 1000) ** 2 * clear
        storeys = []
        dead = live = counted = 0.0
        for level in range(top, 0, -1):  # from the top down
            part_of = at[col][level]
            dead += part_of["dead"] + own
            live += part_of["live"]
            counted += part * part_of["count"]
            storeys.insert(0, {"level": level, "dead": dead, "live": live})
        # The column above, where there is one, takes half of each joint moment.
        joints = [_moments(at[col][k], 0.5) for k in range(1, top)] or [_moments(at[col][1], 1.0)]
        moments = {k: max(m[k] for m in joints) for k in joints[0]}
        bend = max(moments["xDead"] + moments["xLive"], moments["yDead"] + moments["yLive"])
        sway = max(me.values())
        auto = next((s for s in range(least, 1201, 50) if _column_ok(s, dead, live, bend, sway)), 1200)
        sides[col] = auto
        foot = {"dead": dead + ground[col], "live": live}
        need = math.sqrt(1.1 * (foot["dead"] + live) / b["sbc"]) * 1000  # 10% for the footing and earth
        foot["side"] = max(_up(need, 50), 900)
        out.append({"id": name, "at": col, "size": side, "auto": auto, "mine": by_hand, "small": by_hand and not _column_ok(side, dead, live, bend, sway),
                    "own": own, "height": clear, "counted": counted, "storeys": storeys, "footing": foot, "moments": moments})
    return out


def _moments(sides, share) -> dict[str, float]:
    """Joint moments from the fixed-end moments of the beams at a floor. Live
    load may stand on one side only."""
    out = {}
    for axis in ("x", "y"):
        rows = sides[axis]
        out[f"{axis}Dead"] = abs(sum(m for m, _ in rows)) * share
        out[f"{axis}Live"] = max((q for _, q in rows), default=0.0) * share
    return out


def _r(v: float) -> float:
    return round(v, 2)


def _slab(b, heights, bay, depth) -> dict[str, Any]:
    (i, j), tall = bay, heights[bay]
    x, y = b["xs"][i], b["ys"][j]
    level = max(tall - 1, 1)  # the highest floor has the fewest slabs beside it
    held = lambda k: heights.get(k, 0) >= level  # noqa: E731
    beside = {"x": sum(held((k, j)) for k in (i - 1, i + 1)), "y": sum(held((i, k)) for k in (j - 1, j + 1))}
    # Neighbours across x share the edges that run along y.
    long_edges, short_edges = (beside["x"], beside["y"]) if y >= x else (beside["y"], beside["x"])
    own = CONCRETE * depth / 1000
    one = tall == 1
    finish, live = (ROOF_FINISH, ROOF_LIVE) if one else (FINISH, USES[b["use"]][1])
    return {"id": f"{node(i, j)}-{node(i + 1, j + 1)}", "bay": bay, "storeys": tall, "lx": min(x, y), "ly": max(x, y),
            "floor": None if one else {"dead": own + FINISH, "live": USES[b["use"]][1]}, "roof": {"dead": own + ROOF_FINISH, "live": ROOF_LIVE},
            "send": {"type": "panel", "lx": _r(min(x, y)), "ly": _r(max(x, y)), "D": depth, "floorFinish": finish, "liveLoad": live,
                     "longEdges": str(long_edges), "shortEdges": str(short_edges), "cornersFree": "", "supportWidth": BEAMS[0][0], "fck": FCK, "fy": FY}}


def _send_beam(b, key, beams, size, span, load, ductile, per_floor) -> dict[str, Any]:
    spans, at = _line(key, b, beams)
    even = len(spans) >= 3 and min(spans) >= 0.85 * max(spans)  # what Tables 12 and 13 cover
    out = {"from": "loads", "span": _r(span), "b": size[0], "D": size[1], "sectionType": "rectangular", "dead": _r(load["evenDead"]),
           "live": _r(load["evenLive"]), "selfWeight": "yes", "torsion": "", "points": "0", "supportType": "continuous" if even else "simply_supported",
           "ductile": "yes" if ductile and even else "",
           "supportWidth": _least_column(ductile), "fck": FCK, "fy": FY}
    if even:
        out["spanPosition"] = "end" if at in (0, len(spans) - 1) else "interior"
        if ductile:
            out.update(_eq_fields(b, len(spans), _spacing(b["ys"] if key[0] == "x" else b["xs"]), per_floor))
    return out


def _spacing(gaps) -> float:
    """Width of building that the busiest inner frame looks after."""
    return max((p + q) / 2 for p, q in zip(gaps, gaps[1:])) if len(gaps) > 1 else gaps[0] / 2


def _eq_fields(b, bays, spacing, floor_weight) -> dict[str, Any]:
    return {"eqMode": "estimate", "eqZone": b["zone"], "eqSoil": b["soil"], "eqImportance": f"{importance(b):g}", "eqStoreys": int(b["floors"]),
            "eqStoreyHeight": b["storeyHeight"], "eqBays": bays, "eqFrameSpacing": _r(max(spacing, 2.0)), "eqFloorWeight": _r(floor_weight)}


def _send_column(b, c, ductile, per_floor) -> dict[str, Any]:
    i, j = c["at"]
    low, m = c["storeys"][0], c["moments"]
    # Whichever direction has fewer columns to share the earthquake decides.
    gaps, cross, at = (b["xs"], b["ys"], i) if len(b["xs"]) <= len(b["ys"]) else (b["ys"], b["xs"], j)
    text = lambda v: _r(v) if v > 0.005 else ""  # noqa: E731
    return {"shape": "rect", "b": c["size"], "D": c["size"], "height": _r(c["height"]), "ends": "fixed",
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


def _warnings(b, heights, columns, slab, beams) -> list[str]:
    out = []
    small = [m["id"] for m in beams + columns if m["small"]]
    if small:
        out.append(f"Too small for the load, by a first check: {', '.join(small)}. Tap it and choose the automatic size.")
    if max(max(b["xs"]), max(b["ys"])) > 6:
        out.append("A gap over 6 m needs deep beams and thick slabs. Another line of columns is usually cheaper.")
    where = {tuple(c["at"]): c for c in columns}
    gap = min((g - (where[(i, j)]["footing"]["side"] + where[e]["footing"]["side"]) / 2000
               for (i, j) in where for g, e in (((b["xs"] + [0])[i], (i + 1, j)), ((b["ys"] + [0])[j], (i, j + 1))) if e in where), default=1.0)
    if gap <= 0:
        out.append("Some footings would touch each other. This soil may need one shared footing or a raft.")
    if b["zone"] != "II":
        if len(heights) < len(b["xs"]) * len(b["ys"]):
            out.append("A building that is not a full rectangle twists in an earthquake. An engineer must check that.")
        if len(set(heights.values())) > 1:
            out.append("Upper floors that are smaller than the ones below draw more earthquake force to the step. An engineer must check that.")
    if slab >= 200:
        out.append("The slab is thick for these rooms. Splitting the widest room would make it thinner.")
    return out


def _assumptions(b, slab) -> list[str]:
    wall = WALLS[b["walls"]]
    return [f"Slab {slab} mm, concrete M{FCK}. Beams and columns are the smallest usual size for their load and an estimated earthquake, by a first check. The design pages do the full checks.",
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
    shape = re.search(r"\b([ltu])[\s-]*shaped?\b", t)
    if shape and plan:
        for key in ("xs", "ys"):  # every shape needs something to cut away
            least = 3 if shape[1] in "tu" and key == "xs" else 2
            if len(out[key]) < least:
                out[key] = [round(sum(out[key]) / least, 2)] * least
        nx, ny = len(out["xs"]), len(out["ys"])
        edge = max(1, nx // 3)
        cut = {"l": range((nx + 1) // 2, nx), "u": range(edge, nx - edge), "t": [*range(edge), *range(nx - edge, nx)]}[shape[1]]
        rows = range((ny + 1) // 2, ny) if shape[1] == "t" else range(ny // 2)
        out["off"] = [[i, j] for i in cut for j in rows]
        seen.append(f"{shape[1].upper()} shape")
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
