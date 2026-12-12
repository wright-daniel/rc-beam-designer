"""
footing_design.py
Footing Design Module per IS 456:2000
Handles isolated square footing design — concentric axial load only.
Direct port of server/core/footingDesign.ts

Footing Foundation Sprint
─────────────────────────
Upgrades the original 4-check PASS/FAIL module into a full engineering
decision-support framework matching Beam and Column in depth:

  F1A — 8-Check Framework
        Capacity   : Bearing Pressure, One-Way Shear, Punching Shear
        Reinforcement: Flexure, Minimum Steel, Maximum Steel
        Detailing  : Bar Spacing, Development Length

  F1B — Three-Category Verdict Breakdown (SAFE / DETAILING REQUIRED / UNSAFE)
        Same aggregation rule as Beam/Column/Slab.

  F1C — Utilization Engine
        Per-check demand/capacity ratios + a ranked criticality table
        so engineers immediately see what governs and what has reserve.

  F0  — Criticality Ranking Bug Fix
        developmentLength was tagged with the wrong utilization direction
        (ratio = available / required instead of required / available),
        which inflated a comfortable bar-anchorage reserve into the #1
        "most critical" entry in the criticality ranking. Fixed by
        correcting its _UTILIZATION_DIRECTION entry to "capacity_over_
        demand", matching flexure and minimumSteel.

  F2  — Design Driver
        Direct port of Column's _compute_design_driver: identifies the
        single check with the least margin to its limit, using a
        direction-aware ratio so checks in different units (N/mm², mm²,
        mm) are still comparable.

  F3  — Capacity Classification
        Bands every utilization ratio into Overdesigned / Conservative /
        Efficient / Highly Utilized / Near Limit (same bands as Column
        Sprint 4A), replacing a bare percentage with an engineering read.

  F4  — Reinforcement Efficiency Classification
        Ast,required / Ast,provided for flexure banded into Low / Moderate
        / Good / Excellent, plus a governingByMinimumSteel flag -- same
        philosophy as Column's reinforcementEfficiency.

  F5  — Engineering Notes
        Plain observations (not recommendations) built in main.py
        (build_footing_notes), same convention as build_column_notes.

  F6  — Recommendations Engine
        Actionable cards (one per UNSAFE/DETAILING REQUIRED check) built
        in main.py (build_footing_recommendations), reusing the shared
        Beam/Slab/Column card engine.

  F7A — Reinforcement Optimizer
        Wires the existing optimize_reinforcement() engine
        (reinforcement_optimizer.py) into the footing design flow,
        searching alternative bar diameter/spacing combinations against
        this footing's governing Ast and IS 456 Cl. 26.3.3(b) spacing
        limit. Same role/placement as Column's barArrangementOptimizer
        (Sprint 3.0) -- attached to result['reinforcementOptimizer']
        here in the calc module; main.py only renders it.

All verdict categories, utilization ratios, and criticality ranking are
returned on result['verdictBreakdown'], result['utilization'], and
result['criticalityRanking'] respectively. The verdict vocabulary is
SAFE / DETAILING REQUIRED / UNSAFE (not the old PASS/FAIL) for
consistency with the rest of the suite.

Design engine (depth iteration, flexure, shear, punching) is unchanged
from the previous Phase C implementation — only the checks/verdict/
utilization layer is rebuilt here.
"""

import math

from constants import (
    STEEL_PERCENT_MIN_FOOTING,
    STEEL_PERCENT_MAX_FOOTING,
)
from database import interpolate_tau_c, get_development_length
from validation import validate_footing_input
from reinforcement_optimizer import optimize_reinforcement
from schema import standardize_result


# ---------------------------------------------------------------------------
# Category membership — mirrors Column's _*_CHECK_KEYS pattern exactly
# ---------------------------------------------------------------------------
_CAPACITY_CHECK_KEYS      = {"bearingPressure", "oneWayShear", "punchingShear"}
_REINFORCEMENT_CHECK_KEYS = {"flexure", "minimumSteel", "maximumSteel"}
_DETAILING_CHECK_KEYS     = {"barSpacing", "developmentLength"}

# Unified set for UNSAFE-eligible escalation (same as Column's
# _STRENGTH_CHECK_KEYS: genuine structural failures, not detailing only)
_STRENGTH_CHECK_KEYS = _CAPACITY_CHECK_KEYS | _REINFORCEMENT_CHECK_KEYS

# Short labels for verdict-reason sentences (mirrors Column's _STRENGTH_LABELS /
# _DETAILING_LABELS dictionaries)
_STRENGTH_LABELS = {
    "bearingPressure": "bearing pressure",
    "oneWayShear":     "one-way shear",
    "punchingShear":   "punching shear",
    "flexure":         "flexure",
    "minimumSteel":    "minimum steel",
    "maximumSteel":    "maximum steel",
}
_DETAILING_LABELS = {
    "barSpacing":       "bar spacing",
    "developmentLength": "development length",
}

# Utilization direction: for each check, which direction is "critical"?
# "demand_over_capacity" → ratio = provided_demand / required_limit
#   (→ 1.0 as utilization grows, > 1.0 means failure)
#   applies to: bearing pressure, one-way shear, punching shear, bar spacing
# "capacity_over_demand" → ratio = required_demand / provided_capacity
#   (→ 1.0 as utilization grows, > 1.0 means failure)
#   applies to: flexure, minimum steel, development length
#               (Ld,required / Ld,available — required is the demand,
#               available is the capacity, same shape as flexure/minSteel)
# "provided_over_limit" → ratio = ast_provided / ast_max
#   applies to: maximum steel (unusual failure direction)
#
# F0 bug fix: developmentLength was tagged "demand_over_capacity", which
# computed ratio = provided / required = ld_available / ld_required. Since
# ld_available (capacity) is usually several times ld_required (demand),
# that produced ratios like 207% for a comfortably SAFE bar — read by the
# criticality ranking as "most critical" when it actually meant "huge
# reserve". required = ld_required is the demand and provided =
# ld_available is the capacity here, exactly like flexure/minimumSteel,
# so the correct direction is "capacity_over_demand".
_UTILIZATION_DIRECTION = {
    "bearingPressure":  "demand_over_capacity",   # q / SBC
    "oneWayShear":      "demand_over_capacity",   # τv / τc
    "punchingShear":    "demand_over_capacity",   # τv / τc_punching
    "flexure":          "capacity_over_demand",   # Ast,req / Ast,provided
    "minimumSteel":     "capacity_over_demand",   # Ast,min / Ast,provided
    "maximumSteel":     "provided_over_limit",    # Ast,provided / Ast,max
    "barSpacing":       "demand_over_capacity",   # spacing_used / spacing_max
    "developmentLength":"capacity_over_demand",   # Ld,required / Ld,available
}


