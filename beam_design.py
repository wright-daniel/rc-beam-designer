"""
beam_design.py
Beam Design Module per IS 456:2000
Handles singly and doubly reinforced beam design.
Direct port of server/core/beamDesign.ts
"""

import math

from database import (
    get_xu_max_ratio,
    get_compression_steel_stress,
    interpolate_tau_c,
    get_tau_c_max,
    get_development_length,
    get_development_length_compression,
    get_modification_factor_compression,
)
from constants import BEAM_BASIC_SPAN_DEPTH_RATIO
from validation import validate_beam_input
from reinforcement_optimizer import select_beam_bars, select_beam_bars_with_layers
from schema import standardize_result
from ductile_beam import DUCTILE_CHECK_KEYS, apply_is13920_beam, required_bottom_area
from code_limits import (
    CODE_LIMIT_DETAILING_KEYS, DURABILITY_CHECK_KEYS, add_code_limit_checks, compression_link_limit,
    long_span_factor, max_clear_gap,
)
from crack_width import add_beam_crack_check
from torsion import TORSION_FLEXURE_KEYS, add_opposite_steel, equivalent_forces, stirrup_requirements
from flanged_beam import (
    flange_geometry, flanged_note, limiting, solve_for_moment, solve_for_force, deflection_factor,
)


def design_beam(input_dict):
    """input_dict keys: b, D, cover, mainBarDia, fck, fy, mu, dPrime (optional)

    The flexural design assumes the bars sit in one layer of the assumed
    main bar size. When the bars chosen need two or three layers (or the top
    bars sit lower than d' assumed), the steel centroid moves and the
    section can fall short of Mu or become over-reinforced. The design is
    then repeated at the effective depths the bars actually give, up to
    three times, and the better result kept.
    """
    result = _design_beam_once(input_dict)
    best, current, current_in = result, result, input_dict
    for _ in range(4):
        if _flexure_failures(best) == 0:
            break
        ps = current.get("providedSection")
        if not ps:
            break
        d_new = ps["dProvided"]
        dp_new = ps.get("dPrimeProvided")
        dp_old = current_in.get("_dPrimeDesign") or current_in.get("dPrime") or 40
        deeper = abs(d_new - current["d"]) > 0.5
        lower_top = dp_new is not None and abs(dp_new - dp_old) > 0.5
        if not (deeper or lower_top):
            break
        retry_in = dict(current_in)
        if deeper:
            retry_in["_dDesign"] = d_new
        if lower_top:
            retry_in["_dPrimeDesign"] = dp_new
        current, current_in = _design_beam_once(retry_in), retry_in
        if _flexure_failures(current) < _flexure_failures(best):
            current["redesign"] = {
                "reason": "Bars provided sit at a different depth than assumed; design repeated at the "
                          "actual depths.",
                "dDesign": current["d"],
                "dPrimeDesign": retry_in.get("_dPrimeDesign"),
            }
            best = current
    return best


def _flexure_failures(result):
    """Badness score for comparing a redesign with the original: failed
    flexure checks, and bars that could not be arranged at all."""
    score = sum(result["checks"].get(k, {}).get("status") == "UNSAFE" for k in ("momentCapacity", "neutralAxis"))
    for key in ("tensionBars", "compressionBars"):
        sel = result.get(key)
        if (key == "tensionBars" or result["isDoubly"]) and not (sel and sel.get("fits")):
            score += 3
    return score


def _design_beam_once(input_dict):
    validation = validate_beam_input(input_dict)
    if not validation.is_valid:
        messages = ", ".join(e.message for e in validation.errors)
        raise ValueError(f"Validation failed: {messages}")

    # Step 0: twisting (Cl. 41). The section is designed for the equivalent
    # moment Me1 in place of Mu.
    tor = equivalent_forces(input_dict)
    if tor:
        input_dict = {**input_dict, "mu": tor["me1"]}

    b = input_dict["b"]
    D = input_dict["D"]
    cover = input_dict["cover"]
    main_bar_dia = input_dict["mainBarDia"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    mu = input_dict["mu"]

    # Step 1: Effective Depth
    # IS 456 Cl. 26.4.1: nominal cover is measured to the outermost steel,
    # which in a beam is the stirrup. The main bar centroid therefore sits at
    # cover + stirrup dia + bar dia/2 from the face. (Previously the stirrup
    # was left out, overstating d by the stirrup diameter -- unsafe side.)
    stirrup_dia = input_dict.get("stirrupDia") or 8
    d = input_dict.get("_dDesign") or (D - cover - stirrup_dia - main_bar_dia / 2)

    # Step 2: xu_max and Mu_lim
    xu_max_ratio = get_xu_max_ratio(fy)
    xu_max = xu_max_ratio * d

    # Flanged (T/L) beams in sagging: the slab is the compression flange,
    # Annex G-2.2. geo is None for rectangular sections.
    geo = flange_geometry(input_dict)
    if geo:
        mu_lim = limiting(geo, fck, d, xu_max)[1] / 10**6
    else:
        mu_lim = (0.36 * fck * b * xu_max * (d - 0.42 * xu_max)) / 10**6

    # Step 3: Determine if singly or doubly reinforced
    if mu <= mu_lim:
        result = _design_singly_reinforced_beam(input_dict, d, mu_lim, xu_max)
    else:
        result = _design_doubly_reinforced_beam(input_dict, d, mu_lim, xu_max)
    if tor:
        result["torsion"] = tor
    if geo:
        result["flange"] = geo
    note = flanged_note(input_dict)
    if note:
        result["flangeNote"] = note

    # Step 4: Reinforcement Detailing / Auto Bar Selection (Phase B gap from
    # the beam-design audit). Flexural design alone produces a required
    # steel AREA (e.g. "Ast = 504.9 mm^2") which nobody actually constructs;
    # this converts that into a real, practical bar combination (e.g.
    # "2Y20") using the existing reinforcement_optimizer engine, and adds
    # "provided >= required" checks for both tension and (if applicable)
    # compression steel.
    result = _design_detailing(input_dict, result)
    if tor:
        add_opposite_steel(input_dict, result, xu_max_ratio)

    # Step 4b: Re-verify flexure with the bars actually provided, at the
    # effective depth they actually sit at (single or multi-layer). This
    # replaces the old "always SAFE" neutral-axis placeholder and the
    # multi-layer "review manually" flag with real checks: actual xu vs
    # xu,max (Cl. 38.1) and moment of resistance Mu,R >= Mu.
    result = _verify_provided_section(input_dict, result)

    # Step 4c: code limits outside the strength equations (cover, bar gaps,
    # side-face bars, sideways stability).
    add_code_limit_checks(input_dict, result)
    result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])

    # Step 5: Shear Design (Priority 1 gap identified in the beam-design
    # audit: flexural design alone is incomplete per IS 456 -- every beam
    # also needs a shear check / stirrup design). Only runs if the caller
    # supplied a factored shear force Vu; otherwise the beam result is
    # returned exactly as before, unchanged.
    vu = input_dict.get("vu")
    if vu:
        result = _design_shear(input_dict, result, vu)

    # Step 5b: Development Length (Phase C of the beam-design audit). Same
    # philosophy as the slab module: a simplified straight-length + standard
    # bend anchorage check against Ld. If it can't be confirmed, the status
    # is "DETAILING REQUIRED" (resolved on site by hooks/bends/anchorage/
    # support extension) -- never a structural "UNSAFE"/FAIL, since the beam
    # itself is not unsafe, only its anchorage detail needs engineer review.
    result = _design_development_length(input_dict, result)

    # Step 5c: Deflection / Serviceability (Phase D of the beam-design
    # audit). IS 456 Cl. 23.2 -- span/effective-depth check with modification
    # factors for tension steel (and compression steel for doubly reinforced
    # sections). Only runs if the caller supplied a span; otherwise the beam
    # result is returned exactly as before (flexure/shear/detailing only),
    # same optional-input convention as Vu for shear. Unlike development
    # length, a deflection failure IS a genuine serviceability FAIL and does
    # affect the overall verdict (Phase D9).
    span = input_dict.get("span")
    if span:
        result = _design_deflection(input_dict, result, span)

    # Step 5d: Ductile detailing per IS 13920:2016 for beams in
    # earthquake-resisting frames (opt-in). Raises top/bottom steel to the
    # seismic minimum, designs confinement hoops at the ends and adds the
    # IS 13920 checks.
    if input_dict.get("ductile"):
        opposite = result.get("topBars")
        if opposite and opposite.get("fits"):  # keep the bars twisting needs
            input_dict = {**input_dict, "minTopSteel": max(input_dict.get("minTopSteel") or 0, opposite["totalArea"])}
        result = apply_is13920_beam(input_dict, result)
        result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])

    # Step 5e: crack width under service loads (Cl. 35.3.2, Annex F)
    add_beam_crack_check(input_dict, result, input_dict["mu"] * input_dict.get("_everydayShare", 1.0))
    result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])

    # Step 6: Consolidated Detailing Summary -- pulls bar notations, shear
    # notation (if computed), and section geometry into a single block, the
    # same pattern used for slabs.
    result = _build_detailing_summary(input_dict, result)

    # Step 7 (Sprint 2A): Utilization metrics. Pure derived ratios from
    # demand/capacity values already computed above -- no new engineering
    # calculations, just dividing one existing number by another so the
    # summary card can answer "how much of the section am I using?"
    # Moment utilization is always computable (mu and muLim always exist).
    # Shear utilization is only meaningful if shear was actually run (Vu
    # supplied); it reports the stress ratio tau_v / tau_c,max, which is
    # exactly what shearSectionAdequacy already compares -- there is no
    # separate "shear capacity in kN" computed anywhere in this module, so
    # utilization is expressed the same way the underlying check is, not
    # as an invented force-based capacity.
    mu = input_dict["mu"]
    result["momentUtilization"] = {
        "demand": mu,
        "capacity": result["muLim"],
        "ratio": (mu / result["muLim"]) if result["muLim"] else None,
    }
    shear = result.get("shear")
    if shear and shear.get("tauCMax"):
        result["shearUtilization"] = {
            "demand": shear["tauV"],
            "capacity": shear["tauCMax"],
            "ratio": shear["tauV"] / shear["tauCMax"],
        }
    else:
        result["shearUtilization"] = None

    # Step 8 (Sprint 2B item 1): per-category verdict breakdown, computed
    # once at the end against the final, complete checks dict (every
    # pipeline stage above may add checks and re-run _compute_verdict on
    # its own subset; this reads the fully-assembled result instead of
    # duplicating that per-stage logic).
    result["verdictBreakdown"] = _build_verdict_breakdown(result["checks"])

    # Phase D: add the six common schema keys (additive -- no existing keys removed)
    standardize_result(result, "beam")

    return result


