"""
frame.py

Frame analysis of a whole building.py building: the forces in every beam and
column from the building acting as one structure.

Everything up and down (IS 456 Cl. 22.4)
- Each floor of each column line is a substitute frame (Cl. 22.4.2): its beams,
  with the columns above and below fixed at their far ends. Full sections.
- Dead load on all spans. Live load on whichever spans make each result worst,
  which covers every arrangement in Cl. 22.4.1.
- Beam moments are taken at the face of the column (Cl. 22.6.1).
- A beam that rests on another beam, where a column is left out, turns freely
  at that end.
- Columns get shorter under the weight, an inner one more than its neighbours,
  and that moves bending and load between them (_shorten). It is worked out floor
  by floor, as a building goes up: every floor is made level, so it only feels its
  own weight and what comes later. Walls and finishes come when the frame stands.
  Every part is designed for the worse of the two, with and without it, because
  how much of it stays depends on how the building is built. Concrete keeps
  giving way for years (creep), but columns and beams alike, so the bending from
  it is taken to stay the same. Plinth beams and the lean that an uneven
  building gets from its own weight are left out.

Earthquake (IS 1893 Part 1:2016)
- The building's own ways of swaying and twisting, each with its own force
  (response spectrum method, Cl. 7.7, in shaking.py). A regular building lower
  than 15 m in zone II has the static method (Cl. 7.6): the force from its own
  weight, spread up the height by W h².
- Each column line is a plane frame with sway, turning joints and columns that
  shorten. The slabs are stiff in their own plane and tie the lines together,
  so each floor moves two ways and twists (Cl. 7.6.4).
- Cracked sections: 0.35 of the full stiffness for beams, 0.70 for columns
  (Cl. 6.4.3.1).
- The force acts off centre by 1.5 e + 0.05 b, and by e - 0.05 b (Cl. 7.8.2).
  The ways of shaking already hold e and its growth, so there the push only
  gets 0.05 b more, whichever way is worse. 30% of the other direction acts at
  the same time (Cl. 6.3.4.1), and so does 30% of the shake up and down (Cl. 6.3.3),
  which makes every weight that much heavier or lighter. The code asks for that in
  zones IV and V, on soft soil and in uneven buildings; here it is always there.
  The pressure on the soil is not allowed to rise in an earthquake, although Table 1
  lets it by 25% on medium and 50% on hard soil. That is on the safe side.
- Sideways movement of a storey at most 0.004 of its height (Cl. 7.11.1).
- Columns are fixed at the footing, so the lowest ones are as long as the
  ground storey and the footing depth together. Help from the earth beside
  them is not counted, which is on the safe side. That the footings themselves
  turn and sink a little is looked at in soft_soil.py, and is part of the design
  if the user asks for it.
- Plinth beams between two columns are part of the frame at ground level: they
  bend with the columns, and share in the earthquake. Foundation tie beams lie
  where the columns are fixed, so they do not change it.

Wind (wind.py): the same frames pushed by the wind each way. It has the load
factors of the earthquake and never acts with it, so each force is the larger
of the two.

Concrete lift walls (core_wall.py) stand beside the frames and share both. Each
push is worked out with the walls held firmly at the foot and with them rocking
on the soil, and the frames alone also take a quarter of the earthquake
(IS 1893 Cl. 7.2.7). The larger force counts everywhere.

Slanted beams join two columns of different lines. The slab on their one side twists them, and that twist
bends the columns across the beam (building._slant_twist). Their own ends are taken as
held firmly, and for the middle as turning freely. In a sway they hold the
joints of the lines both ways, each by the part of its turn that goes along the
beam. That the two ways also act on each other through the beam is left out.

Leaning (P-delta): where the stability index Q of IS 456 Annex E-2 is over 0.04,
all sideways forces are raised by 1 / (1 - Q), the largest Q of that direction.
The movements shown are without it.

Not covered: stairs as braces (only their weight), the stiffness of brick walls, floors
that are not one stiff plate, sinking supports.

Units: kN, m. Moments in a beam are positive when it sags.
"""

from __future__ import annotations

import math
from typing import Any

import building
import core_wall
import earthquake as quake
import lift
import shaking
import wind

BEAM_CRACKED, COLUMN_CRACKED = 0.35, 0.70
DRIFT_LIMIT = 0.004
SWAY_LIMIT = 0.04     # stability index, IS 456 Annex E-2
STATIONS = 20
TWIST_LIMIT = 1.5     # most over least movement of a floor, IS 1893 Table 5 (i)
FIRST_THREE = 0.65    # of the weight in the first three ways of shaking, IS 1893 Table 6 (vii)
ORDINARY = quake.ORDINARY


# ---- Small linear algebra ----

def solve_banded(a: list[list[float]], width: int, loads: list[list[float]]) -> list[list[float]]:
    """Solve a symmetric banded system for several load vectors. a[r][k] is the entry in row r, column r + k."""
    n = len(a)
    a = [row[:] for row in a]
    x = [v[:] for v in loads]
    for p in range(n):
        row = a[p]
        for r in range(1, min(width, n - 1 - p) + 1):
            if row[r] == 0.0:
                continue
            f = row[r] / row[0]
            low = a[p + r]
            for k in range(r, min(width, n - 1 - p) + 1):
                low[k - r] -= f * row[k]
            for v in x:
                v[p + r] -= f * v[p]
    for v in x:
        for p in range(n - 1, -1, -1):
            row = a[p]
            v[p] = (v[p] - sum(row[k] * v[p + k] for k in range(1, min(width, n - 1 - p) + 1))) / row[0]
    return x


def solve(a: list[list[float]], loads: list[list[float]]) -> list[list[float]]:
    """Solve a small full system for several load vectors, with row swaps."""
    n = len(a)
    m = [a[r][:] + [v[r] for v in loads] for r in range(n)]
    for p in range(n):
        best = max(range(p, n), key=lambda r: abs(m[r][p]))
        m[p], m[best] = m[best], m[p]
        for r in range(n):
            if r != p and m[r][p]:
                f = m[r][p] / m[p][p]
                m[r] = [u - f * v for u, v in zip(m[r], m[p])]
    return [[m[r][n + k] / m[r][r] for r in range(n)] for k in range(len(loads))]


# ---- One floor under its own load ----

def fixed_ends(w: float, points: list[tuple[float, float]], L: float) -> tuple[float, float]:
    """Hogging moments at the two fixed ends of a span, for an even load and point loads (P, distance)."""
    left = w * L * L / 12 + sum(p * a * (L - a) ** 2 / L ** 2 for p, a in points)
    right = w * L * L / 12 + sum(p * a * a * (L - a) / L ** 2 for p, a in points)
    return left, right


def simple_moment(w: float, points: list[tuple[float, float]], L: float, x: float) -> float:
    return w * x * (L - x) / 2 + sum(p * (L - a) * x / L if x <= a else p * a * (L - x) / L for p, a in points)


def floor_line(joints: list[float], spans: list[dict[str, Any]], cases: list[tuple[int, float, list[tuple[float, float]]]]):
    """A row of beams on columns. joints: turning stiffness of the columns at each
    joint, or None where the end only rests on another beam. spans: {"L", "ei",
    "from", "to"} by joint number. cases: (span, even load, point loads),
    or (("turn", joint), moment, []), or (("sink", how far each joint has sunk, m), 0, []).
    A beam that only rests on another beam at one end is taken to sink along with it.
    Returns for each case the turn of every joint and the hogging end moments of every span."""
    n = len(joints)
    a = [[(k or 0.0), 0.0] for k in joints]
    for s in spans:
        p, q, k = s["from"], s["to"], s["ei"] / s["L"]
        free = [joints[p] is None, joints[q] is None]
        if not any(free):
            a[p][0] += 4 * k
            a[q][0] += 4 * k
            a[p][1] += 2 * k
        elif free[0] != free[1]:
            a[p if free[1] else q][0] += 3 * k
    for j, k in enumerate(joints):
        if k is None:
            a[j][0] = 1.0
    ends, loads = [], []
    for at, w, points in cases:
        if isinstance(at, tuple):  # ("turn", joint): a moment that turns this joint clockwise
            v = [0.0] * n
            if at[0] == "turn":
                v[at[1]] = w
                ends.append({})
            else:
                one = {}
                for m, s in enumerate(spans):
                    p, q = s["from"], s["to"]
                    if joints[p] is not None and joints[q] is not None:
                        pull = 6 * s["ei"] / s["L"] ** 2 * (at[1][q] - at[1][p])
                        one[m] = (pull, -pull)
                        v[p] += pull
                        v[q] += pull
                ends.append(one)
            loads.append(v)
            continue
        s = spans[at]
        left, right = fixed_ends(w, points, s["L"])
        if joints[s["from"]] is None and joints[s["to"]] is None:
            left = right = 0.0
        elif joints[s["from"]] is None:
            left, right = 0.0, right + left / 2
        elif joints[s["to"]] is None:
            left, right = left + right / 2, 0.0
        v = [0.0] * n
        # Turns are clockwise positive. The load turns the left joint clockwise and the right one back.
        v[s["from"]] += left
        v[s["to"]] -= right
        ends.append({at: (left, right)})
        loads.append(v)
    turns = solve_banded(a, 1, loads)
    out = []
    for one, t in zip(ends, turns):
        rows = []
        for m, s in enumerate(spans):
            p, q, k = s["from"], s["to"], s["ei"] / s["L"]
            fl, fr = one.get(m, (0.0, 0.0))
            if joints[p] is None and joints[q] is None:
                rows.append((0.0, 0.0))
            elif joints[p] is None:
                rows.append((0.0, fr + 3 * k * t[q]))
            elif joints[q] is None:
                rows.append((fl - 3 * k * t[p], 0.0))
            else:
                rows.append((fl - k * (4 * t[p] + 2 * t[q]), fr + k * (4 * t[q] + 2 * t[p])))
        out.append((t, rows))
    return out


