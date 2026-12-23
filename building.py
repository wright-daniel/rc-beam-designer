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

sizes also holds "A1-B2/s" for the extra beam inside a room. All of the next
are lists of what differs from a plain building, with s the storey from 1:

- open [i, j, s]: columns and the slab above, but no walls or room (a porch or
  parking), for a room above that has none below it.
- splits [i, j, s, dir, share]: a wall that cuts one room in two, with an extra
  beam over it. dir "x" runs across the plan; share is where, from the top or
  left of the room. The beam rests on the beams at its ends, so no columns.
- partitions [i, j, s, length]: other walls (m), spread over the slab below.
- balconies [dir, i, j, s, out]: a slab that sticks `out` m beyond the outer
  beam under storey s.
- footDepth (m): ground to the underside of the footings.

Columns always reach the ground, so each bay is described by how many storeys
of frame it has. Level k is the slab over storey k. Where the storey above has
no frame, that slab is a roof.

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
BALCONY_LIVE, RAILING = 3.0, 1.0  # kN/m2 (IS 875-2) and kN/m along the edge
BALCONY = (0.6, 2.0)  # m
EARTH = 20.0  # kN/m3, footing and backfill together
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
    for o in b.get("splits") or []:
        if o[3] not in ("x", "y") or not 0.15 <= o[4] <= 0.85:
            err("splits", "A split must be inside the room")
    for o in b.get("balconies") or []:
        if not BALCONY[0] <= o[4] <= BALCONY[1]:
            err("balconies", f"A balcony can be {BALCONY[0]:g} to {BALCONY[1]:g} m deep")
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


def _shape(b) -> dict[str, Any]:
    """Lookups for the parts that differ from room to room, without leftovers
    for rooms that are gone."""
    heights = _heights(b)
    has = lambda i, j, s: heights.get((i, j), 0) >= s  # noqa: E731
    opened = {tuple(o) for o in b.get("open") or [] if has(*o)}
    closed = lambda bay, s: heights.get(bay, 0) >= s and (*bay, s) not in opened  # noqa: E731
    balconies = {}
    for d, i, j, s, out in b.get("balconies") or []:
        sides = ((i, j - 1), (i, j)) if d == "x" else ((i - 1, j), (i, j))
        inside = [bay for bay in sides if has(*bay, s - 1)]
        if s >= 2 and len(inside) == 1 and closed(inside[0], s):
            balconies[((d, i, j), s - 1)] = out
    return {"heights": heights, "closed": closed, "opened": opened, "balconies": balconies,
            "splits": {(i, j, s): (d, at) for i, j, s, d, at in b.get("splits") or [] if has(i, j, s)},
            "partitions": {(i, j, s): m for i, j, s, m in b.get("partitions") or [] if closed((i, j), s)}}


def _panels(b, shape, bay, level) -> list[tuple[float, float, float, float]]:
    """The slab of a room as (x, y, width, length), cut by an extra beam."""
    x, y = b["xs"][bay[0]], b["ys"][bay[1]]
    cut = shape["splits"].get((*bay, level))
    if not cut:
        return [(0.0, 0.0, x, y)]
    d, at = cut
    return [(0.0, 0.0, x, y * at), (0.0, y * at, x, y * (1 - at))] if d == "x" else [(0.0, 0.0, x * at, y), (x * at, 0.0, x * (1 - at), y)]


def _slab_depth(b, shape) -> int:
    short = max(min(p[2], p[3]) for bay, tall in shape["heights"].items() for k in range(1, tall + 1) for p in _panels(b, shape, bay, k))
    return max(_up(short * 1000 / 30, 10), 125)


def _balcony_depth(out: float) -> int:
    return max(_up(out * 1000 / 10, 10), 125)