# ---------------------------------------------------------------------------
# F3/F4: Classification bands — same philosophy and same numeric bands as
# Column's Sprint 4A (_classify_capacity_utilization /
# _classify_reinforcement_efficiency in column_design.py). Duplicated here
# rather than imported, since these are private, module-local helpers in
# Column too — keeping each module's engineering-judgement bands
# self-contained, the same convention the rest of this suite already
# follows (each design module owns its own classification logic, even
# where the bands happen to match).
# ---------------------------------------------------------------------------
_CAPACITY_UTILIZATION_BANDS = (
    (50.0, "Overdesigned"),
    (70.0, "Conservative"),
    (85.0, "Efficient"),
    (95.0, "Highly Utilized"),
)


def _classify_capacity_utilization(ratio):
    """ratio is demand/capacity (0.909 = 90.9% utilized). Bands:
    <50% Overdesigned, 50-70% Conservative, 70-85% Efficient,
    85-95% Highly Utilized, >95% Near Limit. Applied to every entry in
    result['utilization'] (F3) — bearing pressure, shear, flexure,
    minimum steel, bar spacing, development length all get a plain-
    English read of how close to their limit they are, not just a
    percentage.
    """
    if ratio is None:
        return "N/A"
    pct = ratio * 100
    for limit, label in _CAPACITY_UTILIZATION_BANDS:
        if pct < limit:
            return label
    return "Near Limit"


_REINFORCEMENT_EFFICIENCY_BANDS = (
    (60.0, "Low"),
    (75.0, "Moderate"),
    (90.0, "Good"),
)


def _classify_reinforcement_efficiency(efficiency_pct):
    """efficiency_pct = astRequired / astProvided * 100. Bands:
    <60% Low, 60-75% Moderate, 75-90% Good, >90% Excellent. (F4)
    """
    for limit, label in _REINFORCEMENT_EFFICIENCY_BANDS:
        if efficiency_pct < limit:
            return label
    return "Excellent"


# ---------------------------------------------------------------------------
# F2: Design Driver — which single check is governing the footing design,
# the one closest to (or furthest past) its limit. Direct port of Column's
# _compute_design_driver (Sprint 2.1/2.2): a direction-aware margin ratio
# so checks with different units (N/mm², mm², mm) are still comparable,
# instead of "highest raw percentage wins" (which is exactly the bug F0
# fixes for developmentLength's utilization entry).
#
# "required_exceeds" → required is the demand, provided is the capacity;
#   bad when required > provided. (flexure, minimumSteel, developmentLength)
# "provided_exceeds" → required is the limit, provided is the demand;
#   bad when provided > required. (bearingPressure, oneWayShear,
#   punchingShear, maximumSteel, barSpacing)
_DESIGN_DRIVER_DIRECTION = {
    "bearingPressure":   "provided_exceeds",
    "oneWayShear":       "provided_exceeds",
    "punchingShear":     "provided_exceeds",
    "flexure":           "required_exceeds",
    "minimumSteel":      "required_exceeds",
    "maximumSteel":      "provided_exceeds",
    "barSpacing":        "provided_exceeds",
    "developmentLength": "required_exceeds",
}
_DESIGN_DRIVER_LABELS = {
    "bearingPressure":   "Bearing Pressure",
    "oneWayShear":       "One-Way Shear",
    "punchingShear":     "Punching Shear",
    "flexure":           "Flexure",
    "minimumSteel":      "Minimum Steel",
    "maximumSteel":      "Maximum Steel Limit",
    "barSpacing":        "Bar Spacing",
    "developmentLength": "Development Length",
}

# F2.1: severity ranking so the governing check / criticality ranking
# always reflects actual code-compliance severity first, with margin
# ratio only as a tiebreaker *within* the same severity tier. Before
# this, a DETAILING REQUIRED check at a high margin ratio (e.g. Bar
# Spacing well past its limit) could outrank a genuinely UNSAFE check
# elsewhere (e.g. Minimum Steel) just because its raw ratio was bigger --
# correct verdict, wrong "Governing Check" label, since UNSAFE is a
# structural failure and DETAILING REQUIRED is not. Higher number = more
# severe = ranked first.
_STATUS_SEVERITY_RANK = {
    "UNSAFE": 2,
    "DETAILING REQUIRED": 1,
    "SAFE": 0,
}


def _severity_sort_key(status, margin_ratio):
    """(severity_rank, margin_ratio) -- compares severity first, ratio
    only breaks ties within the same severity tier. Unknown statuses
    are treated as least severe (0) rather than raising, since this
    feeds sorting/max() that should never crash on an unexpected status
    string.
    """
    return (_STATUS_SEVERITY_RANK.get(status, 0), margin_ratio)


def _compute_design_driver(checks):
    """Identify the single check with the least margin (the one that
    would fail first, or has failed worst). Same margin_ratio convention
    as Column: (the value past the limit) / (the limiting value) - 1.
    Always >= 0; 0 means exactly at the limit.

    Returns None if no check has a usable required/provided pair.

    F2.1: comparison is severity-first, margin-ratio-second (see
    _severity_sort_key) -- an UNSAFE check always outranks a DETAILING
    REQUIRED check as the "governing" one, regardless of which has the
    larger raw margin ratio, since UNSAFE is the more severe code-
    compliance outcome. Ties within the same severity tier (equal
    severity AND margin_ratio) are resolved by dict iteration order,
    same as Column — an arbitrary but deterministic pick among true
    ties, not a claim that only one check is at its limit.
    """
    best = None
    best_sort_key = None
    for key, direction in _DESIGN_DRIVER_DIRECTION.items():
        check = checks.get(key)
        if not check:
            continue
        required, provided = check.get("required"), check.get("provided")
        if not isinstance(required, (int, float)) or not isinstance(provided, (int, float)):
            continue
        if direction == "required_exceeds":
            limiting, governing = provided, required
        else:
            limiting, governing = required, provided
        if not limiting:
            continue
        margin_ratio = (governing / limiting) - 1
        # Use the check's own shortName as the label so designDriver and
        # criticalityRanking always show the same string for the same
        # check -- _compute_criticality_ranking already reads shortName
        # (via _compute_utilization), so deriving designDriver's label
        # from the separate _DESIGN_DRIVER_LABELS dict risked the two
        # disagreeing whenever a shortName and its _DESIGN_DRIVER_LABELS
        # entry drifted out of sync (e.g. "Dev. Length" vs "Development
        # Length", "Maximum Steel" vs "Maximum Steel Limit" -- both were
        # latent mismatches in this dict before this fix). Fallback to
        # _DESIGN_DRIVER_LABELS only protects against a check that somehow
        # lacks a shortName; all current checks have one.
        label = check.get("shortName") or _DESIGN_DRIVER_LABELS[key]
        sort_key = _severity_sort_key(check["status"], margin_ratio)
        if best is None or sort_key > best_sort_key:
            best = {
                "key": key,
                "label": label,
                "status": check["status"],
                "marginRatio": margin_ratio,
            }
            best_sort_key = sort_key
    return best


