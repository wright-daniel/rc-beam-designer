"""
footing_shared.py

One rectangular footing under two or more columns in a line (a combined or
strip footing), IS 456:2000 Cl. 34, by the conventional rigid method: the
soil presses in a straight line and the footing is a beam turned over.

Input: columns, each with x (m along the line), y (m out of line, to its
right; 0 if left out) and the fields of
footing_pad.py for a footing whose length L runs along the line (colB, colD,
colBarDia, colBars, pDead, ... , earthquake), and shared fck, fy, cover, sbc,
depth. "widest" (mm) keeps the width below a neighbour.

Method
- The footing is centred under the load of all columns where that covers
  them, so that the soil sinks evenly. Pressure in every case, with the
  footing and the earth above it, stays within sbc and nowhere below 0.
- An earthquake lifts one end of a frame while it presses the other, so the
  columns' earthquake loads are taken all down, all up, and in both seesaw
  ways, each with the moments acting either way.
- Along the line: bending at the column faces and between them, shear at d
  from the faces, with bars at the bottom and the top.
- Across the line: each column spreads over a strip as wide as the column and
  d on either side; that strip is designed as a cantilever.
- Punching around each column, and around two that stand close together.
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
from code_limits import MIN_RC_GRADE, _check
from cuts import cut, weigh
from column_design_rc import breakdown, verdict
from database import get_development_length, interpolate_tau_c
from footing_pad import (_GROUPS, BARS, CONCRETE_COST, MAX_SPACING, MAX_THICK, MIN_SPACING, MIN_THICK, STEEL_COST, STEP, _cases, _cover_weight, _punching, _transfer)
from slab_panel import min_steel_percent, moment_capacity, steel_for

LONGEST = 40000
LEAST_END = 150  # mm of footing past the last column's face


def _patterns(cols) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(cases for the soil, factored cases): every column's load in each, with the moments acting one way."""
    n = len(cols)
    mid = (cols[0]["x"] + cols[-1]["x"]) / 2
    out = []
    for group in zip(*(_cases(c) for c in cols)):  # the soil cases, then the factored ones
        by_name: dict[str, list[list[dict[str, Any]]]] = {}
        for k, rows in enumerate(group):
            for row in rows:
                name = row["name"].replace("+ EL", "± EL").replace("- EL", "± EL")
                by_name.setdefault(name, [[] for _ in range(n)])[k].append(row)
        cases = []
        for name, per in by_name.items():
            up_down = [(max(rows, key=lambda r: r["p"]), min(rows, key=lambda r: r["p"])) for rows in per]
            down = [a for a, _ in up_down]
            choices = [down]
            if any(a["p"] != b["p"] for a, b in up_down):
                left = [a if c["x"] <= mid else b for c, (a, b) in zip(cols, up_down)]
                right = [b if c["x"] < mid else a for c, (a, b) in zip(cols, up_down)]
                choices += [[b for _, b in up_down], left, right]
            for rows in choices:
                for way in ((1, -1) if any(r["mx"] for r in rows) else (1,)):
                    cases.append({"name": name, "p": [r["p"] for r in rows], "m": [way * r["mx"] for r in rows],
                                  "n": sum(r["p"] for r in rows), "turn": sum(r["p"] * c["x"] + way * r["mx"] for r, c in zip(rows, cols)),  # about x = 0
                                  "t": sum(r["my"] for r in rows) + abs(sum(r["p"] * c["aside"] for r, c in zip(rows, cols))), "rows": rows})
        out.append(cases)
    return out[0], out[1]


def _press(case, start, L, B) -> tuple[float, float, float]:
    """Net pressure at the start and the end of the footing on its middle line, and the extra at the sides, kN/m2. Lengths in m."""
    n = case["n"]
    m = case["turn"] - n * (start + L / 2)
    mean, swing = n / (L * B), 6 * m / (B * L * L)
    return mean - swing, mean + swing, 6 * case["t"] / (L * B * B)


def _soil(i, cases, start, L, B, thick) -> dict[str, Any]:
    w = _cover_weight(i, thick)
    high = low = None
    for case in cases:
        a, b, side = _press(case, start, L, B)
        top, least = max(a, b) + side + w, min(a, b) - side + w
        if high is None or top > high[0]:
            high = (top, case["name"])
        if low is None or least < low[0]:
            low = (least, case["name"])
    return {"cover": w, "high": high[0], "case": high[1], "low": low[0], "lowCase": low[1]}


