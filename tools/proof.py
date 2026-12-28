"""
What the app works out, beside what others print for the same case.

rows() works every case out with the app's own functions. Run this file to
write web/src/proof.json, which the page shows; tests/test_proof.py checks that
the file is up to date and that no difference is larger than its limit.

    PYTHONPATH=. python tools/proof.py

Sources: SP 16:1980, "Design aids for reinforced concrete to IS 456"
(Bureau of Indian Standards), whose answers are partly read off charts; the
lessons "Concrete Structures" of IIT Kharagpur; example 4 of IIT Gandhinagar's
IITGN-WB-EQ5; and OpenSees, see compare_opensees.py.
"""

import json
import math
import pathlib

import bearing
import borehole
import joints
from beam_design import _ast_singly, design_beam
from column_section import balanced_load, interaction, moment_at, pure_axial
from database import interpolate_tau_c
from footing_pad import design_footing
from slab_panel import _tension_factor
from torsion import equivalent_forces

ROOT = pathlib.Path(__file__).parent.parent
SP16 = "SP 16:1980"
IITK = "IIT Kharagpur"


def _ring(D, edge, count, area):
    """Bars of a round column: (depth, area)."""
    return [(D / 2 - (D / 2 - edge) * math.cos(2 * math.pi * (k + 0.5) / count), area / count) for k in range(count)]


def _sides(depth, edge, area, per_face=6):
    """Bars alike on four sides, 20 as in the charts of SP 16."""
    one = area / (4 * per_face - 4)
    inner = [(edge + (depth - 2 * edge) * k / (per_face - 1), 2 * one) for k in range(1, per_face - 1)]
    return [(edge, per_face * one), *inner, (depth - edge, per_face * one)]


def _steel(shape, b, D, layers, pu, mu, fck, fy):
    """The least steel that holds pu and mu."""
    gross = b * D if shape == "rect" else math.pi / 4 * D * D
    low, high = 0.0, 0.06 * gross
    for _ in range(40):
        mid = (low + high) / 2
        got = moment_at(interaction(shape, b, D, layers(mid), fck, fy), pu)
        low, high = (low, mid) if got is not None and got >= mu else (mid, high)
    return high


