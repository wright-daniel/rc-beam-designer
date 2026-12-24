"""
building_design.py

Designs every slab, beam, column and footing of a building.py building in
full, with the same code as the design pages, following the load down: slabs
and beams, then columns, then footings.

- The moments and shears of beams on columns, and all forces of columns and
  footings, come from the frame analysis in frame.py. Extra beams inside rooms
  are simple spans.
- One set of column bars runs the whole height. It is designed at the lowest
  storey, at the storey above where bending is largest for the load, and at the
  shortest one; the most steel and the closest ties are kept.
- Automatic sizes that do not pass are made bigger and the loads worked out
  again, until all pass or no usual size is left. Sizes chosen by the user are
  never changed, only judged.
- Where a frame resists earthquakes, each column is checked against the
  strength of the beams that meet it (IS 13920 Cl. 7.2.1), and its footing gets
  the forces the column hands on.
- Beams in the ground (tie_beams.py): plinth beams with the forces of the frame,
  all of them with the tie force where one is needed. Foundation tie beams go
  between footings, so none is left between two columns on a shared footing.
- Stairs (stairs.py) with the beam of their half-way landing. That beam makes two
  short columns out of each one it rests on, so these are also designed at half
  height, and keep their close ties from floor to floor.
- Footings that would touch are joined under one shared footing (foundations.py).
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
import foundations
import frame
import quantities
import stairs
import tie_beams
from load_path import from_column
from service import beam_service, column_footing_service, slab_service
from footing_shared import design_shared
from service.beam_service import FRAME_FIELDS, InputError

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
        r = building.loads(b)
        r["frame"] = frame.analyse(b, r)
        _loads[key] = r
        while len(_loads) > 40:
            _loads.popitem(last=False)
    return _loads[key]


# ---- The frame analysis as fields of the design pages ----

def _beam_form(m: dict[str, Any], forces: dict[str, float], ductile: bool) -> dict[str, Any]:
    return {**m["sendTrue"], "ductile": "yes" if ductile else "", "moments": "frame", **{field: max(round(forces[name], 2), 0.0 if name in ("reach", "me") else 0.1) for name, field in FRAME_FIELDS.items()}}


def _column_forms(b: dict[str, Any], r: dict[str, Any], c: dict[str, Any]) -> list[dict[str, Any]]:
    """The design page's fields for each storey that can decide the bars, lowest first."""
    storeys = r["frame"]["columns"][c["id"]]
    deep = max(r["tall"][:len(storeys)]) - c["height"]
    clear = [h - deep + (r["footDepth"] if k == 0 else 0.0) for k, h in enumerate(r["tall"][:len(storeys)])]
    side = c["size"] / 1000
    if {_way(t) for t in r["ties"] if t["kind"] == "plinth" and tuple(c["at"]) in (tuple(t["from"]), tuple(t["to"]))} == {"x", "y"}:
        clear[0] = max(clear[0] - r["footDepth"], r["footDepth"])  # held at the ground both ways
    text = lambda v: frame._up(v) if v > 0.05 else ""  # noqa: E731
    moment = lambda s: max(1.5 * (s[a + "Dead"] + s[a + "Live"]) + 1.2 * s["eq" + a.upper()] for a in "xy")  # noqa: E731
    pick = {0}
    if len(storeys) > 1:
        # Bending counts for more where little load presses on the column.
        pick.add(max(range(1, len(storeys)), key=lambda k: moment(storeys[k]) - 0.9 * storeys[k]["dead"] * 0.35 * side))
        if min(clear[1:]) < clear[0]:
            pick.add(min(range(1, len(storeys)), key=lambda k: clear[k]))
    out = []
    for k in sorted(pick):
        s = storeys[k]
        own = building.CONCRETE * side ** 2 * clear[k]
        dead = s["dead"] + (building.CONCRETE * side ** 2 * r["footDepth"] if k == 0 else 0.0)
        out.append({**{f: v for f, v in c["send"].items() if not f.startswith("eq")}, "height": round(clear[k], 2),
                    "ends": "sway" if r["frame"]["sway"]["moves"] else "fixed", "pDead": max(round(dead - own), 1), "pLive": round(s["live"]),
                    "mxDead": text(s["xDead"]), "mxLive": text(s["xLive"]), "myDead": text(s["yDead"]), "myLive": text(s["yLive"]),
                    "eqMode": "given", "eqBoth": "yes", "eqAxial": text(s["eqAxial"]), "eqMx": text(max(s["eqX"], 0.1)), "eqMy": text(max(s["eqY"], 0.1)),
                    "eqOrdinary": "" if c["send"]["ductile"] else "yes", "storey": s["level"]})
    half = [f for f in out if f["storey"] in _short(r).get(c["id"], ())]
    if half and c["send"]["ductile"]:  # the same strength at its ends over half the height is twice the shear
        out += [{**f, "height": max(round(f["height"] / 2, 2), 1)} for f in half]
    return out


