"""
column_design.py
Column Design Module per IS 456:2000
Handles short tied column design only (V1 scope)
Direct port of server/core/columnDesign.ts

Column 2.0 Sprint 1: brings the verdict/checks architecture in line with
Beam and Slab -- SAFE / DETAILING REQUIRED / UNSAFE status vocabulary,
a per-category verdict breakdown, and capacity utilization -- on top of
the existing short-tied-column calculation engine (unchanged from V1).
Two checks were added: Minimum Bar Count (IS 456 Cl. 26.5.3.1) and Tie
Diameter (IS 456 Cl. 26.5.3.2(c)(ii)), since neither the longitudinal bar
count nor the user-supplied tie diameter was being checked against the
code minimum before.

Column 2.0 Sprint 1.5: splits the verdict breakdown from two categories
into three (Capacity / Reinforcement / Detailing -- see
_build_verdict_breakdown) for finer diagnostics, and exposes a
"barArrangement" field on the result so a future Bar Arrangement
Optimizer (Sprint 3) can replace the single-diameter ceil() calc without
the UI needing to change shape.

Same philosophy as Beam and Slab throughout: a detailing-only shortfall
(tie spacing, tie diameter, bar count) is reported as DETAILING REQUIRED,
never a structural UNSAFE/FAIL -- the column itself is not unsafe, only
its detailing needs an engineer's review. Engineering Notes (Sprint 1.5)
live in main.py (build_column_notes), same convention as
build_beam_notes / build_slab_notes -- pure presentation over fields this
module computes, not a column_design.py concern.

NOT yet implemented (Column 2.0 Sprint 3, see the upgrade plan):
Bar Arrangement Review (alternative bar combinations via
reinforcement_optimizer) and a Recommendation Engine for the geometric
Bar Fit Review added in Sprint 2.2.

Column 2.0 Sprint 3.1: re-scores the Sprint 3.0 Bar Arrangement Optimizer
to match how a practicing Indian structural engineer actually picks a
column bar arrangement, not just whichever combination wastes the least
steel. Sprint 3.0's score was 50% steel efficiency / 30% bar fit / 20%
bar count -- efficiency-dominant enough that e.g. "8-8mm" could outrank
"4-16mm" purely on having less excess area, even though no engineer
would tie eight 8 mm bars into a column when four 16 mm bars do the same
job far more easily. Sprint 3.1 reweights this to 35% constructability
(bar count + symmetry) / 25% steel efficiency / 20% bar fit / 10%
diameter preference / 10% market availability (see
BAR_DIAMETER_PREFERENCE_SCORE / BAR_DIAMETER_MARKET_SCORE in
constants.py), adds several practical hard rules on top of the score
(_generate_bar_arrangement_candidates / select_column_bars): bar counts
above 12 are heavily penalized and above 16 severely penalized; bars
below 12 mm are only ever recommended when no compliant 12 mm+
alternative exists; and each diameter is now tried at a small spread of
bar counts (not just the bare-minimum count) so options like "6-12mm" or
"8-16mm" are genuinely considered, not just the single leanest count per
diameter.

Column 2.0 Sprint 2.2: replaces barArrangementFeasibility's Sprint 2.1
numBars > 12 heuristic with a real IS 456 Cl. 26.3.2 clear-spacing
geometric check (see _compute_bar_fit / the "barFit" result field),
fixes the Design Driver's barArrangementFeasibility direction and
excludes the tautological tieSpacing check from driver candidacy (see
_DESIGN_DRIVER_DIRECTION), and exposes a Capacity Composition
(concrete/steel % split) and Reinforcement Efficiency (provided/required
ratio + governing reason) view -- both pure derivations of fields this
module already computes, surfaced in main.py rather than recalculated
there.
"""

import math
from enum import Enum

from constants import (
    VALID_BAR_DIAMETERS,
    BAR_DIAMETER_PREFERENCE_SCORE,
    BAR_DIAMETER_MARKET_SCORE,
    PREFERRED_COLUMN_DIMENSIONS,
)
from validation import validate_column_input, validate_spiral_column_input, validate_long_column_inputs
from column_slenderness import compute_slenderness, build_slenderness_checks
from decision_state    import DecisionState
from schema            import standardize_result


# ── Column type / classification enums ────────────────────────────────────
class ColumnType(Enum):
    """Transverse reinforcement type — determines which design path runs."""
    TIED   = "tied"
    SPIRAL = "spiral"

class ColumnClassification(Enum):
    """Slenderness classification per IS 456 Cl. 25.1.2.
    Always engine-computed from le/D and le/b; never trusted from UI input.
    """
    SHORT = "Short"
    LONG  = "Long"

def _design_path(col_type: ColumnType, classification: ColumnClassification) -> str:
    """Return a human-readable design path label combining type + classification.

    Used in result["designPath"] so the UI, reports, and tests all reference
    the same single authoritative string rather than inferring it from two
    separate fields.

    Example: ColumnType.TIED + ColumnClassification.LONG → "Long Tied"
    """
    return f"{classification.value} {col_type.value.capitalize()}"


# Bar Fit Review (Sprint 2.2): real geometric clear-spacing check for the
# longitudinal bars around the column periphery, replacing the old
# numBars > 12 constructability heuristic that barArrangementFeasibility
# used (its own docstring flagged that placeholder; this is the real
# check it deferred to "Sprint 3"). Same minimum clear-spacing clause
# beam_design's select_beam_bars already applies, IS 456 Cl. 26.3.2:
# clear spacing >= max(bar dia, 25 mm, aggregate size + 5 mm) -- 20 mm
# aggregate, same practical default used there, so the two modules agree.
#
# Bars are assumed evenly distributed around the rectangular tie
# periphery, measured through bar centres (cover + tie diameter + half
# the bar diameter in from each face on every side) -- this is how
# longitudinal bars are actually detailed in a tied column, not just a
# proxy for it.
_AGGREGATE_SIZE = 20

# Spiral Column Constants (IS 456 Cl. 26.5.3.2(a) and Cl. 26.5.3.1)
# Limits are expressed as CLEAR SPACING between successive turns of the
# helix (c = pitch - spiral_dia), as the IS 456 clause is worded:
#   25 mm  ≤  c  ≤  75 mm  (absolute limits, Cl. 26.5.3.2(a))
#   c  ≤  core_diameter / 6 (additional ceiling)
#   c  ≥  3 × spiral_dia    (minimum relative to bar size)
# The designed pitch is therefore min_pitch = min_clear + spiral_dia, etc.
_SPIRAL_MIN_CLEAR = 25        # mm: minimum clear spacing between spiral turns
_SPIRAL_MAX_CLEAR = 75        # mm: maximum clear spacing between spiral turns
_SPIRAL_MIN_DIA = 6           # mm: minimum spiral bar diameter (Cl. 26.5.3.2(a))
_MIN_BARS_CIRCULAR = 6        # IS 456 Cl. 26.5.3.1: min 6 bars for circular columns


# Capacity Utilization Classification (Sprint 4A): bands a capacity
# utilization ratio into a 5-tier engineering risk label, replacing the
# bare percentage on the Design Summary card and the Capacity Review
# panel with a plain-English read of how much headroom the column has.
# Pure classification of a number already computed (loadUtilization
# ratio) -- no new engineering calculation.
# Bands aligned with the V&V review recommendation:
#   < 50%   Conservative
#   50–80%  Good
#   80–95%  Highly Utilized
#   95–100% Near Limit
#   > 100%  Unsafe
_CAPACITY_UTILIZATION_BANDS = (
    (50.0,  "Conservative"),
    (80.0,  "Good"),
    (95.0,  "Highly Utilized"),
    (100.0, "Near Limit"),
)


def _classify_capacity_utilization(ratio):
    """ratio is demand/capacity (0.909 = 90.9% utilized). Bands:
    <50% Conservative, 50-80% Good, 80-95% Highly Utilized,
    95-100% Near Limit, >100% Unsafe.
    """
    if ratio is None:
        return "N/A"
    pct = ratio * 100
    for limit, label in _CAPACITY_UTILIZATION_BANDS:
        if pct < limit:
            return label
    if pct > 100.0:
        return "Unsafe"
    return "Near Limit"


# Reinforcement Efficiency Classification (Sprint 4A): bands the
# Ast,required / Ast,provided ratio already shown in the Reinforcement
# Review panel -- how much of the provided steel is actually doing
# structural work, versus how much is excess (often because the code
# minimum, not the load, is sizing the reinforcement). Same convention
# as capacity classification above: pure banding of an existing number,
# no new calculation.
_REINFORCEMENT_EFFICIENCY_BANDS = (
    (60.0, "Low"),
    (75.0, "Moderate"),
    (90.0, "Good"),
)


def _classify_reinforcement_efficiency(efficiency_pct):
    """efficiency_pct = astRequired / astProvided * 100. Bands:
    <60% Low, 60-75% Moderate, 75-90% Good, >90% Excellent.
    """
    for limit, label in _REINFORCEMENT_EFFICIENCY_BANDS:
        if efficiency_pct < limit:
            return label
    return "Excellent"


# Constructability Classification (Sprint 4A): replaces the as-designed
# Bar Fit status ("Excellent Fit" x5 in a row, per the Sprint 4 review,
# carries no information once geometry alone decides it for every
# practical column) with a label that also accounts for bar count and
# symmetry, the same three factors (count, congestion, symmetry) the
# Bar Arrangement Optimizer already scores candidates on (Sprint 3.1's
# _constructability_score / _congestion_score). This reuses those exact
# functions against the AS-DESIGNED arrangement rather than duplicating
# the scoring logic -- so "would a site crew find this easy to place and
# tie" is judged identically whether the bars came from the optimizer or
# from what the user actually typed in.
#
# The underlying geometric Bar Fit status/clearanceRatio (Cl. 26.3.2
# pass/fail) is unchanged and still drives barArrangementFeasibility --
# this classification is purely an additional, friendlier label for the
# summary card and does not affect any SAFE/DETAILING REQUIRED/UNSAFE
# verdict.
def _classify_constructability(num_bars, clearance_ratio):
    """Composite of _constructability_score (bar count + symmetry, 60%
    weight here) and _congestion_score (clear spacing, 40% weight) --
    a lighter-weight version of the optimizer's 5-factor score, since
    diameter preference/market availability are about WHICH diameter to
    pick, not how constructible an already-chosen arrangement is.
    Bands: >=85 Excellent, >=60 Good, else Congested.
    """
    composite = (
        _constructability_score(num_bars) * 0.6
        + _congestion_score(clearance_ratio) * 0.4
    )
    if composite >= 85:
        rating = "Excellent"
    elif composite >= 60:
        rating = "Good"
    else:
        rating = "Congested"
    return rating, composite


