"""
impact.py

What an earthquake asks of each part of a finished building, next to what the
building's own loads ask of it. It takes the bars that were chosen as they are
and uses the forces of the same frame analysis (frame.py), so nothing here is
designed a second time.

For every beam, column, lift wall and foundation:

- steady: the use of its strength under 1.5 (DL + LL), without an earthquake.
- quake:  the largest use under the earthquake combinations of IS 456 Table 18,
  1.2 (DL + LL +/- EL), 1.5 (DL +/- EL) and 0.9 DL +/- 1.5 EL, with the
  earthquake along x and 30% of it along y, and the other way round
  (IS 1893 Cl. 6.3.4). Wind is left out.

Use is demand over strength, which is not a chance of damage. The two are the
largest of all actions (bending, shear, bending with axial load) and of all
storeys, so they can belong to different ones: "actions" holds each by itself.

A single footing is worked out here. Shared, strap and raft foundations and piles
note while they are designed what they are asked for without an earthquake and
for each way of it ("asks", earthquake.by_way), in the cases for the soil, with
unfactored loads. Bending of a pile uses the factored ones. The slab or cap itself
(its bending, shear and punching) is checked in the design and not split up here.

The shear of a ductile beam or column here is the one of the analysis. Its
stirrups are designed for more, the shear when the beam ends reach their full
bending strength (IS 13920 Cl. 6.3.3 and 7.5), and that is a check of the design.
"""

from __future__ import annotations

from typing import Any

import building
import building_design as design_all
import earthquake as quake
from column_design_rc import CONCRETE_UNIT, _demand, _section, _slenderness
from footing_pad import _cover_weight, _pressures

WAYS = {"x": "across the plan", "y": "down the plan"}
MOMENTS = {"sagging": "Bending in the span, bottom bars", "hogging": "Bending at the columns, top bars", "shear": "Shear beside the columns"}


def _pc(v: float) -> str:
    return f"{100 * v:.0f}%"


def _floor(storey: int) -> str:
    return "ground floor" if storey == 1 else f"{storey - 1}{({1: 'st', 2: 'nd', 3: 'rd'}).get(storey - 1 if storey < 12 else 0, 'th')} floor"