def rows():
    out = []

    def add(group, what, source, theirs, ours, unit, limit=3, note=""):
        out.append({"group": group, "what": what, "source": source, "theirs": theirs, "ours": float(f"{ours:.4g}"), "unit": unit, "limit": limit, **({"note": note} if note else {})})

    chart = "Theirs is read off a chart."
    beam = {"b": 300, "D": 600, "cover": 25, "mainBarDia": 25, "stirrupDia": 8, "fck": 15, "fy": 415}

    g = "Beams"
    d = 562.5
    add(g, "Steel for 170 kN·m, 300 × 600 mm beam", f"{SP16}, example 1", 1002, _ast_singly({**beam, "mu": 170}, d), "mm²")
    # The app keeps room for the 8 mm stirrup and SP 16 does not, so 8 mm more depth puts the bars at the same place.
    two = design_beam({**beam, "D": 608, "mu": 320, "dPrime": 37.5})
    assert two["d"] == d
    add(g, "Bottom steel for 320 kN·m, with steel in the top too", f"{SP16}, example 3", 1857, two["ast1"] + two["ast2"], "mm²", note=chart)
    add(g, "Top steel for the same beam", f"{SP16}, example 3", 674, two["asc"], "mm²", 4, chart)
    add(g, "Shear that the concrete takes, 0.8% steel", f"{SP16}, example 10", 92.8, interpolate_tau_c(15, 0.8) * 300 * d / 1000, "kN")
    t = equivalent_forces({"tu": 45, "mu": 115, "vu": 95, "b": 300, "D": 600})
    add(g, "Bending with a twist of 45 kN·m added", f"{SP16}, example 11", 194.4, t["me1"], "kN·m")
    add(g, "Shear with the same twist added", f"{SP16}, example 11", 335, t["ve"], "kN")

    g = "Slabs"
    slab = {"b": 1000, "fck": 15, "mu": 9.6}
    add(g, "Steel for 9.6 kN·m per metre, 100 mm slab, Fe415", f"{SP16}, example 2", 380, _ast_singly({**slab, "fy": 415}, 80), "mm²", note=chart)
    add(g, "The same with Fe250", f"{SP16}, example 2", 624, _ast_singly({**slab, "fy": 250}, 80), "mm²", note=chart)
    add(g, "Longest span for its depth, 0.6% steel", f"{SP16}, example 4", 22.2, 20 * _tension_factor(415, 480, 480, 80)[0], "times the depth", 5, "Theirs is read off a chart; ours is by the formula in SP 24:1983.")

    g = "Columns"
    square = lambda a: _sides(450, 67.5, a)  # noqa: E731
    faces = lambda a: [(67.5, a / 2), (450 - 67.5, a / 2)]  # noqa: E731
    add(g, "Steel for 2,500 kN and 200 kN·m, 450 mm square, bars on two sides", f"{SP16}, example 6", 4556, _steel("rect", 450, 450, faces, 2500, 200, 25, 415), "mm²", 6, chart)
    add(g, "The same with bars on four sides", f"{SP16}, example 6", 5063, _steel("rect", 450, 450, square, 2500, 200, 25, 415), "mm²", 6, chart)
    add(g, "Steel for 1,600 kN and 125 kN·m, round, 500 mm", f"{SP16}, example 7", 3416, _steel("circ", 500, 500, lambda a: _ring(500, 50, 8, a), 1600, 125, 20, 250), "mm²", 6, chart)
    area = 3053
    add(g, "Bending strength along the long side, 600 × 400 mm under 1,600 kN", f"{SP16}, example 8", 205.2, moment_at(interaction("rect", 400, 600, _sides(600, 60, area), 15, 415), 1600), "kN·m", 5, chart)
    add(g, "Bending strength along the short side", f"{SP16}, example 8", 122.4, moment_at(interaction("rect", 600, 400, _sides(400, 60, area), 15, 415), 1600), "kN·m", 5, chart)
    add(g, "Load alone that the same column carries", f"{SP16}, example 8", 2496, pure_axial(240000, area, 15, 415), "kN", note=chart)
    add(g, "Load at which the steel starts to yield, slender 400 × 300 mm column", f"{SP16}, example 9", 779, balanced_load("rect", 300, 400, _sides(400, 60, 3600), 30, 415), "kN", 6, "Theirs is for bars at 0.15 of the depth.")
    add(g, "Bending strength of that column under 1,500 kN", f"{SP16}, example 9", 149.8, moment_at(interaction("rect", 300, 400, _sides(400, 60, 3600), 30, 415), 1500), "kN·m", 5, chart)

    g = "Footings"
    pad = dict(colShape="rect", colB=400, colD=400, colFck=20, colBarDia=20, colBars=12, pDead=1500, pLive=0, sbc=250, depth=1.0, fck=20, fy=415, cover=50)
    one = design_footing({**pad, "L": 2600, "B": 2600, "D": 610})
    add(g, "Bending in a 2.6 m square footing under 1,500 kN", f"{IITK}, lesson 29", 523.8, one["alongL"]["mu"] * 2.6, "kN·m")
    add(g, "Load that tries to punch through it", f"{IITK}, lesson 29", 1959.3, one["punching"]["vu"], "kN")
    long = design_footing({**pad, "colB": 300, "colD": 500, "pDead": 3000, "sbc": 260, "depth": 1.2, "L": 5000, "B": 3000, "D": 1165})
    add(g, "Bending in a 5 × 3 m footing under 3,000 kN", f"{IITK}, lesson 29", 2278, long["alongL"]["mu"] * 3, "kN·m")

    g = "Joints in an earthquake"
    end = lambda way, s, top, bottom, sag, hog: {"id": "", "b": 420, "levels": [1], "way": way, "side": s, "share": 1.0, "straight": True, "sagging": sag, "hogging": hog,  # noqa: E731
                                                "top": [(1, math.sqrt(top * 4 / math.pi))], "bottom": [(1, math.sqrt(bottom * 4 / math.pi))], "link": 8}
    down, over = ([end("y", s, 2374, 1319, 246, 377) for s in (0, 1)], [end("x", s, 2261, 1746, 216, 295) for s in (0, 1)])
    add(g, "Push on a joint inside the building", "IIT Gandhinagar, IITGN-WB-EQ5, example 4", 1839, joints.push(*[[m] for m in over], 3.0, 415), "kN")
    add(g, "Push that a 550 mm square column holds there", "IIT Gandhinagar, IITGN-WB-EQ5, example 4", 2268, joints.joint({"b": 550, "D": 550}, down + over, [3, 3], 1.5, 25, 415)["can"], "kN")
    return out


