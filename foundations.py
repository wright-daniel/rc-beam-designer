"""
foundations.py

The footings of a building side by side: which ones would touch, and shared
footings for the columns under which they do.

Every footing is a rectangle on the plan. Two that are closer than CLEAR
cannot be dug and cast on their own. "foot" of the building says what to do:

- "auto": columns in one line that clash get one shared footing
  (footing_shared.py), and close columns that stand in no line get one pad
  under just them (a small raft). Joining along the plan, down it, and only
  the ones that touch are all tried, and the one with the fewest clashes left,
  then the cheapest, is kept.
- "x" or "y": join in that direction only.
- "single": never join, only report.
- "raft": one slab under everything (raft.py). "auto" takes it too when
  shared footings still touch or do not pass.
- "pile": piles (piles.py), under one slab where their caps would touch
  (pile_raft.py).
- "aim": an estimate for soil that carries none of these as it is known now. The
  piles are sized for the building, and the load a pile test must prove is
  given. It is never shown as passing.

A shared footing that comes too close to a neighbour is tried narrower and
longer first, then joined with the next column in its line. What still
clashes is reported.
"""

from __future__ import annotations

import math
from typing import Any, Callable

from footing_pad import CONCRETE_COST, STEEL_COST

CLEAR = 0.1  # m between two footings, for the formwork
BED, BED_LIP = 0.1, 0.1  # m, plain levelling concrete under a footing: its thickness, and how far it reaches past
MOST = 12  # columns on one footing
ASIDE = 0.8  # m that columns on one footing may stand out of line
CROWD = 6  # columns under one pad that stand in no line; with more it is a raft
PADS = 16  # pads tried for one building
FULL = 0.7  # share of the ground between the columns covered by footings, over which small pads cannot come free of each other
DIG = 250  # rupees per m3, to compare foundations only
FEET = ("auto", "single", "x", "y", "raft", "pile", "aim")

Rect = tuple[float, float, float, float]


def gap(a: Rect, b: Rect) -> float:
    """Clear distance in m. Negative: how far they overlap, measured the shorter way."""
    dx, dy = max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3])
    return math.hypot(dx, dy) if dx > 0 and dy > 0 else max(dx, dy)


def clashes(bases: list[dict[str, Any]]) -> list[tuple[float, int, int]]:
    """(gap, one, other) for every pair that is too close, the worst first."""
    return sorted((g, i, j) for i in range(len(bases)) for j in range(i) if (g := gap(bases[i]["rect"], bases[j]["rect"])) < CLEAR - 1e-6)


def cost(base: dict[str, Any], depth: float) -> float:
    """Rupees for one footing with its levelling layer and its pit, to compare it with others."""
    d, (left, top, right, bottom) = base["design"], base["rect"]
    area = d.get("area") or (right - left) * (bottom - top)
    return area * ((d.get("thick") or 0) / 1000 + BED) * CONCRETE_COST + sum((d.get("kg") or {}).values()) * STEEL_COST + area * depth * DIG


def _line(points) -> str | None:
    """"x" if they all lie on about one line across the plan, "y" if on one down it."""
    wide, deep = (max(p[k] for p in points) - min(p[k] for p in points) for k in (0, 1))
    if min(wide, deep) > ASIDE + 1e-6:
        return None
    return "x" if deep <= wide else "y"


