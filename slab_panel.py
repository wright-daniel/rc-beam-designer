"""
slab_panel.py

One slab panel to IS 456:2000, designed per metre width.

Inputs: lx, ly (short and long effective span, m), D, cover, barDia (short
span), distBarDia (long span and distribution), fck, fy, floorFinish and
liveLoad (kN/m2, unfactored; the slab's own weight is added), exposure, and
the edges:
- cantilever: True for a slab fixed along one edge and projecting lx. edgeLoad
  (kN/m): a wall or railing along its free edge. shake: the share of its weight
  by which an earthquake shakes it up and down, IS 1893-1 Cl. 7.12.2.2.
- longEdges, shortEdges: how many of the two long / two short edges carry on
  into a neighbouring slab (0, 1 or 2).
- cornersFree: True if nothing holds the corners down.

Load path
- ly/lx > 2 is one-way: Mu from wL^2/8, or Tables 12 and 13 when it carries
  on over a long edge (these assume three or more similar spans).
- Otherwise two-way: Annex D Table 26 (nine edge cases), or Table 27 for a
  simply supported slab whose corners may lift.

Checks: bending at every strip, minimum steel and bar size (Cl. 26.5.2),
bar spacing (Cl. 26.3.3), shear (Cl. 40.2), span/depth (Cl. 23.2, with the
steel provided; extra steel is added if that is all it takes), anchorage
(Cl. 26.2), cover, and crack width (Annex F).
"""

from __future__ import annotations

import math
from typing import Any

from code_limits import EXPOSURE, MIN_RC_GRADE, _check, long_span_factor
from constants import SUPPORT_BAR_EXTENSION
from crack_width import crack_check, crack_width
from database import (get_development_length, get_tau_c_max, get_xu_max_ratio, interpolate_1d,
                      interpolate_tau_c)

RATIOS = [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.75, 2.0]

# Table 26: case -> (short span negative by ly/lx, short span positive by
# ly/lx, long span negative, long span positive)
TABLE_26: dict[int, tuple[list[float] | None, list[float], float, float]] = {
    1: ([.032, .037, .043, .047, .051, .053, .060, .065], [.024, .028, .032, .036, .039, .041, .045, .049], .032, .024),
    2: ([.037, .043, .048, .051, .055, .057, .064, .068], [.028, .032, .036, .039, .041, .044, .048, .052], .037, .028),
    3: ([.037, .044, .052, .057, .063, .067, .077, .085], [.028, .033, .039, .044, .047, .051, .059, .065], .037, .028),
    4: ([.047, .053, .060, .065, .071, .075, .084, .091], [.035, .040, .045, .049, .053, .056, .063, .069], .047, .035),
    5: ([.045, .049, .052, .056, .059, .060, .065, .069], [.035, .037, .040, .043, .044, .045, .049, .052], 0.0, .035),
    6: (None, [.035, .043, .051, .057, .063, .068, .080, .088], .045, .035),
    7: ([.057, .064, .071, .076, .080, .084, .091, .097], [.043, .048, .053, .057, .060, .064, .069, .073], 0.0, .043),
    8: (None, [.043, .051, .059, .065, .071, .076, .087, .096], .057, .043),
    9: (None, [.056, .064, .072, .079, .085, .089, .100, .107], 0.0, .056),
}
CASE_NAMES = {
    1: "interior panel", 2: "one short edge discontinuous", 3: "one long edge discontinuous",
    4: "two adjacent edges discontinuous", 5: "two short edges discontinuous", 6: "two long edges discontinuous",
    7: "three edges discontinuous, one long edge continuous", 8: "three edges discontinuous, one short edge continuous",
    9: "four edges discontinuous",
}
# (discontinuous long edges, discontinuous short edges) -> case
_CASE = {(0, 0): 1, (0, 1): 2, (1, 0): 3, (1, 1): 4, (0, 2): 5, (2, 0): 6, (1, 2): 7, (2, 1): 8, (2, 2): 9}

# Table 27, corners free to lift
TABLE_27_X = [.062, .074, .084, .093, .099, .104, .113, .118]
TABLE_27_Y = [.062, .061, .059, .055, .051, .046, .037, .029]

