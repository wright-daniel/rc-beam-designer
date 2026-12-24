"""
footing_pad.py

One isolated pad footing under a column, IS 456:2000 Cl. 34.
(footing_design.py is the older desktop version.)

Inputs: colShape ("rect" or "circ"), colB and colD (mm), colFck, colBarDia
and colBars (bars in the column), the unfactored loads at the top of the
footing: pDead, pLive (kN), mxDead, mxLive (bending along the column's depth
colD, so along the length L), myDead, myLive (along the width B); soil: sbc
(safe bearing capacity, kN/m2) and depth (m, ground to underside); fck, fy,
cover, exposure; earthquake: {"axial", "mx", "my", "both"} unfactored, or None
(both as in column_design_rc.py).
offL, offB (mm): how far the middle of the footing is from the column along L and
B, 0 if left out. The moments given are then about the middle of the footing.
L, B and D (mm) fix the size; each one left out is chosen here.

Method
- Soil: the whole pressure, with the footing and the earth above it, is kept
  within sbc. No increase of sbc for earthquakes, and no lifting at the
  edges. Both are on the safe side.
- Factored net pressure varies in a straight line. Along each direction the
  strip at the more loaded edge is designed.
- Off the middle, the longer overhang is designed as if it were also at the more
  loaded edge.
- Bending at the column face, one-way shear at d, punching at d/2 with the
  share of the moment that passes by shear (Cl. 31.6.2.2, 31.6.3, 34.2).
- The short-way bars are spaced everywhere as the central band needs
  (Cl. 34.3.1(c)).
- A round column is replaced by the square that fits inside it.
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
from code_limits import EXPOSURE, MIN_RC_GRADE, _check
from column_design_rc import breakdown, verdict
from database import get_development_length, interpolate_tau_c
from slab_panel import min_steel_percent, moment_capacity, steel_for

SOIL_UNIT, CONCRETE_UNIT = 18.0, 25.0
BARS = (10, 12, 16, 20)
GRADES = (20, 25, 30, 35, 40)
MIN_THICK, MAX_THICK, MAX_SIDE = 300, 1500, 6000
MIN_SPACING, MAX_SPACING = 80, 300
STEP = 50
# For choosing between sizes: concrete per m3, steel per kg
CONCRETE_COST, STEEL_COST = 5000.0, 70.0


def validate(i: dict[str, Any]) -> list[dict[str, str]]:
    e: list[dict[str, str]] = []

    def err(field, message):
        e.append({"field": field, "message": message})

    circ = i.get("colShape") == "circ"
    if i.get("colShape") not in ("rect", "circ"):
        err("colShape", "Choose rectangular or round")
    for k, name in (("colD", "Diameter" if circ else "Column depth"), ("sbc", "Safe bearing capacity"), ("depth", "Depth"), ("cover", "Cover")) + (
            () if circ else (("colB", "Column width"),)):
        if not i.get(k):
            err(k, f"{name} must be more than 0")
    if i.get("fck") not in GRADES:
        err("fck", "Choose a concrete grade from M20 to M40")
    if i.get("colFck") not in GRADES + (45, 50):
        err("colFck", "Choose the column's concrete grade")
    if i.get("fy") not in (250, 415, 500, 550):
        err("fy", "Choose Fe250, Fe415, Fe500 or Fe550")
    if i.get("colBarDia") not in (12, 16, 20, 25, 32):
        err("colBarDia", "Choose the bar size used in the column")
    if not i.get("colBars") or i["colBars"] < 4 or i["colBars"] != int(i["colBars"]):
        err("colBars", "Enter how many bars the column has, 4 or more")
    if i.get("exposure") and i["exposure"] not in EXPOSURE:
        err("exposure", "Unknown exposure")
    if (i.get("pDead") or 0) + (i.get("pLive") or 0) <= 0:
        err("pDead", "Enter the load from the column")
    if not e:
        for k, col in (("L", i["colD"]), ("B", i["colD"] if circ else i["colB"])):
            if i.get(k) and i[k] < col + 200:
                err(k, f"Must be at least {col + 200:g} mm for this column")
        if i.get("D") and i["D"] > i["depth"] * 1000:
            err("D", "The footing is thicker than its depth below ground")
        if i["depth"] * 1000 < MIN_THICK:
            err("depth", "Must be at least 0.3 m")
    return e


def _other_way(eq) -> float:
    return quake.OTHER_WAY if eq.get("both", True) and eq.get("mx") and eq.get("my") else 0.0


def _loads(i, factors) -> dict[str, float]:
    fd, fl, fe, sign, axis = factors
    eq = i.get("earthquake") or {}
    g = lambda k: i.get(k) or 0.0  # noqa: E731
    e = lambda k: eq.get(k) or 0.0  # noqa: E731
    other = _other_way(eq)
    m = quake.at_once(eq, axis, other) if fe else {"x": 0.0, "y": 0.0}
    return {"p": fd * g("pDead") + fl * g("pLive") + sign * fe * e("axial") * (1 + other),
            "mx": fd * g("mxDead") + fl * g("mxLive") + fe * m["x"],
            "my": fd * g("myDead") + fl * g("myLive") + fe * m["y"]}


def _cases(i) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(unfactored cases for the soil, factored cases for the concrete)"""
    soil = [("DL + LL", 1.0, 1.0, 0.0)]
    strength = [("1.5 (DL + LL)", 1.5, 1.5, 0.0)]
    if i.get("earthquake"):
        soil += [("DL + LL ± EL", 1.0, 1.0, 1.0), ("DL ± EL", 1.0, 0.0, 1.0)]
        strength += quake.COMBINATIONS
    out = []
    for group in (soil, strength):
        rows = []
        for name, fd, fl, fe in group:
            for axis in (("x", "y") if fe else ("",)):
                for sign in ((1, -1) if fe and i["earthquake"].get("axial") else (1,)):
                    label = f"{name.replace('±', '+' if sign > 0 else '-') if fe and i['earthquake'].get('axial') else name}{', ' + quake.direction(axis, _other_way(i['earthquake'])) if axis else ''}"
                    rows.append({"name": label, **_loads(i, (fd, fl, fe, sign, axis))})
        out.append(rows)
    return out[0], out[1]


