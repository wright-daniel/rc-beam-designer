"""
stand.py

Do the foundations stay where they are: can one slide on the soil, tip over its
edge, or be lifted off the ground. Looked at after the footings are designed,
from the same forces, without load factors as IS 1904:2021 Cl. 17 has it.

- Sliding (Cl. 17.1.1): friction x what presses on the soil, over the sideways
  push of the columns on it. At least 1.75 under the building's own loads and
  1.5 with an earthquake or the wind. The live load is left out where that is
  worse. The push both ways counts at once: all of one way with what comes with it
  of the other.
- What presses down: the columns, less what the push lifts, the footing and the earth on
  it, less the lift of ground water that stands above its underside.
- One footing that is short of friction can lean on its neighbours through the
  beams in the ground. Then those that hang together along that way must hold as
  one, and the beams must be able to pass on what the footing is short of.
- Tipping (Cl. 17.2): what presses down x half the width, over the moment at the
  underside. At least 2 under its own loads and 1.5 with a push. Worked out for
  footings of one column. A footing that presses on the soil everywhere, which the
  design of every kind here asks for, is at least 3 times safe.
- Lifting: whether anything is left of the weight when the push pulls upwards.

Friction by the kind of soil is assumed (FRICTION), on the careful side of usual
handbook values. A soil engineer must confirm it. The earth beside the
footing also holds, but is not counted.

A raft goes with the building as a whole (whole.py), and piles have their own
checks of push and pull (piles.py).
"""

from __future__ import annotations

import math
from typing import Any

import borehole
from footing_pad import CONCRETE_UNIT, SOIL_UNIT

FRICTION = {"rock": 0.5, "gravel": 0.45, "sand": 0.4, "looseSand": 0.35, "stiffClay": 0.35, "clay": 0.3, "softClay": 0.25, "blackCotton": 0.2, "fill": 0.3}
UNKNOWN = 0.3
WATER = 9.81
SLIDE = {"steady": 1.75, "push": 1.5}
TIP = {"steady": 2.0, "push": 1.5}
MANY = 99.0  # shown as "far more than enough"
NAME = "Sliding on the soil"
OTHER = {"x": "y", "y": "x"}


def friction(b: dict[str, Any]) -> float:
    return FRICTION.get(b.get("soilKind") or "", UNKNOWN)


def _ground(p: dict[str, Any], deep: float, water: float | None) -> float:
    """kN: the footing and the earth on it, less the lift of the water."""
    x1, y1, x2, y2 = p["rect"]
    thick = p["thick"] / 1000
    own = CONCRETE_UNIT * thick + SOIL_UNIT * max(deep - thick, 0.0)
    return (x2 - x1) * (y2 - y1) * (own - (WATER * max(deep - water, 0.0) if water is not None else 0.0))


def _safe(have: float, need: float) -> float:
    return MANY if need < 1e-6 else min(max(have, 0.0) / need, MANY)


def _cases(lows: list[dict[str, float]], push: list[dict[str, float]]) -> list[tuple[str, str, float, float, float]]:
    """(steady or push, way, weight, push along x, push along y) of these columns together, kN."""
    add = lambda rows, k: sum(row[k] for row in rows)  # noqa: E731
    # The feet of a frame press outwards against each other under its own loads, so these add up with their signs.
    own = lambda k, load: abs(sum(math.copysign(row[k + load], low["lean" + k.upper()]) for row, low in zip(push, lows)))  # noqa: E731
    out = []
    for live in (0.0, 1.0):
        down = min(add(rows, "dead") + live * add(rows, "live") for rows in _weights(lows))
        rest = {k: own(k, "Dead") + live * own(k, "Live") for k in "xy"}
        out.append(("steady", "x" if rest["x"] >= rest["y"] else "y", down, rest["x"], rest["y"]))
        for way in "xy":
            shake = {way: add(push, way + "Eq"), OTHER[way]: add(push, OTHER[way] + "With")}
            out.append(("push", way, down - _lift(lows, way), rest["x"] + shake["x"], rest["y"] + shake["y"]))
    return out