def _area_load(b, shape, bay, level, slab, clear) -> tuple[float, float, float]:
    """Dead and live load (kN/m2) on the slab of a room, and the live part that moves with an earthquake."""
    roof = shape["heights"][bay] == level
    g = CONCRETE * slab / 1000 + (ROOF_FINISH if roof else FINISH)
    q = ROOF_LIVE if roof else USES[b["use"]][1]
    # Walls of the storey above that no beam carries.
    length = shape["partitions"].get((*bay, level + 1), 0.0)
    above = shape["splits"].get((*bay, level + 1))
    if above and above != shape["splits"].get((*bay, level)) and shape["closed"](bay, level + 1):
        length += b["xs"][bay[0]] if above[0] == "x" else b["ys"][bay[1]]
    if length:
        wall = WALLS[b["walls"]][2] * clear
        # IS 875-2 asks for a third of the weight per metre at least, for walls that could stand anywhere.
        g += max(wall * length / (b["xs"][bay[0]] * b["ys"][bay[1]]), wall / 3)
    return g, q, 0.0 if roof else q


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


def _edge(load, panel, side) -> dict[str, float]:
    """What one edge of a panel gives its beam, in kN/m along that edge."""
    g, q, c = load
    along, across = (panel[2], panel[3]) if side in ("top", "bottom") else (panel[3], panel[2])
    even, true = slab_share(min(along, across), max(along, across), along >= across)
    return {"dead": g * true, "live": q * true, "count": c * true, "evenDead": g * even, "evenLive": q * even}


def _peak(span, pieces, points, load) -> float:
    """Largest moment of a simple span under part-length loads (start, end, kN/m) and point loads (at, kN)."""
    spread = [(a, z, p[load]) for a, z, p in pieces if p[load]]
    single = [(at, p[load]) for at, p in points if p[load]]
    left = sum(w * (z - a) * (span - (a + z) / 2) for a, z, w in spread) + sum(p * (span - at) for at, p in single)
    best = 0.0
    for x in {span * k / 20 for k in range(1, 20)} | {at for at, _ in single}:
        m = left / span * x - sum(w * max(0.0, min(x, z) - a) * (x - (a + min(x, z)) / 2) for a, z, w in spread if x > a)
        best = max(best, m - sum(p * (x - at) for at, p in single if x > at))
    return best


def _extra_beam(b, shape, bay, level, load, slab, size, h) -> dict[str, Any]:
    """The beam inside a split room, held by the beams at its ends."""
    d, at = shape["splits"][(*bay, level)]
    first, second = _panels(b, shape, bay, level)
    one, two = _edge(load, first, "bottom" if d == "x" else "right"), _edge(load, second, "top" if d == "x" else "left")
    span = first[2] if d == "x" else first[3]
    same = shape["splits"].get((*bay, level + 1)) == (d, at) and shape["closed"](bay, level + 1)
    wall = WALLS[b["walls"]][2] * (h - size[1] / 1000) if same else 0.0
    own = CONCRETE * size[0] / 1000 * (size[1] - slab) / 1000
    out = {"level": level, "wall": wall, "own": own, "roof": shape["heights"][bay] == level, "points": []}
    for k in ("dead", "live", "count"):
        out[k] = (one[k] + two[k]) * span + ((wall + own) * span if k == "dead" else 0.0)
    out["evenDead"], out["evenLive"] = one["evenDead"] + two["evenDead"] + wall, one["evenLive"] + two["evenLive"]
    return out