# ---------------------------------------------------------------------------
# Public design entry point
# ---------------------------------------------------------------------------
def design_footing(input_dict):
    """Design an isolated square footing per IS 456:2000.

    Preferred input keys (IS 456-compliant, Stage 1/2):
        serviceLoad   – unfactored service load for plan-area sizing (kN)
        ultimateLoad  – factored ultimate load for structural design (kN)
        selfWeightPct – footing+soil self-weight as % of column service load
                        (default 10). Ignored when serviceIncludes=True.
        serviceIncludes – if True, serviceLoad already includes self-weight.

    Legacy input key (backward compat, triggers amber advisory):
        pu            – single load (kN) treated as ultimate; service load
                        estimated as pu / 1.5 with a visible warning.

    Shared keys: sbc, fck, fy, cover, barDia, columnB, columnD
    """
    validation = validate_footing_input(input_dict)
    if not validation.is_valid:
        messages = ", ".join(e.message for e in validation.errors)
        raise ValueError(f"Validation failed: {messages}")

    # ── Load resolution ────────────────────────────────────────────────────
    advisory = None
    if "serviceLoad" in input_dict or "ultimateLoad" in input_dict:
        # Stage 1/2 preferred API
        column_service   = input_dict["serviceLoad"]   # kN  (column load only)
        ultimate_load    = input_dict["ultimateLoad"]  # kN  (factored)
        service_includes = input_dict.get("serviceIncludes", False)
        self_weight_pct  = input_dict.get("selfWeightPct", 10)

        if service_includes:
            # Mode B: caller already bundled footing self-weight in
            service_load = column_service
        else:
            # Mode A: add estimated footing+soil self-weight
            service_load = column_service * (1 + self_weight_pct / 100)
    else:
        # Legacy pu path — backward compat, emit advisory
        pu              = input_dict["pu"]
        ultimate_load   = pu
        service_load    = pu / 1.5   # IS 456 typical load factor
        self_weight_pct = 0          # already embedded in pu/legacy intent
        advisory = (
            "Footing sized from estimated service load (Pu ÷ 1.5 = "
            f"{service_load:.1f} kN). For IS 456-compliant design, supply "
            "serviceLoad and ultimateLoad separately."
        )

    sbc      = input_dict["sbc"]
    fck      = input_dict["fck"]
    fy       = input_dict["fy"]
    cover    = input_dict["cover"]
    bar_dia  = input_dict["barDia"]
    column_b = input_dict["columnB"]
    column_d = input_dict["columnD"]

    # ── Step 1: Footing plan area — IS 456 Cl. 34.1 (service load) ────────
    required_area_mm2 = (service_load * 1000) / sbc   # mm²
    required_area_m2  = required_area_mm2 / 1e6        # m²
    side              = math.sqrt(required_area_m2) * 1000          # mm
    length            = math.ceil(side / 100) * 100    # round up to 100 mm
    width             = length
    area              = length * width

    # ── Step 2: Bearing pressures ──────────────────────────────────────────
    # Service bearing pressure (for Check 1 against SBC)
    bearing_pressure_service  = (service_load  * 1000) / area   # N/mm²
    # Ultimate bearing pressure (for structural design: Mu, Vu, punching)
    bearing_pressure_ultimate = (ultimate_load * 1000) / area   # N/mm²

    overhang = (length - column_b) / 2   # mm, projection from column face

    # ── Step 3: Bending moment at column face (IS 456 Cl. 34.2.3) ─────────
    # Uses ultimate bearing pressure — this is a structural (factored) check
    mu = (bearing_pressure_ultimate * overhang**2 * length) / (2e6)   # kNm

    # ── Step 4: Iterative depth design ────────────────────────────────────
    depth           = 450
    depth_increment = 50
    max_depth       = 2500

    trial = None
    while depth <= max_depth:
        trial = _evaluate_depth(
            depth, cover, bar_dia, mu, fck, fy, length,
            bearing_pressure_ultimate, overhang, ultimate_load, column_b, column_d,
        )
        if trial["flexure_ok"] and trial["oneway_ok"] and trial["punching_ok"]:
            break
        depth += depth_increment
    else:
        depth = max_depth
        trial = _evaluate_depth(
            depth, cover, bar_dia, mu, fck, fy, length,
            bearing_pressure_ultimate, overhang, ultimate_load, column_b, column_d,
        )

    # ── Step 5: Assemble structured result ────────────────────────────────
    result = {
        # Structured load/sizing/structural groups (auditable intermediate state)
        "loads": {
            "serviceLoad":           service_load,
            "ultimateLoad":          ultimate_load,
            "selfWeightPct":         input_dict.get("selfWeightPct", 0)
                                     if "serviceLoad" in input_dict else None,
            "legacyMode":            advisory is not None,
            "advisory":              advisory,
        },
        "sizing": {
            "requiredAreaM2":        required_area_m2,
            "selectedLength":        length,
            "selectedWidth":         width,
            "selectedAreaM2":        area / 1e6,
            "bearingPressureService":bearing_pressure_service,
        },
        "structural": {
            "bearingPressureUlt":    bearing_pressure_ultimate,
            "overhang":              overhang,
            "momentMu":              mu,
            "astRequired":           trial["ast_required"],
            "astProvided":           trial["ast_provided"],
            "spacing":               trial["spacing"],
            "effectiveDepth":        trial["d"],
        },
        # Flat keys retained for backward compat with existing callers/UI
        "length":          length,
        "width":           width,
        "depth":           depth,
        "area":            area,
        "bearingPressure": bearing_pressure_service,    # service for Check 1
        "astRequired":     trial["ast_required"],
        "astProvided":     trial["ast_provided"],
        "spacing":         trial["spacing"],
        "overhang":        overhang,
        "d":               trial["d"],
        "checks":          {},
        "verdict":         "SAFE",
        "verdictReason":   "",
        "verdictBreakdown": [],
        "utilization":     {},
        "criticalityRanking": [],
    }

    # Pass both pressures into the check engine
    _input = dict(input_dict)
    _input["_serviceLoad"]          = service_load
    _input["_ultimateLoad"]         = ultimate_load
    _input["_bearingPressureUlt"]   = bearing_pressure_ultimate
    _input["_bearingPressureServ"]  = bearing_pressure_service

    return _run_footing_checks(_input, result, trial)