def _width(i, cases, start, L, thick, least, most) -> int | None:
    """The narrowest width that the soil can carry. Each case is u / B at the ends and v / B2 at the sides, so only B changes."""
    w = _cover_weight(i, thick)
    room = i["sbc"] * (1 + 1e-9) - w
    lines = []
    for case in cases:
        n, swing, v = case["n"] / L, 6 * abs(case["turn"] - case["n"] * (start + L / 2)) / (L * L), 6 * case["t"] / L
        lines.append((n + swing, n - swing, v))

    def ok(B):
        B /= 1000
        return all((u + v / B) / B <= room and (z - v / B) / B + w >= 0 for u, z, v in lines)

    lo, hi = math.ceil(least / STEP), math.floor(most / STEP + 1e-9)
    if hi < lo or not ok(hi * STEP):
        return None
    while lo < hi:
        half = (lo + hi) // 2
        lo, hi = (lo, half) if ok(half * STEP) else (half + 1, hi)
    return lo * STEP


def _along(cols, cases, xs, start, L, B, d) -> dict[str, Any]:
    """Largest moments (bottom and top in tension, kN.m) and shear (kN) of the whole width along the line."""
    out = {"bottom": 0.0, "top": 0.0, "vu": 0.0, "bottomCase": "", "topCase": "", "vuCase": ""}
    at = [x - start for x in xs]
    half = [c["colD"] / 2000 for c in cols]
    inside = lambda x, more: any(abs(x - a) < h + more - 1e-9 for a, h in zip(at, half))  # noqa: E731
    bend, shear = set(), set()
    for a, h in zip(at, half):
        bend |= {a - h, a + h}
        shear |= {a - h - d, a + h + d}
    for (a, h), (z, g) in zip(zip(at, half), zip(at[1:], half[1:])):
        bend |= {a + h + (z - g - a - h) * k / 10 for k in range(1, 10)}
    bend = [x for x in bend if 0 < x < L and not inside(x, 0)]
    shear = [x for x in shear if 0 < x < L and not inside(x, d)]
    # How many columns stand before each section; their loads are added up once per case.
    bend = [(x, sum(s < x for s in at)) for x in bend]
    shear = [(x, sum(s < x for s in at)) for x in shear]
    for case in cases:
        a, b, _ = _press(case, start, L, B)
        a, slope = a * B, (b - a) * B / L
        load, turn = [0.0], [0.0]
        for p, q, s in zip(case["p"], case["m"], at):
            load.append(load[-1] + p)
            turn.append(turn[-1] + p * s + q)
        for x, n in bend:
            m = a * x * x / 2 + slope * x ** 3 / 6 - load[n] * x + turn[n]
            if m > out["bottom"]:
                out.update(bottom=m, bottomCase=case["name"])
            if -m > out["top"]:
                out.update(top=-m, topCase=case["name"])
        for x, n in shear:
            v = abs(a * x + slope * x * x / 2 - load[n])
            if v > out["vu"]:
                out.update(vu=v, vuCase=case["name"])
    return out


def _bars(mu, d, thick, dia, i, share=1.0) -> dict[str, Any]:
    """Bars for a moment per metre (kN.m/m). share: of the least steel this layer must hold."""
    fck, fy = i["fck"], i["fy"]
    ast = steel_for(mu, d, fck, fy) if mu > 0 else 0.0
    least = share * min_steel_percent(fy) / 100 * 1000 * thick
    bar = math.pi / 4 * dia * dia
    spacing = int(math.floor(min(bar * 1000 / max(ast or 0.0, least), 3 * d, MAX_SPACING) / 10 + 1e-9) * 10)
    return {"mu": mu, "d": d, "dia": dia, "tooThin": ast is None, "astMin": least, "share": share, **_spaced(spacing, dia, d, i)}


def _spaced(spacing, dia, d, i) -> dict[str, Any]:
    area = math.pi / 4 * dia * dia * 1000 / max(spacing, 10)
    return {"spacing": spacing, "astProvided": area, "muR": moment_capacity(area, d, i["fck"], i["fy"]),
            "tauC": interpolate_tau_c(i["fck"], 100 * area / (1000 * d)), "notation": f"{dia} mm @ {spacing} mm c/c"}


def _closer(s, tau, i) -> dict[str, Any]:
    """Bars closer together until the concrete can take the shear, if that is enough."""
    best = s
    while best["tauC"] < tau and best["spacing"] - 10 >= MIN_SPACING:
        best = {**best, **_spaced(best["spacing"] - 10, s["dia"], s["d"], i)}
    return best if best["tauC"] >= tau else s


