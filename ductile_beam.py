"""
ductile_beam.py

Ductile detailing of beams in earthquake-resisting frames per IS 13920:2016
(Section 6, flexural members). Runs after design_beam() when the caller
sets input "ductile": True. It (1) raises bar requirements where the code
asks for more than IS 456, (2) designs the confinement hoops at the beam
ends, and (3) adds the IS 13920 checks to the result.

What a single-section design CAN check is checked. What needs both end
sections or the frame's gravity loads (bottom steel at a joint face vs top
steel there, steel at any section vs the joint faces, capacity-design
shear from plastic hinging) is reported as NOT EVALUATED with the reason,
never silently passed.
"""

from __future__ import annotations

import math
from typing import Any

from reinforcement_optimizer import select_beam_bars_with_layers

MIN_WIDTH = 200            # mm
MIN_WIDTH_DEPTH = 0.3
MAX_RATIO = 0.025          # each face
MIN_LONG_DIA = 12          # mm, at least two bars top and bottom
MIN_HOOP_DIA = 8           # mm
END_ZONE_SPACING_CAP = 100  # mm
FIRST_HOOP = 50            # mm from the joint face

DUCTILE_CHECK_KEYS = {
    "ductileWidth", "ductileWidthDepth", "ductileDepthSpan", "ductileMinBarsBottom",
    "ductileMinBarsTop", "ductileMinSteelBottom", "ductileMinSteelTop", "ductileMaxSteelBottom",
    "ductileMaxSteelTop", "ductileHoopDia", "ductileHoopSpacingEnd", "ductileHoopSpacingMid",
    "ductileJointFaceSteel", "ductileCapacityShear", "ductileConcreteGrade", "ductileSeismicForces",
}


def min_steel_ratio(fck: float, fy: float) -> float:
    """IS 13920:2016 Cl. 6.2: rho_min = 0.24 sqrt(fck) / fy on any face."""
    return 0.24 * math.sqrt(fck) / fy


def select_ductile_bars(area: float, b: float, D: float, cover: float, stirrup_dia: float,
                        max_clear_gap: float | None = None, max_dia: float | None = None) -> dict[str, Any]:
    """Bar selection with at least two bars of 12 mm or more."""
    target = max(area, 2 * math.pi / 4 * MIN_LONG_DIA ** 2)
    sel = select_beam_bars_with_layers(target, b, D, cover, stirrup_dia, max_clear_gap=max_clear_gap, max_dia=max_dia)
    if sel.get("fits") and sel.get("layerCount") == 1 and sel["diameter"] < MIN_LONG_DIA:
        for alt in sel.get("alternatives") or []:
            if alt["diameter"] >= MIN_LONG_DIA and alt["totalArea"] >= target:
                sel = dict(sel)
                sel.update(layers=[{"count": alt["count"], "diameter": alt["diameter"], "totalArea": alt["totalArea"]}],
                           totalArea=alt["totalArea"], notation=alt["notation"], diameter=alt["diameter"])
                break
    sel["astRequired"] = area
    return sel


def _min_dia(sel: dict[str, Any] | None) -> float | None:
    if not sel or not sel.get("fits"):
        return None
    return min(layer["diameter"] for layer in sel["layers"])


def _count(sel: dict[str, Any] | None) -> int:
    if not sel or not sel.get("fits"):
        return 0
    return sum(layer["count"] for layer in sel["layers"])


def _chk(name, short, required, provided, ok, unit, comparator, note=None, status=None):
    c = {
        "name": name, "shortName": short, "required": required, "provided": provided,
        "status": status or ("SAFE" if ok else "UNSAFE"), "unit": unit, "comparator": comparator,
    }
    if note:
        c["note"] = note
    return c


def required_bottom_area(inputs: dict[str, Any], d: float) -> float:
    """Seismic minimum for one face. Uses the deepest d any allowed bar
    (>= 12 mm) could sit at, so the check against the bars finally chosen
    cannot fall short by a rounding of d."""
    d_max = inputs["D"] - inputs["cover"] - (inputs.get("stirrupDia") or 8) - MIN_LONG_DIA / 2
    return min_steel_ratio(inputs["fck"], inputs["fy"]) * inputs["b"] * max(d, d_max)