# Tables 12 and 13: (dead, live) for span, support and shear
ONE_WAY = {
    1: {"mid": (1 / 12, 1 / 10), "sup": (1 / 10, 1 / 9), "shear": (0.6, 0.6)},
    2: {"mid": (1 / 16, 1 / 12), "sup": (1 / 12, 1 / 9), "shear": (0.55, 0.6)},
}

BARS = (8, 10, 12, 16)
SPACING_STEP = 10   # mm
MIN_SPACING = 80    # mm, room to place and compact the concrete
EDGE_COVER = 25     # mm, cover at the end of a bar in its support
EFFECTIVE_WIDTH = 1000.0


def validate(i: dict[str, Any]) -> list[dict[str, str]]:
    e: list[dict[str, str]] = []

    def err(field, message):
        e.append({"field": field, "message": message})

    for k, name in (("lx", "Short span"), ("D", "Slab thickness"), ("cover", "Cover")):
        if not i.get(k) or i[k] <= 0:
            err(k, f"{name} must be more than 0")
    if not i.get("cantilever"):
        if not i.get("ly") or i["ly"] <= 0:
            err("ly", "Long span must be more than 0")
        elif i.get("lx") and i["ly"] < i["lx"]:
            err("ly", "The long span must not be less than the short span. Swap the two.")
    if i.get("lx") and i["lx"] > 12:
        err("lx", "Spans over 12 m are outside what this page designs")
    if i.get("D") and i["D"] > 0 and not 75 <= i["D"] <= 500:
        err("D", "Slab thickness must be between 75 and 500 mm")
    for k in ("barDia", "distBarDia"):
        if i.get(k) not in BARS:
            err(k, f"Choose a bar of {', '.join(map(str, BARS))} mm")
    if i.get("fck") not in (15, 20, 25, 30, 35, 40, 45, 50):
        err("fck", "Choose a concrete grade from M15 to M50")
    if i.get("fy") not in (250, 415, 500, 550):
        err("fy", "Choose Fe250, Fe415, Fe500 or Fe550")
    for k, name in (("floorFinish", "Floor finish and partitions"), ("liveLoad", "Live load")):
        if i.get(k) is None or i[k] < 0:
            err(k, f"{name} must be 0 or more")
    for k in ("longEdges", "shortEdges"):
        if (i.get(k) or 0) not in (0, 1, 2):
            err(k, "Choose 0, 1 or 2 edges")
    if i.get("exposure") and i["exposure"] not in EXPOSURE:
        err("exposure", "Unknown exposure")
    if not 0 <= (i.get("shake") or 0) <= 1:
        err("shake", "The shake up and down must be between 0 and 1 times the weight")
    if (i.get("edgeLoad") or 0) < 0:
        err("edgeLoad", "The load along the edge must be 0 or more")
    if not e and i["D"] - i["cover"] - i["barDia"] - i["distBarDia"] / 2 < 40:
        err("D", "The slab is too thin for this cover and these bars")
    return e


def min_steel_percent(fy: float) -> float:
    return 0.15 if fy < 415 else 0.12  # Cl. 26.5.2.1, deformed bars


def steel_for(mu: float, d: float, fck: float, fy: float) -> float | None:
    """mm2 per metre, Annex G-1.1(b); None if the section is too thin for a
    singly reinforced slab."""
    xu = get_xu_max_ratio(fy)
    if mu * 1e6 > 0.36 * xu * (1 - 0.42 * xu) * EFFECTIVE_WIDTH * d * d * fck:
        return None
    return 0.5 * fck / fy * (1 - math.sqrt(1 - 4.6 * mu * 1e6 / (fck * EFFECTIVE_WIDTH * d * d))) * EFFECTIVE_WIDTH * d


def moment_capacity(area: float, d: float, fck: float, fy: float) -> float:
    xu_lim = get_xu_max_ratio(fy)
    limit = 0.36 * xu_lim * (1 - 0.42 * xu_lim) * EFFECTIVE_WIDTH * d * d * fck
    if 0.87 * fy * area > 0.36 * fck * EFFECTIVE_WIDTH * xu_lim * d:
        return limit / 1e6
    return min(0.87 * fy * area * d * (1 - area * fy / (EFFECTIVE_WIDTH * d * fck)), limit) / 1e6