LIMITS = {"period": 2.0, "shear": 0.5, "drift": 1.5, "forces": 6.0, "largest": 6.0}  # percent that the app may be off OpenSees; the bars must hold everywhere


def frames():
    """The spread between the app and OpenSees for each building, in percent, and the largest values."""
    data = json.loads((ROOT / "tests" / "data" / "opensees.json").read_text())
    off = lambda pair: round(100 * (pair[0] / pair[1] - 1), 1)  # noqa: E731
    out = []
    for name, one in data["buildings"].items():
        spread = lambda *rows: [round(100 * (min(r["least"] for r in rows) - 1), 1), round(100 * (max(r["most"] for r in rows) - 1), 1)]  # noqa: E731
        quake = spread(one["beamsQuake"], one["columnsQuake"], one["axialQuake"])
        largest = [one["steadyNoShortening"][w] for w in ("hogging", "sagging")]
        bars = [one[w]["bars"] for w in ("steadyFloorByFloor", "steadyLeaning")]
        fits = (all(abs(off(p)) <= LIMITS["period"] for p in one["periods"]) and all(abs(off(one[what][d])) <= LIMITS[what] for what in ("shear", "drift") for d in "xy")
                and max(map(abs, quake)) <= LIMITS["forces"] and all(abs(off((w["largestApp"], w["largestOpenSees"]))) <= LIMITS["largest"] for w in largest) and not any(x["short"] for x in bars))
        out.append({"name": name, "fits": fits, "places": bars[0]["places"], "bars": round(100 * max(x["most"] for x in bars)), "period": one["periods"][0], "drift": max((off(one["drift"][d]) for d in "xy"), key=abs),
                    "beams": spread(one["beamsQuake"]), "columns": spread(one["columnsQuake"], one["axialQuake"]),
                    "steady": spread(one["steadyNoShortening"]["hogging"], one["steadyNoShortening"]["sagging"]),
                    "steadyLargest": [one["steadyNoShortening"]["hogging"][m] for m in ("largestApp", "largestOpenSees")],
                    "shortening": spread(one["steadyFloorByFloor"]["hogging"], one["steadyFloorByFloor"]["sagging"]),
                    # What the parts are designed for, beside floors that may lean too.
                    "designed": spread(one["steadyLeaning"]["hoggingDesign"], one["steadyLeaning"]["saggingDesign"])})
    return {"program": data["program"], "limits": LIMITS, "rows": out}