def _cover_weight(i, thick) -> float:
    """Footing and earth above it, kN/m2."""
    return CONCRETE_UNIT * thick / 1000 + SOIL_UNIT * max(i["depth"] - thick / 1000, 0.0)


def _pressures(row, L, B, extra=0.0) -> tuple[float, float]:
    l, b = L / 1000, B / 1000
    mean = row["p"] / (l * b) + extra
    swing = 6 * row["mx"] / (b * l * l) + 6 * row["my"] / (l * b * b)
    return mean + swing, mean - swing


def _soil_ok(i, soil, L, B, thick) -> bool:
    w = _cover_weight(i, thick)
    for row in soil:
        high, low = _pressures(row, L, B, w)
        if high > i["sbc"] * (1 + 1e-9) or low < 0:
            return False
    return True


def _plan_sizes(i, soil, thick, cb, cd) -> list[tuple[int, int]]:
    """Least area for a few shapes: equal overhangs, or with a moment also
    longer along L or B."""
    if i.get("L") and i.get("B"):
        return [(i["L"], i["B"])]
    out = []
    even = cd - cb
    level = not any(row["mx"] or row["my"] for row in soil)
    for shift in ((0,) if level or i.get("L") or i.get("B") else (0, 300, 600, 900, -300, -600, -900)):
        for side in range(max(STEP * math.ceil((max(cb, cd) + 300) / STEP), 600), MAX_SIDE + 1, STEP):
            L = i.get("L") or (side if i.get("B") else STEP * round((side + even + shift) / STEP))
            B = i.get("B") or side
            if L < cd + 200 + 2 * (i.get("offL") or 0) or B < cb + 200 + 2 * (i.get("offB") or 0):
                continue
            if not cd + 200 <= L <= MAX_SIDE or not 0.5 <= L / B <= 2.0 and not (i.get("L") or i.get("B")):
                continue
            if _soil_ok(i, soil, L, B, thick):
                out.append((L, B))
                break
    return sorted(set(out), key=lambda s: s[0] * s[1])[:3]


