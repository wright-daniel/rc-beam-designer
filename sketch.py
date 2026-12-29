"""
sketch.py

Turns plans drawn as walls into a structure: column lines, rooms and the
length of the inner walls, in the form building.py takes.

plans: one list of walls per storey, from the ground up. A wall is
[x1, y1, x2, y2] in m and runs straight across, straight down or slanted. Doors and
windows are drawn through. Drawings are read the way a person would read them:

1. Walls that nearly meet are joined, and gaps such as doors are closed.
2. Rooms: every area the walls close off from the outside.
3. A beam between columns less than 1.4 m apart is too short for an earthquake,
   so beams and columns do not follow a step in the outside wall that is smaller
   than that, or a notch smaller than 1 m.
   No floor is lost: where the wall stands outside the beam, the slab sticks
   out to it ("bumps" in building.py), and only a narrow notch is closed.
   Upper floors that miss the wall below by less than 1 m stand on it.
4. layout.py places beams and columns room by room, so columns stand on the
   walls that were drawn.
5. Inner walls that carry no beam still count: their length is taken, as metres per m2 of floor, and building.py spreads their weight.

Slanted walls: a slanted outside wall gets slanted beams of its own, from column
to column, with a triangle of slab behind each ("slants" in building.py). Where
that does not fit, because the wall is short or hardly slants, beams and columns
run across and down only. Inside the wall they step back in corners of at least 1 m, and the slab sticks out
from them to the wall. The corner between two beams and the wall is a triangle a
long and b deep. It is held on two sides, so it is taken as a strip along the
longer one that sticks out a b / (a + b): that is b for a wall that hardly slants
and has the weight of the triangle for one at 45 degrees. A slanted inner wall is
only weight.

What cannot be read raises SketchError with the spots to look at.
"""

from __future__ import annotations

import math
from typing import Any

import building
import layout

SNAPPED = layout.SNAP + 0.01
NEAR = 0.3   # m, walls closer than this are taken as one line
LEAST = 1.0  # m, smallest step in an outside wall that beams and columns follow
STEP = 1.4   # m, the same where the floor can stick out instead: a beam shorter than this passes no earthquake check
FILL = 3.0   # how much worse it is to close a notch than to let the slab stick out, per m2
OUT = 1.2    # m, how far the slab may stick out behind a slanted wall before the beams take one more step
LEG = 1.5    # m, least size each way of the triangle behind a slanted beam
MAX_WALLS = 200
SIZE = 40.0  # m
JOIN = (0.0, 0.6, 1.1, 1.6)  # m, how far a loose end may be from the wall it was meant to meet
WIDE = (2.1, 3.1)            # m, only when nothing closes otherwise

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
        # Slanted ones are taken out before: see _slants.
    return down, across


Rect = tuple[float, float, float, float]


Step = tuple[Rect, float, float, bool]


def _stair(wall, first: str, longest: float) -> tuple[list[list[float]], list[Step]]:
    """A slanted wall as steps that go across ("x") or down ("y") first. The walls of the steps, and for
    each the rectangle round the slanted piece with the corner (x, y) of the beams behind it, and whether it
    gets a slanted beam. longest: of such a beam, m. 0 for none."""
    x1, y1, x2, y2 = wall
    a, b = abs(x2 - x1), abs(y2 - y1)
    n = math.ceil(math.hypot(a, b) / longest - 1e-6) if longest else 0
    real = bool(n) and min(a, b) / n >= LEG - 1e-6 and min(a, b) / max(a, b) >= building.SLANT_FLAT + 1e-3
    # As few steps as the slab allows, because short beams between close columns are hard to make work.
    n = n if real else max(min(math.ceil(_depth(a, b) / OUT - 1e-6), math.floor(min(a, b) / LEAST + 1e-6)), 1)
    at = [(round(x1 + (x2 - x1) * k / n, 3), round(y1 + (y2 - y1) * k / n, 3)) for k in range(n + 1)]
    walls, steps = [], []
    for (a, b), (c, d) in zip(at, at[1:]):
        x, y = (c, b) if first == "x" else (a, d)
        walls += [[a, b, x, y], [x, y, c, d]]
        steps.append(((min(a, c), min(b, d), max(a, c), max(b, d)), c if x == a else a, d if y == b else b, real))
    return walls, steps