def bar_area(dia: float) -> float:
    return math.pi / 4 * dia * dia


def _spacing(area: float, dia: float, limit: float) -> int:
    raw = min(bar_area(dia) * EFFECTIVE_WIDTH / area, limit) if area > 0 else limit
    return int(math.floor(raw / SPACING_STEP + 1e-9) * SPACING_STEP)


def _strip(key, label, face, direction, mu, d, dia, i, ast_min, limit, role="main") -> dict[str, Any]:
    ast = steel_for(mu, d, i["fck"], i["fy"])
    need = max(ast or 0.0, ast_min)
    s = _spacing(need, dia, limit)
    out = {"key": key, "label": label, "face": face, "direction": direction, "role": role, "mu": mu, "d": d, "dia": dia,
           "astMoment": ast, "astMin": ast_min, "astRequired": need, "maxSpacing": limit, "tooThin": ast is None}
    _set_spacing(out, max(s, SPACING_STEP), i)
    return out


def _set_spacing(strip: dict[str, Any], s: int, i: dict[str, Any]) -> None:
    strip["spacing"] = s
    strip["astProvided"] = bar_area(strip["dia"]) * EFFECTIVE_WIDTH / s
    strip["muR"] = moment_capacity(strip["astProvided"], strip["d"], i["fck"], i["fy"])
    strip["notation"] = f"{strip['dia']}\u00d8 @ {s} mm c/c"


def _loads(i: dict[str, Any]) -> dict[str, float]:
    sw = 25.0 * i["D"] / 1000
    dead = sw + i["floorFinish"]
    return {"selfWeight": sw, "floorFinish": i["floorFinish"], "dead": dead, "live": i["liveLoad"],
            "edge": (i.get("edgeLoad") or 0.0) if i.get("cantilever") else 0.0,
            "wd": 1.5 * dead, "wl": 1.5 * i["liveLoad"], "wu": 1.5 * (dead + i["liveLoad"])}


def _tension_factor(fy: float, req: float, prov: float, d: float) -> tuple[float, float, float]:
    pt = 100 * prov / (EFFECTIVE_WIDTH * d)
    fs = 0.58 * fy * min(req / prov, 1.0)
    den = 0.225 + 0.00322 * fs + 0.625 * math.log10(pt)
    return (min(2.0, 1 / den) if den > 0 else 2.0), pt, fs