def _compute_bar_fit(b, d, cover, tie_dia, bar_dia, num_bars):
    """Geometric perimeter/clear-spacing fit of num_bars longitudinal bars
    of bar_dia around a b x d tied column section. Returns a dict with the
    raw geometry plus a plain-English fit status -- pure geometry, no
    code-pass/fail judgement beyond the IS 456 Cl. 26.3.2 minimum itself
    (that judgement is applied separately where this feeds the
    barArrangementFeasibility check).
    """
    core_b = max(b - 2 * cover - 2 * tie_dia - bar_dia, 0)
    core_d = max(d - 2 * cover - 2 * tie_dia - bar_dia, 0)
    perimeter = 2 * (core_b + core_d)

    min_clear_spacing = max(bar_dia, 25, _AGGREGATE_SIZE + 5)

    if num_bars > 0 and perimeter > 0:
        center_to_center = perimeter / num_bars
        available_clear_spacing = center_to_center - bar_dia
    else:
        available_clear_spacing = 0.0

    ratio = (available_clear_spacing / min_clear_spacing) if min_clear_spacing else float("inf")

    if ratio >= 2.0:
        status = "Excellent Fit"
    elif ratio >= 1.0:
        status = "Good Fit"
    else:
        status = "Congested"

    return {
        "perimeter": perimeter,
        "numBars": num_bars,
        "barDiameter": bar_dia,
        "minClearSpacing": min_clear_spacing,
        "availableClearSpacing": available_clear_spacing,
        "fits": ratio >= 1.0,
        "status": status,
        # Raw clear-spacing ratio (available / minimum), in addition to
        # the 3-bucket status above -- Sprint 3.1's optimizer scoring
        # (_congestion_score) grades congestion more finely than the
        # Excellent/Good/Congested status alone allows (Rule 5: a ratio
        # just over 1.0 is still "fits", but should score noticeably
        # worse than a comfortable 1.8). The status/fits fields are left
        # exactly as before for every other consumer (UI colors,
        # barArrangementFeasibility).
        "clearanceRatio": ratio,
    }


def _compute_circular_bar_fit(diameter, cover, spiral_dia, bar_dia, num_bars):
    """Geometric clear-spacing check for longitudinal bars evenly distributed
    around the circumference of a circular column -- analogous to
    _compute_bar_fit for rectangular tied columns, with the same IS 456
    Cl. 26.3.2 minimum clear-spacing check and the same output dict shape
    so all consumers of result["barFit"] work identically for both column
    types (verdict, driver, constructability rating, etc.).

    The longitudinal bars sit on a circle whose diameter equals:
        diameter - 2*cover - 2*spiral_dia - bar_dia
    (centroidal circle of bar centres). Centre-to-centre arc length is
    π × cage_dia / num_bars; available clear = c-to-c minus bar_dia.
    """
    cage_diameter = max(diameter - 2 * cover - 2 * spiral_dia - bar_dia, 0)
    perimeter = math.pi * cage_diameter
    min_clear_spacing = max(bar_dia, 25, _AGGREGATE_SIZE + 5)
    if num_bars > 0 and perimeter > 0:
        center_to_center = perimeter / num_bars
        available_clear_spacing = center_to_center - bar_dia
    else:
        available_clear_spacing = 0.0
    ratio = (available_clear_spacing / min_clear_spacing) if min_clear_spacing else float("inf")
    if ratio >= 2.0:
        status = "Excellent Fit"
    elif ratio >= 1.0:
        status = "Good Fit"
    else:
        status = "Congested"
    return {
        "perimeter": perimeter,
        "numBars": num_bars,
        "barDiameter": bar_dia,
        "minClearSpacing": min_clear_spacing,
        "availableClearSpacing": available_clear_spacing,
        "fits": ratio >= 1.0,
        "status": status,
        "clearanceRatio": ratio,
    }


def _design_spiral_reinforcement(core_diameter, bar_dia, spiral_dia):
    """Compute a code-compliant spiral pitch per IS 456 Cl. 26.5.3.2(a).

    IS 456 Cl. 26.5.3.2(a) limits are stated in terms of CLEAR SPACING
    between successive helix turns (c = pitch − spiral_dia):
        c  ≥  max(25 mm, 3 × spiral_dia)
        c  ≤  min(75 mm, core_diameter / 6)
    Hence pitch limits:
        min_pitch = max(25, 3*spiral_dia) + spiral_dia
        max_pitch = min(75, core_diameter/6) + spiral_dia

    Core diameter here is measured to the OUTSIDE FACE of the spiral wire
    (column_diameter − 2*cover − 2*spiral_dia), matching IS 456's
    definition and the convention in the worked example of the design note.

    The designed pitch is the midpoint of the valid range, rounded to the
    nearest 5 mm, then clamped back to [min_pitch, max_pitch]. If the core
    is too small to satisfy both bounds simultaneously (degenerate section),
    min_pitch is returned and the spiralPitch check will flag DETAILING
    REQUIRED -- the engineer can then upsize the column or reduce cover.

    Returns a dict consumed by _run_column_checks and exposed on the result
    as result["spiralDesign"].
    """
    min_clear = max(_SPIRAL_MIN_CLEAR, 3 * spiral_dia)
    max_clear_limit = core_diameter / 6 if core_diameter > 0 else 0.0
    max_clear = min(_SPIRAL_MAX_CLEAR, max_clear_limit) if max_clear_limit > 0 else _SPIRAL_MIN_CLEAR
    min_pitch = min_clear + spiral_dia
    max_pitch = max_clear + spiral_dia

    if max_pitch < min_pitch:
        # Core too small -- pitch cannot simultaneously satisfy both bounds.
        # Use min_pitch; the spiralPitch check will flag the failure so the
        # engineer sees the geometric conflict explicitly rather than silently.
        designed_pitch = min_pitch
    else:
        mid = (min_pitch + max_pitch) / 2.0
        rounded = round(mid / 5) * 5
        designed_pitch = max(min_pitch, min(max_pitch, rounded))

    return {
        "pitch": designed_pitch,
        "minPitch": min_pitch,
        "maxPitch": max_pitch,
        "minClear": min_clear,
        "maxClear": max_clear,
        "coreDiameter": core_diameter,
    }


# Bar Arrangement Optimizer (Sprint 3.0, re-scored Sprint 3.1): generates
# alternative diameter/count combinations satisfying ast_required,
# geometrically checked via the SAME _compute_bar_fit used for the single
# barFit result above (not a duplicate geometry calculation), then ranked
# by a weighted score so the "best" answer isn't just "least excess
# steel" -- it mimics what a practicing Indian structural engineer would
# actually specify, per the Sprint 3.1 design brief:
#
#   35% Constructability (bar count + symmetry)
#   25% Steel Efficiency (required / provided)
#   20% Bar Fit          (graded clear-spacing congestion)
#   10% Diameter Preference (BAR_DIAMETER_PREFERENCE_SCORE)
#   10% Market Availability (BAR_DIAMETER_MARKET_SCORE)
#
# Rule 1 (prefer 4 bars whenever possible) and Rule 3 (penalize >12 bars
# heavily, >16 severely) live in the bar-count bands below. Rule 5
# (congestion under 1.5x minimum spacing scores substantially worse) is
# _congestion_score's middle tier. Rule 2 (avoid <12 mm bars unless no
# compliant 12 mm+ alternative exists) is enforced as a hard filter in
# select_column_bars, not just a scoring nudge -- see its docstring.
_BAR_COUNT_SCORE_BANDS = (
    (4, 100),   # Excellent -- Rule 1
    (6, 95),    # Excellent
    (8, 85),    # Very Good
    (10, 65),   # Acceptable
    (12, 50),   # Acceptable -- last band before Rule 3's penalty kicks in
    (14, 20),   # Rule 3: heavy penalty beyond 12 bars
    (16, 5),    # Rule 3: heavy penalty, worsening toward 16 bars
)
# More than 16 bars falls through to Rule 3's severe penalty (score 0).


def _bar_count_score(num_bars):
    for limit, score in _BAR_COUNT_SCORE_BANDS:
        if num_bars <= limit:
            return score
    return 0  # Rule 3: severe penalty beyond 16 bars


def _symmetry_score(num_bars):
    """Bar counts in multiples of 4 split evenly across all four faces of
    a rectangular/square column -- the layout an Indian site crew expects
    and ties fastest. Merely-even counts (6, 10, 14...) are still
    buildable (two faces carry an extra bar each) but a notch less
    standard, hence the smaller score rather than a hard rejection.
    """
    return 100 if num_bars % 4 == 0 else 75


def _constructability_score(num_bars):
    """Constructability (35% of total score): how easy this arrangement
    is to place, tie, inspect and concrete -- overwhelmingly a function of
    how many bars there are (Rule 1 / Rule 3), with a smaller allowance
    for how evenly they distribute around the section.
    """
    return 0.8 * _bar_count_score(num_bars) + 0.2 * _symmetry_score(num_bars)


def _congestion_score(clearance_ratio):
    """Graded constructability penalty for tight bar spacing (Rule 5),
    finer than the 3-bucket Excellent/Good/Congested status _compute_bar_fit
    exposes elsewhere: a ratio just over the Cl. 26.3.2 minimum (1.0) still
    technically "fits" but is materially harder to place than a comfortable
    one, so it should score well below a ratio at or beyond 1.5x minimum,
    not get lumped in with it under one "Good Fit" bucket.
    """
    if clearance_ratio >= 2.0:
        return 100
    if clearance_ratio >= 1.5:
        return 75
    if clearance_ratio >= 1.0:
        return 35
    return 0


