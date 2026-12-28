"""
column_design_rc.py

One reinforced concrete column to IS 456:2000, with IS 13920:2016 detailing
and earthquake forces where asked for. (column_design.py is the older, axial
only, desktop version.)

Inputs: shape ("rect" or "circ"), b and D (mm; D is the diameter of a round
column), height (m, clear, between floors), ends (Table 28 key), cover, fck,
fy, exposure, ductile, and the unfactored loads at the column: pDead, pLive
(kN), mxDead, mxLive (moment bending the column about the axis that uses the
depth D), myDead, myLive (about the other axis). The column's own weight is
added.

earthquake: {"mode": "given", "axial", "mx", "my"} from a frame analysis, or
{"mode": "estimate", ...} with the building data of earthquake.py plus
beamSpan and position ("inner" or "outer").

"ordinary": True allows a frame without IS 13920 detailing, which IS 1893 Table 9
permits in zone II only, for larger earthquake forces (R = 3).

beamStrength (kN.m): the bending strengths of the beams meeting at the joint,
added together, for the strong-column check. beamStrengthX and beamStrengthY:
the same along D and along b, where they differ. beamBarDia: largest beam bar.

The bars are chosen here from all symmetrical layouts: within 10% of the
least steel that passes every load combination, with the fewest bars.

Method
- Minimum eccentricity (Cl. 25.4) about one axis at a time; both axes when
  the column is slender.
- Slender columns get the additional moments of Cl. 39.7.1, with the
  reduction k of Cl. 39.7.1.1.
- Two-way bending by Cl. 39.6. A round column uses the resultant moment.
- The larger end moment is taken over the full height (single curvature).
- Earthquake combinations as in earthquake.py. Unless earthquake["both"] is
  False, the full force along one axis comes with 30% of the other (IS 1893
  Cl. 6.3.2.2). The push and pull then also grows by 30%, as on a corner.
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
from code_limits import EXPOSURE, MIN_RC_GRADE, _check
from column_section import balanced_load, interaction, moment_at, pure_axial
from database import get_tau_c_max, interpolate_tau_c

ENDS = {"fixed": 0.65, "partial": 0.80, "pinned": 1.00, "sway": 1.20, "free": 2.00}  # Table 28
BARS = (12, 16, 20, 25, 32)
TIES = (8, 10, 12)
GRADES = (20, 25, 30, 35, 40, 45, 50)
MIN_PT, MAX_PT = 0.8, 4.0  # Cl. 26.5.3.1; 6% allowed, 4% leaves room for laps
MIN_CLEAR = 40.0           # mm between bars, room for concrete and laps
MAX_GAP = 300.0
CONCRETE_UNIT = 25.0


def validate(i: dict[str, Any]) -> list[dict[str, str]]:
    e: list[dict[str, str]] = []

    def err(field, message):
        e.append({"field": field, "message": message})

    circ = i.get("shape") == "circ"
    if i.get("shape") not in ("rect", "circ"):
        err("shape", "Choose rectangular or round")
    for k, name in (("D", "Diameter" if circ else "Depth"), ("height", "Height"), ("cover", "Cover")) + (() if circ else (("b", "Width"),)):
        if not i.get(k):
            err(k, f"{name} must be more than 0")
    if i.get("ends") not in ENDS:
        err("ends", "Choose how the ends are held")
    if i.get("fck") not in GRADES:
        err("fck", "Choose a concrete grade from M20 to M50")
    if i.get("fy") not in (250, 415, 500, 550):
        err("fy", "Choose Fe250, Fe415, Fe500 or Fe550")
    if i.get("exposure") and i["exposure"] not in EXPOSURE:
        err("exposure", "Unknown exposure")
    if (i.get("pDead") or 0) + (i.get("pLive") or 0) <= 0:
        err("pDead", "Enter the load on the column")
    eq = i.get("earthquake")
    if eq:
        if not i.get("ductile") and not eq.get("ordinary"):
            err("ductile", "A column that resists earthquakes needs IS 13920 detailing")
        if eq.get("mode") == "given":
            if not any(eq.get(k) for k in ("axial", "mx", "my")):
                err("eqMx", "Enter the earthquake moment")
        elif eq.get("mode") == "estimate":
            for k, field in (("storeys", "eqStoreys"), ("storeyHeight", "eqStoreyHeight"), ("bays", "eqBays"),
                             ("frameSpacing", "eqFrameSpacing"), ("floorWeight", "eqFloorWeight"), ("beamSpan", "eqBeamSpan")):
                if not eq.get(k):
                    err(field, "Needed for the estimate")
            if eq.get("zone") not in quake.ZONE_FACTOR:
                err("eqZone", "Choose a zone")
            if eq.get("soil") not in quake.SOIL:
                err("eqSoil", "Choose a soil type")
            if eq.get("importance") not in quake.IMPORTANCE:
                err("eqImportance", "Choose 1, 1.2 or 1.5")
        else:
            err("eqMode", "Choose how the earthquake moments are found")
    if not e and min(i["D"], i["D"] if circ else i["b"]) - 2 * i["cover"] < 60:
        err("D", "The column is too thin for this cover")
    return e


def earthquake_forces(eq: dict[str, Any]) -> dict[str, Any]:
    """Unfactored axial load and end moments of a ground floor column."""
    both = eq.get("both", True)
    if eq["mode"] == "given":
        return {"source": "given", "both": both, "axial": eq.get("axial") or 0.0, "mx": eq.get("mx") or 0.0, "my": eq.get("my") or 0.0,
                **{k: eq[k] for k in ("mxWith", "myWith") if eq.get(k) is not None}}
    est = quake.estimate(eq, eq["beamSpan"])
    n, h, bays = est["storeys"], est["storeyHeight"], est["bays"]
    outer = eq.get("position") == "outer"
    share = 1 / (2 * bays) if outer else 1 / bays
    shear = est["vb"] * share
    squares = [j * j for j in range(1, n + 1)]
    # Portal method: only the outer columns take the push and pull of the overturning.
    overturning = sum(est["vb"] * s / sum(squares) * (j - 0.5) * h for j, s in enumerate(squares, 1))
    axial = overturning / est["base"] if outer else 0.0
    m = shear * h / 2
    return {**est, "source": "estimate", "both": both, "position": "outer" if outer else "inner", "columnShear": shear, "overturning": overturning,
            "axial": axial, "mx": m, "my": m}


def _cases(i, own, eq) -> list[dict[str, Any]]:
    pd, pl = (i.get("pDead") or 0.0) + own, i.get("pLive") or 0.0
    m = lambda axis, fd, fl: fd * (i.get(f"m{axis}Dead") or 0.0) + fl * (i.get(f"m{axis}Live") or 0.0)  # noqa: E731
    out = [{"name": "1.5 (DL + LL)", "pu": 1.5 * (pd + pl), "mx0": m("x", 1.5, 1.5), "my0": m("y", 1.5, 1.5), "quake": False}]
    if eq:
        other = quake.OTHER_WAY if eq["both"] and eq["mx"] and eq["my"] else 0.0
        push = eq["axial"] * (1 + other)
        for name, fd, fl, fe in quake.COMBINATIONS:
            for axis in ("x", "y"):
                if not eq["m" + axis] and not eq["axial"]:
                    continue
                e = quake.at_once(eq, axis, other)
                for sign in ((1, -1) if eq["axial"] else (1,)):
                    out.append({"name": f"{name.replace('±', '+' if sign > 0 else '-') if eq['axial'] else name}, {quake.direction(axis, other)}",
                                "pu": fd * pd + fl * pl + sign * fe * push,
                                "mx0": m("x", fd, fl) + fe * e["x"],
                                "my0": m("y", fd, fl) + fe * e["y"], "quake": True})
    return out


def _layouts(i, tie) -> list[dict[str, Any]]:
    D, cover = i["D"], i["cover"]
    out = []
    if i["shape"] == "circ":
        gross = math.pi / 4 * D * D
        for dia in BARS:
            a = math.pi / 4 * dia * dia
            r = D / 2 - cover - tie - dia / 2
            for n in range(6, 21):
                gap = 2 * r * math.sin(math.pi / n)
                if gap > MAX_GAP or gap - dia < max(MIN_CLEAR, dia):
                    continue
                out.append({"dia": dia, "count": n, "area": n * a, "r": r, "gapX": gap, "gapY": gap, "nx": n, "ny": n})
    else:
        b = i["b"]
        gross = b * D
        for dia in BARS:
            a = math.pi / 4 * dia * dia
            wx, wy = b - 2 * (cover + tie) - dia, D - 2 * (cover + tie) - dia
            for nx in range(2, 9):      # bars along each face of width b
                for ny in range(2, 13):  # bars along each face of depth D
                    gx, gy = wx / (nx - 1), wy / (ny - 1)
                    if max(gx, gy) > MAX_GAP or min(gx, gy) - dia < max(MIN_CLEAR, dia):
                        continue
                    n = 2 * nx + 2 * ny - 4
                    out.append({"dia": dia, "count": n, "area": n * a, "nx": nx, "ny": ny, "gapX": gx, "gapY": gy})
    for x in out:
        x["pt"] = 100 * x["area"] / gross
    return sorted((x for x in out if MIN_PT <= x["pt"] <= MAX_PT), key=lambda x: (round(x["area"]), x["count"]))


def bar_positions(i, lay, tie) -> list[tuple[float, float]]:
    """Bar centres from the middle of the column (x along b, y along D)."""
    if i["shape"] == "circ":
        return [(lay["r"] * math.sin(2 * math.pi * k / lay["count"]), lay["r"] * math.cos(2 * math.pi * k / lay["count"]))
                for k in range(lay["count"])]
    x0 = i["b"] / 2 - i["cover"] - tie - lay["dia"] / 2
    y0 = i["D"] / 2 - i["cover"] - tie - lay["dia"] / 2
    pts = []
    for k in range(lay["nx"]):
        x = -x0 + 2 * x0 * k / (lay["nx"] - 1)
        pts += [(x, -y0), (x, y0)]
    for k in range(1, lay["ny"] - 1):
        y = -y0 + 2 * y0 * k / (lay["ny"] - 1)
        pts += [(-x0, y), (x0, y)]
    return pts


def _layers(i, lay, tie, axis) -> list[tuple[float, float]]:
    a = math.pi / 4 * lay["dia"] ** 2
    rows: dict[float, float] = {}
    if i["shape"] == "circ":  # the weaker way round: no bar on the outer edge
        n = lay["count"]
        for k in range(n):
            y = round(i["D"] / 2 - lay["r"] * math.cos(2 * math.pi * (k + 0.5) / n), 3)
            rows[y] = rows.get(y, 0.0) + a
        return sorted(rows.items())
    depth = i["D"] if axis == "x" else i["b"]
    for x, y in bar_positions(i, lay, tie):
        v = round(depth / 2 + (y if axis == "x" else x), 3)
        rows[v] = rows.get(v, 0.0) + a
    return sorted(rows.items())


def _section(i, lay, tie) -> dict[str, Any]:
    fck, fy, shape = i["fck"], i["fy"], i["shape"]
    out = {"gross": math.pi / 4 * i["D"] ** 2 if shape == "circ" else i["b"] * i["D"]}
    for axis in ("x", "y"):
        if shape == "circ" and axis == "y":
            out["y"] = out["x"]
            continue
        width, depth = (i["D"], i["D"]) if shape == "circ" else (i["b"], i["D"]) if axis == "x" else (i["D"], i["b"])
        layers = _layers(i, lay, tie, axis)
        out[axis] = {"curve": interaction(shape, width, depth, layers, fck, fy), "pb": balanced_load(shape, width, depth, layers, fck, fy)}
    out["puz"] = pure_axial(out["gross"], lay["area"], fck, fy)
    return out


def _slenderness(i) -> dict[str, Any]:
    l, k = i["height"] * 1000, ENDS[i["ends"]]
    D, b = i["D"], i["D"] if i["shape"] == "circ" else i["b"]
    le = k * l
    out = {"l": l, "k": k, "le": le, "ratioX": le / D, "ratioY": le / b, "exMin": max(l / 500 + D / 30, 20.0), "eyMin": max(l / 500 + b / 30, 20.0)}
    out["slenderX"], out["slenderY"] = out["ratioX"] >= 12, out["ratioY"] >= 12
    out["slender"] = out["slenderX"] or out["slenderY"]
    return out


def _demand(i, case, s, sec) -> dict[str, Any]:
    """Design moments and the use of the section for one load case."""
    pu = case["pu"]
    squeeze = max(pu, 0.0) / 1000  # MN, so x mm gives kN.m
    D, b = i["D"], i["D"] if i["shape"] == "circ" else i["b"]
    add = {}
    for axis, depth, slender, ratio in (("x", D, s["slenderX"], s["ratioX"]), ("y", b, s["slenderY"], s["ratioY"])):
        pb, puz = sec[axis]["pb"], sec["puz"]
        k = 1.0 if puz <= pb else min(1.0, max(0.0, (puz - pu) / (puz - pb)))
        full = squeeze * depth / 2000 * ratio * ratio if slender else 0.0  # Pu D/2000 (le/D)^2
        add[axis] = {"full": full, "k": k, "value": full * k}
    mex, mey = squeeze * s["exMin"], squeeze * s["eyMin"]
    mx0, my0 = case["mx0"], case["my0"]
    cx, cy = moment_at(sec["x"]["curve"], pu), moment_at(sec["y"]["curve"], pu)
    out = {**case, "addX": add["x"], "addY": add["y"], "minX": mex, "minY": mey, "mux1": cx, "muy1": cy}
    if cx is None or cy is None or cx <= 0 or cy <= 0:
        return {**out, "mux": mx0, "muy": my0, "alpha": 2.0, "use": max(pu / sec["puz"], 1.001) if pu > 0 else 9.0}
    if i["shape"] == "circ":
        m = max(math.hypot(mx0, my0), mex) + add["x"]["value"]
        return {**out, "mux": m, "muy": 0.0, "alpha": 1.0, "use": m / cx}
    ratio = pu / sec["puz"]
    alpha = min(2.0, max(1.0, 1 + (ratio - 0.2) / 0.6))
    ways = [(max(mx0, mex), max(my0, mey))] if s["slender"] else [(max(mx0, mex), my0), (mx0, max(my0, mey))]
    best = None
    for mx, my in ways:
        mx, my = mx + add["x"]["value"], my + add["y"]["value"]
        use = (mx / cx) ** alpha + (my / cy) ** alpha
        if best is None or use > best["use"]:
            best = {"mux": mx, "muy": my, "alpha": alpha, "use": use}
    return {**out, **best}


def _choose(i, cases, s) -> tuple[dict[str, Any] | None, dict[str, Any], int]:
    """Close to the least steel that passes, with few bars. Use falls almost steadily with steel area,
    so the first pass is found by halving, then the ones just below it."""
    tie = 8
    lays = _layouts(i, tie)
    fixed = i.get("fixed")
    if fixed:
        lays = [x for x in lays if (x["dia"], x["nx"], x["ny"]) == (fixed["dia"], fixed["nx"], fixed["ny"])]
    if i.get("moreSteel"):
        lays = [x for x in lays if x["area"] > i["moreSteel"]]
    if not lays:
        return None, {}, tie
    known: dict[int, dict[str, Any]] = {}

    def look(k):
        if k not in known:
            sec = _section(i, lays[k], tie)
            rows = [_demand(i, c, s, sec) for c in cases]
            use = score = max(r["use"] for r in rows)
            if i.get("ductile") and i.get("beamStrength"):  # more steel can also make the column stronger than the beams
                score = max(use, _beams_over(i, rows))
            known[k] = {"section": sec, "cases": rows, "use": use, "score": score}
        return known[k]

    low, high = 0, len(lays) - 1
    if look(high)["score"] > 1:
        tail = range(max(0, high - 1), high + 1)
        best = min(tail, key=lambda k: look(k)["score"])
    else:
        while low < high:
            mid = (low + high) // 2
            low, high = (low, mid) if look(mid)["score"] <= 1 else (mid + 1, high)
        least = min((k for k in range(max(0, low - 8), low + 1) if look(k)["score"] <= 1), default=low)
        # Up to 10% more steel is worth it for fewer bars: fewer cross ties and more room for concrete.
        near = [k for k in range(least, min(least + 12, len(lays))) if lays[k]["area"] <= 1.1 * lays[least]["area"]]
        best = min((k for k in near if look(k)["score"] <= 1), key=lambda k: (lays[k]["count"], k))
    return lays[best], look(best), tie


def _weakest(cases, axis: str) -> float:
    """Least bending strength along this side at the axial loads of the
    earthquake cases (of all cases if there are none)."""
    return min(x[f"mu{axis}1"] or 0.0 for x in [x for x in cases if x["quake"]] or cases)


def _met(i, axis: str) -> float:
    """kN.m: the strengths of the beams that bend the column along this side."""
    own = i.get(f"beamStrength{axis.upper()}")
    return i["beamStrength"] if own is None else own


def _beams_over(i, cases) -> float:
    """1.4 x beam strengths over column strengths, in the worse direction (IS 13920 Cl. 7.2.1)."""
    return max(1.4 * _met(i, a) / max(2 * _weakest(cases, a), 1e-6) for a in "xy")


def _legs(n: int, gap: float, dia: float) -> int:
    """Tie legs across a face of n bars. A bar needs its own tie corner
    unless it is within 75 mm of a tied one (Cl. 26.5.3.2(b))."""
    return n if gap - dia > 75 else 2 + (n - 2) // 2


def held_bars(n: int, legs: int) -> list[int]:
    """Which of the n bars on a face sit in a tie corner."""
    return list(range(n)) if legs == n else [0, *range(2, n - 1, 2), n - 1]


def _ties(i, lay, s, cases, sec) -> dict[str, Any]:
    circ, ductile = i["shape"] == "circ", bool(i.get("ductile"))
    D, b = i["D"], i["D"] if i["shape"] == "circ" else i["b"]
    small, phi = min(b, D), lay["dia"]
    fck, fy, cover, height = i["fck"], i["fy"], i["cover"], s["l"]
    fyt = min(fy, 415)  # Cl. 40.4
    first = 8 if phi <= 32 else 10
    legs_y = 2 if circ else _legs(lay["nx"], lay["gapX"], phi)  # legs parallel to D, resist shear along D
    legs_x = 2 if circ else _legs(lay["ny"], lay["gapY"], phi)
    # Shear: the end moments, taken as equal and opposite
    shear = {}
    axial = max(min(c["pu"] for c in cases), 0.0)
    for axis, depth, width, legs in (("x", D, b, legs_y), ("y", b, D, legs_x)):
        vu = max(2 * c[f"m{axis}0"] / (height / 1000) for c in cases)
        why = "2 M / height"
        if ductile:
            if i.get("beamStrength"):
                cap, why2 = 1.4 * _met(i, axis) / (height / 1000), "1.4 x beam strengths / height (IS 13920 Cl. 7.5)"
            else:
                strengths = [c[f"mu{axis}1"] or 0.0 for c in cases if c["quake"]] or [cases[0][f"mu{axis}1"] or 0.0]
                cap, why2 = 2 * max(strengths) / (height / 1000), "2 x column strength / height, the most the column can ever pull"
            if cap > vu:
                vu, why = cap, why2
        d = depth - cover - first - phi / 2
        if circ:
            width, d = D, 0.8 * D
        pt = 100 * lay["area"] / 2 / (width * d)
        delta = min(1 + 3 * axial * 1000 / (sec["gross"] * fck), 1.5)  # Cl. 40.2.2
        tc = interpolate_tau_c(fck, pt) * delta
        shear[axis] = {"vu": vu, "basis": why, "d": d, "width": width, "tauV": vu * 1000 / (width * d), "tauC": tc, "delta": delta,
                       "tauMax": get_tau_c_max(fck), "legs": legs, "vus": max(vu - tc * width * d / 1000, 0.0)}

    limit = min(small, 16 * phi, 300.0)  # Cl. 26.5.3.2(c)
    if ductile:
        limit = min(limit, small / 2)  # IS 13920 Cl. 7.4
    best = None
    held = i.get("fixed") or {}
    for dia in (t for t in TIES if t >= max(first, phi / 4, held.get("tie") or 0)):
        area = math.pi / 4 * dia * dia
        pitch = limit
        for v in shear.values():
            if v["vus"] > 0:
                pitch = min(pitch, 0.87 * fyt * v["legs"] * area * v["d"] / (v["vus"] * 1000))
        out = {"dia": dia, "limit": limit, "spacing": min(_down(pitch), held.get("usual") or 999), "legsX": legs_x, "legsY": legs_y, "shear": shear, "raw": pitch}
        if ductile:
            out["confining"] = _confining(i, lay, dia, legs_x, legs_y, sec["gross"], s)
            out["confining"]["spacing"] = min(out["confining"]["spacing"], held.get("close") or 999)
        tight = min(out["spacing"], out["confining"]["spacing"] if ductile else 999)
        if best is None or tight > best[0]:
            best = (tight, out)
        if tight >= 75:
            break
    return best[1]


def _down(x: float) -> int:
    step = 25 if x >= 100 else 5
    return int(math.floor(x / step + 1e-9) * step)


def _confining(i, lay, dia, legs_x, legs_y, gross, s) -> dict[str, Any]:
    """Special confining reinforcement, IS 13920 Cl. 7.6 and 8."""
    fck, fy, cover = i["fck"], min(i["fy"], 500), i["cover"]
    area = math.pi / 4 * dia * dia
    small, large = (i["D"], i["D"]) if i["shape"] == "circ" else (min(i["b"], i["D"]), max(i["b"], i["D"]))
    if i["shape"] == "circ":
        h = i["D"] - 2 * cover  # core, outside of the hoop
        core = math.pi / 4 * h * h
        c1, c2 = 0.09, 0.024
    else:
        cb, cd = i["b"] - 2 * cover, i["D"] - 2 * cover
        core = cb * cd
        # widest gap between held bars, over the core measured outside the hoop
        widest = lambda n, legs, core: max(q - p for p, q in zip(held_bars(n, legs), held_bars(n, legs)[1:])) / (n - 1) * core  # noqa: E731
        h = max(widest(lay["nx"], legs_y, cb), widest(lay["ny"], legs_x, cd))
        c1, c2 = 0.18, 0.05
    per_mm = max(c1 * h * fck / fy * (gross / core - 1), c2 * h * fck / fy)
    by_area = area / per_mm
    rules = {"quarter": small / 4, "bars": 6.0 * lay["dia"], "limit": 100.0}
    raw = min(by_area, *rules.values())
    return {"h": h, "core": core, "byArea": by_area, **rules, "raw": raw, "spacing": int(math.floor(raw / 5 + 1e-9) * 5), "area": area,
            "need": per_mm * math.floor(raw / 5) * 5, "length": max(large, s["l"] / 6, 450.0)}


def design_column(inputs: dict[str, Any]) -> dict[str, Any]:
    """Two inputs are only for a column that runs through several storeys with the same bars (building_design.py):
    fixed: its bars {dia, nx, ny} and, once they are known, the ties {tie, close, usual}. moreSteel: mm2 that did not do."""
    i = dict(inputs)
    circ = i["shape"] == "circ"
    if circ:
        i["b"] = i["D"]
    gross = math.pi / 4 * i["D"] ** 2 if circ else i["b"] * i["D"]
    own = CONCRETE_UNIT * gross / 1e6 * i["height"]
    s = _slenderness(i)
    eq = earthquake_forces(i["earthquake"]) if i.get("earthquake") else None
    cases = _cases(i, own, eq)
    lay, looked, tie = _choose(i, cases, s)
    r: dict[str, Any] = {"ownWeight": own, "gross": gross, "slenderness": s, "earthquake": eq}
    if lay is None:
        r["checks"] = {"spacingBars": _check("Bars that fit this size (Cl. 26.5.3)", "Bars", None, None, False, "", "≥", None,
                                             "No standard bars give 0.8% to 4% steel in this size. Change the size.")}
        r["cases"] = cases
        return _finish(r)
    r["cases"], r["use"] = looked["cases"], looked["use"]
    sec = looked["section"]
    gov = max(r["cases"], key=lambda c: c["use"])
    r["governing"] = gov
    r["bars"] = {**lay, "notation": f"{lay['count']}-{lay['dia']}\u00d8", "positions": bar_positions(i, lay, tie)}
    r["puz"], r["pb"] = sec["puz"], {"x": sec["x"]["pb"], "y": sec["y"]["pb"]}
    r["curves"] = {a: [[round(p, 1), round(m, 1)] for p, m in sec[a]["curve"]] for a in ("x", "y")}
    r["ties"] = t = _ties(i, lay, s, r["cases"], sec)
    t["notation"] = f"{t['dia']}\u00d8 @ {t['spacing']} mm c/c"
    if "confining" in t:
        t["confining"]["notation"] = f"{t['dia']}\u00d8 @ {t['confining']['spacing']} mm c/c"
    r["checks"] = _checks(i, r, lay, sec)
    return _finish(r)


def _checks(i, r, lay, sec) -> dict[str, dict[str, Any]]:
    c: dict[str, dict[str, Any]] = {}
    s, t, gov = r["slenderness"], r["ties"], r["governing"]
    circ, ductile = i["shape"] == "circ", bool(i.get("ductile"))
    b, D, fck = i["b"], i["D"], i["fck"]
    c["strength"] = _check(
        f"Strength used under load and bending together ({'Cl. 39.5' if circ else 'Cl. 39.6'})", "Strength used", 1.0, r["use"], r["use"] <= 1 + 1e-9,
        "", "\u2264", f"Worst case: {gov['name']}.", "Use a bigger column or stronger concrete.")
    c["slenderLimit"] = _check("Height \u2264 60 x the thinner side (Cl. 25.3.1)", "Height limit", 60 * min(b, D), s["l"],
                               s["l"] <= 60 * min(b, D), "mm", "\u2264", None, "Use a thicker column.")
    if i["ends"] == "free":
        lim = 100 * min(b, D) ** 2 / max(b, D)
        c["slenderLimitFree"] = _check("Height of a free-standing column \u2264 100 b\u00b2/D (Cl. 25.3.2)", "Height limit", lim, s["l"],
                                       s["l"] <= lim, "mm", "\u2264")
    c["minimumSteel"] = _check("Steel at least 0.8% (Cl. 26.5.3.1)", "Minimum steel", MIN_PT, lay["pt"], lay["pt"] >= MIN_PT, "%", "\u2265")
    c["maximumSteel"] = _check("Steel at most 4%, so laps fit (Cl. 26.5.3.1)", "Maximum steel", MAX_PT, lay["pt"], lay["pt"] <= MAX_PT, "%", "\u2264")
    gap = max(lay["gapX"], lay["gapY"])
    c["spacingBars"] = _check("Bars not more than 300 mm apart (Cl. 26.5.3.1(g))", "Bar spacing", MAX_GAP, gap, gap <= MAX_GAP, "mm", "\u2264")
    for axis, v in t["shear"].items():
        if circ and axis == "y":
            continue
        side = "" if circ else " along the depth" if axis == "x" else " along the width"
        c[f"shear{axis.upper()}"] = _check(f"Shear stress{side} \u2264 \u03c4c,max (Table 20)", "Shear", v["tauMax"], v["tauV"], v["tauV"] <= v["tauMax"],
                                           "N/mm\u00b2", "\u2264", v["basis"] + ".", "Use a bigger column.")
    c["tieSpacing"] = _check("Tie spacing (Cl. 26.5.3.2, 40.4)", "Tie spacing", t["raw"], t["spacing"], t["spacing"] >= 75 and t["spacing"] <= t["raw"] + 1e-6,
                             "mm", "\u2264", None, "The ties would be too close to place. Use a bigger column.", fail="DETAILING REQUIRED")
    if ductile:
        q = t["confining"]
        c["confiningSpacing"] = _check(
            "Closer ties at the ends of the column (IS 13920 Cl. 7.6)", "End ties", q["raw"], q["spacing"], 50 <= q["spacing"] <= q["raw"] + 1e-6, "mm",
            "\u2264", f"Over {q['length']:.0f} mm from each joint, and through the joint.", "Use a bigger column.", fail="DETAILING REQUIRED")
        need = max(300.0, (30 if circ else 20) * (i.get("beamBarDia") or 0))
        note = None if i.get("beamBarDia") else "Also at least " + ("30" if circ else "20") + " times the largest beam bar at the joint. Enter that bar to check it."
        c["ductileWidth"] = _check(f"Thinner side \u2265 300 mm and {'30' if circ else '20'} x beam bar (IS 13920 Cl. 7.1)", "Thinner side", need, min(b, D),
                                   min(b, D) >= need, "mm", "\u2265", note, f"Make it at least {need:.0f} mm.")
        if not circ:
            c["ductileWidthRatio"] = _check("Thinner side / longer side \u2265 0.40 (IS 13920 Cl. 7.1)", "Side ratio", 0.4, min(b, D) / max(b, D),
                                            min(b, D) / max(b, D) >= 0.4 - 1e-9, "", "\u2265", None, "Make the sides closer in size.")
        worst = max(x["pu"] for x in r["cases"] if x["quake"] or not r["earthquake"])
        stress = worst * 1000 / r["gross"]
        c["axialStress"] = _check("Squash stress in an earthquake \u2264 0.40 fck (IS 13920 Cl. 7.1)", "Squash stress", 0.4 * fck, stress,
                                  stress <= 0.4 * fck, "N/mm\u00b2", "\u2264", None if r["earthquake"] else "Checked with the gravity load, as no earthquake load was given.",
                                  "Use a bigger column.")
        c["ductileConcreteGrade"] = _check("Concrete M20 or better (IS 13920 Cl. 5.2)", "Seismic concrete", 20, fck, fck >= 20, "N/mm\u00b2", "\u2265")
        if i.get("beamStrength"):
            columns, beams = min(((2 * _weakest(r["cases"], a), _met(i, a)) for a in "xy"), key=lambda v: v[0] / v[1])
            ratio = columns / beams
            r["strongColumn"] = {"columns": columns, "beams": beams, "ratio": ratio}
            c["strongColumn"] = _check("Column strengths \u2265 1.4 x beam strengths at the joint (IS 13920 Cl. 7.2.1)", "Strong column", 1.4, ratio,
                                       ratio >= 1.4, "", "\u2265", "The column above is taken as the same as this one.", "Make the column stronger than the beams.")
        else:
            c["strongColumn"] = {"name": "Column strengths \u2265 1.4 x beam strengths at the joint (IS 13920 Cl. 7.2.1)", "shortName": "Strong column",
                                 "required": 1.4, "provided": None, "status": "NOT EVALUATED", "unit": "", "comparator": "\u2265",
                                 "note": "Enter the beam strengths at the joint to check this."}
    grade, exposure = MIN_RC_GRADE, i.get("exposure")
    need, note = 40.0, "40 mm for any column (Cl. 26.4.2.1)."
    if min(b, D) <= 200 and lay["dia"] <= 12:
        need, note = 25.0, "25 mm is allowed for a side up to 200 mm with 12 mm bars (Cl. 26.4.2.1)."
    if exposure:
        table, grade = EXPOSURE[exposure]
        if table > need:
            need, note = table, "Table 16."
    c["nominalCover"] = _check("Nominal cover (Cl. 26.4.2)", "Cover", need, i["cover"], i["cover"] >= need, "mm", "\u2265", note,
                               f"Increase the cover to at least {need:.0f} mm.")
    c["concreteGrade"] = _check("Concrete grade (Table 5)" if exposure else "Concrete grade (Cl. 6.1.2)", "Concrete grade", grade, fck, fck >= grade,
                                "N/mm\u00b2", "\u2265", None, f"Use M{grade} or better.")
    return c


_GROUPS = [("Load and bending", ("strength", "axialStress")), ("Slenderness", "slenderLimit"), ("Shear and ties", ("shear", "tie")),
           ("Bars", ("minimumSteel", "maximumSteel", "spacingBars")),
           ("Earthquake detailing", ("confining", "ductile", "strongColumn")), ("Durability", ("nominalCover", "concreteGrade"))]
_RANK = {"SAFE": 0, "NOT EVALUATED": 0, "DETAILING REQUIRED": 1, "UNSAFE": 2}


def breakdown(checks, groups) -> list[dict[str, str]]:
    out = []
    for label, prefix in groups:
        st = [c["status"] for k, c in checks.items() if k.startswith(prefix)]
        if st:
            worst = max(st, key=_RANK.get)
            out.append({"label": label, "status": "SAFE" if _RANK[worst] == 0 else worst})
    return out


def verdict(rows, what: str) -> tuple[str, str]:
    bad = [g["label"].lower() for g in rows if g["status"] == "UNSAFE"]
    if bad:
        return "UNSAFE", f"The {what} does not pass: {', '.join(bad)}."
    warn = [g["label"].lower() for g in rows if g["status"] == "DETAILING REQUIRED"]
    if warn:
        return "DETAILING REQUIRED", f"Strong enough, but review: {', '.join(warn)}."
    return "SAFE", "All checks satisfied."


def _finish(r) -> dict[str, Any]:
    r["verdictBreakdown"] = breakdown(r["checks"], _GROUPS)
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], "column")
    if r["verdict"] == "SAFE" and not r["earthquake"]:
        r["verdictReason"] = "All checks satisfied for the loads entered. Earthquake forces are not included."
    return r
