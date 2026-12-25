"""
validation.py
Input validation for all RC design modules.
Direct port of server/core/validation.ts
"""

from constants import (
    VALID_EXPOSURES,
    VALID_SUPPORT_TYPES,
    VALID_BEAM_SUPPORT_TYPES,
    VALID_CONCRETE_GRADES,
    VALID_STEEL_GRADES,
    VALID_FIRE_RATINGS,
    VALID_BAR_DIAMETERS,
)


class ValidationError:
    def __init__(self, field, message):
        self.field = field
        self.message = message


class ValidationResult:
    def __init__(self, is_valid, errors):
        self.is_valid = is_valid
        self.errors = errors


def validate_slab_input(input_dict):
    errors = []

    lx = input_dict["lx"]
    ly = input_dict["ly"]
    slab_depth = input_dict["slabDepth"]
    cover = input_dict["cover"]
    main_bar_dia = input_dict["mainBarDia"]
    dist_bar_dia = input_dict["distBarDia"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    live_load = input_dict["liveLoad"]
    floor_finish = input_dict["floorFinish"]
    exposure = input_dict["exposure"]
    support_type = input_dict["supportType"]
    fire_rating = input_dict["fireRating"]
    support_width = input_dict.get("supportWidth")

    if lx <= 0:
        errors.append(ValidationError("lx", "Span Lx must be positive (m)"))
    if ly <= 0:
        errors.append(ValidationError("ly", "Span Ly must be positive (m)"))
    if slab_depth <= 0:
        errors.append(ValidationError("slabDepth", "Slab depth must be positive (mm)"))

    if cover <= 0:
        errors.append(ValidationError("cover", "Cover must be positive (mm)"))
    if cover >= slab_depth:
        errors.append(ValidationError("cover", "Cover must be less than slab depth"))

    if main_bar_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "mainBarDia",
            f"Main bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))
    if dist_bar_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "distBarDia",
            f"Distribution bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))

    if fck not in VALID_CONCRETE_GRADES:
        errors.append(ValidationError(
            "fck",
            f"Concrete grade must be one of: {', '.join(map(str, VALID_CONCRETE_GRADES))} N/mm2",
        ))
    if fy not in VALID_STEEL_GRADES:
        errors.append(ValidationError(
            "fy",
            f"Steel grade must be one of: {', '.join(map(str, VALID_STEEL_GRADES))} N/mm2",
        ))

    if live_load < 0:
        errors.append(ValidationError("liveLoad", "Live load cannot be negative (kN/m2)"))
    if floor_finish < 0:
        errors.append(ValidationError("floorFinish", "Floor finish cannot be negative (kN/m2)"))

    if exposure not in VALID_EXPOSURES:
        errors.append(ValidationError(
            "exposure", f"Exposure must be one of: {', '.join(VALID_EXPOSURES)}"
        ))

    if support_type not in VALID_SUPPORT_TYPES:
        errors.append(ValidationError(
            "supportType", f"Support type must be one of: {', '.join(VALID_SUPPORT_TYPES)}"
        ))

    if fire_rating not in VALID_FIRE_RATINGS:
        errors.append(ValidationError(
            "fireRating",
            f"Fire rating must be one of: {', '.join(map(str, VALID_FIRE_RATINGS))} hours",
        ))

    if support_width is not None and support_width <= 0:
        errors.append(ValidationError("supportWidth", "Support width must be positive (mm)"))

    return ValidationResult(len(errors) == 0, errors)


def validate_beam_input(input_dict):
    errors = []

    b = input_dict["b"]
    D = input_dict["D"]
    cover = input_dict["cover"]
    main_bar_dia = input_dict["mainBarDia"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    mu = input_dict["mu"]
    d_prime = input_dict.get("dPrime")
    vu = input_dict.get("vu")
    stirrup_dia = input_dict.get("stirrupDia")
    stirrup_legs = input_dict.get("stirrupLegs")
    support_width = input_dict.get("supportWidth")
    span = input_dict.get("span")
    support_type = input_dict.get("supportType")

    if b <= 0:
        errors.append(ValidationError("b", "Width (b) must be positive (mm)"))
    if D <= 0:
        errors.append(ValidationError("D", "Overall depth (D) must be positive (mm)"))

    if cover <= 0:
        errors.append(ValidationError("cover", "Cover must be positive (mm)"))
    if cover >= D:
        errors.append(ValidationError("cover", "Cover must be less than overall depth"))

    if main_bar_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "mainBarDia",
            f"Main bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))

    if fck not in VALID_CONCRETE_GRADES:
        errors.append(ValidationError(
            "fck",
            f"Concrete grade must be one of: {', '.join(map(str, VALID_CONCRETE_GRADES))} N/mm2",
        ))
    if fy not in VALID_STEEL_GRADES:
        errors.append(ValidationError(
            "fy",
            f"Steel grade must be one of: {', '.join(map(str, VALID_STEEL_GRADES))} N/mm2",
        ))

    if mu <= 0:
        errors.append(ValidationError("mu", "Factored moment (Mu) must be positive (kNm)"))

    if d_prime is not None and d_prime >= D:
        errors.append(ValidationError(
            "dPrime", "Effective cover for compression steel must be less than overall depth"
        ))

    if input_dict.get("exposure") is not None and input_dict["exposure"] not in VALID_EXPOSURES:
        errors.append(ValidationError("exposure", f"Exposure must be one of: {', '.join(VALID_EXPOSURES)}"))

    tu = input_dict.get("tu")
    if tu is not None and tu < 0:
        errors.append(ValidationError("tu", "Factored twisting moment (Tu) cannot be negative (kNm)"))
    if tu and vu is None and not input_dict.get("loads"):
        errors.append(ValidationError("vu", "Enter the shear Vu as well: twisting and shear are designed together"))

    if vu is not None and vu < 0:
        errors.append(ValidationError("vu", "Factored shear force (Vu) cannot be negative (kN)"))

    if stirrup_dia is not None and stirrup_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "stirrupDia",
            f"Stirrup diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))

    if input_dict.get("maxBarDia") is not None and input_dict["maxBarDia"] not in (12, 16, 20, 25, 32):
        errors.append(ValidationError("maxBarDia", "The largest bar must be 12, 16, 20, 25 or 32 mm"))

    if stirrup_legs is not None and stirrup_legs not in (2, 4, 6):
        errors.append(ValidationError("stirrupLegs", "Stirrup legs must be 2, 4, or 6"))

    if support_width is not None and support_width <= 0:
        errors.append(ValidationError("supportWidth", "Support width must be positive (mm)"))

    # Span/support type are optional -- if the caller doesn't supply a span,
    # the deflection (L/d) check is simply skipped (see beam_design.py),
    # exactly like Vu being optional skips the shear check. If a span IS
    # given, it must be valid and paired with a recognised support type.
    if span is not None and span <= 0:
        errors.append(ValidationError("span", "Span (L) must be positive (m)"))
    if support_type is not None and support_type not in VALID_BEAM_SUPPORT_TYPES:
        errors.append(ValidationError(
            "supportType",
            f"Beam support type must be one of: {', '.join(VALID_BEAM_SUPPORT_TYPES)}",
        ))

    for i, p in enumerate((input_dict.get("loads") or {}).get("points") or [], start=1):
        at, dead, live = p.get("at"), p.get("dead") or 0, p.get("live") or 0
        if at is None or at <= 0 or (span and (at > span if support_type == "cantilever" else at >= span)):
            errors.append(ValidationError("points", f"Point load {i}: the distance must be more than 0 and within the span"))
        if dead < 0 or live < 0 or dead + live <= 0:
            errors.append(ValidationError("points", f"Point load {i}: enter a dead or live load above 0 kN"))

    # Flanged (T/L) beams: flange thickness Df is required, and the
    # effective flange width needs either the span (Cl. 23.1.2) or a
    # flange width given directly.
    section_type = input_dict.get("sectionType") or "rectangular"
    if section_type not in ("rectangular", "T", "L"):
        errors.append(ValidationError("sectionType", "Section type must be rectangular, T or L"))
    elif section_type != "rectangular":
        Df = input_dict.get("Df")
        bf = input_dict.get("bf")
        if not Df or Df <= 0:
            errors.append(ValidationError("Df", "Flange (slab) thickness Df is required for a T or L beam (mm)"))
        elif Df >= D:
            errors.append(ValidationError("Df", "Flange thickness Df must be less than overall depth D"))
        if bf is not None and bf <= b:
            errors.append(ValidationError("bf", "Flange width bf must be more than the web width b (mm)"))
        if not span and not bf:
            errors.append(ValidationError(
                "bf", "Give the span or the flange width bf so the effective flange width can be found"))

    return ValidationResult(len(errors) == 0, errors)


def validate_column_input(input_dict):
    errors = []

    b = input_dict["b"]
    d = input_dict["d"]
    pu = input_dict["pu"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    cover = input_dict["cover"]
    bar_dia = input_dict["barDia"]
    tie_dia = input_dict["tieDia"]

    if b <= 0:
        errors.append(ValidationError("b", "Width (b) must be positive (mm)"))
    if d <= 0:
        errors.append(ValidationError("d", "Depth (d) must be positive (mm)"))

    if pu <= 0:
        errors.append(ValidationError("pu", "Axial load (Pu) must be positive (kN)"))

    if fck not in VALID_CONCRETE_GRADES:
        errors.append(ValidationError(
            "fck",
            f"Concrete grade must be one of: {', '.join(map(str, VALID_CONCRETE_GRADES))} N/mm2",
        ))
    if fy not in VALID_STEEL_GRADES:
        errors.append(ValidationError(
            "fy",
            f"Steel grade must be one of: {', '.join(map(str, VALID_STEEL_GRADES))} N/mm2",
        ))

    if cover <= 0:
        errors.append(ValidationError("cover", "Cover must be positive (mm)"))
    if cover >= b or cover >= d:
        errors.append(ValidationError("cover", "Cover must be less than column dimensions"))

    if bar_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "barDia",
            f"Longitudinal bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))
    if tie_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "tieDia",
            f"Tie bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))

    return ValidationResult(len(errors) == 0, errors)


def validate_spiral_column_input(input_dict):
    """Validates inputs for a short circular column with helical (spiral)
    reinforcement. Keys expected in input_dict:
        diameter  (mm)  -- circular column diameter
        pu        (kN)  -- factored axial load
        fck       (N/mm²) -- concrete grade
        fy        (N/mm²) -- steel grade
        cover     (mm)  -- clear cover to spiral
        barDia    (mm)  -- longitudinal bar diameter
        spiralDia (mm)  -- spiral (helix) bar diameter
    All keys are required; 'columnType' is not validated here (the caller
    already checked it equals "spiral" before dispatching).
    """
    errors = []

    diameter = input_dict.get("diameter")
    pu = input_dict.get("pu")
    fck = input_dict.get("fck")
    fy = input_dict.get("fy")
    cover = input_dict.get("cover")
    bar_dia = input_dict.get("barDia")
    spiral_dia = input_dict.get("spiralDia")

    if diameter is None or diameter <= 0:
        errors.append(ValidationError("diameter", "Column diameter must be positive (mm)"))
    if pu is None or pu <= 0:
        errors.append(ValidationError("pu", "Axial load (Pu) must be positive (kN)"))

    if fck not in VALID_CONCRETE_GRADES:
        errors.append(ValidationError(
            "fck",
            f"Concrete grade must be one of: {', '.join(map(str, VALID_CONCRETE_GRADES))} N/mm2",
        ))
    if fy not in VALID_STEEL_GRADES:
        errors.append(ValidationError(
            "fy",
            f"Steel grade must be one of: {', '.join(map(str, VALID_STEEL_GRADES))} N/mm2",
        ))

    if cover is None or cover <= 0:
        errors.append(ValidationError("cover", "Cover must be positive (mm)"))
    elif diameter is not None and diameter > 0 and cover >= diameter / 2:
        errors.append(ValidationError("cover", "Cover must be less than column radius"))

    if bar_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "barDia",
            f"Longitudinal bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))
    if spiral_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "spiralDia",
            f"Spiral bar diameter must be one of: {', '.join(map(str, VALID_BAR_DIAMETERS))} mm",
        ))

    return ValidationResult(len(errors) == 0, errors)


def validate_long_column_inputs(input_dict):
    """Validates the extra keys required when columnBehavior == 'long'.
    Called IN ADDITION to validate_column_input or validate_spiral_column_input
    (not instead of them). Checks the long-column-specific fields:
        unsupportedLength       mm   -- clear height about the major (X) axis
        effectiveLengthFactor        -- kx (Lex = kx × Lx), 0.5 ≤ kx ≤ 2.0

    Stage B (optional, independent minor-axis restraint):
        unsupportedLengthY      mm   -- clear height about the minor (Y) axis
        effectiveLengthFactorY       -- ky (Ley = ky × Ly), 0.5 ≤ ky ≤ 2.0

    The X-axis fields remain mandatory, exactly as before Stage B. The
    Y-axis fields are entirely optional: if absent, this function raises
    no error for them at all -- column_slenderness.compute_slenderness()
    falls back to the X-axis values (Ly = Lx, ky = kx) in that case, which
    is what makes every pre-Stage-B caller continue to work unchanged. If
    a Y-axis field IS supplied, it is validated with exactly the same
    rules as its X-axis counterpart.
    """
    from column_slenderness import IS456_END_CONDITIONS
    errors = []

    l = input_dict.get("unsupportedLength")
    k = input_dict.get("effectiveLengthFactor")
    ly = input_dict.get("unsupportedLengthY")
    ky = input_dict.get("effectiveLengthFactorY")

    if l is None or l <= 0:
        errors.append(ValidationError(
            "unsupportedLength",
            "Unsupported length must be positive (mm)",
        ))

    if k is None:
        errors.append(ValidationError(
            "effectiveLengthFactor",
            "Effective length factor k is required for long columns "
            "(e.g. 0.65 for both ends fixed, 1.0 for both ends pinned, "
            "2.0 for cantilever -- see IS 456:2000 Table 28)",
        ))
    elif not (0.5 <= k <= 2.0):
        errors.append(ValidationError(
            "effectiveLengthFactor",
            f"Effective length factor k must be between 0.5 and 2.0 "
            f"(received {k}). Typical values: "
            + ", ".join(f"{v} ({n.replace('_', ' ')})"
                        for n, v in IS456_END_CONDITIONS.items()),
        ))

    # Stage B: Y-axis fields are optional -- only validated if supplied.
    # No error is raised for either being absent (that is the expected,
    # backward-compatible case).
    if ly is not None and ly <= 0:
        errors.append(ValidationError(
            "unsupportedLengthY",
            "Unsupported length (Y axis) must be positive (mm)",
        ))

    if ky is not None and not (0.5 <= ky <= 2.0):
        errors.append(ValidationError(
            "effectiveLengthFactorY",
            f"Effective length factor k (Y axis) must be between 0.5 and 2.0 "
            f"(received {ky}). Typical values: "
            + ", ".join(f"{v} ({n.replace('_', ' ')})"
                        for n, v in IS456_END_CONDITIONS.items()),
        ))

    return ValidationResult(len(errors) == 0, errors)


def validate_footing_input(input_dict):
    """Validate footing inputs.

    Preferred API (Stage 1/2, IS 456-compliant):
        serviceLoad      – unfactored service load for footing sizing (kN)
        ultimateLoad     – factored ultimate load for structural design (kN)
        selfWeightPct    – footing + soil self-weight as % of column service
                           load (default 10); only used when serviceLoad is
                           the *column* load excluding footing self-weight.
        serviceIncludes  – if True, serviceLoad already includes self-weight
                           and selfWeightPct is ignored (Mode B).

    Legacy backward-compat API:
        pu               – single load (kN); assumed to be the ultimate load.
                           Service load is estimated as pu / 1.5.
                           A warning is added to the result to surface this
                           assumption to the user via an amber advisory.

    Returns a ValidationResult with .is_valid, .errors, and .warnings.
    """
    errors   = []
    warnings = []

    # ── Load resolution (new API vs legacy) ───────────────────────────────
    has_new = "serviceLoad" in input_dict or "ultimateLoad" in input_dict
    has_old = "pu" in input_dict

    if has_new:
        service_load  = input_dict.get("serviceLoad")
        ultimate_load = input_dict.get("ultimateLoad")
        if service_load is None or service_load <= 0:
            errors.append(ValidationError(
                "serviceLoad", "Service load must be positive (kN)"))
        if ultimate_load is None or ultimate_load <= 0:
            errors.append(ValidationError(
                "ultimateLoad", "Ultimate load must be positive (kN)"))
        if service_load and ultimate_load and ultimate_load < service_load:
            errors.append(ValidationError(
                "ultimateLoad",
                "Ultimate load must be ≥ service load (factored ≥ unfactored)"))
        self_weight_pct = input_dict.get("selfWeightPct", 10)
        if not isinstance(self_weight_pct, (int, float)) or self_weight_pct < 0:
            errors.append(ValidationError(
                "selfWeightPct", "Self-weight % must be a non-negative number"))
    elif has_old:
        pu = input_dict["pu"]
        if pu <= 0:
            errors.append(ValidationError(
                "pu", "Column load (Pu) must be positive (kN)"))
        warnings.append(
            "Single load input detected. Footing area is being sized from the "
            "ultimate load (Pu), which overstates the required plan area. "
            "For IS 456-compliant design, supply serviceLoad and ultimateLoad "
            "separately. (Assumption: serviceLoad = Pu / 1.5)"
        )
    else:
        errors.append(ValidationError(
            "serviceLoad",
            "Either serviceLoad + ultimateLoad or the legacy pu field is required"))

    sbc      = input_dict["sbc"]
    fck      = input_dict["fck"]
    fy       = input_dict["fy"]
    cover    = input_dict["cover"]
    bar_dia  = input_dict["barDia"]
    column_b = input_dict["columnB"]
    column_d = input_dict["columnD"]

    if sbc <= 0:
        errors.append(ValidationError(
            "sbc", "Safe bearing capacity must be positive (N/mm2)"))
    if fck not in VALID_CONCRETE_GRADES:
        errors.append(ValidationError(
            "fck",
            f"Concrete grade must be one of: "
            f"{', '.join(map(str, VALID_CONCRETE_GRADES))} N/mm2"))
    if fy not in VALID_STEEL_GRADES:
        errors.append(ValidationError(
            "fy",
            f"Steel grade must be one of: "
            f"{', '.join(map(str, VALID_STEEL_GRADES))} N/mm2"))
    if cover <= 0:
        errors.append(ValidationError("cover", "Cover must be positive (mm)"))
    if bar_dia not in VALID_BAR_DIAMETERS:
        errors.append(ValidationError(
            "barDia",
            f"Bar diameter must be one of: "
            f"{', '.join(map(str, VALID_BAR_DIAMETERS))} mm"))
    if column_b <= 0:
        errors.append(ValidationError(
            "columnB", "Column width must be positive (mm)"))
    if column_d <= 0:
        errors.append(ValidationError(
            "columnD", "Column depth must be positive (mm)"))

    result          = ValidationResult(len(errors) == 0, errors)
    result.warnings = warnings
    return result