def _direction(i, rows, side, other, col, d, dia, thick, along, band) -> dict[str, Any]:
    """Bending and one-way shear per metre width, for bars running along `side`."""
    a = ((side - col) / 2 + (i.get("off" + along) or 0)) / 1000
    s, o = side / 1000, other / 1000
    m_long, m_other = ("mx", "my") if along == "L" else ("my", "mx")
    best = {"mu": 0.0, "vu": 0.0}
    for row in rows:
        mean = row["p"] / (s * o) + 6 * row[m_other] / (s * o * o)  # the more loaded side strip
        swing = 6 * row[m_long] / (o * s * s)
        edge = mean + swing
        at = lambda x: edge - 2 * swing * x / s  # noqa: E731  x from the edge
        face = at(a)
        mu = a * a / 6 * (face + 2 * edge)
        reach = a - d / 1000
        vu = reach * (edge + at(reach)) / 2 if reach > 0 else 0.0
        if mu > best["mu"]:
            best.update(mu=mu, edge=edge, face=face, case=row["name"])
        if vu > best["vu"]:
            best.update(vu=vu, vuCase=row["name"], reach=reach, vEdge=edge, vAt=at(reach))
    fck, fy = i["fck"], i["fy"]
    ast_min = min_steel_percent(fy) / 100 * 1000 * thick
    ast = steel_for(best["mu"], d, fck, fy)
    need = max((ast or 0.0) * band, ast_min)
    limit = min(3 * d, MAX_SPACING)
    bar = math.pi / 4 * dia * dia
    spacing = int(math.floor(min(bar * 1000 / need, limit) / 10 + 1e-9) * 10)
    tau_v = best["vu"] / d  # kN/m over mm = N/mm2
    first = spacing
    tau_c = lambda sp: interpolate_tau_c(fck, 100 * bar * 1000 / sp / (1000 * d))  # noqa: E731
    while spacing > MIN_SPACING and tau_c(spacing) < tau_v:
        spacing -= 10
    if spacing >= 10 and tau_c(spacing) < tau_v:
        spacing = first  # more steel is not enough
    area = bar * 1000 / spacing if spacing >= 10 else 0.0
    return {**best, "along": along, "a": a * 1000, "d": d, "dia": dia, "band": band, "astMoment": ast, "astMin": ast_min, "astRequired": need,
            "spacing": spacing, "maxSpacing": limit, "astProvided": area, "muR": moment_capacity(area, d, fck, fy), "pt": 100 * area / (1000 * d),
            "tauV": tau_v, "tauC": tau_c(max(spacing, 10)), "forShear": spacing < first, "tooThin": ast is None,
            "notation": f"{dia}\u00d8 @ {spacing} mm c/c"}


def _punching(i, rows, L, B, cb, cd, d) -> dict[str, Any]:
    c1, c2 = cd + d, cb + d  # along L, along B
    b0 = 2 * (c1 + c2)
    fck = i["fck"]
    ks = min(1.0, 0.5 + min(cb, cd) / max(cb, cd))
    allowed = ks * 0.25 * math.sqrt(fck)
    out = {"d": d, "b0": b0, "ks": ks, "allowed": allowed, "side1": c1, "side2": c2, "tau": 0.0, "vu": 0.0, "case": rows[0]["name"]}
    if c1 >= L or c2 >= B:
        return out
    net, area = 1 - c1 * c2 / (L * B), b0 * d
    turn = {}  # the stress for each kN.m, which only depends on the size
    for m, x, y in (("mx", c1, c2), ("my", c2, c1)):
        share = 1 - 1 / (1 + 2 / 3 * math.sqrt(x / y))
        turn[m] = share * 1e6 * (x / 2) / (d * x ** 3 / 6 + x * d ** 3 / 6 + d * y * x * x / 2)
    tx, ty = turn["mx"], turn["my"]
    for row in rows:
        vu = row["p"] * net
        tau = vu * 1000 / area + tx * row["mx"] + ty * row["my"]
        if tau > out["tau"]:
            out.update(tau=tau, vu=vu, case=row["name"])
    return out


def _transfer(i, rows, L, B, cb, cd, D, d) -> dict[str, Any]:
    """Load from column to footing, Cl. 34.4."""
    a1 = cb * cd
    grow = min(4 * D, L - cd - 2 * (i.get("offL") or 0), B - cb - 2 * (i.get("offB") or 0))
    a2 = (cb + grow) * (cd + grow)
    spread = min(math.sqrt(a2 / a1), 2.0)
    pu = max(r["p"] for r in rows)
    in_footing, in_column = 0.45 * i["fck"] * spread * a1 / 1000, 0.45 * i["colFck"] * a1 / 1000
    bearing = min(in_footing, in_column)
    bar = math.pi / 4 * i["colBarDia"] ** 2
    have = i["colBars"] * bar
    excess = max(pu - bearing, 0.0)
    need = max(excess * 1000 / (0.67 * i["fy"]), 0.005 * a1)
    extra = max(0, math.ceil((need - have) / bar - 1e-9))
    extra += extra % 2
    stress = excess * 1000 / (have + extra * bar)
    ld = get_development_length(i["fck"], i["fy"], i["colBarDia"])
    # Compression bond is 25% better (Cl. 26.2.1.1); only the load beyond bearing is in the bars.
    ld_c = max(0.8 * ld * stress / (0.87 * i["fy"]), 200.0)
    moments = any(r["mx"] or r["my"] for r in rows)
    leg = max(300.0, math.ceil((ld - d) / 50) * 50) if moments else 300.0
    return {"pu": pu, "a1": a1, "a2": a2, "spread": spread, "inFooting": in_footing, "inColumn": in_column, "bearing": bearing, "excess": excess,
            "need": need, "have": have, "extra": extra, "ldCompression": ld_c, "available": d, "ldTension": ld, "leg": leg, "moments": moments}