def _generate_bar_arrangement_candidates(b, d, cover, tie_dia, ast_required,
                                          min_bar_count=4, max_bar_count=16,
                                          _bar_fit_fn=None):
    """For every valid bar diameter, try a small spread of even bar counts
    (IS 456 detailing practice -- bars placed symmetrically, so odd counts
    are excluded rather than producing an unbuildable arrangement) that
    satisfy ast_required, evaluate each one's geometric fit via
    _compute_bar_fit, and score it. Trying several counts per diameter
    (not just the bare-minimum one) matters: the leanest count at a given
    diameter isn't always the most constructible choice at that diameter
    -- e.g. 6-12mm or 8-12mm can legitimately out-score 4-12mm once
    spacing/symmetry are weighed in, the same way an engineer would
    actually compare a couple of practical options before settling on one.
    Returns ALL candidates (including Congested ones) sorted best-first;
    callers decide whether to filter or just flag the bad ones --
    filtering happens in the caller, not here, so this function's output
    is a complete, inspectable record of every diameter/count considered
    and why it scored the way it did.

    _bar_fit_fn: optional callable(bar_dia, num_bars) -> fit_dict. When
    provided it replaces the default _compute_bar_fit(b, d, ...) call --
    used by select_spiral_column_bars to inject _compute_circular_bar_fit
    without duplicating the scoring loop. Default (None) uses rectangular
    geometry, preserving the existing tied-column behaviour exactly.
    """
    candidates = []
    for dia in VALID_BAR_DIAMETERS:
        area_bar = (math.pi / 4) * dia**2
        if not area_bar:
            continue

        raw_count = math.ceil(ast_required / area_bar) if ast_required > 0 else 0
        # Round up to the next even number (symmetric placement) and
        # enforce the code minimum bar count -- same min_bar_count IS 456
        # Cl. 26.5.3.1 floor _run_column_checks already applies.
        min_count = max(min_bar_count, raw_count + (raw_count % 2))

        if min_count > max_bar_count:
            # Even the leanest arrangement at this diameter already
            # breaks Rule 3's practical bar-count ceiling -- still record
            # it once (so the candidate list stays a complete record of
            # every diameter considered), but there's no point trying
            # even-larger counts at this diameter; they'd only score worse.
            counts_to_try = [min_count]
        else:
            # A few counts above the bare minimum, capped at max_bar_count.
            counts_to_try = list(range(min_count, min(max_bar_count, min_count + 6) + 1, 2))

        for num_bars in counts_to_try:
            ast_provided = num_bars * area_bar
            fit = _bar_fit_fn(dia, num_bars) if _bar_fit_fn is not None else _compute_bar_fit(b, d, cover, tie_dia, dia, num_bars)

            # Steel Efficiency = ast_required / ast_provided (closer to 1.0
            # = less wasted steel). Guard against ast_required == 0
            # (concrete alone sufficient -- every candidate is then
            # "infinitely efficient" by the raw ratio, which is
            # meaningless; treat that case as 100% so it doesn't distort
            # ranking toward the smallest bar count for the wrong reason).
            efficiency = (ast_required / ast_provided) if ast_provided and ast_required > 0 else 1.0

            constructability_score = _constructability_score(num_bars)
            bar_fit_score = _congestion_score(fit["clearanceRatio"])
            diameter_preference_score = BAR_DIAMETER_PREFERENCE_SCORE.get(dia, 0)
            market_availability_score = BAR_DIAMETER_MARKET_SCORE.get(dia, 0)

            score = (
                constructability_score * 0.35
                + (efficiency * 100) * 0.25
                + bar_fit_score * 0.20
                + diameter_preference_score * 0.10
                + market_availability_score * 0.10
            )

            candidates.append({
                "barDiameter": dia,
                "numBars": num_bars,
                "astProvided": ast_provided,
                "steelEfficiency": efficiency,
                "fit": fit,
                "constructabilityScore": constructability_score,
                "diameterPreferenceScore": diameter_preference_score,
                "marketAvailabilityScore": market_availability_score,
                "score": score,
            })

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def select_column_bars(b, d, cover, tie_dia, ast_required, min_bar_count=4, max_alternatives=10):
    """Sprint 3.0 entry point (re-scored Sprint 3.1): returns
    (recommended, alternatives) where alternatives is the top-scoring
    slice of the full candidate list (so the UI shows a focused,
    genuinely-practical shortlist rather than every diameter/count
    combination considered), and recommended is picked from within it
    subject to two hard rules layered on top of the score:

    - Never recommend a Congested arrangement (status == "Congested") --
      a structurally infeasible recommendation is worse than none.
    - Rule 2: bars below 12 mm are only ever recommended when no
      compliant (non-Congested) 12 mm+ alternative exists. This is a hard
      preference, not merely a scoring nudge -- the design brief is
      explicit that sub-12mm longitudinal bars should be a last resort,
      not just a lower-scoring option that could still win on a close
      call. They remain visible in `alternatives` either way, just never
      promoted to the top slot while a 12 mm+ option is available.

    If every candidate is Congested (a genuinely undersized section),
    recommended falls back to the highest-scoring candidate anyway --
    returning None here would just push the problem onto the caller with
    less information; the existing barArrangementFeasibility check (fed
    from the single "as designed" arrangement, not this optimizer) is
    what actually flags that condition as DETAILING REQUIRED.
    """
    candidates = _generate_bar_arrangement_candidates(b, d, cover, tie_dia, ast_required, min_bar_count)
    fitting = [c for c in candidates if c["fit"]["status"] != "Congested"]

    has_12plus_fitting = any(c["barDiameter"] >= 12 for c in fitting)
    preferred_pool = [c for c in fitting if c["barDiameter"] >= 12] if has_12plus_fitting else fitting

    if preferred_pool:
        recommended = preferred_pool[0]
    elif fitting:
        recommended = fitting[0]
    elif candidates:
        recommended = candidates[0]
    else:
        recommended = None

    alternatives = candidates[:max_alternatives]
    if recommended is not None and not any(c is recommended for c in alternatives):
        # Rule 2 can promote a candidate that didn't make the top
        # max_alternatives slice by raw score (e.g. a 12mm option just
        # outside it, over an 8mm option that scored marginally higher) --
        # make sure the recommendation is always visible among the
        # alternatives shown, not silently absent from its own shortlist.
        alternatives = [recommended] + alternatives[:max_alternatives - 1]

    return recommended, alternatives


def select_spiral_column_bars(diameter, cover, spiral_dia, ast_required,
                               min_bar_count=6, max_alternatives=10):
    """Bar arrangement optimizer for circular (spiral) columns. Identical
    scoring to select_column_bars -- same five-factor weighted score, same
    Rules 1-5, same 12 mm+ preference -- but uses _compute_circular_bar_fit
    for the geometry check instead of the rectangular _compute_bar_fit, and
    enforces a 6-bar minimum (IS 456 Cl. 26.5.3.1, circular columns).

    Achieved by passing a circular-geometry callback to the shared
    _generate_bar_arrangement_candidates loop rather than duplicating it.
    """
    circular_fit_fn = lambda dia, n: _compute_circular_bar_fit(diameter, cover, spiral_dia, dia, n)
    candidates = _generate_bar_arrangement_candidates(
        None, None, cover, spiral_dia, ast_required,
        min_bar_count=min_bar_count, _bar_fit_fn=circular_fit_fn,
    )

    fitting = [c for c in candidates if c["fit"]["status"] != "Congested"]
    has_12plus_fitting = any(c["barDiameter"] >= 12 for c in fitting)
    preferred_pool = [c for c in fitting if c["barDiameter"] >= 12] if has_12plus_fitting else fitting

    if preferred_pool:
        recommended = preferred_pool[0]
    elif fitting:
        recommended = fitting[0]
    elif candidates:
        recommended = candidates[0]
    else:
        recommended = None

    alternatives = candidates[:max_alternatives]
    if recommended is not None and not any(c is recommended for c in alternatives):
        alternatives = [recommended] + alternatives[:max_alternatives - 1]

    return recommended, alternatives