# ---- One column line pushed sideways ----

class Line:
    """A plane frame. columns: {(column, storey): (EI, EA, h)}, storey k ends at level k and starts at k - 1.
    A column with a storey 0 has a joint at the ground, level 0, and that storey stands below it.
    beams: [(name, level, left column, right column, L, EI)].
    feet: {column: (kN/m, kN.m per turn of 1)}, springs under the feet that sink and turn; the others are held firmly."""

    def __init__(self, columns: dict[tuple[Any, int], tuple[float, float, float]], beams: list[tuple], slants: list[tuple] = (), feet: dict[Any, tuple[float, float]] | None = None):
        """slants: [(name, level, column, end, part, EI / L, L)], slanted beams that hold a joint of this frame. part: how much of the
        turn of the joint goes along the beam. Both ends of a beam turn alike in a sway, so it holds the joint with 6 EI / L."""
        self.columns, self.beams, self.slants = columns, beams, slants
        self.top = max(k for _, k in columns)
        order = sorted({c for c, _ in columns})
        self.at: dict[Any, int] = {}
        self.feet = {c: min(k for one, k in columns if one == c) for c in order if feet and c in feet}  # the lowest storey of each column on springs
        n = 0
        for c in self.feet:
            self.at[("foot", c)] = n  # sinks; the next number is its turn. It does not slide.
            n += 2
        for level in range(min(k for _, k in columns), self.top + 1):
            self.at[level] = n
            n += 1
            for c in order:
                if (c, level) in columns:
                    self.at[(c, level)] = n  # moves up; the next number is its turn
                    n += 2
        self.size = n
        members = [self._column(*key) for key in columns] + [self._beam(b) for b in beams]
        members += [([self.at[("foot", c)] + n], [[feet[c][n]]]) for c in self.feet for n in (0, 1)]
        self.width = max(max(dofs) - min(dofs) for dofs, _ in members)
        a = [[0.0] * (self.width + 1) for _ in range(n)]
        for dofs, k in members:
            for r, dr in enumerate(dofs):
                for c, dc in enumerate(dofs):
                    if dc >= dr:
                        a[dr][dc - dr] += k[r][c]
        for _, level, c, _, part, k, _ in slants:
            a[self.at[(c, level)] + 1][0] += 6 * k * part ** 2
        unit = [[1.0 if r == self.at[level] else 0.0 for r in range(n)] for level in range(1, self.top + 1)]
        self.moves = solve_banded(a, self.width, unit)
        flex = [[m[self.at[level]] for m in self.moves] for level in range(1, self.top + 1)]
        eye = [[1.0 if r == c else 0.0 for r in range(self.top)] for c in range(self.top)]
        inverse = solve(flex, eye)
        self.stiff = [[inverse[c][r] for c in range(self.top)] for r in range(self.top)]

    def _column(self, c, k):
        ei, ea, h = self.columns[(c, k)]
        a, b, d, e = 12 * ei / h ** 3, 6 * ei / h ** 2, 4 * ei / h, 2 * ei / h
        # Sideways, up and turn at the top, then at the bottom.
        full = [[a, 0, -b, -a, 0, -b], [0, ea / h, 0, 0, -ea / h, 0], [-b, 0, d, b, 0, e], [-a, 0, b, a, 0, b], [0, -ea / h, 0, 0, ea / h, 0], [-b, 0, e, b, 0, d]]
        up = self.at[(c, k)]
        dofs = [self.at[k], up, up + 1]
        if (c, k - 1) in self.columns:
            low = self.at[(c, k - 1)]
            dofs += [self.at[k - 1], low, low + 1]
        elif self.feet.get(c) == k:
            low = self.at[("foot", c)]
            return [*dofs, low, low + 1], [[v for n, v in enumerate(row) if n != 3] for m, row in enumerate(full) if m != 3]
        return dofs, [row[:len(dofs)] for row in full[:len(dofs)]]

    def _beam(self, beam):
        _, level, p, q, L, ei = beam
        a, b, d, e = 12 * ei / L ** 3, 6 * ei / L ** 2, 4 * ei / L, 2 * ei / L
        # Up and turn (clockwise) at the left, then at the right.
        full = [[a, -b, -a, -b], [-b, d, b, e], [-a, b, a, b], [-b, e, b, d]]
        one, two = self.at[(p, level)], self.at[(q, level)]
        return [one, one + 1, two, two + 1], full

    def _all_moves(self, moved: list[float]) -> tuple[list[float], list[float]]:
        push = [sum(k * m for k, m in zip(row, moved)) for row in self.stiff]
        return push, [sum(f * m[r] for f, m in zip(push, self.moves)) for r in range(self.size)]

    def joints(self, moved: list[float]) -> dict[Any, tuple[float, float]]:
        """How far each joint (column, level) moves sideways, m, and how much it turns, clockwise."""
        _, x = self._all_moves(moved)
        return {key: (x[self.at[key[1]]], x[n + 1]) for key, n in self.at.items() if isinstance(key, tuple) and key[0] != "foot"}

    def under(self, moved: list[float]) -> dict[Any, tuple[float, float]]:
        """How far each foot on springs moves up, m, and how much it turns, clockwise."""
        if not self.feet:
            return {}
        _, x = self._all_moves(moved)
        return {c: (x[self.at[("foot", c)]], x[self.at[("foot", c)] + 1]) for c in self.feet}

    def forces(self, moved: list[float]) -> dict[str, Any]:
        """Member forces when level k has moved sideways by moved[k - 1]."""
        push, x = self._all_moves(moved)
        get = lambda dofs: [x[d] for d in dofs]  # noqa: E731
        columns = {}
        for key in self.columns:
            dofs, _ = self._column(*key)
            ei, ea, h = self.columns[key]
            u1, v1, t1, u0, v0, t0 = [*get(dofs), 0.0, 0.0, 0.0][:6] if len(dofs) != 5 else [*get(dofs[:3]), 0.0, *get(dofs[3:])]
            slope = 6 * ei / h ** 2 * (u1 - u0)
            columns[key] = {"top": ei / h * (4 * t1 + 2 * t0) - slope, "bottom": ei / h * (4 * t0 + 2 * t1) - slope, "axial": ea / h * (v0 - v1)}
        beams = {}
        for beam in self.beams:
            dofs, _ = self._beam(beam)
            L, ei = beam[4], beam[5]
            v1, t1, v2, t2 = get(dofs)
            slope = 6 * ei / L ** 2 * (v2 - v1)
            # The clockwise moment on the left end makes it sag, on the right end hog.
            beams[(beam[0], beam[1])] = (ei / L * (4 * t1 + 2 * t2) + slope, -(ei / L * (4 * t2 + 2 * t1) + slope))
        return {"push": push, "columns": columns, "beams": beams, "slants": [(name, level, c, end, part * x[self.at[(c, level)] + 1], k, long) for name, level, c, end, part, k, long in self.slants]}


# ---- The building ----

def _inertia(width: float, depth: float) -> float:
    return width * depth ** 3 / 12 / 1e12


def _up(v: float) -> float:
    """Rounded up a little, so that a small change elsewhere does not mean a new design here."""
    step = 0.5 if v < 20 else 1.0 if v < 100 else 2.0 if v < 200 else 5.0
    return math.ceil(v / step - 1e-6) * step