# Four soil reports for real sites, without their names: layers down to, kind, N, cohesion, friction angle, unit weight.
SITES = (
    {"name": "Clay and plastic silt, five boreholes, water at 1 to 1.6 m", "bores": (
        (1.6, ((2.5, "clay", 9, 30, None, 18.15), (5, "clay", 13, 40, None, 18.88), (8, "clay", 19, 30, None, 19.71), (20, "silt", 32, 17, 10, 19.03))),
        (1.0, ((2.5, "silt", 7, 38, 7, 19.7), (5, "clay", 12, 45, None, 20.09), (8, "sand", 10, None, 24, 18.42), (11, "silt", 18, 30, 18, 20.12), (13.5, "silt", 34, 25, 14, 19.95), (20, "silt", 37, 28, 16, 19.67))),
        (1.0, ((2.5, "silt", 7, 40, 7, 19.12), (8, "silt", 9, 42, 6, 19.42), (20, "silt", 20, 25, 12, 20.88))),
        (1.2, ((2.5, "clay", 7, 45, None, 18.36), (5, "silt", 10, 41, 9, 18.99), (8, "silt", 15, 45, 11, 18.59), (11, "clay", 20, 40, None, 19.08), (20, "silt", 22, 20, 11, 19.08))),
        (1.0, ((2.5, "silt", 10, 35, 10, 18.73), (5, "silt", 9, 35, 10, 18.85), (20, "silt", 13, 16, 13, 19.46)))),
     "says": ((1.5, 80), (2.0, 90), (2.5, 100)), "piles": (300, 380, 405, 335, 335), "note": "The report does not say whether its value is net."},
    {"name": "Stiff clay on silty sand, water at 8 m", "bores": ((8.0, ((2.5, "clay", 15, 54, None, 16.87), (5.5, "sand", 12, None, 31, 16.97), (10, "sand", 17, None, 33, 17.27))),),
     "says": ((1.5, 123), (2.0, 125)), "piles": (), "note": "Its sum has a safety factor of 2.5; this app takes 3. From this and the sinking, the report then advises 98 and 108."},
    {"name": "Medium stiff clay on dense sand, water at 4 m", "bores": ((4.0, ((3, "clay", 6, 50, None, None), (4, "sand", 23, None, None, None), (6.5, "sand", 29, None, None, None), (13, "sand", 49, None, None, None))),),
     "size": (1.5, 18), "says": ((1.5, 128),), "piles": (), "note": "Its sum has a safety factor of 2.5 and counts the depth; this app takes 3 and does not."},
    {"name": "Very stiff clay, no water found", "bores": ((None, ((1, "fill", None, None, None, None), (4.2, "stiffClay", 37, 140, None, 19))),),
     "size": (1, 1), "says": ((1.7, 374),), "piles": (), "note": "Its sum has a safety factor of 2.5; this app takes 3. The report then advises 220."},
)


def soil() -> list[dict]:
    """Net safe pressure under a footing, and one bored pile, beside what four soil reports work out."""
    out = []
    for s in SITES:
        size = s.get("size", (2, 2))
        known = [(borehole.rows([[*r, None] for r in layers]), water) for water, layers in s["bores"]]
        for deep, theirs in s["says"]:
            out.append({"site": s["name"], "what": f"Footing {size[0]:g} {'m square' if size[0] == size[1] else f'by {size[1]:g} m'}, {deep:g} m down", "theirs": theirs, "ours": round(min(bearing.one(k, w, deep, size)["allowed"] for k, w in known)), "unit": "kN/m²", "note": s["note"]})
        for n, ((k, w), theirs) in enumerate(zip(known, s["piles"]), 1):
            out.append({"site": s["name"], "what": f"Bored pile 450 mm wide and 15 m long, borehole {n}", "theirs": theirs, "ours": round(borehole.one_pile(k, w, 0.45, 2.0, 15.0)["safe"]), "unit": "kN", "note": "The app takes the weakest test of every layer."})
    return out