def apply_is13920_beam(inputs: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    b, D, cover = inputs["b"], inputs["D"], inputs["cover"]
    fck, fy = inputs["fck"], inputs["fy"]
    stirrup_dia = inputs.get("stirrupDia") or 8
    checks = result["checks"]
    ps = result.get("providedSection") or {}
    d = ps.get("dProvided") or result["d"]
    rho_min = min_steel_ratio(fck, fy)
    a_min = rho_min * b * d
    a_select = required_bottom_area(inputs, d)  # target when choosing bars
    # Floors set by a multi-section design (joint-face rules, Cl. 6.2.3/6.2.4).
    top_select = max(a_select, inputs.get("minTopSteel") or 0)
    a_max = MAX_RATIO * b * d

    # --- top steel: designed compression steel or the IS 13920 minimum ---
    if result.get("compressionBars"):
        top = result.get("compressionBars")
        top_area_req = max(result.get("asc", 0), top_select)
        if top and top.get("fits") and top["totalArea"] < top_area_req:
            top = select_ductile_bars(top_area_req, b, D, cover, stirrup_dia, max_dia=inputs.get("maxBarDia"))
            result["compressionBars"] = top
    else:
        top = select_ductile_bars(top_select, b, D, cover, stirrup_dia, max_dia=inputs.get("maxBarDia"))
        top["role"] = "Torsion and IS 13920 minimum" if result.get("torsion") else "IS 13920 minimum steel"
        result["topBars"] = top
    bottom = result.get("tensionBars")

    # --- geometry ---
    checks["ductileWidth"] = _chk("Beam width b ≥ 200 mm (IS 13920 Cl. 6.1)", "Width", MIN_WIDTH, b,
                                  b >= MIN_WIDTH, "mm", "≥")
    checks["ductileWidthDepth"] = _chk("Width/depth b/D ≥ 0.3 (IS 13920 Cl. 6.1)", "b/D", MIN_WIDTH_DEPTH,
                                       b / D, b / D >= MIN_WIDTH_DEPTH - 1e-9, "", "≥")
    span = inputs.get("span")
    if span:
        clear = span * 1000 - (inputs.get("supportWidth") or 230)
        checks["ductileDepthSpan"] = _chk("Depth D ≤ clear span / 4 (IS 13920 Cl. 6.1)", "D vs span",
                                          clear / 4, D, D <= clear / 4, "mm", "≤")

    checks["ductileConcreteGrade"] = _chk("Concrete M20 or better (IS 13920 Cl. 5.2)", "Seismic concrete", 20, fck,
                                          fck >= 20, "N/mm²", "≥")

    # --- longitudinal steel, each face ---
    for face, sel in (("Bottom", bottom), ("Top", top)):
        n, dmin = _count(sel), _min_dia(sel)
        area = sel["totalArea"] if sel and sel.get("fits") else None
        checks[f"ductileMinBars{face}"] = _chk(
            f"{face}: at least 2 bars of ≥ 12 mm (IS 13920 Cl. 6.2)", f"{face} bars", 2, n,
            n >= 2 and (dmin or 0) >= MIN_LONG_DIA, "bars", "≥",
            note=None if (dmin or 0) >= MIN_LONG_DIA else f"Smallest bar is {dmin or 0:.0f} mm.")
        checks[f"ductileMinSteel{face}"] = _chk(
            f"{face}: steel ≥ 0.24√fck/fy · b d (IS 13920 Cl. 6.2)", f"{face} min steel",
            a_min, area, area is not None and area >= a_min * (1 - 1e-9), "mm²", "≥")
        checks[f"ductileMaxSteel{face}"] = _chk(
            f"{face}: steel ≤ 2.5% of b d (IS 13920 Cl. 6.2)", f"{face} max steel",
            a_max, area, area is not None and area <= a_max, "mm²", "≤")

    not_eval = ("Needs the steel at both joint faces of the span (support moments). Check on the "
                "frame drawings, or use the multi-section beam design planned for a later release.")
    checks["ductileJointFaceSteel"] = _chk(
        "Bottom steel at joint face ≥ ½ top steel there; any section ≥ ¼ of joint-face top "
        "steel (IS 13920 Cl. 6.2)", "Joint-face steel", None, None, True, "", "≥",
        note=not_eval, status="NOT EVALUATED")

    # --- hoops ---
    checks["ductileHoopDia"] = _chk("Hoop diameter ≥ 8 mm, 135° hooks (IS 13920 Cl. 6.3)", "Hoop dia",
                                    MIN_HOOP_DIA, stirrup_dia, stirrup_dia >= MIN_HOOP_DIA, "mm", "≥")
    dmin_long = min(x for x in (_min_dia(bottom), _min_dia(top), inputs["mainBarDia"]) if x)
    shear = result.get("shear") or {}
    s_shear = shear.get("spacingRequired") or math.inf
    end_limit = min(d / 4, 6 * dmin_long, END_ZONE_SPACING_CAP)
    s_end = max(math.floor(min(end_limit, s_shear) / 5) * 5, 50)
    mid_limit = d / 2
    s_mid_base = shear.get("spacingAdopted") or math.floor(min(0.75 * d, 300) / 10) * 10
    s_mid = max(math.floor(min(mid_limit, s_mid_base) / 10) * 10, 50)
    end_zone = 2 * d
    checks["ductileHoopSpacingEnd"] = _chk(
        "Hoop spacing within 2d of each joint face ≤ min(d/4, 6×smallest bar, 100) "
        "(IS 13920 Cl. 6.3)", "End-zone hoops", end_limit, s_end, s_end <= end_limit, "mm", "≤",
        note=f"Limits: d/4 = {d / 4:.0f}, 6×{dmin_long:.0f} = {6 * dmin_long:.0f}, 100 mm. First hoop "
             f"{FIRST_HOOP} mm from the joint face.")
    checks["ductileHoopSpacingMid"] = _chk("Hoop spacing elsewhere ≤ d/2 (IS 13920 Cl. 6.3)", "Mid-span hoops",
                                           mid_limit, s_mid, s_mid <= mid_limit, "mm", "≤")
    checks["ductileCapacityShear"] = _chk(
        "Capacity-design shear from plastic hinges, 1.4(Mu,lim,s + Mu,lim,h)/L + gravity shear "
        "(IS 13920 Cl. 6.3)", "Capacity shear", None, None, True, "kN", "≤",
        note="Needs the gravity load on the span and the hogging capacity at each end. Enter Vu as the "
             "capacity-design shear if you have it; hoops are then designed for it.",
        status="NOT EVALUATED")

    legs = inputs.get("stirrupLegs") or shear.get("legs") or 2
    result["ductile"] = {
        "code": "IS 13920:2016",
        "rhoMin": rho_min,
        "minAreaPerFace": a_min,
        "endZoneLength": end_zone,
        "endSpacing": s_end,
        "midSpacing": s_mid,
        "firstHoop": FIRST_HOOP,
        "notation": (f"{legs}-legged {stirrup_dia:.0f} mm hoops @ {s_end:.0f} c/c for {end_zone:.0f} mm "
                     f"from each face (first at {FIRST_HOOP} mm), @ {s_mid:.0f} c/c elsewhere"),
        "advisories": [
            "Use ductile reinforcement (IS 1786 'D' grades) and concrete of at least M20 (IS 13920 Cl. 5); "
            "M25 for buildings over 15 m tall in zones III to V.",
            "Stirrups are designed to carry all the shear: IS 13920 Cl. 6.3.4 does not count the concrete.",
            "Hoops: 135° hooks with 6×dia extension, not less than 65 mm.",
            "Laps: not within the joint or 2d of its face; hoops @ 150 mm max over the lap; "
            "not more than 50% of bars lapped at one section.",
        ],
    }
    result["checks"] = checks
    return result
