"""
fixes.py

What is wrong with a building, and changes that put it right. Every option
has been tried: the whole building is analysed and designed again with it,
and it is only offered if fewer parts need attention afterwards.

1. The plain answer to each problem: the automatic size for a part sized by
   hand, one shared footing where footings touch, deeper footings under a pit.
   Then beams too short for any size, between two columns close together: the
   columns set back with the floor going on past them, or one of the two left out.
2. For what is left, one change to the whole building: stronger concrete,
   walls of light blocks, a raft, or piles.
3. Two of those together.
4. Another layout: an extra beam across the widest rooms, or the columns set
   out again from the outline (layout.py), also with a change of step 2.
Later steps are left out once two changes are known that make every part pass.

fixes() returns the problems one by one with their options, and "plans": up to
three changes of the whole building, the best first. The best leaves the
fewest problems. Between equals, one that keeps the materials wins, then the
lowest cost. A problem without options has an "outcome" that says why:
"limit" (no size within the limits), "missing" (something is only assumed),
"judgement" (an engineer has to decide) or "unsupported" (it needs something
that is not designed here).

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
import piles
import stand

SPACING = {"usual": ("Set the columns out again, balanced", "following the rooms, about 4 m apart"),
           "fewer": ("Set out fewer columns, with larger beams", "about 5.5 m apart"),
           "closer": ("Set out more columns, with shorter beams", "about 3 m apart")}
KIND = {"slab": "slab", "balcony": "balcony", "beam": "beam", "column": "column", "footing": "footing", "tie": "beam in the ground", "stair": "stair", "lift": "lift", "tank": "water tank"}
ROWS = 6  # parts listed with their size before and after
GRADES = (20, 25, 30, 35, 40)
MOST = 12  # problems listed one by one
PLANS = 3  # changes of the whole building offered side by side
ENOUGH = 2  # changes that make everything pass, after which the search ends
APART = 2.0  # m; far enough apart for a beam between two columns that passes
CLOSE = 1.5  # m; columns this close leave a beam too short for any usual size in an earthquake zone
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
        # Lines where a balcony starts or ends stay, so that it can come along.
        ends: tuple[set[float], set[float]] = (set(), set())
        for d, i, j, *_ in [*(b.get("balconies") or []), *(b.get("bumps") or [])]:
            along, k = (0, i) if d == "x" else (1, j)
            ends[along].update(lines[along][k:k + 2])
        stay = set()
        for one in shape["slants"].values():
            for col in (one["from"], one["to"], one["square"]):
                ends[0].add(lines[0][col[0]])
                ends[1].add(lines[1][col[1]])
            stay |= {(lines[0][col[0]], lines[1][col[1]]) for col in (one["from"], one["to"])}
        got = layout.arrange(*lines, tall, {tuple(o) for o in b.get("open") or []}, set(), spacing, b["zone"], ends, stay)
    except (ValueError, KeyError, IndexError):
        return None
    new = got.pop("lines")
    for k in ("columns", "beams", "pieces"):
        got.pop(k)
    if max(len(x) for x in new) - 1 > building.MAX_BAYS:
        return None
    hung: dict[str, list] = {"balconies": [], "bumps": []}
    for field, (d, i, j, s, out) in [(f, row) for f in hung for row in b.get(f) or []]:
        along, across = (0, 1) if d == "x" else (1, 0)
        a, z = lines[along][(i, j)[along]], lines[along][(i, j)[along] + 1]
        row = [k for k, v in enumerate(new[across]) if abs(v - lines[across][(i, j)[across]]) < 0.01]
        cols = [k for k, v in enumerate(new[along][:-1]) if v > a - 0.01 and new[along][k + 1] < z + 0.01]
        if not row or not cols or abs(new[along][cols[0]] - a) > 0.01 or abs(new[along][cols[-1] + 1] - z) > 0.01:
            return None
        hung[field] += [[d, k, row[0], s, out] if d == "x" else [d, row[0], k, s, out] for k in cols]
    tilted = []
    try:
        for one in shape["slants"].values():
            corner, i, j, p, q = one["cells"]
            (left, right), (up, down) = ((new[n].index(lines[n][a]), new[n].index(lines[n][z + 1]) - 1) for n, a, z in ((0, i, p), (1, j, q)))
            tilted += [[corner, left, up, right, down, s] for s in one["walls"]]
    except ValueError:
        return None
    if len(building._shape(building._settle({**b, **got, **hung, "slants": tilted, "stairs": [], "lifts": [], "tanks": [], "splits": []}))["slants"]) < len(shape["slants"]):
        return None
    out = {**got, "slants": tilted, "stairs": [], "lifts": [], "tanks": [], **hung, "splits": [], "partitions": [], "sizes": {}, "tieSet": []}
    if b.get("partitions"):  # walls placed by hand are spread over the floor, by the floor with the most
        room = {s: sum(b["xs"][i] * b["ys"][j] for (i, j), h in tall.items() if h >= s) for s in range(1, b["floors"] + 1)}
        metres: dict[int, float] = {}
        for _, _, s, m in b["partitions"]:
            metres[s] = metres.get(s, 0.0) + m
        usual = building._number(b.get("inner"))
        spread = building.INNER.get(b.get("inner"), 0.0) if usual is None else usual
        out["inner"] = round(spread + max(m / room[s] for s, m in metres.items()), 3)
    if b.get("foot") not in (None, "auto", "pile", "aim"):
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
        rest = how[3:] if field == "stairs" else how[2:]
        full = len(rest) > (2 if field == "stairs" else 3)  # the last value is the place along the wall
        # Where it was asked for, or against a side wall.
        more = lambda e, k: rest if not full or (e, int(bool(k))) == (end, int(bool(side))) else [*rest[:-1], None]  # noqa: E731, B023
        row = lambda cell, e, k: ([[*cell, s, how[0], e, k, *more(e, k)] for s in on] if field == "stairs" else [[*cell, e, k, *more(e, k)]])  # noqa: E731, B023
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
        self.offers: list[dict[str, Any]] = []

    def offer(self, then: dict[str, Any], steps: list[str], whys: list[str] | None = None) -> None:
        """A change of the whole building that could be applied as it is."""
        if self.now and then["score"][0] < self.now["score"][0] and all(then["set"] != p["then"]["set"] for p in self.offers):
            self.offers.append({"then": then, "steps": steps, "whys": whys or []})
            self.offers.sort(key=lambda p: p["then"]["score"])

    def enough(self) -> bool:
        return sum(not p["then"]["bad"] and not p["then"]["estimate"] for p in self.offers) >= ENOUGH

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
        return {"set": change, "b": b, "design": d, "bad": [p for p in bad if not p.get("estimate")], "estimate": next((p["reason"] for p in bad if p.get("estimate")), None),
                "score": (sum(_worth(p, d) for p in bad if not p.get("estimate")), b.get("foot") == "aim", b.get("foot") == "pile", "walls" in change, d["loads"]["cost"])}


def _worth(p: dict[str, Any], d: dict[str, Any]) -> int:
    """A raft that fails counts for every column on it, or it would look better than two footings that fail."""
    return len(d["loads"]["columns"]) if p.get("shape") else 1


def _name(p: dict[str, Any]) -> str:
    name = p["id"].split("/")[0]
    if p["id"].endswith("/b") and p["kind"] == "slab":
        return f"The floor beside the stair or lift in {name}"
    if p.get("shape"):
        return "The raft"
    if p["kind"] == "footing":
        return f"The footing of {name}"
    if p["kind"] in ("tie", "stair", "lift", "core", "tank"):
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


def _rows(now, then) -> list[list[str]]:
    """[what, before, after] for the sizes that change."""
    a, z = now["design"], then["design"]
    out = []
    count = [len(d["loads"]["columns"]) for d in (a, z)]
    same = [[c["id"] for c in d["loads"]["columns"]] for d in (a, z)]
    if count[0] != count[1]:
        out.append(["Columns", *map(str, count)])
    if a["loads"]["slab"] != z["loads"]["slab"]:
        out.append(["Slabs", f"{a['loads']['slab']} mm", f"{z['loads']['slab']} mm"])
    if same[0] == same[1]:
        sizes = {(p["kind"], p["id"]): p["size"] for p in a["parts"]}
        failed = {(p["kind"], p["id"]) for p in now["bad"]}
        moved = [p for p in z["parts"] if p["kind"] != "slab" and sizes.get((p["kind"], p["id"]), p["size"]) != p["size"]]
        moved.sort(key=lambda p: (p["kind"], p["id"]) not in failed)
        out += [[_name(p), sizes[p["kind"], p["id"]], p["size"]] for p in moved[:ROWS]]
        if len(moved) > ROWS:
            out.append([f"{len(moved) - ROWS} more parts", "", "resized to suit"])
    total = lambda d, f: sum(f(k) for k in d["loads"]["quantities"]["kinds"])  # noqa: E731
    for name, unit, f in (("Concrete", "m³", lambda k: k["concrete"]), ("Steel", "kg", lambda k: sum(s["kg"] for s in k["steel"]))):
        out.append([name, f"{total(a, f):,.0f} {unit}", f"{total(z, f):,.0f} {unit}"])
    return out


def _open(then) -> list[str]:
    """What this change does not settle."""
    b, r = then["b"], then["design"]["loads"]
    out = []
    if r["ground"]["source"] == "assumed":
        out.append(f"The soil strength of {r['ground']['sbc']:g} kN/m² is only assumed." + (" A soil test costs little beside the piles, and may show that they are not needed." if r.get("piles") else ""))
    if r["ground"]["source"] == "layers":
        out.append(f"The soil strength of {r['ground']['sbc']:g} kN/m² is estimated from the soil layers. A soil engineer must confirm it.")
    if "walls" in then["set"]:
        out.append("The walls must really be built of light blocks. The price of the blocks is not counted here.")
    if "fck" in then["set"]:
        out.append(f"All concrete must then be M{b['fck']:g}, mixed and tested as such.")
    elif r["ground"]["source"] == "own" and any(p["kind"] == "footing" for p in then["design"]["parts"]):
        out.append(f"The soil strength of {r['ground']['sbc']:g} kN/m² that you typed needs a soil report behind it.")
    if r["raft"]:
        out.append("A structural engineer must check the slab under the building, and a soil engineer how much the building will settle.")
    if (one := r.get("piles")) and one.get("aim"):
        out.append(f"A soil engineer has to find firmer ground deeper down and set the length of the piles. A test on one pile must show that it safely carries {one['aim']:g} kN. As the soil is known now, one would carry about {one['known']:g} kN.")
    elif one:
        out.append("The soil has to be bored to well below the piles, and one pile test-loaded, before the rest are made." + ("" if one["given"] else " Until then the load on a pile is an estimate from the soil near the surface."))
    out.append("A structural engineer must check the whole design before anyone builds from it.")
    return out


def _option(title, why, now, then) -> dict[str, Any]:
    a, z = now["design"]["loads"]["cost"], then["design"]["loads"]["cost"]
    return {"title": title, "why": why, "set": then["set"], "left": len(then["bad"]), "change": _change(now, then), "cost": z, "more": z - a, "rows": _rows(now, then), "open": _open(then), "estimate": then["estimate"]}


def _whole(b, now, base: dict[str, Any], stuck: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str, str]]:
    """Single changes of the whole building that can help what is stuck: (change, title, why)."""
    out = []
    ground = [p for p in stuck if p["kind"] == "footing"]
    grade = b.get("fck") or building.FCK
    if any(f["name"] not in ("Soil pressure", "Soil") for p in stuck for f in p["fails"]):
        out += [({"fck": g}, f"Use M{g} concrete instead of M{grade:g}", "Stronger concrete carries more squeeze and shear in the same size, so sections that were full have room again.")
                for g in [g for g in GRADES if g > grade][:2]]
    if b.get("walls") == "brick":
        out.append(({"walls": "block", "wallOut": None, "wallIn": None}, "Build the walls of light blocks instead of brick",
                    "Brick walls are a large part of the weight. Light blocks weigh less than half as much, so every beam, column and footing carries less."))
    if any(f["name"] == stand.NAME for p in ground for f in p["fails"]) and b.get("ties") != "all":
        out.insert(0, ({"ties": "all"}, "Put beams in the ground between all columns", "They tie the footings together, so one that could slide is held by those beside it."))
    lifts = b.get("lifts") or []
    walls = lambda kind: {"lifts": [[*o[:5], kind, *o[6:]] for o in lifts]}  # noqa: E731
    hard = [o for o in lifts if len(o) > 5 and o[5] == "concrete"]
    if hard and (ground or any(p["kind"] == "core" for p in stuck)):
        out.append((walls("brick"), "Use brick walls round the lift", "The concrete walls draw a large part of the earthquake to one place, and need a raft to stand on. With brick walls the frames carry it all, spread over every column."))
    elif lifts and not hard and any(p["kind"] in ("column", "beam") for p in stuck):
        out.append((walls("concrete"), "Build concrete walls round the lift", "They are very stiff, so they take a large part of the earthquake and the wind off the columns and beams. They need one slab under the whole building (raft)."))
    if ground and now["design"]["loads"]["raft"] not in ("asked", "needed", "walls", "piles") and {**b, **base}.get("foot") != "raft":
        out.append(({"foot": "raft"}, "Put one slab under the whole building (raft)", "It spreads the weight over all the ground there is, and evens out weak spots."))
    if ground and {**b, **base}.get("foot") not in ("pile", "aim") and b.get("soilKind") != "rock" and not hard:
        change = {"foot": "pile"} if grade >= piles.LEAST else {"foot": "pile", "fck": piles.LEAST}
        out.append((change, "Stand the building on piles" + ("" if grade >= piles.LEAST else f", with M{piles.LEAST} concrete"),
                    "Long concrete posts are bored deep into the ground under every column. They hold by the grip of the soil along their whole length, so weak soil near the surface matters much less."))
    return out


def _lower(b) -> dict[str, Any]:
    """The building with one floor less."""
    n = b["floors"] - 1
    return {"floors": n, "off": [o for o in b.get("off") or [] if o[2] < n], "stairs": [x for x in b.get("stairs") or [] if x[2] < n]}


def _too_short(d: dict[str, Any], stuck: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The beams among the stuck parts that stand between two columns too close together."""
    r = d["loads"]
    at = {("beam", m["id"]): m for m in r["beams"]} | {("tie", t["id"]): t for t in r["ties"]}
    found = (at.get((p["kind"], p["id"])) for p in stuck if p["kind"] in ("beam", "tie"))
    return [m for m in found if m and m.get("from") and not m.get("slant") and m["span"] <= CLOSE]