def _design_singly_reinforced_beam(input_dict, d, mu_lim, xu_max):
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    mu = input_dict["mu"]
    b = input_dict["b"]

    geo = flange_geometry(input_dict)
    if geo:
        _, force = solve_for_moment(geo, fck, d, xu_max, mu * 10**6)
        ast = force / (0.87 * fy)
    else:
        ast = (
            (0.5 * fck / fy)
            * (1 - math.sqrt(1 - (4.6 * mu * 10**6) / (fck * b * d**2)))
            * b
            * d
        )

    result = {
        "isDoubly": False,
        "d": d,
        "muLim": mu_lim,
        "xuMax": xu_max,
        "ast1": ast,
        "ast2": 0,
        "astTotal": ast,
        "asc": 0,
        "esc": 0,
        "fcc": 0,
        "fsc": 0,
        "checks": {},
        "verdict": "SAFE",
    }

    return _run_beam_checks(input_dict, result)


def _design_doubly_reinforced_beam(input_dict, d, mu_lim, xu_max):
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    mu = input_dict["mu"]

    # M1 = Mu_lim, M2 = Mu - Mu_lim
    m1 = mu_lim
    m2 = mu - mu_lim

    # Ast1 for balanced section
    geo = flange_geometry(input_dict)
    if geo:
        ast1 = limiting(geo, fck, d, xu_max)[0] / (0.87 * fy)
    else:
        ast1 = (m1 * 10**6) / (0.87 * fy * (d - 0.42 * xu_max))

    # Calculate strain in compression steel
    d_prime = input_dict.get("_dPrimeDesign") or input_dict.get("dPrime") or 40
    esc = (0.0035 * (xu_max - d_prime)) / xu_max

    # Calculate stress in concrete at compression steel level
    fcc = _calculate_fcc(fck, esc)

    # Calculate stress in compression steel
    fsc = get_compression_steel_stress(fy, d_prime / d)

    # Compression Steel Asc
    asc = (m2 * 10**6) / ((fsc - fcc) * (d - d_prime))

    # Ast2 additional tension steel
    ast2 = (asc * (fsc - fcc)) / (0.87 * fy)

    result = {
        "isDoubly": True,
        "d": d,
        "muLim": mu_lim,
        "xuMax": xu_max,
        "ast1": ast1,
        "ast2": ast2,
        "astTotal": ast1 + ast2,
        "asc": asc,
        "esc": esc,
        "fcc": fcc,
        "fsc": fsc,
        "checks": {},
        "verdict": "SAFE",
    }

    return _run_beam_checks(input_dict, result)


def _calculate_fcc(fck, esc):
    if esc < 0.002:
        return 0.447 * fck * (2 * (esc / 0.002) - (esc / 0.002) ** 2)
    elif esc <= 0.0035:
        return 0.447 * fck
    else:
        return 0.447 * fck


_SHEAR_CHECK_KEYS = {"shearSectionAdequacy", "shearReinforcementSpacing", "shearMaxSpacing", "compressionLinks",
                     "torsionStirrups"}
_SERVICEABILITY_CHECK_KEYS = {"deflection"}
_DEV_LENGTH_CHECK_KEYS = {"developmentLengthTension", "developmentLengthCompression"}


_FLEXURAL_CHECK_KEYS = {
    "neutralAxis", "momentCapacity", "minimumSteel", "maximumSteel", "compressionSteel",
    "providedTensionSteel", "providedCompressionSteel",
} | TORSION_FLEXURE_KEYS
_DETAILING_CHECK_KEYS = {"effectiveDepthTension", "effectiveDepthCompression"} | CODE_LIMIT_DETAILING_KEYS


def _build_verdict_breakdown(checks):
    """Sprint 2B item 1: a per-category SAFE/DETAILING REQUIRED/UNSAFE summary so the
    verdict reads as "what's actually fine vs what needs a look" instead
    of one combined verdict + one sentence. Pure aggregation, same
    category key-sets _compute_verdict already uses for its reason text
    (plus Detailing for the effective-depth-review checks, which aren't
    part of that reason text today) -- no new engineering judgement, just
    a finer-grained read of statuses already computed elsewhere.

    Each category only appears if at least one check in that category
    actually ran (e.g. Shear is omitted entirely if no Vu was supplied,
    Serviceability if no span was supplied) -- a category that never ran
    is not the same as a category that passed, and showing "SAFE" for a
    check that was never evaluated would be a fabricated claim.
    """
    categories = [
        ("Flexural Capacity", _FLEXURAL_CHECK_KEYS),
        ("Shear Capacity", _SHEAR_CHECK_KEYS),
        ("Serviceability", _SERVICEABILITY_CHECK_KEYS),
        ("Development Length", _DEV_LENGTH_CHECK_KEYS),
        ("Detailing", _DETAILING_CHECK_KEYS),
        ("Durability", DURABILITY_CHECK_KEYS),
        ("Ductile Detailing (IS 13920)", DUCTILE_CHECK_KEYS),
    ]
    breakdown = []
    for label, keys in categories:
        relevant = [checks[k] for k in keys if k in checks]
        if not relevant:
            continue  # category never ran for this beam -- omit, don't fabricate
        statuses = {c["status"] for c in relevant}
        if "UNSAFE" in statuses:
            breakdown.append({"label": label, "status": "UNSAFE"})
        elif "DETAILING REQUIRED" in statuses:
            breakdown.append({"label": label, "status": "DETAILING REQUIRED"})
        elif "NOT EVALUATED" in statuses and statuses == {"NOT EVALUATED"}:
            breakdown.append({"label": label, "status": "NOT EVALUATED"})
        else:
            breakdown.append({"label": label, "status": "SAFE"})
    return breakdown


def _compute_verdict(checks):
    """Derive a single overall verdict + one-sentence reason from the
    per-check statuses already computed elsewhere in this module.

    This is pure aggregation over existing check results -- it introduces
    no new engineering calculations, just a clearer summary of pass/fail
    information that already exists on each check dict.

    Priority: UNSAFE (genuine structural/serviceability failure) outranks
    DETAILING REQUIRED (anchorage/constructability needs engineer review,
    never treated as a hard UNSAFE elsewhere in this module) outranks SAFE.
    """
    unsafe_areas = set()
    detailing_areas = set()

    for key, check in checks.items():
        status = check.get("status")
        if status == "UNSAFE":
            if key in _SHEAR_CHECK_KEYS:
                unsafe_areas.add("shear")
            elif key in _SERVICEABILITY_CHECK_KEYS:
                unsafe_areas.add("deflection")
            elif key in DUCTILE_CHECK_KEYS:
                unsafe_areas.add("ductile")
            elif key in DURABILITY_CHECK_KEYS:
                unsafe_areas.add("durability")
            else:
                unsafe_areas.add("flexure")
        elif status == "DETAILING REQUIRED":
            if key in _DEV_LENGTH_CHECK_KEYS:
                detailing_areas.add("development length")
            elif key == "lateralStability":
                detailing_areas.add("sideways restraint")
            elif key in _SERVICEABILITY_CHECK_KEYS:
                detailing_areas.add("deflection")
            elif key == "barSpacingMax":
                detailing_areas.add("bar spacing")
            else:
                detailing_areas.add("bar arrangement")

    if unsafe_areas:
        capacity = [a for a in ("flexure", "shear") if a in unsafe_areas]
        reasons = []
        if capacity:
            names = {"flexure": "flexural", "shear": "shear"}
            reasons.append(f"Section fails {' and '.join(names[a] for a in capacity)} capacity.")
        if "deflection" in unsafe_areas:
            reasons.append("Beam fails the deflection (serviceability) limit.")
        if "ductile" in unsafe_areas:
            reasons.append("Beam does not meet IS 13920 ductile detailing requirements.")
        if "durability" in unsafe_areas:
            reasons.append("Cover or concrete grade is below the durability minimum.")
        return "UNSAFE", " ".join(reasons)

    if detailing_areas:
        texts = {
            "bar arrangement": "Reinforcement does not fit as a single practical bar group; detailing review required.",
            "development length": "Development length / anchorage requires detailing review.",
            "bar spacing": "Tension bars are too far apart for crack control.",
            "sideways restraint": "The beam needs sideways restraint between its supports.",
            "deflection": "Deflection must be calculated for this span.",
        }
        return "DETAILING REQUIRED", " ".join(texts[a] for a in texts if a in detailing_areas)

    return "SAFE", "All strength and serviceability checks satisfied."