def _closed_area(walls) -> float:
    down, across = _tidy(walls)
    if len(down) < 2 or len(across) < 2:
        return 0.0
    xs_to = _snap([v for w in down for v in w[:1]] + [v for w in across for v in w[1:]], NEAR)
    ys_to = _snap([v for w in across for v in w[:1]] + [v for w in down for v in w[1:]], NEAR)
    plan = _Plan(sorted(set(xs_to.values())), sorted(set(ys_to.values())), [w for p, a, z in down if (w := (xs_to[p], ys_to[a], ys_to[z]))[1] < w[2]],
                 [w for p, a, z in across if (w := (ys_to[p], xs_to[a], xs_to[z]))[1] < w[2]])
    return sum(map(plan.area, plan.cells))


def _slants(walls, longest: float) -> tuple[list, list[Step], float, int]:
    """The walls with slanted outside walls as steps outside them, those steps, the length of slanted inner walls, and how many are outside."""
    plain = [w for w in walls if min(abs(w[0] - w[2]), abs(w[1] - w[3])) <= 1e-6]
    tilted = [w for w in walls if min(abs(w[0] - w[2]), abs(w[1] - w[3])) > 1e-6]
    for w in tilted:
        if not all(math.isfinite(v) and -1e-6 <= v <= SIZE for v in w):
            raise SketchError("A wall is outside the paper.")
    if not tilted:
        return plain, [], 0.0, 0
    ways = {n: _stair(w, "x", longest) for n, w in enumerate(tilted)}
    steps, inner, outside = [], 0.0, 0
    for n, w in enumerate(tilted):
        rest = plain + [x for k, (more, _) in ways.items() if k != n for x in more]
        other = _stair(w, "y", longest)
        one, two = _closed_area(rest + ways[n][0]), _closed_area(rest + other[0])
        if abs(one - two) < 1e-6:
            inner += math.dist(w[:2], w[2:])
            continue
        if two > one:
            ways[n] = other
        plain_steps = ways[n]
        steps += plain_steps[1]
        outside += 1
        ways[n] = plain_steps
    # A slanted wall that makes no difference to the outline is an inner one: it is left out of the lines.
    out = plain + [x for more, own in ways.values() if any(o in steps for o in own) for x in more]
    return out, steps, inner, outside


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


def _straighten(xs, ys, cells: set[Cell], step: float = STEP) -> tuple[set[Cell], list[tuple[float, float]], float]:
    """Take steps shorter than `step` out of an outline. The cells now, the middles
    of the walls that moved, and how far the furthest one moved."""
    cells, marks, most = set(cells), [], 0.0
    for _ in range(60):
        best = None
        edges = layout.outline(cells)
        for d in "xy":
            at = ys if d == "x" else xs  # a wall that runs along d moves across it
            along = xs if d == "x" else ys
            # Straight pieces of the outline with the same side inside.
            for n in range(len(at)):
                for side in (0, 1):
                    row = sorted(e[1] if d == "x" else e[2] for e in edges if e[0] == d and e[2 if d == "x" else 1] == n
                                 and (((e[1], n - side) if d == "x" else (n - side, e[2])) in cells))
                    pieces: list[list[int]] = []
                    for k in row:
                        if pieces and pieces[-1][-1] == k - 1:
                            pieces[-1].append(k)
                        else:
                            pieces.append([k])
                    for piece in pieces:
                        for way in (1, -1):  # to where the wall beside it stands
                            for corner in (piece[0], piece[-1] + 1):
                                m, long = n, 0.0
                                while (("y", corner, m if way > 0 else m - 1) if d == "x" else ("x", m if way > 0 else m - 1, corner)) in edges:
                                    long += abs(at[m + way] - at[m])
                                    m += way
                                    if (d, corner, m) in edges or (d, corner - 1, m) in edges if d == "x" else (d, m, corner) in edges or (d, m, corner - 1) in edges:
                                        break
                                if not 0 < long < step - 1e-9:
                                    continue
                                strip = {(k, q) if d == "x" else (q, k) for k in piece for q in range(min(n, m), max(n, m))}
                                width = along[piece[-1] + 1] - along[piece[0]]
                                cut = strip <= cells
                                if not cut and long > LEAST - 1e-9:
                                    continue
                                new = cells - strip if cut else cells | strip
                                worth = round(width * long * (1.0 if cut else FILL), 6)
                                if len(layout._areas(new, set())) == 1 and (best is None or (worth, long) < best[0]):
                                    middle = (along[piece[0]] + width / 2, at[n])
                                    best = (worth, long), new, middle if d == "x" else middle[::-1]
        if best is None or not best[1]:
            break
        (_, long), cells, mark = best
        marks.append(mark)
        most = max(most, long)
    return cells, marks, most


