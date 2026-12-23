"""
code_limits.py

IS 456:2000 limits for a beam that sit outside the strength equations:

- Durability, Cl. 26.4.2 / Table 16 (cover) and Table 5 (concrete grade)
- Largest clear gap between tension bars, for crack control, Cl. 26.3.3 / Table 15
- Links that hold compression bars, Cl. 26.5.1.2 with Cl. 26.5.3.2(c)
- Side-face bars in deep beams, Cl. 26.5.1.3
- Sideways stability, Cl. 23.3
- Span/depth ratio for spans over 10 m, Cl. 23.2.1(b)

beam_design.py calls these; nothing here imports it.
"""

from __future__ import annotations

import math
from typing import Any

from torsion import SIDE_FACE_DEPTH_TORSION

# Exposure -> (nominal cover mm, minimum grade for reinforced concrete)
EXPOSURE = {
    "mild": (20, 20),
    "moderate": (30, 25),
    "severe": (45, 30),
    "very_severe": (50, 35),
    "extreme": (75, 40),
}
MIN_RC_GRADE = 20

SIDE_FACE_DEPTH = 750       # mm
SIDE_FACE_RATIO = 0.001     # of the web area, both faces together
SIDE_FACE_MAX_GAP = 300     # mm, or the web thickness if less
SIDE_FACE_DIAS = (10, 12, 16)

DURABILITY_CHECK_KEYS = {"nominalCover", "concreteGrade"}
CODE_LIMIT_DETAILING_KEYS = {"barSpacingMax", "crackWidth", "sideFaceSteel", "lateralStability"}


def _check(name, short, required, provided, ok, unit, comparator, note=None, message=None, fail="UNSAFE"):
    c = {"name": name, "shortName": short, "required": required, "provided": provided,
         "status": "SAFE" if ok else fail, "unit": unit, "comparator": comparator}
    if note:
        c["note"] = note
    if message and not ok:
        c["message"] = message
    return c


def max_clear_gap(fy: float) -> float:
    """Table 15 with no moment redistribution: 300 mm for Fe250, 180 for
    Fe415, 150 for Fe500. The table follows 75000/fy, used for Fe550."""
    return {250: 300.0, 415: 180.0, 500: 150.0}.get(fy, 75000.0 / fy)


def clear_gap(selection: dict[str, Any], b: float, cover: float, stirrup_dia: float) -> float | None:
    """Clear gap between the bars of the layer nearest the tension face,
    spread evenly between the stirrup legs."""
    if not selection or not selection.get("fits") or not selection.get("layers"):
        return None
    n, dia = selection["layers"][0]["count"], selection["layers"][0]["diameter"]
    if n < 2:
        return None
    return (b - 2 * cover - 2 * stirrup_dia - n * dia) / (n - 1)


def compression_link_limit(b: float, selection: dict[str, Any] | None) -> float | None:
    """Largest link spacing that still holds the compression bars: the least
    of the beam width, 16 x the smallest bar and 300 mm."""
    if not selection or not selection.get("fits"):
        return None
    dia = min(layer["diameter"] for layer in selection["layers"])
    return min(b, 16 * dia, 300)


def long_span_factor(span: float, support_type: str) -> float:
    """Cl. 23.2.1(b): basic L/d x 10/span above 10 m (not for cantilevers,
    whose deflection has to be calculated)."""
    return 10 / span if span > 10 and support_type != "cantilever" else 1.0


def side_face_bars(b: float, D: float, cover: float, stirrup_dia: float,
                   over: float = SIDE_FACE_DEPTH) -> dict[str, Any] | None:
    if D <= over:
        return None
    required = SIDE_FACE_RATIO * b * D
    max_gap = min(SIDE_FACE_MAX_GAP, b)
    height = D - 2 * (cover + stirrup_dia)
    n = max(math.ceil(height / max_gap) - 1, 1)
    while True:
        for dia in SIDE_FACE_DIAS:
            area = 2 * n * math.pi / 4 * dia ** 2
            if area >= required:
                return {"dia": dia, "perFace": n, "required": required, "area": area,
                        "spacing": height / (n + 1), "maxSpacing": max_gap,
                        "notation": f"{n}-{dia}\u00d8 on each side face"}
        n += 1