def _run_beam_checks(input_dict, result):
    b = input_dict["b"]
    fy = input_dict["fy"]
    checks = {}

    # 1. Neutral Axis Check (design stage, from the REQUIRED steel).
    # Singly reinforced: xu from force equilibrium 0.36 fck b xu = 0.87 fy Ast.
    # Doubly reinforced: the section is designed at the balanced depth, so
    # xu = xu_max by construction. Once bars are selected this check is
    # replaced by the provided-steel version in _verify_provided_section().
    fck = input_dict["fck"]
    geo = flange_geometry(input_dict)
    if result["isDoubly"]:
        xu = result["xuMax"]
    elif geo:
        xu = solve_for_force(geo, fck, result["d"], 0.87 * fy * result["astTotal"])[0]
    else:
        xu = (0.87 * fy * result["astTotal"]) / (0.36 * fck * b)
    result["xu"] = xu
    checks["neutralAxis"] = {
        "name": "Neutral Axis (xu \u2264 xu,max -- Cl. 38.1)",
        "shortName": "Neutral Axis",
        "required": result["xuMax"],
        "provided": xu,
        "status": "SAFE" if xu <= result["xuMax"] * (1 + 1e-9) else "UNSAFE",
    }

    # 2. Minimum Steel Check (IS 456:2000 Cl. 26.5.1.1(b))
    # Ast,min / (b*d) >= 0.85 / fy  =>  Ast,min = 0.85 * b * d / fy
    # NOTE: previous formula used (0.85/100)*b*d, i.e. treated 0.85 as a
    # percentage instead of dividing by fy. That overstated Ast,min by a
    # factor of fy/100 (e.g. ~4.15x for Fe415), producing values like
    # 1185.75 mm^2 for a 300x500 Fe415 beam instead of the correct ~286 mm^2.
    ast_min = (0.85 * b * result["d"]) / fy
    checks["minimumSteel"] = {
        "name": "Minimum Steel",
        "shortName": "Minimum Steel",
        "required": ast_min,
        "provided": result["astTotal"],
        "status": "SAFE" if result["astTotal"] >= ast_min else "UNSAFE",
    }

    # 3. Maximum Steel Check (IS 456:2000 Cl. 26.5.1.1(a))
    # Ast,max = 0.04 * b * D, using the OVERALL depth D -- not the effective
    # depth d. The previous formula used result["d"] (effective depth),
    # understating Ast,max (e.g. 5580 mm^2 instead of 6000 mm^2 for a
    # 300x500 beam with d=465mm), which could wrongly flag adequately
    # designed sections as exceeding the maximum steel limit.
    D = input_dict["D"]
    ast_max = (4 / 100) * b * D
    checks["maximumSteel"] = {
        "name": "Maximum Steel",
        "shortName": "Maximum Steel",
        "required": ast_max,
        "provided": result["astTotal"],
        "status": "SAFE" if result["astTotal"] <= ast_max else "UNSAFE",
    }

    # 4. Compression Steel Check (if doubly reinforced)
    # NOTE: previously this compared the calculated Asc against an arbitrary
    # 0.4%*b*d "minimum" that has no basis for doubly-reinforced design under
    # IS 456 (there is no such mandatory minimum compression steel clause).
    # That produced nonsensical UNSAFE results, e.g. flagging a correctly
    # calculated Asc ~180 mm^2 as unsafe against a fabricated 558 mm^2
    # threshold. Asc here IS the required compression steel from the section
    # design (Step in _design_doubly_reinforced_beam) -- the check should
    # confirm the design produced a valid (positive, finite) value, since
    # there is nothing else to validate it against at this stage. The real
    # constructability check happens later when actual bars are selected by
    # the bar optimizer and compared against this required Asc.
    if result["isDoubly"]:
        asc_required = result["asc"]
        checks["compressionSteel"] = {
            "name": "Compression Steel (required, to be matched by selected bars)",
            "shortName": "Compression Steel",
            "required": asc_required,
            "provided": asc_required,
            "status": "SAFE" if asc_required > 0 and math.isfinite(asc_required) else "UNSAFE",
        }

    result["checks"] = checks
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)

    return result


def _design_shear(input_dict, result, vu):
    """IS 456:2000 Cl. 40 -- Shear design and stirrup spacing.

    This is the Priority-1 gap flagged in the beam-design audit: flexural
    design alone (Ast/Asc) leaves a beam structurally incomplete. Vu is
    optional -- if the caller doesn't supply a factored shear force, beam
    design behaves exactly as before (flexure only).
    """
    b = input_dict["b"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    # The depth the chosen bars actually sit at.
    d = (result.get("providedSection") or {}).get("dProvided") or result["d"]

    # pt for the Table 19 tau_c lookup is based on the tension steel actually
    # provided at the section (astTotal from the flexural design above) --
    # this is the steel that's continuous through the support/critical
    # section and resists shear-induced tension, per Cl. 40.2.1.
    pt = (100 * result["astTotal"]) / (b * d)

    # With twisting, the equivalent shear Ve (Cl. 41.3.1) takes the place of Vu.
    tor = result.get("torsion")
    v_design = tor["ve"] if tor else vu
    tau_v = (v_design * 1000) / (b * d)  # kN -> N, then N/mm^2
    tau_c = interpolate_tau_c(fck, pt)
    tau_c_max = get_tau_c_max(fck)

    stirrup_dia = input_dict.get("stirrupDia") or 8
    legs = input_dict.get("stirrupLegs") or 2
    asv = legs * (math.pi / 4) * stirrup_dia**2

    # IS 456 Cl. 40.4 (and Cl. 26.5.1.6): the characteristic strength of
    # stirrup steel used in design shall not exceed 415 N/mm^2. Stirrups may
    # be a different grade from the main bars (optional "stirrupFy" input,
    # defaulting to the main-bar grade), but the design value is capped.
    fyv = min(input_dict.get("stirrupFy") or fy, 415)

    max_spacing_clause = min(0.75 * d, 300)  # IS 456 Cl. 26.5.1.5

    shear = {
        "vu": vu,
        "d": d,
        "tauV": tau_v,
        "tauC": tau_c,
        "tauCMax": tau_c_max,
        "pt": pt,
        "stirrupDia": stirrup_dia,
        "legs": legs,
        "asv": asv,
        "fyv": fyv,
        "maxSpacingClause": max_spacing_clause,
    }

    checks = result["checks"]

    # Section adequacy: if tau_v exceeds tau_c,max, no amount of stirrup
    # reinforcement can make the section safe -- b or D must be increased.
    checks["shearSectionAdequacy"] = {
        "name": ("Equivalent shear stress (\u03c4ve \u2264 \u03c4c,max -- Cl. 41.3.1)" if tor else
                 "Shear Section Adequacy (\u03c4v \u2264 \u03c4c,max -- Cl. 40.2.3)"),
        "shortName": "Shear Adequacy",
        "required": tau_c_max,
        "provided": tau_v,
        "status": "SAFE" if tau_v <= tau_c_max else "UNSAFE",
    }

    if tau_v > tau_c_max:
        shear["designBasis"] = "SECTION INADEQUATE"
        shear["spacingRequired"] = None
        shear["spacingAdopted"] = None
        shear["notation"] = "Increase beam width/depth -- stirrups alone cannot resolve this"
        result["shear"] = shear
        result["verdict"], result["verdictReason"] = _compute_verdict(checks)
        return result

    # Minimum shear reinforcement spacing, required everywhere regardless of
    # whether tau_v > tau_c (IS 456 Cl. 26.5.1.6): Asv / (b * Sv) >= 0.4/(0.87 fy)
    sv_min = (asv * 0.87 * fyv) / (0.4 * b)

    # IS 13920:2016 Cl. 6.3.4: in an earthquake-resisting frame the concrete's
    # own shear strength is not counted; the hoops carry all of Vu.
    tau_c_used = 0.0 if input_dict.get("ductile") else tau_c
    shear["tauCUsed"] = tau_c_used

    if tau_v <= tau_c_used:
        sv_required = sv_min
        shear["designBasis"] = "Minimum shear reinforcement governs (\u03c4v \u2264 \u03c4c)"
    else:
        vus = (tau_v - tau_c_used) * b * d  # N, balance of shear concrete can't carry
        sv_calc = (0.87 * fyv * asv * d) / vus
        sv_required = min(sv_calc, sv_min)
        shear["vus"] = vus / 1000  # kN, reported for transparency
        shear["designBasis"] = ("Stirrups designed for all of Vu (IS 13920 Cl. 6.3.4)" if input_dict.get("ductile")
                                else "Designed shear reinforcement governs (\u03c4v > \u03c4c)")

    # Links also have to hold any compression bars in place, and must be no
    # wider apart than the support section of the same beam needs.
    link_limit = compression_link_limit(b, result.get("compressionBars"))
    support_limit = input_dict.get("_maxStirrupSpacing")
    if link_limit is not None:
        shear["compressionLinkLimit"] = link_limit
    if support_limit is not None:
        shear["supportSectionLimit"] = support_limit
    if tor:
        tor["stirrups"] = tor_st = stirrup_requirements(input_dict, result, fyv)
        if tau_v > tau_c_used:
            tor_st["governsStrength"] = True
            sv_required = min(sv_required, tor_st["spacingStrength"])
            shear["designBasis"] = "Closed stirrups designed for shear and twisting (Cl. 41.4.3)"
        sv_required = min(sv_required, tor_st["spacingLimit"])
    sv_required = min(sv_required, max_spacing_clause, link_limit or math.inf, support_limit or math.inf)
    # Round down to a practical 10mm increment a site engineer would mark out.
    sv_adopted = max(math.floor(sv_required / 10) * 10, 50)

    shear["spacingRequired"] = sv_required
    shear["spacingAdopted"] = sv_adopted
    shear["notation"] = f"{legs}-legged {int(stirrup_dia)}mm dia stirrups @ {int(sv_adopted)} mm c/c"

    checks["shearReinforcementSpacing"] = {
        "name": "Shear Reinforcement Spacing (Cl. 40.4 / Cl. 26.5.1.6)",
        "shortName": "Stirrup Spacing",
        "required": sv_required,
        "provided": sv_adopted,
        "status": "SAFE" if sv_adopted <= sv_required else "UNSAFE",
    }
    checks["shearMaxSpacing"] = {
        "name": "Max Stirrup Spacing (lesser of 0.75d or 300mm -- Cl. 26.5.1.5)",
        "shortName": "Max Stirrup Spacing",
        "required": max_spacing_clause,
        "provided": sv_adopted,
        "status": "SAFE" if sv_adopted <= max_spacing_clause else "UNSAFE",
    }

    if tor:
        checks["torsionStirrups"] = {
            "name": "Closed stirrups for shear and twisting (Cl. 41.4.3, 26.5.1.7(a))",
            "shortName": "Torsion stirrups",
            "required": min(tor_st["spacingLimit"], tor_st["spacingStrength"] if tau_v > tau_c_used else math.inf),
            "provided": sv_adopted,
        }
        c = checks["torsionStirrups"]
        c["status"] = "SAFE" if sv_adopted <= c["required"] else "UNSAFE"

    if link_limit is not None:
        checks["compressionLinks"] = {
            "name": "Links holding compression bars \u2264 min(b, 16 x bar, 300) (Cl. 26.5.1.2, 26.5.3.2(c))",
            "shortName": "Compression links",
            "required": link_limit,
            "provided": sv_adopted,
            "status": "SAFE" if sv_adopted <= link_limit else "UNSAFE",
        }

    result["shear"] = shear
    result["checks"] = checks
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)

    return result