def design_slab_panel(inputs: dict[str, Any]) -> dict[str, Any]:
    i = dict(inputs)
    lx, ly = i["lx"], i.get("ly")
    D, cover, phi, phi2, fy = i["D"], i["cover"], i["barDia"], i["distBarDia"], i["fy"]
    w = _loads(i)
    d = D - cover - phi / 2
    d2 = d - phi / 2 - phi2 / 2
    long_on, short_on = i.get("longEdges") or 0, i.get("shortEdges") or 0
    ast_min = min_steel_percent(fy) / 100 * EFFECTIVE_WIDTH * D
    lim_main = lambda dd: min(3 * dd, 300)  # noqa: E731  Cl. 26.3.3(b)(1)
    lim_dist = min(5 * d2, 300)              # Cl. 26.3.3(b)(2), 300 since Amendment 3
    strips: list[dict[str, Any]] = []
    coeff: dict[str, Any] | None = None
    r: dict[str, Any] = {"loads": w, "d": d, "dLong": d2, "astMin": ast_min}

    if i.get("cantilever"):
        kind, basic = "cantilever", 7
        # An earthquake shakes it up and down: 1.5 (DL + LL), 1.2 (DL + LL + EL) or 1.5 (DL + EL), whichever is worst.
        shake = i.get("shake") or 0.0
        sums = [("1.5 (DL + LL)", 1.5, 1.5)] + ([("1.2 (DL + LL + EL)", 1.2 * (1 + shake), 1.2), ("1.5 (DL + EL)", 1.5 * (1 + shake), 0.0)] if shake else [])
        rows = [(name, (fd * w["dead"] + fl * w["live"]) * lx * lx / 2 + fd * w["edge"] * lx, (fd * w["dead"] + fl * w["live"]) * lx + fd * w["edge"]) for name, fd, fl in sums]
        r["case"], mu, _ = max(rows, key=lambda x: x[1])
        vu = max(x[2] for x in rows)
        strips.append(_strip("top", "Top, over the support", "top", "short", mu, d, phi, i, ast_min,
                             lim_main(d)))
        strips.append(_strip("dist", "Distribution bars", "top", "long", 0.0, d2, phi2, i, ast_min, lim_dist,
                             "distribution"))
        governing, shear_strip = strips[0], strips[0]
    elif ly / lx > 2:
        kind = "one-way"
        if long_on:
            c = ONE_WAY[long_on]
            coeff = {"table": "Tables 12 and 13", "mid": c["mid"], "sup": c["sup"], "shear": c["shear"],
                     "span": "end span" if long_on == 1 else "interior span"}
            m_mid = (c["mid"][0] * w["wd"] + c["mid"][1] * w["wl"]) * lx * lx
            m_sup = (c["sup"][0] * w["wd"] + c["sup"][1] * w["wl"]) * lx * lx
            vu = (c["shear"][0] * w["wd"] + c["shear"][1] * w["wl"]) * lx
        else:
            m_mid, m_sup, vu = w["wu"] * lx * lx / 8, 0.0, w["wu"] * lx / 2
        strips.append(_strip("shortBottom", "Bottom, short span", "bottom", "short", m_mid, d, phi, i, ast_min, lim_main(d)))
        if m_sup:
            strips.append(_strip("shortTop", "Top, over continuing long edges", "top", "short", m_sup, d, phi, i, ast_min,
                                 lim_main(d)))
        strips.append(_strip("dist", "Distribution bars, long way", "bottom", "long", 0.0, d2, phi2, i, ast_min, lim_dist,
                             "distribution"))
        governing, basic = strips[0], {0: 20, 1: 23, 2: 26}[long_on]
        shear_strip = strips[1] if m_sup else strips[0]
    else:
        kind = "two-way"
        ratio = ly / lx
        free = bool(i.get("cornersFree")) and not long_on and not short_on
        if free:
            ax, ay = interpolate_1d(ratio, RATIOS, TABLE_27_X), interpolate_1d(ratio, RATIOS, TABLE_27_Y)
            coeff = {"table": "Table 27", "name": "simply supported, corners free to lift", "axPos": ax, "axNeg": 0.0,
                     "ayPos": ay, "ayNeg": 0.0}
        else:
            case = _CASE[(2 - long_on, 2 - short_on)]
            neg, pos, ay_neg, ay_pos = TABLE_26[case]
            coeff = {"table": "Table 26", "case": case, "name": CASE_NAMES[case],
                     "axPos": interpolate_1d(ratio, RATIOS, pos), "axNeg": interpolate_1d(ratio, RATIOS, neg) if neg else 0.0,
                     "ayPos": ay_pos, "ayNeg": ay_neg}
        k = w["wu"] * lx * lx
        strips.append(_strip("shortBottom", "Bottom, short span", "bottom", "short", coeff["axPos"] * k, d, phi, i, ast_min,
                             lim_main(d)))
        strips.append(_strip("longBottom", "Bottom, long span", "bottom", "long", coeff["ayPos"] * k, d2, phi2, i, ast_min,
                             lim_main(d2)))
        if coeff["axNeg"]:
            strips.append(_strip("shortTop", "Top, over continuing long edges", "top", "short", coeff["axNeg"] * k, d, phi,
                                 i, ast_min, lim_main(d)))
        if coeff["ayNeg"]:
            strips.append(_strip("longTop", "Top, over continuing short edges", "top", "long", coeff["ayNeg"] * k, d2, phi2,
                                 i, ast_min, lim_main(d2)))
        # A continuing edge draws more load than a free one, as in Table 13.
        vu = (0.6 if long_on == 1 else 0.5) * w["wu"] * lx
        governing, basic = strips[0], {0: 20, 1: 23, 2: 26}[long_on]
        shear_strip = next((s for s in strips if s["key"] == "shortTop"), strips[0])

    r.update(kind=kind, coefficients=coeff, vu=vu, strips=strips, governing=governing["key"])
    r["deflection"] = _deflection(i, governing, basic, lx, kind)

    # Discontinuous edges: half the span steel on top, against accidental
    # fixing (Annex D-1.6; the same is good practice for one-way slabs).
    if kind != "cantilever":
        _edge_top_steel(i, r, strips, long_on, short_on, ast_min)
        if kind == "two-way" and coeff["table"] == "Table 26":
            _corner_steel(i, r, governing, long_on, short_on)

    r["checks"] = _checks(i, r, governing, shear_strip)
    r["verdict"], r["verdictReason"] = _verdict(r["checks"])
    r["verdictBreakdown"] = _breakdown(r["checks"])
    return r


