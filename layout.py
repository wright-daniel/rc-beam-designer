"""
layout.py

Where beams and columns go under a plan of any shape made of straight walls.

A regular grid carries every turn of the outline through the whole building,
which puts columns side by side where wings of different widths meet. Here the
plan is cut into rectangles the way an engineer would do it:

1. Every outside wall, of any storey, gets a beam.
2. Where the outline turns inwards, a beam carries one of the two walls on to
   the next beam. The line that follows an inner wall, meets another corner
   and leaves no narrow strip is taken.
3. Rectangles that are too large for one slab are cut again, on inner walls
   or in line with the beams next door where that keeps the spans near the
   aim (SPACING).
4. Columns stand where beams meet. One that would stand too close to its
   neighbour is left out where the beam can run on past it to columns on both
   sides, and the beam that ends there rests on it (building._column_reason).

The answer is in the form building.py takes: grid lines, some of which cross
rooms without a beam or a column on them, with goneBeams and goneColumns.
"""

from __future__ import annotations

import math
from typing import Any

import building

# m: gap aimed at between columns, the longest one, and how close is too close
SPACING = {"usual": (4.0, 6.0, 2.5), "fewer": (5.5, 7.5, 3.5), "closer": (3.0, 4.5, 2.0)}
STRIP = 1.8   # m, a slab narrower than this is avoided
SNAP = 0.3    # m, new lines closer than this to another one move onto it

Spacing = str | tuple[float, ...]  # a name of SPACING, or its three numbers and then the first two down the plan
Cell = tuple[int, int]
Edge = tuple[str, int, int]
Box = tuple[float, float, float, float]


def rule(spacing: Spacing) -> tuple[float, float, float, float, float]:
    """The gap aimed at and the longest one across the plan, how close is too close, and the first two again down the plan."""
    got = SPACING[spacing] if isinstance(spacing, str) else tuple(spacing)
    return got if len(got) == 5 else (*got, *got[:2])


def _around(cell: Cell) -> list[tuple[Edge, Cell]]:
    i, j = cell
    return [(("x", i, j), (i, j - 1)), (("x", i, j + 1), (i, j + 1)), (("y", i, j), (i - 1, j)), (("y", i + 1, j), (i + 1, j))]


def outline(cells: set[Cell]) -> set[Edge]:
    return {edge for cell in cells for edge, other in _around(cell) if other not in cells}


def _areas(cells: set[Cell], walls: set[Edge]) -> list[set[Cell]]:
    """The cells in groups that no wall runs through."""
    left, out = set(cells), []
    while left:
        todo = [left.pop()]
        group = set(todo)
        while todo:
            for edge, other in _around(todo.pop()):
                if other in left and edge not in walls:
                    left.discard(other)
                    group.add(other)
                    todo.append(other)
        out.append(group)
    return sorted(out, key=min)


def _bounds(cells: set[Cell]) -> tuple[int, int, int, int]:
    return min(i for i, _ in cells), min(j for _, j in cells), max(i for i, _ in cells) + 1, max(j for _, j in cells) + 1


def _length(xs, ys, edge: Edge) -> float:
    d, i, j = edge
    return xs[i + 1] - xs[i] if d == "x" else ys[j + 1] - ys[j]


def _run(cells: set[Cell], node: Cell, d: str, way: int) -> list[Edge]:
    """The edges inside an area, straight on from a point until its outline."""
    (i, j), out = node, []
    while True:
        edge = (d, i if d == "y" or way > 0 else i - 1, j if d == "x" or way > 0 else j - 1)
        _, a, b = edge
        sides = {(a, b), (a, b - 1)} if d == "x" else {(a, b), (a - 1, b)}
        if not sides <= cells:
            return out
        out.append(edge)
        i, j = (i + way, j) if d == "x" else (i, j + way)