def _design_development_length(input_dict, result):
    """IS 456:2000 Cl. 26.2.1 -- Development length check for the bottom
    tension bars and (for doubly reinforced beams) the top compression
    bars, reusing get_development_length() exactly as in the slab module.

    Simplified check: straight length available at the support (support
    width - cover) + standard 90-degree bend/hook anchorage value (8 x bar
    dia per Cl. 26.2.2.1), compared against Ld. This does not capture every
    IS 456 anchorage provision (continuation into adjacent spans, specific
    support conditions, etc) -- it's the same simplified approach already
    used for slabs. A shortfall is reported as "DETAILING REQUIRED", not
    "UNSAFE": the beam itself is structurally fine, but the anchorage detail
    needs an engineer's review (hook, bend, or support extension).
    """
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    cover = input_dict["cover"]
    support_width = input_dict.get("supportWidth") or 230
    straight_length = support_width - cover

    checks = result["checks"]

    # Use the actual bar diameter selected by the detailing step (the bars
    # that will really be placed, including multi-layer arrangements) where
    # available; if no constructible arrangement was found at all, Ld can't
    # be meaningfully evaluated yet -- report that plainly instead of
    # guessing with the input mainBarDia (Phase C fix: don't compute Ld
    # against an arrangement that was never actually selected).
    tension_bars = result.get("tensionBars")
    if not (tension_bars and tension_bars.get("fits")):
        checks["developmentLengthTension"] = {
            "name": "Development Length - Bottom Tension Bars",
            "shortName": "Dev Length (Bottom)",
            "required": None,
            "provided": None,
            "status": "DETAILING REQUIRED",
            "note": "Final bar arrangement not yet resolved (see Provided Tension Steel above) -- "
                    "development length cannot be evaluated until tension steel is detailed.",
        }
    else:
        checks["developmentLengthTension"] = _tension_anchorage(input_dict, result, tension_bars)

    if result["isDoubly"]:
        compression_bars = result.get("compressionBars")
        if not (compression_bars and compression_bars.get("fits")):
            checks["developmentLengthCompression"] = {
                "name": "Development Length - Top Compression Bars",
                "shortName": "Dev Length (Top)",
                "required": None,
                "provided": None,
                "status": "DETAILING REQUIRED",
                "note": "Final bar arrangement not yet resolved (see Provided Compression Steel "
                        "above) -- development length cannot be evaluated until compression "
                        "steel is detailed.",
            }
        elif (input_dict.get("supportType") or "simply_supported") != "cantilever":
            checks["developmentLengthCompression"] = {
                "name": "Development Length - Top Compression Bars",
                "shortName": "Dev Length (Top)",
                "required": None,
                "provided": None,
                "status": "SAFE",
                "note": ("The compression bars run the full length of the span. The sagging moment that "
                         "stresses them is zero at a simple support and reverses at a continuous one, "
                         "so they need no separate anchorage at the support (IS 456 Cl. 26.2.3)."),
            }
        else:
            top_dia = compression_bars["diameter"]

            # Hooks/bends are not considered effective anchorage for bars in
            # compression (Cl. 26.2.2.1 anchorage-value-of-bends provision
            # applies to bars in tension only), so no bend credit is added here
            # -- only the straight length counts. IS 456 Cl. 26.2.3.4 permits
            # a reduction in Ld for compression bars (design bond stress for
            # compression is 25% higher than tension), applied here via
            # get_development_length_compression() -- Phase C "Option B",
            # replacing the previous conservative unreduced-Ld placeholder.
            ld_compression = get_development_length_compression(fck, fy, top_dia)
            available_ld_compression = straight_length

            dev_compression = {
                "name": "Development Length (Simplified) - Bottom Compression Bars",  # cantilever only
                "shortName": "Dev Length (Bottom)",
                "required": ld_compression,
                "provided": available_ld_compression,
                "status": "SAFE" if available_ld_compression >= ld_compression else "DETAILING REQUIRED",
                "breakdown": {
                    "supportWidth": support_width,
                    "cover": cover,
                    "straightLength": straight_length,
                    "barDia": top_dia,
                    "bendAnchorageValue": 0,
                    "reductionFactor": "0.8x (Cl. 26.2.3.4 compression bond stress)",
                    "totalAvailable": available_ld_compression,
                },
                "note": (
                    "Bends/hooks are not credited as anchorage for compression bars "
                    "(Cl. 26.2.2.1 applies to tension bars). Required Ld already reflects "
                    "the 20% reduction permitted for compression bars (Cl. 26.2.3.4). "
                    "Engineering detailing review required if Ld is not achieved by this "
                    "simplified check."
                ),
            }
            if straight_length < ld_compression:
                dev_compression["message"] = (
                    f"Straight length available ({straight_length:.0f} mm) is less than "
                    f"required Ld ({ld_compression:.0f} mm). Extend the support/anchorage "
                    "or detail per IS 456 Cl. 26.2.3."
                )
            checks["developmentLengthCompression"] = dev_compression

    result["checks"] = checks
    # DETAILING REQUIRED does not count as a structural FAIL -- consistent
    # with every other detailing-only check in this module and the slab
    # module's development length convention.
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)

    return result