class _Plan:
    def __init__(self, columns: dict[str, dict[str, Any]], share: Callable, ways: str):
        self.columns, self.share, self.ways = columns, share, ways
        self.groups = {(k,): c["base"] for k, c in columns.items()}
        self.tried: set = set()
        self.pads = 0

    def list(self) -> list[dict[str, Any]]:
        return list(self.groups.values())

    def _with_between(self, ids) -> tuple[tuple[str, ...], str] | None:
        """These columns and all others that stand between them on their line."""
        way = _line([self.columns[k]["at"] for k in ids])
        if way is None or way not in self.ways:
            return None
        along, across = (0, 1) if way == "x" else (1, 0)
        at = [self.columns[k]["at"] for k in ids]
        low, high = min(p[along] for p in at), max(p[along] for p in at)
        near, far = min(p[across] for p in at), max(p[across] for p in at)
        inside = [k for k, c in self.columns.items() if near - 1e-3 <= c["at"][across] <= far + 1e-3 and low - 1e-6 <= c["at"][along] <= high + 1e-6]
        whole = {m for g in self.groups if set(g) & set(inside) for m in g}
        if _line([self.columns[k]["at"] for k in whole]) != way or len(whole) > MOST:
            return None
        return tuple(sorted(whole, key=lambda k: self.columns[k]["at"][along])), way

    def join(self, ids) -> bool:
        got = self._with_between(ids)
        if not got or got[0] in self.groups:
            return False
        base = self.share(got[0], got[1], None)
        self.groups = {g: b for g, b in self.groups.items() if not set(g) & set(got[0])}
        self.groups[got[0]] = base
        return True

    def narrow(self, ids, over: float) -> bool:
        """The same shared footing, narrower and longer."""
        base = self.groups[ids]
        if len(ids) < 2 or base["way"] not in self.ways:
            return False
        r = base["rect"]
        across = (r[3] - r[1]) if base["way"] == "x" else (r[2] - r[0])
        widest = 50 * math.floor((across - 2 * over) * 20 + 1e-9)
        if widest < 600 or (ids, widest) in self.tried:
            return False
        self.tried.add((ids, widest))
        new = self.share(ids, base["way"], widest)
        if new["design"]["verdict"] != "SAFE":
            return False
        self.groups[ids] = new
        return True

    def reach_out(self, ids) -> bool:
        """Take in the nearest column on the same line, so that the footing gets narrower."""
        at = [self.columns[k]["at"] for k in ids]
        near = sorted((min(math.dist(p, c["at"]) for p in at), k) for k, c in self.columns.items() if k not in ids and _line([*at, c["at"]]) in tuple(self.ways))
        return any(self.join((*ids, k)) for _, k in near[:2])

    def _pad(self, block: Callable, ids, stop=None) -> dict[str, Any] | None:
        """block(), as long as the search stays short."""
        if len(ids) > CROWD or self.pads >= PADS:
            return None
        self.pads += 1
        return block(ids, stop)

    def _keep_off(self, ids, other, block: Callable) -> bool:
        """The same pad, but stopping short of the footing next to it."""
        base = self.groups[ids]
        if base["way"] != "pad":
            return False
        mine, its = base["rect"], self.groups[other]["rect"]
        cuts = [its[2] + CLEAR, its[3] + CLEAR, its[0] - CLEAR, its[1] - CLEAR]  # left, top, right, bottom edge of the pad
        moves = [cuts[0] - mine[0], cuts[1] - mine[1], mine[2] - cuts[2], mine[3] - cuts[3]]
        side = min(range(4), key=lambda k: moves[k])
        stop = list(base.get("stop") or [None] * 4)
        stop[side] = cuts[side]
        if (ids, tuple(stop)) in self.tried:
            return False
        self.tried.add((ids, tuple(stop)))
        new = self._pad(block, ids, stop)
        if new is None or new["design"]["verdict"] != "SAFE":
            return False
        self.groups[ids] = {**new, "stop": stop}
        return True

    def _gather(self, a, b, block: Callable) -> bool:
        """Join two that touch: in one line as a shared footing, otherwise, or where that does not pass, as one pad."""
        got = self._with_between((*a, *b))
        ids = got[0] if got else tuple(sorted((*a, *b)))
        if len(ids) > MOST or ids in self.groups:
            return False
        base = self.share(got[0], got[1], None) if got else None
        if base is None or base["design"]["verdict"] != "SAFE":
            base = self._pad(block, ids) or base
        if base is None:
            return False
        self.groups = {g: x for g, x in self.groups.items() if not set(g) & set(ids)}
        self.groups[ids] = base
        return True

    def cluster(self, block: Callable) -> None:
        """Change only what touches: a joined footing keeps off its neighbour if it still passes, otherwise the two are joined."""
        for _ in range(40):
            keys = list(self.groups)
            for g, i, j in clashes(self.list()):
                pair = sorted((keys[i], keys[j]), key=len, reverse=True)
                if any(self._keep_off(k, o, block) or self.narrow(k, CLEAR - g) for k, o in (pair, pair[::-1])) or self._gather(*pair, block):
                    break
            else:
                return

    def settle(self) -> None:
        for _ in range(40):
            keys = list(self.groups)
            for g, i, j in clashes(self.list()):
                a, b = keys[i], keys[j]
                if self.join((*a, *b)) or any(self.narrow(k, CLEAR - g) for k in sorted((a, b), key=len, reverse=True)) or any(self.reach_out(k) for k in sorted((a, b), key=len, reverse=True)):
                    break
            else:
                return


def _covered(columns: dict[str, dict[str, Any]]) -> float:
    """Area of the separate footings over the ground they stand on."""
    rects = [c["base"]["rect"] for c in columns.values()]
    ground = (max(r[2] for r in rects) - min(r[0] for r in rects)) * (max(r[3] for r in rects) - min(r[1] for r in rects))
    return sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects) / ground


def arrange(columns: dict[str, dict[str, Any]], share: Callable, foot: str = "auto", block: Callable | None = None, depth: float = 1.5) -> list[dict[str, Any]]:
    """
    The footings to build. columns: id -> {"at": (x, y) in m, "base": its own
    footing}. A base is {"columns", "way", "rect", "design"}, and
    share(ids, way, widest) designs one for several columns in a line, and
    block(ids, stop) one pad for columns that stand close together in any way, or
    None. stop: edges (left, top, right, bottom) it may not pass, or None.
    """
    own = [c["base"] for c in columns.values()]
    if foot == "single" or not clashes(own):
        return own
    best = None
    asked = foot in ("x", "y")
    if block and _covered(columns) > FULL:
        block = None
    for ways in ((foot, "near") if asked else ("near", "xy", "x", "y")) if block else ((foot,) if asked else ("xy", "x", "y")):
        if asked and best and not best[0][0]:
            break  # the way that was asked for works
        plan = _Plan(columns, share, "xy" if ways == "near" else ways)
        if ways == "near":
            plan.cluster(block)
        else:
            plan.settle()
        bases = plan.list()
        touching = clashes(bases)
        bad = {i for i, x in enumerate(bases) if x["design"]["verdict"] != "SAFE"} | {k for _, i, j in touching for k in (i, j)}
        score = (len(bad), len(touching), sum(cost(b, depth) for b in bases))
        if best is None or score < best[0]:
            best = (score, bases)
    return best[1]