def _cut_corner(xs, ys, cells: set[Cell], inner: set[Edge], corners: set[Cell]) -> list[Edge]:
    """The best beam that carries on a wall where the outline of this area turns inwards."""
    best = None
    edge_of = outline(cells)
    for i, j in sorted({(e[1] + a, e[2] + b) for e in edge_of for a in (0, 1) for b in (0, 1)}):
        if sum(c in cells for c in ((i, j), (i - 1, j), (i, j - 1), (i - 1, j - 1))) != 3:
            continue
        for d, way in (("x", 1), ("x", -1), ("y", 1), ("y", -1)):
            run = _run(cells, (i, j), d, way)
            if not run:
                continue
            length = sum(_length(xs, ys, e) for e in run)
            on_wall = sum(_length(xs, ys, e) for e in run if e in inner)
            ends = {(e[1] + a, e[2] + b) for e in run for a, b in ((0, 0), (1, 0) if d == "x" else (0, 1))} - {(i, j)}
            end = max(ends, key=lambda n: abs(n[0] - i) + abs(n[1] - j))
            cost = length - 1.2 * on_wall - (3.0 if end in corners else 0.0)
            # Narrow strips beside the new beam, and an end just beside another corner.
            at = ys[j] if d == "x" else xs[i]
            low, high = sorted((xs[i], xs[end[0]]) if d == "x" else (ys[j], ys[end[1]]))
            for e in edge_of:
                if e[0] != d:
                    continue
                gap = abs((ys[e[2]] if d == "x" else xs[e[1]]) - at)
                a, z = (xs[e[1]], xs[e[1] + 1]) if d == "x" else (ys[e[2]], ys[e[2] + 1])
                if 1e-9 < gap < STRIP and min(z, high) - max(a, low) > 1e-9:
                    cost += 4.0 * (STRIP - gap) * (min(z, high) - max(a, low))
            if end not in corners:
                near = min((abs(xs[a] - xs[end[0]]) + abs(ys[b] - ys[end[1]]) for a, b in corners if a == end[0] or b == end[1]), default=9.0)
                cost += 2.0 * max(STRIP - near, 0.0)
            if best is None or cost < best[0] - 1e-9:
                best = cost, run
    return best[1]


def _cuts(low: float, high: float, aim: float, longest: float, liked: dict[float, float], near: list[float]) -> list[float]:
    """Positions that split low..high into gaps near `aim`, on the liked ones where that helps."""
    spots = {p for p in liked if low + 1.0 <= p <= high - 1.0}
    fewest = math.ceil((high - low) / longest - 1e-9)
    for parts in {fewest, fewest + 1, max(round((high - low) / aim), 1)}:
        spots |= {round(low + (high - low) * k / parts, 2) for k in range(1, parts)}
    at = [low, *sorted(p for p in spots if low < p < high), high]
    best: list[tuple[float, int]] = [(0.0, 0)]
    for k in range(1, len(at)):
        options = []
        for p in range(k):
            gap = at[k] - at[p]
            cost = best[p][0] + 1 + 0.35 * (gap - aim) ** 2 + (50 + gap if gap > longest + 1e-9 else 0) + (4 * (2.5 - gap) if gap < 2.5 else 0)
            if k < len(at) - 1:
                close = min((abs(n - at[k]) for n in near), default=0.0)
                cost -= liked.get(at[k], 0.0)
                cost += 1.0 * (STRIP - close) if 1e-9 < close < STRIP else 0.0  # its column would stand just beside another
            options.append((cost, p))
        best.append(min(options))
    out, k = [], len(at) - 1
    while k:
        k = best[k][1]
        if k:
            out.append(at[k])
    return sorted(out)


def _divide(box: Box, spacing: Spacing, walls: list[tuple[str, float, float, float]], known: set[tuple[float, float]]) -> list[Box]:
    """A rectangle cut into slabs. walls: inner walls (direction, position, start, end). known: points where beams already meet."""
    x0, y0, x1, y1 = box
    aim, longest, _, aim_y, longest_y = rule(spacing)

    def across(d, low, high, a, z, aim, limit):
        liked: dict[float, float] = {}
        for way, at, s, e in walls:
            lap = min(e, z) - max(s, a)
            if way == d and lap > 1e-9:
                liked[at] = min(liked.get(at, 0.0) + 0.9 * lap / (z - a), 0.9)
        points = [(x if d == "y" else y) for x, y in known if (y in (a, z) and low < x < high if d == "y" else x in (a, z) and low < y < high)]
        for p in points:
            liked[p] = liked.get(p, 0.0) + 0.4
        return _cuts(low, high, aim, limit, liked, [*points, low, high])

    across_x = across("y", x0, x1, y0, y1, aim, longest)
    wide = max(b - a for a, b in zip([x0, *across_x], [*across_x, x1]))
    across_y = across("x", y0, y1, x0, x1, aim_y, longest_y if wide <= building.WIDEST else min(longest_y, building.WIDEST))
    xs, ys = [x0, *across_x, x1], [y0, *across_y, y1]
    return [(a, b, c, e) for a, c in zip(xs, xs[1:]) for b, e in zip(ys, ys[1:])]


def _snapped(boxes: list[Box], fixed: tuple[list[float], list[float]]) -> list[Box]:
    """Bring new lines onto fixed ones, or each other, where they nearly meet."""
    to = []
    for axis in (0, 1):
        on = sorted(fixed[axis])
        moved = {p: p for p in on}
        for p in sorted({v for b in boxes for v in (b[axis], b[axis + 2])} - set(on)):
            near = min(on, key=lambda q: abs(q - p))
            moved[p] = near if abs(near - p) < SNAP - 1e-9 else p
            if moved[p] == p:
                on.append(p)
        to.append(moved)
    return [(to[0][a], to[1][b], to[0][c], to[1][d]) for a, b, c, d in boxes]