def _beam_loads(b, key, on, level, shape, area, extra, slab, size) -> dict[str, Any]:
    """Loads on the beam under slab `level`: totals in kN (slab as it is), the
    parts that reach each end, and even loads in kN/m (same largest moment)."""
    d, i0, j0 = key
    span = b["xs"][i0] if d == "x" else b["ys"][j0]
    pieces: list[tuple[float, float, dict[str, float]]] = []
    points: list[tuple[float, dict[str, float]]] = []
    for bay in on:
        before = (bay[1] < j0) if d == "x" else (bay[0] < i0)  # the room lies above or left of this beam
        whole = b["ys"][bay[1]] if d == "x" else b["xs"][bay[0]]
        for p in _panels(b, shape, bay, level):
            start, length, near, far = (p[0], p[2], p[1], p[1] + p[3]) if d == "x" else (p[1], p[3], p[0], p[0] + p[2])
            if abs((far - whole) if before else near) < 1e-9:
                pieces.append((start, start + length, _edge(area[(bay, level)], p, ("bottom" if before else "top") if d == "x" else ("right" if before else "left"))))
        cut = shape["splits"].get((*bay, level))
        if cut and cut[0] != d:
            e = extra[(bay, level)]
            points.append((span * cut[1], {"dead": e["dead"] / 2, "live": e["live"] / 2, "count": e["count"] / 2}))
    # What stands on this beam: the walls of the storey above, or a parapet at the edge of a roof.
    above = sum(shape["closed"](bay, level + 1) for bay in on)
    clear = b["storeyHeight"] - size[1] / 1000
    _, outer, inner = WALLS[b["walls"]]
    wall = {0: inner * PARAPET if len(on) == 1 else 0.0, 1: outer * clear, 2: inner * clear}[above]
    own = CONCRETE * size[0] / 1000 * (size[1] - slab) / 1000
    pieces.append((0.0, span, {"dead": wall + own, "live": 0.0, "count": 0.0, "evenDead": wall, "evenLive": 0.0}))
    out_by = shape["balconies"].get((key, level))
    if out_by:
        g = (CONCRETE * _balcony_depth(out_by) / 1000 + FINISH) * out_by + RAILING
        q = BALCONY_LIVE * out_by
        pieces.append((0.0, span, {"dead": g, "live": q, "count": q, "evenDead": g, "evenLive": q}))
    out: dict[str, Any] = {"level": level, "wall": wall, "own": own, "roof": above == 0 and all(shape["heights"][bay] == level for bay in on)}
    for k in ("dead", "live", "count"):
        out[k] = sum(p[k] * (z - a) for a, z, p in pieces) + sum(p[k] for _, p in points)
        far = (sum(p[k] * (z - a) * (a + z) / 2 for a, z, p in pieces) + sum(p[k] * at for at, p in points)) / span
        out[k + "Ends"] = (out[k] - far, far)
    for even, k in (("evenDead", "dead"), ("evenLive", "live")):
        renamed = [(at, {even: p[k]}) for at, p in points]
        out[even] = 8 * _peak(span, pieces, renamed, even) / span ** 2
        out["plain" + even[4:]] = 8 * _peak(span, pieces, [], even) / span ** 2
    out["points"] = [{"at": at, "dead": p["dead"], "live": p["live"]} for at, p in points]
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
    h = b["storeyHeight"]
    top = max(_heights(b).values())
    b = {**b, "floors": top, "footDepth": b.get("footDepth") or 1.5}  # empty storeys at the top do not count
    shape = _shape(b)
    heights = shape["heights"]
    slab = _slab_depth(b, shape)
    levels = {k: _beams(b, {bay for bay, tall in heights.items() if tall >= k}) for k in range(1, top + 1)}
    ductile = b["zone"] != "II"
    area = sum(b["xs"][i] * b["ys"][j] * tall for (i, j), tall in heights.items())
    mine = b.get("sizes") or {}
    names = {key: "-".join(node(*e) for e in _ends(key)) for key in levels[1]}
    rooms = {bay: f"{node(*bay)}-{node(bay[0] + 1, bay[1] + 1)}" for bay in heights}
    split = sorted({(i, j) for i, j, _ in shape["splits"]})
    names.update({bay: rooms[bay] + "/s" for bay in split})
    auto = {key: BEAMS[0] for key in names}
    sides: dict[tuple[int, int], int] = {}
    per_floor = 12.0
    # Sizes depend on the loads, and the loads on the weight of the sizes.
    for _ in range(4):
        me = _frame_moments(b, per_floor)
        size = {key: tuple(mine[name]) if (name := names[key]) in mine else auto[key] for key in names}
        per_m2 = {(bay, k): _area_load(b, shape, bay, k, slab, h - slab / 1000) for bay, tall in heights.items() for k in range(1, tall + 1)}
        extra = {((i, j), k): _extra_beam(b, shape, (i, j), k, per_m2[((i, j), k)], slab, size[(i, j)], h) for i, j, k in shape["splits"]}
        rows = {key: [_beam_loads(b, key, on[key], k, shape, per_m2, extra, slab, size[key]) for k, on in levels.items() if key in on] for key in levels[1]}
        spans = {key: b["xs"][key[1]] if key[0] == "x" else b["ys"][key[2]] for key in levels[1]}
        columns = _columns(b, rows, levels[1], shape, size, spans, me, mine, ductile, sides)
        weight = sum(c["storeys"][0]["dead"] + c["counted"] for c in columns)
        per_floor = max(5.0, min(weight / area, 30.0))
        inside = {bay: [e for (at, _), e in extra.items() if at == bay] for bay in split}
        for bay in split:
            d = next(shape["splits"][k] for k in shape["splits"] if k[:2] == bay)[0]
            spans[bay] = b["xs"][bay[0]] if d == "x" else b["ys"][bay[1]]
        worst = {key: max(r, key=lambda x: x["evenDead"] + x["evenLive"]) for key, r in {**rows, **inside}.items()}
        # A beam inside a room sags as a simple span: a quarter more than the wL²/10 of the others.
        need = {key: (spans[key], (w["evenDead"] + w["evenLive"]) * (1.25 if key in inside else 1.0), 0.0 if key in inside else me[key[0]])
                for key, w in worst.items()}
        auto = {key: _beam_size(*need[key]) for key in names}
    beam_out = []
    for key, name in names.items():
        within = key in inside
        fields = {"id": name, "span": spans[key], "b": size[key][0], "D": size[key][1], "auto": auto[key], "mine": name in mine,
                  "small": name in mine and not _beam_ok(size[key], *need[key]), "levels": inside[key] if within else rows[key]}
        if within:
            cuts = {k: v for k, v in shape["splits"].items() if k[:2] == key}
            beam_out.append({**fields, "bay": key, "cuts": [{"level": k[2], "dir": v[0], "share": v[1]} for k, v in sorted(cuts.items())],
                             "send": _simple_beam(size[key], spans[key], worst[key])})
        else:
            beam_out.append({**fields, "from": _ends(key)[0], "to": _ends(key)[1],
                             "send": _send_beam(b, key, levels[worst[key]["level"]], size[key], spans[key], worst[key], ductile, per_floor)})
    for c in columns:
        c["send"] = _send_column(b, c, ductile, per_floor)
        c["footing"]["send"] = _send_footing(b, c)
    slabs = [_slab(b, shape, bay, slab, per_m2) for bay in sorted(heights)]
    balconies = [_balcony(b, key, level, out, names[key]) for (key, level), out in sorted(shape["balconies"].items())]
    total = {"dead": sum(c["footing"]["dead"] for c in columns), "live": sum(c["footing"]["live"] for c in columns)}
    concrete = area * slab / 1000 + sum(m["span"] * m["b"] / 1000 * (m["D"] - slab) / 1000 * len(m["levels"]) for m in beam_out) \
        + sum((c["size"] / 1000) ** 2 * (c["height"] * len(c["storeys"]) + b["footDepth"]) for c in columns) \
        + sum(x["out"] * x["length"] * x["D"] / 1000 for x in balconies)
    return {"slab": slab, "slabs": slabs, "beams": beam_out, "columns": columns, "balconies": balconies,
            "earthquake": _quake(b, weight, sum(b["xs"]), sum(b["ys"])),
            "total": {**total, "area": area, "perArea": (total["dead"] + total["live"]) / area, "concrete": concrete},
            "warnings": _warnings(b, shape, columns, slab, beam_out), "assumptions": _assumptions(b, slab, shape)}


