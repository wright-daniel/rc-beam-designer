"""
load_path.py

What one member hands on to the member that carries it: slab to beam, beam to
column, column to footing. Everything here is unfactored, so the next page
applies its own load factors.

Each way to hand on is a dict of form fields for the next page:
- add:   loads for one slab or one floor, multiplied by the count
- joint: moments (kN.m) that the beam puts into the joint; the column above
         and the column below share them, so half each if there are more floors
- set:   fields that are simply filled in
- count: how many slabs or floors to multiply by, or None

Slab to beam (IS 456 Cl. 24.5, Fig. 7): lines at 45 degrees from the corners
split a two-way slab. The triangle on a short beam and the trapezium on a long
beam become the even load with the same mid-span moment, w lx/3 and
(w lx/2)(1 - 1/(3 r^2)) with r = ly/lx. That is more than the true total
load, so shear and reactions are on the safe side.

Beam to column: end reactions from statics, or from the shear coefficients of
Table 13 for a continuous beam. The joint moment is the fixed-end moment of
the beam, the most a stiff column can draw; beside an inner column only the
live load on one side is out of balance.
"""

from __future__ import annotations

from typing import Any

# (dead, live) share of w L at a support, Table 13
_NEXT, _INNER = (0.6, 0.6), (0.55, 0.6)
# Table 13 gives 0.4 and 0.45 at an outer support that is free to turn. A column holds that
# end, which draws more load to it, so half the span is taken, matching the fixed-end moment.
_OUTER = (0.5, 0.5)
# A point load weighs more on an inner support than its simple reaction.
_POINT_INNER = (1.2, 1.3)
_EQ_FIELDS = {"zone": "eqZone", "soil": "eqSoil", "importance": "eqImportance", "storeys": "eqStoreys", "storeyHeight": "eqStoreyHeight",
              "bays": "eqBays", "frameSpacing": "eqFrameSpacing", "floorWeight": "eqFloorWeight"}


def _rounded(d: dict[str, Any]) -> dict[str, Any]:
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in d.items()}


def _way(label, why, add, set_=None, joint=None, count=None) -> dict[str, Any]:
    return {"label": label, "why": why, "add": _rounded(add), "joint": _rounded(joint or {}), "set": _rounded(set_ or {}), "count": count}


def _out(to: str, ways: list[dict[str, Any]], notes: list[str]) -> dict[str, Any] | None:
    if to == "beam":  # moments left from an earlier frame analysis do not belong to these loads
        for w in ways:
            w["set"]["moments"] = "tables"
    return {"to": to, "ways": ways, "notes": notes} if ways else None


def slab_share(lx: float, ly: float, long_edge: bool) -> tuple[float, float]:
    """Metres of slab width that one edge beam carries: as an even load with
    the same mid-span moment, and the true average."""
    r = ly / lx
    if r > 2:
        return (lx / 2, lx / 2) if long_edge else (0.0, 0.0)
    if long_edge:
        return lx / 2 * (1 - 1 / (3 * r * r)), lx / 2 * (1 - 1 / (2 * r))
    return lx / 3, lx / 4