def _stand_on(xs, ys, cells: set[Cell], below: set[Cell]) -> tuple[set[Cell], bool]:
    """Take the wall below where an upper wall misses it by less than LEAST."""
    out, moved = set(cells), False
    for size, across in ((xs, range(len(ys) - 1)), (ys, range(len(xs) - 1))):
        for n in across:
            run: list[Cell] = []
            for k in range(len(size)):
                cell = (k, n) if size is xs else (n, k)
                if k < len(size) - 1 and (cell in out) != (cell in below):
                    run.append(cell)
                elif run:
                    first, last = (run[0][0], run[-1][0]) if size is xs else (run[0][1], run[-1][1])
                    if size[last + 1] - size[first] < LEAST - 1e-9:
                        out, moved = out - set(run) | (set(run) & below), True
                    run = []
    return out, moved


def _bumps(xs, ys, drawn: set[Cell], kept: set[Cell]) -> list[tuple[str, int, int, int, int]]:
    """The strips that were drawn but lie outside the beams: (direction, line they hang from, first cell, end, line of the wall)."""
    out = []
    lost = drawn - kept
    for d, at, along in (("x", ys, xs), ("y", xs, ys)):
        cell = (lambda k, n: (k, n)) if d == "x" else (lambda k, n: (n, k))
        for n in range(len(at)):
            for way in (1, -1):
                far: dict[int, int] = {}
                for k in range(len(along) - 1):
                    q = n if way > 0 else n - 1
                    if cell(k, n - 1 if way > 0 else n) not in kept:
                        continue
                    while cell(k, q) in lost:
                        q += way
                    end = q if way > 0 else q + 1
                    if end != n and building.BUMP[0] - 1e-9 <= abs(at[end] - at[n]) < STEP - 1e-9:
                        far[k] = end
                for k in sorted(far):
                    if out and out[-1][:2] == (d, n) and out[-1][3] == k and out[-1][4] == far[k]:
                        out[-1] = (*out[-1][:3], k + 1, far[k])
                    else:
                        out.append((d, n, k, k + 1, far[k]))
    return out


def _depth(a: float, b: float) -> float:
    """How far the strip sticks out that stands for a triangle with these sides."""
    return a * b / (a + b)