def analyse(b: dict[str, Any], r: dict[str, Any], apart: bool = False, feet: list[dict[str, dict[str, tuple[float, float]]]] | None = None) -> dict[str, Any]:
    """b: the building as entered. r: building.loads(b). apart: also the steady loads and each way of the earthquake on their own, for impact.py.
    r["springs"]: feet that give way (soft_soil.py), worked out beside the held ones; the larger force counts. feet: only these, for a comparison."""
    tall = [r["tall"][0] + r["footDepth"], *r["tall"][1:]]
    e = 5000 * math.sqrt(b.get("fck") or 25) * 1000  # kN/m2, IS 456 Cl. 6.2.3.1
    x_at = [sum(b["xs"][:i]) for i in range(len(b["xs"]) + 1)]
    y_at = [sum(b["ys"][:j]) for j in range(len(b["ys"]) + 1)]
    cols = {tuple(c["at"]): c for c in r["columns"]}
    side = {at: (c["b"] / 1000, c["D"] / 1000) for at, c in cols.items()}  # across and down the plan
    top = {at: len(c["storeys"]) for at, c in cols.items()}
    ei_ways = {d: {at: e * s[1 - n] * s[n] ** 3 / 12 for at, s in side.items()} for n, d in enumerate("xy")}  # bending along x, and along y
    beams = [m for m in r["beams"] if "from" in m and not m.get("slant")]
    slants = [m for m in r["beams"] if m.get("slant")]
    for_level = {(m["id"], load["level"]): load for m in beams for load in m["levels"]}
    held = lambda at, level: top.get(tuple(at), 0) >= level  # noqa: E731

    # Plinth beams from column to column, with their loads in the same form as a floor's.
    plinths = [t for t in r.get("ties", []) if t["kind"] == "plinth" and not t.get("slant") and held(t["from"], 1) and held(t["to"], 1)]
    on_ground = {(tuple(t[end]), "x" if t["from"][1] == t["to"][1] else "y") for t in plinths for end in ("from", "to")}
    lowest = lambda at, d: r["tall"][0] if (at, d) in on_ground else tall[0]  # noqa: E731  the lowest column ends at a plinth beam

    result: dict[str, Any] = {"beams": {}, "columns": {}, "ties": {}}
    # Each storey of a column: moments at its two ends and the load that the beams' continuity moves to it.
    gravity = {at: [{k: [0.0, 0.0] for k in ("xDead", "xLive", "yDead", "yLive")} | {"dead": 0.0, "live": 0.0} for _ in range(n)] for at, n in top.items()}
    spans: dict[tuple[str, int], dict[str, Any]] = {}
    lines: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for m in beams:
        d = "x" if m["from"][1] == m["to"][1] else "y"
        lines.setdefault((d, m["from"][1] if d == "x" else m["from"][0]), []).append(m)
    # A slanted beam is taken as held firmly at its columns, and turns them both ways with its end moments.
    turns: dict[tuple[tuple[int, int], int, str], list[float]] = {}
    rows: list[dict[str, Any]] = []  # every floor of every line, to work out what it does when its columns shorten
    for m in slants:
        for load in m["levels"]:
            for end, sign in (("from", 1), ("to", -1)):
                for d, share in m["slant"].items():
                    on = turns.setdefault((tuple(m[end]), load["level"], d), [0.0, 0.0])
                    for n, w in enumerate((load["evenDead"] + load["own"], load["evenLive"])):
                        on[n] += sign * share * w * m["span"] ** 2 / 12
                    # The slab hangs on its inner side, which twists the beam and bends the column that way.
                    for n, w in enumerate((load["twistDead"], load["twistLive"])):
                        on[n] += m["inner"][d] * w
    for (d, _), members in lines.items():
        n = 0 if d == "x" else 1
        for level in sorted({load["level"] for m in members for load in m["levels"]}):
            here = sorted((m for m in members if (m["id"], level) in for_level), key=lambda m: m["from"][n])
            _floor(here, level, d, for_level, held, ei_ways[d], e, tall, lowest, top, gravity, spans, turns, rows)
    for (at, level, d), both in turns.items():  # no straight beam that way: the column takes it alone
        long = {k: ei_ways[d][at] / (tall[k - 1] if k > 1 else lowest(at, d)) for k in (level, level + 1) if k <= top[at]}
        for k, stiff in long.items():
            for name, v in zip(("Dead", "Live"), both):
                gravity[at][k - 1][d + name][k - level] += v * stiff / sum(long.values())
    sunk = _shorten(b, cols, top, tall, side, e, rows, gravity)
    sunken = _sunken(rows, sunk, ei_ways, tall, lowest, top, spans)
    for d in "xy":
        n = 0 if d == "x" else 1
        mine = [t for t in plinths if (t["from"][1] == t["to"][1]) == (d == "x")]
        for line in sorted({t["from"][1 - n] for t in mine}):
            _ground(sorted((t for t in mine if t["from"][1 - n] == line), key=lambda t: t["from"][n]), d, ei_ways[d], e, r, gravity, spans)

    lateral = _sideways(b, r, beams, slants, plinths, on_ground, cols, side, ei_ways, top, held, e, tall, x_at, y_at, feet)
    jolt = quake.OTHER_WAY * quake.vertical(b["zone"], r["importance"])
    for t in plinths:
        got = _envelope(t, spans[(t["id"], 0)], lateral["beams"].get((t["id"], 0), (0.0, 0.0)), side, jolt)
        result["ties"][t["id"]] = {k: _up(v) for k, v in got.items() if k != "reach"}
    split: dict[str, dict[int, dict[str, Any]]] = {}
    quakes = lateral["apart"]["beams"]
    if apart:
        for m in beams:
            split[m["id"]] = {load["level"]: _worst_apart([_apart(m, s, quakes.get((m["id"], load["level"])), side, jolt) for s in _dead_ways(spans[(m["id"], load["level"])])]) for load in m["levels"]}
    for m in beams:
        worst = _worse([_envelope(m, s, lateral["beams"].get((m["id"], load["level"]), (0.0, 0.0)), side, jolt) for load in m["levels"] for s in _dead_ways(spans[(m["id"], load["level"])])])
        result["beams"][m["id"]] = {k: _up(v) if k != "reach" else math.ceil(v * 20) / 20 for k, v in worst.items()}
    for m in slants:  # once as if its ends turn freely, for the middle, and once as if they are held firmly
        rows = []
        for load in m["levels"]:
            wd, wl = load["evenDead"] + load["own"], load["evenLive"]
            # Held firmly, an end that sinks less than the other hogs more.
            pull = {name: 6 * e * _inertia(m["b"], m["D"]) / m["span"] ** 2 * (at[(tuple(m["to"]), load["level"])] - at[(tuple(m["from"]), load["level"])]) for name, at in sunk.items()}
            for held_by, sinks in ((0.0, 0), (m["span"] ** 2 / 12, 0), (m["span"] ** 2 / 12, 1)):
                one = {"dead": (wd * held_by + sinks * pull["dead"], wd * held_by - sinks * pull["dead"]), "live": [(wl * held_by,) * 2, *([(pull["live"], -pull["live"])] if sinks else [])],
                       "own": 0, "wd": wd, "pd": [], "wl": wl, "pl": []}
                rows.append(_envelope(m, one, lateral["beams"].get((m["id"], load["level"]), (0.0, 0.0)), side, jolt))
                if apart:
                    known = split.setdefault(m["id"], {}).get(load["level"])
                    got = _apart(m, one, quakes.get((m["id"], load["level"])), side, jolt)
                    split[m["id"]][load["level"]] = _worst_apart([known, got] if known else [got])
        result["beams"][m["id"]] = {k: _up(max(row[k] for row in rows)) if k != "reach" else math.ceil(max(row[k] for row in rows) * 20) / 20 for k in rows[0]}
    for at, c in cols.items():
        storeys = []
        for k in range(1, top[at] + 1):
            g, q, load = gravity[at][k - 1], lateral["columns"][(at, k)], c["storeys"][k - 1]
            deadly = sum(x["dead"] for x in gravity[at][k - 1:])
            lively = sum(x["live"] for x in gravity[at][k - 1:])
            more = {name: sum(sunken[(at, up)][name] for up in range(k, top[at] + 1)) for name in ("dead", "live")}  # what the shortening moves here
            deadly += max(more["dead"], 0.0)
            lively += max(more["live"], 0.0)
            g = _worst_ends(g, sunken[(at, k)])
            storeys.append({"level": k, "moved": more, "dead": max(load["dead"] + deadly, 0.0), "live": max(load["live"] + lively, 0.0),
                            **{name: max(abs(v) for v in g[name]) for name in ("xDead", "xLive", "yDead", "yLive")},
                            # The moment of the dead load with its sign: positive leans the foot towards smaller x or y.
                            "leanX": max(g["xDead"], key=abs), "leanY": max(g["yDead"], key=abs),
                            "eqAxial": q["axial"] + jolt * max(load["dead"] + deadly, 0.0), "eqX": q["x"], "eqY": q["y"], "baseX": q["baseX"], "baseY": q["baseY"],
                            **{f"{to}With": q[f"{k}With"] for to, k in (("eqX", "x"), ("eqY", "y"), ("baseX", "baseX"), ("baseY", "baseY"))}})
        result["columns"][c["id"]] = storeys
    if apart:
        result["apart"] = {"beams": split, "columns": {c["id"]: [{d: lateral["apart"]["columns"][d].get((at, k)) for d in "xy"} for k in range(1, top[at] + 1)] for at, c in cols.items()}}
    return {**result, "sway": lateral["sway"], "cores": lateral["cores"], "shorten": _uneven(beams + slants, sunk, held)}