def _columns(b, rows, first, shape, size, spans, me, mine, ductile, sides) -> list[dict[str, Any]]:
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
        base = ({0: 0.0, 1: outer, 2: inner}[sum(shape["closed"](bay, 1) for bay in first[key])] * (h - depth / 1000) + TIE_BEAM) * span
        for end, (col, sign) in enumerate(zip(_ends(key), (1, -1))):
            deep[col] = max(deep.get(col, 0), depth)
            ground[col] = ground.get(col, 0.0) + base / 2
            for r in levels:
                to = at.setdefault(col, {}).setdefault(r["level"], {"dead": 0.0, "live": 0.0, "count": 0.0, "x": [], "y": []})
                for k in ("dead", "live", "count"):
                    to[k] += r[k + "Ends"][end]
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
        # The column goes on down to its footing.
        foot = {"dead": dead + ground[col] + CONCRETE * (side / 1000) ** 2 * b["footDepth"], "live": live}
        net = max(b["sbc"] - EARTH * b["footDepth"], 0.2 * b["sbc"])  # the footing and the earth on it press on the soil too
        need = math.sqrt((foot["dead"] + live) / net) * 1000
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


def _slab(b, shape, bay, depth, per_m2) -> dict[str, Any]:
    (i, j), tall = bay, shape["heights"][bay]
    # Hand over the piece with the longest short side; of equal ones, the one with the most load.
    level, p = max(((k, p) for k in range(1, tall + 1) for p in _panels(b, shape, bay, k)),
                   key=lambda kp: (round(min(kp[1][2], kp[1][3]), 6), sum(per_m2[(bay, kp[0])][:2]), kp[0]))
    x, y = p[2], p[3]
    held = lambda k: shape["heights"].get(k, 0) >= level  # noqa: E731
    # The slab carries on over an edge if another room, or the other half of this one, is behind it.
    left, right = p[0] > 0 or held((i - 1, j)), p[0] + x < b["xs"][i] - 1e-9 or held((i + 1, j))
    up, down = p[1] > 0 or held((i, j - 1)), p[1] + y < b["ys"][j] - 1e-9 or held((i, j + 1))
    # Neighbours across x share the edges that run along y.
    long_edges, short_edges = (left + right, up + down) if y >= x else (up + down, left + right)
    g, q, _ = per_m2[(bay, level)]
    kinds = {k: per_m2[(bay, k)] for k in range(1, tall + 1)}
    floor = max((kinds[k] for k in range(1, tall)), key=lambda v: v[0] + v[1], default=None)
    return {"id": f"{node(i, j)}-{node(i + 1, j + 1)}", "bay": bay, "storeys": tall, "lx": min(x, y), "ly": max(x, y), "cut": len(_panels(b, shape, bay, level)) > 1,
            "floor": floor and {"dead": floor[0], "live": floor[1]}, "roof": {"dead": kinds[tall][0], "live": kinds[tall][1]},
            "send": {"type": "panel", "lx": _r(min(x, y)), "ly": _r(max(x, y)), "D": depth, "floorFinish": _r(g - CONCRETE * depth / 1000), "liveLoad": q,
                     "longEdges": str(int(long_edges)), "shortEdges": str(int(short_edges)), "cornersFree": "", "supportWidth": BEAMS[0][0], "fck": FCK, "fy": FY}}