def _deflection(i, strip, basic, span, kind) -> dict[str, Any]:
    """Span/depth, Cl. 23.2.1. If only a little more steel is needed to pass,
    close up the bars (down to MIN_SPACING, at most double the steel)."""
    d, factor = strip["d"], long_span_factor(span, "cantilever" if kind == "cantilever" else "simply_supported")
    actual = span * 1000 / d
    first = strip["spacing"]

    def allowed():
        kt, pt, fs = _tension_factor(i["fy"], strip["astRequired"], strip["astProvided"], d)
        return basic * factor * kt, kt, pt, fs

    a = allowed()
    s = first
    while a[0] < actual and s - SPACING_STEP >= max(MIN_SPACING, first / 2):
        s -= SPACING_STEP
        _set_spacing(strip, s, i)
        a = allowed()
    if a[0] < actual:  # more steel does not help enough: go back
        _set_spacing(strip, first, i)
        a = allowed()
    elif s < first:
        strip["note"] = "Closer than strength needs, to limit sagging."
    return {"basic": basic, "spanFactor": factor, "kt": a[1], "pt": a[2], "fs": a[3], "allowed": a[0], "actual": actual}


def _edge_top_steel(i, r, strips, long_on, short_on, ast_min) -> None:
    edges = []
    by = {s["key"]: s for s in strips}
    if long_on < 2:
        edges.append(("shortEdgeTop", "Top, at the free-ending long edges", by["shortBottom"], "short"))
    if short_on < 2 and "longBottom" in by:
        edges.append(("longEdgeTop", "Top, at the free-ending short edges", by["longBottom"], "long"))
    for key, label, bottom, direction in edges:
        d = bottom["d"]
        area = max(bottom["astRequired"] / 2, ast_min)
        st = {"key": key, "label": label, "face": "top", "direction": direction, "role": "edge", "mu": 0.0, "d": d,
              "dia": bottom["dia"], "astMoment": 0.0, "astMin": ast_min, "astRequired": area,
              "maxSpacing": min(3 * d, 300), "tooThin": False}
        _set_spacing(st, max(_spacing(area, bottom["dia"], st["maxSpacing"]), SPACING_STEP), i)
        strips.append(st)


def _corner_steel(i, r, governing, long_on, short_on) -> None:
    """Annex D-1.8 to D-1.10: mesh top and bottom at corners held down."""
    # Corners with both edges, or only one edge, discontinuous. On each axis
    # the edges are opposite, so counts multiply.
    a, b = 2 - long_on, 2 - short_on
    both, one = a * b, a * short_on + b * long_on
    if not both and not one:
        return
    dia, limit = governing["dia"], min(3 * governing["d"], 300)
    out = {"size": i["lx"] / 5, "both": None, "one": None}
    for key, count, share in (("both", both, 0.75), ("one", one, 0.375)):
        if count:
            area = share * governing["astRequired"]
            s = _spacing(area, dia, limit)
            out[key] = {"corners": count, "area": area, "dia": dia, "spacing": s, "notation": f"{dia}\u00d8 @ {s} mm c/c"}
    r["cornerSteel"] = out