def _floor(here, level, d, loads, held, ei_col, e, tall, lowest, top, gravity, spans, turns, kept) -> None:
    """One floor of one column line, dead and live load."""
    n = 0 if d == "x" else 1
    long = lambda at, k: tall[k - 1] if k > 1 else lowest(at, d)  # noqa: E731
    names = sorted({tuple(end) for m in here for end in (m["from"], m["to"])}, key=lambda at: at[n])
    # A joint without a column is two loose ends, one for each beam that stops there.
    number: dict[Any, int] = {}
    joints: list[float | None] = []
    for m in here:
        for end, at in ((0, tuple(m["from"])), (1, tuple(m["to"]))):
            key = at if held(at, level) else (at, m["id"], end)
            if key not in number:
                number[key] = len(joints)
                joints.append(None if not held(at, level) else sum(4 * ei_col[at] / long(at, k) for k in (level, level + 1) if k <= top[at]))
    rows = [{"L": m["span"], "ei": e * _inertia(m["b"], m["D"]),
             "from": number.get(tuple(m["from"]), number.get((tuple(m["from"]), m["id"], 0))),
             "to": number.get(tuple(m["to"]), number.get((tuple(m["to"]), m["id"], 1)))} for m in here]
    for m, row in zip(here, rows):
        if not held(m["from"], level):
            row["from"] = number[(tuple(m["from"]), m["id"], 0)]
        if not held(m["to"], level):
            row["to"] = number[(tuple(m["to"]), m["id"], 1)]
    cases = []
    for kind in ("dead", "live"):
        for k, m in enumerate(here):
            load = loads[(m["id"], level)]
            even = load["plainDead"] + load["own"] if kind == "dead" else load["plainLive"]
            cases.append((k, even, [(p[kind], p["at"]) for p in load["points"]]))
    # When columns shorten, the floors above and below sink and turn much alike. A column whose ends turn alike holds a joint with 6 EI / h, one fixed at its foot with 4.
    alike = [None] * len(joints)
    for at, j in number.items():
        if joints[j] is not None:
            alike[j] = sum((6 if k > 1 else 4) * ei_col[at] / long(at, k) for k in (level, level + 1) if k <= top[at])
    kept.append({"d": d, "level": level, "beams": here, "joints": alike, "rows": rows, "number": {at: number[at] for at in names if held(at, level)}})
    count = len(here)
    twisted = [(number[at], turns.pop((at, level, d))) for at in names if held(at, level) and (at, level, d) in turns]
    cases += [(("turn", j), both[n], []) for n in (0, 1) for j, both in twisted]
    got = floor_line(joints, rows, cases)
    deads = [*range(count), *range(2 * count, 2 * count + len(twisted))]
    lives = [*range(count, 2 * count), *range(2 * count + len(twisted), len(cases))]
    for k, m in enumerate(here):
        L = m["span"]
        dead = tuple(sum(got[c][1][k][s] for c in deads) for s in (0, 1))
        live = [got[c][1][k] for c in lives]
        spans[(m["id"], level)] = {"dead": dead, "live": live, "own": k, "wd": cases[k][1], "pd": cases[k][2], "wl": cases[count + k][1], "pl": cases[count + k][2]}
        # Continuity moves some of the load from one end to the other.
        for name, (left, right) in (("dead", dead), ("live", tuple(sum(v[s] for v in live) for s in (0, 1)))):
            more = (left - right) / L
            for at, v in ((tuple(m["from"]), more), (tuple(m["to"]), -more)):
                if held(at, level):
                    gravity[at][level - 1][name] += v
    for at in names:
        if not held(at, level):
            continue
        j = number[at]
        dead = sum(got[c][0][j] for c in deads)
        turned = [got[c][0][j] for c in lives]
        live = max(sum(t for t in turned if t > 0), -sum(t for t in turned if t < 0))
        for storey, end in ((level, 0), (level + 1, 1)):  # the column below ends here at its top, the one above at its foot
            if storey <= top[at]:
                k = 4 * ei_col[at] / long(at, storey)
                gravity[at][storey - 1][d + "Dead"][end] = k * dead
                gravity[at][storey - 1][d + "Live"][end] = k * live


def _shorten(b, cols, top, tall, side, e, floors, gravity) -> dict[str, dict[tuple[tuple[int, int], int], float]]:
    """How far each joint sinks after its own floor was made, m, because the columns under it get shorter: {"dead", "live"}: {(column, level)}.
    The building goes up floor by floor and every floor is made level, so a floor only feels its own weight and what is put on above it.
    Brick walls and floor finishes come when the frame stands, and people last of all, so those shorten all floors at once.
    The beams hold neighbouring columns together: they share the load as the floors of _floor() do, with the same stiffness."""
    joints = [(at, k) for at, n in top.items() for k in range(1, n + 1)]
    pull: dict[tuple[tuple[int, int], int], list[tuple[Any, float]]] = {key: [] for key in joints}  # what a joint feels when others sink, kN/m
    for f in floors:
        spots = list(f["number"].items())
        size = len(f["joints"])
        cases = [(("sink", [1.0 if n == j else 0.0 for n in range(size)]), 0.0, []) for _, j in spots]
        for (at, _), (_, ends) in zip(spots, floor_line(f["joints"], f["rows"], cases)):
            felt = [0.0] * size
            for (left, right), row in zip(ends, f["rows"]):
                felt[row["from"]] += (left - right) / row["L"]
                felt[row["to"]] -= (left - right) / row["L"]
            for to, j in spots:
                if abs(felt[j]) > 1e-9:
                    pull[(to, f["level"])].append(((at, f["level"]), -felt[j]))
    soft = {(at, k): tall[k - 1] / (e * side[at][0] * side[at][1]) for at, k in joints}  # m per kN

    def sinks(load, last):
        """The columns alone under these loads on the floors up to last."""
        out = {}
        for at, n in top.items():
            on, down = [load.get((at, k), 0.0) for k in range(1, min(n, last) + 1)], 0.0
            above = sum(on)
            for k, w in enumerate(on, 1):
                down += above * soft[(at, k)]
                out[(at, k)] = down
                above -= w
        return out

    def settle(load, last):
        """The same with the beams of those floors holding on: conjugate gradients, with the columns alone as the first guess."""
        dot = lambda one, two: sum(v * two[key] for key, v in one.items())  # noqa: E731
        x = dict.fromkeys(sinks(load, last), 0.0)
        left = {key: load.get(key, 0.0) for key in x}
        way = z = sinks(left, last)
        size = first = dot(left, z)
        for _ in range(40):
            if size <= 1e-8 * first or size <= 0:
                break
            push = {}
            for (at, k), v in way.items():
                low, high = way.get((at, k - 1), 0.0), way.get((at, k + 1))
                push[(at, k)] = (v - low) / soft[(at, k)] - ((high - v) / soft[(at, k + 1)] if high is not None else 0.0) + sum(f * way[to] for to, f in pull[(at, k)])
            step = size / dot(way, push)
            x = {key: v + step * way[key] for key, v in x.items()}
            left = {key: v - step * push[key] for key, v in left.items()}
            z = sinks(left, last)
            size, old = dot(left, z), size
            way = {key: v + size / old * way[key] for key, v in z.items()}
        return x

    late: dict[Any, float] = {}
    for f in floors:
        for m in f["beams"]:
            load = next(x for x in m["levels"] if x["level"] == f["level"])
            finish, people = (building.ROOF_FINISH, building.ROOF_LIVE) if load["roof"] else (building.FINISH, building.USES[b["use"]][1])
            for end in ("from", "to"):
                key = (tuple(m[end]), f["level"])
                late[key] = late.get(key, 0.0) + (load["wall"] * m["span"] + load["live"] / people * finish) / 2
    dead, live = {}, {}
    for at, c in cols.items():
        rows = [*c["storeys"], {"dead": 0.0, "live": 0.0}]
        for k in range(1, top[at] + 1):
            dead[(at, k)], live[(at, k)] = (rows[k - 1][name] - rows[k][name] + gravity[at][k - 1][name] for name in ("dead", "live"))
            late[(at, k)] = min(late.get((at, k), 0.0), 0.6 * max(dead[(at, k)], 0.0))
    last = max(top.values())
    sunk = settle(late, last)
    for level in range(1, last + 1):
        for key, v in settle({key: v - late[key] for key, v in dead.items() if key[1] == level}, level).items():
            sunk[key] += v
    return {"dead": sunk, "live": settle(live, last)}


def _sunken(floors, sunk, ei_ways, tall, lowest, top, spans) -> dict[tuple[tuple[int, int], int], dict[str, Any]]:
    """What the sinking joints do to the beams, put into spans, and to every storey of the columns, in the form of gravity."""
    out = {(at, k): {name: [0.0, 0.0] for name in ("xDead", "xLive", "yDead", "yLive")} | {"dead": 0.0, "live": 0.0} for at, n in top.items() for k in range(1, n + 1)}
    for f in floors:
        d, level = f["d"], f["level"]
        cases = []
        for name in ("dead", "live"):
            down = [0.0] * len(f["joints"])
            for at, j in f["number"].items():
                down[j] = sunk[name][(at, level)]
            cases.append((("sink", down), 0.0, []))
        for name, (turned, ends) in zip(("dead", "live"), floor_line(f["joints"], f["rows"], cases)):
            for m, (left, right) in zip(f["beams"], ends):
                s = spans[(m["id"], level)]
                if name == "dead":
                    s["sunk"] = (s["dead"][0] + left, s["dead"][1] + right)
                else:
                    s["live"] = [*s["live"], (left, right)]
                for end, v in (("from", (left - right) / m["span"]), ("to", (right - left) / m["span"])):
                    if tuple(m[end]) in f["number"]:
                        out[(tuple(m[end]), level)][name] += v
            for at, j in f["number"].items():
                for storey, end in ((level, 0), (level + 1, 1)):
                    if storey <= top[at]:
                        k = (6 if storey > 1 else 4) * ei_ways[d][at] / (tall[storey - 1] if storey > 1 else lowest(at, d))
                        out[(at, storey)][d + name.capitalize()][end] += k * turned[j]
    return out


def _uneven(beams, sunk, held) -> dict[str, Any]:
    """How much the columns shorten in all, and where two neighbours do so most unlike each other. mm, dead and live load together."""
    all_of = {key: 1000 * (v + sunk["live"][key]) for key, v in sunk["dead"].items()}
    rows = [(abs(all_of[(tuple(m["from"]), load["level"])] - all_of[(tuple(m["to"]), load["level"])]), m["id"], load["level"])
            for m in beams for load in m["levels"] if held(m["from"], load["level"]) and held(m["to"], load["level"])]
    apart, beam, level = max(rows, default=(0.0, "", 0))
    return {"most": max(all_of.values()), "apart": apart, "beam": beam, "level": level}


