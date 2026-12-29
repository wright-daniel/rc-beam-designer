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
- Concrete walls round a lift (core_wall.py) stand on a raft, so a building with
  them always has one. They are made thicker until they pass.
- Beams in the ground (tie_beams.py): plinth beams with the forces of the frame,
  all of them with the tie force where one is needed. Foundation tie beams go
  between footings, so none is left between two columns on a shared footing.
- Stairs (stairs.py) with the beam of their half-way landing. That beam makes two
  short columns out of each one it rests on, so these are also designed at half
  height, and keep their close ties from floor to floor.
- A footing stands off its column's middle where the steady load leans, half as
  far as the moment asks for, because the ground gives a little and the moment is
  never exactly known. It is designed for both: the full moment and none.
- At a plot line it is kept narrow, or the column stands near its edge and a
  strap beam to the next column inside holds it level (footing_edge.py).
- Footings that would touch are joined under one shared footing (foundations.py).
- Designs are kept by their inputs, so after a change only the parts it reaches
  are designed again. With a time limit the answer can be partial ("done" is
  false); asking again carries on from there.
"""

from __future__ import annotations

import json
import math
import time
from collections import OrderedDict
from typing import Any

import bar_list
import basis
import bearing
import borehole
import ground_advice
import ground_view
import settle
import stand
import building
import column_design_rc
import core_beams
import core_wall
import footing_edge
import footing_pad
import earthquake as quake
import foundations
import frame
import quantities
import raft
import joints
import lift
import pile_raft
import piles
import stairs
import tank
import tie_beams
import torsion
import whole
from code_limits import _check
from cuts import cut, times, weigh
from database import get_development_length
from bar_detail import beam_detail, column_detail
from column_design_rc import breakdown, verdict as column_verdict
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
_grown: OrderedDict[str, dict[str, Any]] = OrderedDict()  # designs that were cut short: what _settled() keeps
SHORT = 2.5  # m; a beam this short is so stiff that a larger one can draw more moment than it gains


_loads: OrderedDict[str, Any] = OrderedDict()


class OutOfTime(Exception):
    pass


class Clock:
    """Time for new designs. It starts at the first one, so every call gets something done."""

    def __init__(self, seconds: float | None):
        self.seconds, self.start = seconds, None

    def check(self) -> None:
        if self.start is None:
            self.start = time.monotonic()
        elif self.seconds is not None and time.monotonic() - self.start > self.seconds:
            raise OutOfTime


def _building_loads(b: dict[str, Any]) -> dict[str, Any]:
    key = json.dumps(b, sort_keys=True)
    if key not in _loads:
        r = building.loads(b)
        r["springs"] = b.get("springs")
        r["frame"] = frame.analyse(b, r)
        _loads[key] = r
        while len(_loads) > 40:
            _loads.popitem(last=False)
    return _loads[key]


# ---- The frame analysis as fields of the design pages ----

def _beam_form(m: dict[str, Any], forces: dict[str, float], ductile: bool) -> dict[str, Any]:
    return {**m["sendTrue"], "ductile": "yes" if ductile else "", "moments": "frame", **{field: max(round(forces[name], 2), 0.0 if name in ("reach", "me") else 0.1) for name, field in FRAME_FIELDS.items()}}


def _column_forms(b: dict[str, Any], r: dict[str, Any], c: dict[str, Any], every: bool = False) -> list[dict[str, Any]]:
    """The design page's fields for each storey that can decide the bars, or for every storey, lowest first."""
    storeys = r["frame"]["columns"][c["id"]]
    deep = max(r["tall"][:len(storeys)]) - c["height"]
    clear = [h - deep + (r["footDepth"] if k == 0 else 0.0) for k, h in enumerate(r["tall"][:len(storeys)])]
    area, thin = c["b"] * c["D"] / 1e6, min(c["b"], c["D"]) / 1000
    if {_way(t) for t in r["ties"] if t["kind"] == "plinth" and tuple(c["at"]) in (tuple(t["from"]), tuple(t["to"]))} == {"x", "y"}:
        clear[0] = max(clear[0] - r["footDepth"], r["footDepth"])  # held at the ground both ways
    text = lambda v: frame._up(v) if v > 0.05 else ""  # noqa: E731
    moment = lambda s: max(1.5 * (s[a + "Dead"] + s[a + "Live"]) + 1.2 * s["eq" + a.upper()] for a in "xy")  # noqa: E731
    pick = {0}
    if len(storeys) > 1:
        # Bending counts for more where little load presses on the column.
        pick.add(max(range(1, len(storeys)), key=lambda k: moment(storeys[k]) - 0.9 * storeys[k]["dead"] * 0.35 * thin))
        if min(clear[1:]) < clear[0]:
            pick.add(min(range(1, len(storeys)), key=lambda k: clear[k]))
    out = []
    for k in range(len(storeys)) if every else sorted(pick):
        s = storeys[k]
        own = building.CONCRETE * area * clear[k]
        dead = s["dead"] + (building.CONCRETE * area * r["footDepth"] if k == 0 else 0.0)
        out.append({**{f: v for f, v in c["send"].items() if not f.startswith("eq")}, "height": round(clear[k], 2),
                    "ends": "sway" if r["frame"]["sway"]["moves"] else "fixed", "pDead": max(round(dead - own), 1), "pLive": round(s["live"]),
                    "mxDead": text(s["xDead"]), "mxLive": text(s["xLive"]), "myDead": text(s["yDead"]), "myLive": text(s["yLive"]),
                    "eqMode": "given", "eqBoth": "yes", "eqAxial": text(s["eqAxial"]), "eqMx": text(max(s["eqX"], 0.1)), "eqMy": text(max(s["eqY"], 0.1)), "eqMxWith": text(max(s["eqXWith"], 0.1)), "eqMyWith": text(max(s["eqYWith"], 0.1)),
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
            "quake": "yes", "eqBoth": "yes", "eqAxial": text(low["eqAxial"]), "eqMx": text(low["baseX"]), "eqMy": text(low["baseY"]),
            "eqMxWith": text(low["baseXWith"]), "eqMyWith": text(low["baseYWith"])}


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
            return {**out, "cantilever": True, "edgeLoad": f["edgeLoad"], "shake": f["shake"]}
        return {**out, "longEdges": int(f["longEdges"]), "shortEdges": int(f["shortEdges"])}
    if kind == "beam":
        loads: dict[str, Any] = {"dead": f["dead"], "live": f["live"], "selfWeight": True}
        if int(f["points"]):
            loads["points"] = [{"dead": f[f"p{k}Dead"], "live": f[f"p{k}Live"], "at": f[f"p{k}At"]} for k in range(1, int(f["points"]) + 1)]
        out = {**material, "b": f["b"], "D": f["D"], "cover": 30, "mainBarDia": 16, "span": f["span"], "supportWidth": f["supportWidth"], "supportType": f["supportType"], "loads": loads}
        if f.get("torsion"):
            loads["torsion"] = float(f["torsion"])
        out.update({k: int(f[k]) for k in ("stirrupLegs", "stirrupDia", "maxBarDia") if f.get(k)})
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
            out.update(ductile=True, beamStrength=_n(f, "beamStrength"), **_some({k: _n(f, k) for k in ("beamStrengthX", "beamStrengthY", "beamBarDia")}))
        out.update({k: f[k] for k in ("fixed", "moreSteel") if f.get(k)})
        if f.get("eqMode") == "given":
            out["earthquake"] = _some({"mode": "given", "both": True, "ordinary": None if f["ductile"] else True,
                                       "axial": _n(f, "eqAxial"), "mx": _n(f, "eqMx"), "my": _n(f, "eqMy"), "mxWith": _n(f, "eqMxWith"), "myWith": _n(f, "eqMyWith")})
        elif f["ductile"]:
            out["earthquake"] = _quake(f, True)
        return _some(out)
    out = {**material, "colShape": "rect", **{k: f[k] for k in ("colB", "colD", "colFck", "colBarDia", "colBars", "pDead", "pLive", "sbc", "depth")}, "cover": 50, **moments}
    out.update({k: f[k] for k in ("L", "B", "D", "offL", "offB") if f.get(k)})
    if f.get("quake"):
        out["earthquake"] = _some({"axial": _n(f, "eqAxial"), "mx": _n(f, "eqMx"), "my": _n(f, "eqMy"), "mxWith": _n(f, "eqMxWith"), "myWith": _n(f, "eqMyWith"), "both": bool(f.get("eqBoth"))})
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


def _beam_holds(i: dict[str, Any], r: dict[str, Any]) -> dict[str, float]:
    """What the bars and stirrups beside the columns can carry: moments in kN.m, shear in kN under steady loads and in an earthquake."""
    down, up = _strengths(r)
    s, ends = r.get("shear") or {}, r.get("ductile") or {}
    pitch = ends.get("endSpacing") or s.get("spacingAdopted")
    links = 0.87 * s["fyv"] * s["asv"] * s["d"] / pitch / 1000 if pitch and s.get("asv") else 0.0
    concrete = (s.get("tauC") or 0.0) * i["b"] * (s.get("d") or 0.0) / 1000
    steady, quake = links + concrete, links if ends else links + concrete  # IS 13920 Cl. 6.3.4: an earthquake leaves the shear of a ductile beam to its stirrups.
    if t := r.get("torsion"):  # IS 456 Cl. 41.3 and 41.4: what is left once the twist has taken its share
        need = torsion.stirrup_requirements(i, r, s["fyv"])
        left = 2.5 * max(links * need["d1"] / s["d"] - 1000 * t["tu"] / need["b1"], 0.0)
        down, up = max(down - t["mt"], 0.0), max(up - t["mt"], 0.0)
        steady, quake = min(max(steady - 1600 * t["tu"] / i["b"], 0.0), left), min(quake, left)
    return {"sagging": down, "hogging": up, "steady": steady, "quake": quake}


def _column_holds(i: dict[str, Any], t: dict[str, Any]) -> dict[str, float]:
    """Shear that the ties, and the concrete with no load pressing on it, can carry along each side, kN."""
    if not t.get("spacing"):
        return {"tie": t["dia"], **{k: 0.0 for k in ("linksX", "linksY", "concreteX", "concreteY")}}
    link = 0.87 * min(i["fy"], 415) * math.pi / 4 * t["dia"] ** 2 / t["spacing"]
    return {"tie": t["dia"], **{k: v for a, s in t["shear"].items() for k, v in ((f"links{a.upper()}", link * s["legs"] * s["d"] / 1000),
                                                                                (f"concrete{a.upper()}", s["tauC"] / s["delta"] * s["width"] * s["d"] / 1000))}}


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
                ("Top bars at the columns", _bars(sup["topBars"]) if sup else None), ("Side bars, on each side", f"{side['perFace']}-{side['dia']} mm" if (side := r.get("sideFaceBars")) else None), ("Stirrups", links)]
        out["strengths"] = _strengths(r)
        rows = lambda sel: [(x["count"], x["diameter"]) for x in (sel or {}).get("layers") or []]  # noqa: E731
        out["meets"] = {"top": rows((sup or {}).get("topBars")), "bottom": rows(r.get("tensionBars")), "link": (r.get("shear") or {}).get("stirrupDia") or 8}
        out["holds"] = _beam_holds(i, r)
        out["detail"] = beam_detail(i, r)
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
    out["cuts"] = {"beam": quantities.beam_cuts, "slab": quantities.slab_cuts, "column": quantities.column_cuts, "footing": quantities.footing_cuts}[kind](i, r)
    if kind == "column" and r.get("bars"):
        out["detail"] = column_detail(i, r)
        out["holds"] = {**{k: r["bars"][k] for k in ("dia", "count", "area", "nx", "ny")}, **_column_holds(i, r["ties"])}
        out["grid"] = [r["bars"]["ny"], r["bars"]["nx"], r["ties"]["legsX"], r["ties"]["legsY"]]  # as on the plan, where the depth D runs across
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