def _footing_form(r: dict[str, Any], c: dict[str, Any]) -> dict[str, Any]:
    low = r["frame"]["columns"][c["id"]][0]
    text = lambda v: frame._up(v) if v > 0.05 else ""  # noqa: E731
    # Half of a moment at the top of a column reaches its fixed foot.
    return {**c["footing"]["send"], "pDead": round(max(c["footing"]["dead"] + low["dead"] - c["storeys"][0]["dead"], 1.0)), "pLive": round(low["live"]),
            "mxDead": text(low["xDead"] / 2), "mxLive": text(low["xLive"] / 2), "myDead": text(low["yDead"] / 2), "myLive": text(low["yLive"] / 2),
            "quake": "yes", "eqBoth": "yes", "eqAxial": text(low["eqAxial"]), "eqMx": text(low["baseX"]), "eqMy": text(low["baseY"])}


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
            if f.get("moments") == "frame":
                loads["analysis"] = {name: float(f[field]) for name, field in FRAME_FIELDS.items()}
            elif f["ductile"]:
                loads["earthquake"] = _quake(f)
        return {**out, "ductile": True} if f["ductile"] else out
    moments = {k: _n(f, k) for k in ("mxDead", "mxLive", "myDead", "myLive")}
    if kind == "column":
        out = {**material, "shape": "rect", "b": f["b"], "D": f["D"], "height": f["height"], "ends": f["ends"], "cover": 40, "pDead": f["pDead"], "pLive": f["pLive"], **moments}
        if f["ductile"]:
            out.update(ductile=True, beamStrength=_n(f, "beamStrength"))
        if f.get("eqMode") == "given":
            out["earthquake"] = _some({"mode": "given", "both": True, "ordinary": None if f["ductile"] else True,
                                       "axial": _n(f, "eqAxial"), "mx": _n(f, "eqMx"), "my": _n(f, "eqMy")})
        elif f["ductile"]:
            out["earthquake"] = _quake(f, True)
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


def _ties(t: dict[str, Any]) -> str:
    ends = t.get("confining")
    return f"{t['dia']} mm every {t['spacing']:g} mm" + (f", and every {ends['spacing']:g} mm over {building._up(ends['length'], 50):.0f} mm at both ends of a storey" if ends and ends["spacing"] > 0 else "")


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
                ("Ties", _ties(ties) if ties.get("spacing") else None)]
    else:
        use = max(r["soil"]["high"] / i["sbc"], 0.0)
        bars = [("Size", f"{r['L']:g} × {r['B']:g} mm, {r['D']:g} mm thick"), ("Bars along the length", r["alongL"].get("notation")), ("Bars across", r["alongB"].get("notation"))]
        out["base"], out["thick"] = (r["L"], r["B"]), r["D"]
    out["kg"] = {"beam": quantities.beam_steel, "slab": quantities.slab_steel, "column": quantities.column_steel, "footing": quantities.footing_steel}[kind](i, r)
    if kind == "column" and r.get("bars"):
        out["grid"] = [r["bars"]["nx"], r["bars"]["ny"], r["ties"]["legsY"], r["ties"]["legsX"]]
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
            out["steel"] = (r.get("bars") or {}).get("area") or 0.0
            ties = r.get("ties") or {}
            out["ties"] = ties.get("spacing") and (((ties.get("confining") or {}).get("spacing") or ties["spacing"]), ties["spacing"])
    except InputError as exc:
        out = {"verdict": "UNSAFE", "reason": exc.errors[0]["message"], "use": 0.0, "bars": [], "fails": []}
    _done[key] = out
    while len(_done) > KEEP:
        _done.popitem(last=False)
    return out


