"""
sketch.py

Turns a plan drawn as walls into a structure: column lines, rooms, beams
inside rooms and loose walls, in the form building.py takes.

walls: [[x1, y1, x2, y2], ...] in m, each running straight across or straight
down. Doors and windows are drawn through.

1. Rooms: every area the walls close off from the outside.
2. Column lines: every line where the outline turns has to be one. Of the inner
   walls, those are taken that keep columns about 3 to 5 m apart, long walls
   first. A line is added where a gap would pass 6 m with no wall in it.
3. Any other wall right across a room gets a beam above it, held by the beams
   at its ends, one per room. What is left stands on the slab.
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


class SketchError(ValueError):
    pass


def _tidy(walls) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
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
            raise SketchError("Walls must run straight across or straight down.")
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


def _covered(walls, at, a, z) -> float:
    """Length of the stretch a to z on the line `at` that has a wall."""
    total, reach = 0.0, a
    for _, s, e in sorted((w for w in walls if abs(w[0] - at) < 1e-6), key=lambda w: w[1]):
        s, e = max(s, reach), min(e, z)
        if e > s:
            total += e - s
            reach = e
    return total


def _inside(xs, ys, down, across) -> set[tuple[int, int]]:
    """Cells of the wall lines that cannot be reached from outside."""
    nx, ny = len(xs) - 1, len(ys) - 1

    def shut(walls, at, a, z):
        return _covered(walls, at, a, z) > 0.99 * (z - a)

    seen = {(-1, -1)}
    todo = [(-1, -1)]
    while todo:
        i, j = todo.pop()
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            to = (i + di, j + dj)
            if to in seen or not (-1 <= to[0] <= nx and -1 <= to[1] <= ny):
                continue
            if di and 0 <= j < ny and 0 <= max(i, to[0]) <= nx and shut(down, xs[max(i, to[0])], ys[j], ys[j + 1]):
                continue
            if dj and 0 <= i < nx and 0 <= max(j, to[1]) <= ny and shut(across, ys[max(j, to[1])], xs[i], xs[i + 1]):
                continue
            seen.add(to)
            todo.append(to)
    return {(i, j) for i in range(nx) for j in range(ny)} - seen


def _lines(must: set[float], walls: dict[float, float]) -> list[float]:
    """Pick the column lines: all of `must`, and the best of the others."""
    spots = sorted(must | set(walls))
    extra = set()
    for a, z in zip(spots, spots[1:]):
        parts = math.ceil((z - a) / 6 - 1e-9)
        extra |= {round(a + (z - a) * k / parts, 2) for k in range(1, parts)}
    spots = sorted(set(spots) | extra)
    longest = max(walls.values(), default=1.0) or 1.0
    best: dict[int, tuple[float, int, int]] = {0: (0.0, 0, 1)}  # spot -> cost, spot before, lines so far
    for k in range(1, len(spots)):
        for p in range(k - 1, -1, -1):
            gap = spots[k] - spots[p]
            if p in best and LEAST - 1e-9 <= gap <= MOST:
                cost = best[p][0] + 1 + 0.35 * (gap - 4) ** 2 + (6 * (gap - 6) if gap > 6 else 0) + (4 * (2.5 - gap) if gap < 2.5 else 0)
                cost -= 0.8 * walls.get(spots[k], 0.0) / longest if spots[k] in walls else -0.3
                if k not in best or cost < best[k][0]:
                    best[k] = (cost, p, best[p][2] + 1)
            if spots[p] in must:
                break  # no line may skip this one
    last = len(spots) - 1
    if last not in best:
        raise SketchError(f"Two corners of the outline are closer than {LEAST:g} m. Line them up and try again.")
    path = [last]
    while path[-1]:
        path.append(best[path[-1]][1])
    return [spots[k] for k in reversed(path)]


def structure(walls: list[list[float]], floors: int) -> dict[str, Any]:
    """The form fields of building.py for a sketch, and what was decided."""
    if len(walls) > MAX_WALLS:
        raise SketchError(f"Use at most {MAX_WALLS} walls.")
    down, across = _tidy(walls)
    if len(down) < 2 or len(across) < 2:
        raise SketchError("Draw the outside walls first, all the way round.")
    xs_to = _snap([w[0] for w in down] + [v for w in across for v in w[1:]], NEAR)
    ys_to = _snap([w[0] for w in across] + [v for w in down for v in w[1:]], NEAR)
    down = [(xs_to[p], ys_to[a], ys_to[z]) for p, a, z in down]
    across = [(ys_to[p], xs_to[a], xs_to[z]) for p, a, z in across]
    xs, ys = sorted(set(xs_to.values())), sorted(set(ys_to.values()))
    cells = _inside(xs, ys, down, across)
    if not cells:
        raise SketchError("The outside walls do not close. Look for a gap at a corner. Draw straight through doors.")
    # The outline: where a room meets the outside.
    must_x = {xs[i + side] for i, j in cells for side in (0, 1) if (i + (1 if side else -1), j) not in cells}
    must_y = {ys[j + side] for i, j in cells for side in (0, 1) if (i, j + (1 if side else -1)) not in cells}

    def inner(lines, walls, cross, must):
        low, high = min(must), max(must)
        return {p: _covered(walls, p, min(cross), max(cross)) for p in lines if low <= p <= high and any(abs(w[0] - p) < 1e-6 for w in walls)}

    gx, gy = _lines(must_x, inner(xs, down, ys, must_x)), _lines(must_y, inner(ys, across, xs, must_y))
    if max(len(gx), len(gy)) - 1 > MAX_LINES:
        raise SketchError(f"This needs more than {MAX_LINES} rows of rooms one way, which is too many for now. Draw a smaller part.")

    def is_room(i, j) -> bool:
        x, y = (gx[i] + gx[i + 1]) / 2, (gy[j] + gy[j + 1]) / 2
        return any(xs[a] - 1e-9 <= x <= xs[a + 1] + 1e-9 and ys[b] - 1e-9 <= y <= ys[b + 1] + 1e-9 for a, b in cells)

    bays = [(i, j) for i in range(len(gx) - 1) for j in range(len(gy) - 1)]
    rooms = [bay for bay in bays if is_room(*bay)]
    splits, partitions, over, loose = [], [], 0, 0.0
    for i, j in rooms:
        x1, x2, y1, y2 = gx[i], gx[i + 1], gy[j], gy[j + 1]
        found = [("y", (p - x1) / (x2 - x1), _covered(down, p, y1, y2), y2 - y1) for p in xs if x1 + 1e-6 < p < x2 - 1e-6] \
            + [("x", (p - y1) / (y2 - y1), _covered(across, p, x1, x2), x2 - x1) for p in ys if y1 + 1e-6 < p < y2 - 1e-6]
        found = [f for f in found if f[2] > 0.05]
        whole = [f for f in found if f[2] > 0.85 * f[3] and 0.15 <= f[1] <= 0.85]
        beam = min(whole, key=lambda f: abs(f[1] - 0.5), default=None)
        rest = sum(f[2] for f in found if f is not beam)
        if beam:
            over += 1
            splits += [[i, j, s, beam[0], round(beam[1], 3)] for s in range(1, floors + 1)]
        if rest:
            loose += rest
            partitions += [[i, j, s, round(rest, 2)] for s in range(1, floors + 1)]

    gaps = lambda at: [round(z - a, 2) for a, z in zip(at, at[1:])]  # noqa: E731
    nodes = {(i + a, j + b) for i, j in rooms for a in (0, 1) for b in (0, 1)}
    wide = gaps(gx) + gaps(gy)
    free = [p for lines, w, must in ((gx, down, must_x), (gy, across, must_y)) for p in lines if p not in must and not any(abs(v[0] - p) < 1e-6 for v in w)]
    why = [f"{len(nodes)} columns, one at each crossing of the column lines. Lines follow your outside walls and the inner walls that keep columns {min(wide):g} to {max(wide):g} m apart.",
           "Beams run from column to column along those lines, so they hide in or over the walls. Each column gets its own footing."]
    if free:
        why.append(f"{len(free)} column line{'s were' if len(free) > 1 else ' was'} added where the walls were more than 6 m apart, so some columns may stand inside a room.")
    if over:
        why.append(f"{over} room{'s have' if over > 1 else ' has'} an extra beam over an inner wall. It rests on other beams, so it needs no columns.")
    if loose:
        why.append(f"{loose:.1f} m of short inner walls stand on the slab, with no beam below. Their weight is counted.")
    return {"changes": {"xs": gaps(gx), "ys": gaps(gy), "off": [[i, j] for i, j in bays if (i, j) not in rooms], "splits": splits, "partitions": partitions,
                        "open": [], "balconies": [], "sizes": {}},
            "origin": [gx[0], gy[0]], "why": why}