def _column_design(forms: list[dict[str, Any]], clock: Clock, storeys: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """One set of bars and ties for the whole column: the least of those chosen for the storeys that can decide (forms)
    that passes on every storey."""
    def through(bars: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        return [(form, _design("column", {**form, "fixed": bars}, clock)) for form in [*forms, *(f for f in storeys or [] if f not in forms)]]

    alone = [(form, _design("column", form, clock)) for form in forms]
    bad = [x for x in alone if x[1]["verdict"] != "SAFE"]
    if bad:
        form, d = max(bad, key=lambda x: x[1].get("steel") or 0.0)
        return form, {**d, "use": max(x["use"] for _, x in alone), "hand": None}
    tried = sorted(alone, key=lambda x: x[1]["steel"])
    for _ in range(4):
        found = None
        for form, d in tried:
            rows = through({k: d["holds"][k] for k in ("dia", "nx", "ny")})
            if all(x["verdict"] == "SAFE" for _, x in rows):
                found = form, d
                break
        if found:
            break
        # More steel for the storey that these bars do not suit.
        form = next(f for f, x in rows if x["verdict"] != "SAFE")
        more = _design("column", {**form, "moreSteel": d["steel"]}, clock)
        if more["verdict"] != "SAFE":
            break
        tried = [(form, more)]
    if not found:
        form, d = next(x for x in rows if x[1]["verdict"] != "SAFE")
        return form, {**d, "use": max(x["use"] for _, x in rows), "hand": None}
    form, bars = found[0], {k: found[1]["holds"][k] for k in ("dia", "nx", "ny")}
    thick = max(x["holds"]["tie"] for _, x in rows)
    if any(x["holds"]["tie"] != thick for _, x in rows):
        rows = through({**bars, "tie": thick})
    close, usual = (min(x["ties"][n] for _, x in rows) for n in (0, 1))
    if any(x["ties"] != (close, usual) for _, x in rows):
        rows = through({**bars, "tie": thick, "close": close, "usual": usual})
    d = next((x for f, x in rows if f is form), rows[0][1])
    return form, {**d, "use": max(x["use"] for _, x in rows)}


def _with_joint(b, r, c, near, forms, storeys, clock) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The column with bars that leave room for those of the beams, and the joint with these beams (joints.py)."""
    if c["send"]["ductile"] and near:
        thick = max((dia for m in near for k in ("top", "bottom") for _, dia in m[k]), default=0)
        forms, storeys = ([{**f, "beamBarDia": thick or ""} for f in some] for some in (forms, storeys))
    form, d = _column_design(forms, clock, storeys)
    row = {"id": c["id"], "level": None, "way": None, "faces": 0, "need": 0.0, "can": 0.0, "use": 0.0, "crowded": [], "open": d["verdict"] != "SAFE"}
    if d["verdict"] == "SAFE" and near:
        tight = joints.crowd(c, near, d["holds"])
        if tight:  # other bars, with at most a quarter more steel
            i = request("column", form)
            for lay in column_design_rc._layouts(i, d["holds"]["tie"]):
                if not 0.9 * d["steel"] <= lay["area"] <= 1.25 * d["steel"] or len(joints.crowd(c, near, {**d["holds"], **lay})) >= len(tight):
                    continue
                other = {"dia": lay["dia"], "nx": lay["nx"], "ny": lay["ny"]}
                rows = [_design("column", {**f, "fixed": other}, clock) for f in storeys]
                if any(x["verdict"] != "SAFE" for x in rows):
                    continue
                mine = [{**f, "fixed": other} for f in forms]
                form2, d2 = _column_design(mine, clock, [{**f, "fixed": other} for f in storeys])
                if d2["verdict"] == "SAFE" and len(left := joints.crowd(c, near, d2["holds"])) < len(tight):
                    form, d, tight = {k: v for k, v in form2.items() if k != "fixed"}, d2, left
                    if not tight:
                        break
        row["crowded"] = tight
        if tight:  # the least larger column in which these bars have room
            for more in (50, 100, 150, 200):
                big = {"b": c["b"] + more, "D": c["D"] + more}
                wider = lambda f: {**f, "b": f["b"] + more, "D": f["D"] + more}  # noqa: B023, E731
                _, d3 = _column_design([wider(f) for f in forms], clock, [wider(f) for f in storeys])
                if d3["verdict"] == "SAFE" and not joints.crowd({**c, **big}, near, d3["holds"]):
                    row["roomy"] = [big["b"], big["D"]]
                    break
    if c["send"]["ductile"] and near:
        got = joints.joint(c, near, r["tall"][:len(c["storeys"])], r["footDepth"], b.get("fck") or building.FCK, b.get("fy") or building.FY)
        if got:
            row.update(got)
            if got["use"] > 1.0005 and d["verdict"] == "SAFE":
                d = {**d, "verdict": "UNSAFE", "reason": joints.reason(c["id"], got), "fails": [*d["fails"], joints.check(got)]}
            d = {**d, "use": max(d["use"], got["use"])}
    return form, d, row


def _close_ties(d: dict[str, Any]) -> dict[str, Any]:
    """A column with a landing half-way up: IS 13920 Cl. 8 asks for the close ties over its whole height."""
    pair = d.get("ties")
    if not pair:
        return d
    close, usual = pair
    text = lambda x: f"{x['text'].split(' every ')[0]} every {close:g} mm over the whole height, because a stair landing meets it half-way up"  # noqa: E731
    kg = d.get("kg") and {**d["kg"], "ties": {k: v * usual / close for k, v in d["kg"]["ties"].items()}}
    cuts = [d["cuts"][0], *(times([c], usual / close)[0] for c in d["cuts"][1:])] if d.get("cuts") else []
    return {**d, "bars": [{**x, "text": text(x)} if x["label"] == "Ties" else x for x in d["bars"]], "kg": kg, "cuts": cuts, "detail": {**d["detail"], "usual": close, "close": None}}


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


def _push_ways(m: dict[str, Any], end: int, strengths: tuple[float, float]) -> list[tuple[str, int, tuple[float, float]]]:
    """The ways in which a beam bends the column at this end, the side it is on, and how strongly. A slanted one bends it both ways."""
    ways = m.get("slant") or {_way(m): 1.0}
    return [(d, end if share > 0 else 1 - end, tuple(abs(share) * v for v in strengths)) for d, share in ways.items()]


def _sides(m: dict[str, Any], end: int) -> list[tuple[str, int, float]]:
    """(way, side of the column, share) of this end, as in _push_ways."""
    return [(d, side, share) for d, side, (share, _) in _push_ways(m, end, (1.0, 1.0))]


def _beam_strength(c: dict[str, Any], ends: dict[tuple[int, int], list[tuple[str, int, tuple[float, float]]]]) -> tuple[float, float]:
    """kN.m: the beams at a joint of this column bending the same way round, one
    sagging and one hogging. Across the plan, and down it. Not asked for at a roof."""
    best = []
    for d in "xy":
        one, two = (tuple(sum(s[n] for way, end, s in ends.get(tuple(c["at"]), []) if way == d and end == side) for n in (0, 1)) for side in (0, 1))
        best.append(max(one[0] + two[1], one[1] + two[0]))
    return best[0], best[1]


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


def _cost(d: dict[str, Any]) -> float:
    return d["base"][0] * d["base"][1] * d["thick"] / 1e9 * footing_pad.CONCRETE_COST + sum((d.get("kg") or {}).values()) * footing_pad.STEEL_COST if d.get("base") else math.inf


def _moved(form: dict[str, Any], off: dict[str, float], steady: bool) -> dict[str, Any]:
    """The form with the middle of the footing off the column by these mm along x and y, and the moments about it.
    steady: towards the side the dead load presses, which takes its moment off again."""
    out = dict(form)
    for d, side in (("x", "L"), ("y", "B")):
        e = off[d] / 1000
        if not e:
            continue
        dead, live, quake_ = (_n(form, k) or 0.0 for k in (f"m{d}Dead", f"m{d}Live", f"eqM{d}"))
        by = form["pDead"] * e
        out[f"m{d}Dead"] = frame._up(max(abs(dead - by), by) if steady else dead + by)
        out[f"m{d}Live"] = frame._up(live + form["pLive"] * e)
        out[f"eqM{d}"] = frame._up(quake_ + (_n(form, "eqAxial") or 0.0) * e)
        if _n(form, f"eqM{d}With") is not None:
            out[f"eqM{d}With"] = frame._up(_n(form, f"eqM{d}With") + (_n(form, "eqAxial") or 0.0) * e)
        out["off" + side] = off[d]
    return out


def _leaning(form: dict[str, Any], first: dict[str, Any], low: dict[str, Any], clock: Clock) -> tuple[dict[str, Any], tuple[float, float]]:
    """(design, its middle from the column in m along x and y): off the middle if that is cheaper."""
    off = {d: min(50 * math.floor(abs(low["lean" + d.upper()]) / 4 / form["pDead"] * 20 + 1e-9), 300) for d in "xy"}  # half of the foot's moment, which is half of the top's
    if not any(off.values()):
        return first, (0.0, 0.0)
    form_ = _moved(form, off, True)
    _, d = _footing_design(form_, clock)
    if d["verdict"] != "SAFE" or (first["verdict"] == "SAFE" and _cost(d) > 0.99 * _cost(first)):
        return first, (0.0, 0.0)
    return {**d, "send": form_}, tuple(-math.copysign(off[k] / 1000, low["lean" + k.upper()]) for k in "xy")


def _limits(b: dict[str, Any], r: dict[str, Any], at: dict[str, tuple[float, float]]) -> list[float | None]:
    """Where the footings have to stop: left, top, right, bottom, in m on the plan."""
    out: list[float | None] = []
    half = {c["id"]: (c["b"] / 2000, c["D"] / 2000) for c in r["columns"]}
    for k, free in enumerate(b.get("edges") or [None] * 4):
        if free is None:
            out.append(None)
        elif k < 2:
            out.append(min(at[n][k] - half[n][k] for n in at) - free)
        else:
            out.append(max(at[n][k - 2] + half[n][k - 2] for n in at) + free)
    return out


def _over(rect, limits) -> dict[str, float]:
    """{"x": -1 or 1, "y": ...}: the ways in which a footing goes past a line. 2 if on both sides."""
    out = {}
    for k, d in enumerate("xy"):
        low, high = limits[k] is not None and rect[k] < limits[k] - 1e-6, limits[k + 2] is not None and rect[k + 2] > limits[k + 2] + 1e-6
        if low or high:
            out[d] = 2 if low and high else -1 if low else 1
    return out


def _room(at, limits, way: str) -> float:
    """m from a column to the nearer line on this way across the plan."""
    k = "xy".index(way)
    return min((math.inf if limits[k] is None else at[k] - limits[k]), (math.inf if limits[k + 2] is None else limits[k + 2] - at[k]))


def _at_line(b, r, name, form, over, limits, at, single, clock) -> dict[str, Any]:
    """The footing of a column beside a plot line, as a base for foundations.py, with its strap beams."""
    cols = {c["id"]: c for c in r["columns"]}
    me, here = cols[name], at[name]
    own = {"x": me["b"], "y": me["D"]}
    room = {d: _room(here, limits, d) for d in over}
    line = {d: sorted((c["at"]["xy".index(d)], c["id"]) for c in r["columns"] if c["at"][1 - "xy".index(d)] == me["at"][1 - "xy".index(d)]) for d in "xy"}
    next_to = {d: [n for g, n in line[d] if abs(line[d].index((g, n)) - line[d].index((me["at"]["xy".index(d)], name))) == 1] for d in "xy"}
    # First a narrow one with the column still in its middle.
    sides = {"x": "L", "y": "B"}
    held = {sides[d]: 50 * math.floor(v * 40 + 1e-9) for d, v in room.items()}
    for _ in range(2):
        if not all(held[sides[d]] >= own[d] + 200 for d in room):
            break
        _, d = _footing_design({**form, **held}, clock)
        if d["verdict"] != "SAFE" or max(d["base"]) > 2.5 * min(d["base"]):
            break
        rect = _rect(here, d["base"])
        more = _over(rect, limits)
        if more:  # longer the other way, it reaches the line there
            held.update({sides[w]: 50 * math.floor(_room(here, limits, w) * 40 + 1e-9) for w in more})
            continue
        if all(abs(at[n]["xy".index(w)] - here["xy".index(w)]) - d["base"]["xy".index(w)] / 1000 >= foundations.CLEAR for w in "xy" if w not in over for n in next_to[w]):
            return {"columns": [name], "way": None, "design": {**d, "line": "narrow", "send": {**form, **held}}, "rect": rect}
        break
    ways, held_by = {}, {}
    size_of = lambda n: (single[n].get("base") or (1000, 1000))  # noqa: E731
    for d, side in over.items():
        k = "xy".index(d)
        inside = [n for n in next_to[d] if (at[n][k] - here[k]) * side < 0]
        if side == 2 or not inside:
            return _stuck(name, single[name], here, "There is no column further inside to hold it with a strap beam. It needs a raft, or piles.")
        far = inside[0]
        span = abs(at[far][k] - here[k])
        # A column on the opposite line has its footing off its middle too.
        across = _over(_rect(at[far], size_of(far)), limits).get(d)
        low = r["frame"]["columns"][far][0]
        most = room[d] + (span / 2 - 0.05 if across else span - size_of(far)[k] / 2000 - foundations.CLEAR)
        share = r["frame"]["sway"]["directions"][d]["share"]
        loads_ = [r["frame"]["columns"][n][0] for n in (name, far)]
        ways[d] = {"c0": room[d], "span": span, "both": bool(across), "hold": 0.9 * low["dead"] - low["eqAxial"], "most": min(most, 5.0),
                   "axial": 1.5 * tie_beams.tie_force(share, max(x["dead"] + x["live"] for x in loads_)) if tie_beams.ties_needed(b["zone"], b.get("soilKind")) else 0.0}
        held_by[d] = far
    need = request("footing", form)
    beside = {d: min([abs(at[n]["xy".index(d)] - here["xy".index(d)]) for n in next_to[d]] or [5.0]) - foundations.CLEAR for d in "xy"}
    for d in "xy":  # the line can also limit the other direction without the footing having reached it
        k = "xy".index(d)
        if d not in ways:
            beside[d] = min(beside[d], 5.0, 2 * _room(here, limits, d))
        elif next_to[d]:
            ways[d]["most"] = min(ways[d]["most"], room[d] + abs(at[held_by[d]][k] - here[k]) / 2 - 0.05) if len(ways) > 1 else ways[d]["most"]
    asked = {"need": need, "ways": ways, "side": beside, "column": own}
    key = "edge" + json.dumps(asked, sort_keys=True)
    if key not in _done:
        clock.check()
        soil, rows = footing_pad._cases(need)
        plain = lambda group: [{"name": x["name"], "p": x["p"], "mx": abs(x["mx"]), "my": abs(x["my"])} for x in group]  # noqa: E731
        _done[key] = footing_edge.design({**{k: need[k] for k in ("fck", "fy", "cover", "sbc", "depth")}, **asked, "soil": plain(soil), "strength": plain(rows)})
    _done.move_to_end(key)
    d = _done[key]
    if d is None:
        return _stuck(name, single[name], here, "No footing fits between the plot line and the next one, even with a strap beam. It needs a raft, or piles.")
    rect = [0.0] * 4
    for k, w in enumerate("xy"):
        long = d["size"][w]
        if w in over:
            rect[k], rect[k + 2] = (limits[k], limits[k] + long) if over[w] < 0 else (limits[k + 2] - long, limits[k + 2])
        else:
            rect[k], rect[k + 2] = here[k] - long / 2, here[k] + long / 2
    bad = d["bad"]
    steep = [s["notation"] for s in d["slabs"].values()]
    x, y = round(d["size"]["x"] * 1000), round(d["size"]["y"] * 1000)
    said = {"verdict": "UNSAFE" if any(c["status"] == "UNSAFE" for c in bad) else "DETAILING REQUIRED" if bad else "SAFE",
            "reason": f"The footing with its strap beam does not pass: {', '.join(sorted({c['shortName'].lower() for c in bad}))}." if bad else "All checks satisfied.",
            "use": d["high"] / need["sbc"], "base": (x, y), "thick": d["thick"], "kg": d["kg"], "cuts": d["cuts"], "fails": _failing({str(k): c for k, c in enumerate(bad)}), "line": "strap", "asks": d["asks"], "form": "strap",
            "bars": [{"label": "Size", "text": f"{x} × {y} mm, {d['thick']} mm thick"}, {"label": "Bottom bars across the plan", "text": steep[0]}, {"label": "Bottom bars down the plan", "text": steep[1]},
                     *({"label": f"Strap beam to {held_by[w]}", "text": f"{s['b']} × {s['D']} mm, {s['design']['bars'][1][1]} at the top and at the bottom"} for w, s in d["straps"].items())]}
    straps = []
    for w, s in d["straps"].items():
        far = cols[held_by[w]]
        start, end = sorted((me, far), key=lambda c: c["at"])
        straps.append({"id": f"{start['id']}-{end['id']}/e", "kind": "strap", "name": tie_beams.NAMES["strap"], "hand": False, "mine": False, "from": start["at"], "to": end["at"], "b": s["b"], "D": s["D"], "auto": [s["b"], s["D"]],
                       "span": round(ways[w]["span"], 3), "even": 0.0, "full": 0.0, "dead": 0.0, "ends": [0.0, 0.0], "points": [], "axial": bool(ways[w]["axial"]),
                       "why": f"The footing of {name} stops at the plot line, so its column stands near the edge. This beam to {held_by[w]} keeps the footing from tipping. It must not rest on the ground: put 50 mm of loose sand or foam under it.",
                       "design": s})
    return {"columns": [name], "way": None, "design": said, "rect": tuple(rect), "straps": straps}


def _rect(at, base) -> tuple[float, float, float, float]:
    return (at[0] - base[0] / 2000, at[1] - base[1] / 2000, at[0] + base[0] / 2000, at[1] + base[1] / 2000)


def _stuck(name, p, at, why) -> dict[str, Any]:
    keep = {k: p[k] for k in ("use", "base", "thick", "kg", "cuts", "bars", "fails") if k in p}
    return {"columns": [name], "way": None, "rect": _rect(at, p.get("base") or (1000, 1000)), "design": {**keep, "verdict": "UNSAFE", "reason": why, "line": "stuck"}}


def _strap_part(t: dict[str, Any]) -> dict[str, Any]:
    d = t["design"]["design"]
    return {"id": t["id"], "kind": "tie", "mine": False, "send": {}, "size": f"{t['b']} × {t['D']} mm", "title": t["name"], "why": t["why"], "verdict": d["verdict"], "reason": d["reason"], "use": d["use"],
            "bars": [{"label": a, "text": x} for a, x in d["bars"]], "fails": _failing(d["checks"]), "kg": d["kg"], "cuts": d["cuts"], "detail": d["detail"],
            "forces": {"sag": 0.0, "hog": round(t["design"]["m"], 1), "shear": round(t["design"]["v"], 1), "hang": 0.0, "axial": 0.0}}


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
    if way == "y":  # the design's x runs along the line
        d = {**d, "asks": [{**one, "ways": {quake.OTHER.get(k, k): {**v, "case": quake.turned(v["case"])} for k, v in one["ways"].items()}} for one in d["asks"]]}
    return {"columns": list(ids), "way": way, "rect": rect, "design": d}


def _say_shared(r: dict[str, Any], sbc: float) -> dict[str, Any]:
    bars = [("Size", f"{r['L']:g} × {r['B']:g} mm, {r['D']:g} mm thick"), ("Bottom bars along", r["bottom"]["notation"]), ("Top bars along", r["top"]["notation"]),
            ("Bottom bars across, under the columns", f"{r['side']['notation']}, over {r['side']['strip']:.0f} mm at each column"), ("Bottom bars across, elsewhere", r["rest"]["notation"])]
    return {"verdict": r["verdict"], "reason": r["verdictReason"], "use": r["soil"]["high"] / sbc, "bars": [{"label": a, "text": t} for a, t in bars], "fails": _failing(r["checks"]),
            "base": (r["L"], r["B"]), "start": r["start"], "middle": r["middle"], "kg": weigh(r["cuts"]), "cuts": r["cuts"], "thick": r["D"], "asks": r["asks"], "form": "shared"}


def _slab_inputs(b: dict[str, Any], r: dict[str, Any], forms: dict[str, dict[str, Any]], limits: list[float | None]) -> dict[str, Any]:
    """What raft.py and pile_raft.py ask for."""
    cols, need = [], {}
    for c in r["columns"]:
        need = request("footing", forms[c["id"]])
        low, eq = r["frame"]["columns"][c["id"]][0], need.get("earthquake") or {}
        # A moment that leans the foot towards larger x presses there.
        sign = {k: math.copysign(1.0, -low["lean" + k.upper()]) for k in "xy"}
        push = _push(r, c["id"])
        cols.append({"id": c["id"], "at": list(c["at"]), "colB": c["b"], "colD": c["D"],
                     **{k: need[k] for k in ("colBarDia", "colBars", "colFck", "pDead", "pLive")},
                     **{f"{k}{load}": sign[k] * (need.get(f"m{k}{load}") or 0.0) for k in "xy" for load in ("Dead", "Live")},
                     "eqAxial": eq.get("axial") or 0.0, "eqX": eq.get("mx") or 0.0, "eqY": eq.get("my") or 0.0,
                     **{f"h{k}{load}": round((sign[k] if load != "Eq" else 1.0) * push[f"{k}{load}"], 3) for k in "xy" for load in ("Dead", "Live", "Eq")}})
    lines = [[round(sum(gaps[:k]), 4) for k in range(len(gaps) + 1)] for gaps in (b["xs"], b["ys"])]
    cols += [_core_on_raft(b, r, one, lines) for one in r["lifts"] if one["core"]]
    return {**{k: need[k] for k in ("fck", "fy", "cover", "sbc", "depth")}, "water": borehole.highest(b), "columns": cols, "xs": lines[0], "ys": lines[1],
            "rooms": sorted(map(list, building._heights(b))), "limits": limits}


def _push(r: dict[str, Any], name: str) -> dict[str, float]:
    """The sideways push at the foot of a column, kN: the moments at both ends over the height. The foot takes half of the top's."""
    low, high = r["frame"]["columns"][name][0], r["footDepth"] + r["tall"][0]
    push = {f"{k}{load}": 1.5 * low[f"{k}{load}"] / high for k in "xy" for load in ("Dead", "Live")}
    push.update({f"{k}{more}": (low[f"eq{k.upper()}{with_}"] + low[f"base{k.upper()}{with_}"]) / high for k in "xy" for more, with_ in (("Eq", ""), ("With", "With"))})
    return push


def _raft_design(b: dict[str, Any], r: dict[str, Any], forms: dict[str, dict[str, Any]], at: dict[str, tuple[float, float]], limits: list[float | None], clock: Clock) -> dict[str, Any] | None:
    """One slab under all columns, as a base for foundations.py. None if the plan does not allow the method."""
    asked = _slab_inputs(b, r, forms, limits)
    key = "raft" + json.dumps(asked, sort_keys=True)
    if key not in _done:
        clock.check()
        d = raft.design(asked)
        _done[key] = d and _say_raft(d, asked["sbc"])
    d = _done[key]
    _done.move_to_end(key)
    return d and _one_slab(r, d)


def _one_slab(r: dict[str, Any], d: dict[str, Any]) -> dict[str, Any]:
    shape = d["shape"]
    return {"columns": [c["id"] for c in r["columns"]], "way": "raft", "design": d,
            "rect": (min(s[0] for s in shape), min(s[1] for s in shape), max(s[2] for s in shape), max(s[3] for s in shape))}


def _block_design(b: dict[str, Any], r: dict[str, Any], ids: tuple[str, ...], forms: dict[str, dict[str, Any]], at: dict[str, tuple[float, float]], limits: list[float | None], clock: Clock, stop: list[float | None] | None = None) -> dict[str, Any] | None:
    """One pad under a few columns that stand close together but not in a line: a small raft (raft.py), as a base for foundations.py."""
    if stop:
        limits = [near if edge is None else edge if near is None else max(edge, near) if k < 2 else min(edge, near) for k, (edge, near) in enumerate(zip(limits, stop))]
    asked = _slab_inputs(b, {**r, "columns": [c for c in r["columns"] if c["id"] in ids], "lifts": []}, forms, limits)
    lines = [sorted({round(at[k][way], 4) for k in ids}) for way in (0, 1)]
    if min(map(len, lines)) < 2:
        return None
    cols = [{**c, "place": list(at[c["id"]]), "at": [lines[way].index(round(at[c["id"]][way], 4)) for way in (0, 1)]} for c in asked["columns"]]
    whole = [[p[way] for p in at.values()] for way in (0, 1)]
    asked.update(columns=cols, xs=lines[0], ys=lines[1], rooms=[[i, j] for i in range(len(lines[0]) - 1) for j in range(len(lines[1]) - 1)],
                 centre=[(min(w) + max(w)) / 2 for w in whole])
    load = [c["pDead"] + c["pLive"] for c in cols]
    middle = [sum(p * c["place"][way] for p, c in zip(load, cols)) / sum(load) for way in (0, 1)]
    best = None
    for reach in raft.REACH:
        # A pad of this size with its middle as near under the load as it can be, and 300 mm past every column line.
        rect = [0.0] * 4
        for way in (0, 1):
            low, high = lines[way][0], lines[way][-1]
            half = max((high - low) / 2 + reach, 0.05)
            to = min(max(middle[way], high + 0.3 - half), low - 0.3 + half)
            rect[way], rect[way + 2] = building._r(to - half), building._r(to + half)
        stop = [v if edge is None else max(v, edge) if k < 2 else min(v, edge) for k, (v, edge) in enumerate(zip(rect, limits))]
        one = {**asked, "limits": stop, "reaches": [2 * reach + 0.3]}
        key = "block" + json.dumps(one, sort_keys=True)
        if key not in _done:
            clock.check()
            d = raft.design(one)
            _done[key] = d and _say_block(d, asked["sbc"])
        d = _done[key]
        _done.move_to_end(key)
        if d is None:
            continue
        got = {"columns": list(ids), "way": "pad", "rect": tuple(d["rect"]), "design": d}
        score = (d["verdict"] != "SAFE", foundations.cost(got, asked["depth"]))
        if best is None or score < best[0]:
            best = (score, got)
    return best and best[1]


def _say_block(r: dict[str, Any], sbc: float) -> dict[str, Any]:
    (left, top, right, bottom), = r["shape"]
    said = _say_raft(r, sbc)
    long, wide = round(1000 * (right - left)), round(1000 * (bottom - top))
    return {**{k: v for k, v in said.items() if k not in ("shape", "area")}, "reason": said["reason"].replace("raft", "footing"), "bars": [{"label": "Size", "text": f"{long} × {wide} mm, {r['D']:g} mm thick"}, *said["bars"][1:]],
            "rect": [left, top, right, bottom], "base": (long, wide), "line": "pad", "form": "shared"}


def _pile_ground(b: dict[str, Any], sbc: float) -> dict[str, Any]:
    water = borehole.highest(b)
    s = piles.soil(b.get("soilKind"), sbc, water)
    if bores := borehole.every(b):
        around = []
        for one in bores:
            here = borehole.at(one["rows"], b["footDepth"])
            around.append({"type": "clay", "cu": here["cu"], "alpha": borehole.alpha(here["cu"])} if here and here["by"] == "cu" else {**s, **piles.soil(here["kind"], sbc, water)} if here and here["kind"] in piles.SAND else s)
        # The softest ground at the top bends the piles most.
        s = {"type": "layers", "bores": [one["rows"] for one in bores], "water": water, "near": max(around, key=lambda g: piles.sideways(g, 450, 15, 25)["y"])}
    return {**s, "aim": b.get("foot") == "aim", **{k: b[f] for k, f in (("pull", "pilePull"), ("push", "pilePush")) if b.get(f)}}


def _bored(b: dict[str, Any], r: dict[str, Any], dia: float, length: float) -> dict[str, Any]:
    """What each layer of the borehole gives one pile, and what the report leaves out."""
    bores = borehole.every(b)
    k, got = borehole.weakest([one["rows"] for one in bores], borehole.highest(b), dia / 1000, r["footDepth"], length)
    return {"name": bores[k]["name"], "of": len(bores), "layers": got["parts"], "end": round(got["end"], 1), "stop": got["stop"], "missing": borehole.missing(bores[k]["rows"], r["footDepth"], r["footDepth"] + length)}


def _known(b: dict[str, Any], r: dict[str, Any], one: dict[str, Any]) -> int:
    """kN that a pile of this size carries as far as the soil is known now."""
    fair = _pile_ground({**b, "foot": "pile"}, r["ground"]["sbc"])
    return round(piles.capacity(fair, one["dia"], one["length"], r["footDepth"])["safe"])


def _slab_on_piles(b: dict[str, Any], r: dict[str, Any], forms: dict[str, dict[str, Any]], limits: list[float | None], clock: Clock) -> dict[str, Any] | None:
    """One slab on piles, as a base for foundations.py with what the piles have in common. None if the plan does not allow it."""
    asked = {**_slab_inputs(b, r, forms, limits), "cover": piles.CAP_COVER + 25}  # the bars lie on the pile heads
    given = [b.get(k) for k in ("pileDia", "pileLength", "pileSafe")]
    key = "slab" + json.dumps([asked, _pile_ground(b, asked["sbc"]), given], sort_keys=True)
    if key not in _done:
        made = _done.setdefault(f"half {key}", {})
        d = pile_raft.design(asked, _pile_ground(b, asked["sbc"]), *given, clock.check, made)
        _done[key] = d and _say_slab(d)
        del _done[f"half {key}"]
    _done.move_to_end(key)
    d = _done[key]
    return d and {**_one_slab(r, d["part"]), "said": {**d["said"], "given": b.get("pileSafe") is not None, "slab": True}}


def _pile_design(b: dict[str, Any], r: dict[str, Any], forms: dict[str, dict[str, Any]], at: dict[str, tuple[float, float]], limits: list[float | None], clock: Clock) -> dict[str, Any]:
    """Piles with a cap under every column, as bases for foundations.py, and what they have in common."""
    cols = []
    for c in r["columns"]:
        need = request("footing", forms[c["id"]])
        soil, strength = piles.cases(need, _push(r, c["id"]))
        cols.append({"id": c["id"], "at": [round(v, 4) for v in at[c["id"]]], "sides": [c["b"], c["D"]], "soil": soil, "strength": strength,
                     **{k: need[k] for k in ("colB", "colD", "colFck", "colBarDia", "colBars", "fck", "fy", "depth")}})
    asked = [cols, _pile_ground(b, need["sbc"]), limits, *(b.get(k) for k in ("pileDia", "pileLength", "pileSafe"))]
    key = "pile" + json.dumps(asked, sort_keys=True)
    if key not in _done:
        made = _done.setdefault(f"half {key}", {})
        _done[key] = piles.design(cols, _pile_ground(b, need["sbc"]), limits, b.get("pileDia"), b.get("pileLength"), b.get("pileSafe"), clock.check, made)
        del _done[f"half {key}"]
    _done.move_to_end(key)
    d = _done[key]
    bases = [{"columns": [name], "way": None, "rect": f["rect"], "design": _say_piles(d, f)} for name, f in d["feet"].items()]
    return {"bases": bases, "said": {"dia": d["dia"], "length": d["length"], "safe": round(d["safe"]), "count": sum(f["n"] for f in d["feet"].values()),
                                     "given": b.get("pileSafe") is not None, "bad": d["bad"]}}


def _say_piles(d: dict[str, Any], f: dict[str, Any]) -> dict[str, Any]:
    g, u = f["cap"], f["under"]
    verdict, reason = column_verdict(breakdown(f["checks"], piles.GROUPS), "pile foundation")
    bars = [("Size", f"{g['L']:g} × {g['B']:g} mm cap, {g['D']:g} mm thick"), ("Piles", f"{f['layout']}, {d['dia']} mm wide and {d['length']:g} m long"),
            ("Bars in each pile", u["bars"]), ("Rings round them", u["rings"]),
            ("Bottom bars across the plan", g["sets"]["x"]["notation"]), ("Bottom bars down the plan", g["sets"]["y"]["notation"]), ("Top bars both ways", g["upper"]["notation"])]
    return {"verdict": verdict, "reason": reason, "use": max(u["most"] / d["safe"], 0.0) if d["safe"] else None, "bars": [{"label": a, "text": t} for a, t in bars], "fails": _failing(f["checks"]),
            "base": [g["L"], g["B"]], "thick": g["D"], "kg": g["kg"], "cuts": g["cuts"], "line": "pile", "asks": u["asks"], "form": "piles", "piles": f["piles"], "pile": {"dia": d["dia"], "length": d["length"], "most": round(u["most"]), "kg": u["kg"], "cuts": u["cuts"]}}


def _say_slab(d: dict[str, Any]) -> dict[str, Any]:
    u = d["under"]
    part = _say_raft(d, d["safe"])
    part["bars"][0]["text"] = f"{d['area']:.1f} m², {d['D']:g} mm thick, {d['reach']:g} m past the outer column lines where there is room"
    extra = [("Piles", f"{len(d['piles'])}, {d['dia']} mm wide and {d['length']:g} m long, in rows under the whole slab"), ("Bars in each pile", u["bars"]), ("Rings round them", u["rings"])]
    part["bars"][1:1] = [{"label": a, "text": t} for a, t in extra]
    part.update(form="pileRaft", use=max(u["most"] / d["safe"], 0.0), piles=d["piles"], pile={"dia": d["dia"], "length": d["length"], "most": round(u["most"]), "kg": u["kg"], "cuts": u["cuts"]})
    return {"part": part, "said": {"dia": d["dia"], "length": d["length"], "safe": round(d["safe"]), "count": len(d["piles"]), "bad": int(d["verdict"] != "SAFE")}}


def _core_on_raft(b, r, one, lines) -> dict[str, Any]:
    """The concrete walls of a lift as one more thing that stands on the raft."""
    plan, core = core_wall.on_plan(lift.well(b, one), one["end"], one["core"]["thick"]), one["core"]
    x1, y1, x2, y2 = plan["outer"]
    place = [round((x1 + x2) / 2, 4), round((y1 + y2) / 2, 4)]
    forces = r["frame"]["cores"][one["id"]][0]
    own = sum(core["own"])
    lean = [own * (plan["middle"][n] - place[n]) + core["hang"] * (plan["backAt"][n] - place[n]) for n in (0, 1)]
    moves = [core["live"] * (plan["backAt"][n] - place[n]) for n in (0, 1)]
    return {"id": one["id"], "walls": True, "place": place, "at": [min(range(len(ax)), key=lambda k: abs(ax[k] - v)) for ax, v in zip(lines, place)],
            "colB": round(1000 * (x2 - x1)), "colD": round(1000 * (y2 - y1)), "pDead": building._r(own + core["hang"]), "pLive": building._r(core["live"]),
            "xDead": building._r(lean[0]), "yDead": building._r(lean[1]), "xLive": building._r(moves[0]), "yLive": building._r(moves[1]), "eqAxial": 0.0,
            # The raft adds 30% of the other way itself, so this is the largest of one way.
            "eqX": building._r(max(f["mx"] for f in forces)), "eqY": building._r(max(f["my"] for f in forces))}


def _core_design(b: dict[str, Any], r: dict[str, Any], one: dict[str, Any], thick: float | None, joins: dict[str, Any]) -> dict[str, Any]:
    """The concrete walls round a lift, with the forces of the frame analysis. thick: of the raft, mm. joins: from _core_beams."""
    core = one["core"]
    plan = core_wall.on_plan(lift.well(b, one), one["end"], core["thick"])
    s, u = plan["section"], plan["along"]
    v = "y" if u == "x" else "x"
    count = len(core["own"])
    near = r["total"]["perArea"] * (s["B"] + 2 * s["H"]) * core_wall.NEAR
    storeys = [{"forces": [{"mu": f["m" + u], "mv": f["m" + v], "vu": f["v" + u], "vv": f["v" + v], "way": f.get("way")} for f in r["frame"]["cores"][one["id"]][k]],
                "dead": sum(core["own"][k:]) + core["hang"], "live": core["live"], "near": near * (count - k), "lean": (core["hang"] + core["live"]) * (s["v"] - s["t"] / 2)} for k in range(count)]
    d = core_wall.design({"wide": one["well"][0], "deep": one["well"][1], "thick": core["thick"], "tall": [r["tall"][0] + r["footDepth"], *r["tall"][1:count]], "up": one["up"], "storeys": storeys,
                          "fck": b.get("fck") or building.FCK, "fy": b.get("fy") or building.FY, "ductile": b["zone"] != "II", "raft": thick,
                          "jolt": quake.OTHER_WAY * quake.vertical(b["zone"], r["importance"])})
    low = r["frame"]["cores"][one["id"]][0]
    fails = _failing({**d["checks"], **joins["checks"]})
    alone = d["verdict"] != "SAFE"  # thicker walls help only then
    if not alone and fails:
        d.update(verdict="UNSAFE", reason=f"Where the lift walls meet the beams this does not pass: {', '.join(f['name'] for f in fails)}.")
    d["cuts"] = [*d["cuts"], *joins["cuts"]]
    d["kg"] = weigh(d["cuts"])
    bars = [{"label": a, "text": t} for a, t in (*d["bars"], *joins["bars"])]
    ways = r["frame"]["sway"]["directions"]
    bars.append({"label": "Share of the earthquake", "text": f"up to {100 * ways['x']['walls']:.0f}% across the plan and {100 * ways['y']['walls']:.0f}% down it"})
    return {**{k: d[k] for k in ("verdict", "reason", "use", "kg", "cuts", "concrete", "form", "zone", "ties", "upright", "ends", "level", "high", "ways")}, "along": u, "bars": bars, "fails": fails, "walls": alone,
            "wallsAt": [[round(x, 3) for x in w] for w in plan["walls"]], "wallThick": core["thick"],
            "forces": {"moment": round(max(max(f["mx"], f["my"]) for f in low)), "shear": round(max(max(f["vx"], f["vy"]) for f in low))}}


def _core_beams(b: dict[str, Any], r: dict[str, Any], one: dict[str, Any], strong: dict[str, tuple[float, float]], parts: list[dict[str, Any]]) -> dict[str, Any]:
    """The beam over the lift door, the frame beams that meet the walls, and the ties: checks, bars, steel, and beams that must grow."""
    fck, fy = b.get("fck") or building.FCK, b.get("fy") or building.FY
    core, count, slab = one["core"], len(one["core"]["own"]), r["slab"]
    left, top, right, bottom = lift.well(b, one)
    plan = core_wall.on_plan((left, top, right, bottom), one["end"], core["thick"])
    s, u = plan["section"], plan["along"]
    v = "y" if u == "x" else "x"
    rows = r["frame"]["cores"][one["id"]]
    most = lambda key: max(f[key] for storey in rows for f in storey)  # noqa: E731
    xs, ys = [0.0], [0.0]
    for gap in b["xs"]:
        xs.append(xs[-1] + gap)
    for gap in b["ys"]:
        ys.append(ys[-1] + gap)
    side = {tuple(c["at"]): {"x": c["b"] / 1000, "y": c["D"] / 1000} for c in r["columns"]}
    done = {p["id"]: p for p in parts if p["kind"] == "beam"}
    heavy = lambda form: 1.5 * (form["dead"] + form["live"] + building.CONCRETE * form["b"] * form["D"] / 1e6)  # noqa: E731
    checks: dict[str, dict[str, Any]] = {}
    bars, grow, steel = [], [], []

    # The beam along the front: the one that trims the opening, or the frame beam if the lift takes the whole room.
    front = {"top": bottom, "bottom": top, "left": right, "right": left}[one["end"]]
    across = (left + right) / 2 if u == "x" else (top + bottom) / 2
    x1, y1, x2, y2 = plan["outer"]
    trim = None
    meets = []
    for m in r["beams"]:
        if "from" not in m:
            if m["id"] == one["id"][:-1] + "s":
                trim = m
            continue
        (i, j), (p, q) = m["from"], m["to"]
        d = "x" if j == q else "y"
        line, a, z = (ys[j], xs[i], xs[p]) if d == "x" else (xs[i], ys[j], ys[q])
        low, high, from_, to = (y1, y2, x1, x2) if d == "x" else (x1, x2, y1, y2)
        half = m["b"] / 2000
        if d == u and abs(line - front) < 0.3 and a < across < z:
            trim = trim or m
        elif low - half < line < high + half and a < to and z > from_:
            # An end without a column rests on another beam.
            a, z = (at + way * side[tuple(end)][d] / 2 if tuple(end) in side else at for at, way, end in ((a, 1, m["from"]), (z, -1, m["to"])))
            # A wall that only reaches the column leaves the beam its own span, for which it is designed already.
            meets += [(m, round(length, 2)) for length in (from_ - a, z - to) if 0.05 < length < 0.95 * (z - a)]
    if trim:
        got = core_beams.door({"b": trim["b"], "D": trim["D"], "clear": one["well"][0], "storey": max(r["tall"][:count]), "section": s, "shear": most("v" + u),
                               "load": heavy(done[trim["id"]]["send"]), "fck": fck, "fy": fy})
        checks |= {f"door-{k}": c for k, c in got["checks"].items()}
        bars.append(("Beam over the door, on every floor", got["text"]))
        steel += times(got["cuts"], count)
        if any(c["status"] != "SAFE" for c in got["checks"].values()):
            grow.append(trim)
    worst = None
    for m, clear in meets:
        if m["id"] not in strong or clear < 0.3:  # so short a piece is cast solid between the wall and the column
            continue
        form = done[m["id"]]["send"]
        sag, hog = strong[m["id"]]
        got = core_beams.meeting({"b": m["b"], "D": m["D"], "clear": clear, "sagging": sag, "hogging": hog, "load": heavy(form), "dia": 12, "fck": fck, "fy": fy})
        steel += times(got["cuts"], count)
        bars.append((f"Beam {m['id']}, from the wall to the column", f"{got['legs']}-legged 10 mm hoops @ {got['gap']} mm c/c over all {clear:g} m, and its bars go {50 * math.ceil(get_development_length(fck, fy, 16) / 50)} mm into the wall"))
        if worst is None or got["shear"] / min(got["hold"], got["most"] * got["shear"] / got["tau"]) > worst[0]:
            worst = (got["shear"] / min(got["hold"], got["most"] * got["shear"] / got["tau"]), got, m["id"])
        if not got["ok"]:
            grow.append(m)
    if worst:
        got = worst[1]
        checks["meets"] = _check("Shear of the beams that meet the lift walls when they hinge (IS 13920 Cl. 6.3.3)", "Shear beside the lift walls", got["shear"], got["shear"] / worst[0], worst[0] <= 1, "kN", "≥", f"Worst in beam {worst[2]}.")
    for name, pull, walls in (("back wall", most("p" + u) / 2, 1), ("side walls", most("p" + v) / 2, 2)):
        got = core_beams.tie(pull / walls, slab, fck, fy)
        (n, dia) = got["bars"]
        checks[f"tie-{name}"] = _check(f"Steel that ties the floors to the {name}", f"Ties to the {name}", got["force"], got["strong"], got["strong"] >= got["force"], "kN", "≥")
        long = s["B"] if walls == 1 else s["H"]
        sides = 2 if walls == 1 else 1
        bars.append((f"Ties to the {name}, on every floor", f"{n}-{dia} mm extra along {'the wall' if walls == 1 else 'each wall'}, in the beam or the slab in line with it, running {got['past']:g} m past {'both ends' if sides == 2 else 'the door end'}, or to the last column if that is nearer"))
        steel.append(cut(f"Ties of the floors to the {name}", "Straight", dia, count * n * walls, long + sides * got["past"]))
    return {"checks": checks, "bars": bars, "cuts": steel, "grow": grow}


def _say_raft(r: dict[str, Any], sbc: float) -> dict[str, Any]:
    bars = [("Size", f"{r['area']:.1f} m², {r['D']:g} mm thick, {r['reach']:g} m past the outer column lines where there is room")]
    for k, name in (("x", "across the plan"), ("y", "down the plan")):
        s = r["sets"][k]
        same = s["columns"]["notation"] == s["between"]["notation"]
        bars += [(f"Bottom bars {name}", s["columns"]["notation"])] if same else [(f"Bottom bars {name}, along the columns", s["columns"]["notation"]), (f"Bottom bars {name}, between them", s["between"]["notation"])]
        bars.append((f"Top bars {name}", s["top"]["notation"]))
    return {"verdict": r["verdict"], "reason": r["verdictReason"], "use": r["soil"]["high"] / sbc, "bars": [{"label": a, "text": t} for a, t in bars], "fails": _failing(r["checks"]),
            "shape": r["shape"], "area": r["area"], "kg": weigh(r["cuts"]), "cuts": r["cuts"], "thick": r["D"], "line": "raft", "asks": r["asks"], "form": "raft"}


def _beam_design(form: dict[str, Any], clock: Clock) -> tuple[dict[str, Any], dict[str, Any]]:
    """With more stirrup legs if two thin ones are not enough and the beam is wide enough for four,
    and with thinner bars if the only thing wrong is that they have too little length to grip."""
    first = _design("beam", form, clock)
    if first["verdict"] != "SAFE" and {f["name"].removeprefix("At the support: ") for f in first["fails"]} == {"Dev Length (Bottom)"}:
        thick = max((dia for _, dia in first["meets"]["bottom"]), default=0)
        for dia in (25, 20, 16, 12):
            if dia < thick:
                more = {**form, "maxBarDia": dia}
                d = _design("beam", more, clock)
                if d["verdict"] == "SAFE":
                    return more, d
        return form, first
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


def _thin_bars(form: dict[str, Any], d: dict[str, Any], sides: list[float], clock: Clock) -> tuple[dict[str, Any], dict[str, Any]]:
    """With thinner bars where a column at an end is slim: its thinner side must be 20 beam bars (IS 13920 Cl. 7.1).
    Kept as it was if thin bars do not do. The column's own check then says so."""
    allowed = min(sides, default=1000) / joints.BARS_ACROSS
    thick = max((dia for k in ("top", "bottom") for _, dia in d["meets"][k]), default=0)
    if d["verdict"] != "SAFE" or thick <= allowed or allowed < 12:
        return form, d
    thin, d2 = _beam_design({**form, "maxBarDia": max(x for x in (12, 16, 20, 25, 32) if x <= allowed)}, clock)
    return (thin, d2) if d2["verdict"] == "SAFE" else (form, d)


def _too_thick(m: dict[str, Any], d: dict[str, Any], at_col: dict[tuple[int, int], dict[str, Any]]) -> bool:
    """The bars are too thick for a slim column whose size was chosen by hand. A deeper beam then takes thinner bars."""
    sides = [min(c["b"], c["D"]) for c in (at_col.get(tuple(m[k])) for k in ("from", "to")) if c and c["mine"]]
    thick = max((dia for k in ("top", "bottom") for _, dia in (d.get("meets") or {}).get(k, [])), default=0)
    return thick * joints.BARS_ACROSS > min((x for x in sides if x >= 12 * joints.BARS_ACROSS), default=9999)


def _tie_design(b: dict[str, Any], r: dict[str, Any], t: dict[str, Any]) -> dict[str, Any]:
    """A beam in the ground, with the frame's forces if it is part of the frame."""
    cols = {tuple(c["at"]): c for c in r["columns"]}
    ends = [cols.get(tuple(t[k])) for k in ("from", "to")]
    faces = [building.across(c, _way(t)) for c in ends if c]
    clear = max(t["span"] - sum(faces) / 2000, 0.3)
    got = r["frame"]["ties"].get(t["id"])
    hang = 1.2 * max(t["ends"])
    if got:
        forces = {"sag": got["sagging"], "hog": got["hogging"], "shear": got["shear"], "hang": hang}
    else:
        m = 1.5 * t["full"] * t["span"] ** 2 / (8 if t["kind"] == "plinth" else 10)
        forces = {"sag": m, "hog": m, "shear": 1.5 * max(t["ends"]), "hang": hang}
    way = _way(t)
    axial = 0.0
    shares = r["frame"]["sway"]["directions"]
    if t["axial"]:
        lowest = [r["frame"]["columns"][c["id"]][0] for c in ends if c]
        most = max((low["dead"] + low["live"] for low in lowest), default=0.0)
        axial = 1.5 * tie_beams.tie_force(shares[way]["share"] if way in shares else max(one["share"] for one in shares.values()), most)
    goes_on = {tuple(o[k]) for o in r["ties"] if o is not t and _way(o) == way for k in ("from", "to")}
    d = tie_beams.design({
        "kind": t["kind"], "b": t["b"], "D": t["D"], "span": t["span"], "clear": clear, "column": min(faces, default=t["b"]), "slim": min((min(c["b"], c["D"]) for c in ends if c), default=t["b"]),
        "ends": sum(tuple(t[k]) not in goes_on for k in ("from", "to")), **forces, "axial": axial,
        "fck": b.get("fck") or building.FCK, "fy": b.get("fy") or building.FY, "ductile": b["zone"] != "II" and t["kind"] == "plinth"})
    return {"verdict": d["verdict"], "reason": d["reason"], "use": d["use"], "bars": [{"label": a, "text": x} for a, x in d["bars"]], "fails": _failing(d["checks"]), "kg": d["kg"], "cuts": d["cuts"], "detail": d["detail"],
            "strengths": (d["strength"], d["strength"]), "meets": {"top": [(d["n"], d["dia"])], "bottom": [(d["n"], d["dia"])], "link": 8}, "forces": {**{k: round(v, 1) for k, v in forces.items()}, "axial": round(axial, 1)}}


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
    kg, cuts = {"levels": [r["kg"] for _, r in rows], "beam": {}}, {"levels": [r["cuts"] for _, r in rows], "beam": []}
    if one["landing"]:
        load, (wide, deep) = one["landing"], one["beam"]
        form = {"from": "loads", "span": building._r(load["span"]), "b": wide, "D": deep, "sectionType": "rectangular", "dead": building._r(load["dead"]), "live": building._r(load["live"]),
                "selfWeight": "yes", "torsion": "", "points": "0", "moments": "tables", "supportType": "simply_supported", "ductile": "", "supportWidth": 230, "fck": fck, "fy": fy}
        form, d = _beam_design(form, clock)
        text = {x["label"]: x["text"] for x in d["bars"]}
        bars.append(("Beam under the half-way landing", f"{wide} × {deep} mm, {text.get('Bottom bars', '')} at the bottom, {text.get('Top bars in the middle', '2-12 mm')} at the top, stirrups {text.get('Stirrups', '')}"))
        kg["beam"], cuts["beam"] = d.get("kg") or {}, d.get("cuts") or []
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
    return {**out, "bars": [{"label": a, "text": t} for a, t in bars], "kg": kg, "cuts": cuts, "geometry": g}, grow


def _lift_design(b: dict[str, Any], r: dict[str, Any], one: dict[str, Any]) -> dict[str, Any]:
    d = lift.design(one, r["tall"][0], b.get("fck") or building.FCK, b.get("fy") or building.FY, building.ground(b)["sbc"], borehole.highest(b))
    left, top, right, bottom = lift.well(b, one)
    x, y, wall = (left + right) / 2, (top + bottom) / 2, lift.PIT_WALL / 1000
    long, wide = right - left + 2 * wall, bottom - top + 2 * wall
    return {**{k: d[k] for k in ("verdict", "reason", "use", "kg", "cuts", "concrete", "form", "outer", "floor", "low")}, "fails": _failing(d["checks"]),
            "bars": [{"label": a, "text": "Concrete on the back and both sides, brick at the door. See the lift walls" if a == "Walls round the well" and one["core"] else t} for a, t in d["bars"]],
            "rect": [round(v, 3) for v in (x - long / 2, y - wide / 2, x + long / 2, y + wide / 2)]}


def _pits(r: dict[str, Any], parts: list[dict[str, Any]]) -> None:
    """Footings that would be in the way of a lift pit, and how deep they must go to pass under it."""
    for p in parts:
        if p["kind"] != "lift":
            continue
        left, top, right, bottom = p["rect"]
        low = -p["low"]
        hit = [f for f in parts if f["kind"] == "footing" and f.get("rect") and f.get("levels") and f["levels"]["top"] > low + 1e-6
               and f["rect"][0] < right and f["rect"][2] > left and f["rect"][1] < bottom and f["rect"][3] > top]
        p["levels"] = {"top": 0.0, "bottom": round(low + lift.BED, 3), "bed": round(low, 3)}
        if hit:
            p["needs"] = math.ceil((p["low"] + max(f["thick"] for f in hit) / 1000) * 10 - 1e-6) / 10
            names = [f["id"].split("/")[0] for f in hit]
            p["fails"] = [*p["fails"], {"name": "Footings below the lift pit, m deep", "status": "UNSAFE", "required": p["needs"], "provided": r["footDepth"], "unit": "m"}]
            p.update(verdict="UNSAFE", state="fail", reason=f"The lift pit and the footing{'s' if len(names) > 1 else ''} of {', '.join(names)} are in the same place. Put the footings {p['needs']:g} m deep, so that they lie under the pit.")


def _short(r: dict[str, Any]) -> dict[str, set[int]]:
    """Column -> the storeys where the beam of a half-way landing meets it."""
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    out: dict[str, set[int]] = {}
    for one in r["stairs"]:
        for col in one["corners"] if one["kind"] == "dog" else ():
            out.setdefault(name_at[tuple(col)], set()).update(k["level"] for k in one["levels"])
    return out


def _way(m: dict[str, Any]) -> str:
    if m.get("slant"):
        return "slant"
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
        parts.append({"id": name, "kind": kind, "mine": mine, "send": form, "size": size, **{k: v for k, v in d.items() if k not in ("strengths", "hand", "steel", "ties", "meets")}, **more})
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
    met_by: dict[tuple[int, int], list[dict[str, Any]]] = {}  # the bars of the beams at each column, for joints.py
    strong: dict[str, tuple[float, float]] = {}
    at_col = {tuple(c["at"]): c for c in r["columns"]}
    for m in r["beams"]:
        on_columns = "from" in m
        form, d = _beam_design(_beam_form(m, r["frame"]["beams"][m["id"]], b["zone"] != "II") if on_columns else m["send"], clock)
        if on_columns and b["zone"] != "II":
            form, d = _thin_bars(form, d, [min(at_col[k]["b"], at_col[k]["D"]) for k in (tuple(m["from"]), tuple(m["to"])) if k in at_col], clock)
        thick = on_columns and b["zone"] != "II" and not m["mine"] and _too_thick(m, d, at_col)
        if (add("beam", m["id"], m["mine"], d, form, f"{m['b']} × {m['D']} mm") or thick) and m["id"] not in b.get("slim", {}) and (to := _bigger(b, m["span"], (m["b"], m["D"]), tries)):
            grow[m["id"]] = to
        if "from" in m and d.get("strengths"):
            strong[m["id"]] = d["strengths"]
            for end, col in enumerate((m["from"], m["to"])):
                # A column has the beam's start on its right (or below), and its end on its left.
                ends.setdefault(tuple(col), []).extend(_push_ways(m, end, d["strengths"]))
                met_by.setdefault(tuple(col), []).extend(joints.meets(m, [k["level"] for k in m["levels"]], _sides(m, end), d["strengths"], d["meets"]))
    for one in r["stairs"]:
        d, more = _stair_design(b, one, clock)
        add("stair", one["id"], False, d, {}, f"{one['waist']} mm slab", title=stairs.KINDS[one["kind"]] + " stair")
        grow.update(more)
    joins: dict[str, dict[str, Any]] = {}
    for one in r["lifts"]:
        add("lift", one["id"], False, _lift_design(b, r, one), {}, f"{one['people']} people", title="Lift")
        if one["core"]:
            name, now = one["id"][:-1] + "w", one["core"]["thick"]
            joins[one["id"]] = _core_beams(b, r, one, strong, parts)
            for m in joins[one["id"]]["grow"]:
                if not m["mine"] and (to := _bigger(b, m["span"], (m["b"], m["D"]), tries)):
                    grow[m["id"]] = to
            d = _core_design(b, r, one, None, joins[one["id"]])
            if add("core", name, False, d, {}, f"{now} mm walls", title="Lift walls") and d["walls"] and now < core_wall.THICK[-1]:
                grow[name] = [core_wall.THICK[core_wall.THICK.index(now) + 1]]
    for one in r["tanks"]:
        d = tank.design(one, b.get("fck") or building.FCK, b.get("fy") or building.FY)
        add("tank", one["id"], False, {**{k: d[k] for k in ("verdict", "reason", "use", "kg", "cuts", "concrete", "form")}, "fails": _failing(d["checks"]), "bars": [{"label": a, "text": t} for a, t in d["bars"]]},
            {}, f"{one['litres']} litres", title="Water tank")
    ground: dict[tuple[int, int], list] = {}
    r["ties"] = [t for t in r["ties"] if t["kind"] != "strap"]  # they are found again with the footings
    for t in r["ties"]:
        d = _tie_design(b, r, t)
        thick = b["zone"] != "II" and t["kind"] == "plinth" and not t["mine"] and _too_thick(t, d, at_col)
        if (add("tie", t["id"], t["mine"], d, {}, f"{t['b']} × {t['D']} mm", title=t["name"], why=t["why"]) or thick) and (to := _bigger(b, t["span"], (t["b"], t["D"]), tries, building.tie_choices)):
            grow[t["id"]] = to
        if t["kind"] == "plinth":
            for end, col in enumerate((t["from"], t["to"])):
                ground.setdefault(tuple(col), []).extend(_push_ways(t, end, d["strengths"]))
                met_by.setdefault(tuple(col), []).extend(joints.meets(t, [0], _sides(t, end), d["strengths"], d["meets"]))
    if grow and not last:  # columns depend on the beams, so settle those first
        return r, parts, grow
    short, r["joints"] = _short(r), []
    for c in r["columns"]:
        met = [_beam_strength(c, on) for on in ((ends, ground) if len(c["storeys"]) > 1 else (ground,))] if c["send"]["ductile"] else [(0.0, 0.0)]
        strong = [max(v) for v in zip(*met)]
        joint = {"beamStrength": round(max(strong), 1) if max(strong) else ""}
        if max(strong) and c["b"] != c["D"]:  # each way has its own strength then
            joint |= {f"beamStrength{k}": max(round(v, 1), 1.0) for k, v in zip("XY", strong)}
        forms, storeys = ([{**form, **joint} for form in _column_forms(b, r, c, every)] for every in (False, True))
        near = met_by.get(tuple(c["at"]), [])
        form, d, meet = _with_joint(b, r, c, near, forms, storeys, clock)
        if c["id"] in short and c["send"]["ductile"]:
            d = _close_ties(d)
        if add("column", c["id"], c["mine"], d, form, f"{c['b']} × {c['D']} mm") and c["size"] < 900:
            grow[c["id"]] = [c["size"] + 50]
        foot = _footing_form(r, c)
        hand = d.get("hand")
        if hand:
            foot = {**foot, **{k: hand[k] for k in ("colBarDia", "colBars") if k in hand}}
        foot, f = _footing_design(foot, clock)
        size = next((x["text"].split(" mm")[0] + " mm" for x in f["bars"] if x["label"] == "Size"), "")
        parts.append({"id": f"{c['id']}/f", "kind": "footing", "mine": False, "send": foot, "size": size, **f,
                      **({} if hand else {"verdict": "DETAILING REQUIRED", "reason": f"Column {c['id']} must pass first, because its footing takes over the column's forces."})})
        r["joints"].append(meet)
    if not grow or last:
        parts = _footings(b, r, parts, clock, joins)
    if not grow and (r["frame"]["sway"]["drift"] > frame.DRIFT_LIMIT or r["frame"]["sway"]["wind"]["sway"] > frame.wind.SWAY_LIMIT):  # strong enough, but it moves too far sideways
        grow = {c["id"]: [c["size"] + 50] for c in r["columns"] if not c["mine"] and c["size"] < 900}
    return r, parts, grow


def _aim(r: dict[str, Any], bases: list[dict[str, Any]]) -> int:
    """kN that a pile must be shown to carry: the load on the one that carries most."""
    return 10 * math.ceil(max(x["design"]["pile"]["most"] for x in bases) / 10)


FEW = 3


def _few_sizes(bases: list[dict[str, Any]], forms, limits, clock: Clock) -> list[dict[str, Any]]:
    """The square pads in FEW sizes at most, each designed again at the size of the largest in its group.
    A group whose pads would then touch others, pass the plot line or not pass their checks keeps its sizes."""
    pads = [k for k, x in enumerate(bases) if x["way"] is None and len(x["columns"]) == 1 and x["design"].get("line") in (None, "lean") and x["design"].get("base") and x["design"]["verdict"] == "SAFE"]
    sizes = sorted({tuple(bases[k]["design"]["base"]) for k in pads}, key=lambda s: (s[0] * s[1], s))
    if len(sizes) <= FEW:
        return bases
    count = {s: sum(tuple(bases[k]["design"]["base"]) == s for k in pads) for s in sizes}
    big = lambda i, j: tuple(max(s[d] for s in sizes[i:j]) for d in (0, 1))  # noqa: E731
    extra = lambda i, j: sum(count[s] * (big(i, j)[0] * big(i, j)[1] - s[0] * s[1]) for s in sizes[i:j])  # noqa: E731
    best: dict[tuple[int, int], tuple[float, list[int]]] = {(0, 0): (0.0, [])}  # (sizes covered, groups): least added area, where the groups end
    for n in range(1, FEW + 1):
        for j in range(n, len(sizes) + 1):
            best[j, n] = min((best[i, n - 1][0] + extra(i, j), [*best[i, n - 1][1], j]) for i in range(n - 1, j) if (i, n - 1) in best)
    out, start = list(bases), 0
    for end in best[len(sizes), FEW][1]:
        group, size = [k for k in pads if tuple(bases[k]["design"]["base"]) in sizes[start:end]], big(start, end)
        start = end
        make = lambda k, thick: (form := {**forms[out[k]["columns"][0]], **(out[k]["design"].get("send") or {}), "L": size[0], "B": size[1], "D": thick}, _design("footing", form, clock))  # noqa: B023, E731
        made = {k: make(k, "") for k in group}
        if any(d["verdict"] != "SAFE" for _, d in made.values()):
            continue
        thick = max(d["thick"] for _, d in made.values())
        made = {k: v if v[1]["thick"] == thick else make(k, thick) for k, v in made.items()}
        then = list(out)
        for k, (form, d) in made.items():
            then[k] = {**out[k], "rect": _rect(((out[k]["rect"][0] + out[k]["rect"][2]) / 2, (out[k]["rect"][1] + out[k]["rect"][3]) / 2), size), "design": {**out[k]["design"], **d, "send": {**form, "D": thick}}}
        if all(d["verdict"] == "SAFE" and not _over(then[k]["rect"], limits) for k, (_, d) in made.items()) and len(foundations.clashes(then)) <= len(foundations.clashes(out)):
            out = then
    return out


def _footings(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]], clock: Clock, joins: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The footings side by side: shared ones where single ones would touch, and what still clashes. Fills r["bases"] and r["clashes"]."""
    lines = [[sum(gaps[:k]) for k in range(len(gaps) + 1)] for gaps in (b["xs"], b["ys"])]
    at = {c["id"]: (lines[0][c["at"][0]], lines[1][c["at"][1]]) for c in r["columns"]}
    single = {p["id"].split("/")[0]: p for p in parts if p["kind"] == "footing"}
    columns, edge = {}, []
    limits = r["plot"] = _limits(b, r, at)
    for name, p in single.items():
        size = p.get("base") or (1000, 1000)  # or its input could not be designed at all
        d, off = _leaning(p["send"], p, r["frame"]["columns"][name][0], clock) if p.get("base") else (p, (0.0, 0.0))
        middle = lambda o: (at[name][0] + o[0], at[name][1] + o[1])  # noqa: E731, B023
        rect = _rect(middle(off), d.get("base") or size)
        if any(off) and _over(rect, limits):
            d, rect = p, _rect(at[name], size)
        over = _over(rect, limits)
        if over:
            edge.append(_at_line(b, r, name, p["send"], over, limits, at, single, clock))
        else:
            columns[name] = {"at": at[name], "base": {"columns": [name], "way": None, "rect": rect,
                             "design": d if d is p else {**p, **{k: d[k] for k in ("verdict", "reason", "use", "bars", "fails", "base", "thick", "kg")}, "line": "lean", "send": {**p["send"], **d["send"]}}}}
    forms = {name: p["send"] for name, p in single.items()}
    asked = b.get("foot") or "auto"
    cores = [one for one in r["lifts"] if one["core"]]
    if cores:  # they would turn over on a footing of their own
        asked = "slab" if asked in ("pile", "aim") else "raft"
    bored = _pile_design(b, r, forms, at, limits, clock) if asked in ("pile", "aim") else None
    bases = bored["bases"] if bored else foundations.arrange(columns, lambda ids, way, widest: _shared_design(ids, way, widest, forms, at, clock), asked,
                                                                        lambda ids, stop: _block_design(b, r, ids, forms, at, limits, clock, stop), r["footDepth"]) if columns and asked not in ("raft", "slab") else [c["base"] for c in columns.values()]
    bases = [*bases, *(() if bored else edge)]
    if b.get("footSizes") == "few" and not bored:
        bases = _few_sizes(bases, forms, limits, clock)
    r["raft"] = None
    r["piles"] = bored and bored["said"]
    if r["piles"] and b.get("foot") == "aim":
        r["piles"].update(aim=_aim(r, bases), known=_known(b, r, r["piles"]))
    if r["piles"] and borehole.every(b):
        r["piles"]["bored"] = _bored(b, r, r["piles"]["dia"], r["piles"]["length"])
    # A footing that only waits for its column to pass does not ask for another kind of foundation.
    waits = {name for name, p in single.items() if p["reason"].startswith("Column ")}
    trouble = [x for x in bases if x["design"]["verdict"] != "SAFE" and not (len(x["columns"]) == 1 and x["columns"][0] in waits and not x["design"]["fails"])]
    if asked == "slab" or (bored and (trouble or foundations.clashes(bases) or any(_over(x["rect"], limits) for x in bases))):
        # Caps that touch become one slab over all the piles.
        one = _slab_on_piles(b, r, forms, limits, clock)
        if one and (asked == "slab" or one["design"]["verdict"] == "SAFE"):
            bases, r["raft"], r["piles"], bored = [one], "piles", one.pop("said"), None
            if b.get("foot") == "aim":
                r["piles"].update(aim=_aim(r, bases), known=_known(b, r, r["piles"]))
            if borehole.every(b):
                r["piles"]["bored"] = _bored(b, r, r["piles"]["dia"], r["piles"]["length"])
            edge = []
    elif asked == "raft" or (asked == "auto" and (trouble or foundations.clashes(bases))):
        one = _raft_design(b, r, forms, at, limits, clock)
        if one and (asked == "raft" or one["design"]["verdict"] == "SAFE"):
            bases = [one]
            r["raft"] = "walls" if cores else "asked" if asked == "raft" else "needed"
        elif asked == "raft":
            r["raft"] = "impossible"
    straps = {t["id"]: t for x in (() if bored else edge) for t in x.get("straps", [])}
    names = [("-".join((x["columns"][0], x["columns"][-1])) if len(x["columns"]) > 1 else x["columns"][0]) for x in bases]
    out = [p for p in parts if p["kind"] != "footing"]
    feet = []
    for name, x in zip(names, bases):
        if x["way"] is None:
            p = {**single[name], **x["design"]}
            if single[name]["reason"].startswith("Column ") and p["verdict"] == "SAFE":
                p.update(verdict="DETAILING REQUIRED", reason=single[name]["reason"])
            p["size"] = f"{p['base'][0]:g} × {p['base'][1]:g} mm" if p.get("base") else p["size"]
        else:
            d = {k: v for k, v in x["design"].items() if k not in ("start", "middle", "rect")}
            if x["way"] == "raft":
                d["shape"] = [[round(v, 3) for v in one] for one in d["shape"]]
            wait = [k for k in x["columns"] if k in waits]
            if wait and d["verdict"] == "SAFE":
                d = {**d, "verdict": "DETAILING REQUIRED", "reason": single[wait[0]]["reason"]}
            p = {"id": f"{name}/f", "kind": "footing", "mine": False, "size": f"{x['design']['thick']:g} mm thick" if x["way"] == "raft" else f"{x['design']['base'][0]:g} × {x['design']['base'][1]:g} mm",
                 "send": {k: sum(forms[c][k] for c in x["columns"]) for k in ("pDead", "pLive")}, **d}
        if _over(x["rect"], limits) and p["verdict"] == "SAFE":
            p["fails"] = [*p["fails"], {"name": "Room up to the plot line", "status": "UNSAFE", "required": None, "provided": None, "unit": ""}]
            p.update(verdict="UNSAFE", reason="The cap over these piles goes past the plot line. Use a raft, or move the columns further in." if bored else "This footing goes past the plot line. Use a raft, piles, or other columns.")
        if r["piles"] and b.get("foot") == "aim" and p["verdict"] == "SAFE":
            p.update(verdict="DETAILING REQUIRED", estimate=True, reason=f"Estimate: it holds only if a pile test shows that each pile safely carries {_aim(r, bases):g} kN.")
        feet.append({**p, "columns": x["columns"], "rect": [round(v, 3) for v in x["rect"]]})
        if len(x["columns"]) == 1:
            feet[-1]["off"] = [round(1000 * ((x["rect"][k] + x["rect"][k + 2]) / 2 - at[name][k])) for k in (0, 1)]
            low = r["frame"]["columns"][name][0]
            feet[-1]["lean"] = [round(1000 * abs(low["lean" + k]) / 2 / max(p["send"]["pDead"], 1)) for k in "XY"]
    # Two columns on one footing cannot move apart.
    together = {name: n for n, x in enumerate(bases) for name in x["columns"]}
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    spare = {t["id"] for t in r["ties"] if t["kind"] == "tie" and not t["hand"] and together[name_at[tuple(t["from"])]] == together[name_at[tuple(t["to"])]]}
    spare |= {t["id"] for t in r["ties"] if t["kind"] == "tie" and any(t["from"] == s["from"] and t["to"] == s["to"] for s in straps.values())}  # the strap ties them
    r["ties"] = [t for t in r["ties"] if t["id"] not in spare] + list(straps.values())
    out = [p for p in out if p["id"] not in spare] + [_strap_part(t) for t in straps.values()]
    for one in cores:
        name = one["id"][:-1] + "w"
        p = next(p for p in out if p["id"] == name)
        if r["raft"] in ("walls", "piles"):
            p.update(_core_design(b, r, one, bases[0]["design"]["thick"], joins[one["id"]]))
        elif p["verdict"] == "SAFE":
            p.update(verdict="UNSAFE", reason="Concrete lift walls need one slab under the whole building (raft), and it cannot be worked out for this plan.",
                     fails=[*p["fails"], {"name": "Raft under the lift walls", "status": "UNSAFE", "required": None, "provided": None, "unit": ""}])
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


def _round(b: dict[str, Any], clock: Clock, kept: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Automatic sizes grown until every part passes or has no larger size."""
    b = {**b, "slim": kept["slim"]} if kept["slim"] else b
    while kept["round"] < ROUNDS:
        r, parts, grow = _all({**b, "least": kept["least"]}, clock, kept["round"])
        if not grow:
            break
        kept["least"] = {**kept["least"], **grow}
        kept["round"] += 1
    if not any(p["kind"] == "column" for p in parts):  # still growing after the last round
        r, parts, _ = _all({**b, "least": kept["least"]}, Clock(None), ROUNDS, last=True)
    return r, parts


def _settled(b: dict[str, Any], clock: Clock, kept: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    The design with its final sizes. A short beam between two columns that still
    fails at its largest size, when all else passes, is tried again from its smallest: it is stiffer than
    everything around it, so each larger size draws more of the earthquake.
    kept: how far it got, to go on after a stop.
    """
    if kept["best"] is None:
        r, parts = _round(b, clock, kept)
        spans = {m["id"]: m["span"] for m in r["beams"] if not m["mine"] and "from" in m and m["span"] <= SHORT}
        stuck = [p["id"] for p in parts if p["kind"] == "beam" and p["verdict"] != "SAFE" and p["id"] in spans]
        if any(p["verdict"] != "SAFE" and p["kind"] != "tie" and p["id"] not in stuck for p in parts):
            stuck = []  # other parts fail too, so this would not be the answer
        kept.update(best=(r, parts), left=[{k: building.beam_choices(b, spans[k])[n] for k in stuck if n < len(building.beam_choices(b, spans[k])) - 1} for n in range(4)] if stuck else [], round=0, least={}, slim=None)
    wrong = lambda ps: sum(p["verdict"] != "SAFE" for p in ps)  # noqa: E731
    while kept["left"] and wrong(kept["best"][1]):
        if not kept["left"][0]:
            break
        kept["slim"] = {k: list(v) for k, v in kept["left"][0].items()}
        got = _round(b, clock, kept)
        if wrong(got[1]) < wrong(kept["best"][1]):
            kept["best"] = got
        kept["left"].pop(0)
        kept.update(round=0, least={})
    return kept["best"]


def design(b: dict[str, Any], seconds: float | None = None, clock: Clock | None = None) -> dict[str, Any]:
    """Every part of the building designed, with the loads that go with it. If the time runs out, the next call goes on from there."""
    clock = clock or Clock(seconds)
    if b.get("feet") == "soil" and "springs" not in b:
        held = design({**b, "feet": "held"}, clock=clock)  # its footings tell how far the soil lets the columns turn
        if not held["done"]:
            return held
        import soft_soil  # here, because it needs this file

        springs = soft_soil.springs(b, held)
        return design({**b, "springs": springs}, clock=clock)
    key = json.dumps(b, sort_keys=True)
    kept = _grown.pop(key, None) or {"round": 0, "least": {}, "slim": None, "left": None, "best": None}
    try:
        r, parts = _settled(b, clock, kept)
    except OutOfTime:
        _grown[key] = kept
        while len(_grown) > 20:
            _grown.popitem(last=False)
        return {"done": False}
    r["quantities"] = quantities.take_off(b, r, parts)
    r["barList"] = bar_list.build(b, r, parts)
    r["cost"] = round(quantities.cost(r["quantities"]), -3)
    r["footConcrete"] = sum((p["area"] * 1e6 if p.get("area") else p["base"][0] * p["base"][1]) * p["thick"] for p in parts if p.get("base") or p.get("area")) / 1e9
    area = lambda m, k: m[k][0] * m[k][1] if isinstance(m[k], (list, tuple)) else m[k] ** 2  # noqa: E731
    big = {m["id"] for m in r["beams"] if m["mine"] and m["b"] * m["D"] > 1.3 * area(m, "auto")} | {c["id"] for c in r["columns"] if c["mine"] and c["b"] * c["D"] > 1.3 * c["auto"] ** 2}
    if r["slabMine"] and r["slab"] >= r["slabAuto"] + 30:
        big |= {s["id"] for s in r["slabs"]}
    r["stand"] = stand.look(b, r, parts, lambda name: _push(r, name))
    for p in parts:
        p["state"] = {"SAFE": "ok", "DETAILING REQUIRED": "check"}.get(p["verdict"], "fail")
        p["big"] = p["id"] in big and p["state"] == "ok"
        p.pop("kg", None)
        p.pop("cuts", None)
        p.pop("base", None)
        if p.get("pile"):
            p["pile"] = {k: v for k, v in p["pile"].items() if k not in ("kg", "cuts")}  # not popped: the design is remembered
        if p["kind"] == "footing" and p.get("thick"):
            # Heights in m from the ground, which is 0: the one depth the user gives is the underside of the footing.
            under = r["footDepth"]
            p["levels"] = {"top": round(p["thick"] / 1000 - under, 3), "bottom": -under, "bed": round(-under - foundations.BED, 3)}
    _pits(r, parts)
    _levels(r, parts)
    r["settle"] = settle.building(b, r, parts)
    if (deep := _to_rock(b, r)) and (r["settle"]["state"] == "over" or r["settle"]["doubt"]):
        longer = design({**b, "pileLength": deep}, clock=clock)
        if not longer["done"]:
            return longer
        wrong = lambda ps: sum(p["state"] != "ok" for p in ps)  # noqa: E731
        sinks = longer["loads"]["settle"]
        if wrong(longer["parts"]) <= wrong(parts) and sinks["state"] != "over" and not sinks["doubt"]:
            sinks["text"] += f" The piles go down to rock, because shorter ones of {r['piles']['length']:g} m would sink too much."
            return longer
    r["groundView"] = ground_view.view(b, r, settle._feet(r, parts))
    r["bearing"] = bearing.building(b, r, parts)
    r["advice"] = ground_advice.look(b, r, parts)
    r["whole"] = whole.look(b, r, parts, building._heights(b))
    r["basis"] = basis.look(b, r)
    r["quantities"]["earth"] = quantities.earth(b, r, parts)
    return {"done": True, "loads": r, "parts": parts, "todo": _todo(b, r, parts)}


def _to_rock(b: dict[str, Any], r: dict[str, Any]) -> float | None:
    """The length of piles that reach the highest rock, where the app chose shorter ones."""
    if not r.get("piles") or not borehole.every(b) or any(b.get(k) is not None for k in ("pileLength", "pileSafe")):
        return None
    length = piles.lengths({"type": "layers", "bores": [o["rows"] for o in borehole.every(b)]}, r["piles"]["dia"], r["footDepth"], None)[-1]
    rock = any(k["kind"] == "rock" and abs(k["top"] - r["footDepth"] - length) < 0.11 for o in borehole.every(b) for k in o["rows"])
    return length if rock and length > r["piles"]["length"] + 0.11 else None


def _levels(r: dict[str, Any], parts: list[dict[str, Any]]) -> None:
    """Heights of the beams in the ground, m from the ground: plinth beams at the top, foundation ties just above the higher footing."""
    top = {name: p["levels"]["top"] for p in parts if p["kind"] == "footing" and p.get("levels") for name in p.get("columns") or []}
    name_at = {tuple(c["at"]): c["id"] for c in r["columns"]}
    of = {p["id"]: p for p in parts if p["kind"] == "tie"}
    for t in r["ties"]:
        under = -t["D"] / 1000
        if t["kind"] == "strap":
            under = -r["footDepth"]
        elif t["kind"] == "tie":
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


def _lift_todo(b, r, parts) -> list[dict[str, Any]]:
    mine = [p for p in parts if p["kind"] == "lift"]
    if not mine:
        return []
    bad = [p for p in mine if p["state"] != "ok"]
    return [{"name": "Lift", "done": False, "text": f"{len(mine)} lift{'s' if len(mine) > 1 else ''}. " + (bad[0]["reason"] if bad else
             "The pit and the slab over the well pass their own checks, and the building is checked with the lift's weight. Sizes and weights are usual ones: replace them by the lift maker's before building.")}]


def _tank_todo(r, parts) -> dict[str, Any]:
    mine = [p for p in parts if p["kind"] == "tank"]
    if not mine:
        return {"name": "Water tank", "done": False, "text": "None on the plan. If one will stand on the roof, add it with the Tank tool, because it weighs as much as a room full of people."}
    bad = [p for p in mine if p["state"] != "ok"]
    litres = sum(t["litres"] for t in r["tanks"])
    return {"name": "Water tank", "done": not bad, "text": bad[0]["reason"] if bad else f"{litres} litres on the roof. The beams, columns and footings under it are designed with it full."}


def _tie_todo(r, parts) -> dict[str, Any]:
    name = "Beams in the ground"
    loose = [t for t in r["untied"] if t["want"] and t["possible"]]
    if loose:
        t = loose[0]
        return {"name": name, "done": False, "text": f"{len(loose)} missing, such as between {building.node(*t['from'])} and {building.node(*t['to'])}. {t['why']}"}
    if not r["ties"]:
        return {"name": name, "done": True, "text": "None needed: no walls on the ground, and this zone and soil do not ask for ties."}
    count = [(sum(t["kind"] == k for t in r["ties"]), word) for k, word in (("plinth", "plinth beam"), ("tie", "foundation tie beam"), ("strap", "strap beam"))]
    text = " and ".join(f"{n} {word}{'s' if n > 1 else ''}" for n, word in count if n)
    ok = all(p["state"] == "ok" for p in parts if p["kind"] == "tie")
    return {"name": name, "done": ok, "text": f"{text}. {'All pass their own checks.' if ok else 'Some need attention.'}"}


def _wind_todo(sway) -> dict[str, Any]:
    w = sway["wind"]
    x, y = (w["directions"][d] for d in "xy")
    text = f"{w['basic']:g} m/s pushes with {x['total']:.0f} kN across the plan and {y['total']:.0f} kN down it (IS 875-3). "
    worse = [n for n, one in (("across", x), ("down", y)) if one["worse"]]
    text += f"That is more than the earthquake {' and '.join(worse)} the plan. " if worse else "The earthquake pushes harder. "
    if w["sway"] > frame.wind.SWAY_LIMIT:
        return {"name": "Wind", "done": False, "text": text + f"The top moves 1/{1 / w['sway']:.0f} of the height, and the limit is 1/500 (IS 456 Cl. 20.5). Use bigger columns or deeper beams."}
    if w["assumed"]:
        return {"name": "Wind", "done": False, "text": text + "The speed is assumed. Choose the one for your place."}
    return {"name": "Wind", "done": True, "text": text + "Each part is designed for the worse of the two."}


def _sway_todo(sway) -> dict[str, Any]:
    limit = 1000 / (1000 * frame.DRIFT_LIMIT)
    worst = f"one part in {1 / sway['drift']:.0f} of a floor's height, and the limit is one in {limit:.0f} (IS 1893 Cl. 7.11.1)"
    if sway["drift"] > frame.DRIFT_LIMIT:
        return {"name": "Frame analysis of the whole building", "done": False, "text": f"Done, but the building moves too far sideways in an earthquake: {worst}. Use bigger columns or deeper beams."}
    first = min((sum(m["share"] for m in one["modes"][:3]) for one in sway["directions"].values()), default=1.0) if sway["exact"] else 1.0
    if first < frame.FIRST_THREE:
        return {"name": "Frame analysis of the whole building", "done": False,
                "text": f"Done, and every part is designed for it, but the building shakes unevenly: its first three ways of shaking move only {100 * first:.0f}% of the weight, and the code wants 65% (IS 1893 Table 6). "
                        "Make the plan or the columns more even, or have an engineer check it."}
    if sway["twist"] > frame.TWIST_LIMIT and any("walls" in one for one in sway["directions"].values()):
        return {"name": "Frame analysis of the whole building", "done": False,
                "text": "Done, and every part is designed for it, but the building twists: one side moves more than 1.5 times as far as the other (IS 1893 Table 5). The concrete lift walls are far from the middle. "
                        "Put the lift nearer the middle of the plan, use brick walls round it, or have an engineer check it."}
    if sway["twist"] > frame.TWIST_LIMIT:
        return {"name": "Frame analysis of the whole building", "done": False,
                "text": "Done, but the building twists: one side moves more than 1.5 times as far as the other (IS 1893 Table 5). Make the plan or the columns more even, or have an engineer check it."}
    return {"name": "Frame analysis of the whole building", "done": True, "text": f"All moments come from it. {'The earthquake is worked out from the ways this building sways and twists by itself (IS 1893 Cl. 7.7).' if sway['exact'] else 'The building is low and regular in a mild earthquake zone, so the simple earthquake method is allowed (IS 1893 Cl. 7.7.1).'} It moves at most {worst}."}


def _foot_todo(r, parts) -> dict[str, Any]:
    if r.get("raft") in ("asked", "needed", "walls"):
        slab = next(p for p in parts if p.get("shape"))
        why = "One slab under the whole building, because the concrete lift walls need it to stand on. " if r["raft"] == "walls" else "One slab under the whole building, because separate or shared footings would touch or not pass on this soil. " if r["raft"] == "needed" else "One slab under the whole building. "
        return {"name": "Raft foundation", "done": False, "text": why + ("It passes its own checks" if slab["state"] == "ok" else slab["reason"].rstrip(".")) +
                ". It is worked out as a stiff slab, strip by strip (IS 2950). An engineer should confirm it with a plate analysis and the soil report."}
    if one := r.get("piles"):
        text = ("One slab under the whole building, standing on " if one.get("slab") else "") + f"{one['count']} bored piles, {one['dia']} mm wide and {one['length']:g} m long, each allowed to carry {one['safe']:g} kN"
        if one.get("aim"):
            return {"name": "Pile foundation, an estimate", "done": False, "text": text.split(", each allowed")[0] + f". Each must be shown to carry {one['aim']:g} kN. As the soil is known now, one would carry about {one['known']:g} kN, "
                    "so this holds only if firmer ground lies deeper. Have the soil bored to well below the piles, let a soil engineer set the length of the piles, and test-load one before the rest are made (IS 2911 Part 4). "
                    "Do not build on this estimate without those results."}
        text += " (from your soil report). " if one["given"] else ". That load is worked out from the layers in your soil report. " if one.get("bored") else ". That load is worked out from the soil near the surface, taken to be no better further down. "
        if (stop := (one.get("bored") or {}).get("stop")):
            text += "The piles would reach into rock, which is not worked out here. " if stop == "rock" else "The borehole does not go deep enough below piles of this length. Have it bored deeper, or use shorter piles. "
        text += "Have the soil bored to well below the piles, and test-load a pile before the rest are made (IS 2911 Part 4). New fill that sinks and hangs on the piles is not worked out."
        return {"name": "Pile foundation", "done": False, "text": text}
    name = "Room between the footings"
    if r.get("raft") == "impossible":
        return {"name": name, "done": False, "text": "A raft cannot be worked out for this plan. It needs columns on at least two lines each way, and room around the outer columns. The footings are kept separate."}
    if r["clashes"]:
        c = r["clashes"][0]
        return {"name": name, "done": False, "text": f"{len(r['clashes'])} pair{'s' if len(r['clashes']) > 1 else ''} of footings would touch, such as {c['a']} and {c['b']}. "
                "Join them, use a raft (one slab under the whole building), use piles, or use other columns."}
    joined = sum(len(p.get("columns") or []) > 1 for p in parts)
    return {"name": name, "done": True, "text": f"Every footing has at least {1000 * foundations.CLEAR:.0f} mm around it."
            + (f" {joined} footing{'s are' if joined > 1 else ' is'} shared by columns whose own footings would touch." if joined else "")}


def _sink_todo(s) -> dict[str, Any]:
    """Never done by the estimate alone: a soil engineer's figure or a finished estimate inside the limit only says that nothing speaks against it."""
    more = {"over": " That is too much. " + ("Longer piles that reach firmer soil sink less, and so may a raft." if s.get("piled") else "Compare foundations: a raft or piles may sink less."), "open": " " + " ".join(s["missing"]), "ok": " A soil engineer must confirm it.", "none": ""}[s["state"]]
    return {"name": "How much it sinks", "done": False, "text": s["text"] + more}


def _todo(b, r, parts) -> list[dict[str, Any]]:
    """What a finished set of designs still does not cover."""
    source = r["ground"]["source"]
    bad = sum(p["state"] != "ok" for p in parts)
    return [
        {"name": "Loads", "done": True, "text": "Worked out for the plan as it is now."},
        {"name": "Every part", "done": not bad, "text": "All pass their own checks." if not bad else f"{bad} of {len(parts)} need attention."},
        _foot_todo(r, parts),
        _sink_todo(r["settle"]),
        _tie_todo(r, parts),
        *_stair_todo(b, r, parts),
        *_lift_todo(b, r, parts),
        _tank_todo(r, parts),
        {"name": "Soil report", "done": source == "report",
         "text": {"report": "The soil strength is from your report.", "own": f"{r['ground']['sbc']:g} kN/m² was entered without a report. Get one before building.",
                  "assumed": f"{r['ground']['sbc']:g} kN/m² is only assumed. Get a soil report before building.",
                  "layers": f"{r['ground']['sbc']:g} kN/m² is estimated from the soil layers. A soil engineer must confirm it before building."}[source]},
        *([] if r["bearing"]["state"] == "none" else [{"name": "Soil under each footing", "done": r["bearing"]["state"] == "ok", "text": r["bearing"]["text"]}]),
        _sway_todo(r["frame"]["sway"]),
        _wind_todo(r["frame"]["sway"]),
        whole.todo(r["whole"]),
        *([one] if (one := stand.todo(r["stand"])) else []),
        *([joints.todo(r["joints"], b["zone"])] if r["joints"] else []),
        *([] if r["lifts"] or len(r["tall"]) < 2 else [{"name": "Lift", "done": False, "text": "None on the plan. If the building will have one, add it with the Lift tool."}]),
        {"name": "Loads not counted yet", "done": False,
         "text": "Solar panels, a room or garden on the roof, heavy machines, and earth against the walls of a basement. If your building has them, they must be added before it is built."},
        {"name": "Review by a structural engineer", "done": False, "text": "Needed before anything is built."},
    ]


def advice(kind: str, form: dict[str, Any]) -> dict[str, Any]:
    """How to make one part safe, or cheaper if it is safe already."""
    if kind in ("tie", "stair", "lift", "core"):  # no design page of their own
        return {"suggestions": None, "economy": None}
    kind = "slab" if kind == "balcony" else kind
    full = ANSWER[kind](request(kind, form))
    return {"suggestions": full["suggestions"], "economy": full["economy"]}