def _worst_ends(g, by) -> dict[str, list[float]]:
    """The moments at both ends of a storey, with what the shortening adds where it makes them larger."""
    out = {}
    for d in "xy":
        out[d + "Dead"] = [max(v, v + w, key=abs) for v, w in zip(g[d + "Dead"], by[d + "Dead"])]
        out[d + "Live"] = [abs(v) + abs(w) for v, w in zip(g[d + "Live"], by[d + "Live"])]
    return out


def _worse(rows: list[dict[str, float]]) -> dict[str, float]:
    return {k: max(row[k] for row in rows) for k in rows[0]}


def _dead_ways(s) -> list[dict[str, Any]]:
    """A span as if the columns do not shorten, and with what their shortening does. Both are designed for."""
    return [s, {**s, "dead": s["sunk"]}] if "sunk" in s else [s]


def _ground(here, d, ei_col, e, r, gravity, spans) -> None:
    """One line of plinth beams under its walls. They sit on columns that go on above and below."""
    names = sorted({tuple(end) for t in here for end in (t["from"], t["to"])})
    number = {at: k for k, at in enumerate(names)}
    parts = r["footDepth"], r["tall"][0]
    rows = [{"L": t["span"], "ei": e * _inertia(t["b"], t["D"]), "from": number[tuple(t["from"])], "to": number[tuple(t["to"])]} for t in here]
    cases = [(k, t["even"], [(p["at"], p["dead"])[::-1] for p in t["points"]]) for k, t in enumerate(here)]
    got = floor_line([sum(4 * ei_col[at] / h for h in parts) for at in names], rows, cases)
    for k, t in enumerate(here):
        ends = tuple(sum(rows_[k][s] for _, rows_ in got) for s in (0, 1))
        spans[(t["id"], 0)] = {"dead": ends, "live": [(0.0, 0.0)], "own": 0, "wd": cases[k][1], "pd": cases[k][2], "wl": 0.0, "pl": []}
    for at in names:
        turn = abs(sum(turns[number[at]] for turns, _ in got))
        foot = gravity[at][0][d + "Dead"]
        foot[1] = max(foot[1], *(4 * ei_col[at] / h * turn for h in parts))


def _steady(m, s, side) -> tuple:
    """Places between the faces of the columns, the moments there of the dead load and of the worst live loads, and the shears at the faces."""
    L = m["span"]
    straight = [k for k in (0, 1) if m["from"][1 - k] == m["to"][1 - k]]  # a slanted beam gets no more than half of the thinner side
    faces = [min(both[k] for k in straight or (0, 1)) / 2 if (both := side.get(tuple(m[end]))) else 0.0 for end in ("from", "to")]
    xs = [faces[0] + (L - sum(faces)) * k / STATIONS for k in range(STATIONS + 1)]
    share = [x / L for x in xs]
    dead = [simple_moment(s["wd"], s["pd"], L, x) - s["dead"][0] * (1 - f) - s["dead"][1] * f for x, f in zip(xs, share)]
    high, low = [0.0] * len(xs), [0.0] * len(xs)
    for k, (left, right) in enumerate(s["live"]):
        own = k == s["own"]
        for n, (x, f) in enumerate(zip(xs, share)):
            v = (simple_moment(s["wl"], s["pl"], L, x) if own else 0.0) - left * (1 - f) - right * f
            if v > 0:
                high[n] += v
            else:
                low[n] += v
    # Shear at the two faces.
    left_end = lambda w, points, ends: w * (L / 2 - faces[0]) + sum(p * (L - a) / L for p, a in points) + (ends[0] - ends[1]) / L  # noqa: E731
    right_end = lambda w, points, ends: w * (L / 2 - faces[1]) + sum(p * a / L for p, a in points) + (ends[1] - ends[0]) / L  # noqa: E731
    v_dead = left_end(s["wd"], s["pd"], s["dead"]), right_end(s["wd"], s["pd"], s["dead"])
    v_live = [0.0, 0.0]
    for k, ends in enumerate(s["live"]):
        on = (s["wl"], s["pl"]) if k == s["own"] else (0.0, [])
        v_live[0] += max(left_end(*on, ends), 0.0)
        v_live[1] += max(right_end(*on, ends), 0.0)
    return L, faces, xs, share, dead, high, low, v_dead, v_live


def _apart(m, s, ways, side, jolt) -> dict[str, dict[str, tuple[float, float, float]]]:
    """The largest factored moments and shear in one span with no earthquake, and with the earthquake along x and along y:
    for each the value, the share of it that the earthquake adds, and where, as a share of the span."""
    L, _, _, share, dead, high, low, v_dead, v_live = _steady(m, s, side)
    out = {}
    for way, cases in (("steady", [(1.5, 1.5, 0.0)]), *((d, [c[1:] for c in quake.COMBINATIONS]) for d in "xy")):
        e_l, e_r = (ways or {}).get(way, (0.0, 0.0))
        sag = hog = shear = (0.0, 0.0, 0.0)
        for fd, fl, fe in cases:
            for g, up, down, f in zip(dead, high, low, share):
                q = fe * (abs(e_l * (1 - f) - e_r * f) + jolt * abs(g))
                sag, hog = max(sag, (fd * g + fl * up + q, q, f)), max(hog, (q - fd * g - fl * down, q, f))
            q = fe * ((e_l + e_r) / L + jolt * max(v_dead))
            v = [fd * a + fl * b for a, b in zip(v_dead, v_live)]
            shear = max(shear, (max(v) + q, q, float(v[1] > v[0])))
        out[way] = {"sagging": sag, "hogging": hog, "shear": shear}
    return out


def _worst_apart(rows: list[dict[str, dict[str, tuple[float, float, float]]]]) -> dict[str, dict[str, tuple[float, float, float]]]:
    return {way: {k: max((row[way][k] for row in rows), key=lambda x: x[0]) for k in one} for way, one in rows[0].items()}


def _envelope(m, s, sway, side, jolt) -> dict[str, float]:
    """The largest factored forces in one span, between the faces of its columns."""
    L, faces, xs, share, dead, high, low, v_dead, v_live = _steady(m, s, side)
    e_l, e_r = sway
    quake_m = [abs(e_l * (1 - f) - e_r * f) + jolt * abs(g) for f, g in zip(share, dead)]
    e_v = (e_l + e_r) / L + jolt * max(*v_dead, 0.0)
    sag = max(max(1.5 * (g + q) for g, q in zip(dead, high)), 0.0)
    hog = max(-min(1.5 * (g + q) for g, q in zip(dead, low)), 0.0)
    shear = 1.5 * max(v_dead[0] + v_live[0], v_dead[1] + v_live[1])
    out = {"gravitySagging": sag, "gravityHogging": hog, "gravityShear": shear, "me": max(e_l, e_r)}
    reach = 0.0
    cases = [(1.5, 1.5, 0.0)] + [c[1:] for c in quake.COMBINATIONS if e_l or e_r]
    for fd, fl, fe in cases:
        for g, up, down, q, x in zip(dead, high, low, quake_m, xs):
            sag = max(sag, fd * g + fl * up + fe * q)
            lowest = fd * g + fl * down - fe * q
            hog = max(hog, -lowest)
        shear = max(shear, fd * max(v_dead) + fl * max(v_live) + fe * e_v)
    for fd, fl, fe in cases:  # where the hogging has dropped to what two thin bars can take
        for g, down, q, x in zip(dead, low, quake_m, xs):
            if fd * g + fl * down - fe * q < -0.12 * hog:
                reach = max(reach, min(x, L - x))
    out["gravitySagging"], sag = max(out["gravitySagging"], 1.0), max(sag, 1.0)
    return {**out, "sagging": sag, "hogging": hog, "shear": shear, "reach": min(reach + (L - sum(faces)) / STATIONS, L / 2)}