def design_column(input_dict, _skip_advisor=False):
    """input_dict keys (tied): b, d, pu, fck, fy, cover, barDia, tieDia
                   (spiral): diameter, pu, fck, fy, cover, barDia, spiralDia,
                              columnType="spiral"

    columnType defaults to "tied" when absent -- all existing callers
    continue to work without any changes. For spiral, dispatch goes to
    _design_spiral_column which uses the same shared sub-functions for
    strength (Ast, capacity, verdict, optimizer) but spiral-specific
    detailing (helix pitch, circular bar fit, Cl. 39.4.1 volume ratio).

    _skip_advisor: internal only, used by the Optimization Advisor's own
    trial-section search (_trial_square_column). Without this flag, every
    trial call the advisor makes would itself build a full advisor --
    which runs its own trial loop -- producing exponential nested calls
    (a single b=600 minimum-steel case was measured making 128 total
    design_column() calls instead of 1, before this flag existed). The
    advisor is only meaningful for the design the user actually asked
    for, not for the advisor's own internal what-if trials, so trials
    skip it entirely rather than discarding the result after computing it.
    """
    if input_dict.get("columnType") == "spiral":
        return _design_spiral_column(input_dict)

    # ── Automatic slenderness classification (IS 456 Cl. 25.1.2) ─────────────
    # Always compute actual le/D and le/b ratios to confirm or override
    # the user-supplied columnBehavior, preventing contradictory presentation.
    column_behavior = input_dict.get("columnBehavior", "short")
    _classification_note = None
    if column_behavior == "long" or input_dict.get("unsupportedLength"):
        try:
            L   = float(input_dict.get("unsupportedLength", 0))
            kx  = float(input_dict.get("effectiveLengthFactor", 1.0))
            ky  = float(input_dict.get("effectiveLengthFactorY", kx))
            Ly  = float(input_dict.get("unsupportedLengthY", L))
            le_x = L  * kx
            le_y = Ly * ky
            b_dim = float(input_dict.get("b", 1))
            d_dim = float(input_dict.get("d", b_dim))
            ratio_x = le_x / d_dim
            ratio_y = le_y / b_dim
            _engine_computed_long = max(ratio_x, ratio_y) >= 12.0
            if column_behavior == "long" and not _engine_computed_long:
                _classification_note = (
                    f"User selected Long column, but computed slenderness ratios "
                    f"le/D={ratio_x:.2f}, le/b={ratio_y:.2f} are both < 12. "
                    f"Column classified as Short per IS 456 Cl. 25.1.2. "
                    f"Additional moments have NOT been applied."
                )
                column_behavior = "short"   # override
            elif column_behavior == "short" and _engine_computed_long:
                _classification_note = (
                    f"Warning: le/D={ratio_x:.2f}, le/b={ratio_y:.2f} indicate "
                    f"a Long column (IS 456 Cl. 25.1.2) but columnBehavior='short' "
                    f"was supplied. Re-run with columnBehavior='long'."
                )
        except (TypeError, ValueError, ZeroDivisionError):
            pass

    # ── Long-column preprocessing (IS 456 Cl. 25.1.2 / 39.7.1) ─────────────
    # The caller's dict is never mutated; we work on a shallow copy.
    slender = None
    if column_behavior == "long":
        long_val = validate_long_column_inputs(input_dict)
        if not long_val.is_valid:
            messages = ", ".join(e.message for e in long_val.errors)
            raise ValueError(f"Long-column validation failed: {messages}")
        slender = compute_slenderness(input_dict)
        input_dict = dict(input_dict)           # shallow copy -- do not mutate caller
        input_dict["pu"] = slender["puDesign"]  # amplified load replaces original

    validation = validate_column_input(input_dict)
    if not validation.is_valid:
        messages = ", ".join(e.message for e in validation.errors)
        raise ValueError(f"Validation failed: {messages}")

    b = input_dict["b"]
    d = input_dict["d"]
    pu = input_dict["pu"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    bar_dia = input_dict["barDia"]
    cover = input_dict["cover"]
    tie_dia = input_dict["tieDia"]

    # Step 1: Cross-sectional area
    area = b * d

    # Step 2: Permissible stress in concrete
    # As per IS 456 Cl. 39.3, permissible stress = 0.4 * fck for short columns
    permissible_stress = 0.4 * fck
    concrete_load = (permissible_stress / 1000) * area

    # Step 3: Calculate required steel area
    # IS 456 Cl. 39.3: Pu = 0.4*fck*Ac + 0.67*fy*Ast, where Ac = Ag - Ast
    # (net concrete area, NOT gross area -- using Ag here was a confirmed
    # V&V stress-test defect that introduced a systematic unsafe bias,
    # ~0.7% at p=0.8% steel growing to ~2.3% at p=6% steel).
    # Expanding with Ac = Ag - Ast:
    #   Pu = 0.4*fck*Ag + (0.67*fy - 0.4*fck)*Ast
    #   Ast = (Pu - 0.4*fck*Ag) / (0.67*fy - 0.4*fck)
    # This remains fully analytical -- no iteration required.
    steel_stress = (0.67 * fy - permissible_stress) / 1000  # kN/mm2
    ast_required = max(0, (pu - concrete_load) / steel_stress)

    # Step 4: Minimum and maximum steel
    ast_min = (0.8 / 100) * area
    ast_max = (6 / 100) * area
    ast_provided = max(ast_min, min(ast_required, ast_max))

    # Step 5: Determine number of bars
    area_bar = (math.pi / 4) * bar_dia**2
    num_bars = math.ceil(ast_provided / area_bar)
    # Reinforcement Review (Sprint 2.1): how many bars of the SAME selected
    # diameter would actually be needed to satisfy ast_required (the true
    # structural demand), as distinct from num_bars above (which is sized
    # off ast_provided, already capped at ast_max). When ast_required
    # exceeds ast_max -- the section genuinely cannot take enough steel at
    # this size -- num_bars alone understates the real shortfall; this
    # gives the engineer the physical bar count the load actually calls
    # for, e.g. "74-16mm" vs the 27-16mm actually provided, making clear
    # the gap is a section-size problem, not a reinforcement-detailing one.
    bars_required_for_demand = math.ceil(ast_required / area_bar)

    # Step 6: Tie spacing
    # As per IS 456 Cl. 39.4, tie spacing should not exceed:
    # - 12 times the diameter of longitudinal bar, or
    # - Least lateral dimension of column, or
    # - 300 mm
    tie_spacing = min(12 * bar_dia, min(b, d), 300)

    # Step 7: Steel percentage
    steel_percent = (ast_provided / area) * 100

    result = {
        "area": area,
        "astRequired": ast_required,
        "astMin": ast_min,
        "astMax": ast_max,
        "astProvided": ast_provided,
        "numBars": num_bars,
        "barsRequiredForDemand": bars_required_for_demand,
        "steelPercent": steel_percent,
        "tieSpacing": tie_spacing,
        # Future-proofing for Column 2.0 Sprint 3 (Bar Arrangement
        # Optimizer): exposes the bar layout as a structured field now,
        # even though it's just {count, diameter} from the single-diameter
        # ceil() calc above today. When the optimizer replaces this with a
        # real multi-candidate selection (e.g. reinforcement_optimizer-style
        # "4-16" vs "8-20" alternatives), the UI/summary card can read the
        # same field without a rewrite -- only the value populating it
        # changes, not its shape or its consumers.
        "barArrangement": {
            "count": num_bars,
            "diameter": bar_dia,
        },
        # Automatic classification (IS 456 Cl. 25.1.2): engine-computed,
        # never driven by the UI dropdown.  classificationNote is non-None
        # when the user's intent was overridden or a mismatch was detected.
        "classification":     column_behavior.capitalize(),   # "Short" or "Long"
        "classificationNote": _classification_note,
        # Bar Fit Review (Sprint 2.2): real geometric clear-spacing fit of
        # num_bars around the b x d periphery -- see _compute_bar_fit.
        # Computed here, before _run_column_checks, since the upgraded
        # barArrangementFeasibility check below consumes it directly
        # rather than re-deriving it.
        "barFit": _compute_bar_fit(b, d, cover, tie_dia, bar_dia, num_bars),
        "checks": {},
        "verdict": "SAFE",
    }

    # Constructability Classification (Sprint 4A): same count/symmetry/
    # congestion judgement the Bar Arrangement Optimizer already applies
    # to its candidates, now applied to the AS-DESIGNED arrangement too
    # -- see _classify_constructability. Attached onto barFit (not a
    # separate top-level field) since it's the same underlying geometry,
    # just a friendlier label than the raw Excellent/Good/Congested
    # clear-spacing status for the summary card.
    constructability_rating, constructability_score = _classify_constructability(
        num_bars, result["barFit"]["clearanceRatio"]
    )
    result["barFit"]["constructabilityRating"] = constructability_rating
    result["barFit"]["constructabilityScore"] = constructability_score

    result = _run_column_checks(input_dict, result)

    # Capacity Utilization -- pure derived ratio off the loadCapacity check
    # already computed below (demand/capacity already exist as
    # required/provided on that check; this just exposes the ratio
    # directly so the summary card can answer "how much of the column am
    # I using?" without the caller re-deriving it). Sprint 4A adds the
    # 5-band classification (_classify_capacity_utilization) and the
    # Reserve Capacity in kN (capacity - demand; negative once demand
    # exceeds capacity, i.e. the same UNSAFE condition loadCapacity's
    # check already flags, expressed as a deficit instead of a percentage).
    load_check = result["checks"]["loadCapacity"]
    capacity = load_check["provided"]
    demand = load_check["required"]
    ratio = (demand / capacity) if capacity else None
    result["loadUtilization"] = {
        "demand": demand,
        "capacity": capacity,
        "ratio": ratio,
        "classification": _classify_capacity_utilization(ratio),
        "reserveCapacity": (capacity - demand) if capacity else None,
    }

    # Reinforcement Efficiency Classification (Sprint 4A): Ast,required /
    # Ast,provided as a percentage plus its band (_classify_reinforcement_
    # efficiency) and the same "governing by minimum steel" flag main.py
    # used to derive inline -- centralized here so main.py only narrates
    # it, rather than recomputing astProvided == astMin itself.
    reinforcement_ratio_pct = (ast_required / ast_provided * 100) if ast_provided else 0.0
    governing_by_minimum_steel = (
        abs(ast_provided - ast_min) < 1e-6 and ast_required < ast_min
    )
    result["reinforcementEfficiency"] = {
        "required": ast_required,
        "provided": ast_provided,
        "ratio": reinforcement_ratio_pct,
        "classification": _classify_reinforcement_efficiency(reinforcement_ratio_pct),
        "governingByMinimumSteel": governing_by_minimum_steel,
    }

    result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])
    result["verdictBreakdown"] = _build_verdict_breakdown(result["checks"])
    result["designDriver"] = _compute_design_driver(result["checks"])

    # Bar Arrangement Optimizer (Sprint 3.0): runs against ast_required
    # (true demand), independent of whatever single barDia the user
    # selected for the "as designed" arrangement above -- this surfaces
    # alternative diameter/count combinations the user could choose
    # instead, it does not change the design actually computed above.
    recommended, alternatives = select_column_bars(b, d, cover, tie_dia, ast_required, min_bar_count=4)
    result["barArrangementOptimizer"] = {
        "recommended": recommended,
        "alternatives": alternatives,
    }

    # Optimization Advisor (Sprint 4B): dispatches off designDriver
    # (computed just above) to decide which redesign question -- smaller
    # section, wider spacing, or "use the existing bar optimizer first"
    # -- is worth asking for this design. See build_optimization_advisor
    # docstring for the branch list. Attached here, not called from
    # main.py, for the same reason barArrangementOptimizer is: engineering
    # logic (including the trial-section search) stays in this module.
    # Skipped for the advisor's own internal trial calls -- see
    # _skip_advisor docstring above design_column's signature.
    if not _skip_advisor:
        result["optimizationAdvisor"] = build_optimization_advisor(input_dict, result)

    # ── Long-column slenderness checks ───────────────────────────────────────
    # Appended AFTER the core design so every strength/detailing check is
    # already in result["checks"] before the slenderness checks join them.
    # Verdict, breakdown, and driver are then recomputed once with the full
    # combined check set. Short columns skip this block entirely.
    if slender is not None:
        result["slender"] = slender
        result["checks"].update(build_slenderness_checks(slender))
        # Recompute verdict/breakdown/driver with slenderness checks included
        result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])
        result["verdictBreakdown"] = _build_verdict_breakdown(result["checks"])
        result["designDriver"] = _compute_design_driver(result["checks"])

    # Phase D: add the six common schema keys (additive -- no existing
    # keys removed). Gated behind _skip_advisor the same as
    # optimizationAdvisor just above -- the advisor's own internal trial
    # calls to design_column() don't need (and shouldn't pay the cost of)
    # the standardization pass, only the design the user actually asked
    # for does.
    # Attach DecisionState -- single source of truth for all downstream
    # consumers (summary cards, notes, recommendations, report).
    result["decisionState"] = DecisionState.from_checks(
        checks             = result["checks"],
        result             = result,
        driver_directions  = _DESIGN_DRIVER_DIRECTION,
        driver_labels      = _DESIGN_DRIVER_LABELS,
        classify_util      = _classify_capacity_utilization,
        design_path        = result.get("classification", ""),
        classification_note= result.get("classificationNote"),
    )

    if not _skip_advisor:
        standardize_result(result, "column")

    return result


