"""
building_design.py

Designs every slab, beam, column and footing of a building.py building in
full, with the same code as the design pages, following the load down: slabs
and beams, then columns, then footings.

- Automatic sizes that do not pass are made bigger and the loads worked out
  again, until all pass or no usual size is left. Sizes chosen by the user are
  never changed, only judged.
- Where a frame resists earthquakes, each column is checked against the
  strength of the beams that meet it (IS 13920 Cl. 7.2.1), and its footing gets
  the forces the column hands on.
- Designs are kept by their inputs, so after a change only the parts it reaches
  are designed again. With a time limit the answer can be partial ("done" is
  false); asking again carries on from there.
"""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from typing import Any

import building
from load_path import from_column
from service import beam_service, column_footing_service, slab_service
from service.beam_service import InputError

KEEP = 3000
ROUNDS = 40
SLAB_BARS = ((8, 8), (10, 8), (12, 8), (12, 10), (16, 10))
RUN = {"slab": slab_service.run_design, "beam": beam_service.run_design, "column": column_footing_service.run_column, "footing": column_footing_service.run_footing}
ANSWER = {"slab": slab_service.design_response, "beam": beam_service.design_response, "column": column_footing_service.column_response,
          "footing": column_footing_service.footing_response}
_done: OrderedDict[str, Any] = OrderedDict()


_loads: OrderedDict[str, Any] = OrderedDict()


class OutOfTime(Exception):
    pass


class Clock:
    """Time for new designs. It starts at the first one, so every call gets something done."""

    def __init__(self, seconds: float | None):
        self.seconds, self.start = seconds, None

    def check(self) -> None:
        self.start = self.start or time.monotonic()
        if self.seconds is not None and time.monotonic() - self.start > self.seconds:
            raise OutOfTime


def _building_loads(b: dict[str, Any]) -> dict[str, Any]:
    key = json.dumps(b, sort_keys=True)
    if key not in _loads:
        _loads[key] = building.loads(b)
        while len(_loads) > 40:
            _loads.popitem(last=False)
    return _loads[key]


# ---- The form fields of a design page ("send") as a request to its service ----

def _n(f: dict[str, Any], k: str) -> float | None:
    v = f.get(k)
    return None if v in ("", None) else float(v)