def arrange(xs: list[float], ys: list[float], tall: dict[Cell, int], opened: set[tuple[int, int, int]], inner: set[Edge], spacing: Spacing = "usual",
            zone: str = "V", ends=((), ()), stay=()) -> dict[str, Any]:
    """xs, ys: positions of lines through every turn of the outlines and every
    inner wall, m. tall: storeys over each cell. opened: (i, j, storey) without
    walls. ends: positions in xs and ys that need a line but no beam, where a
    balcony ends. stay: (x, y) of columns that a slanted beam stands on. Returns the fields of building.py, with the beams and columns to show."""
    cells = {c for c, h in tall.items() if h}
    top = max(tall.values())
    walls: set[Edge] = set()
    for s in range(1, top + 1):
        here = {c for c in cells if tall[c] >= s}
        walls |= outline(here) | outline({c for c in here if (*c, s) not in opened})
    turns = {n for n in {(e[1] + a, e[2] + b) for e in walls for a in (0, 1) for b in (0, 1)} if _turns(walls, n)}
    corners = set(turns)
    beams, boxes = set(walls), []
    todo = _areas(cells, beams)
    while todo:
        area = todo.pop()
        i, j, p, q = _bounds(area)
        if len(area) == (p - i) * (q - j):
            boxes.append((xs[i], ys[j], xs[p], ys[q]))
            continue
        run = _cut_corner(xs, ys, area, inner, corners)
        beams |= set(run)
        corners |= {n for e in run for n in _ends(e) if _turns(beams, n)}
        todo += _areas(area, beams)
    lines = [(d, ys[j] if d == "x" else xs[i], xs[i] if d == "x" else ys[j], xs[i + 1] if d == "x" else ys[j + 1]) for d, i, j in sorted(inner - walls)]
    known = {(xs[i], ys[j]) for i, j in corners}
    slabs: list[Box] = []
    for box in sorted(boxes, key=lambda b: (-(b[2] - b[0]) * (b[3] - b[1]), b)):
        new = _divide(box, spacing, lines, known)
        known |= {(x, y) for a, b, c, d in new for x, y in ((a, b), (c, b), (a, d), (c, d))}
        slabs += new
    needed = tuple(sorted({at[n[k]] for n in turns} | set(ends[k])) for k, at in enumerate((xs, ys)))
    slabs = _snapped(slabs, needed)
    return _grid(xs, ys, needed, slabs, tall, opened, spacing, zone, stay)


def choices(make) -> list[dict[str, Any]]:
    """The numbers of columns that these rooms can stand on, fewest first, each with the spacing that gives it.
    make: spacing -> the answer of arrange, or None."""
    found: dict[int, tuple[float, ...]] = {}
    aims = (3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5)
    # Even spacing both ways first, as it gives the squarest slabs.
    for aim, down in sorted(((a, d) for a in aims for d in aims if abs(a - d) <= 2), key=lambda p: abs(p[0] - p[1])):
        for close in (0.6, 0.8):
            tried = (aim, min(aim + 2.0, 7.5), round(close * min(aim, down), 2), down, min(down + 2.0, 7.5))
            got = make(tried)
            if got:
                found.setdefault(len(got["columns"]), tried)
    return [{"columns": n, "spacing": list(tried)} for n, tried in sorted(found.items())]


def _ends(edge: Edge) -> tuple[Cell, Cell]:
    d, i, j = edge
    return (i, j), (i + 1, j) if d == "x" else (i, j + 1)


def _turns(beams: set[Edge], node: Cell) -> bool:
    """Beams meet here at an angle, or one ends."""
    i, j = node
    x = [("x", i - 1, j) in beams, ("x", i, j) in beams]
    y = [("y", i, j - 1) in beams, ("y", i, j) in beams]
    return any(x + y) and not (all(x) and not any(y) or all(y) and not any(x))