def _sideways(b, r, beams, slants, plinths, on_ground, cols, side, ei_ways, top, held, e, tall, x_at, y_at, feet=None) -> dict[str, Any]:
    """The earthquake both ways on the whole building."""
    floors = max(top.values())
    weight = [0.0] * floors
    centre = [[0.0, 0.0] for _ in range(floors)]
    carried = [0.0] * floors
    walls = [(one, core_wall.on_plan(lift.well(b, one), one["end"], one["core"]["thick"])) for one in r.get("lifts") or [] if one.get("core")]
    for one, plan in walls:
        core = one["core"]
        for k, own in enumerate(core["own"]):
            last = k == len(core["own"]) - 1
            w = own / 2 + (core["hang"] + own / 2 if last else core["own"][k + 1] / 2)  # each storey half to the floor above it
            weight[k] += w
            carried[k] += w + (core["live"] if last else 0.0)
            for n in (0, 1):
                centre[k][n] += w * plan["middle"][n]
    for (i, j), c in cols.items():
        rows = c["storeys"] + [{"dead": 0.0, "live": 0.0, "counted": 0.0}]
        for k in range(top[(i, j)]):
            w = rows[k]["dead"] - rows[k + 1]["dead"] + rows[k]["counted"] - rows[k + 1]["counted"]
            weight[k] += w
            centre[k][0] += w * x_at[i]
            centre[k][1] += w * y_at[j]
            carried[k] += rows[k]["dead"] + rows[k]["live"]
    centre = [[v / w for v in at] for at, w in zip(centre, weight)]
    heights = [sum(r["tall"][:k + 1]) for k in range(floors)]  # above the ground
    size = {"x": x_at[-1], "y": y_at[-1]}
    ductile = b["zone"] != "II"
    importance = r["importance"]

    lines: list[tuple[str, float, Line]] = []
    springs = feet or r.get("springs") or []
    soft: list[list[tuple[str, float, Line]]] = [[] for _ in springs]
    from_ground: list[tuple[str, float, Line]] = []  # the columns held at the ground, only to see how soft one floor is beside the others
    for d, count in (("x", len(y_at)), ("y", len(x_at))):
        for n in range(count):
            mine = [at for at in cols if at[1 if d == "x" else 0] == n]
            if not mine:
                continue
            columns = {(at, k): (COLUMN_CRACKED * ei_ways[d][at], e * side[at][0] * side[at][1], tall[k - 1]) for at in mine for k in range(1, top[at] + 1)}
            above = {(at, k): (ei, ea, r["tall"][k - 1]) for (at, k), (ei, ea, _) in columns.items()}
            for at in mine:
                if (at, d) in on_ground:  # cut at the ground, where the plinth beam holds it
                    ei, ea, _ = columns[(at, 1)]
                    columns[(at, 1)], columns[(at, 0)] = (ei, ea, r["tall"][0]), (ei, ea, r["footDepth"])
            on = [(m["id"], load["level"], tuple(m["from"]), tuple(m["to"]), m["span"], BEAM_CRACKED * e * _inertia(m["b"], m["D"])) for m in beams
                  if (m["from"][1] == m["to"][1]) == (d == "x") and m["from"][1 if d == "x" else 0] == n
                  for load in m["levels"] if held(m["from"], load["level"]) and held(m["to"], load["level"])]
            on += [(t["id"], 0, tuple(t["from"]), tuple(t["to"]), t["span"], BEAM_CRACKED * e * _inertia(t["b"], t["D"])) for t in plinths
                   if (t["from"][1] == t["to"][1]) == (d == "x") and t["from"][1 if d == "x" else 0] == n]
            tilted = [(m["id"], load["level"], tuple(m[end]), end, m["slant"][d], BEAM_CRACKED * e * _inertia(m["b"], m["D"]) / m["span"], m["span"])
                      for m in slants for load in m["levels"] for end in ("from", "to") if tuple(m[end]) in mine]
            at_line = y_at[n] if d == "x" else x_at[n]
            lines.append((d, at_line, Line(columns, on, tilted)))
            from_ground.append((d, at_line, Line(above, [m for m in on if m[1] > 0], tilted)))
            for one, under in zip(soft, springs):
                one.append((d, at_line, Line(columns, on, tilted, {at: under[d][cols[at]["id"]] for at in mine if cols[at]["id"] in under[d]})))

    over = _stiffness([*from_ground, *(x for one, plan in walls for x in _cores(one, plan, r["tall"], e, r["ground"]["sbc"], False))], floors)

    # The frames alone, and with the lift walls held firmly or rocking: the name, all that resists, the share of the push, its stiffness.
    ways: list[tuple[str, list, float, list[list[float]]]] = [("", lines, 1.0, _stiffness(lines, floors))]
    if walls:
        ways = [("alone", lines, core_wall.FRAMES, ways[0][3])]
        for how in ("rocking", "firm"):
            more = [*lines, *(x for one, plan in walls for x in _cores(one, plan, tall, e, r["ground"]["sbc"], how == "rocking"))]
            ways.append((how, more, 1.0, _stiffness(more, floors)))
    if feet:
        ways = []
    for k, (one, under) in enumerate(zip(soft, springs)):  # the walls rock on the same soil
        if walls:
            ways.append(("alone", one, core_wall.FRAMES, _stiffness(one, floors)))
        more = [*one, *(x for w, plan in walls for x in _cores(w, plan, tall, e, r["ground"]["sbc"] * under["times"], True))]
        ways.append((f"soil {k}", more, 1.0, _stiffness(more, floors)))

    sway: dict[str, Any] = {"directions": {}, "limit": DRIFT_LIMIT}
    runs: list[tuple[str, dict[Any, float]]] = []  # the way of the push and the forces, only their size counts
    still: dict[str, list[tuple[str, dict[Any, float]]]] = {"x": [], "y": []}  # the static ones, until it is clear which method counts
    around: dict[str, dict[str, list[float]]] = {}  # the same push 0.05 b off centre, for each way to hold the lift walls
    for d, way in (("x", 0), ("y", 1)):
        total, h = sum(weight), heights[-1]
        period = min(0.075 * h ** 0.75, 0.09 * h / size[d] ** 0.5)
        sa = quake.spectrum(period, r["ground"]["soil"])
        ah = quake.ZONE_FACTOR[b["zone"]] / 2 * importance / (quake.RESPONSE_REDUCTION if ductile else ORDINARY) * sa
        least = quake.MIN_PERCENT[b["zone"]] / 100
        base = max(ah, least) * total
        squares = [w * z * z for w, z in zip(weight, heights)]
        push = [base * s / sum(squares) for s in squares]
        other = 1 - way
        wide = size["y" if d == "x" else "x"]
        out = None
        for how, on, part, full in ways:
            # The line through which a push does not twist the building: hold the floors straight and see where the lines push back.
            only = [[full[3 * p + way][3 * q + way] for q in range(floors)] for p in range(floors)]
            straight = solve(only, [push])[0]
            back = [(at, sum(sum(k * m for k, m in zip(row, straight)) for row in line.stiff), line) for dd, at, line in on if dd == d]
            stiff_at = sum(at * f for at, f, _ in back) / sum(f for _, f, _ in back)
            apply = []
            for rule in (0, 1, 2):  # the last one through the centre of the weight, only to see how far the plan itself twists
                v = [0.0] * (3 * floors)
                for k, f in enumerate(push):
                    off = centre[k][other] - stiff_at
                    turn = 1.0 if off >= 0 else -1.0
                    arm = stiff_at + (1.5 * off + turn * 0.05 * wide, off - turn * 0.05 * wide, off)[rule]
                    v[3 * k + way] = part * f
                    v[3 * k + 2] = part * f * (-arm if d == "x" else arm)
                apply.append(v)
            *moved, plain = solve(full, apply)
            (runs if how == "alone" else still[d]).extend((d, _forces(m, on)) for m in moved)
            if how == "alone":
                continue
            by = [0.0] * (3 * floors)
            by[2::3] = [0.05 * wide * f for f in push]
            around.setdefault(how, {})[d] = solve(full, [by])[0]
            off = max(abs(centre[k][other] - stiff_at) for k in range(floors))
            one = {"push": push, "base": base, "share": max(ah, least), "period": period, "weight": total, "offCentre": off,
                   "twist": _twist(d, plain, lines, floors, way), **_drift(d, moved, lines, floors, tall, push, carried, way)}
            if walls:
                one["walls"] = min(max(sum(f for _, f, line in back if isinstance(line, core_wall.Core)) / sum(f for _, f, _ in back), 0.0), 1.0)
            if out:  # keep the worse of the two ways to hold the walls
                worse = max(one, out, key=lambda x: x["drift"])
                one = {**worse, "twist": max(one["twist"], out["twist"]), "stability": max(one["stability"], out["stability"]), **({"walls": max(one["walls"], out["walls"])} if walls else {})}
            out = one
        sway["directions"][d] = out
    regular = not b.get("off") and len(set(top.values())) == 1 and all(one["twist"] <= TWIST_LIMIT for one in sway["directions"].values())
    sway["exact"] = shaking.needed(b["zone"], heights[-1], regular)
    if sway["exact"]:
        round_it = [0.0] * floors
        for (i, j), c in cols.items():
            rows = c["storeys"] + [{"dead": 0.0, "counted": 0.0}]
            for k in range(top[(i, j)]):
                w = rows[k]["dead"] - rows[k + 1]["dead"] + rows[k]["counted"] - rows[k + 1]["counted"]
                round_it[k] += w * ((x_at[i] - centre[k][0]) ** 2 + (y_at[j] - centre[k][1]) ** 2)
        strength = quake.ZONE_FACTOR[b["zone"]] / 2 * importance / (quake.RESPONSE_REDUCTION if ductile else ORDINARY)
        exact = [_shake(on, full, around[how], weight, centre, round_it, strength, quake.SOIL[r["ground"]["soil"]], sway["directions"], lines, tall, carried)
                 for how, on, _, full in ways if how != "alone"]
        for d in ("x", "y"):
            runs += [(d, forces[d]) for forces, _ in exact]
            worse = max((found[d] for _, found in exact), key=lambda one: one["drift"])
            sway["directions"][d].update(worse, stability=max(found[d]["stability"] for _, found in exact))
    else:
        runs += still["x"] + still["y"]
    blow = sway["wind"] = wind.push(b, r["tall"], _faces(cols, top, x_at, y_at, floors), {"x": len(y_at), "y": len(x_at)}, importance > 1, r["parapet"])
    for d, way in (("x", 0), ("y", 1)):
        one, v = blow["directions"][d], [0.0] * (3 * floors)
        for k, (f, arm) in enumerate(zip(one["push"], one["at"])):
            v[3 * k + way] = f
            v[3 * k + 2] = f * (-arm if d == "x" else arm)
        got = [(solve(full, [v])[0], on) for how, on, _, full in ways if how != "alone"]
        runs += [(d + "Wind", _forces(moved, on)) for moved, on in got]
        top_moves = max(abs(moved[3 * (line.top - 1) + way] + (-at if d == "x" else at) * moved[3 * (line.top - 1) + 2]) / sum(tall[:line.top]) for moved, _ in got for own, at, line in lines if own == d)
        one.update(sway=wind.STIFFER * top_moves, worse=one["total"] > sway["directions"][d]["base"], stability=max(_drift(d, [moved], lines, floors, tall, one["push"], carried, way)["stability"] for moved, _ in got))
    blow["sway"] = max(one["sway"] for one in blow["directions"].values())
    for d, way in (("x", 0), ("y", 1)):
        sway["directions"][d]["picture"] = _picture(d, sway["directions"][d], [(on, full) for how, on, _, full in ways if how != "alone"], lines, centre,
                                                    0.05 * size["y" if d == "x" else "x"], cols, floors)
    # The weight of the floors on the leaning building pushes it further (P-delta): 1 / (1 - Q) where IS 456 Annex E-2 calls the frame swaying.
    leans = {}
    for d in ("x", "y"):
        for name, q in ((d, sway["directions"][d]["stability"]), (d + "Wind", blow["directions"][d]["stability"])):
            leans[name] = 1 / (1 - min(q, 0.5)) if q > SWAY_LIMIT else 1.0
        n, push = "xy".index(d), sway["directions"][d]["push"]
        at = solve([[over[3 * p + n][3 * q + n] for q in range(floors)] for p in range(floors)], [push])[0]
        sway["directions"][d]["stiff"] = [sum(push[k:]) / max(at[k] - (at[k - 1] if k else 0.0), 1e-12) for k in range(floors)]  # kN/m of every storey
        sway["directions"][d]["middle"] = sum(w * at[0 if d == "x" else 1] for w, at in zip(weight, centre)) / sum(weight)
    runs = [(d, {key: f * leans[d] for key, f in forces.items()} if leans[d] > 1 else forces) for d, forces in runs]
    sway.update(leans=leans, weights=weight)
    columns: dict[Any, dict[str, float]] = {(at, k): {"axial": 0.0, "x": 0.0, "y": 0.0, "baseX": 0.0, "baseY": 0.0} for at, n in top.items() for k in range(1, n + 1)}
    out_beams: dict[Any, tuple[float, float]] = {}
    each: dict[str, dict[Any, list[float]]] = {"x": {}, "y": {}, "xWind": {}, "yWind": {}}
    singly: dict[str, dict[Any, dict[str, float]]] = {"x": {}, "y": {}}
    none = {"axial": 0.0, "x": 0.0, "y": 0.0, "footX": 0.0, "footY": 0.0}
    cores: dict[str, dict[str, dict[str, list[list[float]]]]] = {}  # name: way of the push: way of the walls: moment and shear at each storey
    for d, forces in runs:
        for (kind, name, k, own), f in forces.items():
            f = abs(f)
            if d in singly and kind in ("axial", "top", "bottom", "foot"):
                c, what = singly[d].setdefault((name, max(k, 1)), dict(none)), own or "axial"
                c[what] = max(c[what], f)
                if kind == "foot":
                    c["foot" + own.upper()] = max(c["foot" + own.upper()], f)
            if kind == "axial":
                c = columns[(name, max(k, 1))]
                c["axial"] = max(c["axial"], f)
            elif kind in ("top", "bottom", "foot"):
                c = columns[(name, max(k, 1))]
                c[own] = max(c[own], f)
                if kind == "foot":
                    c["base" + own.upper()] = max(c["base" + own.upper()], f)
            elif kind in ("left", "right"):
                each[d].setdefault((name, k), [0.0, 0.0])[kind == "right"] = max(each[d].get((name, k), [0.0, 0.0])[kind == "right"], f)
            else:
                rows = cores.setdefault(name, {}).setdefault(d, {}).setdefault(own, [])
                while len(rows) <= k:
                    rows.append([0.0, 0.0, 0.0])
                n = ("moment", "shear", "push").index(kind)
                rows[k][n] = max(rows[k][n], f)
    for key in {key for one in each.values() for key in one}:
        one, two = each["x"].get(key, [0.0, 0.0]), each["y"].get(key, [0.0, 0.0])
        gusts = [each[d].get(key, [0.0, 0.0]) for d in ("xWind", "yWind")]
        out_beams[key] = tuple(max(p + quake.OTHER_WAY * q, q + quake.OTHER_WAY * p, *w) for p, q, *w in zip(one, two, *gusts))
    # Each way of the earthquake with 30% of the other, for the forces that it brings by itself.
    mix = lambda one, two: {k: one[k] + quake.OTHER_WAY * two[k] for k in one}  # noqa: E731
    # A push one way also bends columns the other way when the building twists, so both moments of one push are kept together.
    apart = {"columns": {d: {key: mix(singly[d].get(key, none), singly[o].get(key, none)) for key in {**singly["x"], **singly["y"]}} for d, o in ("xy", "yx")},
             "beams": {key: {d: tuple(p + quake.OTHER_WAY * q for p, q in zip(each[d].get(key, [0.0, 0.0]), each[o].get(key, [0.0, 0.0]))) for d, o in ("xy", "yx")} for key in {**each["x"], **each["y"]}}}
    blown = {"x": {}, "y": {}}
    for d, forces in runs:
        for (kind, name, k, own), f in forces.items() if d.endswith("Wind") else ():
            if kind in ("top", "bottom", "foot"):
                c = blown[d[0]].setdefault((name, max(k, 1)), dict(none))
                c[own] = max(c[own], abs(f))
                if kind == "foot":
                    c["foot" + own.upper()] = max(c["foot" + own.upper()], abs(f))
    for key, c in columns.items():
        for own, main, other in (("x", "x", "y"), ("y", "y", "x")):
            for name, field in ((own, own), ("base" + own.upper(), "foot" + own.upper())):
                along, across = (max(apart["columns"][w].get(key, none)[field], blown[w].get(key, none)[field]) for w in (main, other))
                c[name], c[name + "With"] = max(c[name], along), across
    both = sway["directions"].values()
    sway.update({k: max(v[k] for v in both) for k in ("drift", "stability", "twist")})
    sway["stability"] = max(sway["stability"], *(one["stability"] for one in blow["directions"].values()))
    sway["moves"] = sway["stability"] > SWAY_LIMIT
    return {"beams": out_beams, "columns": columns, "sway": sway, "cores": {name: _together(got) for name, got in cores.items()}, "apart": apart}


