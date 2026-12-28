"""
quantities.py

Concrete, steel and shuttering of a whole building.py building, from the full
design in building_design.py.

How things are measured, so that nothing is counted twice:
- Plain levelling concrete under every footing, reaching a little past it.
- Slabs over the whole floor, out to the outer face of the edge beams.
- Stairs with their steps and the beam of the half-way landing. Their opening is
  not counted as slab.
- Beams in the ground between the faces of the columns, poured on the earth.
- Concrete lift walls from the top of the raft to the slab over the well.
- Beams below the slab, between the faces of the columns.
- Columns from the top of the footing to the roof, without the slab depth.
- Steel from the bar schedules of the design pages, bar by bar. Bars that pass
  from one part into the next (top bars over a column or a slab edge) are shared
  between the two. Laps in columns are in; laps in beams and slabs, and waste,
  are an allowance on top.
"""

from __future__ import annotations

from typing import Any

import building
import lift
import piles
import raft
import stairs
from cuts import cut, times as repeat, weigh
from foundations import BED, BED_LIP
from reports.beam_bbs import build_beam_bbs, unit_weight
from reports.column_report import build_column_bbs
from reports.footing_report import build_footing_bbs
from reports.slab_bbs import build_slab_bbs
from suggestions import FORM_RATE, STEEL_RATE, _concrete

STARTER_LEG = 0.3  # m, the foot of a column bar that stands on the footing's bars
LAPS, SPILL = 7.0, 3.0  # % on top: laps and waste of steel, waste of concrete
Steel = dict[int, float]  # diameter in mm: kg


def _add(into: Steel, more: Steel, times: float = 1.0) -> None:
    for dia, kg in more.items():
        into[dia] = into.get(dia, 0.0) + kg * times


def _rows(bbs: dict[str, Any] | None, share=lambda row: 1.0) -> list[dict[str, Any]]:
    return [cut(row["description"], row["shape"], row["dia"], row["count"] * share(row), row["cuttingLength"] / 1000, row["shapeDims"]) for row in (bbs or {}).get("rows", [])]


# ---- Steel of one design, in the unit it is added up by ----