def _tension_anchorage(input_dict, result, tension_bars):
    """IS 456:2000 Cl. 26.2.3.3 -- anchorage of the bottom (positive moment)
    bars at the support, plus the cantilever case.

    Simple support (simply supported beam, and the end support of an end
    span of a continuous beam):
      (b) bars extend into the support at least Ld/3, and
      (c) Ld <= 1.3 M1/V + L0, with M1 the moment of resistance of the bars
          reaching the support (all bars run through here), V the factored
          shear there and L0 the anchorage beyond the centre of the support
          (straight part + 8 phi for the 90 deg bend, Cl. 26.2.2.1). The
          1.3 applies because the bar ends sit on the compressive reaction.
    Continuous support (interior span): the bottom bars run through into
    the next span, so only (a)'s Ld/3 embedment applies, which continuity
    satisfies.
    Cantilever: the tension bars are anchored into the support for a full
    Ld beyond its face (straight + bend).
    Without Vu or the provided-section capacity, (c) cannot be evaluated
    and the full-Ld straight + bend check is used, as before.
    """
    fck, fy, cover = input_dict["fck"], input_dict["fy"], input_dict["cover"]
    ws = input_dict.get("supportWidth") or 230
    dia = tension_bars["diameter"]
    ld = get_development_length(fck, fy, dia)
    bend = 8 * dia
    straight = ws - cover
    embed = straight + bend
    support_type = input_dict.get("supportType") or "simply_supported"
    position = input_dict.get("spanPosition") or "end"
    m1 = (result.get("providedSection") or {}).get("muR")
    vu = input_dict.get("vu")
    breakdown = {"supportWidth": ws, "cover": cover, "straightLength": straight, "barDia": dia,
                 "bendAnchorageValue": bend, "ld": ld}
    face = "Top" if support_type == "cantilever" else "Bottom"
    base = {"name": f"Development Length - {face} Tension Bars", "shortName": f"Dev Length ({face})",
            "unit": "mm", "comparator": "\u2264"}

    # Continuous beams, at the point of zero moment: Ld <= M1/V + L0, with L0
    # the larger of d and 12 phi. V there is taken as the support shear,
    # which is on the safe side.
    pi_ok, pi_limit = True, None
    if support_type == "continuous" and m1 and vu:
        d_prov = result["providedSection"]["dProvided"]
        pi_l0 = max(d_prov, 12 * dia)
        pi_limit = m1 * 1e6 / (vu * 1e3) + pi_l0
        pi_ok = ld <= pi_limit
        breakdown.update(piLimit=pi_limit, piL0=pi_l0, m1=m1, vu=vu)
    pi_message = ("Use smaller bars, or more bottom steel: the bars are not anchored well enough at the point "
                  "of zero moment (Cl. 26.2.3.3(c)).")

    if support_type == "continuous" and position == "interior":
        breakdown.update(method="continuous", embedment=embed)
        if not pi_ok:
            return {**base, "required": ld, "provided": pi_limit, "status": "DETAILING REQUIRED",
                    "breakdown": breakdown, "message": pi_message, "deficit": None}
        return {**base, "required": ld / 3, "provided": embed, "status": "SAFE" if embed >= ld / 3 else
                "DETAILING REQUIRED", "breakdown": breakdown,
                "note": "Interior span: the bottom bars run through the supports into the adjoining spans "
                        "(Cl. 26.2.3.3(a)); lap them away from the support zone."}

    if support_type != "cantilever" and m1 and vu:
        l0 = (ws / 2 - cover) + bend
        limit = 1.3 * m1 * 1e6 / (vu * 1e3) + l0
        ok_c = ld <= limit
        ok_b = embed >= ld / 3
        breakdown.update(method="simple", m1=m1, vu=vu, l0=l0, limit=limit, embedment=embed)
        check = {**base, "required": ld, "provided": limit,
                 "status": "SAFE" if ok_b and ok_c and pi_ok else "DETAILING REQUIRED", "breakdown": breakdown,
                 "note": (f"At the simple support Ld = {ld:.0f} mm must not exceed 1.3 M1/V + L0 = {limit:.0f} mm "
                          f"(Cl. 26.2.3.3(c)), and bars must enter the support at least Ld/3 = {ld / 3:.0f} mm "
                          f"(available {embed:.0f} mm with the 90\u00b0 bend).")}
        if not ok_c:
            check["deficit"] = None  # a wider support is not the cure
            check["message"] = ("Use smaller bars (Ld falls with bar size), or add more bottom steel at "
                                "the support so that M1 rises.")
        elif not ok_b:
            check["message"] = (f"The bars must enter the support by Ld/3 = {ld / 3:.0f} mm; there is room for {embed:.0f} mm "
                                "with a bend. Widen the support or use smaller bars.")
            check.update(deficit=ld / 3 - embed, required=ld / 3, provided=embed,
                         name=f"Development Length - {face} Bars into the Support, Ld/3")
        elif not pi_ok:
            check["deficit"] = None
            check["message"] = pi_message
        return check

    breakdown.update(method="full", totalAvailable=embed)
    check = {**base, "name": f"Development Length (Simplified) - {face} Tension Bars", "required": ld,
             "provided": embed, "status": "SAFE" if embed >= ld else "DETAILING REQUIRED",
             "breakdown": breakdown,
             "note": ("Cantilever: tension bars need Ld beyond the support face (straight + 90\u00b0 bend)."
                      if support_type == "cantilever" else
                      "Give Vu to use the simple-support rule Ld \u2264 1.3 M1/V + L0 (Cl. 26.2.3.3(c)); "
                      "until then the full Ld is checked within the support.")}
    if embed < ld:
        check["message"] = (f"Straight length {straight:.0f} mm plus the 90\u00b0 bend ({bend:.0f} mm) is "
                            f"less than Ld = {ld:.0f} mm. Extend the bars into the support or beyond.")
    return check


def _design_deflection(input_dict, result, span):
    """IS 456:2000 Cl. 23.2 -- Beam deflection / serviceability check
    (Phase D of the beam-design audit), mirroring the slab module's
    deflection check pattern but for beams specifically:

      Allowable L/d = Basic ratio x Mt x Mc

    where:
      - Basic ratio is 20 (simply supported), 26 (continuous), or 7
        (cantilever) per Cl. 23.2.1.
      - Mt is the modification factor for tension reinforcement (Fig. 4),
        computed with the same closed-form fs/pt formula already validated
        in slab_design.py (Cl. 23.2.1(b)/(c)):
            fs = 0.58 * fy * (Ast,required / Ast,provided)
            Mt = min(2.0, 1 / (0.225 + 0.00322*fs + 0.625*log10(pt)))
        pt and fs are based on the steel actually PROVIDED by the detailing
        step (Step 4/_design_detailing), since that is what the as-built
        section will have -- not the bare required-area figure.
      - Mc is the modification factor for compression reinforcement
        (Fig. 5), applied only for doubly reinforced beams, looked up from
        get_modification_factor_compression() by pc (% compression steel
        provided). Mc = 1.0 (no benefit) for singly reinforced beams.

    Unlike development length, an UNSAFE deflection result IS a genuine
    serviceability failure and is allowed to flip the overall verdict to
    FAIL (Phase D9) -- a beam that satisfies flexure/shear/detailing but
    deflects excessively is not an acceptable design.

    If the tension bar arrangement hasn't been resolved (DETAILING
    REQUIRED at Step 4), the deflection check is reported as NOT EVALUATED
    rather than computed against an undefined section, same philosophy as
    the development-length skip in _design_development_length().
    """
    b = input_dict["b"]
    support_type = input_dict.get("supportType") or "simply_supported"
    # The depth the chosen bars actually sit at.
    d = (result.get("providedSection") or {}).get("dProvided") or result["d"]
    checks = result["checks"]

    tension_bars = result.get("tensionBars")
    if not (tension_bars and tension_bars.get("fits")):
        checks["deflection"] = {
            "name": "Deflection (L/d)",
            "shortName": "Deflection",
            "required": None,
            "provided": None,
            "status": "NOT EVALUATED",
            "note": "Final tension bar arrangement not yet resolved (see Provided Tension "
                    "Steel above) -- deflection cannot be evaluated until tension steel is "
                    "detailed.",
        }
        result["checks"] = checks
        return result

    fy = input_dict["fy"]
    ast_required = result["astTotal"]
    ast_provided = tension_bars["totalArea"]

    # Flanged beams, Cl. 23.2.1(e): pt and pc for Fig. 4 and 5 are based on
    # bf x d, and the basic ratio is reduced by a factor for bw/bf.
    geo = flange_geometry(input_dict)
    b_pct = geo["bf"] if geo else b
    pt = (100 * ast_provided) / (b_pct * d)
    fs = 0.58 * fy * (ast_required / ast_provided)
    # With little steel or stress the curve of Fig. 4 runs off the chart (or below zero): the most is 2.
    mt = 1 / max(0.225 + 0.00322 * fs + 0.625 * math.log10(pt), 0.5) if pt > 0 else 2.0

    mc = 1.0
    pc = 0.0
    if result["isDoubly"]:
        compression_bars = result.get("compressionBars")
        if compression_bars and compression_bars.get("fits"):
            asc_provided = compression_bars["totalArea"]
            pc = (100 * asc_provided) / (b_pct * d)
            mc = get_modification_factor_compression(pc)
        # If compression bars aren't resolved yet, Mc conservatively stays
        # at 1.0 (no compression-steel benefit credited) rather than being
        # skipped outright -- the tension-side deflection check is still
        # meaningful and worth reporting even if the compression detailing
        # is still pending review elsewhere in the results.

    basic_ratio = BEAM_BASIC_SPAN_DEPTH_RATIO.get(support_type, BEAM_BASIC_SPAN_DEPTH_RATIO["simply_supported"])
    flange_factor = deflection_factor(geo) if geo else 1.0
    span_factor = long_span_factor(span, support_type)
    allowable_ld = basic_ratio * span_factor * flange_factor * mt * mc
    actual_ld = (span * 1000) / d

    deflection_check = {
        "name": "Deflection (L/d)",
        "shortName": "Deflection",
        "required": allowable_ld,
        "provided": actual_ld,
        "status": "SAFE" if actual_ld <= allowable_ld else "UNSAFE",
        "breakdown": {
            "span": span,
            "supportType": support_type,
            "basicRatio": basic_ratio,
            "spanFactor": span_factor,
            "flangeFactor": flange_factor,
            "d": d,
            "pt": pt,
            "fs": fs,
            "modificationFactorTension": mt,
            "modificationFactorCompression": mc,
            "pc": pc,
            "allowableLd": allowable_ld,
            "actualLd": actual_ld,
        },
    }

    # Deflection recommendation engine (Phase D6), same approach as the slab
    # module: back-calculate the minimum effective depth that would satisfy
    # the L/d limit at the CURRENT modification factors, then convert to an
    # overall depth D and round up to a practical 5mm increment. Since Mt
    # depends weakly on pt/fs (which shift slightly at a different depth),
    # this is a good starting point to re-check rather than an exact final
    # answer -- flagged explicitly in the recommendation text.
    if actual_ld > allowable_ld:
        main_bar_dia = input_dict["mainBarDia"]
        cover = input_dict["cover"]
        d_required = (span * 1000) / allowable_ld
        new_overall_depth = d_required + cover + (input_dict.get("stirrupDia") or 8) + main_bar_dia / 2
        new_overall_depth = math.ceil(new_overall_depth / 5) * 5
        deflection_check["recommendation"] = (
            f"Recommended starting depth (recheck after redesign): increase beam overall "
            f"depth from {input_dict['D']:.0f} mm to {new_overall_depth:.0f} mm to satisfy "
            "the deflection (L/d) limit. (Note: the allowable L/d depends on pt/fs/pc at "
            "the final depth -- rerun the full design once the depth is updated.)"
        )
        deflection_check["recommendedOverallDepth"] = new_overall_depth

    if support_type == "cantilever" and span > 10 and deflection_check["status"] == "SAFE":
        deflection_check["status"] = "DETAILING REQUIRED"
        deflection_check["message"] = ("For a cantilever longer than 10 m the span/depth rule is not enough: "
                                       "calculate the deflection (Cl. 23.2.1(b), Annex C).")

    checks["deflection"] = deflection_check
    result["checks"] = checks

    # Phase D9: deflection UNSAFE is a real serviceability failure and DOES
    # affect the overall verdict -- unlike DETAILING REQUIRED / NOT EVALUATED
    # statuses elsewhere in this module, which are detailing-review flags,
    # not structural failures.
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)

    return result