def _column_design(forms: list[dict[str, Any]], clock: Clock) -> tuple[dict[str, Any], dict[str, Any]]:
    """The storey that decides, with the closest ties of all."""
    all_ = [(form, _design("column", form, clock)) for form in forms]
    bad = [x for x in all_ if x[1]["verdict"] != "SAFE"]
    form, d = max(bad or all_, key=lambda x: x[1]["steel"] if x[1].get("steel") else 0.0)
    tight = min((x for _, x in all_ if x.get("ties")), key=lambda x: x["ties"], default=d)
    ties = next((x for x in tight["bars"] if x["label"] == "Ties"), None)
    bars = [ties if ties and x["label"] == "Ties" else x for x in d["bars"]]
    kg = {**d["kg"], "ties": tight["kg"]["ties"]} if d.get("kg") and tight.get("kg") else d.get("kg")
    return form, {**d, "bars": bars, "kg": kg, "use": max(x["use"] for _, x in all_), "hand": d.get("hand") if not bad else None}


def _close_ties(d: dict[str, Any]) -> dict[str, Any]:
    """A column with a landing half-way up: IS 13920 Cl. 8 asks for the close ties over its whole height."""
    pair = d.get("ties")
    if not pair:
        return d
    close, usual = pair
    text = lambda x: f"{x['text'].split(' every ')[0]} every {close:g} mm over the whole height, because a stair landing meets it half-way up"  # noqa: E731
    kg = d.get("kg") and {**d["kg"], "ties": {k: v * usual / close for k, v in d["kg"]["ties"].items()}}
    return {**d, "bars": [{**x, "text": text(x)} if x["label"] == "Ties" else x for x in d["bars"]], "kg": kg}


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
    sagging and one hogging. The larger of the two directions. Not asked for at a roof."""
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


def _shared_design(ids: tuple[str, ...], way: str, widest: int | None, forms: dict[str, dict[str, Any]], at: dict[str, tuple[float, float]], clock: Clock) -> dict[str, Any]:
    """One footing under these columns, as a base for foundations.py."""
    # The footing's length runs along the line, so for a line down the plan the two directions change places.
    turn = {} if way == "x" else {"colB": "colD", "colD": "colB", "mxDead": "myDead", "myDead": "mxDead", "mxLive": "myLive", "myLive": "mxLive"}
    along, across = (0, 1) if way == "x" else (1, 0)
    first = at[ids[0]][along]
    cols = []
    for name in ids:
        need = request("footing", forms[name])
        col = {turn.get(k, k): v for k, v in need.items() if k not in ("L", "B")}
        if way == "y" and col.get("earthquake"):
            col["earthquake"] = {{"mx": "my", "my": "mx"}.get(k, k): v for k, v in col["earthquake"].items()}
        cols.append({**col, "x": round(at[name][along] - first, 3), "y": round(at[name][across] - at[ids[0]][across], 3)})
    shared = {k: cols[0][k] for k in ("fck", "fy", "cover", "sbc", "depth")}
    asked = {**shared, "columns": cols, "widest": widest}
    key = "shared" + json.dumps(asked, sort_keys=True)
    if key not in _done:
        clock.check()
        _done[key] = _say_shared(design_shared(asked), shared["sbc"])
    d = _done[key]
    _done.move_to_end(key)
    start, L, B = d["start"] + first, d["base"][0] / 1000, d["base"][1] / 1000
    middle = at[ids[0]][across] + d["middle"]
    rect = (start, middle - B / 2, start + L, middle + B / 2) if way == "x" else (middle - B / 2, start, middle + B / 2, start + L)
    return {"columns": list(ids), "way": way, "rect": rect, "design": d}


def _say_shared(r: dict[str, Any], sbc: float) -> dict[str, Any]:
    bars = [("Size", f"{r['L']:g} × {r['B']:g} mm, {r['D']:g} mm thick"), ("Bottom bars along", r["bottom"]["notation"]), ("Top bars along", r["top"]["notation"]),
            ("Bottom bars across, under the columns", f"{r['side']['notation']}, over {r['side']['strip']:.0f} mm at each column"), ("Bottom bars across, elsewhere", r["rest"]["notation"])]
    return {"verdict": r["verdict"], "reason": r["verdictReason"], "use": r["soil"]["high"] / sbc, "bars": [{"label": a, "text": t} for a, t in bars], "fails": _failing(r["checks"]),
            "base": (r["L"], r["B"]), "start": r["start"], "middle": r["middle"], "kg": {r["barDia"]: r["steel"]}, "thick": r["D"]}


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


def _tie_design(b: dict[str, Any], r: dict[str, Any], t: dict[str, Any]) -> dict[str, Any]:
    """A beam in the ground, with the frame's forces if it is part of the frame."""
    cols = {tuple(c["at"]): c for c in r["columns"]}
    ends = [cols.get(tuple(t[k])) for k in ("from", "to")]
    clear = max(t["span"] - sum(c["size"] / 2000 for c in ends if c), 0.3)
    got = r["frame"]["ties"].get(t["id"])
    hang = 1.2 * max(t["ends"])
    if got:
        forces = {"sag": got["sagging"], "hog": got["hogging"], "shear": got["shear"], "hang": hang}
    else:
        m = 1.5 * t["full"] * t["span"] ** 2 / (8 if t["kind"] == "plinth" else 10)
        forces = {"sag": m, "hog": m, "shear": 1.5 * max(t["ends"]), "hang": hang}
    way = _way(t)
    axial = 0.0
    if t["axial"]:
        lowest = [r["frame"]["columns"][c["id"]][0] for c in ends if c]
        most = max((low["dead"] + low["live"] for low in lowest), default=0.0)
        axial = 1.5 * tie_beams.tie_force(r["frame"]["sway"]["directions"][way]["share"], most)
    goes_on = {tuple(o[k]) for o in r["ties"] if o is not t and _way(o) == way for k in ("from", "to")}
    d = tie_beams.design({
        "kind": t["kind"], "b": t["b"], "D": t["D"], "span": t["span"], "clear": clear, "column": min((c["size"] for c in ends if c), default=t["b"]),
        "ends": sum(tuple(t[k]) not in goes_on for k in ("from", "to")), **forces, "axial": axial,
        "fck": b.get("fck") or building.FCK, "fy": b.get("fy") or building.FY, "ductile": b["zone"] != "II" and t["kind"] == "plinth"})
    return {"verdict": d["verdict"], "reason": d["reason"], "use": d["use"], "bars": [{"label": a, "text": x} for a, x in d["bars"]], "fails": _failing(d["checks"]), "kg": d["kg"],
            "strengths": (d["strength"], d["strength"]), "forces": {**{k: round(v, 1) for k, v in forces.items()}, "axial": round(axial, 1)}}


