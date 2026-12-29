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
- bumps [dir, i, j, s, out]: the room of storey s goes on `out` m past its outer
  beam, inside walls: a step in the outside wall too small for columns of its
  own. The slabs under and over it stick out like balconies, and the lower one
  carries the wall at its edge.
- slants [corner, i, j, p, q, s]: storey s goes on over the triangle inside cells i, j to p, q, whose corner
  ("tl", "tr", "bl" or "br") is cut off by a slanted outside wall. These cells are otherwise empty. The slab
  is a triangle on the two straight beams behind it and on a slanted beam from column to column, see _slants.
- footDepth (m): ground to the underside of the footings or pile caps.
- edges [left, top, right, bottom]: m of free ground outside the faces of the
  outermost columns, None where nothing is in the way. Footings stay inside.
- heights [s, m]: storeys that are not storeyHeight tall.
- goneColumns [i, j, s]: the column stops below storey s (1: no column at all).
  The beams in line there run on as one, and beams that cross rest on it.
  goneBeams [dir, i, j, s]: no beam under the slab over storey s, so one slab
  covers the cells on both sides. Any number of cells can be joined, as long as
  they form a rectangle. Both are refused, with the reason, where the frame
  could not stand it (_column_reason, _beam_reason). This is also how a layout
  that is not a regular grid is described: see layout.py.
- wallOut, wallIn (mm): wall thicknesses, if not the usual ones. inner: how the
  inner walls are counted. They do not decide where beams go: "usual" and
  "many" spread an allowance over the floors, a number is metres of wall per m2
  of floor, "none" is an open hall, and "beams" (the default, for buildings
  saved before this existed) puts a wall on every inner beam line.
- sbcNet: "yes" if the typed sbc comes on top of the weight of the soil that is
  dug out, as most soil reports give it. Otherwise it is the whole pressure.
- soilKind, water (m below ground), sbcSource: see ground(). sbc may be left
  out if soilKind is known. soil may be "auto".
- layers, bores: what boreholes found (borehole.py), used for piles, the
  estimate of settlement (settle.py), the soil class and warnings.
  pilePull, pilePush: safe loads of one pile from the soil report, like pileSafe.
- ties: beams in the ground (tie_beams.py). "auto" puts one wherever a wall, the
  earthquake zone or the soil asks for it, "all" between all neighbours, "own"
  only where tieSet says so. tieSet [dir, i, j, on]: added (1) or left out (0) by
  hand. sizes holds "A1-B1/t".
- tanks [i, j, litres, kind]: a water tank (tank.py) on the roof of this cell's room, "plastic" or "concrete". litres 0: a day's water.
- wind (basic speed, m/s), site (wind.SITES), cyclone ("yes" or "no": within 60 km of a cyclone coast): see wind.py.
- lifts [i, j, end, side, people, walls, count, at]: a lift (lift.py) in the room of this cell, from the ground to the
  room's top floor. end: the wall behind it; its door is opposite. people 0: the usual size.
  The last three may be left out: "brick" or "concrete" walls, how many lifts stand side by side in one well,
  and as for stairs m from the left or top wall of the room to the opening (None: the corner that side says).
- stairs [i, j, s, kind, end, side, width, landing, at]: a stair (stairs.py) from the
  floor of storey s to the next one, in the room with cell i, j. end: the wall
  with the half-way landing (dog-legged) or the foot (straight), "top", "bottom",
  "left" or "right". side: 0 for the corner nearer the top left, else 1. width
  and landing in m, 0 for automatic. The slab over storey s gets an opening,
  and a beam where the floor goes on behind it. Refused, with the reason, where
  it does not fit (_stairs).
- fck, fy: materials. sizes may hold "slab": [thickness].
- least: smallest automatic sizes, from building_design.py when a full design
  asks for more than the first check here.

Columns always reach the ground, so each bay is described by how many storeys
of frame it has. Level k is the slab over storey k. Where the storey above has
no frame, that slab is a roof.

Load path
- Slab: own weight, finishes and live load (IS 875-2 Table 1; no reduction for
  many floors, on the safe side).
- Beam: designed as continuous, as beams cast with their columns are. IS 456
  Tables 12 and 13 need three similar spans; for other lines the load is raised
  so that the tables cover the largest possible moments (_raise_load).
- Beam loads: the slab at 45 degree lines (IS 456 Cl. 24.5), walls without any
  deduction for doors and windows, own weight.
- Sizes: the smallest usual beam and column that carry the load, with the
  earthquake moments of a portal frame. Rules of thumb for bending and shear;
  the design pages do the full checks.
- Column: half of every beam that meets it. Continuity moves some load to the
  first inner columns; frame.py works out how much.
- Footing: the lowest column plus the ground floor walls and the beams in the
  ground that carry them.
  The ground floor slab rests on the soil.
- Earthquake: IS 1893 static method on the dead load and part of the live load
  (Table 10), none on the roof.