def _design_detailing(input_dict, result):
    """Phase B/D of the beam-design audit: convert required steel AREAS
    into practical, constructable bar combinations -- trying a single layer
    first, then automatically falling back to 2 and 3 layers (Phase D
    multi-layer engine) before reporting DETAILING REQUIRED. Adds
    provided-vs-required checks for the bars actually selected, plus an
    effective-depth review flag when multi-layer stacking reduces the
    steel centroid depth below what the flexural design assumed.
    """
    b = input_dict["b"]
    D = input_dict["D"]
    cover = input_dict["cover"]
    # Bars sit inside the stirrup cage, so the stirrup diameter (default 8mm
    # even if shear design with an explicit Vu wasn't requested) reduces the
    # width available for the tension/compression bars.
    stirrup_dia = input_dict.get("stirrupDia") or 8

    checks = result["checks"]

    gap = max_clear_gap(input_dict["fy"])

    # IS 456 Cl. 26.5.1.1(a): never provide less than the minimum tension
    # steel, even where the moment needs less (common for flanged beams).
    ast_target = max(result["astTotal"], 0.85 * b * result["d"] / input_dict["fy"])
    ast_target = max(ast_target, input_dict.get("minBottomSteel") or 0)
    if input_dict.get("ductile"):
        # IS 13920 minimum on the bottom face (0.24 sqrt(fck)/fy b d), and at
        # least two bars of 12 mm or more.
        ast_target = max(ast_target, required_bottom_area(input_dict, result["d"]))
        from ductile_beam import select_ductile_bars
        tension_selection = select_ductile_bars(ast_target, b, D, cover, stirrup_dia, gap,
                                                input_dict.get("maxBarDia"))
    else:
        tension_selection = select_beam_bars_with_layers(ast_target, b, D, cover, stirrup_dia,
                                                         max_clear_gap=gap, max_dia=input_dict.get("maxBarDia"))
    min_dia = 12 if input_dict.get("ductile") else 0
    asc_for_limit = 0.0
    if result["isDoubly"]:
        # Compression bars are chosen independently of the tension bars, so
        # their area can be selected first and credited in the balanced
        # tension-steel limit below.
        comp_preview = select_beam_bars_with_layers(result["asc"], b, D, cover, stirrup_dia,
                                               max_dia=input_dict.get("maxBarDia"))
        if comp_preview.get("fits"):
            asc_for_limit = comp_preview["totalArea"] * (result["fsc"] - result["fcc"])
    tension_selection = _prefer_under_reinforced(input_dict, tension_selection, stirrup_dia, asc_for_limit, min_dia)

    if not result["isDoubly"]:
        tension_selection = _cover_actual_depth(input_dict, result, tension_selection, stirrup_dia, min_dia)
    result["tensionBars"] = tension_selection

    if not result["isDoubly"]:
        _balance_singly_with_top_steel(input_dict, result, tension_selection, stirrup_dia)
    _add_provided_steel_check(checks, "providedTensionSteel", "Provided Tension Steel", "Tension Steel",
                               result["astTotal"], tension_selection)
    _add_effective_depth_check(checks, "effectiveDepthTension", "Tension", result["d"], tension_selection)

    if result["isDoubly"]:
        # If the tension bars provided carry more force than concrete at
        # xu,max plus the designed compression steel can balance, the section
        # would be over-reinforced. Add compression steel to balance it
        # (Asc >= (0.87 fy Ast,prov - 0.36 fck b xu,max) / (fsc - fcc)).
        asc_target = result["asc"]
        if tension_selection.get("fits"):
            fy, fck = input_dict["fy"], input_dict["fck"]
            d_t = tension_selection.get("effectiveDepthProvided") or (
                D - cover - stirrup_dia - tension_selection["diameter"] / 2)
            excess = 0.87 * fy * tension_selection["totalArea"] - _balanced_force(input_dict, d_t)
            if result["fsc"] > result["fcc"]:
                asc_balance = excess / (result["fsc"] - result["fcc"])
                if asc_balance > asc_target:
                    asc_target = asc_balance * 1.0001
                    result["ascForBalance"] = asc_balance
        compression_selection = select_beam_bars_with_layers(asc_target, b, D, cover, stirrup_dia,
                                               max_dia=input_dict.get("maxBarDia"))
        if asc_target > result["asc"] and compression_selection.get("fits"):
            compression_selection["selectionNote"] = (
                f"Compression steel increased from {result['asc']:.0f} to {asc_target:.0f} mm\u00b2 "
                "to balance the tension bars provided and keep xu \u2264 xu,max."
            )
        result["compressionBars"] = compression_selection
        _add_provided_steel_check(checks, "providedCompressionSteel", "Provided Compression Steel", "Compression Steel",
                                   result["asc"], compression_selection)
        _add_effective_depth_check(checks, "effectiveDepthCompression", "Compression",
                                    input_dict.get("dPrime") or 40, compression_selection,
                                    is_compression=True)
        # The old "compressionSteel" check (confirming the calculated Asc
        # design value is a valid positive number) is now superseded by the
        # provided-vs-required check above, which is the constructable,
        # actionable version. Keep it out of the checks table to avoid two
        # entries describing the same compression steel.
        checks.pop("compressionSteel", None)

    result["checks"] = checks
    # DETAILING REQUIRED (bars don't physically fit) is not counted as a hard
    # structural FAIL -- same convention used for slab development length --
    # but is surfaced clearly so the engineer revisits section width/bar size.
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)

    return result


def _cover_actual_depth(input_dict, result, selection, stirrup_dia, min_dia):
    """If the bars chosen are larger than the assumed main bar, they sit
    higher and d shrinks, so the steel needed rises slightly. Re-select
    until the provided area covers the requirement at the actual depth."""
    D, b, cover = input_dict["D"], input_dict["b"], input_dict["cover"]
    fck, fy, mu = input_dict["fck"], input_dict["fy"], input_dict["mu"]
    for _ in range(3):
        if not selection.get("fits"):
            return selection
        d_act = selection.get("effectiveDepthProvided") or (D - cover - stirrup_dia - selection["diameter"] / 2)
        if d_act >= result["d"]:
            return selection
        ast_act = _ast_singly(input_dict, d_act)
        if ast_act is None:
            return selection
        if selection["totalArea"] >= ast_act:
            return selection
        nxt = select_beam_bars_with_layers(ast_act, b, D, cover, stirrup_dia, max_clear_gap=max_clear_gap(fy),
                                           max_dia=input_dict.get("maxBarDia"))
        nxt = _prefer_under_reinforced(input_dict, nxt, stirrup_dia, 0.0, min_dia)
        if not nxt.get("fits") or nxt["totalArea"] <= selection["totalArea"]:
            return selection
        nxt["selectionNote"] = (
            f"{nxt['notation']} chosen: with {selection['notation']} the bars sit higher than assumed "
            f"(d = {d_act:.0f} mm) and {ast_act:.0f} mm\u00b2 would be needed."
        )
        selection = nxt
    return selection