def _stair_design(b: dict[str, Any], one: dict[str, Any], clock: Clock) -> tuple[dict[str, Any], dict[str, list[int]]]:
    """The slab of a stair on its hardest storey, and the beam of its half-way landing. With the sizes that must grow."""
    fck, fy = b.get("fck") or building.FCK, b.get("fy") or building.FY
    rows = [(k, stairs.design(k["geometry"], one["waist"], b["use"], fck, fy, k["above"])) for k in one["levels"]]
    level, worst = max(rows, key=lambda x: (x[1]["verdict"] == "UNSAFE", x[1]["verdict"] != "SAFE", x[1]["use"]))
    g = level["geometry"]
    grow: dict[str, list[int]] = {}
    fails = _failing(worst["checks"])
    steel_bad = {f["name"] for f in fails} - {"Headroom", "Steps", "Anchorage"}
    if steel_bad and one["waist"] < stairs.THICKEST:
        grow[one["id"]] = [one["waist"] + 10]
    out = {"verdict": worst["verdict"], "reason": worst["reason"], "use": worst["use"], "fails": fails}
    bars = [("Steps", f"{g['risers']} of {1000 * g['rise']:.0f} mm high and {1000 * g['tread']:.0f} mm deep, {g['width']:.2f} m wide")]
    if g["landing"]:
        bars.append(("Landing", f"{g['landing']:.2f} m deep"))
    bars += [("Slab under the steps", f"{one['waist']} mm thick"), *worst["bars"]]
    kg = {"levels": [r["kg"] for _, r in rows], "beam": {}}
    if one["landing"]:
        load, (wide, deep) = one["landing"], one["beam"]
        form = {"from": "loads", "span": building._r(load["span"]), "b": wide, "D": deep, "sectionType": "rectangular", "dead": building._r(load["dead"]), "live": building._r(load["live"]),
                "selfWeight": "yes", "torsion": "", "points": "0", "moments": "tables", "supportType": "simply_supported", "ductile": "", "supportWidth": 230, "fck": fck, "fy": fy}
        form, d = _beam_design(form, clock)
        text = {x["label"]: x["text"] for x in d["bars"]}
        bars.append(("Beam under the half-way landing", f"{wide} × {deep} mm, {text.get('Bottom bars', '')} at the bottom, {text.get('Top bars in the middle', '2-12 mm')} at the top, stirrups {text.get('Stirrups', '')}"))
        kg["beam"] = d.get("kg") or {}
        if d["verdict"] != "SAFE":
            out["fails"] = [*out["fails"], *({**f, "name": f"Landing beam: {f['name']}"} for f in d["fails"])]
            if out["verdict"] != "UNSAFE":
                out.update(verdict=d["verdict"], reason=f"The beam under the half-way landing: {d['reason']}")
            if deep < 700:
                grow[one["id"][:-1] + "l"] = [wide, deep + 50]
        out["use"] = max(out["use"], d["use"])
    first = one["levels"][0]
    if first["foot"]:
        pressure = max(building.ground(b)["sbc"], 50)
        bars.append(("Foot of the lowest flight", f"on its own strip of concrete in the ground, {stairs.foot(first['foot'], pressure) * 1000:.0f} mm wide and 300 mm deep"))
    return {**out, "bars": [{"label": a, "text": t} for a, t in bars], "kg": kg, "geometry": g}, grow


