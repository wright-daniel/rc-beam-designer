"""
bar_list.py

One bar cutting list for the whole building, from the same bars that quantities.py
weighs (cuts.py), so the two agree.

- Parts with the same bars share a mark: B3 may stand for six beams on two floors.
  The page counts them floor by floor and rounds up to whole bars (web/src/barList.ts).
- Bars over a column or a slab edge that serve two parts are shared half and half,
  as in the quantities.
- Column bars are one storey long with their lap. In the ground storey they reach
  down to the footing and stand on its bars with a foot.
- Slab panels with a stair or a lift lose the bars of the opening by its share of
  the floor; the real bars there are cut on site.
- The bars of a raft run through and are lapped, so only their total length is given.
- Laps of beams and slabs, and waste, are not in it.
"""

from __future__ import annotations

import math
from typing import Any

from cuts import times

STARTER_LEG = 0.3  # m, as in quantities.py
MARKS = {"footing": "F", "pile": "P", "tie": "G", "column": "C", "core": "W", "beam": "B", "slab": "S", "balcony": "K", "stair": "ST", "lift": "L", "tank": "T"}


def _slab_uses(b, r) -> dict[str, list[tuple[int, float]]]:
    """Slab id -> (level, m2) of every place it is cast, without the openings."""
    holes = {}
    for one in (*r["stairs"], *r["lifts"]):
        for k in one["levels"]:
            holes[(tuple(one["bay"]), k["level"])] = one["across"] * one["run"]
    out: dict[str, list[tuple[int, float]]] = {}
    for s in r["slabs"]:
        uses = out.setdefault(s["id"], [])
        if s.get("strip") or s.get("triangle"):
            area = s["lx"] * s["ly"] if s.get("strip") else s["area"]
            uses += [(k if isinstance(k, int) else k["level"], area) for k in s["levels"]]
        for spot in s["areas"]:
            (i, j), (i2, j2) = spot["room"]
            uses.append((spot["level"], sum(b["xs"][i:i2 + 1]) * sum(b["ys"][j:j2 + 1]) - holes.get(((i, j), spot["level"]), 0.0)))
    return out


def _members(b, r, parts):
    """(kind, id, level, its bars) of everything that is built. Level 0 is in the ground, 1 the ground storey with the floor above it."""
    of = {(p["kind"], p["id"]): p for p in parts}
    for p in parts:
        if p["kind"] == "footing":
            yield "footing", p["id"].split("/")[0], 0, p.get("cuts") or []
            if one := p.get("pile"):
                yield "pile", p["id"].split("/")[0], 0, one["cuts"]
    for t in r["ties"]:
        yield "tie", t["id"].split("/")[0], 0, of["tie", t["id"]].get("cuts") or []
    for c in r["columns"]:
        p = of["column", c["id"]]
        cuts, high = p.get("cuts") or [], p["send"]["height"]
        if not cuts:
            continue
        lap = cuts[0]["length"] - high
        for k in range(len(c["storeys"])):
            storey = r["tall"][k] + (r["footDepth"] if k == 0 else 0.0)
            main = storey + lap + (STARTER_LEG if k == 0 else 0.0)
            yield "column", c["id"], k + 1, [{**cuts[0], "length": main, "metres": cuts[0]["count"] * main, "dims": f"{1000 * lap:.0f} lap" + (f" + {1000 * STARTER_LEG:.0f} foot" if k == 0 else "")},
                                             *times(cuts[1:], storey / high)]
    for m in r["beams"]:
        for k in m["levels"]:
            yield "beam", m["id"], k["level"], of["beam", m["id"]].get("cuts") or []
    for name, uses in _slab_uses(b, r).items():
        p = of["slab", name]
        whole = p["send"]["lx"] * p["send"]["ly"]
        for level, area in uses:
            yield "slab", name.split("/")[0], level, times(p.get("cuts") or [], area / whole)
    for s in r["balconies"]:
        yield "balcony", s["id"].split("/")[0], s["storey"] - 1, of["balcony", s["id"]].get("cuts") or []
    for one in r["stairs"]:
        cuts = of["stair", one["id"]].get("cuts") or {"levels": [], "beam": []}
        for k, mine in zip(one["levels"], cuts["levels"]):
            yield "stair", one["id"].split("/")[0], k["level"], [*mine, *({**c, "what": f"Landing beam: {c['what'].lower()}"} for c in (cuts["beam"] if one["landing"] else []))]
    for one in r["lifts"]:
        yield "lift", one["id"].split("/")[0], 0, of["lift", one["id"]].get("cuts") or []
        if one["core"]:
            yield "core", one["id"].split("/")[0], 0, of["core", one["id"][:-1] + "w"].get("cuts") or []
    for one in r["tanks"]:
        yield "tank", one["id"].split("/")[0], len(r["tall"]), of["tank", one["id"]].get("cuts") or []


def build(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Parts that are alike: {mark, kind, at: [[level, [part, ...]], ...], rows: [{what, shape, dims, dia, each, length, metres}]}.

    each: bars in one part, not rounded; length: mm, up to a whole cm, None for bars of a raft; metres: in one part.
    web/src/barList.ts counts them for a floor, in whole bars.
    """
    alike: dict[tuple, dict[str, Any]] = {}
    for kind, name, level, cuts in _members(b, r, parts):
        rows = [{"what": c["what"], "shape": c["shape"], "dims": c["dims"], "dia": c["dia"], "each": round(c["count"], 2),
                 "length": 10 * math.ceil(100 * c["length"] - 1e-6) if c["length"] is not None else None, "metres": round(c["metres"], 2)} for c in cuts if c["metres"] > 1e-6]
        if not rows:
            continue
        key = (kind, *(tuple(x.values()) for x in rows))
        one = alike.setdefault(key, {"kind": kind, "at": {}, "rows": rows})
        one["at"].setdefault(level, []).append(name)
    order, last, out = list(MARKS), {}, []
    for one in sorted(alike.values(), key=lambda g: (min(g["at"]), order.index(g["kind"]))):
        last[one["kind"]] = last.get(one["kind"], 0) + 1
        out.append({"mark": f"{MARKS[one['kind']]}{last[one['kind']]}", "kind": one["kind"], "at": [[k, one["at"][k]] for k in sorted(one["at"])], "rows": one["rows"]})
    return out