def _try(i, soil, rows, L, B, D, dia, cb, cd) -> dict[str, Any]:
    d_l = D - i["cover"] - dia / 2
    d_b = d_l - dia
    long_l = L >= B
    beta = max(L, B) / min(L, B)
    band = 2 * beta / (beta + 1)  # share of the short-way steel in the central band, spread over all
    r = {"L": L, "B": B, "D": D, "barDia": dia, "beta": beta,
         "alongL": _direction(i, rows, L, B, cd, d_l, dia, D, "L", 1.0 if long_l else band),
         "alongB": _direction(i, rows, B, L, cb, d_b, dia, D, "B", band if long_l else 1.0),
         "punching": _punching(i, rows, L, B, cb, cd, (d_l + d_b) / 2), "transfer": _transfer(i, rows, L, B, cb, cd, D, d_b)}
    w = _cover_weight(i, D)
    worst = max(soil, key=lambda s: _pressures(s, L, B)[0])
    least = min(soil, key=lambda s: _pressures(s, L, B)[1])
    r["soil"] = {"cover": w, "high": _pressures(worst, L, B, w)[0], "case": worst["name"], "low": _pressures(least, L, B, w)[1],
                 "lowCase": least["name"], "p": worst["p"], "mx": worst["mx"], "my": worst["my"]}
    kg = sum(s["astProvided"] * o / 1000 * side / 1000 * 7850e-6 for s, o, side in ((r["alongL"], B, L), (r["alongB"], L, B)))
    r["steel"] = kg
    r["cost"] = L * B * D / 1e9 * CONCRETE_COST + kg * STEEL_COST
    r["checks"] = _checks(i, r)
    r["verdictBreakdown"] = breakdown(r["checks"], _GROUPS)
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], "footing")
    return r


def design_footing(inputs: dict[str, Any]) -> dict[str, Any]:
    i = dict(inputs)
    circ = i["colShape"] == "circ"
    cd = cb = i["colD"] / math.sqrt(2) if circ else i["colD"]
    if not circ:
        cb = i["colB"]
    soil, rows = _cases(i)
    deepest = min(MAX_THICK, STEP * math.floor(i["depth"] * 1000 / STEP + 1e-9))
    best, failed, found_at = None, None, None
    for D in ([i["D"]] if i.get("D") else range(MIN_THICK, max(deepest, MIN_THICK) + 1, STEP)):
        if found_at and D > found_at + 3 * STEP:
            break  # thicker only adds concrete from here
        for L, B in _plan_sizes(i, soil, D, i["colD"] if circ else cb, i["colD"]) or ([(i["L"], i["B"])] if i.get("L") and i.get("B") else []):
            for dia in BARS:
                r = _try(i, soil, rows, L, B, D, dia, cb, cd)
                if r["verdict"] == "SAFE":
                    found_at = found_at or D
                    if best is None or r["cost"] < best["cost"] - 1:
                        best = r
                else:
                    bad = sum(c["status"] == "UNSAFE" for c in r["checks"].values())
                    if failed is None or (bad, r["cost"]) < failed[0]:
                        failed = ((bad, r["cost"]), r)
    r = best or (failed[1] if failed else None)
    if r is None:  # no size keeps the soil within its limit
        w = _cover_weight(i, i.get("D") or MIN_THICK)
        L, B = i.get("L") or MAX_SIDE, i.get("B") or MAX_SIDE
        r = _try(i, soil, rows, L, B, i.get("D") or min(deepest, 1000), 16, cb, cd)
        r["noSize"] = w >= i["sbc"] or not (i.get("L") and i.get("B"))
    r["column"] = {"b": cb, "D": cd, "circ": circ}
    r["loadCases"] = {"soil": soil, "strength": rows}
    if r["verdict"] == "SAFE" and not i.get("earthquake"):
        r["verdictReason"] = "All checks satisfied for the loads entered. Earthquake forces are not included."
    return r


