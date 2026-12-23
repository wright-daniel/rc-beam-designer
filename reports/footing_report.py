"""
reports/footing_report.py

Calculation steps (with the reason for each) and the bar bending schedule of
a design_footing() result.
"""

from __future__ import annotations

import math
from typing import Any

from reports.beam_calc_steps import _n, _step
from reports.column_report import totals
from reports.slab_calc_steps import _section, _why

END_COVER = 50


def build_footing_calc_steps(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    q, L, B, D = r["soil"], r["L"], r["B"], r["D"]
    fck = i["fck"]
    area = L * B / 1e6
    steps = [
        _why(_step("Weight of the footing and earth above", "25 x thickness + 18 x earth", f"25 x {_n(D / 1000, 2)} + 18 x {_n(max(i['depth'] - D / 1000, 0), 2)}",
                   q["cover"], "kN/m2"), "The soil also carries the footing itself and the earth put back on top."),
        _why(_step("Footing size", None, f"{_n(L, 0)} x {_n(B, 0)} mm", area, "m2", "Cl. 34.1"), "The base is made just large enough for the soil below."),
        _why(_step("Highest pressure on the soil", "P/A + 6 Mx/(B L^2) + 6 My/(L B^2) + weight above",
                   f"{_n(q['p'], 0)}/{_n(area, 2)} + bending {_n(q['mx'], 1)} and {_n(q['my'], 1)} kN.m + {_n(q['cover'], 1)}", q["high"], "kN/m2", "Cl. 34.2",
                   f"{q['case']}. It must not be more than {_n(i['sbc'], 0)}."), "A moment presses one edge harder than the other. The hardest pressed corner decides."),
        _why(_step("Lowest pressure", "P/A - 6 Mx/(B L^2) - 6 My/(L B^2) + weight above", None, q["low"], "kN/m2"),
             "If this fell below zero, one side of the footing would lift off the ground."),
    ]
    out = [_section("Size on the ground", "The soil is much weaker than concrete, so the footing spreads the column load over a wide area. Loads are not raised here, because the safe soil "
                    "pressure already has a safety factor.", steps)]
    for s, way in ((r["alongL"], "length"), (r["alongB"], "width")):
        steps = [
            _why(_step("Overhang past the column", None, None, s["a"], "mm", "Cl. 34.2.3.2"), "This part bends upwards like an upside-down balcony, pushed by the soil."),
            _why(_step("Moment at the column face", "Mu = a^2/6 (p,face + 2 p,edge)", f"{_n(s['a'] / 1000, 3)}^2 / 6 x ({_n(s.get('face'), 1)} + 2 x {_n(s.get('edge'), 1)})", s["mu"], "kN.m/m",
                       "Cl. 34.2.3", f"{s.get('case', '')}. Pressures are factored, without the weight above."), "The weight of the footing presses straight down on the soil, so it does not bend the footing."),
            _why(_step("Steel for bending", "Ast = 0.5 fck/fy (1 - sqrt(1 - 4.6 Mu / (fck b d^2))) b d", f"Mu = {_n(s['mu'], 1)}, d = {_n(s['d'], 0)}", s["astMoment"], "mm2/m", "Annex G-1.1(b)"),
                 "The bottom face is stretched, so the bars go near the bottom."),
            _why(_step("Smallest steel allowed", None, None, s["astMin"], "mm2/m", "Cl. 34.5.1"), "Holds cracks from drying and temperature."),
            _why(_step("Bars", None, s["notation"], s["astProvided"], "mm2/m", None,
                       " ".join(x for x in (("Closer than bending needs, so the concrete can carry the shear." if s["forShear"] else ""),
                                            (f"The code wants the short bars closer near the column. {_n(s['band'], 2)} times the average is used everywhere, so one spacing does." if s["band"] > 1.001 else "")) if x) or None),
                 "A standard bar at a round spacing."),
            _why(_step("Shear stress at d from the column", "Vu / d", f"{_n(s['vu'], 1)} / {_n(s['d'], 0)}", s["tauV"], "N/mm2", "Cl. 34.2.4.1(a)", f"The concrete can carry {_n(s['tauC'], 2)}."),
                 "Footings have no stirrups, so the concrete alone must carry this. It often decides the thickness."),
        ]
        out.append(_section(f"Bars along the {way}", "Think of a strip one metre wide, held at the column.", steps))
    p, t = r["punching"], r["transfer"]
    out.append(_section("Punching", "A column can push a hole through a thin footing, like a finger through paper.", [
        _why(_step("Length around the column", "2 (c1 + d + c2 + d)", f"2 x ({_n(p['side1'], 0)} + {_n(p['side2'], 0)})", p["b0"], "mm", "Cl. 31.6.1"), "The hole would form at half the depth away from the column."),
        _why(_step("Load on that ring", "Pu - pressure inside the ring", p["case"], p["vu"], "kN", "Cl. 34.2.4"), "Soil right under the column pushes straight back up, so it does not count."),
        _why(_step("Punching stress", "Vu / (b0 d), plus a share of the moment", f"{_n(p['vu'], 0)} x 1000 / ({_n(p['b0'], 0)} x {_n(p['d'], 0)})", p["tau"], "N/mm2", "Cl. 31.6.2"), "Spread over the sides of the hole."),
        _why(_step("Allowed", "ks x 0.25 sqrt(fck)", f"{_n(p['ks'], 2)} x 0.25 x sqrt({fck})", p["allowed"], "N/mm2", "Cl. 31.6.3.1"), "Only thicker or stronger concrete helps here."),
    ]))
    steps = [
        _why(_step("Pressure the concrete can pass on", "0.45 fck x sqrt(A1/A2), at most twice", f"spread factor {_n(t['spread'], 2)}", t["bearing"], "kN", "Cl. 34.4", "The smaller of the column's own concrete and the footing's."),
             "The footing is wider than the column, so its concrete is held in on all sides and can take more."),
        _why(_step("Load left for the bars", "Pu - bearing", f"{_n(t['pu'], 0)} - {_n(t['bearing'], 0)}", t["excess"], "kN", "Cl. 34.4.1"), "The column bars, or extra dowels, carry the rest down."),
    ]
    if t["extra"]:
        steps.append(_why(_step("Extra dowels", None, f"{t['extra']} bars of {i['colBarDia']} mm", float(t["extra"]), "bars", "Cl. 34.4.3"), "The column's own bars are not enough for this load."))
    steps.append(_why(_step("Length the bars need in the footing", "Ld in compression, for the stress they carry", None, t["ldCompression"], "mm", "Cl. 26.2.1", f"{_n(t['available'], 0)} mm is there."),
                      "A bar must be buried deep enough to hand its load to the concrete."))
    out.append(_section("Column to footing", "The load has to get from the narrow column into the wide footing.", steps))
    return out


def build_footing_bbs(i: dict[str, Any], r: dict[str, Any], member: str = "F1") -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for s, run, across, way in ((r["alongL"], r["L"], r["B"], "length"), (r["alongB"], r["B"], r["L"], "width")):
        dia = s["dia"]
        straight = run - 2 * END_COVER
        leg = 8 * dia if r["bend"] else 0
        rows.append({"mark": f"{member}-{len(rows) + 1}", "description": f"Bottom bars along the {way}", "shape": "L-bends both ends" if leg else "Straight",
                     "shapeDims": f"{straight:.0f} straight" + (f" + 2 x {leg} legs" if leg else ""), "dia": dia,
                     "count": math.ceil((across - 2 * END_COVER) / max(s["spacing"], 10)) + 1, "cuttingLength": straight + 2 * leg - (4 * dia if leg else 0),
                     "note": f"@ {s['spacing']} c/c" + (", lowest layer" if way == "length" else ", on top of the first layer")})
    t = r["transfer"]
    if t["extra"]:
        dia = i["colBarDia"]
        up = max(0.8 * t["ldTension"], 24 * dia)
        length = t["available"] + up + t["leg"] - 2 * dia
        rows.append({"mark": f"{member}-{len(rows) + 1}", "description": "Extra dowels beside the column bars", "shape": "L-bend at the bottom", "shapeDims": f"{t['available'] + up:.0f} up + {t['leg']:.0f} leg",
                     "dia": dia, "count": t["extra"], "cuttingLength": length, "note": "Stand on the bottom bars, tied to the column bars"})
    return totals(member, rows, [
        f"{END_COVER} mm cover at bar ends; bend deduction 2 x dia per 90 deg bend.",
        "The column's own bars, which stand in the footing, belong to the column schedule. Unit weight = dia^2 / 162.2 kg/m. Add wastage.",
    ])