def from_slab(i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    if r["verdict"] == "UNSAFE":
        return None
    g, q, lx, ly = r["loads"]["dead"], r["loads"]["live"], i["lx"], i.get("ly")
    base = {"from": "loads", "points": "0"}
    walls = "Walls standing on the beam are not included. A 230 mm brick wall 3 m high adds about 13 kN/m of dead load."
    if r["kind"] == "cantilever":
        span = {"span": ly} if ly else {}
        load = {"dead": g * lx, "live": q * lx}
        return _out("beam", [
            _way("The beam alone holds the slab up", "The whole slab hangs on one side of the beam, so it also twists the beam.",
                 {**load, "torsion": (g + q) * lx * lx / 2}, {**base, **span}),
            _way("Another slab behind the beam holds it", "The slab behind balances the projection, so the beam only carries the weight.",
                 load, {**base, **span, "torsion": ""}),
        ], [walls, "Add the load of the slab behind the beam as well, if there is one."])
    count = {"label": "Slabs like this resting on the beam", "max": 2, "value": 2 if i.get("longEdges") else 1}
    if r["kind"] == "one-way":
        share = 0.6 if i.get("longEdges") else 0.5  # Table 13 where the slab carries on
        return _out("beam", [_way("Beam under a long edge", f"A long slab carries its load the short way, so this beam gets {share:g} of it.",
                                  {"dead": share * g * lx, "live": share * q * lx}, {**base, "span": ly, "torsion": ""}, None, count)],
                    [walls, "The beams under the short edges get very little: design them for their own weight and walls."])
    long, short = slab_share(lx, ly, True)[0], slab_share(lx, ly, False)[0]
    return _out("beam", [
        _way("Beam under a long edge", "The load splits at 45° from the corners (Cl. 24.5), so this beam gets a trapezium of slab.",
             {"dead": g * long, "live": q * long}, {**base, "span": ly, "torsion": ""}, None, count),
        _way("Beam under a short edge", "The load splits at 45° from the corners (Cl. 24.5), so this beam gets a triangle of slab.",
             {"dead": g * short, "live": q * short}, {**base, "span": lx, "torsion": ""}, None,
             {**count, "value": 2 if i.get("shortEdges") else 1}),
    ], [walls])


def _fixed_end(w: float, points: list[tuple[float, float]], L: float) -> float:
    left = sum(p * a * (L - a) ** 2 / L ** 2 for p, a in points)
    right = sum(p * a * a * (L - a) / L ** 2 for p, a in points)
    return w * L * L / 12 + max(left, right)


def from_beam(i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    lo = r.get("loads")
    if not lo or r["verdict"] == "UNSAFE":
        return None
    L, g, q = lo["span"], lo["gk"], lo["qk"]
    support, pts = lo["supportType"], lo.get("points") or []
    count = {"label": "Floors like this above the column", "max": 20, "value": 1}
    set_: dict[str, Any] = {}
    diameters = [b["diameter"] for b in (r.get("tensionBars"), (r.get("supportSection") or {}).get("topBars")) if b and b.get("diameter")]
    if i.get("ductile"):
        set_["ductile"] = "yes"
        if diameters:
            set_["beamBarDia"] = max(12, *diameters)
        eq = i["loads"].get("earthquake") or {}
        if eq.get("mode") == "estimate":
            set_.update({"eqMode": "estimate", "eqBeamSpan": L, **{f: eq[k] for k, f in _EQ_FIELDS.items() if eq.get(k) is not None}})
        elif eq.get("mode") == "given":
            set_["eqMode"] = "given"
    notes = ["Beams from the other direction and walls add load too. Design that beam, then use “Add to the loads already there”.",
             "All floors are taken as alike, without the reduction IS 875 allows for tall buildings, which is on the safe side."]
    if support == "cantilever":
        point = lambda k: sum(p[k] for p in pts)  # noqa: E731
        moment = lambda w, k: w * L * L / 2 + sum(p[k] * p["at"] for p in pts)  # noqa: E731
        return _out("column", [_way("Column that holds the cantilever", "The column carries the whole beam, and its full bending as nothing balances it.",
                                    {"pDead": g * L + point("dead"), "pLive": q * L + point("live")}, set_,
                                    {"mxDead": moment(g, "dead"), "mxLive": moment(q, "live")}, count)], notes)

    def end(k):  # larger simple reaction from the point loads
        left = sum(p[k] * (L - p["at"]) / L for p in pts)
        return max(left, sum(p[k] for p in pts) - left)

    fixed = {k: _fixed_end(w, [(p[k], p["at"]) for p in pts], L) for k, w in (("dead", g), ("live", q))}
    strengths = lo.get("capacityShear") or {}
    ms, mh = strengths.get("msagging") or 0.0, strengths.get("mhogging") or 0.0
    strong = lambda v: {"beamStrength": v} if v else {}  # noqa: E731
    if support == "continuous":
        near = _NEXT if lo.get("spanPosition") == "end" else _INNER
        inner = {"pDead": (near[0] + 0.55) * g * L + 2 * _POINT_INNER[0] * end("dead"), "pLive": (near[1] + 0.6) * q * L + 2 * _POINT_INNER[1] * end("live")}
        outer = {"pDead": _OUTER[0] * g * L + end("dead"), "pLive": _OUTER[1] * q * L + end("live")}
        bend_in, bend_out = {"mxDead": 0.0, "mxLive": fixed["live"]}, {"mxDead": fixed["dead"], "mxLive": fixed["live"]}
        notes.append("The moments are the most a stiff column can draw from the beam. A frame analysis usually gives less.")
    else:
        outer = {"pDead": g * L / 2 + end("dead"), "pLive": q * L / 2 + end("live")}
        inner = {k: 2 * v for k, v in outer.items()}
        bend_in = bend_out = {"mxDead": 0.0, "mxLive": 0.0}
        notes.append("A simply supported beam only rests on the column, so it adds no moment. If the two are cast together, design the beam as continuous.")
    return _out("column", [
        _way("Inner column, a beam on both sides", "Both beams rest on it. Their bending nearly balances, except for live load on one side only.",
             inner, {**set_, "eqPosition": "inner", **strong(ms + mh)}, bend_in, count),
        _way("Outer column, a beam on one side", "It carries less load, but nothing balances the bending from the beam.",
             outer, {**set_, "eqPosition": "outer", **strong(max(ms, mh))}, bend_out, count),
    ], notes)


def from_column(i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    bars = r.get("bars")
    if not bars or r["verdict"] == "UNSAFE":
        return None
    g = lambda k: float(i.get(k) or 0.0)  # noqa: E731
    circ = i["shape"] == "circ"
    fields: dict[str, Any] = {
        "colShape": i["shape"], "colD": i["D"], **({} if circ else {"colB": i["b"]}), "colFck": i["fck"], "colBarDia": bars["dia"], "colBars": bars["count"],
        "pDead": g("pDead") + r["ownWeight"], "pLive": g("pLive"), **{k: g(k) or "" for k in ("mxDead", "mxLive", "myDead", "myLive")},
        "L": "", "B": "", "D": "", "quake": "", "eqAxial": "", "eqMx": "", "eqMy": "", "eqMxWith": "", "eqMyWith": ""}
    eq = r.get("earthquake")
    if eq:
        fields.update(quake="yes", eqAxial=eq["axial"] or "", eqMx=eq["mx"] or "", eqMy=eq["my"] or "", eqMxWith=eq.get("mxWith") or "", eqMyWith=eq.get("myWith") or "", eqBoth="yes" if eq["both"] else "")
    return _out("footing", [_way("Footing under this column", "The footing gets the column's loads, its own weight, its size and its bars.", {}, fields)],
                ["Check the safe bearing capacity on the Footing page. It must come from a soil report."])