def _checks(i, r) -> dict[str, dict[str, Any]]:
    c: dict[str, dict[str, Any]] = {}
    q = r["soil"]
    c["soilPressure"] = _check("Pressure on the soil \u2264 safe bearing capacity (Cl. 34.1)", "Soil pressure", i["sbc"], q["high"],
                               q["high"] <= i["sbc"] * (1 + 1e-9), "kN/m\u00b2", "\u2264", f"Worst case: {q['case']}. Includes the footing and the earth above it.",
                               "Make the footing larger.")
    c["uplift"] = _check("The footing presses on the soil everywhere", "No lifting", 0.0, q["low"], q["low"] >= 0, "kN/m\u00b2", "\u2265",
                         f"Lowest pressure, {q['lowCase']}.", "Make the footing longer in the direction of the moment.")
    for key, s in (("L", r["alongL"]), ("B", r["alongB"])):
        way = "length" if key == "L" else "width"
        c[f"bending{key}"] = _check(f"Bending strength along the {way} (Cl. 34.2.3)", "Bending", s["mu"], s["muR"],
                                    not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN\u00b7m/m", "\u2265", s["notation"], "Make the footing thicker.")
        c[f"shear{key}"] = _check(f"One-way shear along the {way} (Cl. 34.2.4.1(a))", "Shear", s["tauC"], s["tauV"], s["tauV"] <= s["tauC"], "N/mm\u00b2",
                                  "\u2264", None, "Make the footing thicker.")
    p = r["punching"]
    c["punching"] = _check("Punching around the column (Cl. 31.6.3)", "Punching", p["allowed"], p["tau"], p["tau"] <= p["allowed"], "N/mm\u00b2", "\u2264",
                           f"Worst case: {p['case']}.", "Make the footing thicker.")
    s = min(r["alongL"], r["alongB"], key=lambda x: x["spacing"])
    c["spacingMin"] = _check("Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, s["spacing"], s["spacing"] >= MIN_SPACING,
                             "mm", "\u2265", None, "Make the footing thicker.")
    s = min(r["alongL"], r["alongB"], key=lambda x: x["astProvided"])
    c["minimumSteel"] = _check(f"Minimum steel {min_steel_percent(i['fy']):g}% (Cl. 34.5.1)", "Minimum steel", s["astMin"], s["astProvided"],
                               s["astProvided"] >= s["astMin"] * (1 - 1e-9), "mm\u00b2/m", "\u2265")
    ld = get_development_length(i["fck"], i["fy"], r["barDia"])
    r["ld"] = ld
    run = min(r["along" + k]["a"] - 2 * (i.get("off" + k) or 0) for k in "LB") - i["cover"]
    bend = run < ld
    r["bend"] = bend
    c["anchorage"] = _check("Bars past the column face \u2265 Ld (Cl. 34.2.4.3)", "Anchorage", ld, run + (8 * r["barDia"] if bend else 0),
                            run + (8 * r["barDia"] if bend else 0) >= ld, "mm", "\u2265", "Counts a 90\u00b0 bend at the ends." if bend else None,
                            "Use a larger footing or stronger concrete.")
    t = r["transfer"]
    capacity = t["bearing"] + 0.67 * i["fy"] * (t["have"] + t["extra"] * math.pi / 4 * i["colBarDia"] ** 2) / 1000
    c["transferBearing"] = _check("Column load passes into the footing (Cl. 34.4)", "Load transfer", t["pu"], capacity, capacity >= t["pu"], "kN", "\u2265",
                                  f"Add {t['extra']} dowels of {i['colBarDia']} mm beside the column bars." if t["extra"] else "Concrete bearing plus the column bars.")
    c["transferLength"] = _check("Column bars grip in the footing (Cl. 26.2, 34.4)", "Column bar length", t["ldCompression"], t["available"],
                                 t["available"] >= t["ldCompression"], "mm", "\u2265", None, "Make the footing thicker, or use smaller column bars.")
    grade, exposure = MIN_RC_GRADE, i.get("exposure")
    need = 50.0
    if exposure:
        table, grade = EXPOSURE[exposure]
        need = max(need, table)
    c["nominalCover"] = _check("Nominal cover for footings (Cl. 26.4.2.2)", "Cover", need, i["cover"], i["cover"] >= need, "mm", "\u2265", None,
                               f"Increase the cover to at least {need:.0f} mm.")
    c["concreteGrade"] = _check("Concrete grade (Table 5)" if exposure else "Concrete grade (Cl. 6.1.2)", "Concrete grade", grade, i["fck"], i["fck"] >= grade,
                                "N/mm\u00b2", "\u2265", None, f"Use M{grade} or better.")
    return c


_GROUPS = [("Soil", ("soil", "uplift")), ("Bending", "bending"), ("Shear", "shear"), ("Punching", "punching"), ("Column to footing", "transfer"),
           ("Bars", ("spacing", "minimumSteel", "anchorage")), ("Durability", ("nominalCover", "concreteGrade"))]
