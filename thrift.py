"""
thrift.py

Better versions of a building that already passes, and are still safe: cheaper,
with less material, or easier to build. Every
version is the whole building analysed and designed again, footings included.

The automatic sizes start from rules of thumb (a slab of span / 30, beams and
columns from a first estimate), so they are often larger than the full design
needs. The search walks down from them one step at a time:
1. Settings of the whole building: concrete no stronger than M25, the
   automatic kind of footing.
2. Slabs 10 mm thinner, columns 50 mm smaller, beams and ground beams one usual
   size smaller or of another shape, all parts of one size together. If some of
   them do not pass, the others are tried without them.
A step stays only if it saves money, every part passes all its own checks, with
the full safety factors of the codes, and nothing in the list of the whole
building gets worse. Bars may become crowded at two more columns at most, and
the version then says so.

The same is done for the best other layout of the columns or beams, so there
are up to two choices: the columns stay where they are, or they move.

What is never changed: loads, soil, earthquake and wind, depth of the footings,
the kind of walls, and sizes chosen by hand. Concrete under M25 is not offered,
although it is cheaper: IS 456 Table 5 asks for M25 in moderate exposure, which
includes concrete in the ground.

Two other aims use the same walk and the same rules:
- "material": what counts is the concrete and the steel, each as a share of what
  the building takes now, half and half. Neither may go up.
- "build": what counts is how many different things the site has to make: sizes
  of columns, beams, ground beams and footings, thicknesses of bars, and columns
  where the bars are crowded. Parts of the same kind are given the same size, step
  by step, while the cost goes up by 5% at most. The columns stay where they are.

With a time limit it stops when the time is up, says how far it got, and the
next call with the same building carries on.
"""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from typing import Any

import building
import building_design
import fixes

THIN = 110  # mm, the thinnest slab: under this, bars at the top and the bottom with their cover are hard to place well
NARROW = 300  # mm, the smallest column (IS 13920 Cl. 7.1); thicker beam bars ask for more, and that is checked
GRADE = 25
WORTH = 0.002  # a step that saves less is not taken
MORE_CROWDED = 2  # columns with crowded bars that a version may add; it then says so
OFFER = 0.01  # a version that saves less is not shown
AIMS = ("cost", "material", "build")
ROOM = 0.05  # what an easier version may cost more
SHAPES = ((0, -50), (-70, 0), (0, 50), (-70, 50), (-70, 100), (-100, 0), (0, -100))  # mm on the width and depth of a beam

_searches: OrderedDict[str, "_Search"] = OrderedDict()