def _balcony(b, key, level, out, name) -> dict[str, Any]:
    depth = _balcony_depth(out)
    length = b["xs"][key[1]] if key[0] == "x" else b["ys"][key[2]]
    # The slab page has no line load at the tip, so the railing is spread with the same moment: w L²/2 = P L.
    finish = FINISH + 2 * RAILING / out
    return {"id": f"{name}/b", "from": _ends(key)[0], "to": _ends(key)[1], "storey": level + 1, "out": out, "length": length, "D": depth,
            "dead": CONCRETE * depth / 1000 + FINISH + RAILING / out, "live": BALCONY_LIVE,
            "send": {"type": "cantilever", "lx": _r(out), "ly": _r(length), "D": depth, "floorFinish": _r(finish), "liveLoad": BALCONY_LIVE,
                     "supportWidth": BEAMS[0][0], "fck": FCK, "fy": FY}}


def _simple_beam(size, span, load) -> dict[str, Any]:
    return {"from": "loads", "span": _r(span), "b": size[0], "D": size[1], "sectionType": "rectangular", "dead": _r(load["evenDead"]),
            "live": _r(load["evenLive"]), "selfWeight": "yes", "torsion": "", "points": "0", "supportType": "simply_supported", "ductile": "",
            "supportWidth": BEAMS[0][0], "fck": FCK, "fy": FY}