def beam_cuts(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    """The bars in one span. Those over a column belong half to the beam on each side."""
    one_end = sum(x["count"] for x in ((r.get("supportSection") or {}).get("topBars") or {}).get("layers") or [])
    bbs = build_beam_bbs(i, r)
    over = [row for row in (bbs or {}).get("rows", []) if row["description"].startswith("Top bars at support")]
    both = bool(one_end) and sum(row["count"] for row in over) > one_end
    return _rows(bbs, lambda row: 0.5 if both and row in over else 1.0)


def beam_steel(i: dict[str, Any], r: dict[str, Any]) -> Steel:
    return weigh(beam_cuts(i, r))


def slab_cuts(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    """The bars in one panel. Those over a continuing edge belong half to the next slab."""
    shared = ("Top bars over", "Tie bars")
    return _rows(build_slab_bbs(i, r), lambda row: 0.5 if row["description"].startswith(shared) else 1.0)


def slab_steel(i: dict[str, Any], r: dict[str, Any]) -> Steel:
    """kg per square metre."""
    return weigh(repeat(slab_cuts(i, r), 1 / (i["lx"] * (i.get("ly") or 1.0))))


def column_cuts(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    """The bars in one storey of the design's height."""
    return _rows(build_column_bbs(i, r))


def column_steel(i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    bbs = build_column_bbs(i, r)
    if not bbs:
        return None
    main = bbs["rows"][0]
    each = main["count"] * unit_weight(main["dia"])
    ties: Steel = {}
    for row in bbs["rows"][1:]:
        _add(ties, {row["dia"]: row["weight"] / i["height"]})
    return {"dia": main["dia"], "perM": each, "lap": main["cuttingLength"] / 1000 - i["height"], "ties": ties}


def footing_cuts(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    return _rows(build_footing_bbs(i, r))


def footing_steel(i: dict[str, Any], r: dict[str, Any]) -> Steel:
    return weigh(footing_cuts(i, r))


# ---- The whole building ----

def _edge(b: dict[str, Any], cells: set[tuple[int, int]]) -> float:
    """m around the outside of these cells of the grid, holes included."""
    out = 0.0
    for i, j in cells:
        out += b["ys"][j] * (((i - 1, j) not in cells) + ((i + 1, j) not in cells))
        out += b["xs"][i] * (((i, j - 1) not in cells) + ((i, j + 1) not in cells))
    return out


def _faces(m, size) -> float:
    """m of a beam that lies inside the columns at its ends. A slanted one counts the thinner side."""
    along = [k for k in (0, 1) if m["from"][1 - k] == m["to"][1 - k]] or [0, 1]
    return sum(min(size[at][k] for k in along) for at in (tuple(m["from"]), tuple(m["to"])) if at in size) / 2


def take_off(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    """Concrete in m3, shuttering in m2 and steel in kg by diameter, for each kind of part."""
    of = {(p["kind"], p["id"]): p for p in parts}
    kinds = {k: {"concrete": 0.0, "form": 0.0, "steel": {}} for k in ("slab", "beam", "column", "footing", "pile", "bed", "tie", "stair", "lift", "core", "tank")}

    def count(kind: str, concrete: float, form: float, steel: Steel, times: float = 1.0) -> None:
        kinds[kind]["concrete"] += concrete
        kinds[kind]["form"] += form
        _add(kinds[kind]["steel"], steel, times)

    slab = r["slab"] / 1000
    lip = building.BEAMS[0][0] / 2000  # the outer half of an edge beam, outside the grid line
    cells: dict[int, set[tuple[int, int]]] = {}
    holes: dict[tuple[tuple[int, int], int], tuple[float, float]] = {}  # opening, and with the strip of floor beside it
    for one in r["stairs"]:
        (i, j), (i2, j2) = one["room"]
        for k in one["levels"]:
            holes[(tuple(one["bay"]), k["level"])] = one["zone"] * one["run"], one["across"] * one["run"]
            cells.setdefault(k["level"], set()).update((x, y) for x in range(i, i2 + 1) for y in range(j, j2 + 1))
            g = k["geometry"]
            concrete, form = stairs.measures(g, one["waist"])
            kg = of["stair", one["id"]].get("kg") or {"levels": [{}] * len(one["levels"]), "beam": {}}
            steel: Steel = {}
            _add(steel, kg["levels"][one["levels"].index(k)])
            if one["landing"]:
                wide, below = one["beam"][0] / 1000, (one["beam"][1] - one["waist"]) / 1000
                concrete, form = concrete + wide * below * one["across"], form + 2 * below * one["across"]
                _add(steel, kg["beam"])
            count("stair", concrete, form, steel)
    for one in r["lifts"]:
        (i, j), (i2, j2) = one["room"]
        for k in one["levels"]:
            holes[(tuple(one["bay"]), k["level"])] = one["zone"] * one["run"], one["across"] * one["run"]
            cells.setdefault(k["level"], set()).update((x, y) for x in range(i, i2 + 1) for y in range(j, j2 + 1))
        p = of["lift", one["id"]]
        count("lift", sum(p["concrete"].values()), p["form"], p.get("kg") or {})
        count("bed", (p["outer"][0] + 2 * BED_LIP) * (p["outer"][1] + 2 * BED_LIP) * BED, 0.0, {})
        if one["core"]:
            p = of["core", one["id"][:-1] + "w"]
            count("core", p["concrete"], p["form"], p.get("kg") or {})
            # Three walls of the pit are the lift walls themselves.
            (wide, deep), t = one["well"], lift.PIT_WALL / 1000
            inside = wide + 2 * deep + 2 * t
            count("lift", -inside * t * one["pit"], -2 * inside * one["pit"], {})
    for one in r["tanks"]:
        p = of["tank", one["id"]]
        count("tank", p["concrete"], p["form"], p.get("kg") or {})
    for s in r["slabs"]:
        if s.get("strip"):
            area = s["lx"] * s["ly"] * len(s["levels"])
            count("slab", area * slab, area, of["slab", s["id"]].get("kg") or {}, area)
        if s.get("triangle"):
            area = s["area"] * len(s["levels"])
            count("slab", area * slab, area, of["slab", s["id"]].get("kg") or {}, area)
        for spot in s["areas"]:
            (i, j), (i2, j2) = spot["room"]
            area = sum(b["xs"][i:i2 + 1]) * sum(b["ys"][j:j2 + 1]) - holes.get(((i, j), spot["level"]), (0, 0))[1]
            cells.setdefault(spot["level"], set()).update((x, y) for x in range(i, i2 + 1) for y in range(j, j2 + 1))
            count("slab", area * slab, area, of["slab", s["id"]].get("kg") or {}, area)
    for inside in cells.values():
        around = _edge(b, inside)
        count("slab", around * lip * slab, around * slab, {})
    for s in r["balconies"]:
        area, deep = s["out"] * s["length"], s["D"] / 1000
        count("slab", area * deep, area + 2 * s["out"] * deep, of["balcony", s["id"]].get("kg") or {}, area)

    size = {tuple(c["at"]): (c["b"] / 1000, c["D"] / 1000) for c in r["columns"]}
    for m in r["beams"]:
        floors, wide, below = len(m["levels"]), m["b"] / 1000, m["D"] / 1000 - slab
        ends = 2 * lip
        if "from" in m:
            ends = _faces(m, size)
        clear = max(m["span"] - ends, 0.0) * floors
        count("beam", clear * wide * below, clear * (wide + 2 * below), of["beam", m["id"]].get("kg") or {}, floors)
        kinds["slab"]["form"] -= clear * wide  # no slab shuttering where a beam is

    thick = {name: p["thick"] / 1000 for p in parts if p["kind"] == "footing" and p.get("thick") for name in p.get("columns") or [p["id"].split("/")[0]]}
    for c in r["columns"]:
        one, two, storeys = c["b"] / 1000, c["D"] / 1000, len(c["storeys"])
        run = sum(r["tall"][:storeys]) + r["footDepth"]
        clear = run - thick.get(c["id"], 0.0) - storeys * slab
        steel: Steel = {}
        k = of["column", c["id"]].get("kg")
        if k:
            _add(steel, {k["dia"]: k["perM"] * (run + storeys * k["lap"] + STARTER_LEG)})
            _add(steel, k["ties"], run)
        count("column", one * two * clear, 2 * (one + two) * clear, steel)
        kinds["slab"]["form"] -= one * two * storeys
    for p in parts:
        if p["kind"] == "footing" and p.get("shape"):
            edge = raft.around(p["shape"])
            count("footing", p["area"] * p["thick"] / 1000, edge * p["thick"] / 1000, p.get("kg") or {})
            count("bed", (p["area"] + edge * BED_LIP) * BED, edge * BED, {})
        elif p["kind"] == "footing" and p.get("base"):
            long, wide = p["base"]
            count("footing", long * wide * p["thick"] / 1e9, 2 * (long + wide) * p["thick"] / 1e6, p.get("kg") or {})
            long, wide = long / 1000 + 2 * BED_LIP, wide / 1000 + 2 * BED_LIP
            count("bed", long * wide * BED, 2 * (long + wide) * BED, {})
        if p["kind"] == "footing" and (one := p.get("pile")):
            count("pile", piles.volume(one["dia"], one["length"]) * len(p["piles"]), 0.0, one["kg"])

    for t in r["ties"]:
        ends = _faces(t, size)
        clear, wide, deep = max(t["span"] - ends, 0.0), t["b"] / 1000, t["D"] / 1000
        count("tie", clear * wide * deep, clear * 2 * deep, of["tie", t["id"]].get("kg") or {})

    out = [{"kind": k, "concrete": v["concrete"], "form": max(v["form"], 0.0), "steel": [{"dia": d, "kg": kg} for d, kg in sorted(v["steel"].items())]}
           for k, v in kinds.items()]
    bored = r.get("piles")
    return {"kinds": out, "bored": {"dia": bored["dia"], "length": bored["count"] * bored["length"], "rate": piles.BORING.get(bored["dia"], piles.BORING[750])} if bored else None, "fck": b.get("fck") or building.FCK, "fy": b.get("fy") or 500, "missing": sum(not p.get("kg") for p in parts),
            "rates": {"concrete": _concrete(b.get("fck") or building.FCK), "steel": STEEL_RATE, "form": FORM_RATE, "spill": SPILL, "laps": LAPS}}


PIT = 0.3  # m to work in, on each side of the levelling concrete or a beam in the ground


def earth(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, float]:
    """m3 of soil, as it lies in the ground: dug out, put back, and left over.

    Pits have upright sides. Where two of them meet the ground is counted once, to the deeper one.
    """
    pits: list[tuple[float, float, float, float, float]] = []  # left, top, right, bottom, depth
    built = 0.0
    thick: dict[str, float] = {}
    for p in parts:
        if p["kind"] != "footing" or not p.get("rect") or not p.get("levels"):
            continue
        out = BED_LIP + PIT
        for left, top, right, bottom in p.get("shape") or [p["rect"]]:
            pits.append((left - out, top - out, right + out, bottom + out, -p["levels"]["bed"]))
        if p.get("shape"):
            built += p["area"] * p["thick"] / 1000 + (p["area"] + raft.around(p["shape"]) * BED_LIP) * BED
        else:
            long, wide = right - left, bottom - top
            built += long * wide * p["thick"] / 1000 + (long + 2 * BED_LIP) * (wide + 2 * BED_LIP) * BED
        thick.update({name: p["thick"] / 1000 for name in p.get("columns") or []})
    for c in r["columns"]:
        built += c["b"] * c["D"] / 1e6 * max(r["footDepth"] - thick.get(c["id"], 0.0), 0.0)
    for p in parts:
        if p["kind"] == "lift":
            left, top, right, bottom = p["rect"]
            out = BED_LIP + PIT
            pits.append((left - out, top - out, right + out, bottom + out, p["low"]))
            built += (right - left) * (bottom - top) * p["low"]
    at = {tuple(c["at"]): c for c in r["columns"]}
    place = lambda e: (sum(b["xs"][:e[0]]), sum(b["ys"][:e[1]]))  # noqa: E731
    for t in r["ties"]:
        low, high = -t["levels"]["bottom"], -t["levels"]["top"]
        if low <= 0:
            continue
        ends = sorted((tuple(t["from"]), tuple(t["to"])))
        (x1, y1), (x2, y2) = map(place, ends)
        half = t["b"] / 2000 + PIT
        pits.append((x1, y1 - half, x2, y2 + half, low) if y1 == y2 else (x1 - half, y1, x2 + half, y2, low))
        clear = t["span"] - sum(at[e]["b" if y1 == y2 else "D"] for e in ends if e in at) / 2000
        built += max(clear, 0.0) * t["b"] / 1000 * (low - max(high, 0.0))
    xs = sorted({x for p in pits for x in (p[0], p[2])})
    ys = sorted({y for p in pits for y in (p[1], p[3])})
    dug = 0.0
    for left, right in zip(xs, xs[1:]):
        row = [p for p in pits if p[0] <= left and p[2] >= right]
        for top, bottom in zip(ys, ys[1:]):
            dug += (right - left) * (bottom - top) * max((p[4] for p in row if p[1] <= top and p[3] >= bottom), default=0.0)
    out = sum(piles.volume(p["pile"]["dia"], p["pile"]["length"]) * len(p["piles"]) for p in parts if p.get("pile"))  # comes up with the auger
    return {"dug": dug, "back": max(dug - built, 0.0), "left": min(built, dug) + out}


def cost(q: dict[str, Any], rates: dict[str, float] | None = None) -> float:
    """Rupees for all of it. The page does the same sum with the user's own rates."""
    p = rates or q["rates"]
    return sum(k["concrete"] * (1 + p["spill"] / 100) * p["concrete"] + k["form"] * p["form"]
               + sum(s["kg"] for s in k["steel"]) * (1 + p["laps"] / 100) * p["steel"] for k in q["kinds"]) \
        + (q["bored"]["length"] * q["bored"]["rate"] if q.get("bored") else 0.0)