def add_code_limit_checks(inputs: dict[str, Any], result: dict[str, Any]) -> None:
    """Adds the checks to result["checks"] and side-face bars to
    result["sideFaceBars"]. Runs once the bars are chosen."""
    b, D, cover = inputs["b"], inputs["D"], inputs["cover"]
    fck, fy = inputs["fck"], inputs["fy"]
    stirrup_dia = inputs.get("stirrupDia") or 8
    checks = result["checks"]
    tension = result.get("tensionBars") or {}

    # Durability
    exposure = inputs.get("exposure")
    grade, grade_ref = MIN_RC_GRADE, "Cl. 6.1.2"
    if exposure:
        need, grade = EXPOSURE[exposure]
        grade_ref = "Table 5"
        label = exposure.replace("_", " ")
        note = None
        if exposure in ("severe", "very_severe") and fck >= 35:
            need -= 5
            note = "Reduced by 5 mm because the concrete is M35 or better (Table 16, note 2)."
        checks["nominalCover"] = _check(
            f"Nominal cover for {label} exposure (Cl. 26.4.2, Table 16)", "Cover", need, cover, cover >= need,
            "mm", "\u2265", note, f"Increase the cover to at least {need} mm.")
    checks["concreteGrade"] = _check(
        f"Concrete grade ({grade_ref})" if not exposure else
        f"Concrete grade for {exposure.replace('_', ' ')} exposure ({grade_ref})",
        "Concrete grade", grade, fck, fck >= grade, "N/mm\u00b2", "\u2265", None,
        f"Use M{grade} or better.")

    # Crack control
    gap = clear_gap(tension, b, cover, stirrup_dia)
    if gap is not None:
        limit = max_clear_gap(fy)
        checks["barSpacingMax"] = _check(
            "Clear gap between tension bars, crack control (Cl. 26.3.3, Table 15)", "Bar gap", limit, gap,
            gap <= limit + 1e-9, "mm", "\u2264", None, "Use more, smaller bars across the width.",
            fail="DETAILING REQUIRED")

    # Deep webs
    twisted = bool(inputs.get("tu"))
    side = side_face_bars(b, D, cover, stirrup_dia, SIDE_FACE_DEPTH_TORSION if twisted else SIDE_FACE_DEPTH)
    if side:
        result["sideFaceBars"] = side
        checks["sideFaceSteel"] = _check(
            "Side-face steel, twisted beam over 450 mm deep (Cl. 26.5.1.7(b))" if twisted else
            "Side-face steel, depth over 750 mm (Cl. 26.5.1.3)", "Side-face steel", side["required"], side["area"],
            True, "mm\u00b2", "\u2265",
            f"Provide {side['notation']}, spread over the depth, not more than {side['maxSpacing']:.0f} mm apart.")

    # Sideways stability. A slab cast with the beam (T or L) holds the
    # compression flange, except in a cantilever, where the bottom is compressed.
    span = inputs.get("span")
    support = inputs.get("supportType") or "simply_supported"
    if span and (support == "cantilever" or (inputs.get("sectionType") or "rectangular") == "rectangular"):
        d = (result.get("providedSection") or {}).get("dProvided") or result["d"]
        k1, k2 = (25, 100) if support == "cantilever" else (60, 250)
        limit = min(k1 * b, k2 * b * b / d)
        length = span * 1000 - (0 if support == "cantilever" else (inputs.get("supportWidth") or 230))
        checks["lateralStability"] = _check(
            f"Unrestrained length \u2264 min({k1}b, {k2}b\u00b2/d) (Cl. 23.3)", "Sideways stability", limit, length,
            length <= limit, "mm", "\u2264", "Assumes nothing holds the beam sideways between its supports.",
            "Hold the compression face sideways at closer points (a slab cast with the beam does this), "
            "or widen the beam.", fail="DETAILING REQUIRED")