def _weights(lows: list[dict[str, Any]]) -> tuple[list[dict[str, float]], list[dict[str, float]]]:
    """The load of these columns without what their shortening moves between them, and with it. The design has the larger one of every column."""
    none = [{k: low[k] - max(low["moved"][k], 0.0) for k in ("dead", "live")} for low in lows]
    return none, [{k: max(row[k] + low["moved"][k], 0.0) for k in row} for row, low in zip(none, lows)]


def _lift(lows: list[dict[str, Any]], way: str) -> float:
    """kN taken off these columns by a push: it lifts those on one side of the building and presses on the other."""
    return abs(sum(math.copysign(low["eqAxial"], low["off"][way]) for low in lows))


def _slides(mu: float, lows, push, ground: float) -> dict[str, Any]:
    """The worst case: the one that is nearest to its own limit."""
    rows = []
    for kind, way, down, hx, hy in _cases(lows, push):
        h = math.hypot(hx, hy)
        rows.append({"case": kind, "way": way, "down": down + ground, "push": h, "holds": mu * max(down + ground, 0.0), "safe": _safe(mu * (down + ground), h), "need": SLIDE[kind]})
    return min(rows, key=lambda x: x["safe"] / x["need"])


def _tips(p: dict[str, Any], low: dict[str, float], send: dict[str, Any], ground: float) -> dict[str, Any]:
    x1, y1, x2, y2 = p["rect"]
    size = {"x": x2 - x1, "y": y2 - y1}
    g = lambda k: float(send.get(k) or 0.0)  # noqa: E731
    rows = []
    for live in (0.0, 1.0):
        down = g("pDead") - abs(low["moved"]["dead"]) + live * (g("pLive") - abs(low["moved"]["live"])) + ground
        for way in "xy":
            rest = abs(g(f"m{way}Dead") + live * g(f"m{way}Live"))
            for kind, weight, m in (("steady", down, rest), ("push", down - low["eqAxial"], rest + g("eqM" + way))):
                rows.append({"case": kind, "way": way, "safe": _safe(weight * size[way] / 2, m), "need": TIP[kind]})
    return min(rows, key=lambda x: x["safe"] / x["need"])


def _groups(bases: list[dict[str, Any]], ties: list[dict[str, Any]], name_at: dict[tuple, str]) -> list[int]:
    """A number for every foundation; those joined by beams in the ground share it."""
    of = list(range(len(bases)))
    foot = {name: n for n, p in enumerate(bases) for name in p["columns"]}

    def top(n):
        while of[n] != n:
            n = of[n]
        return n

    for t in ties:
        one, two = (foot.get(name_at.get(tuple(t[k]))) for k in ("from", "to"))
        if one is not None and two is not None:
            of[top(one)] = top(two)
    return [top(n) for n in range(len(bases))]