def _design_spiral_column(input_dict):
    """Short circular column with helical (spiral) reinforcement per IS 456.

    Called by design_column() when input_dict["columnType"] == "spiral".
    Shares all strength calculations (Ast, capacity, verdict, bar optimizer)
    with the tied column path; only detailing differs:
        tied   → tie spacing / tie diameter / rectangular bar fit
        spiral → helix pitch / spiral diameter / helix volume ratio /
                 circular bar fit + IS 456 Cl. 39.4 capacity enhancement

    Required input_dict keys:
        columnType  "spiral"
        diameter    mm    -- circular column diameter
        pu          kN    -- factored axial load
        fck         N/mm² -- concrete grade
        fy          N/mm² -- steel grade
        cover       mm    -- clear cover to spiral
        barDia      mm    -- longitudinal bar diameter
        spiralDia   mm    -- spiral (helix) bar diameter

    API NOTE — spiralPitch is an OUTPUT, not an input:
        The engine auto-designs the spiral pitch per IS 456 Cl. 26.5.3.2(a)
        (midpoint of the valid clear-spacing range, rounded to nearest 5 mm).
        Any "spiralPitch" key in input_dict is silently ignored — callers
        cannot override the designed pitch.  This is intentional: exposing
        manual pitch control would require the check suite to handle
        user-supplied values that may violate IS 456 spacing limits in ways
        that are harder to audit than the auto-designed value.

        Future enhancement (if manual pitch control is ever needed): add
        a "spiralPitchMode" key ("AUTO" | "MANUAL"). In AUTO mode (default)
        the engine designs the pitch. In MANUAL mode the engine validates
        the user-supplied pitch against IS 456 Cl. 26.5.3.2(a) and rejects
        it if it violates either the floor or ceiling bound.
    """
    validation = validate_spiral_column_input(input_dict)
    if not validation.is_valid:
        messages = ", ".join(e.message for e in validation.errors)
        raise ValueError(f"Validation failed: {messages}")

    # ── Long-column preprocessing (mirrors tied path) ────────────────────────
    slender = None
    column_behavior = input_dict.get("columnBehavior", "short")
    if column_behavior == "long":
        long_val = validate_long_column_inputs(input_dict)
        if not long_val.is_valid:
            messages = ", ".join(e.message for e in long_val.errors)
            raise ValueError(f"Long-column validation failed: {messages}")
        slender = compute_slenderness(input_dict)
        input_dict = dict(input_dict)
        input_dict["pu"] = slender["puDesign"]

    diameter = input_dict["diameter"]
    pu = input_dict["pu"]
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    bar_dia = input_dict["barDia"]
    cover = input_dict["cover"]
    spiral_dia = input_dict["spiralDia"]

    # Step 1: Circular cross-sectional area (IS 456 Cl. 39.3/39.4)
    area = (math.pi / 4) * diameter ** 2

    # Steps 2-4: IDENTICAL to tied column -- same IS 456 Cl. 39.3 formula,
    # same min/max steel limits, same Ast calculation framework.
    # Uses net concrete area (Ag - Ast), exact analytical rearrangement --
    # see the tied-column path above for the full derivation.
    permissible_stress = 0.4 * fck
    concrete_load = (permissible_stress / 1000) * area
    steel_stress = (0.67 * fy - permissible_stress) / 1000
    ast_required = max(0, (pu - concrete_load) / steel_stress)

    ast_min = (0.8 / 100) * area
    ast_max = (6 / 100) * area
    ast_provided = max(ast_min, min(ast_required, ast_max))

    # Step 5: Bar count -- same ceil() logic; minimumBarCount check (min 6
    # for circular, IS 456 Cl. 26.5.3.1) fires in _run_column_checks if
    # the section is so lightly loaded that fewer than 6 bars result.
    area_bar = (math.pi / 4) * bar_dia ** 2
    num_bars = math.ceil(ast_provided / area_bar)
    bars_required_for_demand = math.ceil(ast_required / area_bar)

    # Step 6: Spiral design (IS 456 Cl. 26.5.3.2(a))
    # Core diameter = column face to outside of spiral on each side, then
    # subtract the spiral wire to reach the centreline -- conventional IS 456
    # definition used in the volume ratio formula below.
    core_diameter = diameter - 2 * cover - 2 * spiral_dia
    spiral_design = _design_spiral_reinforcement(core_diameter, bar_dia, spiral_dia)

    # Step 7: Steel percentage
    steel_percent = (ast_provided / area) * 100

    result = {
        "columnType": "spiral",
        "diameter": diameter,
        "area": area,
        "astRequired": ast_required,
        "astMin": ast_min,
        "astMax": ast_max,
        "astProvided": ast_provided,
        "numBars": num_bars,
        "barsRequiredForDemand": bars_required_for_demand,
        "steelPercent": steel_percent,
        "coreDiameter": spiral_design["coreDiameter"],
        "spiralPitch": spiral_design["pitch"],
        "spiralDia": spiral_dia,
        "spiralDesign": spiral_design,
        "barArrangement": {"count": num_bars, "diameter": bar_dia},
        # Circular bar fit -- same output shape as _compute_bar_fit so all
        # downstream consumers (checks, verdict, constructability) work
        # identically for both column types.
        "barFit": _compute_circular_bar_fit(diameter, cover, spiral_dia, bar_dia, num_bars),
        "checks": {},
        "verdict": "SAFE",
    }

    # Constructability classification -- same function, different geometry
    # already baked into the circular barFit above.
    constructability_rating, constructability_score = _classify_constructability(
        num_bars, result["barFit"]["clearanceRatio"]
    )
    result["barFit"]["constructabilityRating"] = constructability_rating
    result["barFit"]["constructabilityScore"] = constructability_score

    # All IS 456 checks -- strength (identical to tied) + spiral detailing
    result = _run_column_checks(input_dict, result, column_type="spiral")

    # Capacity utilization (same derivation as tied column)
    load_check = result["checks"]["loadCapacity"]
    capacity = load_check["provided"]
    demand = load_check["required"]
    ratio = (demand / capacity) if capacity else None
    result["loadUtilization"] = {
        "demand": demand,
        "capacity": capacity,
        "ratio": ratio,
        "classification": _classify_capacity_utilization(ratio),
        "reserveCapacity": (capacity - demand) if capacity else None,
    }

    # Reinforcement efficiency (same derivation as tied column)
    reinforcement_ratio_pct = (ast_required / ast_provided * 100) if ast_provided else 0.0
    governing_by_minimum_steel = abs(ast_provided - ast_min) < 1e-6 and ast_required < ast_min
    result["reinforcementEfficiency"] = {
        "required": ast_required,
        "provided": ast_provided,
        "ratio": reinforcement_ratio_pct,
        "classification": _classify_reinforcement_efficiency(reinforcement_ratio_pct),
        "governingByMinimumSteel": governing_by_minimum_steel,
    }

    result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])
    result["verdictBreakdown"] = _build_verdict_breakdown(result["checks"])
    result["designDriver"] = _compute_design_driver(result["checks"])

    # Bar Arrangement Optimizer: circular geometry variant of the tied-column
    # optimizer -- same scoring, same Rules 1-5, same 12mm+ preference,
    # but uses _compute_circular_bar_fit for the spacing check and enforces
    # min 6 bars (IS 456 Cl. 26.5.3.1 circular minimum).
    recommended, alternatives = select_spiral_column_bars(
        diameter, cover, spiral_dia, ast_required, min_bar_count=_MIN_BARS_CIRCULAR,
    )
    result["barArrangementOptimizer"] = {
        "recommended": recommended,
        "alternatives": alternatives,
    }

    # Optimization Advisor: the rectangular section-size search is
    # meaningless for a circular column; mark it explicitly so the GUI
    # can skip that panel without having to pattern-match on column type.
    result["optimizationAdvisor"] = {"branch": "not_applicable"}

    # ── Long-column slenderness checks (mirrors tied path) ───────────────────
    if slender is not None:
        result["slender"] = slender
        result["checks"].update(build_slenderness_checks(slender))
        result["verdict"], result["verdictReason"] = _compute_verdict(result["checks"])
        result["verdictBreakdown"] = _build_verdict_breakdown(result["checks"])
        result["designDriver"] = _compute_design_driver(result["checks"])

    # Attach DecisionState (mirrors tied path)
    result["decisionState"] = DecisionState.from_checks(
        checks             = result["checks"],
        result             = result,
        driver_directions  = _DESIGN_DRIVER_DIRECTION,
        driver_labels      = _DESIGN_DRIVER_LABELS,
        classify_util      = _classify_capacity_utilization,
        design_path        = result.get("classification", ""),
        classification_note= result.get("classificationNote"),
    )

    standardize_result(result, "column")
    return result


# Design Driver (Sprint 2.1, item 2): which single check is governing the
# design -- the one closest to (or furthest past) its limit. A blind
# required/provided ratio isn't comparable across checks because the
# FAILURE DIRECTION differs: for some checks required > provided is bad
# (loadCapacity, minimumSteel, minimumBarCount, tieDiameter, and now
# barArrangementFeasibility -- see Sprint 2.2 note below), for others
# provided > required is bad (maximumSteel). steelPercentage is two-sided
# (both <0.8% and >6% are failures) and is excluded here rather than
# guessed at.
#
# tieSpacing is excluded entirely (Sprint 2.2), not just suppressed by
# the near-zero-margin threshold in main.py's narrative text: its
# "provided" figure is computed by the identical min(12*barDia, b, d, 300)
# formula as its "required" limit (see _run_column_checks), so it
# structurally sits at marginRatio == 0.0 for every column, not because
# it's ever genuinely close to failing. Once the Design Driver narrative
# stops treating a 0.0 margin as "no driver" (Sprint 2.2 -- a 0.0 margin
# on e.g. minimumSteel is a real, useful finding: "minimum steel governs"),
# leaving tieSpacing in this dict would let it win that tie on every
# single comfortable design by dict-iteration order alone, masking the
# actual governing check.
#
# barArrangementFeasibility's direction flips to "required_exceeds" in
# Sprint 2.2: it used to be provided=numBars (bad when too HIGH, capped
# at a practical bar-count limit), but now provided=availableClearSpacing
# (bad when too LOW relative to the Cl. 26.3.2 minimum) -- the geometric
# fit check inverts which side is "bad" relative to the old heuristic.
#
# Spiral additions: spiralDiameter is a floor check identical to tieDiameter;
# helixVolumeRatio is a floor check (provided must meet required minimum).
# spiralPitch IS included (unlike tieSpacing which stays excluded):
#   tieSpacing sits at margin_ratio 0.0 by construction even when SAFE
#   (provided equals the limit formula), so including it always masks
#   other checks.
#   spiralPitch differs: when SAFE, designed_pitch > min_pitch gives a
#   genuinely negative margin_ratio (real clearance against the floor).
#   When FAILING (degenerate core where max_pitch < min_pitch), the
#   fallback designed_pitch == min_pitch → margin_ratio == 0.0, which
#   correctly outranks all passing checks and surfaces spiralPitch as
#   the driver, which is exactly what the engineer needs to see.
_DESIGN_DRIVER_DIRECTION = {
    "loadCapacity": "required_exceeds",
    "minimumSteel": "required_exceeds",
    "minimumBarCount": "required_exceeds",
    "tieDiameter": "required_exceeds",
    "spiralDiameter": "required_exceeds",    # spiral: dia must meet minimum
    "helixVolumeRatio": "required_exceeds",  # spiral: volume ratio must meet minimum
    "spiralPitch": "required_exceeds",       # required = minPitch (floor bound)
    "maximumSteel": "provided_exceeds",
    "barArrangementFeasibility": "required_exceeds",
}
_DESIGN_DRIVER_LABELS = {
    "loadCapacity": "Load Capacity",
    "minimumSteel": "Minimum Steel",
    "maximumSteel": "Maximum Steel Limit",
    "minimumBarCount": "Minimum Bar Count",
    "tieDiameter": "Tie Diameter",
    "barArrangementFeasibility": "Bar Spacing",
    "spiralDiameter": "Spiral Diameter",
    "helixVolumeRatio": "Helix Volume Ratio",
    "spiralPitch": "Spiral Pitch",
}