def _try(i, cols, soil, rows, xs, start, L, B, D, dia, along) -> dict[str, Any]:
    d, d2 = D - i["cover"] - dia / 2, D - i["cover"] - 1.5 * dia
    l, b = L / 1000, B / 1000
    tau = along["vu"] / b / d
    bottom, top = (_closer(_bars(along[k] / b, d, D, dia, i, share), tau, i) for k, share in (("bottom", 1.0), ("top", 0.5)))
    # Across: the worst column, spread over its own strip
    cross = None
    for k, (c, x) in enumerate(zip(cols, xs)):
        a = (B - c["colB"]) / 2000 + abs(c["aside"])
        strip = min((x - start) * 1000, c["colD"] / 2 + d2) + min((start - x) * 1000 + L, c["colD"] / 2 + d2)
        for case in rows:
            r = case["rows"][k]
            edge = r["p"] / b + 6 * r["my"] / b ** 2  # kN per metre across, at the more loaded side
            face = edge - 12 * r["my"] / b ** 3 * a
            mu = a * a / 6 * (face + 2 * edge) / (strip / 1000)
            reach = a - d2 / 1000
            vu = max(reach, 0) * edge / (strip / 1000)
            if cross is None or mu > cross["mu"]:
                cross = {"mu": mu, "strip": strip, "a": a * 1000, "vu": max(vu, (cross or {}).get("vu", 0.0)), "case": case["name"]}
            cross["vu"] = max(cross["vu"], vu)
    side = {**cross, **_closer(_bars(cross["mu"], d2, D, dia, i), cross["vu"] / d2, i)}
    rest = _bars(0, d2, D, dia, i)
    punch = None
    ways = [(x, c["colB"], c["colD"], [case["rows"][k] for case in rows]) for k, (c, x) in enumerate(zip(cols, xs))]
    for k, (c, n) in enumerate(zip(cols, cols[1:])):
        apart = (xs[k + 1] - xs[k]) * 1000
        if apart < (c["colD"] + n["colD"]) / 2 + d2:  # their punching zones overlap
            ways.append(((xs[k] + xs[k + 1]) / 2, max(c["colB"], n["colB"]), apart + (c["colD"] + n["colD"]) / 2,
                         [{"name": case["name"], **{q: case["rows"][k][q] + case["rows"][k + 1][q] for q in ("p", "mx", "my")}} for case in rows]))
    for _, cb, cd, own in ways:
        p = _punching(i, own, L, B, cb, cd, (d + d2) / 2)
        if punch is None or p["tau"] / p["allowed"] > punch["tau"] / punch["allowed"]:
            punch = p
    transfers = []
    for k, (c, x) in enumerate(zip(cols, xs)):
        own = 2 * min((x - start) * 1000, (start - x) * 1000 + L)
        transfers.append(_transfer({**i, **c}, [case["rows"][k] for case in rows], own, B, c["colB"], c["colD"], D, d2))
    r = {"L": L, "B": B, "D": D, "start": start, "barDia": dia, "along": along, "tau": tau, "bottom": bottom, "top": top, "side": side, "rest": rest, "punching": punch, "transfers": transfers,
         "ends": min((xs[0] - start) * 1000 - cols[0]["colD"] / 2, (start - xs[-1]) * 1000 + L - cols[-1]["colD"] / 2), "soil": _soil(i, soil, start, l, b, D)}
    strips = min(sum(side["strip"] for _ in cols), L) / 1000
    bars = lambda what, s, over, long: cut(what, "Straight", dia, over * 1000 / max(s["spacing"], 10), long)  # noqa: E731
    r["cuts"] = [bars("Bottom bars along", bottom, b, l), bars("Top bars along", top, b, l), bars("Bottom bars across, under the columns", side, strips, b),
                 bars("Bottom bars across, elsewhere", rest, l - strips, b), bars("Top bars across", rest, l / 2, b)]
    kg = sum(weigh(r["cuts"]).values())
    r["steel"], r["cost"] = kg, l * b * D / 1000 * CONCRETE_COST + kg * STEEL_COST
    r["checks"] = _checks(i, cols, r)
    r["verdictBreakdown"] = breakdown(r["checks"], _GROUPS)
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], "footing")
    return r


