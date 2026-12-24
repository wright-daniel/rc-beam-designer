"""
reports/column_report.py

Calculation steps (with the reason for each, for Learn mode) and the bar
bending schedule of a design_column() result. Values are read from the
engine result.
"""

from __future__ import annotations

import math
from typing import Any

from database import get_development_length
from reports.beam_bbs import unit_weight
from reports.beam_calc_steps import _n, _step
from reports.slab_calc_steps import _section, _why


def build_column_calc_steps(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    s, g = r["slenderness"], r.get("governing")
    circ = i["shape"] == "circ"
    b, D, fck, fy = i["D"] if circ else i["b"], i["D"], i["fck"], i["fy"]
    out = [_section("Load and height", "A column mostly gets squeezed, but it always bends a little too.", [
        _why(_step("Own weight", "25 x area x height", f"25 x {_n(r['gross'] / 1e6, 4)} x {_n(i['height'], 2)}", r["ownWeight"], "kN", "IS 875-1"),
             "The column carries itself as well, so its weight joins the dead load."),
        _why(_step("Effective height", "le = k x l", f"{s['k']} x {_n(s['l'], 0)}", s["le"], "mm", "Table 28"),
             "Ends that are held firmly make a column act shorter. This is the height that matters for buckling."),
        _why(_step("Slenderness along the depth", "le / D", f"{_n(s['le'], 0)} / {_n(D, 0)}", s["ratioX"], "", "Cl. 25.1.2",
                   "12 or more is a slender column." if s["slenderX"] else "Below 12, so a short column."),
             "A tall thin column bows sideways under load. The number tells whether that must be counted."),
    ] + ([] if circ else [
        _why(_step("Slenderness along the width", "le / b", f"{_n(s['le'], 0)} / {_n(b, 0)}", s["ratioY"], "", "Cl. 25.1.2",
                   "12 or more is a slender column." if s["slenderY"] else "Below 12, so a short column."),
             "The thin side buckles first, so both sides are checked."),
    ]))]
    eq = r.get("earthquake")
    if eq and eq["source"] == "estimate":
        out.append(_section("Earthquake forces (estimate)", "The ground shakes sideways, and the building's own weight pushes back on the columns.", [
            _why(_step("Seismic coefficient", "Ah = (Z/2) (I/R) (Sa/g), at least Table 7", f"{eq['Z']}/2 x {eq['I']}/{_n(eq['R'], 0)} x {_n(eq['sa'], 2)}",
                       eq["ahUsed"], "", "IS 1893 Cl. 6.4.2, 7.2.2"), "The share of the building's weight that acts sideways."),
            _why(_step("Sideways force on the frame", "Vb = Ah x W", f"{_n(eq['ahUsed'], 4)} x {_n(eq['weight'], 0)}", eq["vb"], "kN", "IS 1893 Cl. 7.2.1"),
                 "A heavier building is pushed harder."),
            _why(_step("Share of this column", "Vb / spans" if eq["position"] == "inner" else "Vb / (2 x spans)",
                       f"{_n(eq['vb'], 1)} / {eq['bays'] if eq['position'] == 'inner' else 2 * eq['bays']}", eq["columnShear"], "kN", "Portal method"),
                 "Inner columns take twice as much as the outer ones."),
            _why(_step("Moment at the column ends", "V x h / 2", f"{_n(eq['columnShear'], 1)} x {_n(eq['storeyHeight'], 2)} / 2", eq["mx"], "kN.m", "Portal method"),
                 "The column bends into an S shape, with no bending at mid-height."),
        ] + ([_why(_step("Push and pull on an outer column", "overturning moment / frame length", f"{_n(eq['overturning'], 0)} / {_n(eq['base'], 1)}",
                         eq["axial"], "kN", "Portal method"), "The building tries to tip, so one side is pressed down and the other is lifted.")]
             if eq["axial"] else [])))
    if eq and eq.get("myWith") is not None and eq["both"] and eq["mx"] and eq["my"]:
        out.append(_section("Earthquake from both sides", "The ground does not shake neatly along one wall, and a building that twists bends its columns both ways at once.", [
            _why(_step("Moment along the width while the earthquake is mainly along the depth", "from the frame analysis: this way with 30% of the other", _n(eq["myWith"], 1), eq["myWith"],
                       "kN.m", "IS 1893 Cl. 6.3.2.2", f"The other way round it is {_n(eq.get('mxWith') or 0.3 * eq['mx'], 1)} kN.m along the depth. The worse one decides."),
                 "Full force one way with 30% the other way covers shaking from any angle.")]))
    elif eq and eq["both"] and eq["mx"] and eq["my"]:
        out.append(_section("Earthquake from both sides", "The ground does not shake neatly along one wall, so both sides bend at once.", [
            _why(_step("Moment along the width with the full moment along the depth", "0.3 x earthquake moment", f"0.3 x {_n(eq['my'], 1)}", 0.3 * eq["my"],
                       "kN.m", "IS 1893 Cl. 6.3.2.2", "Then the other way round, and the worse one decides."),
                 "Full force one way with 30% the other way covers shaking from any angle.")]))
    if not g or "mux1" not in g:
        return out

    name = f"Worst case: {g['name']}"
    small = [_why(_step("Factored load", None, name, g["pu"], "kN", "Table 18", key="pu"), "Of all the load combinations, this one uses the most of the column."),
             _why(_step("Smallest eccentricity to allow for", "e = l/500 + D/30, at least 20 mm", f"{_n(s['l'], 0)}/500 + {_n(D, 0)}/30", s["exMin"], "mm", "Cl. 25.4"),
                  "No column is perfectly straight or loaded dead centre, so the code always adds a little bending."),
             _why(_step("Moment from that eccentricity", "Pu x e", f"{_n(g['pu'], 1)} x {_n(s['exMin'], 1)} / 1000", g["minX"], "kN.m"),
                  "The design moment may not be less than this.")]
    for axis, depth, ratio, slender in (("X", D, s["ratioX"], s["slenderX"]), ("Y", b, s["ratioY"], s["slenderY"])):
        if slender and not (circ and axis == "Y"):
            a = g["add" + axis]
            side = "depth" if axis == "X" else "width"
            small.append(_why(_step(f"Extra moment from buckling, along the {side}", "Ma = k Pu D / 2000 x (le/D)^2",
                                    f"{_n(a['k'], 3)} x {_n(g['pu'], 1)} x {_n(depth / 1000, 3)} / 2000 x {_n(ratio, 1)}^2", a["value"], "kN.m", "Cl. 39.7.1"),
                              "A slender column bows, and the load then acts off centre, which bends it more."))
    small.append(_why(_step("Design moment" if circ else "Design moment along the depth", None, None, g["mux"], "kN.m", key="mux"),
                      "The larger of the real and the smallest moment, plus the extra from buckling."))
    if not circ:
        small.append(_why(_step("Design moment along the width", None, None, g["muy"], "kN.m", key="muy"),
                          "The smallest eccentricity counts one way at a time, so this can be zero in a short column."))
    out.append(_section("Design load and moments", "The worst combination of load and bending decides the bars.", small))

    bars = r["bars"]
    steps = [
        _why(_step("Bars chosen", None, bars["notation"], bars["area"], "mm2", "Cl. 26.5.3.1", f"{_n(bars['pt'], 2)}% of the section; 0.8% to 4% is allowed here."),
             "The app tries every even arrangement of standard bars and keeps one with little steel and few bars."),
        _why(_step("Strength with no bending", "Puz = 0.45 fck Ac + 0.75 fy Asc", f"0.45 x {fck} x {_n(r['gross'] - bars['area'], 0)} + 0.75 x {fy} x {_n(bars['area'], 0)}",
                   r["puz"], "kN", "Cl. 39.6"), "The most it could carry if the load sat exactly in the middle."),
        _why(_step("Bending strength at this load" + ("" if circ else ", along the depth"), None, "from strain compatibility, section by section", g["mux1"], "kN.m", "Cl. 38.1, 39.1"),
             "The more a column is squeezed, the less bending it has left to give. The curve in the drawing shows this."),
    ]
    if circ:
        steps.append(_why(_step("Share of strength used", "Mu / Mu1", f"{_n(g['mux'])} / {_n(g['mux1'])}", g["use"], "", "Cl. 39.5", key="use"),
                          "It must not be more than 1."))
    else:
        steps += [
            _why(_step("Bending strength at this load, along the width", None, "the same, for the other direction", g["muy1"], "kN.m", "Cl. 38.1, 39.1"),
                 "The column is weaker along its thin side."),
            _why(_step("Power for bending both ways", "an = 1 + (Pu/Puz - 0.2)/0.6, from 1 to 2", f"1 + ({_n(g['pu'] / r['puz'], 3)} - 0.2) / 0.6", g["alpha"], "", "Cl. 39.6"),
                 "Bending both ways at once is worse than either alone. This power shapes how they add up."),
            _why(_step("Share of strength used", "(Mux/Mux1)^an + (Muy/Muy1)^an",
                       f"({_n(g['mux'])}/{_n(g['mux1'])})^{_n(g['alpha'], 2)} + ({_n(g['muy'])}/{_n(g['muy1'])})^{_n(g['alpha'], 2)}", g["use"], "", "Cl. 39.6", key="use"),
                 "It must not be more than 1."),
        ]
    out.append(_section("Strength", "The bars and concrete share the load. The section must be strong enough for load and bending together.", steps))

    t = r["ties"]
    v = t["shear"]["x"]
    steps = [
        _why(_step("Shear", v["basis"], None, v["vu"], "kN"), "Bending at the two ends pushes the column sideways."),
        _why(_step("Shear stress", "Vu / (b d)", f"{_n(v['vu'], 1)} x 1000 / ({_n(v['width'], 0)} x {_n(v['d'], 0)})", v["tauV"], "N/mm2", "Cl. 40.1"),
             "Spread over the section."),
        _why(_step("Shear the concrete carries", "tau_c x (1 + 3 Pu / (Ag fck)), at most 1.5 times", f"with factor {_n(v['delta'], 2)}", v["tauC"], "N/mm2", "Table 19, Cl. 40.2.2"),
             "Squeezing closes cracks, so a loaded column carries more shear."),
        _why(_step("Widest tie spacing allowed", "least of the thinner side, 16 x bar, 300 mm" + (", half the thinner side" if i.get("ductile") else ""), None, t["limit"], "mm",
                   "Cl. 26.5.3.2" + (", IS 13920 Cl. 7.4" if i.get("ductile") else "")), "Ties stop the squeezed bars from buckling outwards."),
        _why(_step("Tie spacing used", None, t["notation"], t["spacing"], "mm"), "The smaller of the limit and what shear needs, rounded down."),
    ]
    q = t.get("confining")
    if q:
        c1, c2, dim = ("0.09", "0.024", "Dk") if circ else ("0.18", "0.05", "h")
        steps += [
            _why(_step("Length with closer ties at each end", "largest of the longer side, l/6, 450 mm", None, q["length"], "mm", "IS 13920 Cl. 7.6"),
                 "In an earthquake the ends of the column are hurt the most."),
            _why(_step("Spacing there, for the tie area", f"Ash = the larger of {c1} s {dim} fck/fy (Ag/Ak - 1) and {c2} s {dim} fck/fy",
                       f"{dim} = {_n(q['h'], 0)}, Ag/Ak = {_n(r['gross'] / q['core'], 3)}, Ash = {_n(q['area'], 1)}", q["byArea"], "mm", "IS 13920 Cl. 7.6.1"),
                 "Close ties wrap the core like a belt, so it stays whole after the outside cracks."),
            _why(_step("Spacing used there", "also at most side/4, 6 x bar, 100 mm", None, q["spacing"], "mm", "IS 13920 Cl. 7.6.1"), "The smallest of all these limits."),
        ]
    out.append(_section("Ties", "Ties hold the bars in place and carry shear.", steps))
    sc = r.get("strongColumn")
    if sc:
        out.append(_section("Strong column, weak beam", "In an earthquake the beams should give way before the columns, so the building stays up.", [
            _why(_step("Column strengths / beam strengths", "sum Mc / sum Mb", f"{_n(sc['columns'])} / {_n(sc['beams'])}", sc["ratio"], "", "IS 13920 Cl. 7.2.1",
                       "At least 1.4 is needed."), "If a column fails, everything above it falls. If a beam bends, people can still get out.")]))
    return out


def build_column_bbs(i: dict[str, Any], r: dict[str, Any], member: str = "C1") -> dict[str, Any] | None:
    bars, t = r.get("bars"), r.get("ties")
    if not bars:
        return None
    circ = i["shape"] == "circ"
    height, dia, st = i["height"] * 1000, bars["dia"], t["dia"]
    ductile = bool(i.get("ductile"))
    lap = math.ceil(max(get_development_length(i["fck"], i["fy"], dia), 30 * dia) / 10) * 10
    rows: list[dict[str, Any]] = []

    def row(desc, shape, dims, d, count, length, note):
        rows.append({"mark": f"{member}-{len(rows) + 1}", "description": desc, "shape": shape, "shapeDims": dims, "dia": d, "count": count,
                     "cuttingLength": length, "note": note})

    row("Main bars", "Straight", f"{height + lap:.0f} straight", dia, bars["count"], height + lap,
        f"Height plus a {lap} mm lap" + (", near mid-height, not more than half the bars at one level" if ductile else ""))
    q = t.get("confining")
    if q and q["spacing"] > 0:
        ends = min(2 * q["length"], height)
        n = 2 * (math.floor(ends / 2 / q["spacing"]) + 1) + max(0, math.ceil((height - ends) / max(t["spacing"], 1)) - 1)
        note = f"@ {q['spacing']} c/c over {q['length']:.0f} mm at each end, {t['spacing']} between. Carry them through the joints too."
    else:
        n = math.floor(height / max(t["spacing"], 1)) + 1
        note = f"@ {t['spacing']} c/c"
    hook = max(10 * st, 75)
    if circ:
        across = i["D"] - 2 * i["cover"] - st
        row("Round ties", "Closed ring, 135 deg hooks", f"{across:.0f} dia c/l, hooks {hook:.0f}", st, n, math.pi * across + 2 * hook - 6 * st, note)
    else:
        a, b = i["b"] - 2 * i["cover"] - st, i["D"] - 2 * i["cover"] - st
        row("Outer ties", "Closed link, 135 deg hooks", f"{a:.0f} x {b:.0f} c/l, hooks {hook:.0f}", st, n, 2 * (a + b) + 2 * hook - 12 * st, note)
        for legs, length, way in ((t["legsY"], b, "along the depth"), (t["legsX"], a, "along the width")):
            if legs > 2:
                row(f"Cross ties {way}", "Straight with hooks", f"{length:.0f} c/l, hooks {hook:.0f}", st, n * (legs - 2), length + 2 * hook - 6 * st,
                    f"{legs - 2} at each level of ties")
    return totals(member, rows, [
        "One storey, floor to floor clear height only. Bars and ties inside the beam depth are not counted.",
        "Ties: two 135 deg hooks of max(10 x dia, 75 mm); bend deductions 2 x dia per 90 deg, 3 x dia per 135 deg.",
        "Unit weight = dia^2 / 162.2 kg/m. Add wastage.",
    ])


def totals(member, rows, assumptions) -> dict[str, Any]:
    by: dict[int, float] = {}
    for x in rows:
        x["totalLength"] = x["count"] * x["cuttingLength"] / 1000
        x["unitWeight"] = unit_weight(x["dia"])
        x["weight"] = x["totalLength"] * x["unitWeight"]
        by[x["dia"]] = by.get(x["dia"], 0.0) + x["weight"]
    return {"member": member, "rows": rows, "totalWeight": sum(by.values()),
            "weightByDia": [{"dia": k, "weight": v} for k, v in sorted(by.items())], "assumptions": assumptions}