def _picture(d, one, ways, lines, centre, off, cols, floors) -> dict[str, Any]:
    """The bent shape of the building in an earthquake along d, for the moving picture.

    It is the shape in which the frames hold the calculated push of every floor, 0.05 b off the
    centre of the weight on the worse side. The method of the ways of shaking gives only the
    largest value of each movement, not all of them at one moment, so the shape is scaled until
    its top moves as far as that method says ("scale", close to 1).
    floors: moves along x and y of the corner of the plan, m, and the turn. joints: for each
    column and way, [level, move, turn] from the lowest joint up. at: where each push acts, m.
    feet, on soil that gives way: for each column and way, how far its footing moves up, m, and turns."""
    way, top, best = (0 if d == "x" else 1), floors - 1, None
    far = lambda m, k: max(abs(m[3 * k + way] + (-at if d == "x" else at) * m[3 * k + 2]) for own, at, line in lines if own == d and line.top > k)  # noqa: E731
    for on, full in ways:
        for sign in (1, -1):
            v = [0.0] * (3 * floors)
            for k, f in enumerate(one["push"]):
                arm = centre[k][1 - way] + sign * off
                v[3 * k + way] = f
                v[3 * k + 2] = f * (-arm if d == "x" else arm)
            m = solve(full, [v])[0]
            if best is None or far(m, top) > far(best, top):
                best, held_by = m, [x for x in on if isinstance(x[2], Line)]
    scale = one["storeys"][top]["far"] / 1000 / far(best, top)
    m = [scale * v for v in best]
    joints: dict[str, dict[str, list[list[float]]]] = {c["id"]: {} for c in cols.values()}
    feet: dict[str, dict[str, list[float]]] = {}
    for own, at, line in held_by:
        n, arm = (0, -at) if own == "x" else (1, at)
        moved = [m[3 * k + n] + arm * m[3 * k + 2] for k in range(line.top)]
        for (col, level), (move, turn) in sorted(line.joints(moved).items(), key=lambda j: j[0][1]):
            joints[cols[col]["id"]].setdefault(own, []).append([level, round(move, 7), round(turn, 8)])
        for col, (up, turn) in line.under(moved).items():
            feet.setdefault(cols[col]["id"], {})[own] = [round(up, 8), round(turn, 8)]
    return {"floors": [[round(v, 8) for v in m[3 * k:3 * k + 3]] for k in range(floors)], "joints": joints, "at": [[round(v, 3) for v in c] for c in centre], "scale": round(scale, 3), **({"feet": feet} if feet else {})}