def _balance_singly_with_top_steel(input_dict, result, tension, stirrup_dia):
    """No practical bar set may land between Ast,required and the balanced
    limit (e.g. 2-20 is just short and 2-25 overshoots). Rather than leave
    the section over-reinforced, provide top bars as compression steel to
    balance the extra tension force, as a designer would."""
    if not tension.get("fits"):
        return
    b, D, cover = input_dict["b"], input_dict["D"], input_dict["cover"]
    fck, fy = input_dict["fck"], input_dict["fy"]
    d_t = tension.get("effectiveDepthProvided") or (D - cover - stirrup_dia - tension["diameter"] / 2)
    xu_max = get_xu_max_ratio(fy) * d_t
    excess = 0.87 * fy * tension["totalArea"] - _balanced_force(input_dict, d_t)
    if excess <= 0:
        return
    d_prime = input_dict.get("_dPrimeDesign") or input_dict.get("dPrime") or 40
    esc = 0.0035 * (xu_max - d_prime) / xu_max
    fcc = _calculate_fcc(fck, esc)
    fsc = get_compression_steel_stress(fy, d_prime / d_t)
    if fsc <= fcc:
        return
    asc_balance = excess / (fsc - fcc)
    comp = select_beam_bars_with_layers(asc_balance * 1.0001, b, D, cover, stirrup_dia,
                                               max_dia=input_dict.get("maxBarDia"))
    if not comp.get("fits"):
        return
    comp["selectionNote"] = (
        f"Top bars {comp['notation']} provided as compression steel ({asc_balance:.0f} mm\u00b2 needed) so "
        f"the bottom bars {tension['notation']} do not make the section over-reinforced."
    )
    result["compressionBars"] = comp
    result["ascForBalance"] = asc_balance
    _add_provided_steel_check(result["checks"], "providedCompressionSteel", "Provided Compression Steel",
                              "Compression Steel", asc_balance, comp)


def _prefer_under_reinforced(input_dict, selection, stirrup_dia, asc_force=0.0, min_dia=0):
    """The bar optimizer ranks single-layer options by fewest bars, which can
    pick a few large bars whose area overshoots the balanced (limiting)
    steel and makes the section over-reinforced
    (xu > xu,max, Cl. 38.1). Where that happens, take the first of its own
    alternatives that keeps the section under-reinforced. If none does, the
    original choice is kept and the neutral-axis check reports it.

    For doubly reinforced beams, asc_force is the force the provided
    compression steel can carry, (fsc - fcc) x Asc,prov in N, which raises
    the balanced tension-steel limit by asc_force / (0.87 fy).
    """
    if not selection.get("fits") or selection.get("layerCount") != 1:
        return selection
    b = input_dict["b"]
    D = input_dict["D"]
    cover = input_dict["cover"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]

    def ast_limit(dia):
        d = D - cover - stirrup_dia - dia / 2
        return (_balanced_force(input_dict, d) + asc_force) / (0.87 * fy)

    if selection["totalArea"] <= ast_limit(selection["diameter"]):
        return selection
    for alt in selection.get("alternatives") or []:
        if alt["diameter"] >= min_dia and selection["astRequired"] <= alt["totalArea"] <= ast_limit(alt["diameter"]):
            chosen = dict(selection)
            chosen.update(
                layers=[{"count": alt["count"], "diameter": alt["diameter"], "totalArea": alt["totalArea"]}],
                totalArea=alt["totalArea"],
                notation=alt["notation"],
                diameter=alt["diameter"],
                alternatives=[a for a in selection["alternatives"] if a is not alt],
                selectionNote=(
                    f"{alt['notation']} chosen over {selection['notation']}: the fewer, larger "
                    "bars would make the section over-reinforced (xu > xu,max)."
                ),
            )
            return chosen
    return selection


def _balanced_force(input_dict, d):
    """Concrete compression at xu = xu,max (N): 0.36 fck b xu,max for a
    rectangle, Annex G-2.2 for a flanged section."""
    fck, fy = input_dict["fck"], input_dict["fy"]
    xu_max = get_xu_max_ratio(fy) * d
    geo = flange_geometry(input_dict)
    if geo:
        return limiting(geo, fck, d, xu_max)[0]
    return 0.36 * fck * input_dict["b"] * xu_max


def _ast_singly(input_dict, d):
    """Tension steel for Mu at effective depth d, or None above Mu,lim."""
    b, fck, fy, mu = input_dict["b"], input_dict["fck"], input_dict["fy"], input_dict["mu"]
    geo = flange_geometry(input_dict)
    if geo:
        xu_max = get_xu_max_ratio(fy) * d
        if mu * 10**6 > limiting(geo, fck, d, xu_max)[1]:
            return None
        return solve_for_moment(geo, fck, d, xu_max, mu * 10**6)[1] / (0.87 * fy)
    k = 4.6 * mu * 10**6 / (fck * b * d**2)
    if k >= 1:
        return None
    return (0.5 * fck / fy) * (1 - math.sqrt(1 - k)) * b * d


def _verify_provided_section(input_dict, result):
    """Re-check flexure against the bars actually selected by the detailing
    step, at the effective depth those bars actually sit at.

    - Tension steel: Ast,prov at d,prov (multi-layer centroid when stacked,
      otherwise D - cover - stirrup - bar/2 for the bar actually chosen).
    - Compression steel (doubly reinforced): Asc,prov at d',prov.
    - Neutral axis from force equilibrium (IS 456 Cl. 38.1):
          0.36 fck b xu = 0.87 fy Ast,prov - (fsc - fcc) Asc,prov
      and xu must not exceed xu,max (under-reinforced requirement).
    - Moment of resistance:
          Mu,R = 0.87 fy Ast1 d (1 - Ast1 fy / (b d fck)) + (fsc - fcc) Asc (d - d')
      (Annex G-1.1(b)), with Ast1 the tension steel not balanced by Asc;
      capped at Mu,lim once xu reaches xu,max. Mu,R must be >= Mu.

    If the tension bars could not be arranged, nothing is re-verified here
    (the provided-steel check already reports DETAILING REQUIRED).
    """
    tension = result.get("tensionBars")
    if not (tension and tension.get("fits")):
        return result

    b = input_dict["b"]
    D = input_dict["D"]
    cover = input_dict["cover"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    mu = input_dict["mu"]
    stirrup_dia = input_dict.get("stirrupDia") or 8
    checks = result["checks"]

    d_prov = tension.get("effectiveDepthProvided") or (
        D - cover - stirrup_dia - tension["diameter"] / 2
    )
    ast_prov = tension["totalArea"]

    asc_prov = 0.0
    d_prime = 0.0
    fsc = fcc = 0.0
    comp = result.get("compressionBars")
    if comp:
        if comp.get("fits"):
            asc_prov = comp["totalArea"]
            if comp.get("effectiveDepthProvided"):
                d_prime = D - comp["effectiveDepthProvided"]
            else:
                d_prime = cover + stirrup_dia + comp["diameter"] / 2
            xu_max_tmp = get_xu_max_ratio(fy) * d_prov
            esc = 0.0035 * (xu_max_tmp - d_prime) / xu_max_tmp
            fcc = _calculate_fcc(fck, esc)
            fsc = get_compression_steel_stress(fy, d_prime / d_prov)

    xu_max = get_xu_max_ratio(fy) * d_prov
    asc_force = (fsc - fcc) * asc_prov
    geo = flange_geometry(input_dict)
    if geo:
        # Annex G-2.2: neutral axis from C = 0.87 fy Ast - (fsc - fcc) Asc,
        # moment of the concrete block about the tension steel. Above
        # xu,max the extra steel adds nothing (Mu,lim governs).
        force = max(0.87 * fy * ast_prov - asc_force, 0.0)
        xu, mu_conc = solve_for_force(geo, fck, d_prov, force)
        if xu > xu_max:
            mu_conc = limiting(geo, fck, d_prov, xu_max)[1]
    else:
        xu = max((0.87 * fy * ast_prov - asc_force) / (0.36 * fck * b), 0.0)
        # Moment of resistance per IS 456 Annex G-1.1(b), applied to the
        # tension steel balanced by concrete (Ast1), plus the compression
        # steel couple. Once xu reaches xu,max, extra steel adds nothing:
        # use Mu,lim (G-1.1(c)).
        if xu <= xu_max:
            ast1 = max(0.87 * fy * ast_prov - asc_force, 0.0) / (0.87 * fy)
            mu_conc = 0.87 * fy * ast1 * d_prov * (1 - ast1 * fy / (b * d_prov * fck))
        else:
            mu_conc = 0.36 * fck * b * xu_max * (d_prov - 0.42 * xu_max)
    mu_r = (mu_conc + asc_force * (d_prov - d_prime)) / 10**6

    result["providedSection"] = {
        "dProvided": d_prov,
        "astProvided": ast_prov,
        "ascProvided": asc_prov,
        "dPrimeProvided": d_prime if asc_prov else None,
        "xu": xu,
        "xuMax": xu_max,
        "muR": mu_r,
    }

    # Minimum and maximum steel are about the bars actually provided.
    for key in ("minimumSteel", "maximumSteel"):
        c = checks.get(key)
        if c:
            c["provided"] = ast_prov
            ok = ast_prov >= c["required"] if key == "minimumSteel" else ast_prov <= c["required"]
            c["status"] = "SAFE" if ok else "UNSAFE"
            c["name"] = c["name"].split(" (provided")[0] + " (provided bars)"

    checks["neutralAxis"] = {
        "name": "Neutral Axis, provided steel (xu \u2264 xu,max -- Cl. 38.1)",
        "shortName": "Neutral Axis",
        "required": xu_max,
        "provided": xu,
        "status": "SAFE" if xu <= xu_max * (1 + 1e-9) else "UNSAFE",
    }
    if xu > xu_max:
        checks["neutralAxis"]["note"] = (
            "Provided steel makes the section over-reinforced (xu > xu,max). Reduce "
            "tension steel, add compression steel, or increase the section."
        )

    checks["momentCapacity"] = {
        "name": "Moment of Resistance, provided steel (Mu \u2264 Mu,R)",
        "shortName": "Moment Capacity",
        "required": mu,
        "provided": mu_r,
        "status": "SAFE" if mu <= mu_r * (1 + 1e-9) else "UNSAFE",
        "note": f"Checked at actual effective depth d = {d_prov:.0f} mm.",
    }

    # Multi-layer effective-depth reviews are now resolved by the capacity
    # check above rather than left for manual review.
    for key in ("effectiveDepthTension", "effectiveDepthCompression"):
        if key in checks:
            checks[key]["status"] = checks["momentCapacity"]["status"]
            checks[key]["note"] = (
                checks[key]["note"].split(" The flexural design above")[0]
                + " Flexural capacity has been re-verified at the actual depth "
                "(see Moment of Resistance check)."
            )

    result["checks"] = checks
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)
    return result