def _corners(xs, ys, xs_to, ys_to, steps, kept: set[Cell]) -> list[tuple]:
    """The slab between the beams behind a slanted wall and the wall, as in _bumps, with its depth."""
    out = []
    for (x1, y1, x2, y2), x, y, real in steps:
        deep = _depth(x2 - x1, y2 - y1)
        if real or deep < building.BUMP[0]:
            continue
        d = "x" if x2 - x1 >= y2 - y1 else "y"
        at, along = (ys, xs) if d == "x" else (xs, ys)
        to, on = (ys_to, xs_to) if d == "x" else (xs_to, ys_to)
        low, high, a, z, line = (y1, y2, x1, x2, y) if d == "x" else (x1, x2, y1, y2, x)
        n, first, last = at.index(to[line]), along.index(on[a]), along.index(on[z])
        before = line == high  # the wall is on the side of the smaller numbers
        cell = (lambda k, q: (k, q)) if d == "x" else (lambda k, q: (q, k))
        for k in range(first, last):
            if cell(k, n if before else n - 1) in kept and cell(k, n - 1 if before else n) not in kept:
                if out and out[-1][:2] == (d, n) and out[-1][3] == k and out[-1][5] == deep:
                    out[-1] = (*out[-1][:3], k + 1, *out[-1][4:])
                else:
                    out.append((d, n, k, k + 1, n - 1 if before else n + 1, deep))
    return out


def _name(storey: int) -> str:
    return "ground floor" if storey == 1 else f"{storey - 1}{ {2: 'st', 3: 'nd', 4: 'rd'}.get(storey, 'th')} floor"