def _short(r: dict[str, Any]) -> dict[str, set[int]]:
    """Column -> the storeys where the beam of a half-way landing meets it."""
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    out: dict[str, set[int]] = {}
    for one in r["stairs"]:
        for col in one["corners"] if one["kind"] == "dog" else ():
            out.setdefault(name_at[tuple(col)], set()).update(k["level"] for k in one["levels"])
    return out


def _way(m: dict[str, Any]) -> str:
    return "x" if m["from"][1] == m["to"][1] else "y"


def _bigger(b: dict[str, Any], span: float, now: tuple[int, int], tries: int, choices=building.beam_choices) -> list[int] | None:
    sizes = choices(b, span)
    at = sizes.index(now) if now in sizes else len(sizes) - 1
    return list(sizes[min(at + 1 + tries // 3, len(sizes) - 1)]) if at < len(sizes) - 1 else None


def _all(b: dict[str, Any], clock: Clock, tries: int, last: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, list[int]]]:
    """One round: the loads, every part designed, and the automatic sizes that must grow."""
    r = _building_loads(b)
    parts: list[dict[str, Any]] = []
    grow: dict[str, list[int]] = {}

    def add(kind, name, mine, d, form, size, **more):
        parts.append({"id": name, "kind": kind, "mine": mine, "send": form, "size": size, **{k: v for k, v in d.items() if k not in ("strengths", "hand", "steel", "ties")}, **more})
        return d["verdict"] != "SAFE" and not mine

    for s in r["slabs"]:
        form, d = _slab_design(s["send"], clock)
        if add("slab", s["id"], r["slabMine"], d, form, f"{r['slab']} mm thick") and r["slab"] < 250 and {f["name"] for f in d["fails"]} - {"Top anchorage", "Anchorage"}:  # thicker does not help bars grip
            grow["slab"] = [r["slab"] + 10]
    for s in r["balconies"]:
        form, d = _slab_design(s["send"], clock)
        if add("balcony", s["id"], False, d, form, f"{s['D']} mm thick", storey=s["storey"]) and s["D"] < 300:
            grow[s["id"]] = [max(s["D"] + 10, *grow.get(s["id"], [0]))]
    ends: dict[tuple[int, int], list] = {}
    for m in r["beams"]:
        on_columns = "from" in m
        form, d = _beam_design(_beam_form(m, r["frame"]["beams"][m["id"]], b["zone"] != "II") if on_columns else m["send"], clock)
        if add("beam", m["id"], m["mine"], d, form, f"{m['b']} × {m['D']} mm") and (to := _bigger(b, m["span"], (m["b"], m["D"]), tries)):
            grow[m["id"]] = to
        if "from" in m and d.get("strengths"):
            for end, col in enumerate((m["from"], m["to"])):
                # A column has the beam's start on its right (or below), and its end on its left.
                ends.setdefault(tuple(col), []).append(("x" if m["from"][1] == m["to"][1] else "y", end, d["strengths"]))
    for one in r["stairs"]:
        d, more = _stair_design(b, one, clock)
        add("stair", one["id"], False, d, {}, f"{one['waist']} mm slab", title=stairs.KINDS[one["kind"]] + " stair")
        grow.update(more)
    ground: dict[tuple[int, int], list] = {}
    for t in r["ties"]:
        d = _tie_design(b, r, t)
        if add("tie", t["id"], t["mine"], d, {}, f"{t['b']} × {t['D']} mm", title=t["name"], why=t["why"]) and (to := _bigger(b, t["span"], (t["b"], t["D"]), tries, building.tie_choices)):
            grow[t["id"]] = to
        if t["kind"] == "plinth":
            for end, col in enumerate((t["from"], t["to"])):
                ground.setdefault(tuple(col), []).append((_way(t), end, d["strengths"]))
    if grow and not last:  # columns depend on the beams, so settle those first
        return r, parts, grow
    short = _short(r)
    for c in r["columns"]:
        strength = max(_beam_strength(c, ends) if len(c["storeys"]) > 1 else 0.0, _beam_strength(c, ground)) if c["send"]["ductile"] else 0.0
        forms = [{**form, "beamStrength": round(strength, 1) if strength else ""} for form in _column_forms(b, r, c)]
        form, d = _column_design(forms, clock)
        if c["id"] in short and c["send"]["ductile"]:
            d = _close_ties(d)
        if add("column", c["id"], c["mine"], d, form, f"{c['size']} × {c['size']} mm") and c["size"] < 900:
            grow[c["id"]] = [c["size"] + 50]
        foot = _footing_form(r, c)
        hand = d.get("hand")
        if hand:
            foot = {**foot, **{k: hand[k] for k in ("colBarDia", "colBars") if k in hand}}
        foot, f = _footing_design(foot, clock)
        size = next((x["text"].split(" mm")[0] + " mm" for x in f["bars"] if x["label"] == "Size"), "")
        parts.append({"id": f"{c['id']}/f", "kind": "footing", "mine": False, "send": foot, "size": size, **f,
                      **({} if hand else {"verdict": "DETAILING REQUIRED", "reason": f"Column {c['id']} must pass first, because its footing takes over the column's forces."})})
    if not grow or last:
        parts = _footings(b, r, parts, clock)
    if not grow and r["frame"]["sway"]["drift"] > frame.DRIFT_LIMIT:  # strong enough, but it moves too far sideways
        grow = {c["id"]: [c["size"] + 50] for c in r["columns"] if not c["mine"] and c["size"] < 900}
    return r, parts, grow


def _footings(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]], clock: Clock) -> list[dict[str, Any]]:
    """The footings side by side: shared ones where single ones would touch, and what still clashes. Fills r["bases"] and r["clashes"]."""
    lines = [[sum(gaps[:k]) for k in range(len(gaps) + 1)] for gaps in (b["xs"], b["ys"])]
    at = {c["id"]: (lines[0][c["at"][0]], lines[1][c["at"][1]]) for c in r["columns"]}
    single = {p["id"].split("/")[0]: p for p in parts if p["kind"] == "footing"}
    columns = {}
    for name, p in single.items():
        (x, y), size = at[name], p.get("base")
        if size is None:  # its input could not be designed at all
            size = (1000, 1000)
        columns[name] = {"at": (x, y), "base": {"columns": [name], "way": None, "design": p, "rect": (x - size[0] / 2000, y - size[1] / 2000, x + size[0] / 2000, y + size[1] / 2000)}}
    forms = {name: p["send"] for name, p in single.items()}
    bases = foundations.arrange(columns, lambda ids, way, widest: _shared_design(ids, way, widest, forms, at, clock), b.get("foot") or "auto")
    names = [("-".join((x["columns"][0], x["columns"][-1])) if len(x["columns"]) > 1 else x["columns"][0]) for x in bases]
    out = [p for p in parts if p["kind"] != "footing"]
    feet = []
    for name, x in zip(names, bases):
        if x["way"] is None:
            p = dict(x["design"])
        else:
            d = {k: v for k, v in x["design"].items() if k not in ("start", "middle")}
            waits = [k for k in x["columns"] if single[k]["reason"].startswith("Column ")]
            if waits and d["verdict"] == "SAFE":
                d = {**d, "verdict": "DETAILING REQUIRED", "reason": single[waits[0]]["reason"]}
            p = {"id": f"{name}/f", "kind": "footing", "mine": False, "size": f"{x['design']['base'][0]:g} × {x['design']['base'][1]:g} mm",
                 "send": {k: sum(forms[c][k] for c in x["columns"]) for k in ("pDead", "pLive")}, **d}
        feet.append({**p, "columns": x["columns"], "rect": [round(v, 3) for v in x["rect"]]})
    # Two columns on one footing cannot move apart.
    together = {name: n for n, x in enumerate(bases) for name in x["columns"]}
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    spare = {t["id"] for t in r["ties"] if t["kind"] == "tie" and not t["hand"] and together[name_at[tuple(t["from"])]] == together[name_at[tuple(t["to"])]]}
    r["ties"] = [t for t in r["ties"] if t["id"] not in spare]
    out = [p for p in out if p["id"] not in spare]
    r["clashes"] = []
    for g, i, j in foundations.clashes(bases):
        r["clashes"].append({"a": names[j], "b": names[i], "gap": round(g * 1000)})
        for one, other in ((i, names[j]), (j, names[i])):
            p = feet[one]
            p["fails"] = [*p["fails"], {"name": f"Clear gap to the footing of {other}", "status": "UNSAFE", "required": 1000 * foundations.CLEAR, "provided": round(g * 1000), "unit": "mm"}]
            if p["verdict"] == "SAFE":
                p["reason"] = f"It {'overlaps' if g < 0 else 'is too close to'} the footing of {other}, so the two cannot be built like this."
            p["verdict"] = "UNSAFE"
    return out + feet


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
    r["quantities"] = quantities.take_off(b, r, parts)
    r["cost"] = round(quantities.cost(r["quantities"]), -3)
    r["footConcrete"] = sum(p["base"][0] * p["base"][1] * p["thick"] for p in parts if p.get("base")) / 1e9
    area = lambda m, k: m[k][0] * m[k][1] if isinstance(m[k], (list, tuple)) else m[k] ** 2  # noqa: E731
    big = {m["id"] for m in r["beams"] if m["mine"] and m["b"] * m["D"] > 1.3 * area(m, "auto")} | {c["id"] for c in r["columns"] if c["mine"] and c["size"] ** 2 > 1.3 * c["auto"] ** 2}
    if r["slabMine"] and r["slab"] >= r["slabAuto"] + 30:
        big |= {s["id"] for s in r["slabs"]}
    for p in parts:
        p["state"] = {"SAFE": "ok", "DETAILING REQUIRED": "check"}.get(p["verdict"], "fail")
        p["big"] = p["id"] in big and p["state"] == "ok"
        p.pop("kg", None)
        p.pop("base", None)
        if p["kind"] == "footing" and p.get("thick"):
            # Heights in m from the ground, which is 0: the one depth the user gives is the underside of the footing.
            under = r["footDepth"]
            p["levels"] = {"top": round(p["thick"] / 1000 - under, 3), "bottom": -under, "bed": round(-under - foundations.BED, 3)}
    _levels(r, parts)
    return {"done": True, "loads": r, "parts": parts, "todo": _todo(b, r, parts)}