def _compute_design_driver(checks):
    """Identify the single check governing the design -- the one that either
    has failed (UNSAFE first, then DETAILING REQUIRED) or sits closest to
    its limit (SAFE, by margin ratio).

    Priority tiers (higher tier always beats lower regardless of margin):
        Tier 0 — UNSAFE checks           (structural failure)
        Tier 1 — DETAILING REQUIRED      (code non-compliance, no structural failure)
        Tier 2 — SAFE (margin-ratio based) (closest to limit among passing checks)

    Within a tier the check with the largest margin_ratio wins.

    margin_ratio = governing / limiting − 1
        Always >= 0; 0 means exactly at the limit.
        For UNSAFE/DETAILING REQUIRED: higher margin = worse failure.
        For SAFE: higher margin = closer to limit (governing sooner).

    Returns None if no check has a usable required/provided pair.
    """
    STATUS_TIER = {"UNSAFE": 0, "DETAILING REQUIRED": 1, "SAFE": 2}

    best = None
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
        tier = STATUS_TIER.get(check.get("status", "SAFE"), 2)

        if best is None:
            best = {"key": key, "label": _DESIGN_DRIVER_LABELS[key],
                    "status": check["status"], "marginRatio": margin_ratio,
                    "_tier": tier}
        else:
            # Lower tier number = higher priority; within the same tier, larger
            # margin_ratio is worse/more critical and wins.
            if tier < best["_tier"] or (tier == best["_tier"] and margin_ratio > best["marginRatio"]):
                best = {"key": key, "label": _DESIGN_DRIVER_LABELS[key],
                        "status": check["status"], "marginRatio": margin_ratio,
                        "_tier": tier}

    if best:
        best.pop("_tier", None)   # internal only, not exposed in result
    return best


_CAPACITY_CHECK_KEYS = {"loadCapacity"}
_REINFORCEMENT_CHECK_KEYS = {"minimumSteel", "maximumSteel", "steelPercentage"}
# Detailing keys cover BOTH tied and spiral; keys absent from result["checks"]
# are skipped by the consumers (_build_verdict_breakdown, _compute_verdict,
# _compute_design_driver) which all guard with `if k in checks`.
_DETAILING_CHECK_KEYS = {
    # Tied column detailing
    "tieSpacing", "minimumBarCount", "tieDiameter", "barArrangementFeasibility",
    # Spiral column detailing (absent for tied; tied keys absent for spiral)
    "spiralPitch", "spiralDiameter", "helixVolumeRatio",
}
# Slenderness checks added by build_slenderness_checks() for long columns.
# All four always report SAFE (structural consequence already captured in
# Pu_design before the column engine ran -- see column_slenderness.py).
# Absent from result["checks"] for short columns → no Slenderness card shown.
_SLENDERNESS_CHECK_KEYS = {
    "slendernessRatio", "minimumEccentricity", "additionalMoment", "designMoment",
}
# Union of Capacity + Reinforcement -- both are genuine strength-governing
# failures (the section can't carry the load, or steel is outside the
# code's min/max limits), so _compute_verdict treats them as one UNSAFE-
# eligible group even though the verdict breakdown now shows them as two
# separate cards.
_STRENGTH_CHECK_KEYS = _CAPACITY_CHECK_KEYS | _REINFORCEMENT_CHECK_KEYS