"""

from __future__ import annotations

import math
import re
from typing import Any

import bearing
import borehole
import ground_view
import earthquake as quake
import core_wall
import lift
import stairs
import tank
import tie_beams
import wind
from limits import range_errors
from load_path import slab_share

FCK, FY = 25, 500
CONCRETE = 25.0
FINISH, ROOF_FINISH, ROOF_LIVE = 1.5, 2.0, 1.5  # kN/m2; the roof has waterproofing and people can walk on it
PARAPET = 1.0  # m
BALCONY_LIVE, RAILING = 3.0, 1.0  # kN/m2 for homes (IS 875-2 Table 1; at least 4 for all other uses) and kN/m along the edge
BALCONY_EDGE = 1.5  # kN/m, people along the outer edge instead of all over it (IS 875-2 Table 1)
BALCONY = (0.5, 2.5)  # m; each one may have a lower limit, see _balcony_limit
BUMP = (0.3, 2.0)  # m, as above, for a slab that carries a wall at its edge
SPLIT = (0.08, 0.92)
CORNERS = ("tl", "tr", "bl", "br")
SLANT_LONGEST, SLANT_FLAT = 7.0, 0.35  # m, a slanted beam; shorter over longer leg of the triangle, or its corners are too sharp for bars
LONGEST, WIDEST = 9.0, 6.0  # m: beam past a grid point without a column, short side of a slab over several cells
EARTH = 20.0  # kN/m3, footing and backfill together
MAX_BAYS = 16  # grid lines need not all carry columns
USES = {  # kN/m2, IS 875-2 Table 1
    "home": ("Home", 2.0), "office": ("Office", 4.0), "shop": ("Shop", 4.0), "school": ("School", 3.0), "hospital": ("Hospital wards", 2.0)}
WALLS = {  # name, kN/m3 (IS 875-1:2026 has 19.25 for brick and 9.1 to 11.1 for walls of autoclaved blocks), usual thickness outside and inside (mm)
    "brick": ("Brick", 20.0, 230, 115), "block": ("Light block", 11.0, 200, 100), "none": ("No", 0.0, 0, 0)}
PLASTER = 0.6  # kN/m2, both faces
INNER = {"usual": 1 / 3, "many": 0.5}  # m of wall per m2 of floor; a third is the least IS 875-2 Cl. 3.1.2 allows for walls not placed yet
SAND = ("gravel", "sand", "looseSand", "unknown")  # weaker under water
GROUND = {  # name, kN/m2 to assume without a report (low end of IS 1904), soil type for earthquakes
    "unknown": ("Soil not known", 100, "soft"), "rock": ("Rock", 440, "hard"), "gravel": ("Gravel", 245, "medium"), "sand": ("Firm sand", 245, "medium"),
    "looseSand": ("Loose or fine sand", 100, "soft"), "stiffClay": ("Stiff clay", 245, "medium"), "clay": ("Ordinary clay", 150, "soft"),
    "softClay": ("Soft clay", 100, "soft"), "blackCotton": ("Black cotton soil", 50, "soft"), "fill": ("Filled ground", 50, "soft")}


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
    for k in ("floors", "storeyHeight", *(() if b.get("soilKind") else ("sbc",))):
        if b.get(k) is None:
            err(k, "Needed")
    for _, h in b.get("heights") or []:
        e += range_errors("building", {"storeyHeight": h})
    if b.get("floors") is not None and b["floors"] != int(b["floors"]):
        err("floors", "Use a whole number")
    for k, known in (("use", USES), ("walls", WALLS), ("zone", quake.ZONE_FACTOR), ("soil", (*quake.SOIL, "auto")), ("soilKind", (*GROUND, None)),
                     ("foot", ("auto", "single", "x", "y", "raft", "pile", "aim", None)), ("ties", ("auto", "all", "own", None)), ("feet", ("held", "soil", None)), ("footSizes", ("own", "few", None)), ("sbcSource", ("report", "own", "layers", None)), ("sbcNet", ("yes", "no", None)), ("wind", (*wind.SPEEDS, None)), ("site", (*wind.SITES, None)), ("cyclone", ("yes", "no", None)), ("inner", ("beams", "none", *INNER, None))):
        if b.get(k) not in known and not (k == "inner" and _number(b[k]) is not None):
            err(k, "Choose one from the list")
    if b.get("foot") in ("pile", "aim") and b.get("soilKind") == "rock":
        err("foot", "Rock carries footings well, so piles are not worked out for it. Choose another kind of footing")
    for k in ("pileSafe", "pilePull", "pilePush"):
        if b.get(k) is not None and (b.get("pileDia") is None or b.get("pileLength") is None):
            err(k, "Type the width and length of the pile this load belongs to")
    if b.get("layers"):
        for message in borehole.problems(b["layers"]):
            err("layers", message)
    if len(b.get("bores") or []) > 19:
        err("layers", "Use at most 20 boreholes")
    for k, o in enumerate(b.get("bores") or [], 2):
        for message in borehole.problems(o["layers"]):
            err("layers", f"{o.get('name') or f'Borehole {k}'}: {message}")
        if o.get("water") is not None and not 0 <= o["water"] <= 50:
            err("layers", f"{o.get('name') or f'Borehole {k}'}: the ground water must be 0 to 50 m down")
    for o in b.get("stairs") or []:
        if len(o) > 8 and o[8] is not None and not 0 <= o[8] <= 100:
            err("stairs", "Give the place of the stair as m from the wall of its room")
        if o[3] not in stairs.KINDS or o[4] not in _ENDS or not (o[6] == 0 or 0.6 <= o[6] <= 4) or not (o[7] == 0 or 0.6 <= o[7] <= 4):
            err("stairs", "A stair can be 0.6 to 4 m wide, with a landing of 0.6 to 4 m")
    for o in b.get("lifts") or []:
        if o[2] not in _ENDS or o[4] not in (0, *lift.WELLS) or (len(o) > 5 and o[5] not in core_wall.KINDS) or (len(o) > 6 and not 1 <= o[6] <= lift.MOST):
            err("lifts", f"A lift can be for {', '.join(map(str, lift.WELLS))} people, with brick or concrete walls, and at most {lift.MOST} stand side by side")
        if len(o) > 7 and o[7] is not None and not 0 <= o[7] <= 100:
            err("lifts", "Give the place of the lift as m from the wall of its room")
    for o in b.get("tanks") or []:
        if o[3] not in tank.KINDS or o[2] not in (0, *tank.KINDS[o[3]]):
            err("tanks", "Choose the size and kind of the tank from the list")
    for name, size in (b.get("sizes") or {}).items():
        rows = range_errors("building", dict(zip(("slab",) if name == "slab" else ("beamB", "beamD") if "-" in name else ("columnSide",), size)))
        if "-" not in name and name != "slab" and len(size) == 2:  # a rectangular column: across and down the plan
            rows += range_errors("building", {"columnSide": size[1]})
        e += [{"field": "sizes", "message": f"{name}: {r['message']}"} for r in rows]
    if b.get("edges") and (len(b["edges"]) != 4 or any(v is not None and not 0 <= v <= 5 for v in b["edges"])):
        err("edges", "The free ground outside the columns can be 0 to 5 m")
    for o in b.get("splits") or []:
        if o[3] not in ("x", "y") or not SPLIT[0] <= o[4] <= SPLIT[1]:
            err("splits", "A split must be inside the room")
    for o in b.get("balconies") or []:
        if not BALCONY[0] <= o[4] <= BALCONY[1]:
            err("balconies", f"A balcony can be {BALCONY[0]:g} to {BALCONY[1]:g} m deep")
    for o in b.get("slants") or []:
        if o[0] not in CORNERS or not (0 <= o[1] <= o[3] < len(b.get("xs") or []) and 0 <= o[2] <= o[4] < len(b.get("ys") or [])):
            err("slants", "A slanted wall must cut off a corner of the plan")
    for o in b.get("bumps") or []:
        if not BUMP[0] - 1e-9 <= o[4] <= BUMP[1] + 1e-9:
            err("bumps", f"A room can stick out {BUMP[0]:g} to {BUMP[1]:g} m past its beam without columns")
    if not e and not _heights(b):
        err("off", "Leave at least one room")
    return e


def _number(v) -> float | None:
    """Metres of inner wall per m2, if that is how they are counted."""
    try:
        return v if 0 <= (v := float(v)) <= 2 else None
    except (TypeError, ValueError):
        return None


def balcony_live(b, out: float) -> tuple[float, float]:
    """kN/m2 of people on a balcony: for the beam that holds it, and for its own bending, where a line of
    people along the edge bends a balcony of less than 1 m more than a full one."""
    all_over = BALCONY_LIVE if b["use"] == "home" else max(USES[b["use"]][1], 4.0)
    return all_over, max(all_over, 2 * BALCONY_EDGE / out)


def wall_weights(b) -> tuple[float, float]:
    """kN per m2 of outer and inner wall, with plaster."""
    _, density, out, inside = WALLS[b["walls"]]
    return tuple(density * (b.get(k) or usual) / 1000 + PLASTER if density else 0.0 for k, usual in (("wallOut", out), ("wallIn", inside)))


def ground(b) -> dict[str, Any]:
    """The soil pressure and soil type to design with, and where they come from."""
    kind = b.get("soilKind")
    name, usual, shakes = GROUND[kind or "unknown"]
    out = {"kind": kind, "name": name, "sbc": b.get("sbc"), "source": b.get("sbcSource") or "own", "soil": shakes if b["soil"] == "auto" else b["soil"], "why": ""}
    if b["soil"] == "auto" and (found := ground_view.site(b))["soil"]:
        out["soil"] = found["soil"]
    if out["source"] == "layers":
        got = bearing.value(b)
        if got and not got["why"]:
            out.update(sbc=got["sbc"], why=f"Estimated from the soil layers (IS 6403, safety factor {bearing.SAFETY:g}, and IS 1904 for sinking).")
            return out
        # Boreholes made for footings often end too early for a slab as wide as the building.
        feet = bearing.value({**b, "foot": None}) if got and not got.get("weak") and b.get("foot") == "raft" else None
        if feet and not feet["why"]:
            out.update(sbc=feet["sbc"], why=f"Estimated from the soil layers for footings, and used for the slab too: {got['why']} For a slab under everything the boreholes must go deeper.")
            return out
        out["source"], out["why"] = "own", got["why"] if got else "No checked soil layers to work it out from."
    if out["sbc"] is not None and b.get("sbcNet") == "yes":
        typed, dug = out["sbc"], bearing.dug_out(b)
        out.update(sbc=round(typed + dug), typed=typed, why=f"{typed:g} kN/m² on top of the weight of the soil that is dug out, {dug:.0f} kN/m² at {b.get('footDepth') or 1.5:g} m, makes {typed + dug:.0f} kN/m² in total.")
    if out["sbc"] is None:
        no = out["why"] and out["why"] + " "
        deep, water = b.get("footDepth") or 1.5, borehole.highest(b)
        # IS 6403 Cl. 5.1.2.4: half at the footing or above it, no effect one footing width (about 2 m) below.
        part = 1.0 if water is None or kind not in SAND else min(max(0.5 + 0.25 * (water - deep), 0.5), 1.0)
        out.update(sbc=max(round(usual * part), 50), source="assumed", why=f"{no}{name}: {usual} kN/m² is a careful value from an older edition of IS 1904; the newer ones ask for a calculation instead"
                   + (f", cut to {part:.0%} because water is near the footings." if part < 1 else "."))
    return out


def _settle(b) -> dict[str, Any]:
    """The inputs with everything that was left open filled in."""
    other = {int(s): h for s, h in b.get("heights") or []}
    b = {**b, "footDepth": b.get("footDepth") or 1.5, "fck": b.get("fck") or FCK, "fy": b.get("fy") or FY, "inner": b.get("inner") or "beams"}
    base = ground(b)
    return {**b, "water": borehole.highest(b), "ground": base, "sbc": base["sbc"], "soil": base["soil"], "wall": wall_weights(b), "least": b.get("least") or {},
            "tall": [other.get(s, b["storeyHeight"]) for s in range(1, int(b["floors"]) + 1)]}


def _spread_walls(b, clear) -> float:
    """kN/m2 for inner walls that are not placed on beams."""
    line = b["wall"][1] * clear
    if b["inner"] in ("beams", "none") or not line:
        return 0.0
    share = INNER.get(b["inner"]) or _number(b["inner"])
    return max(line * share, 1.0) if share else 0.0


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
    bumps: dict[tuple, float] = {}  # where the slab over storey `level` carries the wall of the room that sticks out above it
    roofs = set()
    for d, i, j, s, out in b.get("bumps") or []:
        sides = ((i, j - 1), (i, j)) if d == "x" else ((i - 1, j), (i, j))
        if sum(has(*bay, s) for bay in sides) != 1:
            continue
        for level in (s - 1, s):
            if level >= 1 and sum(has(*bay, level) for bay in sides) == 1:  # else it stands on the floor beside it
                at = ((d, i, j), level)
                balconies[at] = max(out, balconies.get(at, 0.0))
                if level < s:
                    bumps[at] = out
                else:
                    roofs.add(at)
    shape = {"bumps": bumps, "bumpRoofs": roofs, "stairs": {}, "trim": set(), "heights": heights, "closed": closed, "opened": opened, "balconies": balconies, "gone": {}, "noBeam": set(), "back": [], "room": {},
             "splits": {(i, j, s): (d, at) for i, j, s, d, at in b.get("splits") or [] if has(i, j, s)},
             "partitions": {(i, j, s): m for i, j, s, m in b.get("partitions") or [] if closed((i, j), s)}}
    shape["plan"] = {k: _beams(b, {bay for bay, tall in heights.items() if tall >= k}) for k in range(1, max(heights.values(), default=0) + 1)}
    asked: dict[int, list[tuple]] = {}
    for d, i, j, s in b.get("goneBeams") or []:
        if (d, i, j) in shape["plan"].get(s, {}) or s in shape["plan"]:
            asked.setdefault(s, []).append((d, i, j))
    out_of = {(i, j): s for i, j, s in b.get("goneColumns") or []}
    refused: dict[tuple, str] = {}
    for s in shape["plan"]:
        for key, why in _join_cells(b, shape, s, asked.get(s, []), out_of).items():
            refused.setdefault(key, why)
    shape["back"] += [f"Beam {_name(key)} is back: {why}" for key, why in refused.items()]
    for i, j, s in b.get("goneColumns") or []:
        why, way = _column_reason(b, shape, i, j, s)
        if why:
            shape["back"].append(f"Column {node(i, j)} is back: {why}")
        else:
            shape["gone"][(i, j)] = (s, way)
    _slants(b, shape)
    _stairs(b, shape)
    _lifts(b, shape)
    _tanks(b, shape)
    return shape


# ---- Slanted outside walls ----

def slant_ends(corner, i, j, p, q) -> tuple[tuple[int, int], ...]:
    """The grid points of the triangle: the ends of the slanted beam, the one with the smaller x first, and the square corner behind it."""
    left, right, up, down = i, p + 1, j, q + 1
    return {"tl": ((left, down), (right, up), (right, down)), "br": ((left, down), (right, up), (left, up)),
            "tr": ((left, up), (right, down), (left, down)), "bl": ((left, up), (right, down), (right, up))}[corner]


def _slants(b, shape) -> None:
    """Triangles of floor behind slanted outside walls. Fills shape["slants"], name -> the triangle and the
    levels of its slabs and walls, and shape["slantEdge"], (straight beam, level) -> the triangle beside it.

    The slab rests on all three sides. Each point of it leans on the nearest side, so the lines between
    the shares halve the corners and meet at one point, as far from every side as the radius of the circle
    inside, (a + c - long) / 2. Every side then gets that radius / 2 of slab for each metre."""
    shape.update(slants={}, slantEdge={})
    asked: dict[tuple, set[int]] = {}
    for *cells, s in b.get("slants") or []:
        asked.setdefault(tuple(cells), set()).add(s)
    top = max(shape["plan"], default=0)
    for cells, storeys in sorted(asked.items()):
        corner, i, j, p, q = cells
        one, two, square = slant_ends(*cells)
        a, c = sum(b["xs"][i:p + 1]), sum(b["ys"][j:q + 1])
        long, name = math.hypot(a, c), f"{node(*one)}-{node(*two)}/d"
        across, down = [("x", k, square[1]) for k in range(i, p + 1)], [("y", square[0], k) for k in range(j, q + 1)]
        walls, levels = {s for s in storeys if 1 <= s <= top}, set()
        why = f"it would be {long:.1f} m long. The most here is {SLANT_LONGEST:g} m." if long > SLANT_LONGEST + 1e-9 else None
        if min(a, c) / max(a, c) < SLANT_FLAT - 1e-9:
            why = "the corners of its slab would be too sharp."
        for k in sorted({s - n for s in walls for n in (0, 1)} - {0}):
            if any(shape["heights"].get((x, y), 0) >= k for x in range(i, p + 1) for y in range(j, q + 1)):
                if k in walls:
                    why = why or "there is already a room there."
                continue  # it stands on the floor below
            if not all(_has_beam(shape, key, k) and len(shape["plan"][k][key]) == 1 for key in across + down):
                why = why or "its slab needs a straight beam along both sides behind it."
            elif any(_missing(shape, col, k) for col in (one, two)):
                why = why or "the slanted beam needs a column at both ends."
            levels.add(k)
        if not walls or why:
            if why:
                shape["back"].append(f"The slanted beam {name[:-2]} was left out: {why}")
            continue
        shape["slants"][name] = {"id": name, "cells": cells, "from": one, "to": two, "square": square, "a": a, "c": c, "span": long, "radius": (a + c - long) / 2,
                                 "ways": {"x": a / long, "y": (c if two[1] > one[1] else -c) / long},
                                 # The way from the beam to the square corner behind it, across the beam.
                                 "inner": {"x": (1 if square[0] == max(one[0], two[0]) else -1) * c / long, "y": (1 if square[1] == max(one[1], two[1]) else -1) * a / long}, "levels": sorted(levels), "walls": sorted(walls),
                                 "slab": f"{node(i, j)}-{node(p + 1, q + 1)}/v"}
        for key in across + down:
            for k in levels:
                shape["slantEdge"][(key, k)] = name
                for hung in ("balconies", "bumps"):
                    shape[hung].pop((key, k), None)


def _slant_area(b, one, level, slab, clear) -> tuple[float, float, float]:
    """Dead and live load on the triangle, kN/m2, and the live part that counts in an earthquake, as in _area_load."""
    roof = level + 1 not in one["walls"]
    g = CONCRETE * slab / 1000 + (ROOF_FINISH if roof else FINISH + _spread_walls(b, clear))
    q = ROOF_LIVE if roof else USES[b["use"]][1]
    return g, q, 0.0 if roof else q


def _slant_edge(load, one) -> dict[str, float]:
    """What the triangle gives each of its sides, kN/m: the true average, and an even load with at least the same moment.
    The load rises to load x radius. A triangle of load with its peak in the middle has 2/3 of that as its even load, and off the middle less."""
    g, q, c = (v * one["radius"] for v in load)
    return {"dead": g / 2, "live": q / 2, "count": c / 2, "evenDead": g * 2 / 3, "evenLive": q * 2 / 3}


def cracks_in_twist(b, size) -> float:
    """kN.m: the twist at which a beam cracks, 0.33 sqrt(f'c) A²/p (ACI 318, with the cylinder strength as 0.8 fck).
    A beam that is twisted only because the slab or a joint turns with it cannot draw more: it cracks, gives way and
    the slab carries the rest in its span. IS 456 Cl. 41.1 lets a designer leave such twist out altogether."""
    area, round_it = size[0] * size[1], 2 * (size[0] + size[1])
    return 0.33 * math.sqrt(0.8 * (b.get("fck") or FCK)) * area ** 2 / round_it / 1e6


def _slant_twist(load, one, wide) -> tuple[float, float]:
    """kN.m per metre, dead and live: how the slab on one side twists the slanted beam. As if the beam could not turn: the
    moment at the edge of a square plate held firmly all round, 0.0513 w side² with the side 2 r, all along the beam, and the load
    of the slab that hangs on the face of the beam, half its width off the middle."""
    r = one["radius"]
    return tuple(0.0513 * v * (2 * r) ** 2 + 2 / 3 * v * r * wide / 2000 for v in load[:2])  # type: ignore[return-value]


def _slant_loads(b, one, level, slab, size) -> dict[str, Any]:
    """The loads on a slanted beam, in the form of _beam_loads. It gives half to each end."""
    span, depth = one["span"], size[1] / 1000
    clear = b["tall"][level] - depth if level + 1 in one["walls"] else 0.0
    area = _slant_area(b, one, level, slab, clear)
    e = _slant_edge(area, one)
    outer, inner = b["wall"]
    wall = outer * clear if clear else inner * PARAPET
    own = CONCRETE * size[0] / 1000 * (size[1] - slab) / 1000
    out = {"level": level, "wall": wall, "own": own, "roof": not clear, "points": [], "evenDead": e["evenDead"] + wall, "evenLive": e["evenLive"],
           "src": _sources([("slab", one["slab"], e["dead"] * span, e["live"] * span), ("wall", "", wall * span, 0.0), ("own", "", own * span, 0.0)])}
    out.update(plainDead=out["evenDead"], plainLive=out["evenLive"])
    twist, most = [v * span / 2 for v in _slant_twist(area, one, size[0])], cracks_in_twist(b, size)  # kN.m at each end
    share = min(1.0, most / max(1.5 * sum(twist), 1e-9))
    out.update(twistDead=share * twist[0], twistLive=share * twist[1])
    for k in ("dead", "live", "count"):
        out[k] = (e[k] + (wall + own if k == "dead" else 0.0)) * span
        out[k + "Ends"] = (out[k] / 2, out[k] / 2)
    return out


def _slant_slab(b, one, slab) -> dict[str, Any]:
    """The triangle as a slab for the design page. A slab on simple supports round a circle of radius r needs
    w r²/6 each way at failure, whatever its shape, and so does the square of side 2 r. The square stands for it."""
    kinds = {k: _slant_area(b, one, k, slab, b["tall"][k] - slab / 1000 if k + 1 in one["walls"] else 0.0) for k in one["levels"]}
    say = lambda v: {"dead": v[0], "live": v[1]} if v else None  # noqa: E731
    floor = next((v for k, v in kinds.items() if k + 1 in one["walls"]), None)
    roof = next((v for k, v in kinds.items() if k + 1 not in one["walls"]), None)
    g, q, _ = max(kinds.values(), key=lambda v: v[0] + v[1])
    side = _r(2 * one["radius"])
    return {"id": one["slab"], "bay": one["cells"][1:3], "areas": [], "triangle": [one["from"], one["to"], one["square"]], "area": one["a"] * one["c"] / 2, "levels": one["levels"],
            "lx": min(one["a"], one["c"]), "ly": max(one["a"], one["c"]), "cut": False, "floor": say(floor), "roof": say(roof) or say(floor),
            "send": {"type": "panel", "lx": side, "ly": side, "D": slab, "floorFinish": _r(g - CONCRETE * slab / 1000), "liveLoad": q, "longEdges": "0", "shortEdges": "0",
                     "cornersFree": "", "supportWidth": BEAMS[0][0], "fck": b["fck"], "fy": b["fy"]}}


# ---- Stairs ----

_ENDS = ("top", "bottom", "left", "right")
_OPPOSITE = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}


def _stairs(b, shape) -> None:
    """Fit the stairs into their rooms. Fills shape["stairs"], (cell, storey) -> the
    stair and its opening; shape["trim"], the beams at the open side, which are also
    in shape["splits"]; and shape["onEdge"], (cell, level) -> what stairs put on the
    beams round the room."""
    shape.update(stairs={}, trim=set(), onEdge={}, landings=[])
    asked: dict[tuple, dict[int, list]] = {}
    for i, j, s, *how in b.get("stairs") or []:
        room = shape["room"].get(((i, j), s))
        if room:
            asked.setdefault(room[0], {})[s] = how
    for bay, storeys in sorted(asked.items()):
        # Storeys that follow each other hold one stair, all like the lowest.
        stacks: list[list[int]] = []
        for s in sorted(storeys):
            if stacks and s == stacks[-1][-1] + 1 and shape["room"].get((bay, s)) == shape["room"].get((bay, s - 1)):
                stacks[-1].append(s)
            else:
                stacks.append([s])
        for stack in stacks:
            why = _place(b, shape, bay, stack, storeys[stack[0]])
            if why:
                shape["back"].append(f"The stair in {_room_name(shape['room'][(bay, stack[0])])} was left out: {why}")


def _place(b, shape, bay, stack, how) -> str | None:
    kind, end, side, wide, landing, *place = how
    low, room = stack[0], shape["room"][(bay, stack[0])]
    width, height = _size(b, room)
    down = end in ("top", "bottom")  # the flights run down the plan
    along, across = (height, width) if down else (width, height)
    if low > 1 and shape["room"].get((bay, low - 1)) != room:
        return "the room under it has another size, so its foot would have nothing to stand on."
    if any((*bay, k) in shape["splits"] for k in ([low - 1] if low > 1 else []) + stack):
        return "the room has an extra beam. Take that out first."
    (i, j), (p, q) = room
    corners = {"top": ((i, j), (p + 1, j)), "bottom": ((i, q + 1), (p + 1, q + 1)), "left": ((i, j), (i, q + 1)), "right": ((p + 1, j), (p + 1, q + 1))}[end]
    if kind == "dog" and any(_missing(shape, c, k) for c in corners for k in stack):
        return "the half-way landing needs a column at both corners of its wall."
    try:
        got = stairs.layout(kind, [b["tall"][k - 1] for k in stack], along, across, b["use"], wide, landing)
    except stairs.NoRoom as exc:
        return str(exc)
    if got[0]["run"] < 0.5 or across < 1:
        return "the room is too small."
    zone, run, whole = got[0]["zone"], got[0]["run"], got[0]["whole"]
    start = stairs.spot(place[0] if place else None, side, zone, across)
    if abs(zone - (across - stairs.WALL)) < 1e-6:
        start, zone = 0.0, across  # from wall to wall
    share = run / along if end in ("top", "left") else 1 - run / along
    name = _room_name(room)
    waist = max(0, *(stairs.first_waist(g) for g in got), *b["least"].get(f"{name}/u", ()))
    beam = b["least"].get(f"{name}/l") or [230, max(_up(across * 1000 / 12, 50), 300)]
    open_side = _OPPOSITE[end]

    def edge(level, where, a, z, load) -> None:
        shape["onEdge"].setdefault((bay, level), []).append({"edge": where, "from": a, "to": z, **load})

    for g, s in zip(got, stack):
        near_far = stairs.reactions(g, waist, b["use"])
        at_floor, at_wall = ({k: v[n] for k, v in near_far.items()} for n in (0, 1))
        half = zone / 2 if kind == "dog" else zone
        per = lambda r: {"dead": r["dead"] / half, "live": r["live"] / half, "count": r["live"] / half}  # noqa: E731
        one = {"stair": g, "id": f"{name}/u", "room": room, "storey": s, "end": end, "side": int(bool(side)), "kind": kind, "waist": waist, "beam": list(beam), "start": start, "zone": zone, "run": run,
               "whole": whole, "corners": corners, "across": across, "atFloor": at_floor, "atWall": at_wall, "above": s + 1 in stack, "foot": None}
        # Upper flight on the floor above, lower flight on the floor it starts from.
        if kind == "dog":
            lower = (start, start + half) if not side else (start + half, start + zone)
            upper = (start + half, start + zone) if not side else (start, start + half)
            edge(s, open_side if whole else "trim", *upper, per(at_floor))
            if s > 1:
                edge(s - 1, open_side if whole else "trim", *lower, per(at_floor))
            own = CONCRETE * beam[0] / 1000 * (beam[1] - waist) / 1000
            total = {"dead": 2 * at_wall["dead"] + own * across, "live": 2 * at_wall["live"]}
            middle = (2 * at_wall["dead"] * (start + zone / 2) + own * across ** 2 / 2, 2 * at_wall["live"] * (start + zone / 2))
            far = {"dead": middle[0] / across, "live": middle[1] / across}
            for col, part in ((corners[0], {k: total[k] - far[k] for k in total}), (corners[1], far)):
                shape["landings"].append((col, s, {**part, "count": part["live"]}))
            one["landing"] = {"span": across, "dead": 2 * at_wall["dead"] / zone, "live": 2 * at_wall["live"] / zone, "own": own}
        else:
            edge(s, open_side if whole else "trim", start, start + zone, per(at_floor))
            if s > 1:
                edge(s - 1, end, start, start + zone, per(at_wall))
        if s == 1:
            one["foot"] = sum((at_floor if kind == "dog" else at_wall).values()) / half
        shape["stairs"][(bay, s)] = one
        if not whole:
            for k in ((s, s - 1) if kind == "dog" and s > 1 else (s,)):
                shape["splits"][(*bay, k)] = ("x" if down else "y", share)
                shape["trim"].add((*bay, k))
    return None


def _lifts(b, shape) -> None:
    """Fit the lifts into their rooms, beside or behind the stairs. A lift opens every floor like a stair does,
    so it goes into shape["stairs"] too, with "kind": "lift"."""
    for i, j, end, side, people, *more in b.get("lifts") or []:
        room = shape["room"].get(((i, j), 1))
        if room:
            why = _place_lift(b, shape, room, end, side, people or lift.usual(b["use"]), "concrete" in more[:1], *more[1:3])
            if why:
                shape["back"].append(f"The lift in {_room_name(room)} was left out: {why}")


def _behind(room, edge) -> list[tuple[int, int]]:
    """The cells on the other side of an edge of a room."""
    (i, j), (p, q) = room
    return {"top": [(x, j - 1) for x in range(i, p + 1)], "bottom": [(x, q + 1) for x in range(i, p + 1)],
            "left": [(i - 1, y) for y in range(j, q + 1)], "right": [(p + 1, y) for y in range(j, q + 1)]}[edge]


def _place_lift(b, shape, room, end, side, people, concrete=False, count=1, at=None) -> str | None:
    bay, storeys = room[0], range(1, shape["heights"][room[0]] + 1)
    top = storeys[-1]
    if top < 2:
        return "there is no floor above to go to."
    if any(shape["room"].get((bay, s)) != room for s in storeys):
        return "the room has another size on another floor."
    if any((bay, s) in shape["stairs"] for s in storeys):
        return "there is a stair or a lift in this room. Use the room beside it."
    if any((*bay, s) in shape["splits"] for s in storeys):
        return "the room has an extra beam. Take that out first."
    width, height = _size(b, room)
    down = end in ("top", "bottom")
    along, across = (height, width) if down else (width, height)
    try:
        got = lift.layout(people, along, across, count)
    except lift.NoRoom as exc:
        return str(exc)
    zone, run, whole, front = got["zone"], got["run"], got["whole"], _OPPOSITE[end]
    if whole and any(shape["heights"].get(c, 0) < s for s in storeys for c in _behind(room, front)):
        return "the lift takes the whole room, and its door would open to the outside."
    start = stairs.spot(at, side, zone, across)
    first = end in ("top", "left")
    share = run / along if first else 1 - run / along
    beside = {k: e for k, e in ((0, "left" if down else "top"), (1, "right" if down else "bottom")) if (start < 1e-6 if k == 0 else start + zone > across - 1e-6)}
    weight = lift.weights(got["kg"], count)
    name = f"{_room_name(room)}/e"
    thick = b["least"].get(name[:-1] + "w", core_wall.THICK[:1])[0] if concrete else 0

    def has(edge, s) -> float:
        """The wall that already stands on this edge of the room on storey s."""
        if s > top:
            return 0.0
        shut = [shape["closed"](c, s) for c in _behind(room, edge)]
        return b["wall"][0] if not any(shut) else b["wall"][1] if all(shut) and b["inner"] == "beams" else 0.0

    def edge(level, where, a, z, dead, live=0.0) -> None:
        shape["onEdge"].setdefault((bay, level), []).append({"edge": where, "from": a, "to": z, "dead": dead, "live": live, "count": 0.0})

    tall = [b["tall"][s] if s < top else max(got["over"] - b["tall"][top - 1], 0.0) for s in storeys]
    far = (0.0, run) if first else (along - run, along)
    for s, high in zip(storeys, tall):
        wall = lambda e: 0.0 if concrete and e != front else max(lift.WALL_WEIGHT - has(e, s + 1), 0.0) * high  # noqa: E731, B023
        # At the top hang the slab over the well, and the lift with its jolts: half on the beam behind, half on the one at the door.
        dead = (lift.COVER_DEAD * run + weight["still"] / zone) / 2 if s == top else 0.0
        live = (lift.COVER_LIVE * run + (weight["still"] + 2 * weight["load"]) / zone) / 2 if s == top else 0.0
        if not concrete:
            edge(s, end, start, start + zone, wall(end) + dead, live)
        edge(s, front if whole else "trim", start, start + zone, (wall(front) if whole else lift.WALL_WEIGHT * high) + dead, live)
        for e in beside.values():
            edge(s, e, *far, wall(e))
        shape["stairs"][(bay, s)] = {**got, "kind": "lift", "id": name, "room": room, "bay": bay, "end": end, "side": int(bool(side)), "start": start, "across": across,
                                     "sideWall": lift.WALL_WEIGHT * high if len(beside) < 2 and not concrete else 0.0, "up": tall[-1],
                                     "core": _core(b, got, thick, top, tall[-1], weight) if concrete else None}
        if not whole:
            shape["splits"][(*bay, s)] = ("x" if down else "y", share)
            shape["trim"].add((*bay, s))
    return None


def _core(b, got, thick, top, up, weight) -> dict[str, Any]:
    """Concrete walls of a lift: their own weight at every floor, and the half of the lift and of the slab over the well that rests on them, kN."""
    area = core_wall.section(*got["well"], thick)["area"]
    tall = [b["footDepth"] + b["tall"][0], *b["tall"][1:top]]
    own = [CONCRETE * area * h for h in tall]
    own[-1] += CONCRETE * area * up
    return {"thick": thick, "own": own, "hang": (lift.COVER_DEAD * got["run"] * got["zone"] + weight["still"]) / 2,
            "live": (lift.COVER_LIVE * got["run"] * got["zone"] + weight["still"] + 2 * weight["load"]) / 2, "area": area, "high": sum(tall) + up}


def _tanks(b, shape) -> None:
    """Water tanks on roofs. They stand on the two beams across the shorter way of the room, not on its slab."""
    shape["tanks"] = {}
    for i, j, litres, kind in b.get("tanks") or []:
        top = shape["heights"].get((i, j), 0)
        room = shape["room"].get(((i, j), top))
        if room:
            why = _place_tank(b, shape, room, top, litres, kind)
            if why:
                shape["back"].append(f"The tank on {_room_name(room)} was left out: {why}")


def _place_tank(b, shape, room, top, litres, kind) -> str | None:
    bay = room[0]
    (i, j), (p, q) = room
    if any(shape["heights"].get((x, y)) != top for x in range(i, p + 1) for y in range(j, q + 1)):
        return "part of this room has another floor on it."
    if bay in shape["tanks"]:
        return "there is a tank there already."
    if (bay, top) in shape["stairs"]:
        return "a stair or a lift comes out there. Use the room beside it."
    if (*bay, top) in shape["splits"]:
        return "the room has an extra beam. Take that out first, or use another room."
    width, height = _size(b, room)
    flat = width <= height  # it reaches across the plan
    span, across = (width, height) if flat else (height, width)
    try:
        one = tank.layout(litres or tank.usual(b["use"], sum(b["xs"][x] * b["ys"][y] * n for (x, y), n in shape["heights"].items())), kind, span, across)
    except tank.NoRoom as exc:
        return str(exc)
    start = (across - one["wide"]) / 2
    part = _moving(b)
    dead, live = one["dead"] / 2 / one["wide"], one["water"] / 2 / one["wide"]
    for edge in ("left", "right") if flat else ("top", "bottom"):
        shape["onEdge"].setdefault((bay, top), []).append({"edge": edge, "from": start, "to": start + one["wide"], "dead": dead, "live": live, "count": live / part})
    x, y = sum(b["xs"][:i]), sum(b["ys"][:j])
    rect = [x, y + start, x + width, y + start + one["wide"]] if flat else [x + start, y, x + start + one["wide"], y + height]
    shape["tanks"][bay] = {**one, "id": f"{_room_name(room)}/w", "bay": bay, "room": room, "level": top, "flat": flat, "rect": [round(v, 3) for v in rect]}
    return None


def _moving(b) -> float:
    """Share of the live load that moves with an earthquake, IS 1893 Table 10."""
    return 0.25 if USES[b["use"]][1] <= 3 else 0.5


def _beside_wall(one, width) -> float:
    """kN/m2 on the strip of floor beside a lift: the wall of the well stands on its edge, and at most 1 m of slab helps to carry it."""
    return one.get("sideWall", 0.0) / min(width, 1.0)


def _room_name(room) -> str:
    return f"{node(*room[0])}-{node(room[1][0] + 1, room[1][1] + 1)}"


def _strips(shape, room, level) -> list[tuple[float, float, float]]:
    """The floor on either side of a stair or lift, which spans along it: (from, to) across the room, and its span."""
    one = shape["stairs"].get((room[0], level))
    if not one or one["across"] - one["zone"] < 1e-6:
        return []
    return [(a, z, one["run"]) for a, z in ((0.0, one["start"]), (one["start"] + one["zone"], one["across"])) if z - a > 1e-6]


def _on_edges(b, shape, room, level, load) -> list[dict[str, Any]]:
    """Line loads (kN/m) that a stair and the floor beside it put on the beams round the room. load: _room_load's average."""
    here = shape["stairs"].get((room[0], level)) or shape["stairs"].get((room[0], level + 1))
    kind = ("lift" if here["kind"] == "lift" else "stair") if here else "tank"
    out = [{**e, "kind": kind} for e in shape["onEdge"].get((room[0], level), ())]
    for a, z, run in _strips(shape, room, level):
        one = shape["stairs"][(room[0], level)]
        half = dict(zip(("dead", "live", "count"), (v * run / 2 for v in load)))
        half["dead"] += one.get("sideWall", 0.0) * run / 2 / (z - a)
        out += [{"edge": e, "from": a, "to": z, "kind": "slab", **half} for e in (one["end"], _OPPOSITE[one["end"]] if one["whole"] else "trim")]
    return out


def _missing(shape, col, level) -> bool:
    """No column under this level here."""
    return col in shape["gone"] and level >= shape["gone"][col][0]


def _around(col) -> list[tuple[str, tuple, tuple]]:
    """The two beams that meet at a column, each way."""
    i, j = col
    return [("x", ("x", i - 1, j), ("x", i, j)), ("y", ("y", i, j - 1), ("y", i, j))]


def _join_cells(b, shape, s, asked, out_of) -> dict[tuple, str]:
    """Take out beams under the slab over storey s and find the rooms this leaves,
    as (first cell, last cell). Returns the beams that have to stay, with the reason."""
    refused, plan = {}, shape["plan"][s]
    cells = [bay for bay, tall in shape["heights"].items() if tall >= s]
    wanted: list[tuple] = []
    for key in asked:
        why = _beam_reason(b, shape, key, s, set(asked), out_of)
        if why:
            refused[key] = why
        else:
            wanted.append(key)
    while True:
        group = {bay: bay for bay in cells}

        def root(bay):
            while group[bay] != bay:
                bay = group[bay]
            return bay

        for key in wanted:
            one, two = (root(bay) for bay in plan[key])
            group[max(one, two)] = min(one, two)
        members: dict[tuple, list[tuple]] = {}
        for bay in cells:
            members.setdefault(root(bay), []).append(bay)
        bad = None
        for first, on in members.items():
            if len(on) == 1:
                continue
            low, high = (min(c[0] for c in on), min(c[1] for c in on)), (max(c[0] for c in on), max(c[1] for c in on))
            short = min(sum(b["xs"][low[0]:high[0] + 1]), sum(b["ys"][low[1]:high[1] + 1]))
            if len(on) != (high[0] - low[0] + 1) * (high[1] - low[1] + 1):
                why = "the slab without it would not be a rectangle, so its corner would have nothing to rest on."
            elif short > WIDEST + 1e-9:
                why = f"the slab would have to span {short:g} m both ways. The most here is {WIDEST:g} m."
            elif any((*bay, s) in shape["splits"] and bay != low for bay in on):
                why = "one of the rooms beside it has an extra beam that rests on it."
            else:
                continue
            bad = next(k for k in reversed(wanted) if root(plan[k][0]) == first), why
            break
        if not bad:
            break
        wanted.remove(bad[0])
        refused[bad[0]] = bad[1]
    for on in members.values():
        low, high = min(on), max(on)
        for bay in on:
            shape["room"][(bay, s)] = (low, high)
    # A beam with the same slab on both sides would hold up nothing.
    shape["noBeam"] |= {(key, s) for key, on in plan.items() if len(on) == 2 and root(on[0]) == root(on[1])}
    return refused


def _has_beam(shape, key, level) -> bool:
    return key in shape["plan"].get(level, {}) and (key, level) not in shape["noBeam"]


def _walk(b, shape, col, level, d, way) -> tuple[float, tuple[int, int], list[tuple[int, int]]]:
    """Along the beams from a grid point in direction d (way: -1 or 1) to where they end:
    the length, the point there, and the points without a column passed on the way."""
    length, passed = 0.0, []
    gaps = b["xs"] if d == "x" else b["ys"]
    while True:
        i, j = col
        key = (d, i, j) if way > 0 else (d, i - 1, j) if d == "x" else (d, i, j - 1)
        if not _has_beam(shape, key, level):
            return length, col, passed
        length += gaps[key[1] if d == "x" else key[2]]
        col = (i + way, j) if d == "x" else (i, j + way)
        if not (_missing(shape, col, level) and shape["gone"][col][1] == d):
            return length, col, passed
        passed.append(col)


def _column_reason(b, shape, i, j, s) -> tuple[str | None, str | None]:
    """Why this column cannot be left out from storey s up, or the direction of the beam that runs on past it."""
    plan, col = shape["plan"], (i, j)
    levels = [k for k in plan if any(key in plan[k] for _, *two in _around(col) for key in two)]
    if not levels or not 1 <= s <= max(levels):
        return "there is no column there.", None
    crosses = lambda at, k, d: any(_has_beam(shape, key, k) for way, *two in _around(at) if way != d for key in two)  # noqa: E731
    used = [k for k in levels if k >= s and any(_has_beam(shape, key, k) for _, *two in _around(col) for key in two)]
    if not used:  # no beam comes here
        return None, None
    ways, why = [], "it stands at a corner or an end, so no beam can run past it."
    for d, one, two in _around(col):
        if not all(_has_beam(shape, one, k) and _has_beam(shape, two, k) for k in used):
            continue
        longest, fine = 0.0, True
        for k in used:
            (before, start, left), (after, end, right) = _walk(b, shape, col, k, d, -1), _walk(b, shape, col, k, d, 1)
            longest = max(longest, before + after)
            # A beam that others rest on has to stand on columns itself.
            if any(crosses(at, k, d) for at in (col, *left, *right)) and (_missing(shape, start, k) or _missing(shape, end, k)):
                fine, why = False, "the beam that would take over does not stand on columns at both ends."
            other = "y" if d == "x" else "x"
            if crosses(col, k, d) and any(crosses(at, k, other) for way in (-1, 1) for at in _walk(b, shape, col, k, other, way)[2]):
                fine, why = False, "the column next to it is already out, so the beams would have nothing to rest on."
        if fine and longest > LONGEST + 1e-9:
            fine, why = False, f"one beam would have to span {longest:g} m. The most here is {LONGEST:g} m."
        if fine:
            ways.append((longest, d))
    return (None, min(ways)[1]) if ways else (why, None)


def _beam_reason(b, shape, key, s, asked, out_of) -> str | None:
    """Why there must be a beam here under the slab over storey s."""
    d = key[0]
    rooms = shape["plan"].get(s, {}).get(key, [])
    if len(rooms) != 2:
        return "a beam at the edge holds up the slab and the outside wall."
    if sum(shape["closed"](bay, s + 1) for bay in rooms) == 1:
        return "an outside wall stands on it."
    if b["zone"] != "II":
        for end in _ends(key):
            _, one, two = next(w for w in _around(end) if w[0] == d)
            if out_of.get(end, s + 1) > s and not any(k in shape["plan"][s] and k not in asked for k in (one, two)):
                return f"it is the only beam that holds column {node(*end)} in that direction, and an earthquake pushes both ways."
    return None


def _frame(shape, level) -> dict[tuple, list[tuple[tuple, list[tuple[int, int]]]]]:
    """The beams under slab `level`, each as the pieces between grid lines that
    it covers. A beam of one piece is (dir, i, j); a longer one (dir, i, j, pieces)."""
    on = {key: bays for key, bays in shape["plan"][level].items() if (key, level) not in shape["noBeam"]}
    passes = lambda col, d: _missing(shape, col, level) and shape["gone"][col][1] == d  # noqa: E731
    out = {}
    for key in on:
        (d, i, j), pieces = key, []
        before = (d, i - 1, j) if d == "x" else (d, i, j - 1)
        if passes((i, j), d) and before in on:
            continue  # part of the beam that starts further back
        while (d, i, j) in on:
            pieces.append(((d, i, j), on[(d, i, j)]))
            i, j = (i + 1, j) if d == "x" else (i, j + 1)
            if not passes((i, j), d):
                break
        out[key if len(pieces) == 1 else (*key, len(pieces))] = pieces
    return out


def _carriers(b, frame) -> dict[tuple[int, int], tuple[tuple, float]]:
    """Each grid point that a beam runs past -> that beam and how far along it, m."""
    out = {}
    for key, pieces in frame.items():
        at = 0.0
        for piece, _ in pieces[:-1]:
            at += _length(b, piece)
            out[_ends(piece)[1]] = key, at
    return out


def _length(b, key) -> float:
    d, i, j = key[:3]
    gaps, at = (b["xs"], i) if d == "x" else (b["ys"], j)
    return sum(gaps[at:at + _pieces(key)])


def _pieces(key) -> int:
    return key[3] if len(key) > 3 else 1


def _name(key) -> str:
    return "-".join(node(*e) for e in _ends(key))


def _size(b, room) -> tuple[float, float]:
    """Width and height (m) on the plan of a room given by its first and last cell."""
    (i, j), (p, q) = room
    return sum(b["xs"][i:p + 1]), sum(b["ys"][j:q + 1])


def _panels(b, shape, room, level) -> list[tuple[float, float, float, float]]:
    """The slab of a room as (x, y, width, length), cut by an extra beam."""
    x, y = _size(b, room)
    cut = shape["splits"].get((*room[0], level))
    if not cut:
        return [(0.0, 0.0, x, y)] if (room[0], level) not in shape["stairs"] else []
    d, at = cut
    one = shape["stairs"].get((room[0], level))
    if one:  # only the floor behind the beam at the open side
        far = one["end"] in ("top", "left")
        if d == "x":
            return [(0.0, y * at, x, y * (1 - at)) if far else (0.0, 0.0, x, y * at)]
        return [(x * at, 0.0, x * (1 - at), y) if far else (0.0, 0.0, x * at, y)]
    return [(0.0, 0.0, x, y * at), (0.0, y * at, x, y * (1 - at))] if d == "x" else [(0.0, 0.0, x * at, y), (x * at, 0.0, x * (1 - at), y)]


def _rooms(shape, level) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    return sorted({room for (_, k), room in shape["room"].items() if k == level})


def _even_gaps(b, frames) -> dict[str, list[float]]:
    """The gaps between columns each way. Where columns are not on a regular grid,
    equal gaps as long as the beams are on average."""
    out = {"x": b["xs"], "y": b["ys"]}
    if any(len(frame) < len(beams) for frame, beams in frames):
        for d, gaps in list(out.items()):
            spans = [_length(b, key) for frame, _ in frames for key in frame if key[0] == d]
            n = max(round(sum(gaps) / (sum(spans) / len(spans))), 1)
            out[d] = [sum(gaps) / n] * n
    return out


def _slab_auto(b, shape) -> int:
    short = max([min(p[2], p[3]) for k in shape["plan"] for room in _rooms(shape, k) for p in _panels(b, shape, room, k)]
                + [strip[2] for k in shape["plan"] for room in _rooms(shape, k) for strip in _strips(shape, room, k)], default=3.0)
    return max(_up(short * 1000 / 30, 10), 125, *b["least"].get("slab", ()))


# ---- Beams in the ground ----

TIES = [(230, d) for d in range(300, 501, 50)] + [(300, d) for d in range(450, 651, 50)] + [(400, 650), (400, 700)]


def tie_choices(b, span) -> list[tuple[int, int]]:
    """Usual sizes of a beam in the ground. As for other beams, short ones get wide instead of deep."""
    deepest = max(int((span * 1000 - _least_column(True)) / 4 // 50 * 50), 300 if span >= 1.5 else 250) if b["zone"] != "II" else 9999
    if b["zone"] != "II" and span * 1000 - _least_column(True) < 4 * 250:
        return [(230, 250)]  # as in beam_choices
    fit = [s for s in TIES if s[1] <= deepest]
    most = max((w * d for w, d in fit), default=0)
    return fit + [(w, max(deepest // 50 * 50, 250)) for w in (230, 300, 400, 500, 600) if b["zone"] != "II" and deepest < 450 and w * deepest > most]


def _ground_frame(shape) -> dict[tuple, list[tuple]]:
    """Lines between columns at the ground, as in _frame. They do not depend on the beams above."""
    plan = shape["plan"][1]

    def way(col):
        if not _missing(shape, col, 1):
            return None
        return shape["gone"][col][1] or next((d for d, one, two in _around(col) if one in plan and two in plan), None)

    out = {}
    for key in plan:
        (d, i, j), pieces = key, []
        if way((i, j)) == d and ((d, i - 1, j) if d == "x" else (d, i, j - 1)) in plan:
            continue
        while (d, i, j) in plan:
            pieces.append(((d, i, j), plan[(d, i, j)]))
            i, j = (i + 1, j) if d == "x" else (i, j + 1)
            if way((i, j)) != d:
                break
        out[key if len(pieces) == 1 else (*key, len(pieces))] = pieces
    return out


def _ground_beams(b, shape, depth, mine, sizes) -> tuple[list[dict[str, Any]], dict[tuple[int, int], float], list[dict[str, Any]]]:
    """The beams in the ground, what they and the ground floor walls put on each
    column (kN), and the lines where none is. depth: of the beam over a wall. sizes keeps the automatic sizes."""
    lines = _ground_frame(shape)
    over = _carriers(b, lines)
    outer, inner = b["wall"]
    by_hand = {(d, i, j): on for d, i, j, on in b.get("tieSet") or []}
    mode = b.get("ties") or "auto"
    column = lambda col: not _missing(shape, col, 1)  # noqa: E731
    info = {}
    for key, pieces in lines.items():
        walls, at = [], 0.0
        for piece, bays in pieces:
            wall = {0: 0.0, 1: outer, 2: inner if b["inner"] == "beams" else 0.0}[sum(shape["closed"](bay, 1) for bay in bays)]
            if (slant := shape["slantEdge"].get((piece, 1))) and 1 in shape["slants"][slant]["walls"]:
                wall = 0.0
            long = _length(b, piece)
            walls.append((at, at + long, wall * (b["tall"][0] - depth(piece) / 1000)))
            at += long
        loaded = any(w for *_, w in walls)
        want, why = tie_beams.suggest(b["zone"], b.get("soilKind"), loaded, b.get("foot") in ("pile", "aim"))
        hand = next((by_hand[p] for p, _ in pieces if p in by_hand), None)
        kind = "plinth" if loaded else "tie"
        on = hand if hand is not None else mode == "all" or (mode == "auto" and want is not None)
        if hand:
            why = f"You added it. {why}" if want else "You added it."
        info[key] = {"walls": walls, "kind": kind if on else None, "want": want, "why": why, "hand": hand is not None}
    # What rests on a line without a column under it needs a beam there; a tie has to reach two columns.
    for _ in info:
        for key, t in info.items():
            for col in _ends(key):
                if not column(col) and t["kind"]:
                    if t["kind"] == "tie" or col not in over:
                        t["kind"] = None
                    elif info[over[col][0]]["kind"] != "plinth":
                        info[over[col][0]].update(kind="plinth", why="Another plinth beam rests on it.")
    out, left, on_column, held = [], [], {}, {}
    todo = list(lines)
    while todo:
        # A line is ready when every beam that rests on it is done.
        key = next((k for k in todo if not any(col in over and over[col][0] == k and not column(col) for o in todo if o != k for col in _ends(o))), todo[0])
        todo.remove(key)
        t, span, name = info[key], _length(b, key), _name(key) + "/t"
        if not t["kind"]:
            weight = sum(w * (z - a) for a, z, w in t["walls"])
            left.append({"from": _ends(key)[0], "to": _ends(key)[1], "at": key[:3], "wall": weight, "want": t["want"], "why": t["why"], "span": span,
                         "possible": all(column(c) for c in _ends(key)) or t["walls"][0][2] > 0})
            for col in _ends(key) if weight else ():
                for c, share in _to_columns(b, shape, {1: over}, col).items():
                    on_column[c] = on_column.get(c, 0.0) + weight / 2 * share
            continue
        size = tuple(mine[name]) if name in mine else sizes.get(name, TIES[0])
        own = CONCRETE * size[0] * size[1] / 1e6
        pieces = [(a, z, {"dead": w + own}) for a, z, w in t["walls"]]
        points = held.get(key, [])
        even, total = 8 * _peak(span, pieces, [], "dead") / span ** 2, 8 * _peak(span, pieces, points, "dead") / span ** 2
        dead = sum(p["dead"] * (z - a) for a, z, p in pieces) + sum(p["dead"] for _, p in points)
        far = (sum(p["dead"] * (z - a) * (a + z) / 2 for a, z, p in pieces) + sum(p["dead"] * at for at, p in points)) / span
        ends = (dead - far, far)
        for col, share in zip(_ends(key), ends):
            if column(col):
                on_column[col] = on_column.get(col, 0.0) + share
            else:
                on, at = over[col]
                held.setdefault(on, []).append((at, {"dead": share}))
        choices = tie_choices(b, span)
        least = tuple(b["least"].get(name, choices[0]))
        first = choices.index(least) if least in choices else 0
        fits = lambda s: name in b.get("slim", {}) or s[1] >= span * 1000 / 15 and 1.5 * total * span ** 2 / 10 * 1e6 <= 0.11 * b["fck"] * s[0] * (s[1] - 65) ** 2  # noqa: E731
        auto = sizes[name] = next((s for s in choices[first:] if fits(s)), choices[-1])
        out.append({"id": name, "kind": t["kind"], "name": tie_beams.NAMES[t["kind"]], "why": t["why"], "hand": t["hand"], "at": key[:3], "from": _ends(key)[0], "to": _ends(key)[1],
                    "span": span, "b": size[0], "D": size[1], "auto": auto, "mine": name in mine, "own": own, "wall": sum(w * (z - a) for a, z, w in t["walls"]) / span,
                    "even": even, "full": total, "dead": dead, "ends": ends, "points": [{"at": at, "dead": p["dead"]} for at, p in points], "axial": bool(t["kind"] == "tie" or b.get("foot") in ("pile", "aim") or tie_beams.ties_needed(b["zone"], b.get("soilKind")))})
    for one in shape["slants"].values():  # under a slanted wall, always from column to column
        if 1 not in one["walls"] or not outer:
            continue
        name, span = one["id"][:-1] + "t", one["span"]
        size = tuple(mine[name]) if name in mine else sizes.get(name, TIES[0])
        own, wall = CONCRETE * size[0] * size[1] / 1e6, outer * (b["tall"][0] - size[1] / 1000)
        load = wall + own
        for col in (one["from"], one["to"]):
            on_column[col] = on_column.get(col, 0.0) + load * span / 2
        choices = tie_choices(b, span)
        least = tuple(b["least"].get(name, choices[0]))
        fits = lambda s: s[1] >= span * 1000 / 15 and 1.5 * load * span ** 2 / 8 * 1e6 <= 0.11 * b["fck"] * s[0] * (s[1] - 65) ** 2  # noqa: E731, B023
        auto = sizes[name] = next((s for s in choices[choices.index(least) if least in choices else 0:] if fits(s)), choices[-1])
        out.append({"id": name, "kind": "plinth", "name": tie_beams.NAMES["plinth"], "why": "It carries the slanted outside wall of the ground floor.", "hand": False, "slant": one["ways"], "at": None,
                    "from": one["from"], "to": one["to"], "span": span, "b": size[0], "D": size[1], "auto": auto, "mine": name in mine, "own": own, "wall": wall, "even": load, "full": load,
                    "dead": load * span, "ends": (load * span / 2, load * span / 2), "points": [], "axial": True})
    return sorted(out, key=lambda t: t["id"]), on_column, left


def _balcony_depth(b, name: str, out: float) -> int:
    return max(_up(out * 1000 / 10, 10), 125, *b["least"].get(f"{name}/b", ()))


def _at_edge(b, shape, key, level, out: float) -> float:
    """kN per m of balcony that stands at its edge: a railing, a parapet, or the wall of a room with its two short sides."""
    outer, inner = b["wall"]
    if (key, level) in shape["bumps"]:
        length = _along(b, shape, key, level)
        return max(outer * b["tall"][level] * (1 + 2 * out / length), RAILING)
    return max(RAILING, inner * PARAPET) if (key, level) in shape["bumpRoofs"] else RAILING


def _along(b, shape, key, level) -> float:
    """m of wall in one line past the beam, over all the pieces between column lines."""
    d, i, j = key
    out, (di, dj) = 0.0, (1, 0) if d == "x" else (0, 1)
    size = lambda k: b["xs"][k[1]] if d == "x" else b["ys"][k[2]]  # noqa: E731
    for way in (1, -1):
        at = key if way > 0 else (d, i - di, j - dj)
        while shape["bumps"].get((at, level)) == shape["bumps"][(key, level)]:
            out += size(at)
            at = (d, at[1] + way * di, at[2] + way * dj)
    return out


def _balcony_limit(b, shape, key, level) -> float:
    """m. The top bars run back into the room for 1.5 times the balcony, and past 2.5 m it needs beams of its own."""
    inside = next(bay for bay in shape["plan"][level][key])
    behind = _size(b, shape["room"][(inside, level)])[1 if key[0] == "x" else 0]
    return max(BALCONY[0], min(BALCONY[1], math.floor(behind / 1.5 * 20 + 1e-9) / 20))


def _area_load(b, shape, bay, level, slab, clear) -> tuple[float, float, float]:
    """Dead and live load (kN/m2) on the slab of a room, and the live part that moves with an earthquake."""
    roof = shape["heights"][bay] == level
    g = CONCRETE * slab / 1000 + (ROOF_FINISH if roof else FINISH)
    q = ROOF_LIVE if roof else USES[b["use"]][1]
    if shape["closed"](bay, level + 1):
        g += _spread_walls(b, clear)
    # Placed walls of the storey above that no beam carries.
    length = 0.0
    if b["inner"] == "beams":
        length = shape["partitions"].get((*bay, level + 1), 0.0)
        above = shape["splits"].get((*bay, level + 1))
        if above and (*bay, level + 1) not in shape["trim"] and above != shape["splits"].get((*bay, level)) and shape["closed"](bay, level + 1):
            length += b["xs"][bay[0]] if above[0] == "x" else b["ys"][bay[1]]
        if shape["closed"](bay, level + 1):  # half of each wall over a beam that is not there
            i, j = bay
            length += sum(_length(b, key) / 2 for key in (("x", i, j), ("x", i, j + 1), ("y", i, j), ("y", i + 1, j)) if (key, level) in shape["noBeam"])
    if length:
        wall = b["wall"][1] * clear
        # IS 875-2 asks for a third of the weight per metre at least, for walls that could stand anywhere.
        g += max(wall * length / (b["xs"][bay[0]] * b["ys"][bay[1]]), wall / 3)
    return g, q, 0.0 if roof else q


BEAMS = [(w, d) for w, low, high in ((230, 300, 600), (300, 500, 750), (400, 650, 900), (500, 800, 1200)) for d in range(low, high + 1, 50)]


def _beam_ok(b, size, span, even, me, up=1.0) -> bool:
    """Rough bending and shear for an even load (kN/m) and an earthquake end moment (kN.m). up: see _raise_load."""
    width, depth = size
    w = (even + CONCRETE * width * depth / 1e6) * up
    d = depth - 50
    mu = max(1.5 * w * span ** 2 / 10, 1.2 * w * span ** 2 / 10 + 1.2 * me, 1.5 * 0.75 * w * span ** 2 / 10 + 1.5 * me)
    vu = max(0.6 * 1.5 * w * span, 0.6 * 1.2 * w * span + 1.4 * 2 * mu / span if me else 0.0)
    return depth >= span * 1000 / 15 and mu * 1e6 <= 0.11 * b["fck"] * width * d * d and vu * 1000 <= 2.2 * width * d


def beam_choices(b, span) -> list[tuple[int, int]]:
    """Usual sizes for this span, lightest first. IS 13920 Cl. 6.1 keeps the depth of an
    earthquake beam within a quarter of its clear span, so short ones get wider instead."""
    if b["zone"] == "II":
        return BEAMS
    if span * 1000 - _least_column(True) < 4 * 250:
        return [(230, 250)]  # no size passes, and a stiffer one only draws more of the earthquake
    deepest = max(int((span * 1000 - _least_column(True)) / 4 // 50 * 50), 250)
    fit = [s for s in BEAMS if s[1] <= deepest]
    most = max((w * d for w, d in fit), default=0)
    return fit + [(w, deepest) for w in (230, 300, 400, 500, 600) if w * deepest > most]


def _beam_size(b, name, span, *need) -> tuple[int, int]:
    sizes = beam_choices(b, span)
    if name in b.get("slim", {}):  # chosen by building_design for a short beam that failed at its largest size
        return tuple(b["slim"][name])
    least = tuple(b["least"].get(name, sizes[0]))
    first = sizes.index(least) if least in sizes else 0
    return next((s for s in sizes[first:] if _beam_ok(b, s, span, *need)), sizes[-1])


def across(c: dict[str, Any], way: str) -> int:
    """mm: the side of a column that a beam along x or y ends on."""
    return c["b"] if way == "x" else c["D"]


def _column_ok(b, sides, dead, live, bends, me) -> bool:
    """Rough axial load with bending, for up to about 2% steel. sides: across and down the plan; bends: the moment each way."""
    area = sides[0] * sides[1]
    for side, m in zip(sides, bends):
        for pu, mu in ((1.5 * (dead + live), 1.5 * m), (1.2 * (dead + live), 1.2 * m + 1.2 * me), (1.5 * dead, 1.5 * m + 1.5 * me)):
            p, bend = pu * 1000 / (b["fck"] * area), max(mu * 1e6, pu * 1000 * 20) / (b["fck"] * area * side)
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
    d, i, j = key[:3]
    n = _pieces(key)
    return (i, j), (i + n, j) if d == "x" else (i, j + n)


def _line(key, b, shape, frame, level) -> tuple[list[float], int]:
    """Spans of the unbroken line of beams that this one belongs to, and its place in it."""
    runs = {_ends(k): k for k in frame if k[0] == key[0]}
    line = [key]
    for end, grow in ((0, lambda k: line.insert(0, k)), (1, line.append)):
        while True:
            at = _ends(line[-end])[end]
            on = next((k for ends, k in runs.items() if ends[1 - end] == at), None)
            if on is None or _missing(shape, at, level):  # beams that end on a long beam stop there
                break
            grow(on)
    return [_length(b, k) for k in line], line.index(key)


def _raise_load(spans, at) -> float:
    """1 where IS 456 Tables 12 and 13 hold. Otherwise the factor on the load
    that makes their moments cover the worst of two spans, w (a³ + L³) / (8 (a + L)),
    or of a single one, wL²/8 in the middle."""
    if len(spans) >= 3 and min(spans) >= 0.85 * max(spans):
        return 1.0
    span = spans[at]
    beside = max(spans[at - 1:at] + spans[at + 1:at + 2], default=0.0)
    return 1.25 * max(1.0, (span ** 3 + beside ** 3) / ((span + beside) * span ** 2)) if beside else 1.5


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
    if not spread and not single:
        return 0.0
    if len(spread) == 1 and not single and spread[0][0] < 1e-9 and spread[0][1] > span - 1e-9:
        return spread[0][2] * span ** 2 / 8
    left = sum(w * (z - a) * (span - (a + z) / 2) for a, z, w in spread) + sum(p * (span - at) for at, p in single)
    best = 0.0
    for x in {span * k / 20 for k in range(1, 20)} | {at for at, _ in single}:
        m = left / span * x - sum(w * max(0.0, min(x, z) - a) * (x - (a + min(x, z)) / 2) for a, z, w in spread if x > a)
        best = max(best, m - sum(p * (x - at) for at, p in single if x > at))
    return best


def _room_load(b, room, level, area) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Average and largest dead, live and earthquake load on a slab over one or more cells."""
    (i, j), (p, q) = room
    cells = [((x, y), b["xs"][x] * b["ys"][y]) for x in range(i, p + 1) for y in range(j, q + 1)]
    whole = sum(a for _, a in cells)
    return tuple(sum(area[(c, level)][n] * a for c, a in cells) / whole for n in range(3)), tuple(max(area[(c, level)][n] for c, _ in cells) for n in range(3))


def _extra_beam(b, shape, room, level, area, slab, size) -> dict[str, Any]:
    """The beam inside a split room, held by the beams at its ends."""
    bay = room[0]
    d, at = shape["splits"][(*bay, level)]
    load = _room_load(b, room, level, area)[0]
    stair = shape["stairs"].get((bay, level))
    slabs = _panels(b, shape, room, level)
    before, after = ("bottom", "top") if d == "x" else ("right", "left")  # the side of a slab that lies on this beam
    if stair:
        sides = [_edge(load, slabs[0], after if stair["end"] in ("top", "left") else before)]
    else:
        sides = [_edge(load, slabs[0], before), _edge(load, slabs[1], after)]
    span = slabs[0][2] if d == "x" else slabs[0][3]
    lines = [e for e in _on_edges(b, shape, room, level, load) if e["edge"] == "trim"]
    same = (*bay, level) not in shape["trim"] and (*bay, level + 1) not in shape["trim"] and b["inner"] == "beams" and shape["splits"].get((*bay, level + 1)) == (d, at) and shape["closed"](bay, level + 1)
    wall = b["wall"][1] * (b["tall"][level] - size[1] / 1000) if same else 0.0
    own = CONCRETE * size[0] / 1000 * (size[1] - slab) / 1000
    out = {"level": level, "wall": wall, "own": own, "roof": shape["heights"][bay] == level, "points": [], "span": span,
           "src": _sources([("slab", _room_name(room), e["dead"] * span, e["live"] * span) for e in sides] + [("wall", "", wall * span, 0.0), ("own", "", own * span, 0.0)]
                           + [(e["kind"], _room_name(room), e["dead"] * (e["to"] - e["from"]), e["live"] * (e["to"] - e["from"])) for e in lines])}
    for k in ("dead", "live", "count"):
        even = sum(e[k] for e in sides) + (wall + own if k == "dead" else 0.0)
        far = even * span / 2 + sum(e[k] * (e["to"] - e["from"]) * (e["from"] + e["to"]) / 2 for e in lines) / span
        out[k] = even * span + sum(e[k] * (e["to"] - e["from"]) for e in lines)
        out[k + "Ends"] = (out[k] - far, far)
    for name, k in (("evenDead", "dead"), ("evenLive", "live")):
        # An even load with the moment of the lines, or with their reaction where that is larger.
        rows = [(e["from"], e["to"], {k: e[k]}) for e in lines]
        most = max((sum(e[k] * (e["to"] - e["from"]) * (span - (e["from"] + e["to"]) / 2) for e in lines), sum(e[k] * (e["to"] - e["from"]) * (e["from"] + e["to"]) / 2 for e in lines))) / span
        out[name] = sum(e[name] for e in sides) + (wall if k == "dead" else 0.0) + max(8 * _peak(span, rows, [], k) / span ** 2, 2 * most / span)
    return out


def _sources(rows) -> list[list[Any]]:
    """[what, name, dead, live] in kN of all that loads a part, each source once."""
    out: dict[tuple[str, str], list[float]] = {}
    for what, name, dead, live in rows:
        one = out.setdefault((what, name), [0.0, 0.0])
        one[0] += dead
        one[1] += live
    return [[*key, *v] for key, v in out.items() if v[0] or v[1]]


def _beam_loads(b, parts, level, shape, area, extra, slab, size, held) -> dict[str, Any]:
    """Loads on the beam under slab `level`: totals in kN (slab as it is), the
    parts that reach each end, and even loads in kN/m (same largest moment).
    parts: see _frame. held: ends of other beams that rest on this one."""
    pieces: list[tuple[float, float, dict[str, float]]] = []
    points: list[tuple[float, dict[str, float]]] = [(at, p) for at, p, _ in held]
    src = [("beam", name, p["dead"], p["live"]) for _, p, name in held]
    own = CONCRETE * size[0] / 1000 * (size[1] - slab) / 1000
    span = walls = 0.0
    on = [bay for _, bays in parts for bay in bays]
    d = parts[0][0][0]
    whole_span = sum(_length(b, key) for key, _ in parts)
    for key, bays in parts:
        begin, long = span, _length(b, key)
        i0, j0 = key[1:]
        span += long
        for bay in bays:
            before = (bay[1] < j0) if d == "x" else (bay[0] < i0)  # the room lies above or left of this beam
            side = ("bottom" if before else "top") if d == "x" else ("right" if before else "left")
            room = shape["room"][(bay, level)]
            width, height = _size(b, room)
            edge, deep = (width, height) if d == "x" else (height, width)
            # Where this piece starts along the edge of the room.
            start = sum(b["xs"][room[0][0]:i0]) if d == "x" else sum(b["ys"][room[0][1]:j0])
            whole = begin - start >= -1e-9 and begin - start + edge <= whole_span + 1e-9
            usual, most = _room_load(b, room, level, area)
            for p in _panels(b, shape, room, level):
                first, length, near, far = (p[0], p[2], p[1], p[1] + p[3]) if d == "x" else (p[1], p[3], p[0], p[0] + p[2])
                a, z = max(first, start), min(first + length, start + long)
                if z - a < 1e-9 or abs((far - deep) if before else near) > 1e-9:
                    continue
                e = _edge(usual, p, side)
                if not whole:  # part of a triangle or trapezium: its peak
                    e.update(evenDead=most[0] * min(p[2], p[3]) / 2, evenLive=most[1] * min(p[2], p[3]) / 2)
                pieces.append((begin + a - start, begin + z - start, e))
                src.append(("slab", _room_name(room), e["dead"] * (z - a), e["live"] * (z - a)))
            cut = shape["splits"].get((*room[0], level))
            if cut and cut[0] != d and start <= (at := edge * cut[1]) < start + long:
                e = extra[(room[0], level)]
                points.append((begin + at - start, {k: e[k + "Ends"][int(before)] for k in ("dead", "live", "count")}))
                src.append(("extra", _room_name(room), points[-1][1]["dead"], points[-1][1]["live"]))
            for e in _on_edges(b, shape, room, level, usual):
                a, z = max(e["from"], start), min(e["to"], start + long)
                if e["edge"] == side and z - a > 1e-9:
                    pieces.append((begin + a - start, begin + z - start, {**{k: e[k] for k in ("dead", "live", "count")}, "evenDead": e["dead"], "evenLive": e["live"]}))
                    src.append((e["kind"], _room_name(room), e["dead"] * (z - a), e["live"] * (z - a)))
        # What stands on this beam: the walls of the storey above, or a parapet at the edge of a roof.
        above = sum(shape["closed"](bay, level + 1) for bay in bays)
        clear = b["tall"][level] - size[1] / 1000 if above else 0.0
        outer, inner = b["wall"]
        wall = {0: inner * PARAPET if len(bays) == 1 else 0.0, 1: outer * clear, 2: inner * clear if b["inner"] == "beams" else 0.0}[above]
        if (key, level) in shape["bumps"]:
            wall = 0.0  # it stands at the edge of the slab instead
        slant = shape["slantEdge"].get((key, level))
        if slant:
            tri = shape["slants"][slant]
            goes_on = level + 1 in tri["walls"]
            if goes_on or not above:
                wall = 0.0  # the outside wall, or the parapet, stands on the slanted beam
            e = _slant_edge(_slant_area(b, tri, level, slab, clear if goes_on else 0.0), tri)
            if len(parts) > 1 or long < (tri["a"] if d == "x" else tri["c"]) - 1e-9:  # part of the triangle: its peak
                e.update(evenDead=1.5 * e["evenDead"], evenLive=1.5 * e["evenLive"])
            pieces.append((begin, span, e))
            src.append(("slab", tri["slab"], e["dead"] * long, e["live"] * long))
        walls += wall * long
        pieces.append((begin, span, {"dead": wall + own, "live": 0.0, "count": 0.0, "evenDead": wall, "evenLive": 0.0}))
        src += [("wall", "", wall * long, 0.0), ("own", "", own * long, 0.0)]
        out_by = shape["balconies"].get((key, level))
        if out_by:
            g = (CONCRETE * _balcony_depth(b, _name(key), out_by) / 1000 + FINISH) * out_by + _at_edge(b, shape, key, level, out_by)
            q = balcony_live(b, out_by)[0] * out_by
            pieces.append((begin, span, {"dead": g, "live": q, "count": q, "evenDead": g, "evenLive": q}))
            src.append(("balcony", _name(key), g * long, q * long))
    wall = walls / span
    above = any(shape["closed"](bay, level + 1) for bay in on)
    out: dict[str, Any] = {"level": level, "wall": wall, "own": own, "roof": not above and all(shape["heights"][bay] == level for bay in on), "src": _sources(src)}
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


def _storey(b) -> float:
    """One storey height for the earthquake estimate, which works with equal
    storeys: the average, or the first or second if taller, as the columns
    bend most there."""
    return max(sum(b["tall"]) / len(b["tall"]), *b["tall"][:2])


def _quake(b, gaps, weight, lx, ly) -> dict[str, Any]:
    n = int(b["floors"])
    out: dict[str, Any] = {"weight": weight, "zone": b["zone"]}
    for axis, along, across, bays in (("x", lx, ly, len(gaps["x"])), ("y", ly, lx, len(gaps["y"]))):
        eq = {"zone": b["zone"], "soil": b["soil"], "importance": importance(b), "storeys": n, "storeyHeight": _storey(b), "bays": bays,
              "frameSpacing": across, "floorWeight": weight / (n * along * across)}
        est = quake.estimate(eq, along / bays)
        out[axis] = {"force": est["vb"], "share": est["ahUsed"]}
    return out


def importance(b) -> float:
    return 1.5 if b["use"] in ("school", "hospital") else 1.0  # IS 1893 Table 8


def _frame_moments(b, even, per_floor) -> dict[str, float]:
    """Earthquake end moment (kN.m) in the beams of the busiest inner frame each way."""
    out = {}
    for axis, gaps, cross in (("x", even["x"], even["y"]), ("y", even["y"], even["x"])):
        eq = {"zone": b["zone"], "soil": b["soil"], "importance": importance(b), "storeys": b["floors"], "storeyHeight": _storey(b),
              "bays": len(gaps), "frameSpacing": max(_spacing(cross), 2.0), "floorWeight": per_floor}
        out[axis] = quake.estimate(eq, sum(gaps) / len(gaps))["me"]
    return out


def loads(b: dict[str, Any]) -> dict[str, Any]:
    top = max(_heights(b).values())
    b = _settle({**b, "floors": top})  # empty storeys at the top do not count
    shape = _shape(b)
    heights = shape["heights"]
    mine = b.get("sizes") or {}
    slab_auto = _slab_auto(b, shape)
    slab = int(mine["slab"][0]) if "slab" in mine else slab_auto
    frames = {k: _frame(shape, k) for k in range(1, top + 1)}
    ductile = b["zone"] != "II"
    area = sum(b["xs"][i] * b["ys"][j] * tall for (i, j), tall in heights.items())
    keys = sorted({key for frame in frames.values() for key in frame}, key=lambda key: (len(key), key))
    names = {key: _name(key) for key in keys}
    lines = {(key, k): _line(key, b, shape, frame, k) for k, frame in frames.items() for key in frame}
    over = {k: _carriers(b, frame) for k, frame in frames.items()}
    even = _even_gaps(b, [(frame, shape["plan"][k]) for k, frame in frames.items()])
    # Beams that others rest on come last on each level, when it is known what they hold.
    holds = {k: {over[k][col][0] for key in frame for col in _ends(key) if col in over[k]} for k, frame in frames.items()}
    order = {k: sorted(frame, key=lambda key: key in holds[k]) for k, frame in frames.items()}
    split = sorted({(i, j) for i, j, _ in shape["splits"]})
    cut_rooms = {bay: [(k, shape["room"][(bay, k)]) for i, j, k in sorted(shape["splits"]) if (i, j) == bay] for bay in split}
    names.update({bay: _room_name(cut_rooms[bay][0][1]) + "/s" for bay in split})
    spans = {key: _length(b, key) for key in keys}
    auto = {key: BEAMS[0] for key in names}
    sides: dict[tuple[int, int], int] = {}
    tie_sizes: dict[str, tuple[int, int]] = {}
    whole = {piece: key for key, pieces in frames[1].items() for piece, _ in pieces}
    per_floor = 12.0
    slants = shape["slants"]
    slant_size = {name: BEAMS[0] for name in slants}
    area += sum(one["a"] * one["c"] / 2 * len(one["levels"]) for one in slants.values())
    cores = [one["core"] for (bay, k), one in shape["stairs"].items() if k == 1 and one.get("core")]
    # Sizes depend on the loads, and the loads on the weight of the sizes.
    for _ in range(4):
        me = _frame_moments(b, even, per_floor)
        size = {key: tuple(mine[name]) if (name := names[key]) in mine else auto[key] for key in names}
        per_m2 = {(bay, k): _area_load(b, shape, bay, k, slab, b["tall"][k] - slab / 1000 if k < top else 0.0) for bay, tall in heights.items() for k in range(1, tall + 1)}
        extra = {((i, j), k): _extra_beam(b, shape, shape["room"][((i, j), k)], k, per_m2, slab, size[(i, j)]) for i, j, k in shape["splits"]}
        rows: dict[Any, list[dict[str, Any]]] = {key: [] for key in keys}
        for k, frame in frames.items():
            held: dict[Any, list] = {}
            for key in order[k]:
                r = _beam_loads(b, frame[key], k, shape, per_m2, extra, slab, size[key], held.get(key, ()))
                r["up"] = _raise_load(*lines[(key, k)])
                rows[key].append(r)
                for end, col in enumerate(_ends(key)):
                    if _missing(shape, col, k):
                        on, at = over[k][col]
                        held.setdefault(on, []).append((at, {n: r[n + "Ends"][end] for n in ("dead", "live", "count")}, names[key]))
        ties, earth, untied = _ground_beams(b, shape, lambda piece: size[whole[piece]][1] if piece in whole else BEAMS[0][1], mine, tie_sizes)
        slant_now = {name: tuple(mine[name]) if name in mine else slant_size[name] for name in slants}
        slant_rows = {name: [_slant_loads(b, one, k, slab, slant_now[name]) for k in one["levels"]] for name, one in slants.items()}
        columns = _columns(b, rows, shape, earth, size, spans, me, mine, ductile, sides, slant_rows, slant_now)
        weight = sum(c["storeys"][0]["dead"] + c["counted"] for c in columns) + sum(sum(c["own"]) + c["hang"] for c in cores)
        per_floor = max(5.0, min(weight / area, 30.0))
        inside = {bay: [{**e, "up": 1.25} for (at, _), e in extra.items() if at == bay] for bay in split}  # a simple span: wL²/8, not wL²/10
        for bay in split:
            spans[bay] = max(e["span"] for e in inside[bay])
        worst = {key: max(r, key=lambda x: (x["evenDead"] + x["evenLive"]) * x["up"]) for key, r in {**rows, **inside}.items()}
        need = {key: (spans[key], w["evenDead"] + w["evenLive"], 0.0 if key in inside else me[key[0]], w["up"]) for key, w in worst.items()}
        auto = {key: _beam_size(b, names[key], *need[key]) for key in names}
        slant_need = {name: (slants[name]["span"], max(r["evenDead"] + r["evenLive"] for r in on), max(me.values()), 1.25) for name, on in slant_rows.items()}  # wL²/8
        slant_size = {name: _beam_size(b, name, *slant_need[name]) for name in slants}
    beam_out = []
    for key, name in names.items():
        within = key in inside
        fields = {"id": name, "span": spans[key], "b": size[key][0], "D": size[key][1], "auto": auto[key], "mine": name in mine, "up": 1.0 if within else worst[key]["up"],
                  "small": name in mine and not _beam_ok(b, size[key], *need[key]), "levels": inside[key] if within else rows[key]}
        if within:
            beam_out.append({**fields, "bay": key, "cuts": [{"level": k, "dir": shape["splits"][(*key, k)][0], "share": shape["splits"][(*key, k)][1], "room": room} for k, room in cut_rooms[key]],
                             "send": _simple_beam(b, size[key], spans[key], worst[key])})
        else:
            beam_out.append({**fields, "from": _ends(key)[0], "to": _ends(key)[1], "long": any(key in on for on in holds.values()),
                             "send": _send_beam(b, even, key, lines[(key, worst[key]["level"])], size[key], worst[key], ductile, per_floor),
                             # The same with the loads as they are, to go with moments from the frame analysis.
                             "sendTrue": _send_beam(b, even, key, lines[(key, worst[key]["level"])], size[key],
                                                    {**max(rows[key], key=lambda x: x["evenDead"] + x["evenLive"]), "up": 1.0}, False, per_floor)})
    for name, one in slants.items():
        worst = max(slant_rows[name], key=lambda x: x["evenDead"] + x["evenLive"])
        # In an earthquake the joints turn and twist it too, so there it is designed for all it can draw before it cracks.
        tu = cracks_in_twist(b, slant_now[name]) if ductile else max(1.5 * (x["twistDead"] + x["twistLive"]) for x in slant_rows[name])
        send = {**_simple_beam(b, slant_now[name], one["span"], worst), "torsion": _r(2 * tu / (1.5 * one["span"]))}
        beam_out.append({"id": name, "span": one["span"], "b": slant_now[name][0], "D": slant_now[name][1], "auto": slant_size[name], "mine": name in mine, "up": 1.0,
                         "small": name in mine and not _beam_ok(b, slant_now[name], *slant_need[name]), "levels": slant_rows[name], "from": one["from"], "to": one["to"], "long": False,
                         "slant": one["ways"], "inner": one["inner"], "walls": one["walls"], "send": send,
                         "sendTrue": {**send, "supportType": "continuous", "spanPosition": "end", "supportWidth": _least_column(ductile)}})
    for c in columns:
        c["send"] = _send_column(b, even, c, ductile, per_floor)
        c["footing"]["send"] = _send_footing(b, c)
    first = sorted({room[0] for room in shape["room"].values()})
    slabs = [x for bay in first if (x := _slab(b, shape, bay, slab, per_m2))]
    slabs += [_slant_slab(b, one, slab) for one in slants.values()]
    stair_out, lift_out = _stair_parts(shape), _lift_parts(shape)
    slabs += [x for one in (*stair_out, *lift_out) for x in _beside(b, shape, one, slab, per_m2)]
    balconies = [_balcony(b, shape, key, level, out, _name(key)) for (key, level), out in sorted(shape["balconies"].items())]
    total = {"dead": sum(c["footing"]["dead"] for c in columns) + sum(sum(c["own"]) + c["hang"] for c in cores),
             "live": sum(c["footing"]["live"] for c in columns) + sum(c["live"] for c in cores)}
    holes = sum(one["zone"] * one["run"] for one in shape["stairs"].values())
    flights = sum(stairs.measures(one["stair"], one["waist"])[0] for one in shape["stairs"].values() if one["kind"] != "lift")
    concrete = (area - holes) * slab / 1000 + flights + sum(m["span"] * m["b"] / 1000 * (m["D"] - slab) / 1000 * len(m["levels"]) for m in beam_out) \
        + sum(c["b"] * c["D"] / 1e6 * (c["run"] + b["footDepth"]) for c in columns) + sum(x["out"] * x["length"] * x["D"] / 1000 for x in balconies) \
        + sum(c["area"] * c["high"] for c in cores)
    return {"slab": slab, "slabAuto": slab_auto, "slabMine": "slab" in mine, "slabs": slabs, "beams": beam_out, "columns": columns, "balconies": balconies, "stairs": stair_out, "lifts": lift_out, "tanks": list(shape["tanks"].values()), "ties": ties, "untied": untied,
            "earthquake": _quake(b, even, weight, sum(b["xs"]), sum(b["ys"])), "ground": b["ground"], "back": shape["back"],
            "tall": b["tall"], "parapet": PARAPET, "footDepth": b["footDepth"], "importance": importance(b),
            "total": {**total, "area": area, "perArea": (total["dead"] + total["live"]) / area, "concrete": concrete},
            "warnings": _warnings(b, shape, columns, slab, beam_out, balconies, untied), "assumptions": _assumptions(b, slab, cores, bool(shape["slants"]))}


def _to_columns(b, shape, over, col) -> dict[tuple[int, int], float]:
    """The columns that end up with a load at this grid point on the ground, and their shares."""
    if not _missing(shape, col, 1):
        return {col: 1.0}
    if col not in over[1]:  # no beam comes here: the nearest column
        at = lambda c: (sum(b["xs"][:c[0]]), sum(b["ys"][:c[1]]))  # noqa: E731
        return {min((e for key in shape["plan"][1] for e in _ends(key) if not _missing(shape, e, 1)), key=lambda e: (math.dist(at(e), at(col)), e)): 1.0}
    key, along = over[1][col]
    far, out = along / _length(b, key), {}
    for end, share in zip(_ends(key), (1 - far, far)):
        for c, part in _to_columns(b, shape, over, end).items():
            out[c] = out.get(c, 0.0) + share * part
    return out


def _columns(b, rows, shape, earth, size, spans, me, mine, ductile, sides, slant_rows, slant_size) -> list[dict[str, Any]]:
    """Loads added up from the top. `sides` keeps the automatic sizes between passes."""
    least = _least_column(ductile)
    part = _moving(b)
    at: dict[tuple[int, int], dict[int, dict[str, Any]]] = {}
    deep: dict[tuple[int, int], int] = {}
    for key, levels in rows.items():
        span, depth = spans[key], size[key][1]
        for end, (col, sign) in enumerate(zip(_ends(key), (1, -1))):
            for r in levels:
                if _missing(shape, col, r["level"]):  # this end rests on a long beam, which already has the load
                    continue
                deep[col] = max(deep.get(col, 0), depth)
                to = at.setdefault(col, {}).setdefault(r["level"], {"dead": 0.0, "live": 0.0, "count": 0.0, "x": [], "y": [], "src": []})
                to["src"].append(("beam", _name(key), r["deadEnds"][end], r["liveEnds"][end]))
                for k in ("dead", "live", "count"):
                    to[k] += r[k + "Ends"][end]
                to[key[0]].append((sign * (r["evenDead"] + r["own"]) * span ** 2 / 12, r["evenLive"] * span ** 2 / 12))
    for name, levels in slant_rows.items():
        one = shape["slants"][name]
        for end, (col, sign) in enumerate(((one["from"], 1), (one["to"], -1))):
            deep[col] = max(deep.get(col, 0), slant_size[name][1])
            for r in levels:
                to = at.setdefault(col, {}).setdefault(r["level"], {"dead": 0.0, "live": 0.0, "count": 0.0, "x": [], "y": [], "src": []})
                to["src"].append(("beam", name, r["deadEnds"][end], r["liveEnds"][end]))
                for k in ("dead", "live", "count"):
                    to[k] += r[k + "Ends"][end]
                for d, share in one["ways"].items():
                    to[d].append((sign * share * (r["evenDead"] + r["own"]) * one["span"] ** 2 / 12, abs(share) * r["evenLive"] * one["span"] ** 2 / 12))
    for col, level, part_of in shape["landings"]:  # half-way landings, on the columns of that storey
        to = at[col].setdefault(level, {"dead": 0.0, "live": 0.0, "count": 0.0, "x": [], "y": [], "src": []})
        to["src"].append(("stair", "", part_of["dead"], part_of["live"]))
        for k in ("dead", "live", "count"):
            to[k] += part_of[k]
    out = []
    for col in sorted(at):
        name, top = node(*col), max(at[col])
        by_hand = name in mine
        own_sides = (int(mine[name][0]), int(mine[name][-1])) if by_hand else (sides.get(col, least),) * 2  # across and down the plan
        weigh = CONCRETE * own_sides[0] * own_sides[1] / 1e6
        storeys = []
        dead = live = counted = 0.0
        for level in range(top, 0, -1):  # from the top down
            part_of = at[col].get(level) or {"dead": 0.0, "live": 0.0, "count": 0.0}
            dead += part_of["dead"] + weigh * (b["tall"][level - 1] - deep[col] / 1000)
            live += part_of["live"]
            counted += part * part_of["count"]
            own = weigh * (b["tall"][level - 1] - deep[col] / 1000)
            storeys.insert(0, {"level": level, "dead": dead, "live": live, "counted": counted, "src": _sources([*part_of.get("src", ()), ("own", "", own, 0.0)])})
        # The column above, where there is one, takes half of each joint moment.
        joints = [_moments(at[col][k], 0.5) for k in range(1, top) if k in at[col]] or [_moments(at[col][top], 1.0)]
        moments = {k: max(m[k] for m in joints) for k in joints[0]}
        bends = moments["xDead"] + moments["xLive"], moments["yDead"] + moments["yLive"]
        sway = max(me.values())
        start = max(least, *b["least"].get(name, (0,)))
        auto = next((s for s in range(start, 1201, 50) if _column_ok(b, (s, s), dead, live, bends, sway)), 1200)
        sides[col] = auto
        # The column goes on down to its footing.
        foot = {"dead": dead + earth.get(col, 0.0) + weigh * b["footDepth"], "live": live}
        net = max(b["sbc"] - EARTH * b["footDepth"], 0.2 * b["sbc"])  # the footing and the earth on it press on the soil too
        need = math.sqrt((foot["dead"] + live) / net) * 1000
        foot["side"] = max(_up(need, 50), 900)
        out.append({"id": name, "at": col, "size": max(own_sides), "b": own_sides[0], "D": own_sides[1], "auto": auto, "mine": by_hand,
                    "small": by_hand and not _column_ok(b, own_sides, dead, live, bends, sway),
                    "own": weigh * (b["tall"][0] - deep[col] / 1000), "height": max(b["tall"][:top]) - deep[col] / 1000,
                    "run": sum(b["tall"][:top]) - top * deep[col] / 1000, "counted": counted, "storeys": storeys, "footing": foot, "moments": moments})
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
    """The slab whose first cell is `bay`, on every floor where one starts there."""
    levels = [k for k in shape["plan"] if shape["room"].get((bay, k), (None,))[0] == bay]
    tall = shape["heights"][bay]
    # Hand over the piece with the longest short side; of equal ones, the one with the most load.
    every = [(k, p) for k in levels for p in _panels(b, shape, shape["room"][(bay, k)], k)]
    if not every:  # nothing but stairs
        return None
    level, p = max(every, key=lambda kp: (round(min(kp[1][2], kp[1][3]), 6), sum(per_m2[(bay, kp[0])][:2]), kp[0]))
    room = shape["room"][(bay, level)]
    (i, j), (i2, j2) = room
    width, height = _size(b, room)
    x, y = p[2], p[3]
    stair = shape["stairs"].get((bay, level))
    # A slab does not carry on into a room with an opening for a stair.
    held = lambda *cells: all(shape["heights"].get(c, 0) >= level and (shape["room"][(c, level)][0], level) not in shape["stairs"] for c in cells)  # noqa: E731
    # The slab carries on over an edge if other rooms, or the other half of this one, are behind all of it.
    left = (p[0] > 0 and not stair) or held(*((i - 1, n) for n in range(j, j2 + 1)))
    right = (p[0] + x < width - 1e-9 and not stair) or held(*((i2 + 1, n) for n in range(j, j2 + 1)))
    up = (p[1] > 0 and not stair) or held(*((n, j - 1) for n in range(i, i2 + 1)))
    down = (p[1] + y < height - 1e-9 and not stair) or held(*((n, j2 + 1) for n in range(i, i2 + 1)))
    # Neighbours across x share the edges that run along y.
    long_edges, short_edges = (left + right, up + down) if y >= x else (up + down, left + right)
    g, q = _room_load(b, room, level, per_m2)[1][:2]
    kinds = {k: _room_load(b, shape["room"][(bay, k)], k, per_m2)[1] for k in levels}
    floor = max((v for k, v in kinds.items() if k < tall), key=lambda v: v[0] + v[1], default=None)
    return {"id": f"{node(i, j)}-{node(i2 + 1, j2 + 1)}", "bay": bay, "areas": [{"level": k, "room": shape["room"][(bay, k)]} for k in levels], "lx": min(x, y), "ly": max(x, y), "cut": len(_panels(b, shape, room, level)) > 1,
            "floor": floor and {"dead": floor[0], "live": floor[1]}, "roof": {"dead": kinds[max(levels)][0], "live": kinds[max(levels)][1]},
            "send": {"type": "panel", "lx": _r(min(x, y)), "ly": _r(max(x, y)), "D": depth, "floorFinish": _r(g - CONCRETE * depth / 1000), "liveLoad": q,
                     "longEdges": str(int(long_edges)), "shortEdges": str(int(short_edges)), "cornersFree": "", "supportWidth": BEAMS[0][0], "fck": b["fck"], "fy": b["fy"]}}


def _stair_parts(shape) -> list[dict[str, Any]]:
    """The stairs, one for each room and stack of storeys. The highest storey stands for all of them."""
    out: dict[str, dict[str, Any]] = {}
    for (bay, s), one in sorted(shape["stairs"].items()):
        if one["kind"] == "lift":
            continue
        levels = [{"level": s, "geometry": one["stair"], "foot": one["foot"], "above": one["above"]}]
        old = out.get(one["id"])
        out[one["id"]] = {**(old if old else {**one, "bay": bay}), "levels": [*(old["levels"] if old else []), *levels]}
    keep = ("id", "bay", "room", "kind", "end", "side", "waist", "beam", "start", "zone", "run", "whole", "corners", "across", "levels", "atFloor", "atWall", "landing")
    return [{k: one.get(k) for k in keep} for one in out.values()]


def _lift_parts(shape) -> list[dict[str, Any]]:
    out = {one["id"]: {**{k: v for k, v in one.items() if k != "sideWall"}, "levels": [{"level": s} for s in range(1, shape["heights"][bay] + 1)]}
           for (bay, _), one in sorted(shape["stairs"].items()) if one["kind"] == "lift"}
    return list(out.values())


def _beside(b, shape, stair, slab, per_m2) -> list[dict[str, Any]]:
    """The strips of floor on one or both sides of a stair or lift."""
    found = [_strips(shape, stair["room"], k["level"]) for k in stair["levels"]]
    return [_strip_part(b, shape, stair, slab, per_m2, [(k["level"], got[n]) for k, got in zip(stair["levels"], found) if len(got) > n], "bc"[n]) for n in range(max(map(len, found)))]


def _strip_part(b, shape, stair, slab, per_m2, strips, mark) -> dict[str, Any]:
    """One strip of floor beside a stair. It spans along the stair, and carries on only behind the beam at the open side."""
    rows = {}
    for k, (a, z, _) in strips:
        g, *rest = _room_load(b, stair["room"], k, per_m2)[1]
        rows[k] = (g + _beside_wall(shape["stairs"][(stair["room"][0], k)], z - a), *rest)
    level = max(rows, key=lambda k: rows[k][0] + rows[k][1])
    (a, z, run), (g, q, _) = strips[0][1], rows[level]
    roofs = [v for k, v in rows.items() if shape["heights"][stair["bay"]] == k]
    floors = [v for k, v in rows.items() if shape["heights"][stair["bay"]] != k]
    say = lambda v: {"dead": v[0][0], "live": v[0][1]} if v else None  # noqa: E731
    return {"id": stair["id"][:-1] + mark, "bay": stair["bay"], "areas": [], "strip": [a, z], "levels": [k for k, _ in strips], "lx": run, "ly": z - a, "cut": True, "floor": say(floors), "roof": say(roofs) or say(floors),
            "send": {"type": "panel", "lx": _r(run), "ly": _r(max(2.1 * run, z - a)), "D": slab, "floorFinish": _r(g - CONCRETE * slab / 1000), "liveLoad": q,
                     "longEdges": "0" if stair["whole"] else "1", "shortEdges": "0", "cornersFree": "", "supportWidth": BEAMS[0][0], "fck": b["fck"], "fy": b["fy"]}}


def _balcony(b, shape, key, level, out, name) -> dict[str, Any]:
    depth = _balcony_depth(b, name, out)
    length = b["xs"][key[1]] if key[0] == "x" else b["ys"][key[2]]
    edge, live = _at_edge(b, shape, key, level, out), balcony_live(b, out)[1]
    return {"id": f"{name}/b", "from": _ends(key)[0], "to": _ends(key)[1], "storey": level + 1, "out": out, "length": length, "D": depth, "limit": _balcony_limit(b, shape, key, level),
            "bump": "wall" if (key, level) in shape["bumps"] else "roof" if (key, level) in shape["bumpRoofs"] else None,
            "dead": CONCRETE * depth / 1000 + FINISH + edge / out, "live": live,
            "send": {"type": "cantilever", "lx": _r(out), "ly": _r(length), "D": depth, "floorFinish": FINISH, "edgeLoad": _r(edge), "liveLoad": _r(live),
                     "shake": _r(quake.STICKS_OUT * quake.vertical(b["zone"], importance(b))),
                     "supportWidth": BEAMS[0][0], "fck": b["fck"], "fy": b["fy"]}}


def _simple_beam(b, size, span, load) -> dict[str, Any]:
    return {"from": "loads", "span": _r(span), "b": size[0], "D": size[1], "sectionType": "rectangular", "dead": _r(load["evenDead"]),
            "live": _r(load["evenLive"]), "selfWeight": "yes", "torsion": "", "points": "0", "moments": "tables", "supportType": "simply_supported", "ductile": "",
            "supportWidth": BEAMS[0][0], "fck": b["fck"], "fy": b["fy"]}


def _send_beam(b, even, key, line, size, load, ductile, per_floor) -> dict[str, Any]:
    spans, at = line
    up, own = load["up"], CONCRETE * size[0] * size[1] / 1e6
    points = load["points"] if len(load["points"]) <= 4 else []  # the beam page takes four
    dead, live = (load["plainDead"], load["plainLive"]) if points else (load["evenDead"], load["evenLive"])
    d = key[0]
    out = {"from": "loads", "span": _r(spans[at]), "b": size[0], "D": size[1], "sectionType": "rectangular", "dead": _r(up * dead + (up - 1) * own),
           "live": _r(up * live), "selfWeight": "yes", "torsion": "", "points": str(len(points)), "moments": "tables", "supportType": "continuous",
           "spanPosition": "interior" if up == 1 and 0 < at < len(spans) - 1 else "end", "ductile": "yes" if ductile else "",
           "supportWidth": _least_column(ductile), "fck": b["fck"], "fy": b["fy"]}
    for k, p in enumerate(points, 1):
        out.update({f"p{k}Dead": _r(up * p["dead"]), f"p{k}Live": _r(up * p["live"]), f"p{k}At": _r(p["at"])})
    if ductile:
        out.update(_eq_fields(b, len(spans), _spacing(even["y" if d == "x" else "x"]), per_floor))
    return out


def _spacing(gaps) -> float:
    """Width of building that the busiest inner frame looks after."""
    return max((p + q) / 2 for p, q in zip(gaps, gaps[1:])) if len(gaps) > 1 else gaps[0] / 2


def _eq_fields(b, bays, spacing, floor_weight) -> dict[str, Any]:
    return {"eqMode": "estimate", "eqZone": b["zone"], "eqSoil": b["soil"], "eqImportance": f"{importance(b):g}", "eqStoreys": int(b["floors"]),
            "eqStoreyHeight": _r(_storey(b)), "eqBays": bays, "eqFrameSpacing": _r(max(spacing, 2.0)), "eqFloorWeight": _r(floor_weight)}


def _send_column(b, even, c, ductile, per_floor) -> dict[str, Any]:
    i, j = c["at"]
    low, m = c["storeys"][0], c["moments"]
    # Whichever direction has fewer columns to share the earthquake decides.
    gaps, cross = (even["x"], even["y"]) if len(even["x"]) <= len(even["y"]) else (even["y"], even["x"])
    text = lambda v: _r(v) if v > 0.005 else ""  # noqa: E731
    # The bending of the beams across the plan acts along the depth D of the design page.
    return {"shape": "rect", "b": c["D"], "D": c["b"], "height": _r(c["height"]), "ends": "fixed",
            "pDead": _r(low["dead"] - c["own"]), "pLive": _r(low["live"]), "mxDead": text(m["xDead"]), "mxLive": text(m["xLive"]),
            "myDead": text(m["yDead"]), "myLive": text(m["yLive"]), "fck": b["fck"], "fy": b["fy"], "ductile": "yes" if ductile else "", "beamStrength": "",
            "eqBoth": "yes", "eqPosition": "outer" if i in (0, len(b["xs"])) or j in (0, len(b["ys"])) else "inner",
            "eqBeamSpan": _r(sum(gaps) / len(gaps)), **_eq_fields(b, len(gaps), _spacing(cross), per_floor)}


def _send_footing(b, c) -> dict[str, Any]:
    m = c["moments"]
    text = lambda v: _r(v) if v > 0.005 else ""  # noqa: E731
    return {"colShape": "rect", "colB": c["D"], "colD": c["b"], "colFck": b["fck"], "colBarDia": 16, "colBars": 8, "pDead": _r(c["footing"]["dead"]),
            "pLive": _r(c["footing"]["live"]), "mxDead": text(m["xDead"]), "mxLive": text(m["xLive"]), "myDead": text(m["yDead"]),
            "myLive": text(m["yLive"]), "sbc": b["sbc"], "depth": b["footDepth"], "L": "", "B": "", "D": "", "quake": "", "eqAxial": "", "eqMx": "", "eqMy": ""}


def _warnings(b, shape, columns, slab, beams, balconies, untied) -> list[str]:
    heights, closed = shape["heights"], shape["closed"]
    out = list(shape["back"])
    base = b["ground"]
    if base["kind"] == "blackCotton":
        out.append("Black cotton soil swells when wet and shrinks when dry, and can lift a house. It usually needs under-reamed piles (IS 2911 Part 3) or the soil replaced. Get a soil report first.")
    if base["kind"] == "fill":
        out.append("Do not build on filled ground without a soil report. Footings must go down to the natural soil below it.")
    if base["kind"] == "looseSand" and b.get("water") is not None and b["water"] < 10 and b["zone"] != "II":
        out.append("Loose sand with water in it can turn liquid in an earthquake. A soil engineer must check that before anything is built.")
    if b.get("water") is not None and b["water"] <= b["footDepth"]:
        out.append("The footings would stand in ground water. The pit needs pumping, and the soil report must give the strength for wet soil.")
    if b.get("settlement") and b["settlement"] > (75 if base["kind"] in ("stiffClay", "clay", "softClay", "blackCotton") else 50):
        out.append("The soil may sink more than single footings can take (IS 1904: about 50 mm on sand, 75 mm on clay). A raft or piles may be needed.")
    if b.get("salts") == "yes":
        out.append("Salts or chemicals in the soil attack concrete. Use the cement and concrete grade that IS 456 Table 4 gives for the amount found.")
    if b.get("slope") == "yes":
        out.append("On a slope or beside a deep cut the ground can slide. A soil engineer must check the slope before the footings are placed.")
    bores = borehole.every(b)
    for one in bores:
        out += [(f"{one['name']}: " if len(bores) > 1 else "") + t for t in borehole.warnings(one["rows"], b["footDepth"])]
    out += ground_view.liquid(b)
    for x in balconies:
        if x["out"] > x["limit"] + 1e-9:
            out.append(f"The {'part that sticks out' if x['bump'] else 'balcony'} at {x['id'].replace('/b', '')} sticks out {x['out']:g} m. The room behind can hold at most {x['limit']:g} m.")
    carry = [m for m in beams if m.get("long") and m["span"] > 6]
    if carry:
        out.append(f"Beam{'s' if len(carry) > 1 else ''} {', '.join(m['id'] for m in carry)} {'run' if len(carry) > 1 else 'runs'} more than 6 m between columns and "
                   f"{'hold' if len(carry) > 1 else 'holds'} up other beams. If such a beam fails, everything on it falls, so an engineer must check this frame before it is built.")
    if not b.get("wind"):
        out.append(f"The wind speed is assumed ({wind.ASSUMED} m/s). Choose the one for your place under Ground and weather.")
    if any(low > 1.25 * high for low, high in zip(b["tall"], b["tall"][1:])) and b["zone"] != "II":
        out.append("A tall floor under a lower one bends more in an earthquake (a soft storey). Its columns should be thicker, and an engineer must check them.")
    if max(m["span"] for m in beams) > 6:
        out.append("A gap over 6 m between columns needs deep beams. Another column is usually cheaper.")
    if b["zone"] != "II":
        if len(heights) < len(b["xs"]) * len(b["ys"]):
            out.append("A building that is not a full rectangle twists in an earthquake. An engineer must check that.")
        rooms = [sum(closed(bay, s) for bay in heights) for s in range(1, b["floors"] + 1)]
        if any(low < 0.5 * high for low, high in zip(rooms, rooms[1:])):
            out.append("An open floor under a floor with walls is a soft storey, the most common way buildings collapse in earthquakes. "
                       "It needs much stronger columns or concrete walls, designed by an engineer.")
        if len(set(heights.values())) > 1:
            out.append("Upper floors that are smaller than the ones below draw more earthquake force to the step. An engineer must check that.")
    if any(shape["heights"][bay] == s for (bay, s), one in shape["stairs"].items() if one["kind"] != "lift"):
        out.append("A stair goes up to the roof. Cover its opening with a small room, and add that room's weight before building.")
    kinds = {one["kind"] for one in shape["stairs"].values()}
    if "lift" in kinds:
        out.append("Lift makers differ. Get the maker's drawing with the well, pit and loads before anything is built, and check it against the sizes here."
                   + (" The brick walls of the well above the roof need concrete bands and bars at the corners, so that an earthquake cannot shake them down." if b["zone"] != "II" else ""))
    if any(one.get("count", 1) > 1 for one in shape["stairs"].values()):
        out.append("Lifts side by side share one well here, with a steel beam between them at every floor. Ask the fire office and the lift maker before building: some want a wall between them, or a lift for firemen in a well of its own.")
    if shape["tanks"]:
        out.append("Strap the water tank down, and do not put a bigger one there later: the beams and columns under it are designed for this one.")
    if kinds - {"lift"} and b["zone"] != "II":
        out.append("Stairs stiffen the frame like a brace, and a half-way landing makes its columns short. Both draw earthquake force. The columns at the landing get close ties over their whole height, but an engineer must check the stair with the frame.")
    if shape["balconies"]:
        out.append("A balcony hangs from its top bars. They must run back into the room for at least one and a half times its depth, and must not be pushed down while concrete is poured.")
    loose = [t for t in untied if t["want"] and t["possible"]]
    if loose:
        names = ", ".join(f"{node(*t['from'])}-{node(*t['to'])}" for t in loose[:4]) + (" and more" if len(loose) > 4 else "")
        out.append(f"No beam in the ground at {names}, where one is needed. " + ("A wall there needs its own footing. " if any(t["wall"] for t in loose) else "")
                   + ("In this earthquake zone footings must be tied together." if tie_beams.ties_needed(b["zone"], b.get("soilKind")) else ""))
    if b["footDepth"] > 3:
        out.append("Footings deeper than 3 m make the lowest columns long. An engineer must check them, and piles may cost less.")
    if b["sbc"] - EARTH * b["footDepth"] < 0.4 * b["sbc"]:
        out.append("Most of this soil's strength goes to carrying the earth above the footings. Ask for the soil strength at the depth you chose.")
    if slab >= 200:
        out.append("The slab is thick for these rooms. Splitting the widest room would make it thinner.")
    return out


def _assumptions(b, slab, cores=(), slanted=False) -> list[str]:
    outer, inner = b["wall"]
    name, density, out, inside = WALLS[b["walls"]]
    base = b["ground"]
    walls = "No walls." if not density else (f"{name} walls: {b.get('wallOut') or out:g} mm outside ({outer:.1f} kN/m²), with no deduction for doors and windows. "
        + {"none": "No inner walls.", "beams": f"Inner walls {b.get('wallIn') or inside:g} mm ({inner:.1f} kN/m²) on every beam line."}.get(
            b["inner"], f"Inner walls {b.get('wallIn') or inside:g} mm ({inner:.1f} kN/m²), spread over the floors at {INNER.get(b['inner']) or _number(b['inner']) or 0:.2f} m of wall per m², "
                        "at least 1 kN/m² (IS 875-2 Cl. 3.1.2). Their exact place does not matter."))
    soil = {"report": "from your soil report", "own": "entered by you, not checked against a soil report", "assumed": "assumed, because no value was given", "layers": "estimated from the soil layers (IS 6403), for a soil engineer to confirm"}[base["source"]]
    return [f"Slab {slab} mm, concrete M{b['fck']:g}, steel Fe{b['fy']:g}. Automatic beams and columns are the smallest usual size for their load and an estimated earthquake, made bigger where the full design needs it.",
            f"Live load {USES[b['use']][1]:g} kN/m² on floors and {ROOF_LIVE:g} on the roof (IS 875-2). Finishes {FINISH:g} and {ROOF_FINISH:g} kN/m².", walls,
            "Beams, columns and footings are designed for a frame analysis of the whole building: each floor under its own load (IS 456 Cl. 22.4), and the whole frame "
            "pushed by the earthquake both ways, with twisting (IS 1893), or by the wind (IS 875-3), whichever is worse for each part. Concrete is taken as cracked then, and walls as weight only, not as strength.",
            "Plinth beams hold the columns at the ground, and share in the earthquake. Foundation tie beams lie just above the footings. Both are designed for a pull and a push of at least 5% of the larger column load where the zone or the soil asks for ties (IS 1893 Cl. 7.12.1).",
            *(["The feet of the columns are held firmly in one look at the earthquake and the wind. In two more the footings turn and sink on soil springs, half and twice as stiff as is likely for the safe pressure. "
               "The worst of the three counts for each part. The springs are an estimate for a soil engineer to confirm."] if b.get("springs") else []),
            *(["The concrete walls of the lift stand on a raft and share the earthquake and the wind with the frames, once held firmly at the foot and once rocking on the soil. "
               "The frames alone can take a quarter of the earthquake as well (IS 1893 Cl. 7.2.7). The share of the push that goes through the beam over the lift door is an estimate."] if cores else []),
            *(["Slanted beams run from column to column and are part of the frame, designed with their ends held firmly and again free to turn, for the worse of the two. "
               "The triangle of slab behind one is designed as the square slab with the same circle inside. The slab on one side twists a slanted beam. It is designed for that twist, but for no more than cracks it, and in zones III to V for all of that. The columns at its ends take the twist as bending."] if slanted else []),
            "The loads listed for each part give half of a beam to each of its columns; the design adds what the stiffness of the frame moves. "
            "Of what stands on a roof, only the water tanks on the plan are counted, full of water.",
            f"Wind {b.get('wind') or wind.ASSUMED:g} m/s{'' if b.get('wind') else ', assumed because no place was given'}, {wind.SITES[b.get('site') or 'few'].lower()}"
            f"{', near a cyclone coast' if b.get('cyclone') == 'yes' else ''}. The ground is taken as flat: on a hill the wind is stronger.",
            f"Footings {b['footDepth']:g} m deep. Safe soil pressure {b['sbc']:g} kN/m², {soil}."]


# ---- Suggestions ----

def ideas(b: dict[str, Any]) -> list[dict[str, Any]]:
    """Changes that save concrete or make the building safer. Each has the
    form fields it would set, already tried with loads()."""
    now = loads(b)
    shape, top = _shape(_settle(b)), now["total"]["concrete"]
    sizes = b.get("sizes") or {}
    out = []
    # An extra beam across the biggest rooms, so the whole slab can be thinner.
    rooms = [(k, room) for k in shape["plan"] for room in _rooms(shape, k)]
    short = {(k, room): max((min(p[2], p[3]) for p in _panels(b, shape, room, k)), default=0.0) for k, room in rooms}
    best = None
    for part in (0.95, 0.8, 0.65):
        cuts = [[*room[0], k, "x" if _size(b, room)[1] >= _size(b, room)[0] else "y", 0.5] for (k, room), v in short.items()
                if v > part * max(short.values()) and v >= 3 and (*room[0], k) not in shape["splits"]]
        if not cuts:
            continue
        tried = {"splits": [*(b.get("splits") or []), *cuts]}
        r = loads({**b, **tried})
        saved = top - r["total"]["concrete"]
        if r["slab"] < now["slab"] and saved > 0.02 * top and (best is None or saved > best[0]):
            best = (saved, tried, r, sorted({shape["room"][((c[0], c[1]), c[2])] for c in cuts}))
    if best:
        saved, tried, r, where = best
        rooms = ", ".join(f"{node(*low)}-{node(high[0] + 1, high[1] + 1)}" for low, high in where)
        out.append({"title": f"Put an extra beam across {'room' if len(where) == 1 else 'rooms'} {rooms}", "set": tried,
                    "why": f"One slab thickness is used everywhere, and the widest room sets it. With a beam across it the slab goes from {now['slab']} to {r['slab']} mm. "
                           f"That saves about {saved:.0f} m³ of concrete ({100 * saved / top:.0f}%), and the building gets lighter, so the earthquake push is smaller too. "
                           "The beam needs no columns. It shows below the ceiling, so put a wall under it if you can."})
    big = {m["id"] for m in now["beams"] + now["ties"] if m["mine"] and m["b"] * m["D"] > 1.4 * m["auto"][0] * m["auto"][1]} \
        | {c["id"] for c in now["columns"] if c["mine"] and c["b"] * c["D"] > 1.4 * c["auto"] ** 2}
    if big:
        tried = {"sizes": {k: v for k, v in sizes.items() if k not in big}}
        saved = top - loads({**b, **tried})["total"]["concrete"]
        if saved > 0.05:
            out.append({"title": f"Use a smaller size for {', '.join(sorted(big))}", "set": tried,
                        "why": f"The size chosen by hand is much bigger than the load needs. The automatic size saves about {saved:.1f} m³ of concrete."})
    limits = {}
    for (key, level), out_by in shape["balconies"].items():
        if out_by > min(_balcony_limit(b, shape, key, level), 1.5):
            if (key, level) in shape["bumps"] or (key, level) in shape["bumpRoofs"]:
                continue  # drawn that way
            limits[(*key, level + 1)] = min(_balcony_limit(b, shape, key, level), 1.5)
    if limits:
        out.append({"title": f"Make the balconies {min(limits.values()):g} m deep at most" if len(set(limits.values())) == 1 else "Make the deepest balconies smaller",
                    "set": {"balconies": [[*o[:4], limits.get(tuple(o[:4]), o[4])] for o in b["balconies"]]},
                    "why": "A balcony is held on one side only, so its bending grows with the square of its depth: 2 m bends almost twice as much as 1.5 m."})
    whole = lambda o: _size(b, shape["room"][((o[0], o[1]), o[2])])[1 if o[3] == "x" else 0]  # noqa: E731
    thin = [o for o in b.get("splits") or [] if (o[0], o[1], o[2]) in shape["splits"] and (o[0], o[1], o[2]) not in shape["trim"] and min(o[4], 1 - o[4]) * whole(o) < 1.2 - 1e-9]
    if thin:
        def moved(o):
            near = min(1.2 / whole(o), 0.5)
            return [*o[:4], round(min(max(o[4], near), 1 - near), 3)]
        names = ", ".join(sorted({f"{node(*low)}-{node(high[0] + 1, high[1] + 1)}" for low, high in (shape["room"][((o[0], o[1]), o[2])] for o in thin)}))
        out.append({"title": f"Move the extra beam in {names} further from the wall", "set": {"splits": [moved(o) if o in thin else o for o in b["splits"]]},
                    "why": "A strip of slab under 1.2 m wide hardly helps: the wide part still sets the thickness, and two beams side by side are hard to build."})
    if (b.get("footDepth") or 1.5) < 1:
        out.append({"title": "Take the footings down to 1.5 m", "set": {"footDepth": 1.5},
                    "why": "Soil near the surface swells when wet and shrinks when dry. Deeper footings stand on steadier soil."})
    return out


# ---- A description in words ----

_WORDS = {"single": 1, "one": 1, "double": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUMBER = r"(\d+(?:\.\d+)?)"
_FEET = r"(?:feet|foot|ft|'|′)"
# IS 1893 (Part 1):2016, Annex E. The last ones of each row are not printed there: they lie in that zone on its map (Fig. 1).
CITIES = {
    "II": "ajmer allahabad prayagraj aurangabad bangalore bengaluru bhilai bhopal chitradurga cuddalore gulbarga kalaburagi hyderabad jaipur jamshedpur "
          "jhansi jodhpur kota kurnool madurai mysuru mysore nagpur nagarjunasagar pondicherry puducherry raipur ranchi rourkela sironj thanjavur "
          "tiruchirappalli trichy udaipur visakhapatnam vishakhapatnam vizag indore",
    "III": "agra ahmedabad asansol bareilly belgaum belagavi bhatinda bathinda bhubaneswar bhubaneshwar bijapur bikaner bokaro burdwan calicut kozhikode "
          "chennai coimbatore cuttack dharwad dharmapuri durgapur gaya jabalpur kakrapara kalpakkam kanchipuram kanpur karwar kochi kolkata lucknow "
          "mangaluru mangalore mumbai nashik nasik nellore osmanabad panjim panaji patiala pune rajkot salem solapur surat tarapur thane "
          "thiruvananthapuram trivandrum tiruvannamalai vadodara varanasi vellore vijayawada goa",
    "IV": "almora ambala amritsar bahraich barauni bulandshahr chandigarh darjeeling dehradun delhi gangtok gorakhpur ludhiana moradabad munger mungher "
          "nainital patna pilibhit roorkee shimla noida gurugram gurgaon",
    "V": "bhuj darbhanga guwahati imphal jorhat kohima mandi sadiya shillong srinagar tezpur aizawl agartala itanagar",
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
    town = next((w for w in re.findall(r"[a-z]+", t) if wind.city_speed(w)), None)
    if town:
        out["wind"] = wind.city_speed(town)
        out["cyclone"] = "yes" if town in wind.COAST else "no"
        seen.append(f"wind {out['wind']} m/s" + (" near a cyclone coast" if out["cyclone"] == "yes" else ""))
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