# ---------------------------------------------------------------------------
# Internal: evaluate all structural quantities at a trial depth
# ---------------------------------------------------------------------------
def _evaluate_depth(depth, cover, bar_dia, mu, fck, fy, length,
                    bearing_pressure, overhang, pu, column_b, column_d):
    d = depth - cover - bar_dia / 2

    discriminant = 1 - (4.6 * mu * 1e6) / (fck * length * d**2)
    flexure_ok   = discriminant > 0.05   # margin from limiting xu_max

    area_bar = (math.pi / 4) * bar_dia**2

    if flexure_ok:
        ast_required = (0.5 * fck / fy) * (1 - math.sqrt(discriminant)) * length * d
        # Round spacing DOWN (floor) so ast_provided >= ast_required always
        spacing      = max(math.floor((area_bar * length) / ast_required / 10) * 10, 10)
        ast_provided = (area_bar * length) / spacing
    else:
        ast_required = float("inf")
        spacing      = 0.0
        ast_provided = 0.0

    vu_oneway, _ = _one_way_shear(bearing_pressure, overhang, length, d)
    pt           = (ast_provided / (length * d)) * 100 if flexure_ok else 0.0
    tau_c_oneway = interpolate_tau_c(fck, pt)
    oneway_ok    = vu_oneway <= tau_c_oneway

    vu_punching, tau_c_punching = _punching_shear(
        pu, bearing_pressure, column_b, column_d, d, fck
    )
    punching_ok = vu_punching <= tau_c_punching

    return {
        "d":               d,
        "flexure_ok":      flexure_ok,
        "ast_required":    ast_required,
        "ast_provided":    ast_provided,
        "spacing":         spacing,
        "vu_oneway":       vu_oneway,
        "tau_c_oneway":    tau_c_oneway,
        "oneway_ok":       oneway_ok,
        "vu_punching":     vu_punching,
        "tau_c_punching":  tau_c_punching,
        "punching_ok":     punching_ok,
    }


# ---------------------------------------------------------------------------
# Shear helpers (unchanged from Phase C — correct IS 456 implementations)
# ---------------------------------------------------------------------------
def _one_way_shear(bearing_pressure, overhang, length, d):
    """One-way (beam) shear — critical section at d from column face
    (IS 456:2000 Cl. 34.2.4). Returns (τv, critical_section_distance)."""
    critical_section = overhang - d
    if critical_section <= 0:
        return 0.0, critical_section
    vu_force = bearing_pressure * critical_section * length   # N
    tau_v    = vu_force / (length * d)                        # N/mm²
    return tau_v, critical_section


def _punching_shear(pu, bearing_pressure, column_b, column_d, d, fck):
    """Two-way (punching) shear — critical perimeter at d/2 from column face
    (IS 456:2000 Cl. 31.6.1). Net punching force subtracts upward reaction
    within the critical perimeter. Allowable = ks × 0.25√fck (Cl. 31.6.3.1),
    ks = 1.0 for square/near-square columns."""
    perimeter    = 2 * ((column_b + d) + (column_d + d))
    critical_area = (column_b + d) * (column_d + d)
    net_force    = max(pu * 1000 - bearing_pressure * critical_area, 0)   # N
    tau_v        = net_force / (perimeter * d)                             # N/mm²
    tau_c_p      = 1.0 * 0.25 * math.sqrt(fck)                            # N/mm² (ks=1)
    return tau_v, tau_c_p


