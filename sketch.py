"""
sketch.py

Turns plans drawn as walls into a structure: column lines, rooms and the
length of the inner walls, in the form building.py takes.

plans: one list of walls per storey, from the ground up. A wall is
[x1, y1, x2, y2] in m and runs straight across or straight down. Doors and
windows are drawn through. Drawings are read the way a person would read them:

1. Walls that nearly meet are joined, and gaps such as doors are closed.
2. Rooms: every area the walls close off from the outside.
3. Column lines, the same ones on every floor so that columns stand on each
   other: every line where an outline turns has to be one. Turns closer than
   1 m share a line. Of the inner walls, those are taken that keep columns
   about 3 to 5 m apart, long walls first. A line is added where a gap would
   pass 6 m with no wall in it.
4. Inner walls that are not on a column line add no beams. Their length is
   counted, as metres per m2 of floor, and building.py spreads their weight.

What cannot be read raises SketchError with the spots to look at.
"""

from __future__ import annotations

import math
from typing import Any

NEAR = 0.3   # m, walls closer than this are taken as one line
LEAST = 1.0  # m, smallest gap between column lines
MOST = 10.0
MAX_LINES = 8
MAX_WALLS = 200
SIZE = 40.0  # m
JOIN = (0.0, 0.6, 1.1, 1.6)  # m, how far a loose end may be from the wall it was meant to meet
WIDE = (2.1, 3.1)            # m, only when nothing closes otherwise
SPACING = {"usual": (4.0, 6.0), "fewer": (5.5, 7.5), "closer": (3.0, 4.5)}  # m between columns: aimed at, and before a line is added

Lines = list[tuple[float, float, float]]  # (position, start, end)
Cell = tuple[int, int]


class SketchError(ValueError):
    """marks: the spots [x, y] to look at. storey: the drawing they are in, from 1."""

    def __init__(self, message: str, marks=(), storey: int | None = None):
        super().__init__(message)
        self.marks = [list(m) for m in marks]
        self.storey = storey