def _run_column_checks(input_dict, result, column_type="tied"):
    """Compute all IS 456 adequacy checks and attach them to result["checks"].
    column_type controls which detailing checks are run:
      "tied"   -- tie spacing, tie diameter, rectangular bar fit (existing)
      "spiral" -- spiral pitch, spiral diameter, helix volume ratio,
                  circular bar fit; capacity gets the IS 456 Cl. 39.4 5%
                  enhancement when the volume ratio is satisfied.
    All strength checks (min/max steel, load capacity, steel percentage) are
    shared and run identically for both column types.
    """
    fck = input_dict["fck"]
    fy = input_dict["fy"]
    pu = input_dict["pu"]
    bar_dia = input_dict["barDia"]

    checks = {}

    # 1a. Load Steel Requirement — raw demand from Cl. 39.3 formula
    # (always shown so the engineer can see what the load alone demands,
    # independent of the code minimum. When astRequired < astMin, this
    # check passes comfortably and Minimum Steel governs the final area.)
    checks["loadSteelRequirement"] = {
        "name":       "Load Steel Requirement (IS 456 Cl. 39.3)",
        "shortName":  "Load Steel",
        "unit":       "mm²",
        "comparator": "≥",
        "required":   round(result["astRequired"], 2),
        "provided":   round(result["astProvided"], 2),
        "status":    "SAFE",   # always SAFE at this stage; loadCapacity gate is the verdict
        "note":      "Governing" if not (
            abs(result["astProvided"] - result["astMin"]) < 1e-6
            and result["astRequired"] < result["astMin"]
        ) else "Minimum steel governs",
    }

    # 1b. Minimum Steel Check (IS 456 Cl. 26.5.3.1: 0.8% of gross area)
    checks["minimumSteel"] = {
        "name": "Minimum Steel (IS 456 Cl. 26.5.3.1, 0.8%)",
        "shortName": "Minimum Steel",
        "required": result["astMin"],
        "provided": result["astProvided"],
        "status": "SAFE" if result["astProvided"] >= result["astMin"] else "UNSAFE",
    }

    # 2. Maximum Steel Check (IS 456 Cl. 26.5.3.1: 6% of gross area, vertical bars)
    checks["maximumSteel"] = {
        "name": "Maximum Steel (IS 456 Cl. 26.5.3.1, 6%)",
        "shortName": "Maximum Steel",
        "required": result["astMax"],
        "provided": result["astProvided"],
        "status": "SAFE" if result["astProvided"] <= result["astMax"] else "UNSAFE",
    }

    # 3. Load Capacity Check (IS 456 Cl. 39.3 / 39.4)
    # Uses net concrete area (Ag - Ast_provided): the area occupied by
    # reinforcement cannot also be credited as concrete area, or capacity
    # is double-counted and overstated (a confirmed V&V stress-test defect
    # that could let an undersized column pass this SAFE/UNSAFE gate).
    permissible_stress = 0.4 * fck
    area_net = result["area"] - result["astProvided"]
    concrete_load = (permissible_stress / 1000) * area_net
    steel_load = (0.67 * fy / 1000) * result["astProvided"]
    base_capacity = concrete_load + steel_load

    # IS 456 Cl. 39.4: helical columns get a 5% strength enhancement IF the
    # helix volume ratio satisfies Cl. 39.4.1 (checked below). Compute
    # that ratio first so we know whether to apply the bonus.
    spiral_enhancement_factor = 1.0
    if column_type == "spiral":
        diameter = input_dict["diameter"]
        spiral_dia = input_dict["spiralDia"]
        core_diam = result.get("coreDiameter", diameter - 2 * input_dict["cover"] - 2 * spiral_dia)
        area_core = (math.pi / 4) * core_diam ** 2
        area_gross = result["area"]
        # Required: Vhs/Vc >= (fck/fy) * (Ag/Ac - 1)  [IS 456 Cl. 39.4.1]
        vhs_vc_required = (fck / fy) * ((area_gross / area_core) - 1) if area_core > 0 else float("inf")
        # Provided: (π × d_s²) / (pitch × D_c)  [volume per unit length ratio]
        pitch = result.get("spiralPitch", 0)
        vhs_vc_provided = (
            (math.pi * spiral_dia ** 2) / (pitch * core_diam)
            if pitch > 0 and core_diam > 0 else 0.0
        )
        helix_ok = vhs_vc_provided >= vhs_vc_required

        # Cl. 39.4.1 check -- Detailing category (a detailing shortfall that
        # costs the capacity bonus but doesn't itself make the column UNSAFE)
        checks["helixVolumeRatio"] = {
            "name": "Helix Volume Ratio (IS 456 Cl. 39.4.1, required for 5% capacity enhancement)",
            "shortName": "Helix Vol. Ratio",
            "required": vhs_vc_required,
            "provided": vhs_vc_provided,
            "status": "SAFE" if helix_ok else "DETAILING REQUIRED",
            "note": (
                "Helix volume ratio is below the IS 456 Cl. 39.4.1 minimum "
                f"({vhs_vc_required:.4f}). The 5% axial capacity enhancement "
                "(IS 456 Cl. 39.4) CANNOT BE CLAIMED until this detailing "
                "requirement is satisfied. Capacity is reported as Nominal "
                "(base Cl. 39.3, no spiral bonus)."
            ) if not helix_ok else (
                "Helix volume ratio satisfies IS 456 Cl. 39.4.1. "
                "5% capacity enhancement applied — capacity is Enhanced."
            ),
        }

        if helix_ok:
            spiral_enhancement_factor = 1.05   # IS 456 Cl. 39.4

    total_capacity = base_capacity * spiral_enhancement_factor
    _capacity_label = (
        "Enhanced (Cl. 39.4 ×1.05)"
        if spiral_enhancement_factor > 1.0
        else "Nominal (Cl. 39.3, helix detailing not satisfied)"
    )

    checks["loadCapacity"] = {
        "name": "Load Capacity — {} (IS 456 Cl. 39.3{})".format(
            _capacity_label,
            " + Cl. 39.4 spiral enhancement" if spiral_enhancement_factor > 1.0 else ""
        ),
        "shortName": "Load Capacity",
        "required": pu,
        "provided": total_capacity,
        # Use a small relative tolerance rather than a strict >= comparison:
        # two mathematically-equal capacity/demand values can differ by
        # floating-point rounding noise alone (observed ~1e-13 on a value
        # of ~1700), which previously flipped an exact match to UNSAFE.
        "status": "SAFE" if total_capacity >= pu * (1 - 1e-9) else "UNSAFE",
        "breakdown": {
            "concreteContribution": concrete_load,
            "steelContribution": steel_load,
            "permissibleConcreteStress": permissible_stress,
            "spiralEnhancementFactor": spiral_enhancement_factor,
        },
    }

    # 4. Tie Spacing / Spiral Pitch -- column-type specific
    if column_type == "tied":
        b = input_dict["b"]
        d = input_dict["d"]
        max_tie_spacing = min(12 * bar_dia, min(b, d), 300)
        checks["tieSpacing"] = {
            "name": "Tie Spacing (IS 456 Cl. 39.4)",
            "shortName": "Tie Spacing",
            "required": max_tie_spacing,
            "provided": result["tieSpacing"],
            "status": "SAFE" if result["tieSpacing"] <= max_tie_spacing else "DETAILING REQUIRED",
            "unit": "mm",
            "comparator": "\u2264",
        }
    else:  # spiral
        sd = result["spiralDesign"]
        pitch = sd["pitch"]
        min_pitch = sd["minPitch"]
        max_pitch = sd["maxPitch"]
        pitch_ok = min_pitch <= pitch <= max_pitch
        checks["spiralPitch"] = {
            "name": "Spiral Pitch (IS 456 Cl. 26.5.3.2(a), clear spacing 25–75 mm and ≤ Dc/6)",
            "shortName": "Spiral Pitch",
            "required": min_pitch,        # floor the pitch must clear
            "provided": pitch,
            "maxAllowed": max_pitch,      # ceiling the pitch must not exceed
            "status": "SAFE" if pitch_ok else "DETAILING REQUIRED",
            "unit": "mm",
            "note": (
                f"Designed pitch {pitch:.0f} mm is outside the code range "
                f"[{min_pitch:.0f}, {max_pitch:.0f}] mm for this core diameter "
                f"({sd['coreDiameter']:.0f} mm). Review section size or cover."
            ) if not pitch_ok else None,
        }

    # 5. Steel Percentage Check
    checks["steelPercentage"] = {
        "name": "Steel Percentage (0.8% - 6%)",
        "shortName": "Steel Percentage",
        "required": 6,
        "provided": result["steelPercent"],
        "status": "SAFE" if 0.8 <= result["steelPercent"] <= 6 else "UNSAFE",
    }

    # 6. Minimum Bar Count -- minimum differs by column type
    # IS 456 Cl. 26.5.3.1: 4 bars (rectangular), 6 bars (circular)
    min_bar_count = _MIN_BARS_CIRCULAR if column_type == "spiral" else 4
    section_shape = "circular" if column_type == "spiral" else "rectangular"
    checks["minimumBarCount"] = {
        "name": f"Minimum Number of Bars (IS 456 Cl. 26.5.3.1, {section_shape})",
        "shortName": "Min. Bar Count",
        "required": min_bar_count,
        "provided": result["numBars"],
        "status": "SAFE" if result["numBars"] >= min_bar_count else "DETAILING REQUIRED",
    }

    # 6b. Bar Arrangement Feasibility -- shared check, geometry already in
    # result["barFit"] (rectangular for tied, circular for spiral, computed
    # by the respective _design_* path before calling this function).
    bar_fit = result["barFit"]
    if column_type == "tied":
        b = input_dict["b"]
        d = input_dict["d"]
        congestion_note = (
            f"Available clear spacing ({bar_fit['availableClearSpacing']:.0f} mm) for "
            f"{result['numBars']}-{bar_dia:.0f} mm bars is below the IS 456 Cl. 26.3.2 "
            f"minimum ({bar_fit['minClearSpacing']:.0f} mm) for this "
            f"{b:.0f} \u00d7 {d:.0f} mm section. "
            "Review bar arrangement or increase section size."
        ) if not bar_fit["fits"] else None
    else:
        diameter = input_dict["diameter"]
        congestion_note = (
            f"Available clear spacing ({bar_fit['availableClearSpacing']:.0f} mm) for "
            f"{result['numBars']}-{bar_dia:.0f} mm bars is below the IS 456 Cl. 26.3.2 "
            f"minimum ({bar_fit['minClearSpacing']:.0f} mm) for this "
            f"\u00d8{diameter:.0f} mm circular section. "
            "Review bar arrangement or increase column diameter."
        ) if not bar_fit["fits"] else None

    checks["barArrangementFeasibility"] = {
        "name": "Bar Arrangement Feasibility (IS 456 Cl. 26.3.2, longitudinal bar clear spacing)",
        "shortName": "Bar Fit",
        "required": bar_fit["minClearSpacing"],
        "provided": bar_fit["availableClearSpacing"],
        "status": "SAFE" if bar_fit["fits"] else "DETAILING REQUIRED",
        "unit": "mm",
        "comparator": "\u2265",
        "note": congestion_note,
    }

    # 7. Tie Diameter / Spiral Diameter -- column-type specific
    if column_type == "tied":
        tie_dia = input_dict["tieDia"]
        min_tie_dia = max(bar_dia / 4, 6)
        checks["tieDiameter"] = {
            "name": "Tie Diameter (IS 456 Cl. 26.5.3.2(c)(ii), >= max(barDia/4, 6 mm))",
            "shortName": "Tie Diameter",
            "required": min_tie_dia,
            "provided": tie_dia,
            "status": "SAFE" if tie_dia >= min_tie_dia else "DETAILING REQUIRED",
            "unit": "mm",
            "comparator": "\u2265",
        }
    else:  # spiral
        spiral_dia = input_dict["spiralDia"]
        min_spiral_dia = max(bar_dia / 4, _SPIRAL_MIN_DIA)
        checks["spiralDiameter"] = {
            "name": "Spiral Diameter (IS 456 Cl. 26.5.3.2(a), >= max(barDia/4, 6 mm))",
            "shortName": "Spiral Diameter",
            "required": min_spiral_dia,
            "provided": spiral_dia,
            "status": "SAFE" if spiral_dia >= min_spiral_dia else "DETAILING REQUIRED",
            "unit": "mm",
            "comparator": "\u2265",
        }

    result["checks"] = checks
    return result