def _levels(r: dict[str, Any], parts: list[dict[str, Any]]) -> None:
    """Heights of the beams in the ground, m from the ground: plinth beams at the top, foundation ties just above the higher footing."""
    top = {name: p["levels"]["top"] for p in parts if p["kind"] == "footing" and p.get("levels") for name in p.get("columns") or []}
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    of = {p["id"]: p for p in parts if p["kind"] == "tie"}
    for t in r["ties"]:
        under = -t["D"] / 1000
        if t["kind"] == "tie":
            under = min(max(top.get(name_at[tuple(t[k])], -r["footDepth"]) for k in ("from", "to")), under)
        t["levels"] = of[t["id"]]["levels"] = {"top": round(under + t["D"] / 1000, 3), "bottom": round(under, 3)}


def _stair_todo(b, r, parts) -> list[dict[str, Any]]:
    mine = [p for p in parts if p["kind"] == "stair"]
    if not mine:
        return [{"name": "Stairs", "done": False, "text": "None on the plan. If the building has one, add it, because its opening and weight change the parts around it."}] if len(r["tall"]) > 1 else []
    bad = sum(p["state"] != "ok" for p in mine)
    text = f"{len(mine)} stair{'s' if len(mine) > 1 else ''}. " + (f"{bad} need attention." if bad else "The steps, slab and landing pass their own checks, and the parts that carry them are checked with their load.")
    if b["zone"] != "II":
        return [{"name": "Stairs", "done": False, "text": text + " A stair also acts as a brace in an earthquake, which is not worked out here. An engineer must check that."}]
    return [{"name": "Stairs", "done": not bad, "text": text}]