def _add_provided_steel_check(checks, key, label, short_label, required_area, selection):
    if selection["fits"]:
        layer_note = f" ({selection['layerCount']} layer{'s' if selection['layerCount'] > 1 else ''})" \
            if selection["layerCount"] > 1 else ""
        checks[key] = {
            "name": f"{label} ({selection['notation']}{layer_note})",
            "shortName": short_label,
            "required": required_area,
            "provided": selection["totalArea"],
            "status": "SAFE" if selection["totalArea"] >= required_area else "UNSAFE",
        }
    else:
        # "provided" is None rather than 0 here -- this is NOT a structural
        # failure with zero steel; it means no arrangement up to 3 layers was
        # found by this tool. The GUI renders None as a plain-text note
        # instead of "0.00" so this isn't misread as "no steel provided".
        checks[key] = {
            "name": label,
            "shortName": short_label,
            "required": required_area,
            "provided": None,
            "status": "DETAILING REQUIRED",
            "message": "No constructible bar arrangement (up to 3 layers) found -- review section size.",
            "note": selection["note"],
        }


def _add_effective_depth_check(checks, key, label, assumed_depth, selection, is_compression=False):
    """Phase D4: when bars are stacked in more than one layer, the steel
    centroid sits further from the extreme fibre than the single-layer
    depth the flexural design assumed. This flags that for engineer review
    rather than silently recomputing capacity (Phase D5, not yet
    implemented -- see module docstring in reinforcement_optimizer.py).
    """
    if not selection["fits"] or selection["layerCount"] <= 1:
        return  # single layer matches the assumed depth exactly; nothing to flag

    provided_depth = selection["effectiveDepthProvided"]
    diff = provided_depth - assumed_depth
    # Interpretation first, numbers second (matches the Engineering Notes
    # convention used elsewhere -- see build_beam_notes): lead with what it
    # means for the engineer, then give the supporting figures, rather than
    # opening on "Design d = ... Actual d = ...".
    if diff < 0:
        headline = (
            f"Actual effective depth is {abs(diff):.0f} mm less than the design "
            "assumption. Moment capacity reduction should be considered."
        )
    elif diff > 0:
        headline = (
            f"Actual effective depth is {diff:.0f} mm more than the design "
            "assumption. Moment capacity is unaffected or slightly improved, but the "
            "design has not been automatically re-verified against this depth."
        )
    else:
        headline = "Actual effective depth matches the design assumption exactly."
    checks[key] = {
        "name": f"Effective Depth Review - {label} Steel (multi-layer centroid)",
        "shortName": f"Eff. Depth ({label})",
        "required": assumed_depth,
        "provided": provided_depth,
        # Always flagged for review rather than SAFE/UNSAFE: tension layers
        # shift the centroid one direction, compression layers the other,
        # and full moment-capacity re-verification against the actual
        # provided depth is deferred (see module docstring). This check's
        # job is to surface the deviation, not to silently bless it.
        "status": "DETAILING REQUIRED",
        "note": (
            f"{headline} (Design d = {assumed_depth:.0f} mm, Actual d = "
            f"{provided_depth:.0f} mm, multi-layer reinforcement.) The flexural design "
            "above assumed a single-layer depth and has not been automatically "
            "re-verified against this actual centroid (planned future enhancement); "
            "confirm adequacy manually, particularly for doubly reinforced or heavily "
            "loaded sections."
        ),
    }


def _build_detailing_summary(input_dict, result):
    """Consolidated, site-drawing-ready summary block (mirrors the slab
    module's detailingSummary pattern)."""
    beam_type = "Doubly reinforced" if result["isDoubly"] else "Singly reinforced"

    bottom = result.get("tensionBars", {})
    bottom_notation = bottom["notation"] if bottom.get("fits") else "DETAILING REQUIRED (no arrangement found up to 3 layers)"
    bottom_provided = bottom["totalArea"] if bottom.get("fits") else None

    summary = {
        "beamType": beam_type,
        "width": input_dict["b"],
        "overallDepth": input_dict["D"],
        "effectiveDepth": result["d"],
        "bottomSteel": {
            "notation": bottom_notation,
            "required": result["astTotal"],
            "provided": bottom_provided,
        },
    }
    if bottom.get("fits") and bottom["layerCount"] > 1:
        summary["bottomSteel"]["layerCount"] = bottom["layerCount"]
        summary["bottomSteel"]["effectiveDepthProvided"] = bottom["effectiveDepthProvided"]
    if not bottom.get("fits"):
        summary["bottomSteel"]["note"] = bottom.get("note")

    if result["isDoubly"]:
        top = result.get("compressionBars", {})
        top_notation = top["notation"] if top.get("fits") else "DETAILING REQUIRED (no arrangement found up to 3 layers)"
        top_provided = top["totalArea"] if top.get("fits") else None
        summary["topSteel"] = {
            "notation": top_notation,
            "required": result["asc"],
            "provided": top_provided,
        }
        if top.get("fits") and top["layerCount"] > 1:
            summary["topSteel"]["layerCount"] = top["layerCount"]
            summary["topSteel"]["effectiveDepthProvided"] = top["effectiveDepthProvided"]
        if not top.get("fits"):
            summary["topSteel"]["note"] = top.get("note")

    if result.get("shear"):
        summary["stirrups"] = {
            "notation": result["shear"]["notation"],
        }

    if result["checks"].get("developmentLengthTension"):
        dl = result["checks"]["developmentLengthTension"]
        # B2 (Phase 1): include the headline Required/Available Ld figures
        # (not just the breakdown contributors) so the UI can lead with
        # "Required Ld / Available Ld" before the supporting geometry,
        # instead of only ever exposing the contributor list with no
        # top-line numbers to read first.
        summary["developmentLength"] = {
            "status": dl["status"], "requiredLd": dl.get("required"), "availableLd": dl.get("provided"),
            **dl.get("breakdown", {}),
        }
    if result["checks"].get("developmentLengthCompression"):
        dlc = result["checks"]["developmentLengthCompression"]
        summary["developmentLengthCompression"] = {
            "status": dlc["status"], "requiredLd": dlc.get("required"), "availableLd": dlc.get("provided"),
            **dlc.get("breakdown", {}),
        }

    # Phase D7: Serviceability Summary Block, only present when a span was
    # supplied (deflection check is optional, same convention as shear/Vu).
    if result["checks"].get("deflection"):
        defl = result["checks"]["deflection"]
        serviceability = {"status": defl["status"]}
        if defl.get("breakdown"):
            bd = defl["breakdown"]
            serviceability.update({
                "span": bd["span"],
                "supportType": bd["supportType"],
                "actualLd": bd["actualLd"],
                "basicLimit": bd["basicRatio"],
                "modificationFactorTension": bd["modificationFactorTension"],
                "modificationFactorCompression": bd["modificationFactorCompression"],
                "allowableLd": bd["allowableLd"],
            })
        if defl.get("recommendation"):
            serviceability["recommendation"] = defl["recommendation"]
        summary["serviceability"] = serviceability

    result["detailingSummary"] = summary
    return result