# ---------------------------------------------------------------------------
# F1A: 8-check engine  ·  F1B: verdict categories  ·  F1C: utilization
# ---------------------------------------------------------------------------
def _run_footing_checks(input_dict, result, trial):
    sbc     = input_dict["sbc"]
    fck     = input_dict["fck"]
    fy      = input_dict["fy"]
    bar_dia = input_dict["barDia"]
    cover   = input_dict["cover"]

    length      = result["length"]
    d           = result["d"]
    overhang    = result["overhang"]
    ast_req     = result["astRequired"]
    ast_prov    = result["astProvided"]
    spacing     = result["spacing"]
    depth       = result["depth"]

    area_bar    = (math.pi / 4) * bar_dia**2

    # Service bearing pressure for Check 1 (vs SBC); ultimate for structural.
    # Both are pre-computed in design_footing and _design_one_alternative and
    # passed via the augmented _input dict. Fall back to the flat key for any
    # direct calls that haven't been updated yet.
    q_service  = input_dict.get("_bearingPressureServ", result["bearingPressure"])
    checks      = {}

    # ── CHECK 1: Bearing Pressure (Capacity) ──────────────────────────────
    # demand = service bearing pressure  ≤  limit = SBC (both unfactored)
    q   = q_service
    checks["bearingPressure"] = {
        "name":      "Bearing Pressure (IS 456:2000 Cl. 34.1)",
        "shortName": "Bearing Pressure",
        "required":  sbc,
        "provided":  q,
        "unit":      "N/mm²",
        "comparator": "≤",
        "status":    "SAFE" if q <= sbc else "UNSAFE",
    }

    # ── CHECK 2: One-Way (Beam) Shear (Capacity) ──────────────────────────
    tau_v_1   = trial["vu_oneway"]
    tau_c_1   = trial["tau_c_oneway"]
    checks["oneWayShear"] = {
        "name":      "One-Way Shear (IS 456:2000 Cl. 34.2.4)",
        "shortName": "One-Way Shear",
        "required":  tau_c_1,
        "provided":  tau_v_1,
        "unit":      "N/mm²",
        "comparator": "≤",
        "status":    "SAFE" if tau_v_1 <= tau_c_1 else "UNSAFE",
    }

    # ── CHECK 3: Punching Shear (Capacity) ────────────────────────────────
    tau_v_p   = trial["vu_punching"]
    tau_c_p   = trial["tau_c_punching"]
    checks["punchingShear"] = {
        "name":      "Punching Shear (IS 456:2000 Cl. 31.6)",
        "shortName": "Punching Shear",
        "required":  tau_c_p,
        "provided":  tau_v_p,
        "unit":      "N/mm²",
        "comparator": "≤",
        "status":    "SAFE" if tau_v_p <= tau_c_p else "UNSAFE",
    }

    # ── CHECK 4: Flexure (Reinforcement) ──────────────────────────────────
    # Ast,required ≤ Ast,provided
    checks["flexure"] = {
        "name":      "Flexure — Steel Area (IS 456:2000 Cl. 34.2.3)",
        "shortName": "Flexure",
        "required":  ast_req,
        "provided":  ast_prov,
        "unit":      "mm²",
        "comparator": "≥",
        "status":    "SAFE" if ast_prov >= ast_req else "UNSAFE",
    }

    # ── CHECK 5: Minimum Steel (Reinforcement) ────────────────────────────
    # IS 456:2000 Cl. 34.5 → slab-type treatment (Cl. 26.5.2.1)
    ast_min = (STEEL_PERCENT_MIN_FOOTING / 100) * length * d
    checks["minimumSteel"] = {
        "name":      f"Minimum Steel (IS 456:2000 Cl. 34.5, {STEEL_PERCENT_MIN_FOOTING}% of b×d)",
        "shortName": "Minimum Steel",
        "required":  ast_min,
        "provided":  ast_prov,
        "unit":      "mm²",
        "comparator": "≥",
        "status":    "SAFE" if ast_prov >= ast_min else "UNSAFE",
    }

    # ── CHECK 6: Maximum Steel (Reinforcement) ────────────────────────────
    ast_max = (STEEL_PERCENT_MAX_FOOTING / 100) * length * d
    checks["maximumSteel"] = {
        "name":      f"Maximum Steel (IS 456:2000 Cl. 34.5, {STEEL_PERCENT_MAX_FOOTING}% of b×d)",
        "shortName": "Maximum Steel",
        "required":  ast_max,
        "provided":  ast_prov,
        "unit":      "mm²",
        "comparator": "≤",
        "status":    "SAFE" if ast_prov <= ast_max else "UNSAFE",
    }

    # ── CHECK 7: Bar Spacing (Detailing) ──────────────────────────────────
    # Max spacing = lesser of 3d or 300 mm (IS 456:2000 Cl. 26.3.3(b))
    max_spacing = min(3 * d, 300)
    checks["barSpacing"] = {
        "name":      "Bar Spacing (IS 456:2000 Cl. 26.3.3(b), lesser of 3d or 300 mm)",
        "shortName": "Bar Spacing",
        "required":  max_spacing,
        "provided":  spacing,
        "unit":      "mm",
        "comparator": "≤",
        "status":    "SAFE" if spacing <= max_spacing else "DETAILING REQUIRED",
    }

    # ── CHECK 8: Development Length (Detailing) ───────────────────────────
    # Available straight length = overhang − end cover (IS 456:2000 Cl. 26.2.1)
    ld_required  = get_development_length(fck, fy, bar_dia)
    ld_available = overhang - cover   # straight run from column face to bar end
    checks["developmentLength"] = {
        "name":      "Development Length (IS 456:2000 Cl. 26.2.1)",
        "shortName": "Dev. Length",
        "required":  ld_required,
        "provided":  ld_available,
        "unit":      "mm",
        "comparator": "≥",
        "status":    "SAFE" if ld_available >= ld_required else "DETAILING REQUIRED",
        "note": (
            f"Available straight length ({ld_available:.0f} mm) is less than Ld "
            f"({ld_required:.0f} mm). Consider a bend/hook anchorage or increase "
            "footing projection."
        ) if ld_available < ld_required else None,
    }

    result["checks"] = checks

    # ── F1B: Verdict categories + overall verdict ─────────────────────────
    result["verdictBreakdown"] = _build_verdict_breakdown(checks)
    result["verdict"], result["verdictReason"] = _compute_verdict(checks)

    # ── F1C: Utilization engine ────────────────────────────────────────────
    result["utilization"] = _compute_utilization(checks)

    # ── F2: Design Driver ──────────────────────────────────────────────────
    # Which single check is governing the design (closest to/furthest past
    # its limit) -- see _compute_design_driver for the direction-aware
    # margin-ratio logic. Depends on F0's fix: before it, developmentLength
    # could never correctly win or lose this comparison since its ratio was
    # inverted.
    result["designDriver"] = _compute_design_driver(checks)

    # ── F3: Capacity Classification ────────────────────────────────────────
    # Band every utilization ratio already computed above into the same
    # 5-tier engineering-risk label Column uses (Overdesigned/Conservative/
    # Efficient/Highly Utilized/Near Limit) -- pure classification of a
    # number already computed, no new engineering calculation. This must
    # run *before* _compute_criticality_ranking (P9.7 fix) so the ranking
    # entries below can carry the classification each check already has,
    # instead of building the ranking off pre-classification snapshots.
    for entry in result["utilization"].values():
        entry["classification"] = _classify_capacity_utilization(entry["ratio"])

    # ── F1C: Criticality ranking (built after classification above) ───────
    result["criticalityRanking"] = _compute_criticality_ranking(result["utilization"])

    # ── F4: Reinforcement Efficiency Classification ────────────────────────
    # Ast,required / Ast,provided for the flexure check, banded the same
    # way as Column's reinforcementEfficiency, plus the same "governing by
    # minimum steel" flag (provided clamps to exactly the code minimum
    # while load-driven demand falls short of it) -- main.py narrates this
    # as "Governed by Minimum Steel" instead of a bare efficiency band.
    flexure_check = checks["flexure"]
    reinf_required = flexure_check["required"]
    reinf_provided = flexure_check["provided"]
    reinforcement_ratio_pct = (
        (reinf_required / reinf_provided * 100) if reinf_provided else 0.0
    )
    ast_min = checks["minimumSteel"]["required"]
    governing_by_minimum_steel = (
        abs(reinf_provided - ast_min) < 1e-6 and reinf_required < ast_min
    )

    # P9.11: Steel Efficiency ambiguity fix. reinforcement_ratio_pct above is
    # required-vs-provided against FLEXURAL demand only, so it can read
    # "Excellent" (provided closely matches flexure's ask) even when the
    # minimumSteel check has separately failed (provided is below the IS 456
    # code minimum) -- e.g. verdict UNSAFE, Minimum Steel FAIL, yet Steel
    # Efficiency "Excellent". Both numbers are individually correct, but
    # showing "Excellent" right next to an UNSAFE verdict reads as a
    # contradiction to an engineer skimming the report. When minimumSteel
    # has actually failed (not just governed-by-minimum, which is a normal,
    # non-failing pattern), the classification is overridden to name the
    # deficiency instead of banding the (still mathematically valid, but
    # misleading-in-context) efficiency percentage.
    minimum_steel_deficient = checks["minimumSteel"]["status"] == "UNSAFE"
    if minimum_steel_deficient:
        reinf_classification = "Minimum Steel Deficiency"
    else:
        reinf_classification = _classify_reinforcement_efficiency(reinforcement_ratio_pct)

    result["reinforcementEfficiency"] = {
        "required": reinf_required,
        "provided": reinf_provided,
        "ratio": reinforcement_ratio_pct,
        "classification": reinf_classification,
        "governingByMinimumSteel": governing_by_minimum_steel,
        "minimumSteelDeficient": minimum_steel_deficient,
    }

    # ── F7A: Reinforcement Optimizer ────────────────────────────────────────
    # Runs the existing generic optimize_reinforcement() engine
    # (reinforcement_optimizer.py) against this footing's true governing
    # steel demand and detailing limit, surfacing alternative bar
    # diameter/spacing combinations the engineer could choose instead of
    # whatever single barDia was selected for the "as designed" arrangement
    # above. Same role and placement as Column's barArrangementOptimizer
    # (column_design.py Sprint 3.0): attached here, in the calc module, not
    # called from main.py -- main.py only renders result["reinforcement
    # Optimizer"], it does not decide what to search for or how to rank
    # results. This does not change the design actually computed above.
    #
    # F7A deliberately reuses optimize_reinforcement() unmodified rather
    # than writing a footing-specific search: footing reinforcement is a
    # wide strip under a *maximum* spacing limit (IS 456 Cl. 26.3.3(b)),
    # the exact shape optimize_reinforcement() already searches (unlike
    # beam_design's select_beam_bars/select_column_bars, which enforce a
    # *minimum* clear spacing inside a narrow fixed width -- the opposite
    # constraint). If real use against this footing module surfaces a gap
    # (e.g. multi-layer footing reinforcement, two-way distribution-steel
    # search), that's F7B -- specialize once a shortcoming is observed,
    # not before.
    #
    # Demand passed in is the *governing* Ast -- max(flexure demand,
    # minimum-steel requirement) -- not just the flexure-only figure,
    # since whichever one actually controls the provided steel is the
    # real target an alternative bar arrangement needs to meet. Mirrors
    # governing_by_minimum_steel just above, which already determines
    # whether minimum steel is the binding constraint.
    governing_ast = max(reinf_required, ast_min)
    result["reinforcementOptimizer"] = optimize_reinforcement(
        governing_ast, max_spacing, length / 1000  # optimize_reinforcement expects width in metres
    )

    # Phase D: add the six common schema keys (additive -- no existing keys removed)
    standardize_result(result, "footing")

    return result