def _build_verdict_breakdown(checks):
    """Per-category SAFE/DETAILING REQUIRED/UNSAFE summary, same convention
    and aggregation rule as Beam/Slab (_build_verdict_breakdown there):
    pure read of statuses already computed in _run_column_checks, no new
    engineering judgement.

    Three categories (Sprint 1.5) instead of the original two -- Capacity
    and Reinforcement were both folded into one "Strength" card in Sprint
    1, but a column failing on steel percentage and a column failing on
    raw load capacity point an engineer toward very different fixes
    (resize the section vs. add/redistribute longitudinal steel), so they
    now read as separate diagnostics. All three categories always run for
    every column (V1 has no optional inputs), so none is ever omitted
    here the way Beam's Shear/Serviceability are when Vu/span aren't
    supplied.
    """
    categories = [
        ("Capacity",    _CAPACITY_CHECK_KEYS),
        ("Reinforcement", _REINFORCEMENT_CHECK_KEYS),
        ("Detailing",   _DETAILING_CHECK_KEYS),
        # Slenderness card only appears for long columns; short columns have
        # no slenderness checks in result["checks"] so the category is
        # automatically omitted by the `if not relevant: continue` guard.
        ("Slenderness", _SLENDERNESS_CHECK_KEYS),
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


_STRENGTH_LABELS = {
    "loadCapacity": "load capacity",
    "minimumSteel": "minimum steel",
    "maximumSteel": "maximum steel",
    "steelPercentage": "steel percentage",
}
_DETAILING_LABELS = {
    # Tied column detailing labels
    "tieSpacing": "tie spacing",
    "minimumBarCount": "minimum bar count",
    "tieDiameter": "tie diameter",
    "barArrangementFeasibility": "bar arrangement",
    # Spiral column detailing labels (absent from checks for tied columns;
    # _compute_verdict's `checks.get(k, {})` skips them automatically)
    "spiralPitch": "spiral pitch",
    "spiralDiameter": "spiral diameter",
    "helixVolumeRatio": "helix volume ratio",
}


def _compute_verdict(checks):
    """Derive a single overall verdict + one-sentence reason from the
    per-check statuses already computed in _run_column_checks. Pure
    aggregation -- no new engineering calculations.

    Priority: UNSAFE (genuine strength failure -- the section cannot carry
    the load, or steel is outside the code's strength-governing limits)
    outranks DETAILING REQUIRED (tie spacing/diameter/bar count needs
    engineer review but is not itself a structural failure) outranks SAFE.
    Same priority ordering as Beam/Slab.
    """
    unsafe = [_STRENGTH_LABELS[k] for k in _STRENGTH_CHECK_KEYS if checks.get(k, {}).get("status") == "UNSAFE"]
    detailing = [
        _DETAILING_LABELS[k] for k in _DETAILING_CHECK_KEYS if checks.get(k, {}).get("status") == "DETAILING REQUIRED"
    ]

    if unsafe:
        if len(unsafe) == 1:
            reason = f"Column fails the {unsafe[0]} check."
        else:
            reason = f"Column fails {', '.join(unsafe[:-1])}, and {unsafe[-1]} checks."
        return "UNSAFE", reason

    if detailing:
        if len(detailing) == 1:
            reason = f"{detailing[0].capitalize()} requires detailing review."
        else:
            reason = f"{', '.join(d.capitalize() for d in detailing[:-1])}, and {detailing[-1]} require detailing review."
        return "DETAILING REQUIRED", reason

    return "SAFE", "All strength and detailing checks satisfied."


# Optimization Advisor (Sprint 4B): dispatches off the existing
# designDriver (Sprint 2.1) to decide WHICH redesign question is even
# worth asking, rather than always running one generic trial-section
# loop in both directions. Per the Sprint 4 design note, downward search
# (can this column be smaller) and upward search (how do I gain
# capacity) are different engineering decisions with different
# guardrails -- this sprint builds only the downward branch (Minimum
# Steel governs) and the one-step congestion branch in full; the
# Load Capacity branch deliberately stops at surfacing the existing Bar
# Arrangement Optimizer plus a textual pointer, with real grade-upgrade/
# section-increase trial loops deferred to Sprint 4C so each direction's
# logic can be validated independently.
#
# Every candidate returned here is produced by calling design_column()
# again in full -- never approximated -- so a recommended resize has
# already passed every check (loadCapacity, minimumSteel, maximumSteel,
# minimumBarCount, tieDiameter, barArrangementFeasibility, tieSpacing),
# not just the one check that happened to be governing.
_NEAR_LIMIT_MARGIN_RATIO = 0.05  # designDriver marginRatio below this on
# loadCapacity/maximumSteel is "comfortable", not "near limit" -- avoids
# Branch 3 firing on a column that is technically the driver but not
# meaningfully close to its capacity limit.


def _trial_square_column(dimension, base_input):
    """Re-run design_column() at a square b=d=dimension, keeping every
    other input (pu, fck, fy, cover, barDia, tieDia) unchanged. Returns
    the full result dict with "trialDimension" attached (design_column's
    result dict does not otherwise echo back b/d -- main.py has no other
    way to know which size a given trial result belongs to), or None if
    validation rejects the trial size outright (e.g. cover >= dimension
    at very small trial sizes) -- a rejected trial is treated as
    UNSAFE/unusable by callers, not as an error, since this is an
    exploratory search, not a user-submitted design.
    """
    trial_input = dict(base_input)
    trial_input["b"] = dimension
    trial_input["d"] = dimension
    try:
        trial_result = design_column(trial_input, _skip_advisor=True)
    except ValueError:
        return None
    trial_result["trialDimension"] = dimension
    return trial_result


def _search_smaller_sections(base_input, current_dimension):
    """Branch 1 (Minimum Steel governs): walk PREFERRED_COLUMN_DIMENSIONS
    downward from the current size, re-validating the FULL design at each
    step. Returns (best_safe_result_or_None, boundary_result_or_None) --
    boundary is the first size that fails, i.e. the practical lower limit,
    shown to the engineer as the "how far is too far" reference point.
    Stops at the first UNSAFE/DETAILING-worsening size; does not keep
    searching past it, since the point is the boundary nearest the
    current design, not the global smallest possible section.

    best_safe is NOT filtered by material saving here -- this function
    always returns the smallest SAFE preferred size found, since the
    boundary search needs to walk past it regardless. The "is this
    worth recommending" judgement (Sprint 4C value filter) is applied
    by the caller, build_optimization_advisor, against this same
    best_safe -- keeping the search and the worth-recommending decision
    as two separable steps rather than baking a threshold into the walk.
    """
    smaller_sizes = sorted(
        (s for s in PREFERRED_COLUMN_DIMENSIONS if s < current_dimension),
        reverse=True,
    )
    best_safe = None
    boundary = None
    for size in smaller_sizes:
        trial = _trial_square_column(size, base_input)
        if trial is None:
            continue
        if trial["verdict"] == "SAFE":
            best_safe = trial
            continue
        # First non-SAFE result encountered while walking downward is the
        # boundary -- record it and stop; sizes below it are not explored.
        boundary = trial
        break
    return best_safe, boundary


# Optimization Value Filter (Sprint 4C, Priority 1 of the post-4B review):
# a smaller SAFE section is only worth recommending if the material
# saving is actually meaningful. Without this, the advisor can recommend
# e.g. 300->290mm purely because 290 happens to be SAFE too -- technically
# correct, practically not worth a redesign. Gated on AREA reduction
# (not linear dimension reduction) since concrete volume -- the actual
# cost driver -- scales with area for a fixed column height, and area
# reduction is what "10% material saving" means to an engineer pricing
# the column, not "10% smaller on a side".
_MIN_WORTHWHILE_AREA_REDUCTION = 0.10  # 10%, per the review's proposed rule


def _area_reduction_fraction(current_dimension, candidate_dimension):
    """Fractional reduction in gross cross-sectional area going from a
    square current_dimension section to a square candidate_dimension
    section. Always >= 0 for candidate < current (the only case this is
    called for, since PREFERRED_COLUMN_DIMENSIONS is walked downward).
    """
    current_area = current_dimension ** 2
    candidate_area = candidate_dimension ** 2
    return (current_area - candidate_area) / current_area


def _build_savings_summary(current_dimension, candidate_result):
    """Sprint 4C, Priority 2: quantifies what a candidate section
    actually buys the engineer, read straight off fields design_column()
    already computes for the candidate (loadUtilization.ratio,
    reinforcementEfficiency.ratio) plus the one new derived figure,
    area/concrete-volume reduction -- no new engineering calculation,
    just packaging existing numbers alongside the geometry comparison.

    Confidence is read off the SAME 5-band capacity-utilization
    classification _classify_capacity_utilization already produces
    elsewhere in this module (Overdesigned/Conservative/Efficient/
    Highly Utilized/Near Limit) rather than a separate ad-hoc threshold,
    so "High/Medium/Low confidence" never disagrees with what the
    Design Summary card already says about the same candidate -- one
    underlying number, two presentations of it.
    """
    candidate_dimension = candidate_result["trialDimension"]
    area_reduction = _area_reduction_fraction(current_dimension, candidate_dimension)

    util = candidate_result.get("loadUtilization", {})
    util_classification = util.get("classification")
    # Confidence: a candidate landing back in "Overdesigned" after the
    # resize is suspicious (the search should have kept going), but is
    # included as Low rather than treated as an error -- it can occur if
    # PREFERRED_COLUMN_DIMENSIONS has no closer-fitting size available.
    confidence_by_classification = {
        "Near Limit": "Low",       # too close to the edge to be a
        # confident recommendation even though it passed
        "Highly Utilized": "Medium",
        "Efficient": "High",       # the sweet spot the whole search is
        # aiming for: meaningfully smaller, still comfortably SAFE
        "Conservative": "Medium",
        "Overdesigned": "Low",     # search likely could have gone
        # further, or the preferred-size gaps are too coarse here
    }
    confidence = confidence_by_classification.get(util_classification, "Medium")

    reff = candidate_result.get("reinforcementEfficiency", {})

    return {
        "areaReductionPct": area_reduction * 100,
        "concreteVolumeReductionPct": area_reduction * 100,  # same figure
        # for a fixed column height -- volume scales with area -- kept as
        # a separate key only because main.py's copy refers to "concrete
        # reduction" specifically, per the review's worked example, not
        # because it's a different number.
        "utilizationPct": util.get("ratio", 0) * 100 if util.get("ratio") is not None else None,
        "steelEfficiencyPct": reff.get("ratio", 0) * 100 if reff.get("ratio") is not None else None,
        "confidence": confidence,
    }


def _search_larger_section_one_step(base_input, current_dimension):
    """Branch 2 (Bar Spacing / congestion governs): try exactly the next
    PREFERRED_COLUMN_DIMENSIONS size up, once. Congestion is fixed by
    giving the same steel more room, not by adding more steel (which
    would worsen the congestion that triggered this branch in the first
    place) -- so this never recommends a bar-count or diameter change,
    only the section step.
    """
    larger_sizes = sorted(s for s in PREFERRED_COLUMN_DIMENSIONS if s > current_dimension)
    if not larger_sizes:
        return None
    return _trial_square_column(larger_sizes[0], base_input)


def build_optimization_advisor(input_dict, result):
    """Sprint 4B: produces a dict describing what, if anything, the
    engineer should change -- dispatched off result["designDriver"].
    Pure read of already-computed result fields plus fresh design_column()
    trial calls for the search branches; main.py renders this dict
    without performing any of its own classification logic, same
    convention as every other Engineering Review section.

    Returns a dict with at minimum {"branch": <str>}. Branch-specific
    keys:
      "minimum_steel" -> bestSafe (full design_column result dict, only
                         when it clears the Sprint 4C value-reduction
                         threshold -- otherwise None), savings (dict from
                         _build_savings_summary, same gating as bestSafe),
                         belowThresholdCandidate (the candidate that WAS
                         found SAFE but didn't clear the threshold, so it
                         can still be mentioned as "exists but not worth
                         it" rather than silently dropped), boundary
                         (full design_column result dict, or None;
                         unaffected by the value filter -- it's a limit,
                         not a recommendation)
      "congestion"    -> nextSize (full design_column result dict, or
                         None if already at the largest preferred size)
      "load_capacity" -> barOptimizer (the existing
                         result["barArrangementOptimizer"] dict, passed
                         through unchanged)
      "balanced"      -> no extra keys
    """
    driver = result.get("designDriver")
    current_dimension = input_dict["b"]  # square column assumption, same
    # as the trial loop itself -- V1 scope is short tied square columns

    if driver is None:
        return {"branch": "balanced"}

    key = driver["key"]
    margin_ratio = driver["marginRatio"]

    if key == "minimumSteel":
        best_safe, boundary = _search_smaller_sections(input_dict, current_dimension)
        # Optimization Value Filter (Sprint 4C, Priority 1): a smaller
        # SAFE section only gets recommended if it clears the minimum
        # worthwhile area reduction -- otherwise the advisor would
        # nuisance-recommend e.g. 300->290mm for a few percent saving,
        # which review feedback flagged as technically correct but
        # practically pointless. best_safe itself is left unfiltered
        # (still the smallest SAFE preferred size, used for the boundary
        # walk); only whether it's SURFACED as a recommendation changes.
        savings = None
        meets_value_threshold = False
        if best_safe is not None:
            savings = _build_savings_summary(current_dimension, best_safe)
            meets_value_threshold = (
                savings["areaReductionPct"] / 100 >= _MIN_WORTHWHILE_AREA_REDUCTION
            )
        return {
            "branch": "minimum_steel",
            "currentDimension": current_dimension,
            "bestSafe": best_safe if meets_value_threshold else None,
            "savings": savings if meets_value_threshold else None,
            "boundary": boundary,
            # Below-threshold case still needs the candidate surfaced
            # (as "exists but not worth it"), not silently dropped --
            # see build_optimization_advisor_text's handling of this key.
            "belowThresholdCandidate": best_safe if (best_safe and not meets_value_threshold) else None,
        }

    if key == "barArrangementFeasibility":
        next_size = _search_larger_section_one_step(input_dict, current_dimension)
        return {
            "branch": "congestion",
            "currentDimension": current_dimension,
            "nextSize": next_size,
        }

    if key in ("loadCapacity", "maximumSteel") and margin_ratio > _NEAR_LIMIT_MARGIN_RATIO:
        return {
            "branch": "load_capacity",
            "barOptimizer": result.get("barArrangementOptimizer", {}),
        }

    return {"branch": "balanced"}
