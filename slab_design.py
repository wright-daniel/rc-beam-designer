"""
slab_design.py
Slab Design Module per IS 456:2000
Handles one-way and two-way slab design with all code checks.
Direct port of server/core/slabDesign.ts
"""

import math

from database import (
    interpolate_tau_c,
    get_cover,
    get_fire_cover,
    get_xu_max_ratio,
    get_development_length,
    get_slab_coefficients,
)
from validation import validate_slab_input
from schema import standardize_result

CONCRETE_UNIT_WEIGHT = 25  # kN/m^3
STEEL_UNIT_WEIGHT = 78.5  # kN/m^3

# Standard, commonly-detailed spacing increments (mm) for slab reinforcement.
# Rounding spacing to one of these values (rather than an arbitrary 10mm
# rounding of whatever the formula produces) gives a result a site engineer
# would actually mark out and bar-bend to, instead of e.g. "183mm c/c".
STANDARD_SPACINGS = [75, 100, 125, 150, 175, 200, 225, 250, 275, 300, 325, 350, 400, 450]


_STRENGTH_CHECK_KEYS = {"depthAdequacy", "cover", "shear", "minimumSteel", "maximumSteel"}
_SERVICEABILITY_CHECK_KEYS = {"deflection"}
_SPACING_CHECK_KEYS = {"mainSteelMaxSpacing", "distSteelMaxSpacing"}
_DEV_LENGTH_CHECK_KEYS = {"developmentLength", "developmentLengthSecondary"}


def _build_slab_verdict_breakdown(checks):
    """S1 (Slab 2.0): per-category SAFE/DETAILING REQUIRED/UNSAFE summary,
    same architecture as beam_design._build_verdict_breakdown -- pure
    aggregation over check statuses already computed in
    _run_slab_checks, no new engineering judgement. Categories follow the
    spec's 4-bucket grouping (Strength/Serviceability/Spacing/Development
    Length) rather than Beam's Flexural/Shear split, since slab checks
    don't separate flexure and shear into their own categories the way
    Beam's do.

    A category only appears if at least one check in it actually ran --
    none of the slab checks are currently optional, so in practice all
    four categories always appear, but the guard is kept for parity with
    Beam and in case a future optional slab check is added.
    """
    categories = [
        ("Strength", _STRENGTH_CHECK_KEYS),
        ("Serviceability", _SERVICEABILITY_CHECK_KEYS),
        ("Spacing", _SPACING_CHECK_KEYS),
        ("Development Length", _DEV_LENGTH_CHECK_KEYS),
    ]
    breakdown = []
    for label, keys in categories:
        relevant = [checks[k] for k in keys if k in checks]
        if not relevant:
            continue
        statuses = {c["status"] for c in relevant}
        if "UNSAFE" in statuses:
            breakdown.append({"label": label, "status": "UNSAFE"})
        elif "DETAILING REQUIRED" in statuses:
            breakdown.append({"label": label, "status": "DETAILING REQUIRED"})
        else:
            breakdown.append({"label": label, "status": "SAFE"})
    return breakdown


def _compute_slab_verdict(checks):
    """S1 (Slab 2.0): single overall SAFE/DETAILING REQUIRED/UNSAFE verdict
    + one-sentence reason, mirroring beam_design._compute_verdict.
    UNSAFE (genuine structural/serviceability failure) outranks DETAILING
    REQUIRED (the simplified development-length check couldn't confirm Ld
    -- not a structural failure, see the note already attached to those
    checks) outranks SAFE.
    """
    unsafe_areas = set()
    detailing_areas = set()

    for key, check in checks.items():
        status = check.get("status")
        if status == "UNSAFE":
            if key in _SERVICEABILITY_CHECK_KEYS:
                unsafe_areas.add("deflection")
            elif key in _SPACING_CHECK_KEYS:
                unsafe_areas.add("spacing")
            else:
                unsafe_areas.add("strength")
        elif status == "DETAILING REQUIRED":
            detailing_areas.add("development length")

    if unsafe_areas:
        labels = {"strength": "strength", "spacing": "spacing", "deflection": "deflection"}
        ordered = [labels[a] for a in ("strength", "spacing", "deflection") if a in unsafe_areas]
        if len(ordered) == 1 and ordered[0] == "deflection":
            reason = "Slab fails the deflection (serviceability) limit."
        elif len(ordered) <= 2:
            reason = f"Slab fails {' and '.join(ordered)} requirements."
        else:
            reason = f"Slab fails {', '.join(ordered[:-1])}, and {ordered[-1]} requirements."
        return "UNSAFE", reason

    if detailing_areas:
        return "DETAILING REQUIRED", "Development length / anchorage requires detailing review."

    return "SAFE", "All strength and serviceability checks satisfied."