# ---------------------------------------------------------------------------
# F1B helpers: verdict categories and overall verdict
# ---------------------------------------------------------------------------
def _build_verdict_breakdown(checks):
    """Three-category (Capacity / Reinforcement / Detailing) SAFE /
    DETAILING REQUIRED / UNSAFE breakdown — same aggregation rule as
    Column's _build_verdict_breakdown."""
    categories = [
        ("Capacity",       _CAPACITY_CHECK_KEYS),
        ("Reinforcement",  _REINFORCEMENT_CHECK_KEYS),
        ("Detailing",      _DETAILING_CHECK_KEYS),
    ]
    breakdown = []
    for label, keys in categories:
        relevant = [checks[k] for k in keys if k in checks]
        if not relevant:
            continue
        statuses = {c["status"] for c in relevant}
        if "UNSAFE" in statuses:
            status = "UNSAFE"
        elif "DETAILING REQUIRED" in statuses:
            status = "DETAILING REQUIRED"
        else:
            status = "SAFE"
        breakdown.append({"label": label, "status": status})
    return breakdown


def _compute_verdict(checks):
    """Overall verdict + one-sentence reason.
    Priority: UNSAFE > DETAILING REQUIRED > SAFE (same as Column/Beam/Slab).
    Strength failures (Capacity + Reinforcement checks) → UNSAFE.
    Detailing failures → DETAILING REQUIRED.
    """
    unsafe    = [_STRENGTH_LABELS[k] for k in _STRENGTH_CHECK_KEYS
                 if checks.get(k, {}).get("status") == "UNSAFE"]
    detailing = [_DETAILING_LABELS[k] for k in _DETAILING_CHECK_KEYS
                 if checks.get(k, {}).get("status") == "DETAILING REQUIRED"]

    if unsafe:
        if len(unsafe) == 1:
            reason = f"Footing fails the {unsafe[0]} check."
        else:
            reason = f"Footing fails {', '.join(unsafe[:-1])}, and {unsafe[-1]} checks."
        return "UNSAFE", reason

    if detailing:
        if len(detailing) == 1:
            reason = f"{detailing[0].capitalize()} requires detailing review."
        else:
            reason = f"{', '.join(d.capitalize() for d in detailing[:-1])}, and {detailing[-1]} require detailing review."
        return "DETAILING REQUIRED", reason

    return "SAFE", "All capacity, reinforcement, and detailing checks satisfied."


