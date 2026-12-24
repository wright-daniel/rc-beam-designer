"""
reports/wall_report.py

Calculation steps (with the reason for each) and the bar bending schedule of
a design_wall() result, for one metre of wall.
"""

from __future__ import annotations

import math
from typing import Any

from reports.beam_calc_steps import _n, _step
from reports.column_report import totals
from reports.slab_calc_steps import _section, _why


def build_wall_calc_steps(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    out = _standing_steps(i, r)
    if r.get("kind") == "gravity":
        return out + _gravity_steps(i, r)
    if r.get("kind") == "counterfort":
        return out + _counterfort_steps(i, r) + _key_steps(i, r)
    return out + _strength_steps(i, r) + _key_steps(i, r)


def _standing_steps(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    """Push, tipping, sliding and soil: the same for every kind of wall."""
    g, first, key = r["geometry"], r["rows"][0], r.get("key") or 0
    slope = i.get("slope") or 0.0
    behind = r["heel"] if "heel" in r else r["back"]
    rise = behind / 1000 * math.tan(math.radians(slope))
    H, q, hw = g["H"] + rise, i.get("surcharge") or 0.0, r["water"]
    parts = [f"0.5 x {_n(r['ka'], 3)} x {_n(i['gamma'], 1)} x {_n(H, 2)}^2"] + ([f"{_n(r['ka'], 3)} x {_n(q, 1)} x {_n(H, 2)} for the load behind"] if q else []) + \
        ([f"water {_n(hw, 2)} m high" + (" (what the drains leave)" if i.get("drain") == "yes" else "") + ", with the earth in it at its floating weight"] if hw else []) + \
        ([f"strip of {_n(i['strip'], 1)} kN/m2, {_n(i['stripWidth'], 1)} m wide, {_n(i.get('stripFrom') or 0.0, 1)} m behind the wall"] if i.get("strip") else [])
    steps = [
        _why(_step("Share of the earth's weight that pushes sideways", "Ka = (1 - sin phi) / (1 + sin phi)" if not slope else "Ka = cos^2 b (cos b - sqrt(cos^2 b - cos^2 phi)) / (cos b + sqrt(cos^2 b - cos^2 phi))",
                   f"phi = {_n(i['phi'], 0)} deg" + (f", slope b = {_n(slope, 0)} deg" if slope else ""), r["ka"], "", "Rankine"),
             "Loose earth leans on the wall. The better its grains hold together, the less it pushes."),
        _why(_step("Height the earth pushes on", "height + depth" + (" + rise of the slope over the heel" if slope else ""), f"{_n(i['height'], 2)} + {_n(i['depth'], 2)}" + (f" + {_n(rise, 2)}" if slope else ""), H, "m"), "The push counts from the ground behind down to the underside of the base."),
        _why(_step("Push on the wall", "Pa = 0.5 Ka gamma H^2 + Ka q H", " + ".join(parts), first["P"], "kN/m", None, "Strip loads: elastic pressure on a wall that does not move." if i.get("strip") else None), "The push grows with the square of the height, so a tall wall costs far more than a low one."),
        _why(_step("Tipping moment about the toe", "0.5 Ka gamma H^2 x H/3 + Ka q H x H/2", None, first["Mo"], "kN.m/m"), "The push tries to turn the wall over its front edge."),
    ]
    out = [_section("Push of the earth", "Everything is worked out for one metre of wall. Loads are not raised in this part.", steps)]

    weights = " + ".join(f"{x['name'].lower()} {_n(x['w'], 1)} at {_n(x['x'], 2)} m" for x in r["weights"])
    s = max((s for x in r["rows"][:1] for s in x["soil"]), key=lambda s: s["qToe"])
    steps = [
        _why(_step("Weight holding the wall", None, weights, first["W"], "kN/m", None, "The load on the ground behind is not counted as helping."),
             "Most of the weight is earth standing on the heel. The wall uses the earth it holds back to hold itself down."),
        _why(_step("Moment holding it down", "sum of weight x distance from the toe", None, first["Ms"], "kN.m/m"), "The further back the weight, the harder it is to tip."),
        _why(_step("Safety against tipping over", "holding moment / tipping moment", f"{_n(first['Ms'], 1)} / {_n(first['Mo'] + first['upliftM'], 1)}", first["over"], "times", "IS 456 Cl. 20.1, IS 14458-2",
                   f"At least {_n(first['needOver'], 1)}."), "The wall must be held down much harder than it is pushed."),
        _why(_step("Safety against sliding", "(friction x weight + push on the key) / Pa", f"({_n(i['mu'], 2)} x {_n(first['W'] - first['uplift'], 1)} + {_n(first['passive'], 1)}) / {_n(first['P'], 1)}",
                   first["slide"], "times", "IS 456 Cl. 20.2, IS 14458-2", f"At least {_n(first['needSlide'], 2)}: 1.4 with only 0.9 of the weight counted."),
             "Only rubbing under the base" + (" and the key" if key else "") + " stops the wall from sliding forward."),
        _why(_step("Middle of the load, off the middle of the base", "e = B/2 - (holding - tipping) / weight", f"weight {_n(s['N'], 1)} kN, {_n(s['x'], 3)} m from the toe", s["e"], "m", None,
                   f"Within B/6 = {_n(g['B'] / 6, 3)} m, so the whole base presses on the ground."), "The push moves the load forward, so the toe presses harder than the heel."),
        _why(_step("Pressure under the toe", "W/B (1 + 6e/B)", f"{_n(s['N'], 1)}/{_n(g['B'], 2)} x (1 + 6 x {_n(s['e'], 3)}/{_n(g['B'], 2)})", s["qToe"], "kN/m2", None, f"It must not be more than {_n(i['sbc'], 0)}."),
             "The soil report says how hard this ground may be pressed."),
        _why(_step("Pressure under the heel", "W/B (1 - 6e/B)", None, s["qHeel"], "kN/m2"), "Below zero, the heel would lift."),
    ]
    out.append(_section("Will it stand?", "Before any steel, the wall must not tip over, slide forward or sink into the ground.", steps))

    if r["earthquake"]:
        w = min((x for x in r["rows"] if x["eq"]), key=lambda x: x["slide"])
        out.append(_section("In an earthquake", "The shaking makes the earth push harder and throws the wall's own weight forward. It lasts seconds, so the code accepts a smaller margin.", [
            _why(_step("Sideways shaking", "kh = Z/2", f"zone {i['zone']}", _kh(i), "g", "IS 1893", "Up and down shaking of half as much is tried both ways."), "A fraction of the weight of everything."),
            _why(_step("Share of the weight that pushes now", "Mononobe-Okabe", None, r["kae"], "", "IS 1893", "The extra push acts at half the height."), "Shaken earth holds itself less well."),
            _why(_step("Safety against tipping over", None, f"{_n(w['Ms'], 1)} / {_n(w['Mo'] + w['upliftM'], 1)}", w["over"], "times", "IS 14458-2", f"At least {_n(w['needOver'], 1)}."), "Checked with the earth and the wall shaking together."),
            _why(_step("Safety against sliding", None, f"push {_n(w['P'], 1)} kN", w["slide"], "times", None, f"At least {_n(w['needSlide'], 2)}."), "Sliding nearly always decides in an earthquake."),
        ]))
    if r.get("blocked"):
        b = r["blocked"]
        out.append(_section("If the drains block", "Not a check the wall must pass, but it shows what the drains are worth.", [
            _why(_step("Safety against tipping over", None, "all the water behind the wall", b["over"], "times"), "Water pushes more than twice as hard as earth."),
            _why(_step("Safety against sliding", None, None, b["slide"], "times", None, "Below 1.0 the wall would move." if b["falls"] else None), "So the holes must be cleaned before every monsoon."),
        ]))
    return out


def _gravity_steps(i, r):
    c = r["checks"]
    return [_section("Inside the wall", "There are no bars, so the concrete must never be stretched. The wall is cut every eighth of its height, and each cut is checked like the base.", [
        _why(_step("Lowest pressure across any cut", "N/w (1 - 6e/w)", c["bendingTension"].get("note"), c["bendingTension"]["provided"], "N/mm2", None, "At least 0: the whole cut stays pressed together."), "Plain concrete cracks as soon as it is pulled."),
        _why(_step("Highest pressure across any cut", "N/w (1 + 6e/w)", None, c["bendingPress"]["provided"], "N/mm2", "IS 456 Table 21", f"At most {_n(c['bendingPress']['required'], 1)}."), "Concrete is very strong when squeezed."),
        _why(_step("Sliding along a joint", "0.6 x weight above / push above", c["shearJoint"].get("note"), c["shearJoint"]["provided"], "times", None, "At least 1.5. Joints must be rough and clean."), "The wall is cast in lifts, one on top of the other."),
    ])]


def _bar_steps(b, where, formula, face):
    return [
        _why(_step(f"Moment {where}", formula, None, b["mu"], "kN.m/m", "Cl. 36.4.1"), "Loads are raised by half for strength."),
        _why(_step("Steel for bending", "Ast = 0.5 fck/fy (1 - sqrt(1 - 4.6 Mu / (fck b d^2))) b d", f"Mu = {_n(b['mu'], 1)}, d = {_n(b['d'], 0)}", b["astRequired"], "mm2/m", "Annex G-1.1(b)"), face),
        _why(_step("Bars", None, b["notation"], b["astProvided"], "mm2/m", "Cl. 26.5.2.1", f"At least {_n(b['astMin'], 0)} mm2/m."), "A standard bar at a round spacing."),
        _why(_step("Shear stress", "Vu / d", f"{_n(b['vu'], 1)} / {_n(b['d'], 0)}", b["tauV"], "N/mm2", "Cl. 40.1", f"The concrete can carry {_n(b['tauC'], 2)}."), "There are no stirrups, so the concrete alone must carry this."),
    ]


def _counterfort_steps(i, r):
    L, rb = r["span"] / 1000, r["ribBars"]
    out = [_section("Upright slab between the ribs", f"The slab spans {_n(L, 1)} m sideways from rib to rib, like a floor standing on its edge.", [
        _why(_step("Pressure at its foot", None, None, r["press"], "kN/m2"), "The push is hardest at the bottom, so the bottom strip decides."), *_bar_steps(r["stemBars"], "at a rib", "1.5 w L^2 / 10", "The earth side is stretched at the ribs and the front between them, so both faces get these bars.")]),
        _section("Foot of the upright slab", "The base holds the bottom of the slab too, so it also bends upwards there.", _bar_steps(r["upright"], "at the foot", "1.5 x 0.05 w L^2", "Upright bars, both faces.")[:3]),
        _section("Heel between the ribs", "The earth on the heel presses it down between the ribs, and the soil pushes back.", [
            _why(_step("Net load at the end of the heel", "earth + concrete - soil pressure", None, r["hang"], "kN/m2"), "The soil presses least there, so the net load is highest."), *_bar_steps(r["heelBars"], "at a rib", "1.5 w L^2 / 10", "Both faces get these bars.")]),
        _section("Bars in the toe", "The part in front is pushed up by the ground.", _bar_steps(r["toeBars"], "where the toe meets the wall", "1.5 x moment", "The bottom is stretched, so the bars go near the bottom."))]
    steps = [_why(_step("Moment at the foot of a rib", "1.5 x moment of the push x spacing", f"{_n(L, 1)} m of wall", rb["mu"], "kN.m"), "Each rib holds one whole spacing of wall.")]
    if rb.get("n"):
        steps += [
            _why(_step("Steel along the sloping back", None, f"{rb['notation']}, d = {_n(rb['d'], 0)} mm square to the bars", rb["astProvided"], "mm2", "Annex G-1.1(b)", f"Needed: {_n(rb['astRequired'], 0)}."), "The back edge of the rib is stretched, like the back of a bow."),
            _why(_step("Shear after the slope is counted", "Vu - Mu tan(a) / d", f"{_n(rb['vu'], 0)} - ...", rb["net"], "kN", "Cl. 40.1.1", f"Stress {_n(rb['tauV'], 2)} N/mm2; the concrete carries {_n(rb['tauC'], 2)}."), "The sloping bars carry part of the push themselves."),
            _why(_step("Level ties", None, r["levelTies"]["notation"], r["levelTies"]["astProvided"], "mm2/m", "Cl. 40.4", f"Needed: {_n(r['levelTies']['astRequired'], 0)}."), "They stop the upright slab from being pulled off the rib, and carry the shear."),
            _why(_step("Upright ties", None, r["uprightTies"]["notation"], r["uprightTies"]["astProvided"], "mm2/m", None, f"Needed: {_n(r['uprightTies']['astRequired'], 0)}."), "They hang the heel from the rib."),
        ]
    return out + [_section("Ribs", "A rib is a beam standing up that gets deeper downwards.", steps)]


def _strength_steps(i, r):
    out = []
    for key, title, intro, where, face in (
            ("stemBars", "Bars in the wall", "The wall is a cantilever standing up: held at the foot, free at the top.", "at the foot of the wall", "The earth side is stretched, so the main bars go near that face."),
            ("toeBars", "Bars in the toe", "The part in front is pushed up by the ground.", "where the toe meets the wall", "The bottom is stretched, so the bars go near the bottom."),
            ("heelBars", "Bars in the heel", "The part behind is pressed down by the earth standing on it.", "where the heel meets the wall", "The top is stretched here, so the bars go near the top.")):
        b = r[key]
        steps = [
            _why(_step(f"Moment {where}", "1.5 x moment", None, b["mu"], "kN.m/m", "Cl. 36.4.1"), "Loads are raised by half for strength."),
            _why(_step("Steel for bending", "Ast = 0.5 fck/fy (1 - sqrt(1 - 4.6 Mu / (fck b d^2))) b d", f"Mu = {_n(b['mu'], 1)}, d = {_n(b['d'], 0)}", b["astRequired"], "mm2/m", "Annex G-1.1(b)"), face),
            _why(_step("Smallest steel allowed", None, None, b["astMin"], "mm2/m", "Cl. 26.5.2.1"), "Holds cracks from drying and temperature."),
            _why(_step("Bars", None, b["notation"], b["astProvided"], "mm2/m"), "A standard bar at a round spacing."),
            _why(_step("Shear stress", "Vu / d", f"{_n(b['vu'], 1)} / {_n(b['d'], 0)}", b["tauV"], "N/mm2", "Cl. 40.1", f"The concrete can carry {_n(b['tauC'], 2)}."), "There are no stirrups, so the concrete alone must carry this."),
        ]
        if key == "stemBars":
            if b["stop"]:
                steps.append(_why(_step("Every second bar may stop at", "where half the bars are enough, plus d or 12 diameters", None, float(b["stop"]), "mm above the base", "Cl. 26.2.3"),
                                  "Higher up the earth pushes less, so half the bars do the job and steel is saved."))
            steps.append(_why(_step("Grip of the bars in the base", "Ld", None, r["ld"], "mm", "Cl. 26.2.1", f"Go down to the bottom of the base and turn {_n(r['leg'], 0)} mm forward, into the toe."), "A bar must be buried deep enough not to pull out."))
        out.append(_section(title, intro, steps))
    return out


def _key_steps(i, r):
    out, first = [], r["rows"][0]
    if r["key"]:
        out.append(_section("Key under the base", "A short tooth of concrete that bites into the ground.", [
            _why(_step("Push of the ground on the key", "0.5 Kp gamma (h2^2 - h1^2)", f"Kp = {_n(r['kp'], 2)}, key {_n(r['key'], 0)} mm", first["passive"], "kN/m", None, "The earth in front must stay in place for this to work."),
                 "Earth in front resists being pushed much harder than loose earth pushes."),
        ]))
    return out


def _kh(i) -> float:
    from retaining_wall import ZONES

    return ZONES[i["zone"]] / 2


def build_wall_bbs(i: dict[str, Any], r: dict[str, Any], member: str = "W1") -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    c, length = i["cover"], i.get("length") or 1.0
    if r.get("kind") == "gravity":
        return totals(member, [], ["A gravity wall has no bars. It needs "
                                   f"{r['concrete'] * length:.1f} m3 of plain concrete for {length:g} m of wall."])
    ribs = r.get("kind") == "counterfort"
    if ribs:  # whole spacings
        bays = max(math.ceil(length * 1000 / r["span"] - 1e-9), 1)
        length = bays * r["span"] / 1000
    st = r["stemBars"]
    hs = r["geometry"]["hs"] * 1000

    def add(what, b, spacing, straight, legs=(), note="", across=None, faces=1):
        count = (math.ceil((length * 1000 if across is None else across) / max(spacing, 10)) + (1 if length > 1 or across is not None else 0)) * faces
        rows.append({"mark": f"{member}-{len(rows) + 1}", "description": what, "shape": "Straight" if not legs else f"{len(legs)} bend{'s' if len(legs) > 1 else ''}",
                     "shapeDims": f"{straight:.0f} straight" + "".join(f" + {x:.0f} leg" for x in legs), "dia": b["dia"], "count": count,
                     "cuttingLength": straight + sum(legs) - 2 * b["dia"] * len(legs), "note": f"@ {spacing:g} c/c{note}"})

    down = r["base"] - c
    if ribs:
        run, up = length * 1000 - 2 * c, r["upright"]
        add("Bars along the wall, both faces", st, st["spacing"], run, across=hs, faces=2)
        add("Upright bars, both faces", up, up["spacing"], hs - c + down, (12 * up["dia"],), faces=2)
        add("Bars along the heel, top and bottom", r["heelBars"], r["heelBars"]["spacing"], run, across=r["heel"], faces=2)
        add("Toe bars, bottom of the base", r["toeBars"], r["toeBars"]["spacing"], r["B"] - 2 * c, (8 * r["toeBars"]["dia"],) * 2)
        add("Bars across the base, top", r["baseAlong"], r["baseAlong"]["spacing"], r["B"] - 2 * c)
        add("Bars along the toe", r["baseAlong"], r["baseAlong"]["spacing"], run, across=r["toe"] + r["stem"])
        rb, count = r["ribBars"], bays + 1

        def per_rib(what, dia, n, straight, legs, note):
            rows.append({"mark": f"{member}-{len(rows) + 1}", "description": what, "shape": f"{len(legs)} bends" if legs else "Straight", "shapeDims": f"{straight:.0f} straight" + "".join(f" + {x:.0f} leg" for x in legs),
                         "dia": dia, "count": n * count, "cuttingLength": straight + sum(legs) - 2 * dia * len(legs), "note": note})

        if rb.get("n"):
            per_rib("Rib bars, along the sloping back", rb["dia"], rb["n"], math.hypot(hs, r["heel"]) + down, (1000,), f"{rb['n']} in each of {count} ribs, leg forward in the base")
        for key, what, high, deep in (("levelTies", "Level ties, wall to rib", hs, r["heel"] / 2 + r["stem"]), ("uprightTies", "Upright ties, heel to rib", r["heel"], hs / 2 + r["base"])):
            t = r[key]
            per_rib(what, t["dia"], math.ceil(high / t["spacing"]) + 1, 2 * (deep - 2 * c) + r["rib"] - 2 * c, (150, 150), f"@ {t['spacing']} c/c, average length: they get shorter along the slope")
        if r["key"]:
            add("U-bars in the key", up, up["spacing"], r["stem"] - 2 * c, (r["base"] + r["key"] - 2 * c,) * 2)
        return totals(member, rows, [f"For {bays} spacing{'s' if bays > 1 else ''} of {r['span']} mm, {length:g} m of wall with {count} ribs.", "Laps are not counted: bars are sold 12 m long. Bend deduction 2 x dia per 90 deg bend. Add wastage."])
    half = st["stop"] is not None
    add("Main bars, earth side, full height", st, st["spacing"] * (2 if half else 1), hs - c + down, (r["leg"],), ", leg at the bottom into the toe")
    if half:
        add("Main bars, earth side, short", st, st["spacing"] * 2, st["stop"] + down, (r["leg"],), ", between the long ones")
    add("Upright bars, front face", r["front"], r["front"]["spacing"], hs - c + down, (12 * r["front"]["dia"],))
    run = length * 1000 - 2 * c if length > 1 else 1000
    add("Bars along the wall, both faces", r["along"], r["along"]["spacing"], run, across=hs, faces=2)
    add("Toe bars, bottom of the base", r["toeBars"], r["toeBars"]["spacing"], r["B"] - 2 * c, (8 * r["toeBars"]["dia"],) * 2)
    add("Heel bars, top of the base", r["heelBars"], r["heelBars"]["spacing"], r["B"] - 2 * c, (8 * r["heelBars"]["dia"],) * 2)
    add("Bars along the base, top and bottom", r["baseAlong"], r["baseAlong"]["spacing"], run, across=r["B"] - 2 * c, faces=2)
    if r["key"]:
        side = r["base"] + r["key"] - 2 * c
        add("U-bars in the key", st, st["spacing"], r["stem"] - 2 * c, (side, side))
    return totals(member, rows, [
        f"For {length:g} m of wall. " + ("Enter the length of the wall for the full list. " if length <= 1 else "Joints in the wall need extra bars and laps. "),
        "Laps are not counted: bars are sold 12 m long. Bend deduction 2 x dia per 90 deg bend. Unit weight = dia^2 / 162.2 kg/m. Add wastage.",
    ])