def _tie_todo(r, parts) -> dict[str, Any]:
    name = "Beams in the ground"
    loose = [t for t in r["untied"] if t["want"] and t["possible"]]
    if loose:
        t = loose[0]
        return {"name": name, "done": False, "text": f"{len(loose)} missing, such as between {building.node(*t['from'])} and {building.node(*t['to'])}. {t['why']}"}
    if not r["ties"]:
        return {"name": name, "done": True, "text": "None needed: no walls on the ground, and this zone and soil do not ask for ties."}
    count = [(sum(t["kind"] == k for t in r["ties"]), word) for k, word in (("plinth", "plinth beam"), ("tie", "foundation tie beam"))]
    text = " and ".join(f"{n} {word}{'s' if n > 1 else ''}" for n, word in count if n)
    ok = all(p["state"] == "ok" for p in parts if p["kind"] == "tie")
    return {"name": name, "done": ok, "text": f"{text}. {'All pass their own checks.' if ok else 'Some need attention.'}"}


def _sway_todo(sway) -> dict[str, Any]:
    limit = 1000 / (1000 * frame.DRIFT_LIMIT)
    worst = f"one part in {1 / sway['drift']:.0f} of a floor's height, and the limit is one in {limit:.0f} (IS 1893 Cl. 7.11.1)"
    if sway["drift"] > frame.DRIFT_LIMIT:
        return {"name": "Frame analysis of the whole building", "done": False, "text": f"Done, but the building moves too far sideways in an earthquake: {worst}. Use bigger columns or deeper beams."}
    if sway["twist"] > frame.TWIST_LIMIT:
        return {"name": "Frame analysis of the whole building", "done": False,
                "text": "Done, but the building twists: one side moves more than 1.5 times as far as the other (IS 1893 Table 5). Make the plan or the columns more even, or have an engineer check it."}
    return {"name": "Frame analysis of the whole building", "done": True, "text": f"All moments come from it. In an earthquake it moves at most {worst}."}