def _checks(i, r, governing, shear_strip) -> dict[str, dict[str, Any]]:
    checks: dict[str, dict[str, Any]] = {}
    D, cover, fck, fy = i["D"], i["cover"], i["fck"], i["fy"]
    main = [s for s in r["strips"] if s["role"] == "main"]
    for s in main:
        checks[f"bending_{s['key']}"] = _check(
            f"Bending strength: {s['label'].lower()} (Annex G-1.1)", "Bending", s["mu"], s["muR"],
            not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN\u00b7m/m", "\u2265", s["notation"],
            "The slab is too thin for this bending. Make it thicker." if s["tooThin"] else "Add more steel.")
    # Steel too crowded
    tight = min(r["strips"], key=lambda s: s["spacing"])
    checks["spacingMin"] = _check(
        "Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, tight["spacing"],
        tight["spacing"] >= MIN_SPACING, "mm", "\u2265", None, "Use a larger bar or a thicker slab.",
        fail="DETAILING REQUIRED")
    for s in (x for x in r["strips"] if x["key"] in ("shortBottom", "longBottom", "top", "dist")):
        rule = "min(5d, 300)" if s["role"] == "distribution" else "min(3d, 300)"
        checks[f"spacing_{s['key']}"] = _check(
            f"Bar spacing: {s['label'].lower()} \u2264 {rule} (Cl. 26.3.3)", "Bar spacing", s["maxSpacing"], s["spacing"],
            s["spacing"] <= s["maxSpacing"], "mm", "\u2264")
    least = min(r["strips"], key=lambda s: s["astProvided"])
    checks["minimumSteel"] = _check(
        f"Minimum steel {min_steel_percent(fy):g}% of the section (Cl. 26.5.2.1)", "Minimum steel", r["astMin"],
        least["astProvided"], least["astProvided"] >= r["astMin"] * (1 - 1e-9), "mm\u00b2/m", "\u2265")
    big = max(i["barDia"], i["distBarDia"])
    checks["barSize"] = _check("Bar size \u2264 thickness / 8 (Cl. 26.5.2.2)", "Bar size", D / 8, big, big <= D / 8, "mm",
                               "\u2264", None, "Use smaller bars or a thicker slab.")

    # Shear at the support, Cl. 40.2.1.1 and 40.2.3.1
    d = shear_strip["d"]
    tau_v = r["vu"] * 1000 / (EFFECTIVE_WIDTH * d)
    pt = 100 * shear_strip["astProvided"] / (EFFECTIVE_WIDTH * d)
    k = 1.3 if D <= 150 else 1.0 if D >= 300 else 1.6 - 0.002 * D
    tau_c = interpolate_tau_c(fck, pt)
    allowed = min(k * tau_c, 0.5 * get_tau_c_max(fck))
    r["shear"] = {"tauV": tau_v, "tauC": tau_c, "k": k, "pt": pt, "allowed": allowed}
    checks["shear"] = _check("Shear stress \u2264 k \u03c4c, no stirrups in a slab (Cl. 40.2.1.1)", "Shear", allowed, tau_v,
                             tau_v <= allowed, "N/mm\u00b2", "\u2264", None, "Make the slab thicker.")

    df = r["deflection"]
    checks["deflection"] = _check("Deflection, span / effective depth (Cl. 23.2.1)", "Deflection", df["allowed"], df["actual"],
                                  df["actual"] <= df["allowed"] * (1 + 1e-9), "L/d", "\u2264", None, _thicker(i, governing, df))

    # Anchorage
    ws = i.get("supportWidth") or 230
    ld = get_development_length(fck, fy, governing["dia"])
    r["ld"] = ld
    if r["kind"] == "cantilever":
        checks["anchorage"] = {
            "name": "Anchorage of the top bars behind the support (Cl. 26.2.1)", "shortName": "Anchorage", "required": ld,
            "provided": None, "status": "NOT EVALUATED", "unit": "mm", "comparator": "\u2265",
            "note": f"Carry every top bar at least {ld:.0f} mm past the support face, into the slab or beam behind it."}
    else:
        into = ws - EDGE_COVER + 8 * governing["dia"]
        l0 = min(max(ws / 2 - EDGE_COVER, 0) + 8 * governing["dia"], max(governing["d"], 12 * governing["dia"]))
        avail = 1.3 * governing["muR"] * 1e3 / r["vu"] + l0
        ok = ld <= avail and into >= ld / 3
        checks["anchorage"] = _check(
            "Anchorage of the bottom bars at the supports (Cl. 26.2.3.3)", "Anchorage", ld, avail, ok, "mm", "\u2265",
            f"Ld \u2264 1.3 M1/V + L0, and at least Ld/3 = {ld / 3:.0f} mm into the support ({into:.0f} mm with a bend).",
            "Use smaller bars or a wider support.", fail="DETAILING REQUIRED")
        top = [s for s in main if s["face"] == "top"]
        if top:
            s = max(top, key=lambda x: x["dia"])
            span = i["lx"] * 1000 if s["direction"] == "short" else i["ly"] * 1000
            ext = SUPPORT_BAR_EXTENSION * span - ws / 2
            ldt = get_development_length(fck, fy, s["dia"])
            if ext < ldt:  # a narrow slab: the top bars run on to the beam at the other side
                ext = span - ws
                r["topThrough"] = s["direction"]
            checks["anchorageTop"] = _check("Top bars past the support face \u2265 Ld (Cl. 26.2.1)", "Top anchorage", ldt, ext,
                                            ext >= ldt, "mm", "\u2265", "This slab is narrow, so carry its top bars right across to the other side." if r.get("topThrough") else None, "Use smaller top bars.", fail="DETAILING REQUIRED")

    # Durability
    grade = MIN_RC_GRADE
    exposure = i.get("exposure")
    if exposure:
        need, grade = EXPOSURE[exposure]
        note = None
        if exposure == "mild" and max(i["barDia"], i["distBarDia"]) <= 12:
            need, note = 15, "Reduced by 5 mm for bars up to 12 mm (Table 16, note 1)."
        elif exposure in ("severe", "very_severe") and fck >= 35:
            need, note = need - 5, "Reduced by 5 mm because the concrete is M35 or better (Table 16, note 2)."
        checks["nominalCover"] = _check(f"Nominal cover for {exposure.replace('_', ' ')} exposure (Table 16)", "Cover", need,
                                        cover, cover >= need, "mm", "\u2265", note, f"Increase the cover to at least {need} mm.")
    checks["concreteGrade"] = _check("Concrete grade (Table 5)" if exposure else "Concrete grade (Cl. 6.1.2)", "Concrete grade",
                                     grade, fck, fck >= grade, "N/mm\u00b2", "\u2265", None, f"Use M{grade} or better.")

    # Cracks, at the strip where the steel works hardest
    worst = None
    for s in main:
        if s["tooThin"] or s["mu"] <= 0:
            continue
        clear = cover if s["direction"] == "short" else cover + i["barDia"]
        c = crack_width(s["mu"] / 1.5, EFFECTIVE_WIDTH, D, s["d"], s["astProvided"], s["dia"], clear, s["spacing"], fck, edge=False)
        c["strip"] = s["key"]
        if worst is None or c["width"] > worst["width"]:
            worst = c
    if worst:
        r["crack"] = worst
        checks["crackWidth"] = crack_check(worst, exposure)
    return checks