def _tidy(walls) -> tuple[Lines, Lines]:
    """Walls as (position, start, end): those running down (at x) and across (at y)."""
    down, across = [], []
    for x1, y1, x2, y2 in walls:
        if not all(math.isfinite(v) and -1e-6 <= v <= SIZE for v in (x1, y1, x2, y2)):
            raise SketchError("A wall is outside the paper.")
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) > 1e-6:
            down.append((x1, min(y1, y2), max(y1, y2)))
        elif abs(y1 - y2) < 1e-6 and abs(x1 - x2) > 1e-6:
            across.append((y1, min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) > 1e-6:
            raise SketchError("Walls must run straight across or straight down.", [(x1, y1), (x2, y2)])
    return down, across


def _snap(values, gap) -> dict[float, float]:
    """Each value -> the first value of its group."""
    out: dict[float, float] = {}
    start = None
    for v in sorted(set(values)):
        if start is None or v - start >= gap - 1e-9:
            start = v
        out[v] = start
    return out


def _loose(walls: Lines, others: Lines) -> list[tuple[float, float, int]]:
    """Ends (position, end, direction) of `walls` that touch nothing."""
    out = []
    for n, (at, a, z) in enumerate(walls):
        for end, way in ((a, -1), (z, 1)):
            if any(p == end and s <= at <= e for p, s, e in others):
                continue
            if any(k != n and w[0] == at and w[1] <= end <= w[2] for k, w in enumerate(walls)):
                continue
            out.append((at, end, way))
    return out


def _join(walls: Lines, others: Lines, reach: float) -> Lines:
    """Pieces that carry loose ends on to the nearest wall, up to `reach`."""
    out = []
    for at, end, way in _loose(walls, others):
        ahead = [p for p, s, e in others if s - reach <= at <= e + reach]
        ahead += [s if way > 0 else e for p, s, e in walls if p == at]
        gaps = [way * (p - end) for p in ahead if 0 < way * (p - end) <= reach + 1e-9]
        if gaps:
            out.append((at, *sorted((end, end + way * min(gaps)))))
    return out


class _Plan:
    """One storey on the wall lines xs, ys that all storeys share."""

    def __init__(self, xs, ys, down: Lines, across: Lines):
        self.xs, self.ys = xs, ys
        self.ix, self.iy = {v: n for n, v in enumerate(xs)}, {v: n for n, v in enumerate(ys)}
        self.down, self.across = down, across
        self.drawn = self._edges(down, across)
        loose = _loose(down, across), _loose(across, down)
        self.loose = [(at, end) for at, end, _ in loose[0]] + [(end, at) for at, end, _ in loose[1]]
        best: tuple[float, set[Cell], set] = (0.0, set(), set())
        for reach in JOIN + WIDE:
            if reach in WIDE and best[1]:
                break
            added = self._edges(_join(down, across, reach), _join(across, down, reach)) - self.drawn if reach else set()
            cells = self._inside(self.drawn | added)
            area = sum(map(self.area, cells))
            if area > best[0] + 1e-9:
                best = area, cells, added
        _, self.cells, added = best
        self.closed = [e for e in added if len(self._sides(e) & self.cells) == 1]  # gaps in the outside walls

    def _edges(self, down: Lines, across: Lines) -> set[tuple[str, int, int]]:
        """Pieces of wall between crossing lines: ("y", i, j) runs down from (i, j), ("x", i, j) across."""
        return ({("y", self.ix[x], j) for x, a, z in down for j in range(self.iy[a], self.iy[z])}
                | {("x", i, self.iy[y]) for y, a, z in across for i in range(self.ix[a], self.ix[z])})

    def _sides(self, edge) -> set[Cell]:
        d, i, j = edge
        return {(i - 1, j), (i, j)} if d == "y" else {(i, j - 1), (i, j)}

    def _inside(self, walls) -> set[Cell]:
        """Cells that cannot be reached from outside."""
        nx, ny = len(self.xs) - 1, len(self.ys) - 1
        seen, todo = {(-1, -1)}, [(-1, -1)]
        while todo:
            i, j = todo.pop()
            for to, edge in (((i + 1, j), ("y", i + 1, j)), ((i - 1, j), ("y", i, j)), ((i, j + 1), ("x", i, j + 1)), ((i, j - 1), ("x", i, j))):
                if to not in seen and -1 <= to[0] <= nx and -1 <= to[1] <= ny and edge not in walls:
                    seen.add(to)
                    todo.append(to)
        return {(i, j) for i in range(nx) for j in range(ny)} - seen

    def area(self, cell: Cell) -> float:
        i, j = cell
        return (self.xs[i + 1] - self.xs[i]) * (self.ys[j + 1] - self.ys[j])

    def length(self, edge) -> float:
        d, i, j = edge
        return self.xs[i + 1] - self.xs[i] if d == "x" else self.ys[j + 1] - self.ys[j]

    def middle(self, edge) -> tuple[float, float]:
        d, i, j = edge
        x, y = self.xs[i], self.ys[j]
        return (x + self.length(edge) / 2, y) if d == "x" else (x, y + self.length(edge) / 2)

    def outline(self):
        return {e for i, j in self.cells for e in (("y", i, j), ("y", i + 1, j), ("x", i, j), ("x", i, j + 1)) if len(self._sides(e) & self.cells) == 1}

    def inner(self):
        return {e for e in self.drawn if self._sides(e) <= self.cells}

    def apart(self):
        """Walls that close off nothing on either side."""
        return {e for e in self.drawn if not self._sides(e) & self.cells}


def _merge(must: dict[float, float], least: float) -> dict[float, float]:
    """Bring lines closer than `least` together on the one with the longest wall: line -> the line it became."""
    to = {p: p for p in must}
    weight = dict(must)
    while True:
        at = sorted(weight)
        near = [(z - a, a, z) for a, z in zip(at, at[1:]) if z - a < least - 1e-9]
        if not near:
            return to
        _, a, z = min(near)
        keep, drop = (a, z) if weight[a] >= weight[z] else (z, a)
        weight[keep] += weight.pop(drop)
        to = {p: keep if t == drop else t for p, t in to.items()}


def _lines(must: set[float], walls: dict[float, float], spacing: str) -> list[float] | None:
    """Pick the column lines: all of `must`, and the best of the others. None if that takes too many."""
    aim, longest_gap = SPACING[spacing]
    low, high = min(must), max(must)
    spots = sorted(must | {p for p in walls if low < p < high})
    extra = set()
    for a, z in zip(spots, spots[1:]):
        fewest = math.ceil((z - a) / longest_gap - 1e-9)
        if fewest > 1:
            for parts in {fewest, max(round((z - a) / aim), fewest)}:
                extra |= {round(a + (z - a) * k / parts, 2) for k in range(1, parts)}
    spots = sorted(set(spots) | extra)
    longest = max(walls.values(), default=1.0) or 1.0
    best: dict[tuple[int, int], tuple[float, int]] = {(0, 0): (0.0, 0)}  # (spot, gaps so far) -> cost, spot before
    for k in range(1, len(spots)):
        for p in range(k - 1, -1, -1):
            gap = spots[k] - spots[p]
            if LEAST - 1e-9 <= gap <= MOST:
                step = 1 + 0.35 * (gap - aim) ** 2 + (6 * (gap - longest_gap) if gap > longest_gap else 0) + (4 * (2.5 - gap) if gap < 2.5 else 0)
                step -= 0.8 * walls.get(spots[k], 0.0) / longest if spots[k] in walls else -0.3
                for n in range(MAX_LINES):
                    if (p, n) in best and ((k, n + 1) not in best or best[p, n][0] + step < best[k, n + 1][0]):
                        best[k, n + 1] = (best[p, n][0] + step, p)
            if spots[p] in must:
                break  # no line may skip this one
    last = len(spots) - 1
    ends = [(best[last, n][0], n) for n in range(1, MAX_LINES + 1) if (last, n) in best]
    if not ends:
        return None
    n, path = min(ends)[1], [last]
    while path[-1]:
        path.append(best[path[-1], n][1])
        n -= 1
    return [spots[k] for k in reversed(path)]


def _name(storey: int) -> str:
    return "ground floor" if storey == 1 else f"{storey - 1}{ {2: 'st', 3: 'nd', 4: 'rd'}.get(storey, 'th')} floor"


def _some(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def structure(plans: list[list[list[float]]], spacing: str = "usual") -> dict[str, Any]:
    """The form fields of building.py for one drawing per storey, what was decided, and the plan to show first."""
    many = len({str(p) for p in plans}) > 1
    lines = []
    for s, walls in enumerate(plans, 1):
        where = f" on the {_name(s)}" if many else ""
        if len(walls) > MAX_WALLS:
            raise SketchError(f"Use at most {MAX_WALLS} walls{where}.", storey=s)
        try:
            down, across = _tidy(walls)
        except SketchError as exc:
            exc.storey = s
            raise
        if len(down) < 2 or len(across) < 2:
            raise SketchError(f"Draw the outside walls{where} first, all the way round.", storey=s)
        lines.append((down, across))
    xs_to = _snap([v for down, across in lines for v in [w[0] for w in down] + [v for w in across for v in w[1:]]], NEAR)
    ys_to = _snap([v for down, across in lines for v in [w[0] for w in across] + [v for w in down for v in w[1:]]], NEAR)
    xs, ys = sorted(set(xs_to.values())), sorted(set(ys_to.values()))
    read = []
    for s, (down, across) in enumerate(lines, 1):
        if many or s == 1:
            plan = _Plan(xs, ys, [w for p, a, z in down if (w := (xs_to[p], ys_to[a], ys_to[z]))[1] < w[2]],
                         [w for p, a, z in across if (w := (ys_to[p], xs_to[a], xs_to[z]))[1] < w[2]])
        if not plan.cells:
            raise SketchError(f"The outside walls{f' on the {_name(s)}' if many else ''} do not close. Look at the red circles, where a wall ends without meeting another. "
                              "Draw straight through doors.", plan.loose or [(w[0], w[1]) for w in down], s)
        read.append(plan)

    def weights(kind, way):
        out: dict[float, float] = {}
        for plan in read:
            for e in getattr(plan, kind)():
                if e[0] == way:
                    at = xs[e[1]] if way == "y" else ys[e[2]]
                    out[at] = out.get(at, 0.0) + plan.length(e)
        return out

    chosen, moved = [], []
    for way, axis in (("y", "x"), ("x", "y")):
        must, walls = weights("outline", way), weights("inner", way)
        for least in (LEAST, 1.5, 2.0, 2.5, 3.0):
            to = _merge(must, least)
            if len(set(to.values())) < 2:
                raise SketchError(f"The building is less than {least:g} m wide. Draw it larger: one small square is 1 m.", [plan.middle(e) for e in read[0].outline()], 1)
            got = _lines(set(to.values()), walls, spacing)
            if got:
                break
        else:
            raise SketchError(f"This needs more than {MAX_LINES} rows of rooms one way, which is too many for now. Draw a smaller part.")
        chosen.append(got)
        moved += [(axis, p, t) for p, t in to.items() if p != t]
    gx, gy = chosen

    def rooms_of(plan) -> list[Cell]:
        """The bays that are at least half inside."""
        lap = lambda a, z, p, q: max(min(z, q) - max(a, p), 0.0)  # noqa: E731
        return [(i, j) for i in range(len(gx) - 1) for j in range(len(gy) - 1)
                if sum(lap(gx[i], gx[i + 1], xs[a], xs[a + 1]) * lap(gy[j], gy[j + 1], ys[b], ys[b + 1]) for a, b in plan.cells)
                > 0.5 * (gx[i + 1] - gx[i]) * (gy[j + 1] - gy[j])]

    rooms = [rooms_of(plan) for plan in read]
    for s, found in enumerate(rooms, 1):
        if not found:
            raise SketchError(f"The rooms on the {_name(s)} are too small to put columns round them. Draw them larger, or line their walls up with another floor.",
                              [plan.middle(e) for e in read[s - 1].outline()], s)
    floors = len(plans)
    bays = [(i, j) for i in range(len(gx) - 1) for j in range(len(gy) - 1)]
    tall = {bay: max((s for s in range(1, floors + 1) if bay in rooms[s - 1]), default=0) for bay in bays}
    under = [[*bay, s] for bay in bays for s in range(1, tall[bay]) if bay not in rooms[s - 1]]
    # Inner walls only count as weight: they do not decide where beams go. One figure covers all floors, so the heaviest is used.
    lengths = [sum(plan.length(e) for e in plan.inner()) for plan in read]
    inner = max(length / sum(map(plan.area, plan.cells)) for length, plan in zip(lengths, read))

    gaps = lambda at: [round(z - a, 2) for a, z in zip(at, at[1:])]  # noqa: E731
    nodes = {(i + a, j + b) for (i, j), h in tall.items() if h for a in (0, 1) for b in (0, 1)}
    wide = gaps(gx) + gaps(gy)
    free = [p for at, w in ((gx, weights("inner", "y") | weights("outline", "y")), (gy, weights("inner", "x") | weights("outline", "x"))) for p in at if p not in w]
    why = [f"{len(nodes)} columns, one at each crossing of the column lines. Lines follow your outside walls and the inner walls that keep columns {min(wide):g} to {max(wide):g} m apart.",
           "Beams run from column to column along those lines, so they hide in or over the walls. Each column gets its own footing."]
    if free:
        why.append(f"{_some(len(free), 'column line was', 'column lines were')} added where the walls were far apart, so some columns may stand inside a room.")
    if max(lengths):
        why.append(f"{lengths[0]:.0f} m of inner walls are counted as weight, spread over the floor. They do not add beams or columns, so you can move them later. "
                   "To put a beam under one, use Split." if not many else
                   "Inner walls are counted as weight, spread over the floor. The floor with the most walls sets the figure for all floors, which is on the safe side.")
    if under:
        why.append("Some upper rooms stand over open ground. Their columns go straight down to footings, so nothing hangs in the air.")
    marks: list[dict[str, Any]] = []
    first = [s for s in range(1, floors + 1) if many or s == 1]
    shut = sum(len(read[s - 1].closed) for s in first)
    for s in first:
        plan = read[s - 1]
        marks += [{"storey": s, "at": list(plan.middle(e))} for e in plan.closed]
        marks += [{"storey": s, "at": list(plan.middle(e))} for e in plan.apart()]
        for axis, p, _ in moved:
            marks += [{"storey": s, "at": list(plan.middle(e))} for e in plan.outline() if (e[0] == "y") == (axis == "x") and (xs[e[1]] if axis == "x" else ys[e[2]]) == p]
    if shut:
        why.append(f"{_some(shut, 'gap')} in the outside walls {'was' if shut == 1 else 'were'} closed. Check the amber circles.")
    if moved:
        most = max(abs(p - t) for _, p, t in moved)
        why.append(f"The outside wall steps in or out by less than {max(LEAST, math.ceil(most * 10) / 10):g} m in places. Columns that close cannot be built, so there they share one straight line, "
                   f"up to {most:.1f} m from the wall you drew. Check the amber circles.")
    if any(plan.apart() for plan in read):
        why.append("Some walls do not close off a room, so they were left out. Check the amber circles.")
    return {"changes": {"xs": gaps(gx), "ys": gaps(gy), "floors": floors, "off": [[*bay, h] for bay, h in tall.items() if h < floors], "splits": [], "partitions": [],
                        "inner": round(inner, 3), "open": under, "balconies": [], "sizes": {}, "goneColumns": [], "goneBeams": []},
            "origin": [gx[0], gy[0]], "why": why, "marks": marks,
            "frame": {"xs": gx, "ys": gy, "tall": [[*bay, h] for bay, h in tall.items() if h], "open": under, "columns": len(nodes)}}