def _foot_todo(r, parts) -> dict[str, Any]:
    name = "Room between the footings"
    if r["clashes"]:
        c = r["clashes"][0]
        return {"name": name, "done": False, "text": f"{len(r['clashes'])} pair{'s' if len(r['clashes']) > 1 else ''} of footings would touch, such as {c['a']} and {c['b']}. "
                "Join them, use other columns, or have an engineer design a raft: one slab under the whole building."}
    joined = sum(len(p.get("columns") or []) > 1 for p in parts)
    return {"name": name, "done": True, "text": f"Every footing has at least {1000 * foundations.CLEAR:.0f} mm around it."
            + (f" {joined} footing{'s are' if joined > 1 else ' is'} shared by columns whose own footings would touch." if joined else "")}


def _todo(b, r, parts) -> list[dict[str, Any]]:
    """What a finished set of designs still does not cover."""
    source = r["ground"]["source"]
    bad = sum(p["state"] != "ok" for p in parts)
    return [
        {"name": "Loads", "done": True, "text": "Worked out for the plan as it is now."},
        {"name": "Every part", "done": not bad, "text": "All pass their own checks." if not bad else f"{bad} of {len(parts)} need attention."},
        _foot_todo(r, parts),
        _tie_todo(r, parts),
        *_stair_todo(b, r, parts),
        {"name": "Soil report", "done": source == "report",
         "text": {"report": "The soil strength is from your report.", "own": f"{r['ground']['sbc']:g} kN/m² was entered without a report. Get one before building.",
                  "assumed": f"{r['ground']['sbc']:g} kN/m² is only assumed. Get a soil report before building."}[source]},
        _sway_todo(r["frame"]["sway"]),
        {"name": "Loads not counted yet", "done": False,
         "text": "Water tanks, lifts and wind. If your building has them, an engineer must add them before it is built."},
        {"name": "Review by a structural engineer", "done": False, "text": "Needed before anything is built."},
    ]


def advice(kind: str, form: dict[str, Any]) -> dict[str, Any]:
    """How to make one part safe, or cheaper if it is safe already."""
    if kind in ("tie", "stair"):  # no design page of their own
        return {"suggestions": None, "economy": None}
    kind = "slab" if kind == "balcony" else kind
    full = ANSWER[kind](request(kind, form))
    return {"suggestions": full["suggestions"], "economy": full["economy"]}
