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
import stairs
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


def _rows(bbs: dict[str, Any] | None, share=lambda row: 1.0) -> Steel:
    out: Steel = {}
    for row in (bbs or {}).get("rows", []):
        _add(out, {row["dia"]: row["weight"]}, share(row))
    return out


# ---- Steel of one design, in the unit it is added up by ----

def beam_steel(i: dict[str, Any], r: dict[str, Any]) -> Steel:
    """kg in one span. The bars over a column belong half to the beam on each side."""
    one_end = sum(x["count"] for x in ((r.get("supportSection") or {}).get("topBars") or {}).get("layers") or [])
    bbs = build_beam_bbs(i, r)
    over = [row for row in (bbs or {}).get("rows", []) if row["description"].startswith("Top bars at support")]
    both = bool(one_end) and sum(row["count"] for row in over) > one_end
    return _rows(bbs, lambda row: 0.5 if both and row in over else 1.0)


def slab_steel(i: dict[str, Any], r: dict[str, Any]) -> Steel:
    """kg per square metre. The bars over a continuing edge belong half to the next slab."""
    area = i["lx"] * (i.get("ly") or 1.0)
    shared = ("Top bars over", "Tie bars")
    return {dia: kg / area for dia, kg in _rows(build_slab_bbs(i, r), lambda row: 0.5 if row["description"].startswith(shared) else 1.0).items()}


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


def footing_steel(i: dict[str, Any], r: dict[str, Any]) -> Steel:
    return _rows(build_footing_bbs(i, r))


# ---- The whole building ----

def _edge(b: dict[str, Any], cells: set[tuple[int, int]]) -> float:
    """m around the outside of these cells of the grid, holes included."""
    out = 0.0
    for i, j in cells:
        out += b["ys"][j] * (((i - 1, j) not in cells) + ((i + 1, j) not in cells))
        out += b["xs"][i] * (((i, j - 1) not in cells) + ((i, j + 1) not in cells))
    return out


def take_off(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    """Concrete in m3, shuttering in m2 and steel in kg by diameter, for each kind of part."""
    of = {(p["kind"], p["id"]): p for p in parts}
    kinds = {k: {"concrete": 0.0, "form": 0.0, "steel": {}} for k in ("slab", "beam", "column", "footing", "bed", "tie", "stair")}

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
    for s in r["slabs"]:
        if s.get("strip"):
            area = s["lx"] * s["ly"] * len(s["levels"])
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

    size = {tuple(c["at"]): c["size"] / 1000 for c in r["columns"]}
    for m in r["beams"]:
        floors, wide, below = len(m["levels"]), m["b"] / 1000, m["D"] / 1000 - slab
        ends = (size.get(tuple(m["from"]), 0.0) + size.get(tuple(m["to"]), 0.0)) / 2 if "from" in m else 2 * lip
        clear = max(m["span"] - ends, 0.0) * floors
        count("beam", clear * wide * below, clear * (wide + 2 * below), of["beam", m["id"]].get("kg") or {}, floors)
        kinds["slab"]["form"] -= clear * wide  # no slab shuttering where a beam is

    thick = {name: p["thick"] / 1000 for p in parts if p["kind"] == "footing" and p.get("thick") for name in p.get("columns") or [p["id"].split("/")[0]]}
    for c in r["columns"]:
        side, storeys = c["size"] / 1000, len(c["storeys"])
        run = sum(r["tall"][:storeys]) + r["footDepth"]
        clear = run - thick.get(c["id"], 0.0) - storeys * slab
        steel: Steel = {}
        k = of["column", c["id"]].get("kg")
        if k:
            _add(steel, {k["dia"]: k["perM"] * (run + storeys * k["lap"] + STARTER_LEG)})
            _add(steel, k["ties"], run)
        count("column", side ** 2 * clear, 4 * side * clear, steel)
        kinds["slab"]["form"] -= side ** 2 * storeys
    for p in parts:
        if p["kind"] == "footing" and p.get("base"):
            long, wide = p["base"]
            count("footing", long * wide * p["thick"] / 1e9, 2 * (long + wide) * p["thick"] / 1e6, p.get("kg") or {})
            long, wide = long / 1000 + 2 * BED_LIP, wide / 1000 + 2 * BED_LIP
            count("bed", long * wide * BED, 2 * (long + wide) * BED, {})

    for t in r["ties"]:
        ends = sum(size.get(tuple(t[k]), 0.0) for k in ("from", "to")) / 2
        clear, wide, deep = max(t["span"] - ends, 0.0), t["b"] / 1000, t["D"] / 1000
        count("tie", clear * wide * deep, clear * 2 * deep, of["tie", t["id"]].get("kg") or {})

    out = [{"kind": k, "concrete": v["concrete"], "form": max(v["form"], 0.0), "steel": [{"dia": d, "kg": kg} for d, kg in sorted(v["steel"].items())]}
           for k, v in kinds.items()]
    return {"kinds": out, "missing": sum(not p.get("kg") for p in parts),
            "rates": {"concrete": _concrete(b.get("fck") or building.FCK), "steel": STEEL_RATE, "form": FORM_RATE, "spill": SPILL, "laps": LAPS}}


def cost(q: dict[str, Any], rates: dict[str, float] | None = None) -> float:
    """Rupees for all of it. The page does the same sum with the user's own rates."""
    p = rates or q["rates"]
    return sum(k["concrete"] * (1 + p["spill"] / 100) * p["concrete"] + k["form"] * p["form"]
               + sum(s["kg"] for s in k["steel"]) * (1 + p["laps"] / 100) * p["steel"] for k in q["kinds"])