def _optimal_spacing(area_bar, ast_req, max_spacing):
    """Pick the largest standard/practical spacing that still provides at
    least ast_req and does not exceed the code-permitted max_spacing.
    Falls back to a 5mm-rounded value if no standard spacing fits (e.g. for
    unusually small bars or unusually high steel demand)."""
    raw_spacing = (area_bar * 1000) / ast_req  # spacing that exactly meets ast_req
    limit = min(raw_spacing, max_spacing)

    candidates = [s for s in STANDARD_SPACINGS if s <= limit]
    if candidates:
        return max(candidates)

    return max(math.floor(limit / 5) * 5, 50)


def design_slab(input_dict):
    """input_dict keys: lx, ly, slabDepth, cover, mainBarDia, distBarDia, fck, fy,
    liveLoad, floorFinish, exposure, supportType, fireRating, supportWidth (optional)"""
    validation = validate_slab_input(input_dict)
    if not validation.is_valid:
        messages = ", ".join(e.message for e in validation.errors)
        raise ValueError(f"Validation failed: {messages}")

    ratio = input_dict["ly"] / input_dict["lx"]

    if ratio >= 2.0:
        return _design_one_way_slab(input_dict)
    else:
        return _design_two_way_slab(input_dict)


def _design_one_way_slab(input_dict):
    lx = input_dict["lx"]
    slab_depth = input_dict["slabDepth"]
    cover = input_dict["cover"]
    main_bar_dia = input_dict["mainBarDia"]
    dist_bar_dia = input_dict["distBarDia"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    live_load = input_dict["liveLoad"]
    floor_finish = input_dict["floorFinish"]
    support_type = input_dict["supportType"]
    support_width = input_dict.get("supportWidth") or 230

    # Step 1: Effective Depth
    d = slab_depth - cover - main_bar_dia / 2

    # Step 2: Effective Span
    clear_span = lx
    cc_span = clear_span + support_width / 1000
    eff_span_d = clear_span + d / 1000
    effective_span = min(eff_span_d, cc_span)

    # Step 3: Load Calculation
    self_weight = (slab_depth / 1000) * CONCRETE_UNIT_WEIGHT
    service_load = self_weight + floor_finish + live_load
    factored_load = 1.5 * service_load

    # Step 4: Moment and Shear
    mu = 0
    vu = 0

    if support_type == "simply_supported":
        mu = (factored_load * effective_span**2) / 8
        vu = (factored_load * effective_span) / 2
    elif support_type == "continuous":
        mu = (factored_load * effective_span**2) / 12
        vu = (factored_load * effective_span) / 2
    elif support_type == "cantilever":
        mu = (factored_load * effective_span**2) / 2
        vu = factored_load * effective_span

    # Step 5: Required Depth Check
    xu_max_ratio = get_xu_max_ratio(fy)
    d_req = math.sqrt(
        (mu * 10**6) / (0.36 * xu_max_ratio * (1 - 0.42 * xu_max_ratio) * fck * 1000)
    )

    # Step 6: Steel Design
    ast = (
        (0.5 * fck / fy)
        * (1 - math.sqrt(1 - (4.6 * mu * 10**6) / (fck * 1000 * d**2)))
        * 1000
        * d
    )

    min_pt = 0.12 if fy >= 415 else 0.15
    ast_min = (min_pt / 100) * 1000 * slab_depth
    ast_req = max(ast, ast_min)

    # Step 7: Main Reinforcement Spacing
    area_bar = (math.pi / 4) * main_bar_dia**2
    max_spacing = min(3 * d, 300)  # IS 456:2000 Cl. 26.3.3(a)
    spacing_adopted = _optimal_spacing(area_bar, ast_req, max_spacing)
    ast_provided = (area_bar * 1000) / spacing_adopted

    # Step 8: Distribution Reinforcement
    dist_ast = ast_min
    dist_area_bar = (math.pi / 4) * dist_bar_dia**2
    max_dist_spacing = min(5 * d, 300)  # IS 456:2000 Cl. 26.3.3(b), Amendment 3
    dist_spacing_adopted = _optimal_spacing(dist_area_bar, dist_ast, max_dist_spacing)
    dist_ast_provided = (dist_area_bar * 1000) / dist_spacing_adopted

    # Step 9: Run all checks
    result = {
        "isOneWay": True,
        "effectiveDepth": d,
        "effectiveSpan": effective_span,
        "requiredDepth": d_req,
        "serviceLoad": service_load,
        "factoredLoad": factored_load,
        "maxMoment": mu,
        "maxShear": vu,
        "astRequired": ast_req,
        "astMin": ast_min,
        "mainSpacing": (area_bar * 1000) / ast_req,
        "mainSpacingAdopted": spacing_adopted,
        "mainMaxSpacing": max_spacing,
        "mainBarDia": main_bar_dia,
        "astProvided": ast_provided,
        "distAst": dist_ast,
        "distSpacing": (dist_area_bar * 1000) / dist_ast,
        "distSpacingAdopted": dist_spacing_adopted,
        "distMaxSpacing": max_dist_spacing,
        "distBarDia": dist_bar_dia,
        "distAstProvided": dist_ast_provided,
        "checks": {},
        "verdict": "PASS",
    }

    return _run_slab_checks(input_dict, result)


def _design_two_way_slab(input_dict):
    lx = input_dict["lx"]
    ly = input_dict["ly"]
    slab_depth = input_dict["slabDepth"]
    cover = input_dict["cover"]
    main_bar_dia = input_dict["mainBarDia"]
    # Y-direction ("distribution"/secondary) bars in a two-way slab are real
    # load-carrying main steel, not nominal distribution steel -- but the UI
    # field for this is still labelled distBarDia, and the user is entitled
    # to choose a different diameter for it. Previously this was ignored and
    # main_bar_dia was reused for the Y-direction everywhere, silently
    # overriding the user's selection.
    dist_bar_dia = input_dict["distBarDia"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    live_load = input_dict["liveLoad"]
    floor_finish = input_dict["floorFinish"]
    support_type = input_dict["supportType"]
    support_width = input_dict.get("supportWidth") or 230

    # Step 1: Effective Depths
    # The X-direction (shorter span) steel layer sits below the Y-direction
    # layer in standard detailing, so its effective depth uses only its own
    # half-bar-diameter. The Y-direction layer sits on top of the X-direction
    # layer, so its effective depth must subtract the full X-direction bar
    # diameter (the layer it rests on) plus half its own diameter.
    d = slab_depth - cover - main_bar_dia / 2
    d_y = slab_depth - cover - main_bar_dia - dist_bar_dia / 2

    # Step 2: Effective Spans
    lx_eff = min(lx + d / 1000, lx + support_width / 1000)
    ly_eff = min(ly + d / 1000, ly + support_width / 1000)

    # Step 3: Load Calculation
    self_weight = (slab_depth / 1000) * CONCRETE_UNIT_WEIGHT
    service_load = self_weight + floor_finish + live_load
    factored_load = 1.5 * service_load

    # Step 4: Moment Coefficients (IS 456:2000 Annex D, Table 26)
    lam = ly / lx
    coeffs = get_slab_coefficients(support_type, lam)
    moment_coeff_reference = {
        "source": "IS 456:2000 Annex D, Table 26 (moment coefficients for "
                   "rectangular panels with provision for torsion at corners)",
        "supportType": support_type,
        "lyLxRatio": lam,
        "axNeg": coeffs.axNeg,
        "axPos": coeffs.axPos,
        "ayNeg": coeffs.ayNeg,
        "ayPos": coeffs.ayPos,
    }

    # Step 5: Moments
    mx_neg = coeffs.axNeg * factored_load * lx_eff**2
    mx_pos = coeffs.axPos * factored_load * lx_eff**2
    my_neg = coeffs.ayNeg * factored_load * lx_eff**2
    my_pos = coeffs.ayPos * factored_load * lx_eff**2

    mx = max(mx_neg, mx_pos)
    my = max(my_neg, my_pos)

    # Step 6: Required Depth
    xu_max_ratio = get_xu_max_ratio(fy)
    d_req = math.sqrt(
        (mx * 10**6) / (0.36 * xu_max_ratio * (1 - 0.42 * xu_max_ratio) * fck * 1000)
    )

    # Step 7: Steel Design
    def calc_ast(m, depth):
        if m <= 0:
            return 0
        return (
            (0.5 * fck / fy)
            * (1 - math.sqrt(1 - (4.6 * m * 10**6) / (fck * 1000 * depth**2)))
            * 1000
            * depth
        )

    ast_x_req = calc_ast(mx, d)
    ast_y_req = calc_ast(my, d_y)

    min_pt = 0.12 if fy >= 415 else 0.15
    ast_min = (min_pt / 100) * 1000 * slab_depth

    ast_x = max(ast_x_req, ast_min)
    ast_y = max(ast_y_req, ast_min)

    # Step 8: Spacing
    area_bar = (math.pi / 4) * main_bar_dia**2
    dist_area_bar = (math.pi / 4) * dist_bar_dia**2
    max_s = min(3 * d, 300)  # IS 456:2000 Cl. 26.3.3(a) -- X-direction
    max_s_y = min(3 * d_y, 300)  # Cl. 26.3.3(a) -- Y-direction, own effective depth

    sx_adopt = _optimal_spacing(area_bar, ast_x, max_s)
    sy_adopt = _optimal_spacing(dist_area_bar, ast_y, max_s_y)

    result = {
        "isOneWay": False,
        "effectiveDepth": d,
        "effectiveDepthY": d_y,
        "effectiveSpan": lx_eff,
        "requiredDepth": d_req,
        "serviceLoad": service_load,
        "factoredLoad": factored_load,
        "maxMoment": mx,
        "maxShear": factored_load * lx_eff / 2,
        "astRequired": ast_x,
        "astMin": ast_min,
        "mainSpacing": (area_bar * 1000) / ast_x,
        "mainSpacingAdopted": sx_adopt,
        "mainMaxSpacing": max_s,
        "mainBarDia": main_bar_dia,
        "astProvided": (area_bar * 1000) / sx_adopt,
        "distAst": ast_y,
        "distSpacing": (dist_area_bar * 1000) / ast_y,
        "distSpacingAdopted": sy_adopt,
        "distMaxSpacing": max_s_y,
        "distBarDia": dist_bar_dia,
        "distAstProvided": (dist_area_bar * 1000) / sy_adopt,
        "momentCoefficients": moment_coeff_reference,
        "checks": {},
        "verdict": "PASS",
    }

    return _run_slab_checks(input_dict, result)


def _run_slab_checks(input_dict, result):
    exposure = input_dict["exposure"]
    fire_rating = input_dict["fireRating"]
    cover = input_dict["cover"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    slab_depth = input_dict["slabDepth"]
    support_type = input_dict["supportType"]
    main_bar_dia = input_dict["mainBarDia"]
    support_width = input_dict.get("supportWidth") or 230

    checks = {}

    # 1. Depth Adequacy Check
    checks["depthAdequacy"] = {
        "name": "Depth Adequacy",
        "shortName": "Depth Adequacy",
        "required": result["requiredDepth"],
        "provided": result["effectiveDepth"],
        "status": "SAFE" if result["effectiveDepth"] >= result["requiredDepth"] else "UNSAFE",
    }

    # 2. Cover Check
    durability_req = get_cover(exposure)
    fire_req = get_fire_cover(fire_rating)
    total_req = max(durability_req, fire_req)

    checks["cover"] = {
        "name": "Cover",
        "shortName": "Cover",
        "required": total_req,
        "provided": cover,
        "status": "SAFE" if cover >= total_req else "UNSAFE",
    }

    # 3. Shear Check
    pt = (result["astProvided"] / (1000 * result["effectiveDepth"])) * 100
    tau_c = interpolate_tau_c(fck, pt)

    if slab_depth <= 150:
        k = 1.3
    elif slab_depth >= 300:
        k = 1.0
    else:
        k = 1.3 - ((slab_depth - 150) * 0.3) / 150

    tau_v = (result["maxShear"] * 1000) / (1000 * result["effectiveDepth"])

    checks["shear"] = {
        "name": "Shear",
        "shortName": "Shear",
        "required": k * tau_c,
        "provided": tau_v,
        "status": "SAFE" if tau_v <= k * tau_c else "UNSAFE",
    }

    # 4. Deflection Check
    allowable_ld = 35
    if result["isOneWay"]:
        fs = 0.58 * fy * (result["astRequired"] / result["astProvided"])
        kt = 1 / max(0.225 + 0.00322 * fs + 0.625 * math.log10(pt), 0.5) if pt > 0 else 2.0
        allowable_ld = (20 if support_type == "simply_supported" else 26) * kt
    else:
        allowable_ld = 35 if support_type == "simply_supported" else 40

    actual_ld = (result["effectiveSpan"] * 1000) / result["effectiveDepth"]

    deflection_check = {
        "name": "Deflection (L/d)",
        "shortName": "Deflection",
        "required": allowable_ld,
        "provided": actual_ld,
        "status": "SAFE" if actual_ld <= allowable_ld else "UNSAFE",
    }

    # Deflection recommendation engine: rather than just reporting FAIL,
    # work out the minimum slab depth that would satisfy the L/d limit and
    # suggest it directly. d_required = effective_span*1000 / allowable_ld
    # (note: this uses the allowable_ld computed at the *current* depth as
    # an approximation -- for one-way slabs allowable_ld itself depends
    # weakly on pt/fs, which would shift slightly at a different depth, so
    # treat the suggested depth as a good starting point to re-check rather
    # than an exact final answer).
    if actual_ld > allowable_ld:
        d_required = (result["effectiveSpan"] * 1000) / allowable_ld
        new_slab_depth = d_required + cover + main_bar_dia / 2
        new_slab_depth = math.ceil(new_slab_depth / 5) * 5  # round up to a practical 5mm increment
        deflection_check["recommendation"] = (
            f"Recommended starting depth (recheck after redesign): "
            f"increase slab depth from {slab_depth:.0f} mm to {new_slab_depth:.0f} mm "
            "to satisfy the deflection (L/d) limit. "
            "(Note: for one-way slabs the allowable L/d depends on pt and fs at the final "
            "depth -- rerun the check once the depth is updated.)"
        )
        deflection_check["recommendedSlabDepth"] = new_slab_depth

    checks["deflection"] = deflection_check

    # 5. Development Length Check (IS 456:2000 Cl. 26.2.1 / Cl. 26.2.3.3)
    # NOTE: previously this used available_ld = support_width/2 - cover, i.e.
    # only the straight length from mid-support to the inner face of cover.
    # For a typical 230mm wall support that gives ~90mm, which is far below
    # the ~600-650mm Ld typically required for slab bars -- this would flag
    # nearly every slab as failing development length, even though in
    # practice a standard 90-degree bend (hook) at the bar end is what
    # actually satisfies Ld at simple supports.
    #
    # Corrected available anchorage = straight length available within the
    # support + anchorage value of a standard 90-degree bend (taken as 8 x
    # bar diameter per IS 456 Cl. 26.2.2.1, Table for anchorage value of
    # bends). This matches normal detailing practice: if the straight length
    # alone is insufficient, a bend/hook is provided and its anchorage value
    # is added to what's available.
    #
    # The "provided" figure used to be a black box -- a single number with
    # no visible derivation. A breakdown of its components is now included
    # so each contribution (support geometry, cover, bend anchorage) can be
    # verified directly against the formula.
    ld = get_development_length(fck, fy, main_bar_dia)
    straight_length = support_width - cover
    bend_anchorage_value = 8 * main_bar_dia
    available_ld = straight_length + bend_anchorage_value

    dev_check = {
        # Renamed per review feedback: this is a simplified check (straight
        # length + standard 90-degree bend anchorage) and does not capture
        # every IS 456 anchorage provision (continuation into adjacent spans,
        # support-condition-specific rules, etc). Labelling it plainly avoids
        # implying full IS detailing compliance.
        #
        # When the simplified check cannot confirm Ld is met we report
        # "DETAILING REQUIRED" rather than "UNSAFE" -- the slab is NOT
        # structurally unsafe; it simply means the engineer must verify
        # anchorage through alternate IS 456 provisions (hooks, bends,
        # continuation bars, etc) that this tool does not evaluate.
        # The overall verdict therefore does NOT count this as a FAIL.
        "name": "Development Length (Simplified Check) - Main Steel",
        "shortName": "Dev Length (Main)",
        "required": ld,
        "provided": available_ld,
        "status": "SAFE" if available_ld >= ld else "DETAILING REQUIRED",
        "breakdown": {
            "supportWidth": support_width,
            "cover": cover,
            "straightLength": straight_length,  # = supportWidth - cover
            "barDia": main_bar_dia,
            "bendAnchorageValue": bend_anchorage_value,  # = 8 * barDia (90-degree bend, Cl. 26.2.2.1)
            "totalAvailable": available_ld,  # = straightLength + bendAnchorageValue
        },
        "note": "Engineering detailing review required if Ld is not achieved by this simplified check.",
    }
    if straight_length < ld:
        dev_check["message"] = (
            f"Straight length alone ({straight_length:.0f} mm) is insufficient; "
            f"a 90-degree bend/hook (anchorage value {bend_anchorage_value:.0f} mm) "
            "is assumed to make up the balance. Detail accordingly."
        )
    checks["developmentLength"] = dev_check

    # 5b. Development Length Check - Distribution / Secondary Steel
    # The previous version only ever checked the main-steel bar diameter,
    # even though the distribution bar (one-way slabs) or Y-direction bar
    # (two-way slabs) can be a different diameter with its own Ld demand.
    dist_bar_dia = result.get("distBarDia", main_bar_dia)
    ld_dist = get_development_length(fck, fy, dist_bar_dia)
    bend_anchorage_value_dist = 8 * dist_bar_dia
    available_ld_dist = straight_length + bend_anchorage_value_dist

    dist_dev_check = {
        "name": "Development Length (Simplified Check) - Secondary/Distribution Steel",
        "shortName": "Dev Length (Secondary)",
        "required": ld_dist,
        "provided": available_ld_dist,
        "status": "SAFE" if available_ld_dist >= ld_dist else "DETAILING REQUIRED",
        "breakdown": {
            "supportWidth": support_width,
            "cover": cover,
            "straightLength": straight_length,
            "barDia": dist_bar_dia,
            "bendAnchorageValue": bend_anchorage_value_dist,
            "totalAvailable": available_ld_dist,
        },
        "note": "Engineering detailing review required if Ld is not achieved by this simplified check.",
    }
    if straight_length < ld_dist:
        dist_dev_check["message"] = (
            f"Straight length alone ({straight_length:.0f} mm) is insufficient; "
            f"a 90-degree bend/hook (anchorage value {bend_anchorage_value_dist:.0f} mm) "
            "is assumed to make up the balance. Detail accordingly."
        )
    checks["developmentLengthSecondary"] = dist_dev_check

    # 6. Minimum Steel Check
    checks["minimumSteel"] = {
        "name": "Minimum Steel",
        "shortName": "Minimum Steel",
        "required": result["astMin"],
        "provided": result["astProvided"],
        "status": "SAFE" if result["astProvided"] >= result["astMin"] else "UNSAFE",
    }

    # 7. Maximum Steel Check
    ast_max = (4 / 100) * 1000 * slab_depth

    checks["maximumSteel"] = {
        "name": "Maximum Steel",
        "shortName": "Maximum Steel",
        "required": ast_max,
        "provided": result["astProvided"],
        "status": "SAFE" if result["astProvided"] <= ast_max else "UNSAFE",
    }

    # 8. Maximum Spacing Checks (IS 456:2000 Cl. 26.3.3)
    # These were previously enforced silently (spacing was capped inside the
    # spacing calculation) but never reported as their own pass/fail check,
    # so a user couldn't see whether the limit was actually governing.
    checks["mainSteelMaxSpacing"] = {
        "name": "Main Steel Max Spacing (Cl. 26.3.3(a): lesser of 3d or 300mm)",
        "shortName": "Main Steel Spacing",
        "required": result["mainMaxSpacing"],
        "provided": result["mainSpacingAdopted"],
        "status": "SAFE" if result["mainSpacingAdopted"] <= result["mainMaxSpacing"] else "UNSAFE",
    }

    dist_label = "Distribution" if result["isOneWay"] else "Secondary (Y-direction)"
    dist_short_label = "Distribution" if result["isOneWay"] else "Secondary"
    dist_clause = "Cl. 26.3.3(b): lesser of 5d or 300mm" if result["isOneWay"] else "Cl. 26.3.3(a): lesser of 3d or 300mm"
    checks["distSteelMaxSpacing"] = {
        "name": f"{dist_label} Steel Max Spacing ({dist_clause})",
        "shortName": f"{dist_short_label} Spacing",
        "required": result["distMaxSpacing"],
        "provided": result["distSpacingAdopted"],
        "status": "SAFE" if result["distSpacingAdopted"] <= result["distMaxSpacing"] else "UNSAFE",
    }

    result["checks"] = checks
    # S1 (Slab 2.0): SAFE/DETAILING REQUIRED/UNSAFE verdict engine,
    # matching Beam's vocabulary and priority order (replaces the old
    # PASS/FAIL two-state verdict). "DETAILING REQUIRED" on a
    # development-length check means the simplified formula could not
    # confirm Ld is met, but the slab is not structurally unsafe --
    # standard detailing (hooks, bends, continuation) resolves it.
    result["verdict"], result["verdictReason"] = _compute_slab_verdict(checks)
    result["verdictBreakdown"] = _build_slab_verdict_breakdown(checks)

    # 9. Reinforcement Quantity Estimate (kg/m2)
    # Steel mass per unit area = (cross-sectional area per metre width, mm2/m)
    # x (steel density, 7850 kg/m3) x (1m length) / 10^6, summed for both
    # directions. This gives a quick material-estimation figure -- useful
    # for costing/BOQ purposes -- without needing the full BBS generator.
    STEEL_DENSITY_KG_M3 = 7850
    main_steel_kg_per_m2 = (result["astProvided"] / 10**6) * 1.0 * STEEL_DENSITY_KG_M3
    dist_steel_kg_per_m2 = (result["distAstProvided"] / 10**6) * 1.0 * STEEL_DENSITY_KG_M3
    result["reinforcementQuantity"] = {
        "mainSteelKgPerM2": main_steel_kg_per_m2,
        "secondarySteelKgPerM2": dist_steel_kg_per_m2,
        "totalKgPerM2": main_steel_kg_per_m2 + dist_steel_kg_per_m2,
    }

    # 10. Detailing Summary -- a single consolidated block pulling together
    # everything a site engineer / drawing would need: bar sizes, adopted
    # spacings, cover, and the development length breakdown, instead of
    # having to reassemble it from scattered check entries.
    main_notation = (
        f"{int(result['mainBarDia'])} mm @ {int(result['mainSpacingAdopted'])} c/c  "
        f"(Ast = {result['astProvided']:.1f} mm\u00b2/m)"
    )
    dist_notation = (
        f"{int(result['distBarDia'])} mm @ {int(result['distSpacingAdopted'])} c/c  "
        f"(Ast = {result['distAstProvided']:.1f} mm\u00b2/m)"
    )
    result["detailingSummary"] = {
        "slabType": "One-way" if result["isOneWay"] else "Two-way",
        "slabDepth": slab_depth,
        "effectiveDepth": result["effectiveDepth"],
        "cover": cover,
        "reinforcementQuantityKgPerM2": result["reinforcementQuantity"]["totalKgPerM2"],
        "mainSteelNotation": main_notation,
        "secondarySteelNotation": dist_notation,
        "mainSteel": {
            "barDia": result["mainBarDia"],
            "spacingAdopted": result["mainSpacingAdopted"],
            "notation": main_notation,
            "astProvided": result["astProvided"],
            "astRequired": result["astRequired"],
        },
        "secondarySteel": {
            "label": dist_label,
            "barDia": result["distBarDia"],
            "spacingAdopted": result["distSpacingAdopted"],
            "notation": dist_notation,
            "astProvided": result["distAstProvided"],
            "astRequired": result["distAst"],
        },
        "developmentLength": checks["developmentLength"]["breakdown"],
        "developmentLengthSecondary": checks["developmentLengthSecondary"]["breakdown"],
        "momentCoefficients": result.get("momentCoefficients"),  # None for one-way slabs
    }

    # Phase D: add the six common schema keys (additive -- no existing keys removed)
    standardize_result(result, "slab")

    return result