def page() -> str:
    """The same as a page to read, PROOF.md."""
    sign = lambda v: f"{v:+.1f}%"  # noqa: E731
    span = lambda v: f"{sign(v[0])} to {sign(v[1])}"  # noqa: E731
    lines = ["# How the results compare with published examples and with OpenSees", "",
             "Written by `tools/proof.py`; checked by `tests/test_proof.py` every time the code changes.", "", "## Printed examples", "",
             "| What | Source | Printed | This app | Difference |", "|---|---|---|---|---|"]
    lines += [f"| {r['group']}: {r['what']} | {r['source']}. {r.get('note', '')} | {r['theirs']:g} {r['unit']} | {r['ours']:g} {r['unit']} | {sign(100 * (r['ours'] / r['theirs'] - 1))} |" for r in rows()]
    lines += ["", "## Whole buildings beside OpenSees", "",
              "OpenSees solves each building by itself as one frame in space (`tools/compare_opensees.py`). It gets the app's loads, sizes and cracked stiffness, so this tests the",
              "analysis and not the loads. Each range is the least and the most difference over all places with more than a quarter of the largest value. Wind and P-delta are off in both.", "",
              f"Limits set for this: sways {LIMITS['period']:g}%, push on the building {LIMITS['shear']:g}%, movement {LIMITS['drift']:g}%, earthquake forces {LIMITS['forces']:g}%, the largest bending under weight {LIMITS['largest']:g}%, and the bars of",
              "every beam must hold the bending that OpenSees finds under 1.5 times the weight (within 1%), with floors that are held and floors that may lean.", "",
              "| Building | Inside the limits | Strength used by the bending OpenSees finds | Slowest sway, app and OpenSees | Movement of a floor | Beams, earthquake | Columns, earthquake | Beams, weight only | Weight, columns that shorten floor by floor | What the beams are designed for, beside that and a leaning building |", "|---|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['name']} | {'yes' if r['fits'] else 'NO'} | {r['bars']}% | {r['period'][0]:.3f} s, {r['period'][1]:.3f} s | {sign(r['drift'])} | {span(r['beams'])} | {span(r['columns'])} | {span(r['steady'])} | {span(r['shortening'])} | {span(r['designed'])} |" for r in frames()["rows"]]
    lines += ["", "## Beside four real soil reports", "", "The layers of the report go into the app, which works out the safe values by itself. A report rests on more than its table, so equal numbers are not expected.",
              "The app stays under what all of them work out. But two then advise a lower, rounder value, and the app is over that (13% and 31%): a value from a report comes first.", "", "| Site | What | Report | This app | Difference |", "|---|---|---|---|---|"]
    lines += [f"| {r['site']} | {r['what']}. {r['note']} | {r['theirs']} {r['unit']} | {r['ours']} {r['unit']} | {sign(100 * (r['ours'] / r['theirs'] - 1))} |" for r in soil()]
    lines += ["", "## What this shows and what it does not", "",
              "- The earthquake forces agree closely. The small differences come from corner columns: the app lets a column shorten apart in its two frames.",
              "- For the weight the app takes one floor at a time with the columns held at their far ends (IS 456 Cl. 22.4.2). The largest shortfalls are at single beams",
              f"  with small moments, such as the roof of a wing one room wide: there the column below turns the other way at its foot and holds the beam more than the code's simple frame says. It does not",
              f"  decide the steel: at all {sum(r['places'] for r in frames()['rows']):,} places the bars hold what OpenSees finds, with {max(r['bars'] for r in frames()['rows'])}% of the strength used at most. In the mildest",
              "  zone one place is 0.4% over, which is less than the rounding of a bar.",
              "- The twist of the tallest building takes 1.8% longer in the app, most likely for the same reason as at the corner columns.",
              "- Columns that shorten under the weight are counted floor by floor: OpenSees built the same buildings one floor after the other, each made level. The app designs every beam for the",
              "  worse of with and without it, so most are designed for more than OpenSees finds.",
              "- **To confirm by a structural engineer:** an uneven building also leans a little under its own weight. The app leaves that out (last column). That walls and finishes come when the",
              "  frame stands, and that concrete which keeps giving way changes columns and beams alike, are assumptions too.",
              "- The longest span for its depth is 4.6% more generous than the chart in SP 16. The app uses the formula printed in SP 24:1983 for the curve in IS 456 Fig. 4.",
              "- STAAD.Pro and ETABS were not used. They need a licence.", "- This is a check of the method. It does not replace the review of a design by an engineer.", ""]
    return "\n".join(lines)


def text() -> str:
    return json.dumps({"examples": rows(), "frames": frames(), "soil": soil()}, indent=1, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    (ROOT / "web" / "src" / "proof.json").write_text(text(), encoding="utf-8")
    (ROOT / "PROOF.md").write_text(page(), encoding="utf-8")
    for r in rows():
        print(f"{r['what'][:75]:76}{r['theirs']:>9} {r['ours']:>9} {100 * (r['ours'] / r['theirs'] - 1):+6.1f}%  (limit {r['limit']})")
    for r in frames()["rows"] + soil():
        print(r)