def _row(name: str, unit: str, steady: dict[str, Any], quakes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One action. steady and quakes[way]: {use, need, can, storey, case, ...}"""
    way = max(quakes, key=lambda w: quakes[w]["use"])
    return {"name": name, "unit": unit, "steady": steady, "quake": {**quakes[way], "way": way}, "ways": {w: q["use"] for w, q in quakes.items()}}


def _part(p: dict[str, Any], rows: list[dict[str, Any]], levels: dict[int, float] | None = None, carries: dict[str, list[float]] | None = None) -> dict[str, Any]:
    """levels: the use in an earthquake on each storey. carries: for a column, the push that goes down through it on each storey, kN."""
    top = max(rows, key=lambda x: x["quake"]["use"])
    steady = max(x["steady"]["use"] for x in rows)
    most = top["quake"]
    return {"id": p["id"], "kind": p["kind"], "actions": rows, "governs": top["name"], "way": most["way"], "storey": most["storey"], "case": most["case"],
            "steady": steady, "quake": most["use"], "ways": {w: max(x["ways"][w] for x in rows) for w in WAYS},
            "adds": most["use"] - top["steady"]["use"], "why": _why(p, top, steady),
            **({"levels": levels} if levels else {}), **({"carries": carries} if carries else {})}


def _why(p: dict[str, Any], top: dict[str, Any], steady: float) -> str:
    """In words, from the numbers of the action that uses most in an earthquake."""
    q, s, unit = top["quake"], top["steady"], top["unit"]
    out = [f"{top['name']} {'' if p['kind'] == 'footing' else 'on the ' + _floor(q['storey']) + ' '}uses the most: {_pc(q['use'])} of {top.get('of', 'the strength')}, with the earthquake mainly {WAYS[q['way']]}."]
    if "pu" in q:
        out.append(f"There it carries {q['pu']:.0f} kN together with bending of {q['mx']:.0f} kN·m one way and {q['my']:.0f} kN·m the other. At that load it can take {q['canX']:.0f} and {q['canY']:.0f} kN·m, one at a time.")
        if q["pu"] < 0:
            out.append("The earthquake pulls it upwards, and a pulled column bends far less before its bars give way.")
        elif q["pu"] < 0.5 * s["pu"]:
            out.append("The earthquake takes much of the load off it, and a column with little load on it can take less bending.")
    elif unit:
        out.append(f"It needs {q['need']:.0f} {unit} of the {q['can']:.0f} {unit} it can take" + (
            f", and {q['from']:.0f} {unit} of that comes from the earthquake." if q["from"] <= q["need"]
            else f". The earthquake alone brings {q['from']:.0f} {unit}, and the building's own loads there work against it."))
    if q["use"] < s["use"]:
        out.append(f"The building's own loads ask for more: {_pc(s['use'])} without an earthquake.")
    else:
        out.append(f"Without an earthquake the same action uses {_pc(s['use'])}.")
        if steady > q["use"]:
            out.append(f"Another action uses more under the building's own loads: {_pc(steady)}.")
    return " ".join(out)


def _beam(p: dict[str, Any], levels: dict[int, dict[str, Any]]) -> dict[str, Any]:
    can, rows = p["holds"], []
    for what, name in MOMENTS.items():
        unit = "kN" if what == "shear" else "kN·m"

        def worst(way: str) -> dict[str, Any]:
            level, (need, extra, at) = max(((k, one[way][what]) for k, one in levels.items()), key=lambda x: x[1][0])
            strong = can[what] if what != "shear" else can["steady" if way == "steady" else "quake"]
            case = "1.5 (DL + LL)" if way == "steady" else f"the worst of the earthquake combinations, {quake.direction(way, quake.OTHER_WAY)}"
            return {"need": need, "can": strong, "use": need / strong if strong > 0 else (9.0 if need > 0 else 0.0), "from": extra, "at": at, "storey": level, "case": case}

        rows.append(_row(name, unit, worst("steady"), {w: worst(w) for w in WAYS}))
    levels = {level: max(one[w][what][0] / strong for w in WAYS for what in MOMENTS if (strong := can["quake" if what == "shear" else what]) > 0) for level, one in levels.items()}
    return _part(p, rows, levels)


def _column(p: dict[str, Any], forms: list[dict[str, Any]], pushes: list[dict[str, dict[str, float]]], known: dict[tuple, dict[str, Any]]) -> dict[str, Any]:
    bend: dict[str, dict[str, Any]] = {}
    shear: dict[str, dict[str, Any]] = {}
    can = p["holds"]
    levels: dict[int, float] = {}
    carries = {w: [0.0] * len(pushes) for w in WAYS}
    for form in forms:
        i, k = design_all.request("column", form), form["storey"]
        key = (i["b"], i["D"], i["fck"], i["fy"], i["cover"], can["dia"], can["nx"], can["ny"])
        if key not in known:
            known[key] = _section(i, can, 8)  # as the design places the bars
        sec, slim = known[key], _slenderness(i)
        g = lambda name, i=i: i.get(name) or 0.0  # noqa: E731
        dead = g("pDead") + CONCRETE_UNIT * i["b"] * i["D"] / 1e6 * i["height"]
        cases = [("steady", "1.5 (DL + LL)", 1.5, 1.5, 0.0, 1, None)]
        for way in WAYS:
            e = pushes[k - 1][way]
            cases += [(way, f"{name.replace('±', '+' if sign > 0 else '-')}, {quake.direction(way, quake.OTHER_WAY)}", fd, fl, fe, sign, e)
                      for name, fd, fl, fe in (quake.COMBINATIONS if e else ()) for sign in (1, -1)]
        least = min(fd * dead + fl * g("pLive") + (sign * fe * e["axial"] if e else 0.0) for _, _, fd, fl, fe, sign, e in cases)
        pressed = min(1 + 3 * max(least, 0.0) * 1000 / (sec["gross"] * i["fck"]), 1.5)  # IS 456 Cl. 40.2.2: load on a column helps its concrete against shear
        for way, name, fd, fl, fe, sign, e in cases:
            e = e or {"axial": 0.0, "x": 0.0, "y": 0.0}
            case = {"pu": fd * dead + fl * g("pLive") + sign * fe * e["axial"], **{f"m{a}0": fd * g(f"m{a}Dead") + fl * g(f"m{a}Live") + fe * e[a] for a in "xy"}}
            got = _demand(i, case, slim, sec)
            if way in WAYS:
                levels[k] = max(levels.get(k, 0.0), got["use"])
                carries[way][k - 1] = max(carries[way][k - 1], 2 * e[way] / i["height"])
            if way not in bend or got["use"] > bend[way]["use"]:
                bend[way] = {"use": got["use"], "pu": got["pu"], "mx": got["mux"], "my": got["muy"], "canX": got["mux1"] or 0.0, "canY": got["muy1"] or 0.0, "storey": k, "case": name}
            for a in "xy":
                need, strong = 2 * case[f"m{a}0"] / i["height"], can["links" + a.upper()] + pressed * can["concrete" + a.upper()]
                use = need / strong if strong > 0 else 9.0
                if way in WAYS:
                    levels[k] = max(levels[k], use)
                if way not in shear or use > shear[way]["use"]:
                    shear[way] = {"use": use, "need": need, "can": strong, "from": 2 * fe * e[a] / i["height"], "storey": k, "case": name}
    return _part(p, [_row("Axial load with bending both ways", "", bend["steady"], {w: bend[w] for w in WAYS}), _row("Shear", "kN", shear["steady"], {w: shear[w] for w in WAYS})], levels, carries)


def _core(p: dict[str, Any]) -> dict[str, Any]:
    def bend(way: str) -> dict[str, Any]:
        w = p["ways"][way]
        c, (x, y) = w["at"], ("mu", "mv") if p["along"] == "x" else ("mv", "mu")
        most = {"mu": c["mostU"], "mv": c["mostV"]} if c else {}
        return {"use": w["bend"], "pu": c.get("p", 0.0), "mx": c.get(x, 0.0), "my": c.get(y, 0.0), "canX": most.get(x, 0.0), "canY": most.get(y, 0.0), "storey": c.get("storey", 1), "case": c.get("name", "")}

    def shear(way: str) -> dict[str, Any]:
        w = p["ways"][way]
        return {"use": w["shear"], "need": w["push"], "can": w["hold"], "from": w["push"], "storey": w["storey"], "case": w["case"]}

    return _part(p, [_row("Axial load with bending both ways", "", bend("steady"), {w: bend(w) for w in WAYS}), _row("Shear along the walls", "kN", shear("steady"), {w: shear(w) for w in WAYS})])


def _footing(p: dict[str, Any], push: dict[str, dict[str, float]]) -> dict[str, Any]:
    """The pressure on the soil under a footing of one column."""
    i = design_all.request("footing", p["send"])
    x1, y1, x2, y2 = p["rect"]
    size = [1000 * (x2 - x1), 1000 * (y2 - y1)]
    long, wide = i.get("L") or size[0], i.get("B") or size[1]
    cover = _cover_weight(i, p["thick"])
    g = lambda k: i.get(k) or 0.0  # noqa: E731

    def press(fl: float, e: dict[str, float] | None, sign: int, name: str) -> dict[str, Any]:
        e = e or {"axial": 0.0, "footX": 0.0, "footY": 0.0}
        row = {"p": g("pDead") + fl * g("pLive") + sign * e["axial"], **{f"m{a}": g(f"m{a}Dead") + fl * g(f"m{a}Live") + e["foot" + a.upper()] for a in "xy"}}
        need = _pressures(row, long, wide, cover)[0]
        return {"use": need / i["sbc"], "need": need, "can": i["sbc"], "storey": 1, "case": name}

    steady = press(1.0, None, 1, "DL + LL")
    ways = {}
    for w in WAYS:
        got = max((press(fl, push[w], sign, f"{name.replace('±', '+' if sign > 0 else '-')}, {quake.direction(w, quake.OTHER_WAY)}")
                   for name, fl in (("DL + LL ± EL", 1.0), ("DL ± EL", 0.0)) for sign in (1, -1)), key=lambda x: x["use"])
        ways[w] = {**got, "from": max(got["need"] - steady["need"], 0.0)}
    return _part(p, [{**_row(*quake.PRESSURE[:2], steady, ways), "of": quake.PRESSURE[2]}])


def _asked(p: dict[str, Any]) -> dict[str, Any]:
    """A foundation whose design noted what it is asked for."""
    rows = []
    for one in p["asks"]:
        can, calm = one["can"], one["ways"]["steady"]["need"]

        def use(way: str, one=one, can=can, calm=calm) -> dict[str, Any]:
            x = one["ways"].get(way) or one["ways"]["steady"]
            return {"need": x["need"], "can": can, "use": x["need"] / can if can > 0 else (9.0 if x["need"] > 0 else 0.0), "from": max(x["need"] - calm, 0.0), "storey": 1, "case": x["case"]}

        rows.append({**_row(one["name"], one["unit"], use("steady"), {w: use(w) for w in WAYS}), "of": one["of"]})
    return _part(p, [x for x in rows if x is rows[0] or max(x["steady"]["use"], x["quake"]["use"]) > 0])


SKIPPED = {
    "slab": "A floor passes the earthquake on to the columns and walls as one stiff plate. That is assumed, not checked.",
    "balcony": "The up and down shaking of a balcony is not worked out by itself.",
    "stair": "The stair is taken as moving along with the floors. That is assumed, not checked.",
    "tie": "The ties at the ground are designed for their own share, which is not split up here.",
    "lift": "The lift itself is not part of the frame.",
    "tank": "The tank's weight is in the earthquake forces of the frame. The tank itself is not split up here.",
}


def _reason(p: dict[str, Any]) -> str:
    if p["kind"] == "beam":
        return "It rests on other beams, so it is not part of the frame that resists the earthquake." if not p.get("framed") else "Its bars could not be designed, so there is no strength to compare with."
    if p["kind"] == "footing":
        return "This foundation could not be designed, so there is nothing to compare with."
    return SKIPPED.get(p["kind"], "Its bars could not be designed, so there is no strength to compare with.")


def impact(b: dict[str, Any], done: dict[str, Any], got: dict[str, Any] | None = None) -> dict[str, Any]:
    """done: the finished design of b (building_design.design). got: another frame analysis than the design's, for soft_soil.py."""
    r, parts = done["loads"], done["parts"]
    apart = (got or design_all.frame.analyse(b, r, apart=True))["apart"]
    columns = {c["id"]: c for c in r["columns"]}
    framed = {m["id"] for m in r["beams"] if "from" in m}
    known: dict[tuple, dict[str, Any]] = {}
    out, left = [], []
    for p in parts:
        kind, name = p["kind"], p["id"]
        if kind == "beam" and name in framed and (p.get("holds") or {}).get("hogging"):
            got = _beam(p, apart["beams"][name])
        elif kind == "column" and p.get("holds"):
            got = _column(p, design_all._column_forms(b, r, columns[name], every=True), apart["columns"][name], known)
        elif kind == "core" and p.get("ways"):
            got = _core(p)
        elif kind == "footing" and p.get("asks"):
            got = {**_asked(p), "form": p["form"], "columns": p["columns"]}
        elif kind == "footing" and _single(p):
            got = {**_footing(p, apart["columns"][p["columns"][0]][0]), "form": "pad", "columns": p["columns"]}
        else:
            left.append({"id": name, "kind": kind, "why": _reason({**p, "framed": name in framed})})
            continue
        out.append({**got, "overall": max(p.get("use") or 0.0, got["steady"], got["quake"]), "state": p["state"]})
    out.sort(key=lambda x: -x["quake"])
    return {"parts": out, "left": left, "zone": b["zone"]}


def _single(p: dict[str, Any]) -> bool:
    return len(p.get("columns") or []) == 1 and bool(p.get("rect")) and bool(p.get("thick")) and "sbc" in (p.get("send") or {}) and not p.get("piles") and not p.get("shape") and p.get("line") in (None, "lean", "narrow")


assert building.CONCRETE == CONCRETE_UNIT  # the weight of a column is taken off and put back
