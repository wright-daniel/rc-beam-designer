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
"""

from __future__ import annotations

import time
from typing import Any

import building
import building_design
import layout

SPACING = {"usual": ("Set the columns out again, balanced", "following the rooms, about 4 m apart"),
           "fewer": ("Set out fewer columns, with larger beams", "about 5.5 m apart"),
           "closer": ("Set out more columns, with shorter beams", "about 3 m apart")}
KIND = {"slab": "slab", "balcony": "balcony", "beam": "beam", "column": "column", "footing": "footing", "tie": "beam in the ground", "stair": "stair", "lift": "lift"}
MOST = 12  # problems listed one by one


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
    stairs = []
    for i, j, s, *how in b.get("stairs") or []:
        # Any cell of the same room finds it again.
        x, y = (lines[k][(i, j)[k]] + 0.05 for k in (0, 1))
        cell = [max(n for n, v in enumerate(new[k][:-1]) if v <= at) for k, at in ((0, x), (1, y))]
        stairs.append([*cell, s, *how])
    lifts = []
    for i, j, *how in b.get("lifts") or []:
        x, y = (lines[k][(i, j)[k]] + 0.05 for k in (0, 1))
        lifts.append([max(n for n, v in enumerate(new[k][:-1]) if v <= at) for k, at in ((0, x), (1, y))] + how)
    out = {**got, "stairs": stairs, "lifts": lifts, "balconies": balconies, "splits": [], "partitions": [], "sizes": {}, "tieSet": []}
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
    return out


class _Tries:
    """Full designs of the building with changes, remembered for this call."""

    def __init__(self, b: dict[str, Any], seconds: float | None):
        self.b, self.clock = b, building_design.Clock(seconds)

    def __call__(self, change: dict[str, Any]) -> dict[str, Any] | None:
        b = {**self.b, **change}
        if building.validate(b):
            return None
        left = None
        if self.clock.seconds is not None:
            self.clock.start = self.clock.start or time.monotonic()
            left = self.clock.seconds - (time.monotonic() - self.clock.start)
            if left <= 0:
                raise building_design.OutOfTime
        d = building_design.design(b, left)
        if not d["done"]:
            raise building_design.OutOfTime
        bad = [p for p in d["parts"] if p["state"] != "ok"]
        return {"set": change, "design": d, "bad": bad, "score": (len(bad), d["loads"]["cost"])}


def _name(p: dict[str, Any]) -> str:
    name = p["id"].split("/")[0]
    if p["id"].endswith("/b") and p["kind"] == "slab":
        return f"The floor beside the stair or lift in {name}"
    if p["kind"] == "footing":
        return f"The footing of {name}"
    if p["kind"] in ("tie", "stair", "lift"):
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


def _layouts(b, tries, now, base: dict[str, Any]) -> list[dict[str, Any]]:
    """Other layouts that leave fewer problems, the best first."""
    out = []
    for idea in building.ideas({**b, **base}):
        if "splits" in idea["set"]:
            if then := tries({**base, **idea["set"]}):
                out.append((then, idea["title"], idea["why"]))
    for spacing, (title, how) in SPACING.items():
        change = rearranged({**b, **base}, spacing)
        if change and (then := tries({**base, **change})):
            out.append((then, title, f"The rooms stay as they are. Columns stand at the corners and {how}. Very short beams and columns close together are what often cannot pass. "
                                     "Sizes, extra beams and inner walls you placed by hand are worked out again."))
    good = sorted((x for x in out if len(x[0]["bad"]) < len(now["bad"])), key=lambda x: x[0]["score"])
    return [_option(title, why, now, then) for then, title, why in good]


def fixes(b: dict[str, Any], seconds: float | None = None) -> dict[str, Any]:
    tries = _Tries(b, seconds)
    try:
        return {"done": True, **_find(b, tries)}
    except building_design.OutOfTime:
        return {"done": False}


def _find(b: dict[str, Any], tries: _Tries) -> dict[str, Any]:
    now = tries({})
    if not now or not now["bad"]:
        return {"before": 0, "issues": [], "plan": None}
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
        for foot, title in (("auto", "Join the ones that touch"), ("x", "Join across the plan only"), ("y", "Join down the plan only")):
            then = tries({"foot": foot})
            if len(then["design"]["loads"]["clashes"]) < len(clashes):
                joined = [p["id"].split("/")[0] for p in then["design"]["parts"] if len(p.get("columns") or []) > 1]
                options.append(_option(title, f"One shared footing under each of: {', '.join(joined)}. It is designed for the loads of all its columns together, with bars at the top and the bottom.", now, then))
        options.sort(key=lambda o: (o["left"], o["cost"]))
        c = clashes[0]
        issues.append({"title": f"{len(clashes)} pair{'s' if len(clashes) > 1 else ''} of footings touch", "part": {"kind": "footing", "id": f"{c['a']}/f"}, "options": [
            o for k, o in enumerate(options) if (o["why"], o["left"]) not in [(x["why"], x["left"]) for x in options[:k]]],
                       "why": f"The footings of {c['a']} and {c['b']} {'overlap by ' + str(-c['gap']) if c['gap'] < 0 else 'are only ' + str(c['gap'])} mm{'' if c['gap'] < 0 else ' apart'}. Each would pass on its own, but they cannot both be built."})
        change["foot"] = "auto"
        steps.append("Shared footings where single ones touch")
    # 3. Footings in the way of a lift pit. Deeper ones can grow, so look twice.
    pits = [p for p in now["bad"] if p.get("needs")]
    if pits:
        deep, then = max(p["needs"] for p in pits), None
        for _ in range(3):
            then = tries({"footDepth": deep})
            more = [p["needs"] for p in then["bad"] if p.get("needs")] if then else []
            if not more:
                break
            deep = max(more)
        if then:
            issues.append({"title": "The lift pit and the footings are in the same place", "why": pits[0]["reason"], "part": {"kind": "lift", "id": pits[0]["id"]},
                           "options": [_option(f"Put the footings {deep:g} m deep", "They then lie under the pit. It costs more digging and longer columns in the ground.", now, then)]})
            change["footDepth"] = deep
            steps.append(f"Footings {deep:g} m deep, under the lift pit")
    # 4. What no size can put right
    then = tries(change) if change else now
    stuck = then["bad"]
    plan = then
    if stuck:
        options = _layouts(b, tries, then, change)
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
                why += " The soil is too weak for footings under single columns or rows. This building needs a raft, one slab under all of it, or piles. The app does not design those, so ask an engineer."
            issues.append({"title": title, "why": why, "part": {"kind": kind, "id": p["id"]}, "options": options})
        if options:
            plan = tries(options[0]["set"])
            steps.append(options[0]["title"])
    good = plan is not now and len(plan["bad"]) < len(now["bad"])
    return {"before": len(now["bad"]), "issues": issues,
            "plan": {"set": plan["set"], "steps": steps, "left": len(plan["bad"]), "change": _change(now, plan),
                     "still": [_name(p) for p in plan["bad"][:8]]} if good else None}