def look(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]], pushes) -> dict[str, Any]:
    """pushes(name): the push at the foot of a column, building_design._push. Marks the footings that slide in parts."""
    mu, water = friction(b), borehole.highest(b)
    out: dict[str, Any] = {"friction": mu, "water": water is not None and water < r["footDepth"], "rows": [], "by": "piles" if r.get("piles") else "raft" if r.get("raft") and r["raft"] != "impossible" else None}
    if out["by"]:
        return out
    bases = [p for p in parts if p["kind"] == "footing" and p.get("rect") and p.get("thick") and p.get("columns")]
    lines = {"x": [sum(b["xs"][:k]) for k in range(len(b["xs"]) + 1)], "y": [sum(b["ys"][:k]) for k in range(len(b["ys"]) + 1)]}
    middle = {k: sum(lines[k][c["at"][n]] for c in r["columns"]) / len(r["columns"]) for n, k in enumerate("xy")}
    lows = {c["id"]: {**r["frame"]["columns"][c["id"]][0], "off": {k: lines[k][c["at"][n]] - middle[k] for n, k in enumerate("xy")}} for c in r["columns"]}
    push = {name: pushes(name) for name in lows}
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    of = _groups(bases, r["ties"], name_at)
    ground = [_ground(p, r["footDepth"], water) for p in bases]
    alone = [_slides(mu, [lows[c] for c in p["columns"]], [push[c] for c in p["columns"]], g) for p, g in zip(bases, ground)]
    axial = {p["id"]: (p.get("forces") or {}).get("axial") or 0.0 for p in parts if p["kind"] == "tie"}
    for n, p in enumerate(bases):
        s = alone[n]
        row = {"id": p["id"], "columns": p["columns"], **{k: round(s[k], 1) for k in ("push", "holds")}, "safe": s["safe"], "need": s["need"], "case": s["case"], "way": s["way"], "with": 0,
               "tip": None, "lifted": s["down"] <= 0}
        if len(p["columns"]) == 1 and p.get("send"):
            t = _tips(p, lows[p["columns"][0]], p["send"], ground[n])
            row.update(tip=t["safe"], tipNeed=t["need"])
        if s["safe"] < s["need"]:
            mates = [k for k in range(len(bases)) if of[k] == of[n]]
            whole = _slides(mu, [lows[c] for k in mates for c in bases[k]["columns"]], [push[c] for k in mates for c in bases[k]["columns"]], sum(ground[k] for k in mates))
            # What it lacks goes through the beams that run along the push. Their design holds 1.5 times the pull they get.
            short = s["need"] * s["push"] - s["holds"]
            can = sum(axial.get(t["id"], 0.0) for t in r["ties"] if any(name_at.get(tuple(t[k])) in p["columns"] for k in ("from", "to")) and _along(t) in (s["way"], None))
            if len(mates) > 1 and whole["safe"] >= whole["need"] and 1.5 * short <= can:
                row.update(together=whole["safe"], **{"with": len(mates) - 1})
        ok = (row["safe"] >= row["need"] or row["with"]) and not row["lifted"] and (row["tip"] is None or row["tip"] >= row["tipNeed"])
        row["state"] = "ok" if ok else "bad"
        out["rows"].append(row)
        if not ok:
            slides = row["safe"] < row["need"] and not row["with"]
            name, have, need = (NAME, row["safe"], row["need"]) if slides else ("Tipping over", row["tip"] or 0.0, row.get("tipNeed", TIP["push"])) if not row["lifted"] else ("Lifting off the ground", 0.0, 1.0)
            p["fails"] = [*p["fails"], {"name": name, "status": "UNSAFE", "required": need, "provided": round(have, 2), "unit": "times safe"}]
            if p["verdict"] == "SAFE":
                p.update(verdict="UNSAFE", reason=f"It can slide on the soil: {have:.2f} times safe with a friction of {mu:g}, and {need:g} is asked (IS 1904 Cl. 17.1.1). Beams in the ground to the footings beside it help." if slides
                         else f"The sideways push can {'lift' if row['lifted'] else 'tip'} it. A bigger or heavier footing helps (IS 1904 Cl. 17.1.2).")
    out["rows"].sort(key=lambda x: (x["state"] == "ok", x["safe"] / x["need"]))
    return out


def _along(t: dict[str, Any]) -> str | None:
    (i, j), (p, q) = t["from"], t["to"]
    return "x" if j == q else "y" if i == p else None


def todo(got: dict[str, Any]) -> dict[str, Any] | None:
    rows, name = got["rows"], "Footings that slide or tip"
    if not rows:
        return None
    bad = [x for x in rows if x["state"] != "ok"]
    if bad:
        return {"name": name, "done": False, "text": f"{', '.join(x['id'].split('/')[0] for x in bad[:5])}{' and more' if len(bad) > 5 else ''} can move. See the footing for what helps."}
    held = sum(bool(x["with"]) for x in rows)
    return {"name": name, "done": True, "text": f"All {len(rows)} stay in place" + (f", {held} of them held by the beams in the ground" if held else "") + f". The friction of {got['friction']:g} on the soil is assumed, so a soil engineer must confirm it."}
