"""
fixes.py

What is wrong with a building, and changes that put it right. Every option
has been tried: the whole building is analysed and designed again with it,
and it is only offered if fewer parts need attention afterwards.

- A part sized by hand that fails: the automatic size.
- Footings that touch: one shared footing (foundations.py).
- Parts for which no usual size passes: an extra beam across the widest
  rooms, or the columns set out again from the outline (layout.py).

fixes() returns the problems one by one with their options, and "plan": all
the changes together that leave the fewest problems.

With a time limit it stops when the time is up and says how far it got. The
next call starts again, but finds everything finished so far in memory. The
clock only runs from the first new piece of work, so every call gets further.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from typing import Any

import building
import building_design
import layout

SPACING = {"usual": ("Set the columns out again, balanced", "following the rooms, about 4 m apart"),
           "fewer": ("Set out fewer columns, with larger beams", "about 5.5 m apart"),
           "closer": ("Set out more columns, with shorter beams", "about 3 m apart")}
KIND = {"slab": "slab", "balcony": "balcony", "beam": "beam", "column": "column", "footing": "footing", "tie": "beam in the ground", "stair": "stair", "lift": "lift", "tank": "water tank"}
MOST = 12  # problems listed one by one
REHOUSE = 8  # nearest rooms tried for a stair or lift when the columns move


def column_choices(b: dict[str, Any]) -> list[dict[str, Any]]:
    """The numbers of columns the rooms can stand on: see layout.choices."""
    def make(rule):
        fields = rearranged(b, rule)
        if fields is None:
            return None
        shape = building._shape(building._settle({**b, **fields}))
        return {"columns": _standing(shape)}
    return layout.choices(make)


def _standing(shape) -> set[tuple[int, int]]:
    around = {(i + a, j + c) for (i, j), h in shape["heights"].items() if h for a in (0, 1) for c in (0, 1)}
    return {n for n in around if n not in shape["gone"]}


def rearranged(b: dict[str, Any], spacing: layout.Spacing) -> dict[str, Any] | None:
    """The fields that set the columns and beams out again on the same rooms. None if something on the plan cannot move with them."""
    shape = building._shape(building._settle(b))
    lines = [[round(sum(gaps[:k]), 4) for k in range(len(gaps) + 1)] for gaps in (b["xs"], b["ys"])]
    tall = dict(shape["heights"])
    try:
        got = layout.arrange(*lines, tall, {tuple(o) for o in b.get("open") or []}, set(), spacing, b["zone"])
    except (ValueError, KeyError, IndexError):
        return None
    new = got.pop("lines")
    for k in ("columns", "beams", "pieces"):
        got.pop(k)
    if max(len(x) for x in new) - 1 > building.MAX_BAYS:
        return None
    balconies = []
    for d, i, j, s, out in b.get("balconies") or []:
        along, across = (0, 1) if d == "x" else (1, 0)
        a, z = lines[along][(i, j)[along]], lines[along][(i, j)[along] + 1]
        row = [k for k, v in enumerate(new[across]) if abs(v - lines[across][(i, j)[across]]) < 0.01]
        cols = [k for k, v in enumerate(new[along][:-1]) if v > a - 0.01 and new[along][k + 1] < z + 0.01]
        if not row or not cols or abs(new[along][cols[0]] - a) > 0.01 or abs(new[along][cols[-1] + 1] - z) > 0.01:
            return None
        balconies += [[d, k, row[0], s, out] if d == "x" else [d, row[0], k, s, out] for k in cols]
    out = {**got, "stairs": [], "lifts": [], "tanks": [], "balconies": balconies, "splits": [], "partitions": [], "sizes": {}, "tieSet": []}
    if b.get("partitions"):  # walls placed by hand are spread over the floor, by the floor with the most
        room = {s: sum(b["xs"][i] * b["ys"][j] for (i, j), h in tall.items() if h >= s) for s in range(1, b["floors"] + 1)}
        metres: dict[int, float] = {}
        for _, _, s, m in b["partitions"]:
            metres[s] = metres.get(s, 0.0) + m
        usual = building._number(b.get("inner"))
        spread = building.INNER.get(b.get("inner"), 0.0) if usual is None else usual
        out["inner"] = round(spread + max(m / room[s] for s, m in metres.items()), 3)
    if b.get("foot") not in (None, "auto"):
        out["foot"] = "auto"
    moved, lost = _rehouse(b, shape, lines, out, new)
    return None if lost else {**out, **moved}


def rehoused(b: dict[str, Any], to: dict[str, Any], shift=(0.0, 0.0)) -> dict[str, Any]:
    """The stairs and lifts of plan b on the plan with the fields "to", whose corner is at shift (m) on plan b. lost: how many fit nowhere."""
    line = lambda gaps, by: [round(by + sum(gaps[:k]), 4) for k in range(len(gaps) + 1)]  # noqa: E731
    moved, lost = _rehouse(b, building._shape(building._settle(b)), [line(b["xs"], 0), line(b["ys"], 0)], to, [line(to["xs"], shift[0]), line(to["ys"], shift[1])])
    return {"set": moved, "lost": lost}


def _rehouse(b, shape, lines, out, new) -> tuple[dict[str, Any], int]:
    """The stairs and lifts in the rooms between other column lines: each where it was, or else in the nearest room that
    it fits, turned if need be. And how many of them fit nowhere."""
    ends = ("top", "bottom", "left", "right")
    placed: dict[str, list] = {"stairs": [], "lifts": [], "tanks": []}
    groups: dict[tuple, list] = {}
    lost = 0
    for i, j, s, *how in b.get("stairs") or []:
        groups.setdefault(("stairs", i, j, *how), []).append(s)
    for i, j, *how in b.get("lifts") or []:
        groups[("lifts", i, j, *how)] = [1]

    def shape_with(field, rows):
        return building._shape(building._settle({**b, **out, **placed, field: placed[field] + rows}))

    empty = shape_with("stairs", [])
    for (field, i, j, *how), on in groups.items():
        room = shape["room"].get(((i, j), on[0]))
        one = room and shape["stairs"].get((room[0], on[0]))
        if not one or (one["kind"] == "lift") != (field == "lifts"):
            continue  # it was already left out
        end, side = (how[1], how[2]) if field == "stairs" else (how[0], how[1])
        x, y = _middle(lines, one)
        row = lambda cell, e, k: ([[*cell, s, how[0], e, k, *how[3:]] for s in on] if field == "stairs" else [[*cell, e, k, *how[2:]]])  # noqa: E731, B023
        far = lambda r: sum(max(new[k][r[0][k]] - v, v - new[k][r[1][k] + 1], 0) ** 2 for k, v in ((0, x), (1, y)))  # noqa: E731, B023
        rooms = sorted({r for (_, s), r in empty["room"].items() if s == on[0]}, key=lambda r: (far(r), r))
        turns = sorted(((e, k) for e in ends for k in (0, 1)), key=lambda t: (t[0] != end, ends.index(t[0]) // 2 != ends.index(end) // 2, t[1] != int(bool(side))))
        for r, (e, k) in ((r, t) for r in rooms[:REHOUSE] for t in turns):
            rows = row(r[0], e, k)
            stands = shape_with(field, rows)["stairs"]
            if all((stands.get((r[0], s)) or {}).get("kind") == one["kind"] for s in on) and len(stands) == sum(len(v) if f == "stairs" else 0 for f, v in placed.items()) + _lifted(placed, empty) + (
                    len(rows) if field == "stairs" else empty["heights"][r[0]]):
                placed[field] += rows
                break
        else:
            lost += 1
    # Tanks last, on the roofs that are still free.
    for i, j, *how in b.get("tanks") or []:
        one = next((t for t in shape["tanks"].values() if t["room"][0][0] <= i <= t["room"][1][0] and t["room"][0][1] <= j <= t["room"][1][1]), None)
        if not one:
            continue
        x, y = one["rect"][0] + one["rect"][2], one["rect"][1] + one["rect"][3]
        x, y = lines[0][0] + x / 2, lines[1][0] + y / 2
        far = lambda r: sum(max(new[k][r[0][k]] - v, v - new[k][r[1][k] + 1], 0) ** 2 for k, v in ((0, x), (1, y)))  # noqa: E731, B023
        for r in sorted({r for (cell, s), r in empty["room"].items() if s == empty["heights"][cell]}, key=lambda r: (far(r), r))[:REHOUSE]:
            row = [*r[0], *how]
            if len(shape_with("tanks", [row])["tanks"]) == len(placed["tanks"]) + 1:
                placed["tanks"].append(row)
                break
        else:
            lost += 1
    return placed, lost


def _lifted(placed, shape) -> int:
    """Storeys that the lifts placed so far go through."""
    return sum(shape["heights"][(i, j)] for i, j, *_ in placed["lifts"])


def _middle(lines, one) -> tuple[float, float]:
    """Where the middle of a stair or lift is on the plan, m."""
    (i, j), (p, q) = one["room"]
    x1, x2, y1, y2 = lines[0][i], lines[0][p + 1], lines[1][j], lines[1][q + 1]
    along, across = one["run"] / 2, one["start"] + one["zone"] / 2
    return {"top": (x1 + across, y1 + along), "bottom": (x1 + across, y2 - along), "left": (x1 + along, y1 + across), "right": (x2 - along, y1 + across)}[one["end"]]


_kept: OrderedDict[str, Any] = OrderedDict()  # finished designs and layouts of the last searches


def _remember(name: str, b: dict[str, Any], make) -> Any:
    key = name + json.dumps(b, sort_keys=True)
    if key not in _kept:
        _kept[key] = make()
        while len(_kept) > 60:
            _kept.popitem(last=False)
    _kept.move_to_end(key)
    return _kept[key]


class _Tries:
    """Full designs of the building with changes, and the best of them so far."""

    def __init__(self, b: dict[str, Any], seconds: float | None):
        self.b, self.clock = b, building_design.Clock(seconds)
        self.seen: set[str] = set()
        self.now: dict[str, Any] | None = None
        self.best: tuple[dict[str, Any], list[str]] | None = None

    def offer(self, then: dict[str, Any], steps: list[str]) -> None:
        """A change of the whole building that could be applied as it is."""
        if self.now and len(then["bad"]) < len(self.now["bad"]) and (not self.best or then["score"] < self.best[0]["score"]):
            self.best = (then, steps)

    def _design(self, b: dict[str, Any]) -> dict[str, Any]:
        d = building_design.design(b, clock=self.clock)
        if not d["done"]:
            raise building_design.OutOfTime
        return d

    def __call__(self, change: dict[str, Any]) -> dict[str, Any] | None:
        b = {**self.b, **change}
        if building.validate(b):
            return None
        d = _remember("design", b, lambda: self._design(b))
        self.seen.add(json.dumps(change, sort_keys=True))
        bad = [p for p in d["parts"] if p["state"] != "ok"]
        return {"set": change, "design": d, "bad": bad, "score": (len(bad), d["loads"]["cost"])}


def _name(p: dict[str, Any]) -> str:
    name = p["id"].split("/")[0]
    if p["id"].endswith("/b") and p["kind"] == "slab":
        return f"The floor beside the stair or lift in {name}"
    if p.get("shape"):
        return "The raft"
    if p["kind"] == "footing":
        return f"The footing of {name}"
    if p["kind"] in ("tie", "stair", "lift", "tank"):
        return f"{p['title']} {name}"
    return f"The extra beam in {name}" if p["id"].endswith("/s") else f"{KIND[p['kind']].capitalize()} {name}"


def _reason(p: dict[str, Any]) -> str:
    fails = [f for f in p["fails"] if f["required"] is not None and f["provided"] is not None]
    if not fails:
        return p["reason"]
    f = fails[0]
    more = f" and {len(p['fails']) - 1} more" if len(p["fails"]) > 1 else ""
    return f"{f['name']}: {f['provided']:.4g} {f['unit']}, the limit is {f['required']:.4g}{more}."


def _change(now, then) -> str:
    """What a change does to the whole building, in one line."""
    a, z = now["design"]["loads"], then["design"]["loads"]
    out = [f"{len(a['columns'])} → {len(z['columns'])} columns"] if len(a["columns"]) != len(z["columns"]) else []
    if a["slab"] != z["slab"]:
        out.append(f"slabs {a['slab']} → {z['slab']} mm")
    more = z["cost"] / a["cost"] - 1
    out.append(f"rough cost {'+' if more >= 0 else '−'}{100 * abs(more):.0f}%")
    return ", ".join(out)


def _option(title, why, now, then) -> dict[str, Any]:
    return {"title": title, "why": why, "set": then["set"], "left": len(then["bad"]), "change": _change(now, then), "cost": then["design"]["loads"]["cost"]}


def _layouts(b, tries, now, base: dict[str, Any], steps: list[str]) -> list[dict[str, Any]]:
    """Other layouts that leave fewer problems, the best first."""
    out = []
    start = {**b, **base}
    for idea in _remember("ideas", start, lambda: building.ideas(start)):
        if "splits" in idea["set"]:
            if then := tries({**base, **idea["set"]}):
                tries.offer(then, [*steps, idea["title"]])
                out.append((then, idea["title"], idea["why"]))
    for spacing, (title, how) in SPACING.items():
        change = _remember(spacing, start, lambda: rearranged(start, spacing))  # noqa: B023
        if change and (then := tries({**base, **change})):
            tries.offer(then, [*steps, title])
            out.append((then, title, f"The rooms stay as they are. Columns stand at the corners and {how}. Very short beams and columns close together are what often cannot pass. "
                                     "Sizes, extra beams and inner walls you placed by hand are worked out again."))
    good = sorted((x for x in out if len(x[0]["bad"]) < len(now["bad"])), key=lambda x: x[0]["score"])
    return [_option(title, why, now, then) for then, title, why in good]


def fixes(b: dict[str, Any], seconds: float | None = None) -> dict[str, Any]:
    tries = _Tries(b, seconds)
    try:
        return {"done": True, **_find(b, tries)}
    except building_design.OutOfTime:
        return {"done": False, "tried": max(len(tries.seen) - 1, 0), "before": len(tries.now["bad"]) if tries.now else None,
                "plan": _plan(tries.now, *tries.best) if tries.best else None}


def _plan(now, then, steps: list[str]) -> dict[str, Any]:
    return {"set": then["set"], "steps": steps, "left": len(then["bad"]), "change": _change(now, then), "still": [_name(p) for p in then["bad"][:8]]}


def _find(b: dict[str, Any], tries: _Tries) -> dict[str, Any]:
    now = tries({})
    if not now or not now["bad"]:
        return {"before": 0, "issues": [], "plan": None}
    tries.now = now
    sizes = b.get("sizes") or {}
    key = lambda p: "slab" if p["kind"] == "slab" else p["id"]  # noqa: E731
    issues: list[dict[str, Any]] = []
    steps: list[str] = []
    change: dict[str, Any] = {}
    mine = {}
    for p in now["bad"]:
        if p["mine"]:
            mine.setdefault(key(p), p)
    # 1. Sizes chosen by hand
    if mine:
        change["sizes"] = {k: v for k, v in sizes.items() if k not in mine}
        steps.append(f"Automatic size for {', '.join('the slabs' if k == 'slab' else k.replace('/s', ' (extra beam)').replace('/t', ' (in the ground)') for k in mine)}")
        for k, p in list(mine.items())[:MOST]:
            then = tries({"sizes": {n: v for n, v in sizes.items() if n != k}})
            new = next((x for x in then["design"]["parts"] if x["id"] == p["id"] and x["kind"] == p["kind"]), None)
            options = []
            if new and new["state"] == "ok":
                options.append({**_option(f"Use {new['size']} instead of {p['size']}", "The smallest usual size that passes every check with the load it carries.", now, then)})
            issues.append({"title": f"{'All slabs' if k == 'slab' else _name(p)}: the size you chose does not pass", "why": _reason(p), "part": {"kind": p["kind"], "id": p["id"]}, "options": options})
    # 2. Footings that touch
    clashes = now["design"]["loads"]["clashes"]
    if clashes and (b.get("foot") or "auto") != "auto":
        options = []
        for foot, title in (("auto", "Join the ones that touch"), ("raft", "One slab under the whole building (raft)")):
            then = tries({"foot": foot})
            slab = then["design"]["loads"]["raft"] in ("asked", "needed")
            if foot == "raft" and not slab:
                continue
            if len(then["design"]["loads"]["clashes"]) < len(clashes):
                joined = [p["id"].split("/")[0] for p in then["design"]["parts"] if len(p.get("columns") or []) > 1]
                options.append(_option("One slab under the whole building (raft)", "It spreads the load over all the ground there is, and evens out weak spots. It takes more concrete, but only one simple pit and no footings that touch.", now, then) if slab else
                               _option(title, f"One shared footing under each of: {', '.join(joined)}. It is designed for the loads of all its columns together, with bars at the top and the bottom.", now, then))
        options.sort(key=lambda o: (o["left"], o["cost"]))
        c = clashes[0]
        issues.append({"title": f"{len(clashes)} pair{'s' if len(clashes) > 1 else ''} of footings touch", "part": {"kind": "footing", "id": f"{c['a']}/f"}, "options": [
            o for k, o in enumerate(options) if (o["why"], o["left"]) not in [(x["why"], x["left"]) for x in options[:k]]],
                       "why": f"The footings of {c['a']} and {c['b']} {'overlap by ' + str(-c['gap']) if c['gap'] < 0 else 'are only ' + str(c['gap'])} mm{'' if c['gap'] < 0 else ' apart'}. Each would pass on its own, but they cannot both be built."})
        change["foot"] = "auto"
        steps.append("Shared footings where single ones touch, or one slab under everything if they still do")
    # 3. Footings in the way of a lift pit, once the footings are joined. Deeper ones can grow, so look again.
    then = tries(change) if change else now
    pits = [p for p in then["bad"] if p.get("needs")]
    if pits:
        deep, deeper = max(p["needs"] for p in pits), None
        for _ in range(3):
            deeper = tries({**change, "footDepth": deep})
            more = [p["needs"] for p in deeper["bad"] if p.get("needs")] if deeper else []
            if not more:
                break
            deep = max(more)
        issue = {"title": "The lift pit and the footings are in the same place", "why": pits[0]["reason"], "part": {"kind": "lift", "id": pits[0]["id"]}, "options": []}
        if deeper and len(deeper["bad"]) < len(then["bad"]):
            change["footDepth"] = deep
            steps.append(f"Footings {deep:g} m deep, under the lift pit")
            issue["options"] = [_option(steps[-1] if len(steps) == 1 else "; ".join(steps), "The footings then lie under the pit. It costs more digging and longer columns in the ground.", now, deeper)]
            then = deeper
        else:
            issue["why"] += f" Footings {deep:g} m deep would lie under it, but then more parts would not pass on this soil. Move the lift to a room with lighter columns around it, or ask an engineer."
        issues.append(issue)
    # 4. What no size can put right
    stuck = [p for p in then["bad"] if not p.get("needs")]  # other columns do not move a lift pit out of the way
    plan = then
    tries.offer(then, list(steps))
    if stuck:
        options = _layouts(b, tries, then, change, steps)
        # A footing that waits for its column is not a problem of its own.
        first = [p for p in stuck if not p["reason"].startswith("Column ")] or stuck
        soil = [p for p in first if p["kind"] == "footing"]
        for group in ([p for p in first if p["kind"] != "footing"], soil):
            if not group:
                continue
            kind = group[0]["kind"]
            touch = group is soil and then["design"]["loads"]["clashes"]
            p = group[0]
            title = (f"{len(group)} footings still touch or do not pass" if touch and len(group) > 1 else
                     f"{_name(p)} has no usual size that passes" if len(group) == 1 else f"{len(group)} {'footings' if group is soil else 'parts'} have no usual size that passes")
            why = ", ".join(_name(x).replace("The footing", "the footing").replace("The extra", "the extra") if n else _name(x) for n, x in enumerate(group[:4])) + (" and more" if len(group) > 4 else "") + ". " + _reason(p)
            if touch and not (options and not options[0]["left"]):
                why += " The soil is too weak for footings under single columns or rows. A raft, one slab under all of it, does not pass here either. The building needs better soil, fewer floors or piles. The app does not design piles, so ask a soil engineer."
            issues.append({"title": title, "why": why, "part": {"kind": kind, "id": p["id"]}, "options": options})
        if options:
            plan = tries(options[0]["set"])
            steps.append(options[0]["title"])
    good = plan is not now and len(plan["bad"]) < len(now["bad"])
    return {"before": len(now["bad"]), "issues": issues,
            "plan": _plan(now, plan, steps) if good else None}