def _gap(m: dict[str, Any]) -> tuple[str, int]:
    """The way a short beam runs, and the number of the narrow gap on the grid that it crosses."""
    return ("x", m["from"][0]) if m["from"][1] == m["to"][1] else ("y", m["from"][1])


def _placed(b: dict[str, Any]) -> tuple[int, int, int]:
    """How many storeys of stairs and lifts, and how many tanks, find their place."""
    shape = building._shape(building._settle(b))
    lifts = sum(one["kind"] == "lift" for one in shape["stairs"].values())
    return len(shape["stairs"]) - lifts, lifts, len(shape["tanks"])


def _tanks_kept(b: dict[str, Any]) -> dict[str, Any]:
    """The tanks, each on another room's roof where a lift or stair now takes its own."""
    tanks = b.get("tanks") or []
    if _placed(b)[2] >= len(tanks):
        return {}
    kept: list[list] = []
    for row in tanks:
        cells = sorted(building._heights(b), key=lambda c: abs(c[0] - row[0]) + abs(c[1] - row[1]))
        kept.append(next((new for c in cells if _placed({**b, "tanks": [*kept, new := [*c, *row[2:]]]})[2] > len(kept)), row))
    return {"tanks": kept}


def _set_back(b: dict[str, Any], d: str, n: int, shape, past: bool) -> dict[str, Any] | None:
    """
    No columns on the outer side of the narrow gap n (a column of cells for d "x", a row for "y"). The rooms end
    at the line behind it, or go on past it as before where past is set. None where the gap lies inside the building.
    """
    size = b["xs" if d == "x" else "ys"][n]
    cell = lambda a, k: (a, k) if d == "x" else (k, a)  # noqa: E731
    tall = lambda a, k: shape["heights"].get(cell(a, k), 0)  # noqa: E731
    rows = [k for k in range(len(b["ys" if d == "x" else "xs"])) if tall(n, k)]
    way = "y" if d == "x" else "x"
    off, hung, line = list(b.get("off") or []), [], []
    for k in rows:
        # The building goes on behind the gap on one side only.
        inner = [a for a in (n - 1, n + 1) if tall(a, k) >= tall(n, k)]
        if len(inner) != 1 or tall(2 * n - inner[0], k):
            return None
        at = n + 1 if inner[0] > n else n  # the grid line behind the gap
        line.append((at, k))
        i, j = cell(at, k)
        off = [o for o in off if tuple(o[:2]) != cell(n, k)] + [list(cell(n, k))]
        hung += [[way, i, j, s, size] for s in range(1, tall(n, k) + 1)] if past else []
    ends = {cell(at, k + e) for at, k in line for e in (0, 1)}
    outer = {cell(n if at == n + 1 else n + 1, k + e) for at, k in line for e in (0, 1)}
    beams = {(way, *cell(at, k)) for at, k in line}
    crossing = {(d, *cell(n, k + e)) for _, k in line for e in (0, 1)} | {(way, *cell(n if at == n + 1 else n + 1, k)) for at, k in line}
    if any(tuple(o[:3]) in crossing | beams for f in ("balconies", "bumps") for o in b.get(f) or []):
        return None  # something hangs there already
    if any(tuple(o[:2]) in {cell(n, k) for _, k in line} for f in ("splits", "stairs", "lifts", "tanks") for o in b.get(f) or []):
        return None
    return {"off": off, "bumps": [*(b.get("bumps") or []), *hung],
            "goneColumns": [o for o in b.get("goneColumns") or [] if tuple(o[:2]) not in ends | outer],
            "goneBeams": [o for o in b.get("goneBeams") or [] if tuple(o[:3]) not in beams | crossing],
            "tieSet": [o for o in b.get("tieSet") or [] if tuple(o[:3]) not in beams | crossing],
            "partitions": [o for o in b.get("partitions") or [] if tuple(o[:2]) not in {cell(n, k) for _, k in line}]}