def _thicker(i, strip, df) -> str:
    need = df["actual"] / df["allowed"] * strip["d"] + i["D"] - strip["d"]
    return f"Try a slab about {math.ceil(need / 5) * 5:.0f} mm thick, then design again."


_GROUPS = [("Bending", "bending"), ("Shear", "shear"), ("Deflection", "deflection"), ("Anchorage", "anchorage"),
           ("Bars and spacing", ("spacing", "minimumSteel", "barSize")), ("Durability", ("nominalCover", "concreteGrade", "crackWidth"))]
_RANK = {"SAFE": 0, "NOT EVALUATED": 0, "DETAILING REQUIRED": 1, "UNSAFE": 2}


def _breakdown(checks) -> list[dict[str, str]]:
    out = []
    for label, prefix in _GROUPS:
        st = [c["status"] for k, c in checks.items() if k.startswith(prefix)]
        if st:
            worst = max(st, key=_RANK.get)
            out.append({"label": label, "status": "SAFE" if _RANK[worst] == 0 else worst})
    return out


def _verdict(checks) -> tuple[str, str]:
    bad = [g for g in _breakdown(checks) if g["status"] == "UNSAFE"]
    if bad:
        return "UNSAFE", f"The slab does not pass: {', '.join(g['label'].lower() for g in bad)}."
    warn = [g for g in _breakdown(checks) if g["status"] == "DETAILING REQUIRED"]
    if warn:
        return "DETAILING REQUIRED", f"Strong enough, but review: {', '.join(g['label'].lower() for g in warn)}."
    return "SAFE", "All strength and serviceability checks satisfied."