# ---------------------------------------------------------------------------
# F1C helpers: utilization ratios and criticality ranking
# ---------------------------------------------------------------------------
def _compute_utilization(checks):
    """Demand/capacity utilization ratio (0–1+) for each check, keyed by
    check key. A ratio of 1.0 means the check is exactly at its limit;
    > 1.0 means failure. Direction is per _UTILIZATION_DIRECTION so that
    all ratios are consistent (→ 1.0 = more critical).

    Returned dict also carries a percentage string for display convenience.
    """
    util = {}
    for key, direction in _UTILIZATION_DIRECTION.items():
        check = checks.get(key)
        if not check:
            continue
        req  = check.get("required")
        prov = check.get("provided")
        if not isinstance(req, (int, float)) or not isinstance(prov, (int, float)):
            continue

        if direction == "demand_over_capacity":
            # demand = provided, capacity = required  (lower is safer)
            ratio = (prov / req) if req else 0.0
        elif direction == "capacity_over_demand":
            # demand = required, capacity = provided  (higher provided = safer)
            ratio = (req / prov) if prov else 0.0
        elif direction == "provided_over_limit":
            # provided approaching/exceeding the limit → unsafe
            ratio = (prov / req) if req else 0.0
        else:
            ratio = 0.0

        util[key] = {
            "ratio":   ratio,
            "percent": f"{ratio * 100:.1f}%",
            "label":   check.get("shortName", check["name"]),
            "status":  check["status"],
        }
    return util


def _compute_criticality_ranking(utilization):
    """Sort checks by severity first, utilization ratio second (F2.1) --
    returns a list of dicts with label / percent / status / classification
    in descending criticality order.

    F2.1: before this, sorting was by raw utilization ratio alone, so a
    DETAILING REQUIRED check with a large ratio (e.g. Bar Spacing well
    past its limit) could rank #1 ahead of a genuinely UNSAFE check
    elsewhere (e.g. Minimum Steel) with a smaller ratio. That produced a
    "Governing Check" that didn't match the actual most-severe failure --
    correct verdict, misleading callout. Same _severity_sort_key used by
    _compute_design_driver so the two never disagree about which check is
    #1 (build_footing_size_advisor's _f8_governing_check already assumes
    they match).

    This is the footing-specific "Design Driver" seed: F2 formalised it
    into a named Design Driver with recommendations; here it surfaces the
    full ranking for the Summary Card and PDF.

    P9.7: callers (e.g. the PDF report's Criticality Ranking table)
    display a Classification column per ranked check, so this must carry
    the "classification" label already computed onto each utilization
    entry (F3) through to the ranking. The "N/A" default only applies if
    this is ever called before F3 has run -- under design_footing()'s own
    ordering, every entry already has a classification by this point.
    """
    ranked = sorted(
        utilization.values(),
        key=lambda u: _severity_sort_key(u["status"], u["ratio"]),
        reverse=True,
    )
    return [
        {
            "label":  u["label"],
            "ratio":  u["ratio"],
            "percent": u["percent"],
            "status": u["status"],
            "classification": u.get("classification", "N/A"),
        }
        for u in ranked
    ]


# ---------------------------------------------------------------------------
# F8.4 — Automatic Alternative Footing Generator
# F8.5 — Economic Ranking
# ---------------------------------------------------------------------------
# generate_footing_alternatives() runs the same depth-iteration engine as
# design_footing() for a sweep of candidate plan sizes around the current
# design, returning only code-compliant alternatives (all 8 checks SAFE or
# DETAILING REQUIRED — never UNSAFE).  Each alternative carries the same
# structural quantities as a full design result so main.py can render them
# without re-running any calculations.
#
# F8.5 ranks the alternatives by three objectives:
#   Economy     → lowest concrete volume
#   Balance     → best harmonic mean of bearing / steel / shear utilization
#   Performance → highest bearing utilization (most efficient use of SBC)
#
# The current design is always included in the pool as a baseline so the
# engineer can compare directly.
# ---------------------------------------------------------------------------

_REBAR_DENSITY_KG_M3 = 7850.0          # kg/m³ — standard for IS rebar
_REBAR_ELASTIC_MODULUS = 200_000.0     # MPa (not used here, for reference)


def _steel_weight_kg(ast_provided_mm2, length_mm, bar_dia_mm):
    """Estimate total steel weight for EW reinforcement in both directions.

    ast_provided_mm2 is the area per metre width of the footing strip.
    The footing has two-way EW reinforcement, so the same arrangement
    runs in both plan directions across the full length.
    """
    # bars per direction: total area needed = ast_provided * length / 1000 (mm²)
    # but ast_provided is already total area for the full strip, so volume
    # = (ast_provided mm²) * (length mm) / 1e6  m³ per direction × 2
    vol_m3 = 2 * (ast_provided_mm2 * 1e-6) * (length_mm * 1e-3)
    return vol_m3 * _REBAR_DENSITY_KG_M3


def _concrete_volume_m3(length_mm, depth_mm):
    return (length_mm / 1000) ** 2 * (depth_mm / 1000)


def _alternative_verdict(checks):
    """Return True iff the alternative is acceptable (no UNSAFE check)."""
    for chk in checks.values():
        if chk.get("status") == "UNSAFE":
            return False
    return True