def _some(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def structure(plans: list[list[list[float]]], spacing: layout.Spacing = "usual") -> dict[str, Any]:
    """The form fields of building.py for one drawing per storey, what was decided, and the plan to show first."""
    if not any(min(abs(w[0] - w[2]), abs(w[1] - w[3])) > 1e-6 for walls in plans for w in walls):
        return _structure(plans, spacing, 0.0)
    longest = min(max(layout.rule(spacing)[1], 4.0), 6.0)
    try:
        got = _structure(plans, spacing, longest)
    except SketchError:
        got = None
    # Without slanted beams if one of them does not find its columns and beams.
    return got if got and _fits(got["changes"]) else _structure(plans, spacing, 0.0)


def _fits(changes) -> bool:
    b = building._settle({"use": "home", "walls": "brick", "zone": "V", "soil": "medium", "sbc": 200, "storeyHeight": 3.0, **changes})
    return len(building._shape(b)["slants"]) == len({tuple(o[:5]) for o in changes["slants"]})


def _structure(plans, spacing, longest: float) -> dict[str, Any]:
    many = len({str(p) for p in plans}) > 1
    lines, slants = [], []
    for s, walls in enumerate(plans, 1):
        where = f" on the {_name(s)}" if many else ""
        if len(walls) > MAX_WALLS:
            raise SketchError(f"Use at most {MAX_WALLS} walls{where}.", storey=s)
        try:
            walls, *slant = _slants(walls, longest) if many or s == 1 else (lines_of, *slants[0])
            lines_of = walls
            slants.append(slant)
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

    marks: list[dict[str, Any]] = []
    first = [s for s in range(1, len(plans) + 1) if many or s == 1]
    rooms, step, bumps = [], 0.0, []
    for s, plan in enumerate(read, 1):
        # Beams stay behind a slanted wall.
        behind = set(plan.cells)
        for (x1, y1, x2, y2), _, _, _ in slants[s - 1][0]:
            corner = {(i, j) for i, j in behind if xs_to[x1] <= xs[i] < xs_to[x2] and ys_to[y1] <= ys[j] < ys_to[y2]}
            if building.BUMP[0] <= _depth(x2 - x1, y2 - y1) and len(layout._areas(behind - corner, set())) == 1:
                behind -= corner
        least = LEAST if slants[s - 1][0] else STEP  # behind a slanted wall the steps are its own
        cells, moved, most = _straighten(xs, ys, behind, least)
        if rooms and many:
            cells, onto = _stand_on(xs, ys, cells, rooms[-1])
            cells = _straighten(xs, ys, cells, least)[0]
            most = max(most, LEAST / 2 if onto else 0.0)
        i, j, p, q = layout._bounds(cells) if cells else (0, 0, 0, 0)
        if not cells or min(xs[p] - xs[i], ys[q] - ys[j]) < LEAST - 1e-9:
            raise SketchError(f"The rooms on the {_name(s)} are too small to put columns round them. Draw them larger: one small square is 1 m.",
                              [plan.middle(e) for e in plan.outline()], s)
        rooms.append(cells)
        bumps.append([(*row, None) for row in _bumps(xs, ys, behind, cells)] + _corners(xs, ys, xs_to, ys_to, slants[s - 1][0], cells))
        step = max(step, most)
        if s in first:
            marks += [{"storey": s, "at": list(m)} for m in moved]
    floors = len(plans)
    tall = {c: max(s for s in range(1, floors + 1) if c in rooms[s - 1]) for c in set().union(*rooms)}
    under = {(*c, s) for c, h in tall.items() for s in range(1, h) if c not in rooms[s - 1]}
    walls = {e for plan in read for e in plan.inner()} | {e for plan in read for e in plan.outline()} | {e for cells in rooms for e in layout.outline(cells)}
    got = layout.arrange(xs, ys, tall, under, {e for e in walls if any(c in tall for c in read[0]._sides(e))}, spacing,
                         ends=[{(xs if d == "x" else ys)[k] for rows in bumps for d2, _, a, z, *_ in rows if d2 == d for k in (a, z)}
                               | {to[v] for steps, *_ in slants for box, _, _, real in steps if real for v in (box[n], box[n + 2])} for n, (d, to) in enumerate((("x", xs_to), ("y", ys_to)))],
                         stay={(xs_to[p], ys_to[q]) for steps, *_ in slants for (x1, y1, x2, y2), x, y, real in steps if real for p, q in ((x1 + x2 - x, y), (x, y1 + y2 - y))})
    gx, gy = got.pop("lines")
    if max(len(gx), len(gy)) - 1 > building.MAX_BAYS:
        raise SketchError("This plan has too many different wall lines for now. Line up walls that nearly face each other, or draw a smaller part.")
    hung = []
    for s, rows in enumerate(bumps, 1):
        for d, n, a, z, end, deep in rows:
            at, along, g_at, g_along = (ys, xs, gy, gx) if d == "x" else (xs, ys, gx, gy)
            line, out = g_at.index(at[n]), round(deep or abs(at[end] - at[n]), 3)
            for k in range(g_along.index(along[a]), g_along.index(along[z])):
                hung.append([d, k, line, s, out] if d == "x" else [d, line, k, s, out])
    tilted = []
    for s, (steps, *_) in enumerate(slants, 1):
        for (x1, y1, x2, y2), x, y, real in steps:
            if real:
                corner = ("t" if y == y2 else "b") + ("l" if x == x2 else "r")
                tilted.append([corner, gx.index(xs_to[x1]), gy.index(ys_to[y1]), gx.index(xs_to[x2]) - 1, gy.index(ys_to[y2]) - 1, s])
    spare = [sum(plan.area(c) for c in kept - plan.cells) for plan, kept in zip(read, rooms)]
    # Inner walls only count as weight. One figure covers all floors, so the heaviest is used.
    lengths = [sum(plan.length(e) for e in plan.inner()) + slant[1] for plan, slant in zip(read, slants)]
    inner = max(length / sum(map(plan.area, plan.cells)) for length, plan in zip(lengths, read))

    columns, beams, pieces = got.pop("columns"), got.pop("beams"), got.pop("pieces")
    on_wall = lambda x, y: any(abs((xs[e[1]] if e[0] == "y" else ys[e[2]]) - (x if e[0] == "y" else y)) < SNAPPED  # noqa: E731
                               and plan_at(e)[0] - SNAPPED <= (y if e[0] == "y" else x) <= plan_at(e)[1] + SNAPPED for e in walls)
    plan_at = lambda e: (ys[e[2]], ys[e[2] + 1]) if e[0] == "y" else (xs[e[1]], xs[e[1] + 1])  # noqa: E731
    free = sum(not on_wall(*c) for c in columns)
    spans = sorted(_spans(columns, beams))
    aim, longest, *_ = layout.rule(spacing)
    why = [f"{len(columns)} columns: at the corners of your outside walls, and where beams meet. They stand {spans[0]:g} to {spans[-1]:g} m apart, following your walls. "
           f"The aim is about {aim:g} m and never more than {longest:g} m, but your rooms decide.",
           "Beams run along the outside walls and carry on over the rooms from there. Each column gets its own footing, and footings that would touch are joined."]
    if free:
        why.append(f"{_some(free, 'column stands', 'columns stand')} inside a room, because the walls around {'it' if free == 1 else 'them'} are too far apart for one slab. "
                   "Draw a wall there, or remove the column on the floor plan and see what it does.")
    if max(lengths):
        why.append(f"{lengths[0]:.0f} m of inner walls are counted as weight, spread over the floor. You can move them later. To put a beam under one, use Split." if not many else
                   "Inner walls are counted as weight, spread over the floor. The floor with the most walls sets the figure for all floors, which is on the safe side.")
    if tilted:
        count = len({tuple(o[:5]) for o in tilted})
        why.append(f"{_some(count, 'slanted beam runs', 'slanted beams run')} from column to column under your slanted outside walls, and the floor behind {'it' if count == 1 else 'them'} is a triangle.")
    if any(not real for steps, *_ in slants for *_, real in steps):
        why.append(f"Beams run across and down only, so behind a slanted outside wall that is short or hardly slants they step back in corners, and the slab sticks out from them to the wall. "
                   "The plan and the 3D view show those corners square. An engineer may prefer one slanted beam from column to column.")
    if under:
        why.append("Some upper rooms stand over open ground. Their columns go straight down to footings, so nothing hangs in the air.")
    shut = sum(len(read[s - 1].closed) for s in first)
    for s in first:
        plan = read[s - 1]
        marks += [{"storey": s, "at": list(plan.middle(e))} for e in plan.closed]
        marks += [{"storey": s, "at": list(plan.middle(e))} for e in plan.apart()]
    if shut:
        why.append(f"{_some(shut, 'gap')} in the outside walls {'was' if shut == 1 else 'were'} closed. Check the amber circles.")
    if step:
        why.append(f"The outside wall steps in or out by less than {LEAST:g} m in places. Columns that close cannot be built, so the beams run straight there. "
                   + ("The floor still goes out to the wall you drew: the slab sticks out past the beam and carries it. " if hung else "")
                   + (f"Narrow notches are closed, which adds {max(spare):.1f} m² of floor. " if max(spare) > 0.05 else "") + "Check the amber circles.")
    if any(plan.apart() for plan in read):
        why.append("Some walls do not close off a room, so they were left out. Check the amber circles.")
    return {"changes": {**got, "splits": [], "partitions": [], "inner": round(inner, 3), "balconies": [], "bumps": hung, "slants": tilted, "sizes": {}},
            "origin": [gx[0], gy[0]], "why": why, "marks": marks,
            "frame": {"xs": gx, "ys": gy, "tall": [[i, j, next((h for a, b, h in got["off"] if (a, b) == (i, j)), floors)]
                                                   for i in range(len(gx) - 1) for j in range(len(gy) - 1) if [i, j, 0] not in got["off"]],
                      "open": got["open"], "bumps": hung, "columns": columns, "beams": pieces, "slants": tilted}}


def _spans(columns, beams) -> list[float]:
    """The gaps between neighbouring columns along the beams."""
    out = []
    for x1, y1, x2, y2 in beams:
        on = sorted((x - x1) + (y - y1) for x, y in columns if x1 - 1e-6 <= x <= x2 + 1e-6 and y1 - 1e-6 <= y <= y2 + 1e-6)
        out += [round(z - a, 1) for a, z in zip(on, on[1:])]
    return out or [0.0]