def _send_beam(b, key, beams, size, span, load, ductile, per_floor) -> dict[str, Any]:
    spans, at = _line(key, b, beams)
    even = len(spans) >= 3 and min(spans) >= 0.85 * max(spans)  # what Tables 12 and 13 cover
    out = {"from": "loads", "span": _r(span), "b": size[0], "D": size[1], "sectionType": "rectangular", "dead": _r(load["plainDead"]),
           "live": _r(load["plainLive"]), "selfWeight": "yes", "torsion": "", "points": str(len(load["points"])), "supportType": "continuous" if even else "simply_supported",
           "ductile": "yes" if ductile and even else "",
           "supportWidth": _least_column(ductile), "fck": FCK, "fy": FY}
    for k, p in enumerate(load["points"], 1):
        out.update({f"p{k}Dead": _r(p["dead"]), f"p{k}Live": _r(p["live"]), f"p{k}At": _r(p["at"])})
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
            "myLive": text(m["yLive"]), "sbc": b["sbc"], "depth": b["footDepth"], "L": "", "B": "", "D": "", "quake": "", "eqAxial": "", "eqMx": "", "eqMy": ""}


def _warnings(b, shape, columns, slab, beams) -> list[str]:
    heights, closed = shape["heights"], shape["closed"]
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
        rooms = [sum(closed(bay, s) for bay in heights) for s in range(1, b["floors"] + 1)]
        if any(low < 0.5 * high for low, high in zip(rooms, rooms[1:])):
            out.append("An open floor under a floor with walls is a soft storey, the most common way buildings collapse in earthquakes. "
                       "It needs much stronger columns or concrete walls, designed by an engineer.")
        if len(set(heights.values())) > 1:
            out.append("Upper floors that are smaller than the ones below draw more earthquake force to the step. An engineer must check that.")
    if shape["balconies"]:
        out.append("A balcony hangs from its top bars. They must run back into the room for at least one and a half times its depth, and must not be pushed down while concrete is poured.")
    if b["footDepth"] > 3:
        out.append("Footings deeper than 3 m make the lowest columns long. An engineer must check them, and piles may cost less.")
    if b["sbc"] - EARTH * b["footDepth"] < 0.4 * b["sbc"]:
        out.append("Most of this soil's strength goes to carrying the earth above the footings. Ask for the soil strength at the depth you chose.")
    if slab >= 200:
        out.append("The slab is thick for these rooms. Splitting the widest room would make it thinner.")
    return out


def _assumptions(b, slab, shape) -> list[str]:
    wall = WALLS[b["walls"]]
    return [f"Slab {slab} mm, concrete M{FCK}. Beams and columns are the smallest usual size for their load and an estimated earthquake, by a first check. The design pages do the full checks.",
            f"Live load {USES[b['use']][1]:g} kN/m² on floors and {ROOF_LIVE:g} on the roof (IS 875-2). Finishes {FINISH:g} and {ROOF_FINISH:g} kN/m².",
            f"{wall[0]}, on every beam between columns, with no deduction for doors and windows. Walls with no beam below are spread over the slab.",
            "Each beam gives half its load to each column. Stairs, water tanks, lifts and wind are not included yet.",
            f"Footings {b['footDepth']:g} m deep. Safe soil pressure {b['sbc']:g} kN/m² must come from a soil report."]