def _some(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _quake(f: dict[str, Any], column: bool = False) -> dict[str, Any]:
    out = {"mode": "estimate", "zone": f["eqZone"], "soil": f["eqSoil"], "importance": _n(f, "eqImportance"), "storeys": f["eqStoreys"],
           "storeyHeight": f["eqStoreyHeight"], "bays": f["eqBays"], "frameSpacing": f["eqFrameSpacing"], "floorWeight": f["eqFloorWeight"]}
    return {**out, "both": True, "beamSpan": f["eqBeamSpan"], "position": f["eqPosition"]} if column else out


def request(kind: str, f: dict[str, Any]) -> dict[str, Any]:
    material = {"fck": f.get("fck", building.FCK), "fy": f.get("fy", building.FY)}
    if kind == "slab":
        out = {k: f[k] for k in ("lx", "ly", "D", "floorFinish", "liveLoad", "supportWidth")}
        out.update(material, cover=20, barDia=f.get("barDia", 8), distBarDia=f.get("distBarDia", 8))
        if f["type"] == "cantilever":
            return {**out, "cantilever": True}
        return {**out, "longEdges": int(f["longEdges"]), "shortEdges": int(f["shortEdges"])}
    if kind == "beam":
        loads: dict[str, Any] = {"dead": f["dead"], "live": f["live"], "selfWeight": True}
        if int(f["points"]):
            loads["points"] = [{"dead": f[f"p{k}Dead"], "live": f[f"p{k}Live"], "at": f[f"p{k}At"]} for k in range(1, int(f["points"]) + 1)]
        out = {**material, "b": f["b"], "D": f["D"], "cover": 30, "mainBarDia": 16, "span": f["span"], "supportWidth": f["supportWidth"], "supportType": f["supportType"], "loads": loads}
        out.update({k: int(f[k]) for k in ("stirrupLegs", "stirrupDia") if f.get(k)})
        if f["supportType"] == "continuous":
            loads["spanPosition"] = f["spanPosition"]
            if f["ductile"]:
                loads["earthquake"] = _quake(f)
        return {**out, "ductile": True} if f["ductile"] else out
    moments = {k: _n(f, k) for k in ("mxDead", "mxLive", "myDead", "myLive")}
    if kind == "column":
        out = {**material, "shape": "rect", "b": f["b"], "D": f["D"], "height": f["height"], "ends": f["ends"], "cover": 40, "pDead": f["pDead"], "pLive": f["pLive"], **moments}
        if f["ductile"]:
            out.update(ductile=True, earthquake=_quake(f, True), beamStrength=_n(f, "beamStrength"))
        return _some(out)
    out = {**material, "colShape": "rect", **{k: f[k] for k in ("colB", "colD", "colFck", "colBarDia", "colBars", "pDead", "pLive", "sbc", "depth")}, "cover": 50, **moments}
    out.update({k: f[k] for k in ("L", "B") if f.get(k)})
    if f.get("quake"):
        out["earthquake"] = _some({"axial": _n(f, "eqAxial"), "mx": _n(f, "eqMx"), "my": _n(f, "eqMy"), "both": bool(f.get("eqBoth"))})
    return _some(out)


# ---- One part ----

def _failing(checks: dict[str, Any], where: str = "") -> list[dict[str, Any]]:
    return [{"name": where + (c.get("shortName") or c["name"]), "status": c["status"], "required": c.get("required"), "provided": c.get("provided"), "unit": c.get("unit") or ""}
            for c in checks.values() if c["status"] in ("UNSAFE", "DETAILING REQUIRED")]


def _bars(sel: dict[str, Any] | None) -> str | None:
    return sel["notation"].replace("Ø", " mm").replace("×", "") if sel and sel.get("fits") else None


def _moment_use(section: dict[str, Any], need: float) -> float:
    have = (section.get("providedSection") or {}).get("muR")
    return need / have if have else 0.0


def _strengths(r: dict[str, Any]) -> tuple[float, float]:
    """Bending strength at the end of a beam: sagging (bottom bars) and hogging (top bars)."""
    top = (r.get("supportSection") or {}).get("providedSection") or {}
    return (r.get("providedSection") or {}).get("muR") or 0.0, top.get("muR") or 0.0


def _say(kind: str, i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any]:
    """What the building page shows of a design."""
    fails = _failing(r["checks"])
    out: dict[str, Any] = {"verdict": r["verdict"], "reason": r["verdictReason"]}
    if kind == "beam":
        sup = r.get("supportSection")
        if sup:
            fails += _failing(sup["checks"], "At the support: ")
        use = _moment_use(r, (r.get("loads") or {}).get("muSagging") or i["mu"])
        if sup:
            use = max(use, _moment_use(sup, sup["mu"]))
        links = (r.get("ductile") or {}).get("notation") or (r.get("detailingSummary") or {}).get("stirrups", {}).get("notation")
        bars = [("Bottom bars", _bars(r.get("tensionBars"))), ("Top bars in the middle", _bars(r.get("compressionBars")) or _bars(r.get("topBars"))),
                ("Top bars at the columns", _bars(sup["topBars"]) if sup else None), ("Stirrups", links)]
        out["strengths"] = _strengths(r)
    elif kind == "slab":
        use = max((s["mu"] / s["muR"] for s in r["strips"] if s.get("muR")), default=0.0)
        bars = [(s["label"], s["notation"]) for s in r["strips"]]
    elif kind == "column":
        use = r["use"]
        ties = r.get("ties") or {}
        bars = [("Bars", (r.get("bars") or {}).get("notation", "").replace("Ø", " mm").replace("×", "") or None),
                ("Ties", f"{ties['dia']} mm every {ties['spacing']:g} mm" if ties.get("spacing") else None)]
    else:
        use = max(r["soil"]["high"] / i["sbc"], 0.0)
        bars = [("Size", f"{r['L']:g} × {r['B']:g} mm, {r['D']:g} mm thick"), ("Bars along the length", r["alongL"].get("notation")), ("Bars across", r["alongB"].get("notation"))]
        out["base"] = (r["L"], r["B"])
    return {**out, "use": use, "bars": [{"label": a, "text": t.replace("Ø", " mm")} for a, t in bars if t], "fails": fails}


def _design(kind: str, form: dict[str, Any], clock: Clock) -> dict[str, Any]:
    """The design for these form fields, from memory if it was done before."""
    need = request(kind, form)
    key = kind + json.dumps(need, sort_keys=True)
    if key in _done:
        _done.move_to_end(key)
        return _done[key]
    clock.check()
    try:
        i, r = RUN[kind](need)
        out = _say(kind, i, r)
        if kind == "column":
            hand = from_column(i, r)
            out["hand"] = hand and hand["ways"][0]["set"]
    except InputError as exc:
        out = {"verdict": "UNSAFE", "reason": exc.errors[0]["message"], "use": 0.0, "bars": [], "fails": []}
    _done[key] = out
    while len(_done) > KEEP:
        _done.popitem(last=False)
    return out


def _slab_design(form: dict[str, Any], clock: Clock) -> tuple[dict[str, Any], dict[str, Any]]:
    """The smallest bars that pass, or the result with the usual ones."""
    first = None
    for main, other in SLAB_BARS:
        with_bars = {**form, "barDia": main, "distBarDia": other}
        d = _design("slab", with_bars, clock)
        if d["verdict"] == "SAFE":
            return with_bars, d
        first = first or (with_bars, d)
    return first


def _beam_strength(c: dict[str, Any], ends: dict[tuple[int, int], list[tuple[str, int, tuple[float, float]]]]) -> float:
    """kN.m: the beams at a joint of this column bending the same way round, one
    sagging and one hogging. The larger of the two directions. 0 at a roof."""
    if len(c["storeys"]) < 2:
        return 0.0
    best = 0.0
    for d in "xy":
        sides = {end: s for way, end, s in ends.get(tuple(c["at"]), []) if way == d}
        one, two = sides.get(0, (0.0, 0.0)), sides.get(1, (0.0, 0.0))
        best = max(best, one[0] + two[1], one[1] + two[0])
    return best


def _footing_design(form: dict[str, Any], clock: Clock) -> tuple[dict[str, Any], dict[str, Any]]:
    """On strong soil the smallest base can be too short for its bars, so a larger one is tried."""
    first = _design("footing", form, clock)
    size = first.get("base")
    if first["verdict"] != "SAFE" and size and {f["name"] for f in first["fails"]} <= {"Anchorage"}:
        gap = max(f["required"] - f["provided"] for f in first["fails"])
        short = building._up(min(size) + 2 * gap, 50)
        for more in (0, 100, 200):
            larger = {**form, "L": max(size[0], short + more), "B": max(size[1], short + more)}
            d = _design("footing", larger, clock)
            if d["verdict"] == "SAFE":
                return larger, d
    return form, first


def _beam_design(form: dict[str, Any], clock: Clock) -> tuple[dict[str, Any], dict[str, Any]]:
    """With more stirrup legs if two thin ones are not enough and the beam is wide enough for four."""
    first = _design("beam", form, clock)
    if first["verdict"] == "SAFE" or not any("hear" in f["name"] or "Stirrup" in f["name"] for f in first["fails"]):
        return form, first
    for legs, dia in ((2, 10), (4, 8), (4, 10)):
        if legs == 4 and form["b"] < 300:
            break
        more = {**form, "stirrupLegs": legs, "stirrupDia": dia}
        d = _design("beam", more, clock)
        if d["verdict"] == "SAFE":
            return more, d
    return form, first


def _bigger(b: dict[str, Any], span: float, now: tuple[int, int], tries: int) -> list[int] | None:
    sizes = building.beam_choices(b, span)
    at = sizes.index(now) if now in sizes else len(sizes) - 1
    return list(sizes[min(at + 1 + tries // 3, len(sizes) - 1)]) if at < len(sizes) - 1 else None


def _all(b: dict[str, Any], clock: Clock, tries: int, last: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, list[int]]]:
    """One round: the loads, every part designed, and the automatic sizes that must grow."""
    r = _building_loads(b)
    parts: list[dict[str, Any]] = []
    grow: dict[str, list[int]] = {}

    def add(kind, name, mine, d, form, size, **more):
        parts.append({"id": name, "kind": kind, "mine": mine, "send": form, "size": size, **{k: v for k, v in d.items() if k not in ("strengths", "hand")}, **more})
        return d["verdict"] != "SAFE" and not mine

    for s in r["slabs"]:
        form, d = _slab_design(s["send"], clock)
        if add("slab", s["id"], r["slabMine"], d, form, f"{r['slab']} mm thick") and r["slab"] < 250:
            grow["slab"] = [r["slab"] + 10]
    for s in r["balconies"]:
        form, d = _slab_design(s["send"], clock)
        if add("balcony", s["id"], False, d, form, f"{s['D']} mm thick", storey=s["storey"]) and s["D"] < 300:
            grow[s["id"]] = [max(s["D"] + 10, *grow.get(s["id"], [0]))]
    ends: dict[tuple[int, int], list] = {}
    for m in r["beams"]:
        form, d = _beam_design(m["send"], clock)
        if add("beam", m["id"], m["mine"], d, form, f"{m['b']} × {m['D']} mm") and (to := _bigger(b, m["span"], (m["b"], m["D"]), tries)):
            grow[m["id"]] = to
        if "from" in m and d.get("strengths"):
            for end, col in enumerate((m["from"], m["to"])):
                # A column has the beam's start on its right (or below), and its end on its left.
                ends.setdefault(tuple(col), []).append(("x" if m["from"][1] == m["to"][1] else "y", end, d["strengths"]))
    if grow and not last:  # columns depend on the beams, so settle those first
        return r, parts, grow
    for c in r["columns"]:
        strength = _beam_strength(c, ends) if c["send"]["ductile"] else 0.0
        form = {**c["send"], "beamStrength": round(strength, 1) if strength else ""}
        d = _design("column", form, clock)
        if add("column", c["id"], c["mine"], d, form, f"{c['size']} × {c['size']} mm") and c["size"] < 900:
            grow[c["id"]] = [c["size"] + 50]
        foot = c["footing"]["send"]
        hand = d.get("hand")
        if hand:
            foot = {**foot, **{k: hand[k] for k in ("quake", "eqAxial", "eqMx", "eqMy", "eqBoth", "colBarDia", "colBars") if k in hand}}
        foot, f = _footing_design(foot, clock)
        size = next((x["text"].split(" mm")[0] + " mm" for x in f["bars"] if x["label"] == "Size"), "")
        f = {k: v for k, v in f.items() if k != "base"}
        parts.append({"id": f"{c['id']}/f", "kind": "footing", "mine": False, "send": foot, "size": size, **f,
                      **({} if hand else {"verdict": "DETAILING REQUIRED", "reason": f"Column {c['id']} must pass first, because its footing takes over the column's forces."})})
    return r, parts, grow


def design(b: dict[str, Any], seconds: float | None = None) -> dict[str, Any]:
    """Every part of the building designed, with the loads that go with it."""
    clock = Clock(seconds)
    least: dict[str, list[int]] = {}
    try:
        for tries in range(ROUNDS):
            r, parts, grow = _all({**b, "least": least}, clock, tries)
            if not grow:
                break
            least = {**least, **grow}
    except OutOfTime:
        return {"done": False}
    if not any(p["kind"] == "column" for p in parts):  # still growing after the last round
        r, parts, _ = _all({**b, "least": least}, Clock(None), ROUNDS, last=True)
    area = lambda m, k: m[k][0] * m[k][1] if isinstance(m[k], (list, tuple)) else m[k] ** 2  # noqa: E731
    big = {m["id"] for m in r["beams"] if m["mine"] and m["b"] * m["D"] > 1.3 * area(m, "auto")} | {c["id"] for c in r["columns"] if c["mine"] and c["size"] ** 2 > 1.3 * c["auto"] ** 2}
    if r["slabMine"] and r["slab"] >= r["slabAuto"] + 30:
        big |= {s["id"] for s in r["slabs"]}
    for p in parts:
        p["state"] = {"SAFE": "ok", "DETAILING REQUIRED": "check"}.get(p["verdict"], "fail")
        p["big"] = p["id"] in big and p["state"] == "ok"
    return {"done": True, "loads": r, "parts": parts, "todo": _todo(b, r, parts)}


def _todo(b, r, parts) -> list[dict[str, Any]]:
    """What a finished set of designs still does not cover."""
    source = r["ground"]["source"]
    bad = sum(p["state"] != "ok" for p in parts)
    return [
        {"name": "Loads", "done": True, "text": "Worked out for the plan as it is now."},
        {"name": "Slabs, beams, columns and footings", "done": not bad, "text": "All pass their own checks." if not bad else f"{bad} of {len(parts)} need attention."},
        {"name": "Soil report", "done": source == "report",
         "text": {"report": "The soil strength is from your report.", "own": f"{r['ground']['sbc']:g} kN/m² was entered without a report. Get one before building.",
                  "assumed": f"{r['ground']['sbc']:g} kN/m² is only assumed. Get a soil report before building."}[source]},
        {"name": "Frame analysis of the whole building", "done": False, "text": "Not done by this app yet. Moments come from code tables and an estimate of the earthquake."},
        {"name": "Review by a structural engineer", "done": False, "text": "Needed before anything is built."},
    ]


def advice(kind: str, form: dict[str, Any]) -> dict[str, Any]:
    """How to make one part safe, or cheaper if it is safe already."""
    kind = "slab" if kind == "balcony" else kind
    full = ANSWER[kind](request(kind, form))
    return {"suggestions": full["suggestions"], "economy": full["economy"]}