def _checks(i, cols, r) -> dict[str, dict[str, Any]]:
    c: dict[str, dict[str, Any]] = {}
    q = r["soil"]
    c["soilPressure"] = _check("Pressure on the soil ≤ safe bearing capacity (Cl. 34.1)", "Soil pressure", i["sbc"], q["high"], q["high"] <= i["sbc"] * (1 + 1e-9),
                               "kN/m²", "≤", f"Worst case: {q['case']}. Includes the footing and the earth above it.", "Make the footing larger.")
    c["uplift"] = _check("The footing presses on the soil everywhere", "No lifting", 0.0, q["low"], q["low"] >= 0, "kN/m²", "≥", None, "Make the footing longer.")
    for key, name, s in (("bendingBottom", "Bending along, bottom bars", r["bottom"]), ("bendingTop", "Bending between the columns, top bars", r["top"]), ("bendingSide", "Bending across, bottom bars", r["side"])):
        c[key] = _check(f"{name} (Cl. 34.2.3)", "Bending", s["mu"], s["muR"], not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN·m/m", "≥", s["notation"], "Make the footing thicker.")
    weak = min(r["bottom"]["tauC"], r["top"]["tauC"])
    c["shearAlong"] = _check("One-way shear along (Cl. 34.2.4.1(a))", "Shear", weak, r["tau"], r["tau"] <= weak, "N/mm²", "≤", None, "Make the footing thicker.")
    tau = r["side"]["vu"] / r["side"]["d"]
    c["shearAcross"] = _check("One-way shear across (Cl. 34.2.4.1(a))", "Shear", r["side"]["tauC"], tau, tau <= r["side"]["tauC"], "N/mm²", "≤", None, "Make the footing thicker.")
    p = r["punching"]
    c["punching"] = _check("Punching around a column (Cl. 31.6.3)", "Punching", p["allowed"], p["tau"], p["tau"] <= p["allowed"], "N/mm²", "≤", f"Worst case: {p['case']}.", "Make the footing thicker.")
    end = r["ends"] - p["d"] / 2
    c["punchingEnd"] = _check("Room for the punching zone at the ends", "End length", 0.0, end, end >= 0, "mm", "≥", None, "Make the footing longer.")
    tight = min(r[k]["spacing"] for k in ("bottom", "top", "side"))
    c["spacingMin"] = _check("Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, tight, tight >= MIN_SPACING, "mm", "≥", None, "Make the footing thicker.")
    s = min((r["bottom"], r["side"], r["rest"]), key=lambda x: x["astProvided"] / x["astMin"])
    c["minimumSteel"] = _check(f"Minimum steel {min_steel_percent(i['fy']):g}% (Cl. 34.5.1)", "Minimum steel", s["astMin"], s["astProvided"], s["astProvided"] >= s["astMin"] * (1 - 1e-9), "mm²/m", "≥")
    ld = get_development_length(i["fck"], i["fy"], r["barDia"])
    run = min((r["B"] - c2["colB"]) / 2 - 1000 * abs(c2["aside"]) for c2 in cols)
    run = min(run, r["ends"]) - i["cover"]
    run += 8 * r["barDia"] if run < ld else 0
    c["anchorage"] = _check("Bars past the column face ≥ Ld (Cl. 34.2.4.3)", "Anchorage", ld, run, run >= ld, "mm", "≥", "Counts a 90° bend at the ends where needed.", "Use a larger footing or smaller bars.")
    full = [(t, t["bearing"] + 0.67 * i["fy"] * (t["have"] + t["extra"] * math.pi / 4 * col["colBarDia"] ** 2) / 1000, col) for t, col in zip(r["transfers"], cols)]
    t, capacity, col = min(full, key=lambda x: x[1] / x[0]["pu"])
    c["transferBearing"] = _check("Column loads pass into the footing (Cl. 34.4)", "Load transfer", t["pu"], capacity, capacity >= t["pu"], "kN", "≥",
                                  f"Add {t['extra']} dowels of {col['colBarDia']} mm beside the column bars." if t["extra"] else "Concrete bearing plus the column bars.")
    t = max(r["transfers"], key=lambda x: x["ldCompression"])
    c["transferLength"] = _check("Column bars grip in the footing (Cl. 26.2, 34.4)", "Column bar length", t["ldCompression"], t["available"], t["available"] >= t["ldCompression"], "mm", "≥", None,
                                 "Make the footing thicker, or use smaller column bars.")
    c["nominalCover"] = _check("Nominal cover for footings (Cl. 26.4.2.2)", "Cover", 50.0, i["cover"], i["cover"] >= 50, "mm", "≥")
    c["concreteGrade"] = _check("Concrete grade (Cl. 6.1.2)", "Concrete grade", MIN_RC_GRADE, i["fck"], i["fck"] >= MIN_RC_GRADE, "N/mm²", "≥")
    return c


def _lengths(cols, xs, soil, thick, grip) -> list[tuple[float, int]]:
    """(start in m, length in mm): centred under the load, from just covering the columns up to 1.2 m more at each end."""
    n = soil[0]["p"]
    centre = sum(p * x for p, x in zip(n, xs)) / sum(n)
    end = lambda c: max(LEAST_END, (thick - 50) / 2 + 25, grip) + c["colD"] / 2  # noqa: E731  the punching zone must fit
    first, last = xs[0] - end(cols[0]) / 1000, xs[-1] + end(cols[-1]) / 1000
    half = max(centre - first, last - centre)
    out = []
    for more in (0, 0.3, 0.7, 1.2):
        L = 2 * STEP * math.ceil((half + more) * 1000 / STEP - 1e-6)
        if L <= LONGEST:
            out.append((centre - L / 2000, L))
    if half > (last - first) / 2 + 0.3:  # loads far from even: covering the columns alone can still pass
        L = STEP * math.ceil((last - first) * 1000 / STEP - 1e-6)
        out.append((first, L))
    return out


def _punches(i, cols, rows, L, B, D) -> bool:
    d = D - i["cover"] - 20
    return any(p["tau"] > p["allowed"] for k, c in enumerate(cols) for p in (_punching(i, [case["rows"][k] for case in rows], L, B, c["colB"], c["colD"], d),))


def design_shared(inputs: dict[str, Any]) -> dict[str, Any]:
    i = {k: v for k, v in inputs.items() if k != "columns"}
    cols = sorted(inputs["columns"], key=lambda c: c["x"])
    xs = [c["x"] for c in cols]
    # Across the line the footing is centred under the load too.
    pull = [c["pDead"] + c["pLive"] for c in cols]
    middle = sum(p * (c.get("y") or 0.0) for p, c in zip(pull, cols)) / sum(pull)
    cols = [{**c, "aside": (c.get("y") or 0.0) - middle} for c in cols]
    if any(c.get("earthquake") for c in cols):  # the same cases for every column, also where a force is 0
        cols = [{**c, "earthquake": {"both": True, **{k: max((c.get("earthquake") or {}).get(k) or 0.0, 0.01) for k in ("axial", "mx", "my")}}} for c in cols]
    soil, rows = _patterns([{**i, **c} for c in cols])
    # Past each column there must be room for the thinnest bars to grip, with a bend.
    grip = get_development_length(i["fck"], i["fy"], BARS[1]) - 8 * BARS[1] + i["cover"]
    least = max(c["colB"] + 2000 * abs(c["aside"]) for c in cols) + 2 * max(grip, 150)
    widest = i.get("widest") or 6000
    deepest = max(MIN_THICK, min(MAX_THICK, STEP * math.floor(i["depth"] * 1000 / STEP + 1e-9)))
    # The depth with the thickest bars, so that the shear is right or a little high for all.
    forces = lambda start, L, B, D: _along(cols, rows, xs, start, L / 1000, B / 1000, (D - i["cover"] - BARS[-1] / 2) / 1000)  # noqa: E731
    best = failed = None
    found_at = None
    for D in range(MIN_THICK, deepest + 1, STEP):
        if found_at and D > found_at + STEP:
            break
        for start, L in _lengths(cols, xs, soil, D, grip):
            B = _width(i, soil, start, L / 1000, D, least, widest)
            if B is None:
                continue
            if D < deepest and _punches(i, cols, rows, L, B, D):
                continue  # far too thin: no need to look at the bars
            along = forces(start, L, B, D)
            for dia in BARS[1:]:
                r = _try(i, cols, soil, rows, xs, start, L, B, D, dia, along)
                if r["verdict"] == "SAFE":
                    found_at = found_at or D
                    if best is None or r["cost"] < best["cost"] - 1:
                        best = r
                    break  # thicker bars only cost more
                bad = sum(c["status"] == "UNSAFE" for c in r["checks"].values())
                if failed is None or (bad, r["cost"]) < failed[0]:
                    failed = ((bad, r["cost"]), r)
    r = best or (failed[1] if failed else None)
    if r is None:  # the soil cannot take these loads within the width
        start, L = _lengths(cols, xs, soil, 600, grip)[-1]
        B, D = max(widest, STEP * math.ceil(least / STEP)), min(deepest, 600)
        r = _try(i, cols, soil, rows, xs, start, L, B, D, 16, forces(start, L, B, D))
    r["loadCases"], r["middle"] = {"soil": soil, "strength": rows}, middle
    size = (r["start"], r["L"] / 1000, r["B"] / 1000)
    r["asks"] = [quake.ask(*quake.PRESSURE, i["sbc"], quake.by_way(soil, lambda case: _soil(i, [case], *size, r["D"])["high"]))]
    return r