def _design_one_alternative(side_mm, input_dict):
    """Run the full depth-iteration + check engine for a fixed plan side.

    Returns a result dict on the same schema as design_footing(), or None
    if the configuration cannot be made safe within the depth cap.

    side_mm must be a multiple of 100.  All other inputs come from input_dict.
    """
    # Resolve loads using the same logic as design_footing
    if "serviceLoad" in input_dict or "ultimateLoad" in input_dict:
        column_service   = input_dict["serviceLoad"]
        ultimate_load    = input_dict["ultimateLoad"]
        service_includes = input_dict.get("serviceIncludes", False)
        self_weight_pct  = input_dict.get("selfWeightPct", 10)
        service_load     = column_service if service_includes \
                           else column_service * (1 + self_weight_pct / 100)
    else:
        pu            = input_dict["pu"]
        ultimate_load = pu
        service_load  = pu / 1.5

    sbc      = input_dict["sbc"]
    fck      = input_dict["fck"]
    fy       = input_dict["fy"]
    cover    = input_dict["cover"]
    bar_dia  = input_dict["barDia"]
    column_b = input_dict["columnB"]
    column_d = input_dict["columnD"]

    length = side_mm
    width  = side_mm
    area   = length * width

    bearing_pressure_service  = (service_load  * 1000) / area   # N/mm²
    bearing_pressure_ultimate = (ultimate_load * 1000) / area   # N/mm²

    if bearing_pressure_service > sbc:
        return None                              # plan too small — bearing fails

    overhang = (length - column_b) / 2
    if overhang <= 0:
        return None                              # column wider than footing

    mu = (bearing_pressure_ultimate * overhang**2 * length) / (2e6)   # kNm

    depth           = 450
    depth_increment = 50
    max_depth       = 2500
    trial           = None

    while depth <= max_depth:
        trial = _evaluate_depth(
            depth, cover, bar_dia, mu, fck, fy, length,
            bearing_pressure_ultimate, overhang, ultimate_load, column_b, column_d,
        )
        if trial["flexure_ok"] and trial["oneway_ok"] and trial["punching_ok"]:
            break
        depth += depth_increment
    else:
        depth = max_depth
        trial = _evaluate_depth(
            depth, cover, bar_dia, mu, fck, fy, length,
            bearing_pressure_ultimate, overhang, ultimate_load, column_b, column_d,
        )

    result = {
        "loads": {
            "serviceLoad":  service_load,
            "ultimateLoad": ultimate_load,
        },
        "sizing": {
            "selectedLength":         length,
            "selectedWidth":          width,
            "bearingPressureService": bearing_pressure_service,
        },
        "structural": {
            "bearingPressureUlt": bearing_pressure_ultimate,
            "overhang":           overhang,
            "momentMu":           mu,
        },
        "length":          length,
        "width":           width,
        "depth":           depth,
        "area":            area,
        "bearingPressure": bearing_pressure_service,
        "astRequired":     trial["ast_required"],
        "astProvided":     trial["ast_provided"],
        "spacing":         trial["spacing"],
        "overhang":        overhang,
        "d":               trial["d"],
        "checks":          {},
        "verdict":         "SAFE",
        "verdictReason":   "",
        "verdictBreakdown": [],
        "utilization":     {},
        "criticalityRanking": [],
    }

    _input = dict(input_dict)
    _input["_bearingPressureServ"] = bearing_pressure_service
    _input["_bearingPressureUlt"]  = bearing_pressure_ultimate
    _input["_serviceLoad"]         = service_load
    _input["_ultimateLoad"]        = ultimate_load

    result = _run_footing_checks(_input, result, trial)

    # Reject anything with an UNSAFE check
    if not _alternative_verdict(result["checks"]):
        return None

    return result


def _f85_score(result, bearing_weight=0.4, shear_weight=0.3, steel_weight=0.3):
    """F8.5 balance score: harmonic-mean-style average of utilization ratios
    for the three most structurally meaningful checks.  Closer to 1.0 = better
    use of material while still safe.

    bearing_weight + shear_weight + steel_weight must sum to 1.0.
    """
    util = result.get("utilization", {})
    bearing = util.get("bearingPressure", {}).get("ratio", 0.0)
    shear   = max(
        util.get("oneWayShear",   {}).get("ratio", 0.0),
        util.get("punchingShear", {}).get("ratio", 0.0),
    )
    steel   = util.get("flexure", {}).get("ratio", 0.0)
    return bearing_weight * bearing + shear_weight * shear + steel_weight * steel


def generate_footing_alternatives(input_dict, current_result):
    """F8.4 + F8.5: generate and rank alternative footing configurations.

    Sweeps plan sizes from (current_side − 4 steps) to (current_side + 4 steps)
    in 100 mm increments, runs the full structural check engine at each size,
    and keeps only code-compliant configurations (no UNSAFE checks).

    The current design is always included in the pool (tagged as the baseline).

    F8.5 adds:
        economy_rank     → index when sorted by concrete volume (ascending)
        balance_rank     → index when sorted by balance score (descending)
        performance_rank → index when sorted by bearing utilization (descending)

    Returns a dict:
        {
          "alternatives": [result_dict, ...],   # all compliant configs incl. current
          "bestEconomy":     result_dict | None,
          "bestBalance":     result_dict | None,
          "bestPerformance": result_dict | None,
          "current":         result_dict,        # always the current design
        }
    """
    current_side = current_result["length"]   # square footing, length == width

    # Candidate sides: sweep ±400 mm in 100 mm steps, always include current
    step     = 100
    n_steps  = 4
    min_side = current_side - n_steps * step
    max_side = current_side + n_steps * step

    seen_sides = set()
    candidates = []

    for side in range(min_side, max_side + step, step):
        if side <= 0 or side in seen_sides:
            continue
        seen_sides.add(side)

        if side == current_side:
            # Tag current design as baseline — no need to re-run
            alt = dict(current_result)
            alt["_isCurrent"] = True
        else:
            alt = _design_one_alternative(side, input_dict)
            if alt is None:
                continue
            alt["_isCurrent"] = False

        # Attach economy metrics used for F8.5 ranking
        alt["_concreteVolume"] = _concrete_volume_m3(alt["length"], alt["depth"])
        alt["_steelWeight"]    = _steel_weight_kg(
            alt["astProvided"], alt["length"], input_dict["barDia"]
        )
        alt["_balanceScore"]   = _f85_score(alt)
        alt["_bearingUtil"]    = (
            alt.get("utilization", {})
               .get("bearingPressure", {})
               .get("ratio", 0.0)
        )
        candidates.append(alt)

    if not candidates:
        return {
            "alternatives":   [],
            "bestEconomy":    None,
            "bestBalance":    None,
            "bestPerformance":None,
            "current":        current_result,
        }

    # F8.5: rank by each objective
    by_economy     = sorted(candidates, key=lambda a: a["_concreteVolume"])
    by_balance     = sorted(candidates, key=lambda a: a["_balanceScore"], reverse=True)
    by_performance = sorted(candidates, key=lambda a: a["_bearingUtil"],  reverse=True)

    # Attach rank positions (1-based) for display
    for rank_list, attr in [
        (by_economy,     "_economyRank"),
        (by_balance,     "_balanceRank"),
        (by_performance, "_performanceRank"),
    ]:
        for i, alt in enumerate(rank_list, start=1):
            alt[attr] = i

    # Sort final list by plan size for display
    candidates.sort(key=lambda a: a["length"])

    return {
        "alternatives":    candidates,
        "bestEconomy":     by_economy[0],
        "bestBalance":     by_balance[0],
        "bestPerformance": by_performance[0],
        "current":         current_result,
    }