def _grid(old_x, old_y, needed, slabs, tall, opened, spacing, zone, stay=()) -> dict[str, Any]:
    """The slabs on grid lines, and the columns under them."""
    gx = sorted({v for b in slabs for v in (b[0], b[2])} | set(needed[0]))
    gy = sorted({v for b in slabs for v in (b[1], b[3])} | set(needed[1]))
    ix, iy = {v: n for n, v in enumerate(gx)}, {v: n for n, v in enumerate(gy)}
    inside = lambda at, v: next((n for n, (a, z) in enumerate(zip(at, at[1:])) if a <= v < z), -1)  # noqa: E731
    was = {(i, j): (inside(old_x, (gx[i] + gx[i + 1]) / 2), inside(old_y, (gy[j] + gy[j + 1]) / 2)) for i in range(len(gx) - 1) for j in range(len(gy) - 1)}
    high = {c: tall.get(old, 0) for c, old in was.items()}
    top = max(high.values())
    beams: set[Edge] = set()
    for a, b, c, d in slabs:
        i, j, p, q = ix[a], iy[b], ix[c], iy[d]
        beams |= {("x", n, m) for n in range(i, p) for m in (j, q)} | {("y", n, m) for n in (i, p) for m in range(j, q)}
    inner = [(e, [c, o]) for c in high for e, o in _around(c) if o in high and o > c]
    gone_beams = [[*e, s] for s in range(1, top + 1) for e, two in sorted(inner) if e not in beams and all(high[c] >= s for c in two)]
    gaps = lambda at: [round(z - a, 2) for a, z in zip(at, at[1:])]  # noqa: E731
    out = {"xs": gaps(gx), "ys": gaps(gy), "floors": top, "off": [[*c, h] for c, h in sorted(high.items()) if h < top],
           "open": [[*c, s] for c, old in sorted(was.items()) for s in range(1, high[c]) if (*old, s) in opened], "goneBeams": gone_beams}
    nodes = {(i + a, j + b) for (i, j), h in high.items() if h for a in (0, 1) for b in (0, 1)}
    fixed = {n for n in nodes if any(abs(gx[n[0]] - x) < 1e-6 and abs(gy[n[1]] - y) < 1e-6 for x, y in stay)}
    keep = {n for n in nodes if _turns(beams, n)} | fixed
    out["goneColumns"] = _thin(out, nodes, keep, beams, gx, gy, spacing, zone, fixed)
    gone = {(i, j) for i, j, _ in out["goneColumns"]}
    out["columns"] = [[gx[i], gy[j]] for i, j in sorted(nodes - gone)]
    out["beams"] = _straight(beams, gx, gy)
    out["lines"] = [gx, gy]
    out["pieces"] = [list(e) for e in sorted(beams)]
    return out


def _straight(beams: set[Edge], gx, gy) -> list[list[float]]:
    """The beams as [x1, y1, x2, y2], pieces in line put together."""
    out = []
    for e in sorted(beams):
        d, i, j = e
        if (d, i - 1, j) in beams and d == "x" or (d, i, j - 1) in beams and d == "y":
            continue
        n = 1
        while (d, i + n, j) in beams if d == "x" else (d, i, j + n) in beams:
            n += 1
        out.append([gx[i], gy[j], gx[i + n], gy[j]] if d == "x" else [gx[i], gy[j], gx[i], gy[j + n]])
    return out


def _thin(fields, nodes, keep, beams, gx, gy, spacing, zone, fixed) -> list[list[int]]:
    """Columns left out: where no beams meet, and those too close to others where a beam can run on past them."""
    _, longest, close, _, longest_y = rule(spacing)
    longest = max(longest, longest_y)
    b = {**fields, "zone": zone, "goneColumns": [[*n, 1] for n in sorted(nodes - keep)]}
    # Straight runs longer than one beam can be keep a column in between.
    shape = building._shape(b)
    left = set(keep) | {n for n in nodes - keep if n not in shape["gone"]}
    refused: set[Cell] = set(fixed)
    while True:
        near = []
        for d in "xy":
            rows: dict[int, list[Cell]] = {}
            for n in left:
                rows.setdefault(n[1 if d == "x" else 0], []).append(n)
            for row in rows.values():
                row.sort()
                for one, two in zip(row, row[1:]):
                    between = [(d, k, one[1]) for k in range(one[0], two[0])] if d == "x" else [(d, one[0], k) for k in range(one[1], two[1])]
                    gap = gx[two[0]] - gx[one[0]] + gy[two[1]] - gy[one[1]]
                    if gap < close - 1e-9 and all(e in beams for e in between):
                        near += [(gap, one), (gap, two)]
        # First the ones closest to a neighbour, and of those the ones that join the fewest beams.
        near = sorted({(round(g, 3), sum(n in _ends(e) for e in beams), n) for g, n in near if n not in refused})
        for _, _, n in near:
            tried = [[*c, 1] for c in sorted(nodes - left | {n})]
            shape = building._shape({**b, "goneColumns": tried})
            if len(shape["gone"]) == len(tried) and _longest(b, shape) <= longest + 1e-9:
                left.discard(n)
                break
            refused.add(n)
        else:
            return [[*n, 1] for n in sorted(nodes - left)]


def _longest(b, shape) -> float:
    return max((building._length(b, key) for k in shape["plan"] for key in building._frame(shape, k)), default=0.0)
