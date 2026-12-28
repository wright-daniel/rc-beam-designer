"""
footing_edge.py

A footing that may not reach past a line, because the plot ends there or a
neighbour's building stands there. The column then stands near the edge of its
footing, and the soil would tip the footing. A strap beam to the next column
inside holds it level, so that it presses on the soil evenly (a strap or
cantilever footing).

Input: rows of column loads as footing_pad._cases gives them ("soil" without
load factors, "strength" with), and for each direction in which the footing is
held back ("ways", "x" and/or "y"):
- c0: m from the column's centre to the edge of the footing,
- span: m to the column at the other end of the strap,
- both: the column at that other end stands at a plot line too,
- hold: kN that surely press down on that column,
- most: m, the longest footing with room to the next one.

Method
- The strap carries no load to the soil. Taking moments about its far end, the
  footing has to carry R = P + (P e + M) / (span - e), where e is from the
  column to the middle of the footing. The part above P is lifted off the far
  column, which must be heavy enough. That relief is not counted on there.
- Moments M of the column always act the worse way.
- The footing is a slab that reaches out sideways from the strap. At a corner
  there are two straps and the slab reaches out from both; each direction is
  designed for the whole pressure.
- The strap is bent the most where shear is 0, near the inner edge of the
  footing. It gets the same bars at the top and the bottom.
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
import tie_beams
from code_limits import _check
from cuts import cut, weigh
from database import get_development_length, interpolate_tau_c
from footing_pad import BARS, CONCRETE_COST, MAX_SPACING, MIN_SPACING, STEEL_COST, _cover_weight
from slab_panel import min_steel_percent, moment_capacity, steel_for

OTHER = {"x": "y", "y": "x"}
WIDTHS = (300, 350, 400, 450, 500, 600)
SHUTTER_COST = 350.0


def _reaction(row: dict[str, float], ways: dict[str, dict[str, float]], size: dict[str, float]) -> tuple[float, dict[str, float]]:
    """(load on the soil under this footing, lift at the far end of each strap)"""
    lift = {}
    for w, g in ways.items():
        e = size[w] / 2 - g["c0"]
        arm = g["span"] - e * (2 if g["both"] else 1)
        lift[w] = (row["p"] * e + row["m" + w]) / arm if arm > 0.5 else math.inf
    return row["p"] + sum(lift.values()), lift


def _pressure(row, ways, size) -> tuple[float, float]:
    """Highest and lowest kN/m2, without the footing itself."""
    r, _ = _reaction(row, ways, size)
    area = size["x"] * size["y"]
    swing = sum(6 * row["m" + w] / (area * size[w]) for w in "xy" if w not in ways)
    return r / area + swing, r / area - swing


def _strap_forces(rows, w, ways, size, half) -> tuple[float, float]:
    """(kN.m, kN) with load factors, the worst along the strap."""
    g, best_m, best_v = ways[w], 0.0, 0.0
    for row in rows:
        r, lift = _reaction(row, ways, size)
        q = (row["p"] + lift[w]) / size[w]
        m0 = row["m" + w]
        inner = size[w] - g["c0"]
        for k in range(21):
            x = half + (max(inner, half) - half) * k / 20  # from the column's face to the inner edge
            best_m = max(best_m, abs(row["p"] * x - q * (x + g["c0"]) ** 2 / 2) + m0)
            best_v = max(best_v, abs(row["p"] - q * (x + g["c0"])))
        best_v = max(best_v, lift[w])
    return best_m, best_v


def _slab(q, a, thick, d, dia, i) -> dict[str, Any]:
    """Bars across the strap, for a slab that reaches out a (m) under the pressure q."""
    mu = q * a * a / 2
    ast = steel_for(mu, d, i["fck"], i["fy"])
    least = min_steel_percent(i["fy"]) / 100 * 1000 * thick
    bar = math.pi / 4 * dia * dia
    spacing = int(math.floor(min(bar * 1000 / max(ast or 0.0, least), 3 * d, MAX_SPACING) / 10 + 1e-9) * 10)
    tau = q * max(a - d / 1000, 0.0) / d
    tau_c = lambda sp: interpolate_tau_c(i["fck"], 100 * bar / sp / d)  # noqa: E731
    while spacing > MIN_SPACING and tau_c(spacing) < tau:
        spacing -= 10
    area = bar * 1000 / max(spacing, 10)
    return {"mu": mu, "tooThin": ast is None, "least": least, "spacing": spacing, "area": area, "muR": moment_capacity(area, d, i["fck"], i["fy"]), "tau": tau, "tauC": tau_c(max(spacing, 10)),
            "a": a, "dia": dia, "notation": f"{dia}\u00d8 @ {spacing} mm c/c"}


def _try(i: dict[str, Any], size: dict[str, float], thick: int, dia: int, straps: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ways = i["ways"]
    worst = max(i["soil"], key=lambda row: _pressure(row, ways, size)[0])
    cover = _cover_weight(i, thick)
    high = _pressure(worst, ways, size)[0] + cover
    low = min(_pressure(row, ways, size)[1] for row in i["soil"]) + cover
    q = max(_pressure(row, ways, size)[0] for row in i["strength"])
    d = thick - i["cover"] - 1.5 * dia
    slabs = {}
    for w in "xy":  # bars along w: they reach out from the strap that runs the other way
        across = OTHER[w]
        if across in ways:
            half = straps[across]["b"] / 2000
            reach = size[w] - ways[w]["c0"] - half if w in ways else size[w] / 2 - half
            slabs[w] = _slab(q, max(reach, 0.0), thick, d, dia, i)
        else:
            slabs[w] = _slab(0.0, 0.0, thick, d, dia, i)
    c: dict[str, dict[str, Any]] = {}
    c["soilPressure"] = _check("Pressure on the soil \u2264 safe bearing capacity (Cl. 34.1)", "Soil pressure", i["sbc"], high, high <= i["sbc"] * (1 + 1e-9), "kN/m\u00b2", "\u2264", f"Worst case: {worst['name']}.")
    c["uplift"] = _check("The footing presses on the soil everywhere", "No lifting", 0.0, low, low >= 0, "kN/m\u00b2", "\u2265")
    for w, s in slabs.items():
        if not s["a"]:
            continue
        c[f"bending{w}"] = _check("Bending of the slab beside the strap (Cl. 34.2.3)", "Bending", s["mu"], s["muR"], not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN\u00b7m/m", "\u2265", s["notation"])
        c[f"shear{w}"] = _check("One-way shear beside the strap (Cl. 34.2.4.1(a))", "Shear", s["tauC"], s["tau"], s["tau"] <= s["tauC"], "N/mm\u00b2", "\u2264")
        # The bars need to grip only for the stress they carry (Cl. 26.2.1).
        ld = get_development_length(i["fck"], i["fy"], dia) * min(max(s["mu"] / s["muR"], 0.3), 1.0)
        grip = s["a"] * 1000 - i["cover"] + 8 * dia
        c[f"anchorage{w}"] = _check("Bars past the strap \u2265 Ld (Cl. 34.2.4.3)", "Anchorage", ld, grip, grip >= ld, "mm", "\u2265", "For the stress in the bars. Counts a 90\u00b0 bend at the ends.")
        c[f"spacing{w}"] = _check("Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, s["spacing"], s["spacing"] >= MIN_SPACING, "mm", "\u2265")
    for w, g in ways.items():
        lift = max(_reaction(row, ways, size)[1][w] for row in i["soil"])
        c[f"hold{w}"] = _check("The column at the far end of the strap is heavy enough to hold it down", "Hold-down", lift, g["hold"], g["hold"] >= lift, "kN", "\u2265")
    area = size["x"] * size["y"]
    steel = [cut(f"Bottom bars {'across' if w == 'x' else 'down'} the plan", "Straight", dia, size[OTHER[w]] * 1000 / max(s["spacing"], 10), size[w]) for w, s in slabs.items()]
    kg = weigh(steel)
    bad = [x for x in c.values() if x["status"] != "SAFE"]
    cost = area * thick / 1000 * CONCRETE_COST + kg[dia] * STEEL_COST
    return {"size": size, "thick": thick, "dia": dia, "slabs": slabs, "checks": c, "bad": bad, "high": high, "kg": kg, "cuts": steel, "cost": cost}


def _strap(i: dict[str, Any], w: str, size: dict[str, float]) -> dict[str, Any] | None:
    g = i["ways"][w]
    half = i["column"][w] / 2000
    m, v = _strap_forces(i["strength"], w, i["ways"], size, half)
    side = i["column"][OTHER[w]]
    deepest = int(min(i["depth"] * 1000 - 100, 1200) // 50 * 50)
    last = None
    for D in range(400, deepest + 1, 50):
        for b in WIDTHS:
            if b < min(side, WIDTHS[-1]) or D > 3 * b:
                continue
            asked = {"kind": "strap", "b": b, "D": D, "span": g["span"], "clear": max(g["span"] - 2 * half, 0.3), "column": i["column"][w], "ends": 2, "sag": 0.0, "hog": m,
                                    "shear": v, "hang": 0.0, "axial": g.get("axial", 0.0), "fck": i["fck"], "fy": i["fy"], "ductile": False}
            if tie_beams.hopeless(asked) and (b, D) != (WIDTHS[-1], deepest):
                continue
            got = tie_beams.design(asked)
            one = {"b": b, "D": D, "m": m, "v": v, "design": got}
            if got["verdict"] == "SAFE":
                return one
            last = one
    return last


def design(i: dict[str, Any]) -> dict[str, Any] | None:
    """The cheapest footing and straps that pass, or the nearest to it. None if no footing fits in the room there is.
    Also in i: fck, fy, cover, sbc, depth, column {x, y} (mm), side {way not held: longest m}."""
    ways = i["ways"]
    best = failed = None
    net = max(i["sbc"] - _cover_weight(i, 400), 0.2 * i["sbc"])
    least = {w: max(i["column"][w] / 1000 + 0.2, 0.8) for w in "xy"}
    most = {w: ways[w]["most"] if w in ways else i["side"][w] for w in "xy"}
    lead = "x" if "x" in ways else "y"
    steps = lambda w: [round(least[w] + 0.1 * k, 2) for k in range(int((most[w] - least[w]) * 10 + 1e-6) + 1)]  # noqa: E731
    start = max(row["p"] for row in i["soil"]) / net
    for first in steps(lead):
        for second in steps(OTHER[lead]):
            size = {lead: first, OTHER[lead]: second}
            if first * second < start or max(first, second) > 3 * min(first, second):
                continue
            if any(_pressure(row, ways, size)[0] > net * 1.02 for row in i["soil"]):
                continue
            # Larger ones in this line only cost more.
            straps = {w: _strap(i, w, size) for w in ways}
            if None in straps.values():
                break
            beam = sum(s["b"] * s["D"] / 1e6 * ways[w]["span"] * CONCRETE_COST + 2 * s["D"] / 1000 * ways[w]["span"] * SHUTTER_COST + sum(s["design"]["kg"].values()) * STEEL_COST for w, s in straps.items())
            weak = [f for s in straps.values() for f in s["design"]["bad"]]
            done = False
            for thick in range(300, int(min(i["depth"] * 1000, 900)) + 1, 50):
                for dia in BARS:
                    r = _try(i, size, thick, dia, straps)
                    r = {**r, "straps": straps, "cost": r["cost"] + beam, "bad": r["bad"] + weak}
                    if not r["bad"]:
                        done = True
                        if best is None or r["cost"] < best["cost"]:
                            best = r
                    elif failed is None or (len(r["bad"]), r["cost"]) < (len(failed["bad"]), failed["cost"]):
                        failed = r
                if done:
                    break
            break
    r = best or failed
    if r:
        r["asks"] = [quake.ask(*quake.PRESSURE, i["sbc"], quake.by_way(i["soil"], lambda row: _pressure(row, ways, r["size"])[0] + _cover_weight(i, r["thick"])))]
    return r