# ---- Suggestions ----

def ideas(b: dict[str, Any]) -> list[dict[str, Any]]:
    """Changes that save concrete or make the building safer. Each has the
    form fields it would set, already tried with loads()."""
    now = loads(b)
    shape, top = _shape(b), now["total"]["concrete"]
    sizes = b.get("sizes") or {}
    out = []
    rough = [m for m in now["beams"] + now["columns"] if m["small"]]
    if rough:
        names = {m["id"] for m in rough}
        out.append({"title": f"Use the automatic size for {', '.join(sorted(names))}", "set": {"sizes": {k: v for k, v in sizes.items() if k not in names}},
                    "why": "The size chosen by hand is too small for the load, so it could crack or fail."})
    # An extra beam across the biggest rooms, so the whole slab can be thinner.
    short = {bay: max(min(p[2], p[3]) for k in range(1, tall + 1) for p in _panels(b, shape, bay, k)) for bay, tall in shape["heights"].items()}
    best = None
    for part in (0.95, 0.8, 0.65):
        cuts = [[i, j, s, "x" if b["ys"][j] >= b["xs"][i] else "y", 0.5] for (i, j), v in short.items() if v > part * max(short.values()) and v >= 3
                for s in range(1, shape["heights"][(i, j)] + 1) if (i, j, s) not in shape["splits"]]
        if not cuts:
            continue
        tried = {"splits": [*(b.get("splits") or []), *cuts]}
        r = loads({**b, **tried})
        saved = top - r["total"]["concrete"]
        if r["slab"] < now["slab"] and saved > 0.02 * top and (best is None or saved > best[0]):
            best = (saved, tried, r, sorted({(c[0], c[1]) for c in cuts}))
    if best:
        saved, tried, r, where = best
        rooms = ", ".join(f"{node(*bay)}-{node(bay[0] + 1, bay[1] + 1)}" for bay in where)
        out.append({"title": f"Put an extra beam across {'room' if len(where) == 1 else 'rooms'} {rooms}", "set": tried,
                    "why": f"One slab thickness is used everywhere, and the widest room sets it. With a beam across it the slab goes from {now['slab']} to {r['slab']} mm. "
                           f"That saves about {saved:.0f} m³ of concrete ({100 * saved / top:.0f}%), and the building gets lighter, so the earthquake push is smaller too. "
                           "The beam needs no columns. It shows below the ceiling, so put a wall under it if you can."})
    big = {m["id"] for m in now["beams"] if m["mine"] and m["b"] * m["D"] > 1.4 * m["auto"][0] * m["auto"][1]} \
        | {c["id"] for c in now["columns"] if c["mine"] and c["size"] ** 2 > 1.4 * c["auto"] ** 2}
    if big:
        tried = {"sizes": {k: v for k, v in sizes.items() if k not in big}}
        saved = top - loads({**b, **tried})["total"]["concrete"]
        if saved > 0.05:
            out.append({"title": f"Use a smaller size for {', '.join(sorted(big))}", "set": tried,
                        "why": f"The size chosen by hand is much bigger than the load needs. The automatic size saves about {saved:.1f} m³ of concrete."})
    far = [o for o in b.get("balconies") or [] if o[4] > 1.5]
    if far:
        out.append({"title": "Make the balconies 1.5 m deep at most", "set": {"balconies": [[*o[:4], min(o[4], 1.5)] for o in b["balconies"]]},
                    "why": "A balcony is held on one side only, so its bending grows with the square of its depth: 2 m bends almost twice as much as 1.5 m."})
    if (b.get("footDepth") or 1.5) < 1:
        out.append({"title": "Take the footings down to 1.5 m", "set": {"footDepth": 1.5},
                    "why": "Soil near the surface swells when wet and shrinks when dry. Deeper footings stand on steadier soil."})
    return out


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