def _state(b: dict[str, Any], d: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """As fixes._Tries gives it, so that the same tables can be made of it."""
    return {"set": change, "b": b, "design": d, "bad": [p for p in d["parts"] if p["state"] != "ok"], "estimate": None}


def _worse(now, then) -> bool:
    """Whether something in the lists of the whole building was in order and is not any more."""
    a, z = now["design"], then["design"]
    fine = {t["name"] for t in a["todo"] if t["done"]}
    bad = {x["name"] for x in a["loads"]["whole"] if x["state"] != "ok"}
    return any(t["name"] in fine and not t["done"] for t in z["todo"]) or any(x["state"] != "ok" and x["name"] not in bad for x in z["loads"]["whole"]) or _crowded(z) > _crowded(a) + MORE_CROWDED


def _crowded(d) -> int:
    """Columns where the beam bars are hard to place. A warning, not a failure."""
    return sum(bool(j["crowded"]) for j in d["loads"].get("joints") or [])


def _amounts(d: dict[str, Any]) -> tuple[float, float]:
    """Concrete, m3, and steel, kg, of the whole structure."""
    kinds = d["loads"]["quantities"]["kinds"]
    return sum(k["concrete"] for k in kinds), sum(s["kg"] for k in kinds for s in k["steel"])


def ease(d: dict[str, Any]) -> dict[str, int]:
    """How many different things the site has to make. Fewer are quicker, with fewer mistakes."""
    r = d["loads"]
    sizes = lambda rows: len({tuple(sorted((m["b"], m["D"]))) for m in rows})  # noqa: E731
    return {"column": sizes(r["columns"]), "beam": len({(m["b"], m["D"]) for m in r["beams"]}), "tie": len({(m["b"], m["D"]) for m in r["ties"]}),
            "footing": len({p["size"] for p in d["parts"] if p["kind"] == "footing"}),
            "bar": len({s["dia"] for k in r["quantities"]["kinds"] for s in k["steel"] if s["kg"] > 0}), "crowded": _crowded(d)}


def _alike(b: dict[str, Any], r: dict[str, Any]) -> list[tuple[str, dict[str, list[int]]]]:
    """Steps that give one group of parts the size of another, the smallest change first; and larger columns where the bars are crowded."""
    hand, out = set(b["hand"]), []
    crowded = {j["id"] for j in r.get("joints") or [] if j["crowded"]}
    for kind, rows, choices in (("column", r["columns"], None), ("beam", r["beams"], building.beam_choices), ("tie", r["ties"], building.tie_choices)):
        groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for m in rows:
            groups.setdefault((m["b"], m["D"]), []).append(m)
        for size, ms in groups.items():
            if any(m["id"] in hand for m in ms) or (kind == "column" and size[0] != size[1]):
                continue
            for to in groups:
                if to == size or (kind == "column" and to[0] != to[1]) or (choices and any(to not in choices(b, m["span"]) for m in ms)):
                    continue
                moved = sum(m.get("span") or 3 for m in ms) * abs(to[0] * to[1] - size[0] * size[1])
                out.append((moved, kind, {m["id"]: [to[0]] if kind == "column" else list(to) for m in ms}))
            if kind == "column" and crowded & {m["id"] for m in ms}:
                out.append((3 * len(ms) * ((size[0] + 50) ** 2 - size[0] ** 2), kind, {m["id"]: [size[0] + 50] for m in ms}))
    return [(kind, step) for _, kind, step in sorted(out, key=lambda x: x[0])]


def _steps(b: dict[str, Any], r: dict[str, Any]) -> list[tuple[str, dict[str, list[int]]]]:
    """Sizes one step on from the ones in r: (name of the step, sizes)."""
    out: list[tuple[str, dict[str, list[int]]]] = []
    hand = set(b["hand"])
    if "slab" not in hand:  # the thinnest of three first: one step alone can cost more, where the next saves again. Then two steps back
        out += [("slab", {"slab": [thin]}) for k in (2, 1, 0, -2, -3) if (thin := (r["slab"] - 1) // 10 * 10 - 10 * k) >= THIN]
    groups: dict[tuple, list[str]] = {}
    for c in r["columns"]:
        if c["id"] not in hand and c["b"] == c["D"] and c["b"] - 50 >= NARROW:
            groups.setdefault((c["b"],), []).append(c["id"])
    out += [("column", {i: [size - 50] for i in ids}) for (size,), ids in sorted(groups.items(), reverse=True)]
    for kind, rows, choices, shapes in (("beam", r["beams"], building.beam_choices, SHAPES), ("tie", r["ties"], building.tie_choices, SHAPES[:1])):
        sizes: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for m in rows:
            if m["id"] not in hand and m["kind" if kind == "tie" else "id"] != "strap":
                sizes.setdefault((m["b"], m["D"]), []).append(m)
        for (w, h), ms in sorted(sizes.items(), key=lambda x: -x[0][0] * x[0][1]):
            for wider, deeper in shapes:
                to = (w + wider, h + deeper)
                if some := {m["id"]: list(to) for m in ms if to in choices(b, m["span"])}:
                    out.append((kind, some))
    return out


class _Search:
    """The versions found so far. go() can be stopped by its clock at any design and carries on from there."""

    def __init__(self, b: dict[str, Any], aim: str = "cost"):
        self.b = b
        self.aim = aim
        self.now: dict[str, Any] | None = None
        self.tried = 0
        self.found: list[dict[str, Any]] = []  # the version of each start: {"then", "title", "why", "changes"}
        self.work = self._walk()
        self.asked: dict[str, Any] = {}
        self.answer: dict[str, Any] | None = None

    def go(self, seconds: float | None) -> bool:
        """True when there is nothing left to try. The walk asks for one design after the other."""
        clock, start, first = building_design.Clock(seconds), time.monotonic(), self.tried
        while True:
            if seconds is not None and self.tried > first and time.monotonic() - start > seconds:
                return False  # the clock itself does not count designs made of remembered parts
            try:
                if not self.asked:
                    self.asked = self.work.send(None) if self.answer is None else self.work.send(self.answer)
            except StopIteration:
                return True
            b, change = self.asked["b"], self.asked["set"]
            d = building_design.design(b, clock=clock)
            if not d["done"]:
                return False
            self.tried += 1
            self.answer, self.asked = _state(b, d, change), {}

    def score(self, s: dict[str, Any]) -> float:
        """What this search brings down."""
        if self.aim == "build":
            return sum(ease(s["design"]).values())
        if self.aim == "material":
            (c, k), (c0, k0) = _amounts(s["design"]), _amounts(self.now["design"])
            return (c / c0 + k / k0) / 2
        return s["design"]["loads"]["cost"]

    def _allowed(self, s: dict[str, Any]) -> bool:
        """What an aim must not do to reach its end."""
        if self.aim == "build":
            return s["design"]["loads"]["cost"] <= (1 + ROOM) * self.now["design"]["loads"]["cost"]
        return self.aim != "material" or all(z <= a for a, z in zip(_amounts(self.now["design"]), _amounts(s["design"])))

    def _ask(self, change: dict[str, Any]):
        b = {**self.b, **change}
        return None if building.validate(b) else (yield {"b": b, "set": change})

    def _walk(self):
        self.now = yield from self._ask({})
        if self.now is None or self.now["bad"]:
            return
        yield from self._lean({}, "", "")
        if self.aim == "build":
            return
        # The other layouts as they come, and then the cheapest of them step by step.
        best = None
        for change, title, why in self._layouts():
            then = yield from self._ask(change)
            if then and not then["bad"] and not _worse(self.now, then) and (best is None or self.score(then) < self.score(best[0])):
                best = (then, title, why)
        if best:
            yield from self._lean(best[0]["set"], best[1], best[2], best[0])

    def _layouts(self):
        out = [(i["set"], i["title"], i["why"]) for i in building.ideas(self.b) if "splits" in i["set"]]
        for spacing, (title, how) in fixes.SPACING.items():
            if change := fixes.rearranged(self.b, spacing):
                out.append((change, title, f"The outline stays as it is. Columns stand at the corners and {how.replace('following the rooms, ', '')}. Sizes, extra beams and inner walls you placed by hand are worked out again."))
        return out

    def _lean(self, start: dict[str, Any], title: str, why: str, at: dict[str, Any] | None = None):
        """From one layout down to the smallest sizes that pass."""
        base = at or self.now
        one = {"then": base, "title": title, "why": why, "kinds": []}
        self.found.append(one)
        at = base  # where the walk stands; one["then"] is the best it has met
        # A thinner slab may cost as much as before: it is lighter, and then smaller beams can pass.
        lighter = lambda then: then["design"]["loads"]["slab"] < at["design"]["loads"]["slab"]  # noqa: E731
        better = lambda then: self._allowed(then) and self.score(then) < (1 + WORTH if lighter(then) and self.aim != "build" else 1 - WORTH) * self.score(at)  # noqa: E731

        def take(then, kind):
            if self.score(then) < self.score(one["then"]):
                one["then"] = then
            if kind not in one["kinds"]:
                one["kinds"].append(kind)
            return then

        change = dict(start)
        hand = change["sizes"] if "sizes" in change else self.b.get("sizes") or {}
        for more, kind in self._settings():
            then = yield from self._ask({**change, **more})
            if then and not then["bad"] and not _worse(base, then) and better(then):
                at, change = take(then, kind), {**change, **more}
        sizes: dict[str, list[int]] = {}
        seen: set[str] = set()
        moved = True
        while moved:
            moved = False
            for kind, step in (_alike if self.aim == "build" else _steps)({**self.b, **change, "hand": list(hand)}, at["design"]["loads"]):
                for _ in range(3):  # without the ones that do not pass
                    want = {**hand, **sizes, **step}
                    key = json.dumps(want, sort_keys=True)
                    if not step or key in seen:
                        break
                    seen.add(key)
                    then = yield from self._ask({**change, "sizes": want})
                    if then is None:
                        break
                    tight = {p["id"] for p in then["bad"]}
                    if not tight:
                        if not _worse(base, then) and better(then):
                            at, sizes, moved = take(then, kind), {**sizes, **step}, True
                        break
                    if self.aim == "build" or not tight & set(step):
                        break
                    step = {i: v for i, v in step.items() if i not in tight}
                if moved:
                    break

    def _settings(self):
        b = self.b
        if self.aim == "build":
            if b.get("footSizes") != "few":
                yield {"footSizes": "few"}, "alike"
            return
        if (b.get("fck") or building.FCK) > GRADE and b.get("salts") != "yes":
            yield {"fck": GRADE}, "grade"
        if b.get("foot") in ("raft", "pile", "single", "x", "y"):
            yield {"foot": "auto"}, "foot"


THINGS = (("column", "columns"), ("beam", "beams"), ("tie", "beams in the ground"))
FEET = {"needed": "a raft", "asked": "a raft", "walls": "a raft", "piles": "a slab on piles"}


def _names(a: dict[str, Any], z: dict[str, Any], moved: bool) -> list[str]:
    """What is really different between two designs, from their sizes. Automatic sizes move too when something else changes."""
    out = []
    one, two = a["loads"], z["loads"]
    grades = one["quantities"]["fck"], two["quantities"]["fck"]
    if grades[0] != grades[1]:
        out.append(f"M{grades[1]:g} concrete instead of M{grades[0]:g}")
    stands = [FEET.get(r["raft"]) or ("piles" if r["piles"] else "footings") for r in (one, two)]
    if stands[0] != stands[1]:
        out.append(f"{stands[1][0].upper()}{stands[1][1:]} instead of {stands[0]}")
    if one["slab"] != two["slab"]:
        out.append(f"{'Thinner' if two['slab'] < one['slab'] else 'Thicker'} slabs, {two['slab']} mm instead of {one['slab']} mm")
    if moved:
        for key, name in (("columns", "columns"), ("beams", "beams")):
            if len(one[key]) != len(two[key]):
                out.append(f"{len(two[key])} {name} instead of {len(one[key])}")
        return out
    for key, name in THINGS:
        size = lambda r: {m["id"]: m["b"] * m["D"] for m in r[key + "s"]}  # noqa: B023, E731
        was, now = size(one), size(two)
        less = sum(now[k] < was[k] for k in was if k in now)
        more = sum(now[k] > was[k] for k in was if k in now)
        if less or more:
            out.append(f"{less} smaller and {more} larger {name}" if less and more else f"{'Smaller' if less else 'Larger'} {name} ({less or more} of {len(now)})")
    return out


LIKE = (("column", "Columns"), ("beam", "Beams"), ("tie", "Ground beams"), ("footing", "Footings"))


def _fewer(a: dict[str, int], z: dict[str, int]) -> list[str]:
    size = lambda n: f"{n} size{'' if n == 1 else 's'}"  # noqa: E731
    out = [f"{name} in {size(z[k])} instead of {a[k]}" for k, name in LIKE if z[k] < a[k]]
    out += [f"But {name.lower()} in {size(z[k])} instead of {a[k]}" for k, name in LIKE if z[k] > a[k]]
    if z["bar"] != a["bar"]:
        out.append(f"{z['bar']} thicknesses of bars instead of {a['bar']}")
    if z["crowded"] < a["crowded"]:
        out.append(f"{z['crowded'] or 'No'} column{'' if z['crowded'] == 1 else 's'} with crowded bars instead of {a['crowded']}")
    return out


REASON = {
    "material": "The automatic sizes start from rules of thumb. The full design shows that less concrete and steel is enough: every part still passes every check, with the full safety factors of the codes.",
    "build": "Parts of one kind get the same size, so the same shuttering and the same cut bars are used again and there is less to mix up. Every part still passes every check.",
}


def _version(search: "_Search", one) -> dict[str, Any] | None:
    now, aim = search.now, search.aim
    a, z = now["design"]["loads"], one["then"]["design"]["loads"]
    if search.score(one["then"]) > (1 - OFFER) * search.score(now) or not search._allowed(one["then"]):
        return None
    got = fixes._option("", "", now, one["then"])
    names = _names(now["design"], one["then"]["design"], "xs" in one["then"]["set"] or "splits" in one["then"]["set"])
    still = [x for x in got["open"] if not x.startswith("All concrete must then")]
    later: list[str] = []
    if any(k in one["kinds"] for k in ("slab", "column", "beam", "tie")):
        later = ["The sizes then stay as they are. If you change the plan or the loads later, the app checks them again but does not enlarge them by itself: \"Fix recommended issues\" does."]
    if (more := _crowded(one["then"]["design"]) - _crowded(now["design"])) > 0:
        still.insert(0, f"The beam bars are crowded at {more} more column{'s' if more > 1 else ''}, so concrete is harder to place there. They pass, but tell the builder.")
    if "xs" in one["then"]["set"]:
        still.insert(0, "The columns move. Look on the plan that none of them stands in the middle of a room or a doorway.")
    return {**{k: got[k] for k in ("set", "left", "change", "cost", "more", "rows", "estimate")}, "open": still, "steps": [*([one["title"]] if one["title"] else []), *(_fewer(ease(now["design"]), ease(one["then"]["design"])) if aim == "build" else names)],
            "whys": [*([one["why"]] if one["why"] else []), *([REASON[aim]] if aim != "cost" else ["The automatic sizes start from rules of thumb. The full design shows that this is enough: every part still passes every check, with the full safety factors of the codes."] if set(one["kinds"]) - {"grade", "foot"} else []), *later],
            "still": [], "saved": 1 - z["cost"] / a["cost"], "quantities": z["quantities"], "ease": ease(one["then"]["design"]), "score": search.score(one["then"])}


def cheaper(b: dict[str, Any], seconds: float | None = None, aim: str = "cost") -> dict[str, Any]:
    """{"done", "tried", "plans", "passes", "ease"}: versions that come nearer to the aim, the best first. passes is False if the building needs fixing first."""
    if aim not in AIMS:
        raise ValueError(f"aim must be one of {', '.join(AIMS)}")
    key = f"{aim} {json.dumps(b, sort_keys=True)}"
    search = _searches.setdefault(key, _Search(b, aim))
    _searches.move_to_end(key)
    while len(_searches) > 3:
        _searches.popitem(last=False)
    done = search.go(seconds)
    plans = [v for one in search.found if (v := _version(search, one))]
    plans.sort(key=lambda v: v["score"])
    return {"done": done, "tried": max(search.tried - 1, 0), "passes": not (search.now and search.now["bad"]), "plans": plans,
            "ease": ease(search.now["design"]) if search.now else None}