def _forces(m, on) -> dict[Any, float]:
    """The force in every part when the floors move like this: (what, name, level or storey, way of its line)."""
    out: dict[Any, float] = {}
    turn: dict[tuple[str, int], dict[str, Any]] = {}  # slanted beams: how far each end turns along the beam
    for own, at, line in on:
        way, arm = (0, -at) if own == "x" else (1, at)
        got = line.forces([m[3 * k + way] + arm * m[3 * k + 2] for k in range(line.top)])
        for what, rows in got.get("core", {}).items():
            out.update({(what, line.name, k, own): v for k, v in enumerate(rows)})
        for (at_col, k), f in got["columns"].items():
            out[("axial", at_col, k, "")] = out.get(("axial", at_col, k, ""), 0.0) + f["axial"]
            out[("top", at_col, k, own)] = f["top"]
            out[("foot" if k == 0 or (at_col, 0) not in got["columns"] else "bottom", at_col, k, own)] = f["bottom"]
        for (name, level), (left, right) in got["beams"].items():
            out[("left", name, level, own)], out[("right", name, level, own)] = left, right
        for name, level, col, end, turned, k, long in got.get("slants", ()):
            row = turn.setdefault((name, level), {"from": 0.0, "to": 0.0, "k": k, "long": long, "at": {}})
            row[end] += turned
            row["at"][end] = col
    for (name, level), t in turn.items():
        out[("left", name, level, "")], out[("right", name, level, "")] = t["k"] * (4 * t["from"] + 2 * t["to"]), t["k"] * (4 * t["to"] + 2 * t["from"])
        lift = 6 * t["k"] * (t["from"] + t["to"]) / t["long"]  # it lifts the column at its start and presses on the other
        for end, sign in (("from", -1), ("to", 1)):
            for k in range(level + 1):
                key = ("axial", t["at"][end], k, "")
                if key in out:
                    out[key] += sign * lift
    return out


def _shake(on, full, around, weight, centre, round_it, strength, soil, static, lines, tall, carried) -> tuple[dict, dict]:
    """Response spectrum method both ways: the forces of every part, and how the building moves."""
    floors, total = len(weight), sum(weight)
    found = shaking.modes(full, weight, centre, round_it)
    each = [_forces(one["shape"], on) for one in found]
    names = list(each[0])
    forces, moves = {}, {}
    for d, way in (("x", 0), ("y", 1)):
        used = [n for n, one in enumerate(found) if one["share"][way] > 5e-4]
        periods = [found[n]["period"] for n in used]
        pushes = [strength * shaking.spectrum(found[n]["period"], *soil) * found[n]["pull"][way] for n in used]  # on a shape of size 1
        swing = [p * found[n]["soft"] for n, p in zip(used, pushes)]
        shears = shaking.together([[p * sum(w * found[n]["own"][3 * q + way] for q, w in enumerate(weight) if q >= k) for k in range(floors)] for n, p in zip(used, pushes)], periods)
        up = max(1.0, static[d]["base"] / shears[0])
        shears = [up * s for s in shears]
        peak = shaking.together([[up * a * each[n][name] for name in names] for n, a in zip(used, swing)], periods)
        extra = _forces(around[d], on)
        forces[d] = {name: p + abs(extra[name]) for name, p in zip(names, peak)}
        own = [(at, line.top) for dd, at, line in lines if dd == d]
        step = lambda m, k, at: (m[3 * k + way] - (m[3 * k - 3 + way] if k else 0.0)) + (-at if d == "x" else at) * (m[3 * k + 2] - (m[3 * k - 1] if k else 0.0))  # noqa: E731
        spots = [(k, at) for k in range(floors) for at, high in own if high > k]
        moved = shaking.together([[up * a * step(found[n]["shape"], k, at) for k, at in spots] for n, a in zip(used, swing)], periods)
        moved = [m + abs(step(around[d], k, at)) for m, (k, at) in zip(moved, spots)]
        whole = lambda m, k, at: m[3 * k + way] + (-at if d == "x" else at) * m[3 * k + 2]  # noqa: E731
        gone = shaking.together([[up * a * whole(found[n]["shape"], k, at) for k, at in spots] for n, a in zip(used, swing)], periods)
        gone = [g + abs(whole(around[d], k, at)) for g, (k, at) in zip(gone, spots)]
        storeys = []
        for k in range(floors):
            here = [m for m, (q, _) in zip(moved, spots) if q == k]
            storeys.append({"level": k + 1, "shear": shears[k], "move": max(here) * 1000, "ratio": max(here) / tall[k], "far": max(g for g, (q, _) in zip(gone, spots) if q == k) * 1000,
                            "stability": 1.2 * carried[k] * sum(here) / len(here) / (shears[k] * tall[k])})
        moves[d] = {"storeys": storeys, "drift": max(s["ratio"] for s in storeys), "stability": max(s["stability"] for s in storeys),
                    "base": shears[0], "share": shears[0] / total, "push": [a - z for a, z in zip(shears, [*shears[1:], 0.0])],
                    "raised": up, "modes": [{"period": one["period"], "share": one["share"][way], "turns": one["turns"]} for one in found]}
    return forces, moves


def _stiffness(lines, floors) -> list[list[float]]:
    """Each floor: moves along x, along y and turns. A line at y moves by ux - turn y, one at x by uy + turn x."""
    full = [[0.0] * (3 * floors) for _ in range(3 * floors)]
    for d, at, line in lines:
        way, arm = (0, -at) if d == "x" else (1, at)
        for p in range(line.top):
            for q in range(line.top):
                k = line.stiff[p][q]
                full[3 * p + way][3 * q + way] += k
                full[3 * p + way][3 * q + 2] += k * arm
                full[3 * p + 2][3 * q + way] += k * arm
                full[3 * p + 2][3 * q + 2] += k * arm * arm
    return full


def _cores(one, plan, tall, e, sbc, rocking) -> list[tuple[str, float, core_wall.Core]]:
    """The walls of one lift as two lines, one each way."""
    s, out = plan["section"], []
    for d, n in (("x", 1), ("y", 0)):
        way = "u" if d == plan["along"] else "v"
        turn = core_wall.turning(s, way, STIFF_SOIL * sbc) if rocking else None
        at = plan["push" if way == "u" else "middle"][n]
        out.append((d, at, core_wall.Core(one["id"], tall[:len(one["core"]["own"])], core_wall.CRACKED * e * s["iu" if way == "u" else "iv"],
                                          core_wall.SHEAR_MODULUS * e * s["shearU" if way == "u" else "shearV"], turn)))
    return out


def _together(got) -> list[list[dict[str, float]]]:
    """For every storey the forces of the lift walls that act at the same time: moment, shear and push of the floor along x and along y."""
    storeys = len(next(iter(next(iter(got.values())).values())))
    none = {"x": [[0.0] * 3] * storeys, "y": [[0.0] * 3] * storeys}
    out = []
    for k in range(storeys):
        rows = []
        for main, other in (("x", "y"), ("y", "x")):
            a, z = got.get(main, none), got.get(other, none)
            rows.append({f"{w}{d}": a[d][k][n] + quake.OTHER_WAY * z[d][k][n] for n, w in enumerate("mvp") for d in "xy"} | {"way": main})
        rows += [{f"{w}{d}": got[g][d][k][n] for n, w in enumerate("mvp") for d in "xy"} | {"way": "wind"} for g in ("xWind", "yWind") if g in got]
        out.append(rows)
    return out


STIFF_SOIL = 120  # kN/m3 for every kN/m2 of safe pressure, as in raft.py
WALL_OUT = 0.15  # m from the column lines to the face of the outer walls


def _faces(cols, top, x_at, y_at, floors) -> dict[str, list[tuple[float, float]]]:
    """What the wind along x and y meets on each storey: from and to, across the plan."""
    out: dict[str, list[tuple[float, float]]] = {"x": [], "y": []}
    for k in range(1, floors + 1):
        here = [at for at in cols if top[at] >= k]
        for d, n, line in (("x", 1, y_at), ("y", 0, x_at)):
            out[d].append((min(line[at[n]] for at in here) - WALL_OUT, max(line[at[n]] for at in here) + WALL_OUT))
    return out


def _twist(d, m, lines, floors, way) -> float:
    """Most over least sideways movement of the column lines at a floor, IS 1893 Table 5 (i)."""
    worst = 1.0
    for k in range(floors):
        moves = [abs(m[3 * k + way] + (-at if d == "x" else at) * m[3 * k + 2]) for own, at, line in lines if own == d and line.top > k]
        worst = max(worst, max(moves) / max(min(moves), 1e-12))
    return worst


def _drift(d, moved, lines, floors, tall, push, carried, way) -> dict[str, Any]:
    """Sideways movement of each storey at its worst column line, and the stability index."""
    storeys = []
    for k in range(floors):
        worst = middle = far = 0.0
        for m in moved:
            step = lambda n: m[n] - (m[n - 3] if k else 0.0)  # noqa: E731
            at_lines = [abs(step(3 * k + way) + (-at if d == "x" else at) * step(3 * k + 2)) for own, at, line in lines if own == d and line.top > k]
            worst = max(worst, *at_lines)
            far = max(far, *(abs(m[3 * k + way] + (-at if d == "x" else at) * m[3 * k + 2]) for own, at, line in lines if own == d and line.top > k))
            middle = max(middle, sum(at_lines) / len(at_lines))
        shear = sum(push[k:])
        storeys.append({"level": k + 1, "shear": shear, "move": worst * 1000, "ratio": worst / tall[k], "far": far * 1000, "stability": 1.2 * carried[k] * middle / (shear * tall[k])})
    return {"storeys": storeys, "drift": max(s["ratio"] for s in storeys), "stability": max(s["stability"] for s in storeys)}