def _leave_out(b: dict[str, Any], short: list[dict[str, Any]], side: int) -> tuple[dict[str, Any], list[str]] | None:
    """One column of each close pair left out, the first (side 0) or the second, or the other where that one has to stay."""
    gone, names = list(b.get("goneColumns") or []), []
    for m in short:
        pair = [tuple(m["from"]), tuple(m["to"])]
        if any(tuple(o[:2]) in pair and o[2] == 1 for o in gone):
            continue
        shape = building._shape(building._settle({**b, "goneColumns": gone}))
        free = [c for c in (pair[side], pair[1 - side]) if building._column_reason(b, shape, *c, 1)[0] is None]
        if not free:
            return None
        gone = [o for o in gone if tuple(o[:2]) != free[0]] + [[*free[0], 1]]
        names.append(building.node(*free[0]))
    return ({"goneColumns": gone}, names) if names else None


def _put_back(b: dict[str, Any], short: list[dict[str, Any]], side: int) -> tuple[dict[str, Any], list[str]] | None:
    """As _leave_out, with the columns left out nearby standing again, for the longer beam to rest on."""
    near = {(c[0] + i, c[1] + j) for m in short for c in (tuple(m["from"]), tuple(m["to"])) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    pairs = {tuple(m[k]) for m in short for k in ("from", "to")}
    gone = b.get("goneColumns") or []
    kept = [o for o in gone if tuple(o[:2]) not in near - pairs]
    return _leave_out({**b, "goneColumns": kept}, short, side) if len(kept) < len(gone) else None


def _other(b, d: str, n: int, at: int) -> int | None:
    """The gap on the other side of line `at`, which bounds the narrow gap n."""
    o = n + 1 if at == n + 1 else n - 1
    return o if 0 <= o < len(b["xs" if d == "x" else "ys"]) else None


def _cut(b, d: str, place) -> list | None:
    """The splits whose place across d moves with the grid: place(gap, m from its start) gives the new gap and share."""
    out = []
    for i, j, s, way, share in b.get("splits") or []:
        k = i if d == "x" else j
        to, part = place(k, share * b["xs" if d == "x" else "ys"][k]) if way != d else (place(k, 0.0)[0], share)
        if not building.SPLIT[0] <= part <= building.SPLIT[1]:
            return None
        out.append([*((to, j) if d == "x" else (i, to)), s, way, round(part, 4)])
    return out


def _shift(b: dict[str, Any], d: str, n: int, at: int, shape) -> dict[str, Any] | None:
    """Line `at` moved away from the narrow gap n until the columns stand APART. Every wall stays: the floor goes on past the beam to it."""
    gaps, o = "xs" if d == "x" else "ys", _other(b, d, n, at)
    by = round(APART - b[gaps][n], 3)
    if o is None or by < building.BUMP[0] or b[gaps][o] - by <= CLOSE or shape["slants"]:
        return None
    cell = lambda a, k: (a, k) if d == "x" else (k, a)  # noqa: E731
    way = "y" if d == "x" else "x"
    size = [*b[gaps]]
    size[n], size[o] = round(size[n] + by, 4), round(size[o] - by, 4)
    hung = {f: [list(r) for r in b.get(f) or []] for f in ("bumps", "balconies")}
    for k in range(len(b["ys" if d == "x" else "xs"])):
        here, there = shape["heights"].get(cell(n, k), 0), shape["heights"].get(cell(o, k), 0)
        if here > there:
            return None  # the room at the narrow gap ends at this line, and would grow
        edge = (way, *cell(at, k))
        for rows in hung.values():
            for r in rows:
                if tuple(r[:3]) == edge:
                    r[4] = round(r[4] + by, 3)
        has = {r[3] for r in hung["bumps"] if tuple(r[:3]) == edge}
        hung["bumps"] += [[*edge, s, by] for s in range(here + 1, there + 1) if s not in has]

    first = min(n, o)
    # A split stays where it is, so only its share of the gap changes.
    splits = _cut(b, d, lambda k, m: (k, (m + (b[gaps][first] - size[first] if k == first + 1 else 0.0)) / size[k]))
    if splits is None:
        return None
    return {gaps: size, **hung, "splits": splits}


def _merge(b: dict[str, Any], d: str, n: int, at: int, shape) -> tuple[dict[str, Any], bool] | None:
    """No columns on line `at` at all: the narrow gap n and the one beside it become one. And whether a room grows by it."""
    gaps, o = "xs" if d == "x" else "ys", _other(b, d, n, at)
    if o is None or shape["slants"]:
        return None
    first = min(n, o)
    size = [round(b[gaps][first] + b[gaps][first + 1], 4) if k == first else g for k, g in enumerate(b[gaps]) if k != first + 1]
    to = lambda k: k if k <= first else k - 1  # noqa: E731
    cell = lambda i, j: [to(i), j] if d == "x" else [i, to(j)]  # noqa: E731
    way = "y" if d == "x" else "x"
    k_of = lambda i, j: i if d == "x" else j  # noqa: E731
    tall = shape["heights"]
    grid = [(i, j) for i in range(len(b["xs"])) for j in range(len(b["ys"]))]
    merged: dict[tuple, int] = {}
    for c in grid:
        merged[tuple(cell(*c))] = max(merged.get(tuple(cell(*c)), 0), tall.get(c, 0))
    grows = any(tall.get(c, 0) != merged[tuple(cell(*c))] for c in grid)
    unique = lambda rows: [list(r) for r in dict.fromkeys(map(tuple, rows))]  # noqa: E731
    hung = {}
    for f in ("bumps", "balconies"):
        rows = b.get(f) or []
        if any(r[0] == way and k_of(r[1], r[2]) == at for r in rows):
            return None  # it hangs on the line that goes
        beside = [{(r[3], r[4], (r[2] if d == "x" else r[1])) for r in rows if r[0] == d and k_of(r[1], r[2]) == k} for k in (first, first + 1)]
        if beside[0] != beside[1]:
            return None
        hung[f] = unique([r[0], *cell(r[1], r[2]), *r[3:]] for r in rows)
    beams = {tuple(r) for r in b.get("goneBeams") or []}
    gone = []
    for way_, i, j, s in beams:
        if way_ == way and k_of(i, j) == at:
            continue
        if way_ == d and k_of(i, j) in (first, first + 1):
            twin = (way_, *((2 * first + 1 - i, j) if d == "x" else (i, 2 * first + 1 - j)), s)
            if twin not in beams:
                continue
        gone.append([way_, *cell(i, j), s])
    offset = lambda k: b[gaps][first] if k == first + 1 else 0.0  # noqa: E731
    splits = _cut(b, d, lambda k, m: (to(k), (m + offset(k)) / size[to(k)]))
    if splits is None or len({tuple(r[:3]) for r in splits}) < len(splits):
        return None
    walls: dict[tuple, float] = {}
    for i, j, s, m in b.get("partitions") or []:
        walls[(*cell(i, j), s)] = walls.get((*cell(i, j), s), 0.0) + m
    top = int(b["floors"])
    return {gaps: size, "off": [[*c, h] if h else list(c) for c, h in merged.items() if h < top], "open": unique([*cell(i, j), s] for i, j, s in b.get("open") or []), **hung, "splits": splits,
            "goneColumns": [[*cell(i, j), s] for i, j, s in b.get("goneColumns") or [] if k_of(i, j) != at], "goneBeams": sorted(gone),
            "partitions": [[*c, m] for c, m in walls.items()], **{f: unique([*cell(r[0], r[1]), *r[2:]] for r in b.get(f) or []) for f in ("stairs", "lifts", "tanks")},
            "tieSet": [], "sizes": {k: v for k, v in (b.get("sizes") or {}).items() if k == "slab"}}, grows


def _apart(b: dict[str, Any], short: list[dict[str, Any]]) -> tuple[list[tuple[dict[str, Any], str, str]], ...]:
    """Changes that do away with beams too short to pass, those that may leave columns away from a wall, and those that change the rooms, which is for the user to choose."""
    shape = building._shape(building._settle(b))
    # The last gap first, so that the numbers of the others stay when a line goes.
    gaps = sorted(dict.fromkeys(_gap(m) for m in short), key=lambda g: -g[1])
    size = lambda d, n: b["xs" if d == "x" else "ys"][n]  # noqa: E731
    far = " and ".join(dict.fromkeys(f"{size(*g):g} m" for g in gaps))
    out: list[tuple[dict[str, Any], str, str]] = []
    free: list[tuple[dict[str, Any], str, str]] = []
    less: list[tuple[dict[str, Any], str, str]] = []

    def add(rows, change, title, why):
        if change and all(change != o[0] for o in [*out, *free, *less]):
            rows.append((change, title, why))

    def each(make):
        """The change made at every narrow gap, or None if it is not possible at one of them."""
        change: dict[str, Any] = {}
        for d, n in gaps:
            now = {**b, **change}
            got = make(now, d, n, building._shape(building._settle(now)))
            if not got:
                return None
            change |= got
        return change

    add(out, each(lambda now, d, n, at: _set_back(now, d, n, at, True)), "Set the outer columns back in line with the others",
        f"The two columns stood only {far} apart. Now one of them carries both, and the floor goes on {far} past it to the wall you drew. The rooms stay as they are.")
    for leave in (_leave_out, _put_back):
        for side in (0, 1):
            if got := leave(b, short, side):
                many = len(got[1]) > 1
                add(out, got[0], f"Leave out column{'s' if many else ''} {', '.join(got[1])}",
                    f"{'They stand' if many else 'It stands'} only {far} from the next column, which can carry the load of both. One longer beam runs past, and can bend as it should."
                    + (" Columns left out next to it stand again, for that beam to rest on." if leave is _put_back else ""))
    for sides in ((1, 0), (0, 1)):
        add(free, each(lambda now, d, n, at: next((got for e in sides if (got := _shift(now, d, n, n + e, at))), None)), f"Move one line of columns, so that they stand {APART:g} m apart",  # noqa: B023
            f"The two columns stood only {far} apart. With {APART:g} m between them the beam is long enough to bend in an earthquake. Your walls stay where they are: the floor goes on past the moved columns to the wall, "
            "and inside the building the columns may now stand free of a wall.")
    for sides in ((1, 0), (0, 1)):
        grown = []

        def one(now, d, n, at):
            got = next((got for e in sides if (got := _merge(now, d, n, n + e, at))), None)  # noqa: B023
            grown.append(bool(got and got[1]))  # noqa: B023
            return got and got[0]
        change = each(one)
        if any(grown):
            add(less, change, f"Straighten the outside wall, {far} further out", f"The wall then runs in one line, so there is only one column where two stood {far} apart. The rooms along it get {far} wider. This changes your building, so it is your choice.")
        else:
            add(free, change, "Take out the line of columns that stands too close", f"The columns on the line {far} away carry its load, with longer beams. The rooms stay as they are.")
    if len(gaps) > 1:  # each gap in the way that is possible there
        used, grown = [], []

        def any_way(now, d, n, at):
            here = f"{size(d, n):g} m"
            if got := _set_back(now, d, n, at, True):
                used.append(f"set the outer columns back where they stand {here} apart")
                return got
            if got := _shift(now, d, n, n + 1, at) or _shift(now, d, n, n, at):
                used.append(f"move the line of columns that stands {here} from the next")
                return got
            if got := _merge(now, d, n, n + 1, at) or _merge(now, d, n, n, at):
                used.append(f"{'straighten the outside wall' if got[1] else 'take out the line of columns'} where columns stand {here} apart")
                grown.append(got[1])
                return got[0]
            return None
        change = each(any_way)
        if change:
            title = "; ".join(dict.fromkeys(used))
            add(less if any(grown) else free, change, title[0].upper() + title[1:], f"No two columns then stand only {far} apart, so every beam is long enough to bend in an earthquake. "
                + (f"The rooms along the straightened wall get up to {far} wider. This changes your building, so it is your choice." if any(grown) else "Your walls stay where they are."))
    add(less, each(lambda now, d, n, at: _set_back(now, d, n, at, False)), f"Line the outside wall up with the columns behind it, {far} further in",
        f"Then there is no second column so close by. The rooms along that wall get {far} narrower. This changes your building, so it is your choice.")
    return out, free, less


def _layouts(b, tries, now, base: dict[str, Any], steps: list[str]) -> list[tuple[dict[str, Any], str, str]]:
    """Other layouts that leave fewer problems, the best first."""
    out = []
    start = {**b, **base}
    for idea in _remember("ideas", start, lambda: building.ideas(start)):
        if "splits" in idea["set"]:
            if then := tries({**base, **idea["set"]}):
                tries.offer(then, [*steps, idea["title"]], [idea["why"]])
                out.append((then, idea["title"], idea["why"]))
    for spacing, (title, how) in SPACING.items():
        change = _remember(spacing, start, lambda: rearranged(start, spacing))  # noqa: B023
        if change and (then := tries({**base, **change})):
            why = (f"The rooms stay as they are. Columns stand at the corners and {how}. Very short beams and columns close together are what often cannot pass. "
                   "Sizes, extra beams and inner walls you placed by hand are worked out again.")
            tries.offer(then, [*steps, title], [why])
            out.append((then, title, why))
    good = sorted((x for x in out if x[0]["score"][0] < now["score"][0]), key=lambda x: x[0]["score"])
    return [(then, title, why) for then, title, why in good]


def fixes(b: dict[str, Any], seconds: float | None = None) -> dict[str, Any]:
    tries = _Tries(b, seconds)
    try:
        return {"done": True, **_find(b, tries)}
    except building_design.OutOfTime:
        return {"done": False, "tried": max(len(tries.seen) - 1, 0), "before": len(tries.now["bad"]) if tries.now else None,
                "plan": _plan(tries.now, tries.offers[0]) if tries.offers else None}


def _plan(now, offer: dict[str, Any]) -> dict[str, Any]:
    then = offer["then"]
    first = _option("", "", now, then)
    return {**{k: first[k] for k in ("set", "left", "change", "cost", "more", "rows", "open", "estimate")}, "steps": offer["steps"], "whys": offer["whys"], "still": [_name(p) for p in then["bad"][:8]]}


def _outcome(b, group: list[dict[str, Any]], then) -> dict[str, str]:
    """Why no change was found for these parts, and what would help."""
    kind, r = group[0]["kind"], then["design"]["loads"]
    if kind == "footing":
        if r["ground"]["source"] == "assumed":
            return {"kind": "missing", "text": f"The strength of the soil is only assumed ({r['ground']['sbc']:g} kN/m²). Have it tested and type the value from the soil report: firmer soil may be all it takes."}
        return {"kind": "unsupported", "text": "Separate footings, one slab under everything and piles were all worked out, and none is enough for this weight on this ground. A smaller or lighter building helps most. A soil engineer can test the ground deeper down: piles that reach firm soil carry much more."}
    if group[0].get("close"):
        return {"kind": "limit", "text": f"No size and no stronger concrete can put this right, because the two columns stand only {group[0]['close']:g} m apart. Move the wall so that the columns stand in one line or at least 2 m apart, or leave one of the two out."}
    if kind == "lift":
        return {"kind": "judgement", "text": "Move the lift to a room with lighter columns around it, or let an engineer work out the pit and the footings together."}
    if kind == "core":
        return {"kind": "judgement", "text": "Use brick walls round the lift, so that the frames carry the earthquake, or let an engineer design a larger set of concrete walls near the middle of the plan."}
    if kind in ("stair", "tank"):
        return {"kind": "judgement", "text": f"Move the {KIND[kind]} or change its size. If it has to stay like this, an engineer must design it."}
    return {"kind": "limit", "text": f"Every usual size was tried, concrete up to M{GRADES[-1]}, and other layouts. Shorten the span with a wall or column, or reduce the load. Bending grows with the square of the span."}


def _find(b: dict[str, Any], tries: _Tries) -> dict[str, Any]:
    now = tries({})
    if not now or not now["bad"]:
        return {"before": 0, "issues": [], "plan": None, "plans": []}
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
    whys: list[str] = []
    # 1. Sizes chosen by hand
    if mine:
        whys.append("The automatic size is the smallest usual one that passes every check with the load it carries.")
        # Or keep the size, if stronger concrete is enough.
        for g in [g for g in GRADES if g > (b.get("fck") or building.FCK)][:2]:
            stronger = tries({"fck": g})
            tries.offer(stronger, [f"M{g} concrete, with the sizes you chose"], ["Stronger concrete carries more in the same size."])
        change["sizes"] = {k: v for k, v in sizes.items() if k not in mine}
        steps.append(f"Automatic size for {', '.join('the slabs' if k == 'slab' else k.replace('/s', ' (extra beam)').replace('/t', ' (in the ground)') for k in mine)}")
        for k, p in list(mine.items())[:MOST]:
            then = tries({"sizes": {n: v for n, v in sizes.items() if n != k}})
            new = next((x for x in then["design"]["parts"] if x["id"] == p["id"] and x["kind"] == p["kind"]), None)
            options = []
            if new and new["state"] == "ok":
                options.append({**_option(f"Use {new['size']} instead of {p['size']}", "The smallest usual size that passes every check with the load it carries.", now, then)})
            for g in [g for g in GRADES if g > (b.get("fck") or building.FCK)][:2]:
                stronger = tries({"fck": g})
                kept = next((x for x in stronger["design"]["parts"] if x["id"] == p["id"] and x["kind"] == p["kind"]), None)
                if kept and kept["state"] == "ok" and len(stronger["bad"]) < len(now["bad"]):
                    options.append(_option(f"Keep {p['size']} and use M{g} concrete", "Stronger concrete carries more in the same size. It is used for the whole building.", now, stronger))
                    break
            options.sort(key=lambda o: (o["left"], o["cost"]))
            issues.append({"title": f"{'All slabs' if k == 'slab' else _name(p)}: the size you chose does not pass", "why": _reason(p), "part": {"kind": p["kind"], "id": p["id"]}, "options": options})
    # 2. Footings that touch
    clashes = now["design"]["loads"]["clashes"]
    if clashes and (b.get("foot") or "auto") not in ("auto", "pile", "aim"):
        options = []
        for foot, title in (("auto", "Join the ones that touch"), ("raft", "One slab under the whole building (raft)")):
            then = tries({"foot": foot})
            slab = then["design"]["loads"]["raft"] in ("asked", "needed", "walls")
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
        slab = tries(change)["design"]["loads"]["raft"] in ("needed", "walls")
        steps.append("One slab under everything, because shared footings do not pass here" if slab else "Shared footings where single ones touch")
        whys.append("Footings that overlap cannot be built. One shared footing carries its columns together.")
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
            whys.append("The footings then lie under the pit instead of in its way.")
            issue["options"] = [_option(steps[-1] if len(steps) == 1 else "; ".join(steps), "The footings then lie under the pit. It costs more digging and longer columns in the ground.", now, deeper)]
            then = deeper
        else:
            issue["why"] += f" Footings {deep:g} m deep would lie under it, but then more parts would not pass on this soil. Move the lift to a room with lighter columns around it, or ask an engineer."
        issues.append(issue)
    # Beams between two columns so close together that no size passes
    stuck = [p for p in then["bad"] if not p.get("needs")]  # other columns do not move a lift pit out of the way
    tries.offer(then, list(steps), list(whys))
    short = _too_short(then["design"], stuck)
    if short:
        done, free, less = _apart({**b, **change}, short)
        held = _placed({**b, **change})
        good: list[tuple[dict[str, Any], str, str]] = []
        own: list[tuple[dict[str, Any], str, str]] = []
        missed = []

        def take(rows, more, title, why) -> dict[str, Any] | None:
            """A change that leaves fewer problems, and every stair, lift and tank where it was."""
            if held[2] and not building.validate({**b, **change, **more}):
                more = {**more, **_tanks_kept({**b, **change, **more})}
            got = tries({**change, **more})
            if not got or any(new < old for new, old in zip(_placed(got["b"]), held)):
                return None
            if deep := [p["needs"] for p in got["bad"] if p.get("needs")]:  # a lift pit that the moved footings now touch
                lower = tries({**change, **more, "footDepth": max(deep)})
                if lower and lower["score"][0] < got["score"][0]:
                    got, title, why = lower, f"{title}, with footings {max(deep):g} m deep", f"{why} The footings then lie under the lift pit."
            if got["score"][0] < then["score"][0]:
                rows.append((got, title, why))
            elif not _too_short(got["design"], got["bad"]):
                missed.append((got, more, title, why))
            return got

        solved = lambda rows: any(not g[0]["bad"] for g in rows)  # noqa: E731
        for step in done:
            if all(step[1] != g[1] for g in good):
                take(good, *step)
        for step in free if not solved(good) else ():
            take(good, *step)
        for step in less:
            take(own, *step)
        if not good and not own:
            # The close pair is gone, but something else came up: put that right as well.
            for got, more, title, why in sorted(missed, key=lambda x: x[0]["score"])[:PLANS]:
                for extra, also, because in _whole(b, got, {**change, **more}, [p for p in got["bad"] if not p.get("needs")]):
                    if solved(good) or solved(own):
                        break
                    if not set(extra) & set(more):
                        rows = own if any(title == x[1] for x in less) else good
                        take(rows, {**more, **extra}, f"{title}, and {also[0].lower()}{also[1:]}", f"{why} {because}")
        good.sort(key=lambda g: g[0]["score"])
        own.sort(key=lambda g: g[0]["score"])
        for got, title, why in good:
            tries.offer(got, [*steps, title], [*whys, why])
        options = [_option(title, why, now, got) for got, title, why in [*good[:PLANS], *own[:2 if good else PLANS]]]
        if own and not good:  # the only way out, so it is offered, and says that it changes the rooms
            for got, title, why in own:
                tries.offer(got, [*steps, title], [*whys, why])
        good = good or own
        names = {m["id"] for m in short}
        group = [p for p in stuck if p["id"] in names and p["kind"] in ("beam", "tie")]
        near = min(m["span"] for m in short)
        issue = {"title": f"{'Two columns stand' if len({frozenset((tuple(m['from']), tuple(m['to']))) for m in short}) == 1 else 'Some columns stand'} too close together", "part": {"kind": group[0]["kind"], "id": group[0]["id"]}, "options": options,
                 "why": f"They are only {near:g} m apart, so the beam between them ({', '.join(_name(p) for p in group[:4])}{' and more' if len(group) > 4 else ''}) is too short to bend. In an earthquake such a beam cracks through before it can bend. A bigger beam or stronger concrete does not help."}
        if not options:
            issue["outcome"] = _outcome(b, [{**group[0], "close": near}], then)
        issues.append(issue)
        if good:
            then, title, why = good[0]
            change = then["set"]
            steps, whys = [*steps, title], [*whys, why]
            stuck = [p for p in then["bad"] if not p.get("needs")]
        else:
            stuck = [p for p in stuck if p not in group]
    # 4. What no size can put right
    if stuck:
        def attempt(changes, title, why):
            got = tries({**change, **changes})
            if got:
                tries.offer(got, [*steps, title], [*whys, why])
                if got["score"][0] < then["score"][0]:
                    good.append((got, title, why))
            return got

        def estimate(best) -> None:
            """Never without an answer: piles sized for what the ground would have to carry, which a test then has to prove."""
            if b.get("soilKind") == "rock" or not any(p["kind"] == "footing" for p in stuck) or any(not g[0]["bad"] and not g[0]["estimate"] for g in good):
                return
            first = {k: v for k, v in best[0]["set"].items() if k != "foot" and change.get(k, tries) != v} if best and best[0]["b"].get("foot") != "aim" else {}
            grade = {} if (first.get("fck") or b.get("fck") or building.FCK) >= piles.LEAST else {"fck": piles.LEAST}
            title, why = "Piles down to firmer ground, sized as an estimate", "The soil as it is known now cannot carry this building. Firmer ground often lies deeper. The piles and the slab or caps over them are sized for the building, and a soil engineer must prove the load."
            if first:
                title, why = f"{best[1]}, and {title[0].lower()}{title[1:]}", f"{best[2]} {why}"
            attempt({**first, **grade, "foot": "aim"}, title, why)
            good.sort(key=lambda g: g[0]["score"])

        good: list[tuple[dict[str, Any], str, str]] = []
        singles = [s for s in _whole(b, then, change, stuck) if attempt(*s)]
        estimate(None)  # early, so that there is one if the search is stopped
        both = lambda one, two: ({**one[0], **two[0]}, f"{one[1]}, and {two[1][0].lower()}{two[1][1:]}", f"{one[2]} {two[2]}")  # noqa: E731
        # Piles alone may do it, but two smaller changes are often cheaper.
        if not any(not g[0]["bad"] and g[0]["set"].get("foot") != "pile" for g in good):
            for n, one in enumerate(singles):
                for two in singles[n + 1:]:
                    if not set(one[0]) & set(two[0]) and not tries.enough():
                        attempt(*both(one, two))
        if not tries.enough():
            layouts = _layouts(b, tries, then, change, steps)
            good += layouts
            for got, title, why in layouts[:1]:
                moved = {k: v for k, v in got["set"].items() if change.get(k, tries) != v}
                for single in singles if got["bad"] else ():
                    if not set(single[0]) & set(moved) and not tries.enough():
                        attempt(*both((moved, title, why), single))
        good.sort(key=lambda g: g[0]["score"])
        estimate(next((g for g in good if g[0]["b"].get("foot") != "aim"), None))
        along = f" It comes together with: {'; '.join(x[0].lower() + x[1:] for x in steps)}." if steps else ""
        options = [_option(title, why + along, now, got) for got, title, why in good[:PLANS]]
        if b["floors"] > 1 and not any(not o["left"] for o in options):  # it is not the building that was asked for, so never part of a plan
            less = tries({**change, **_lower(b)})
            if less and not less["bad"]:
                options.append(_option("Build one floor less", "The columns and footings then carry less. This changes your building, so it is your choice.", now, less))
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
            if touch and not any(not o["left"] for o in options):
                why += " The soil is too weak for footings under single columns or rows."
            issue = {"title": title, "why": why, "part": {"kind": kind, "id": p["id"]}, "options": options}
            if not any(not o["left"] for o in options):
                issue["outcome"] = _outcome(b, group, then)
            issues.append(issue)
    for issue in issues:
        if not issue["options"] and "outcome" not in issue:
            issue["outcome"] = _outcome(b, [issue["part"]], then)
    plans = [_plan(now, p) for p in tries.offers[:PLANS]]
    # Beside a change that settles everything, one that does not is no alternative.
    plans = [p for p in plans if (not p["left"] and not p["estimate"]) or plans[0]["left"] or plans[0]["estimate"]]
    return {"before": len(now["bad"]), "issues": issues, "plan": plans[0] if plans else None, "plans": plans}
