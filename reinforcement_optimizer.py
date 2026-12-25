"""
reinforcement_optimizer.py
Reinforcement Optimizer Module
Generates optimal bar combinations for a given required steel area.
Direct port of server/core/reinforcementOptimizer.ts
"""

import math

from constants import VALID_BAR_DIAMETERS

# O3.1 — Candidate Quality Filter (Phase B, inserted between de-duplication
# and ranking; see optimize_reinforcement's docstring for the full
# pipeline). Caps how much excess steel a Pool A (adequate) candidate may
# carry before it's considered a serious recommendation rather than just a
# technically-valid one. Applied as totalArea / ast_required <= ratio --
# 1.50 means "no more than 50% over the required area".
#
# Set to None to disable filtering entirely (falls back to B3's pure
# lexicographic ranking over every valid, deduplicated candidate, the
# behavior before this filter existed).
#
# This is a module-level constant, not a hardcoded literal inside the
# function, specifically so call sites or future config plumbing can
# override it (e.g. `reinforcement_optimizer.MAX_EXCESS_STEEL_RATIO =
# 1.25`) without editing this file.
MAX_EXCESS_STEEL_RATIO = 1.50


def optimize_reinforcement(ast_required, max_spacing, width, max_excess_ratio=MAX_EXCESS_STEEL_RATIO):
    """Search standard bar diameter/count combinations for the lightest
    arrangement that fits within max_spacing over the given width.

    F7B — Structural Adequacy Layer:
    Candidates are split into two pools before ranking, not sorted as one
    flat list:
      Pool A (adequate)   -- totalArea >= ast_required. Eligible for
                              "recommended".
      Pool B (inadequate) -- totalArea < ast_required. Returned for
                              visibility (e.g. "near miss" / educational
                              context) but can NEVER be marked optimal or
                              returned as "recommended", regardless of how
                              little area it's short by.

    This replaces the previous single-pool sort (by `totalArea -
    ast_required`, least-excess-first), which had no floor at zero: a
    candidate just *under* ast_required sorted ahead of one comfortably
    over it, so "Recommended" could -- and on real footing designs,
    routinely did -- point at an under-reinforced combination. The old
    `total_area < ast_required * 0.95` admission gate let those
    candidates into contention in the first place; that tolerance is
    retired here in favor of the explicit two-pool split, which is the
    correct place to decide what's eligible, not a fudge factor on the
    entry filter.

    Phase B upgrade (B1-B4), on top of the F7B adequacy split above:

    B1 (validate every combination): the generation loop already rejects
    any candidate whose rounded spacing exceeds max_spacing (the binding
    geometric constraint for this wide-strip search -- see the module
    docstring's note on why this function, unlike select_beam_bars(),
    has no separate cover/fit check: footing/slab steel spread over a
    width under a MAXIMUM spacing limit has no narrow-section minimum-
    clear-spacing constraint to violate). That rejection is now named
    explicitly (_is_valid_combo) so the validation step is visible in the
    code, not just an implicit side effect of the loop bounds.

    B2 (remove duplicates): two combinations that round to the same
    (diameter, spacing) look identical on a drawing -- e.g. 19Y10 and
    20Y10 can both floor to 120mm spacing over the same width, and the
    one with fewer bars is strictly better (same spacing, less steel).
    Deduplication keeps, for each (diameter, spacing) key, the candidate
    with the fewest bars (ties broken by lower totalArea) -- see
    _dedupe_combinations.

    O3.1 (candidate quality filter, runs AFTER de-duplication, BEFORE
    ranking): strict lexicographic ranking by (bar count, spacing,
    excess) has a real failure mode once bar count ties -- e.g. for
    ast_required=1300mm², 8Y16 (+24% excess), 8Y20 (+93%), 8Y25 (+202%),
    and 8Y32 (+395%) all tie on count=8, spacing=300mm, so all four climb
    into the top-10 on spacing/excess tiebreaks even though 8Y32 is not a
    serious recommendation -- it is simply oversized. Re-ordering B3's
    priorities to put excess first would contradict the chosen "fewer
    bars first" philosophy (a separate, deliberate decision); the correct
    fix is a distinct pipeline stage that removes unrealistic candidates
    BEFORE ranking ever sees them, so the philosophy itself stays intact.
    See _filter_candidates_by_quality: keeps only candidates with
    totalArea / ast_required <= max_excess_ratio (default
    MAX_EXCESS_STEEL_RATIO = 1.50, i.e. at most 50% excess steel), with a
    safety fallback -- if the filter would eliminate every Pool A
    candidate (e.g. discrete bar diameters and 10mm spacing rounding mean
    no combination lands within the cap for this particular width/
    requirement), it is skipped entirely for that call rather than
    reporting "no adequate solution" when adequate solutions actually
    exist; pass max_excess_ratio=None to disable the filter outright.

    B3 (engineering ranking): Pool A (now filtered by O3.1 above) is
    ranked by a strict 3-tier lexicographic priority -- (bar count
    ascending, spacing descending, excess steel ascending) -- not a
    single weighted formula. A linear score like `bars*1000 - spacing +
    excess` does NOT actually guarantee tier separation: two same-bar-
    count candidates can have their spacing difference (a few mm to a
    few hundred mm) outweighed by a larger excess-steel difference (which
    can run into the thousands of mm²), so "fewer bars, then wider
    spacing, then lower excess" silently stops being true past the first
    tier. Sorting by the tuple directly has no such leakage: spacing is
    only ever compared when bar count is already equal, and excess only
    when both bar count AND spacing are equal.

    B4 (near-miss): Pool B (renamed/aliased "nearMiss" alongside the
    existing "inadequate" for backward compatibility) was already
    present from F7B -- each entry already carries `shortfall =
    ast_required - totalArea`. This upgrade adds nothing new here beyond
    the explicit alias; it was already exactly the feature requested.
    O3.1's quality filter does NOT apply to Pool B -- near-miss
    candidates are under-provided by definition, so an excess-steel
    ceiling doesn't constrain them the same way; they're already capped
    by shortfall-ascending sort + top-5 truncation.

    Pipeline order: generate -> validate (B1) -> deduplicate (B2) ->
    quality filter (O3.1, Pool A only) -> rank (B3) -> recommend.

    Returns (back-compat fields preserved, new ones added):
      astRequired, recommended, combinations (Pool A, top 10, back-compat
      alias for callers using the original field name), adequate (alias
      of combinations), inadequate (Pool B, top 5, each carrying a
      `shortfall` = ast_required - totalArea > 0), nearMiss (B4: explicit
      alias of inadequate, same content, for callers/UI copy that prefer
      that name), allAdequate (False if Pool A is empty -- i.e. no
      candidate in the search space satisfies ast_required within
      max_spacing; the caller's UI should say so explicitly rather than
      silently showing a Pool B pick as if it were a real recommendation).
    """
    adequate = []
    inadequate = []

    # Generate all possible bar combinations
    for diameter in VALID_BAR_DIAMETERS:
        area_bar = (math.pi / 4) * diameter**2

        # Try different numbers of bars
        for num_bars in range(2, 21):
            total_area = num_bars * area_bar

            # Calculate spacing
            spacing = math.floor((width * 1000) / num_bars / 10) * 10  # Round to nearest 10mm

            # B1: explicit validation -- reject any combination whose
            # rounded spacing exceeds the detailing limit. (cover/fit
            # checks are not applicable to this search shape; see
            # docstring.)
            if not _is_valid_combo(spacing, max_spacing):
                continue

            combo = {
                "count": num_bars,
                "diameter": diameter,
                "totalArea": total_area,
                "spacing": spacing,
                "isOptimal": False,
                "reason": f"{num_bars}Y{diameter}",
            }

            if total_area >= ast_required:
                adequate.append(combo)
            else:
                # required/provided are explicit, self-describing aliases
                # for ast_required/totalArea -- same values, clearer names
                # for callers/UI that display a near-miss card and want to
                # show "Required: X, Provided: Y, Short by: Z" without
                # reaching back into the outer ast_required closure variable.
                combo["required"] = ast_required
                combo["provided"] = total_area
                combo["shortfall"] = ast_required - total_area
                inadequate.append(combo)

    # B2: de-duplicate each pool by (diameter, spacing) -- two combos that
    # round to the same spacing at the same diameter are visually and
    # structurally indistinguishable on a drawing; keep the better one
    # (fewer bars, the only way they can differ once diameter+spacing
    # match).
    adequate = _dedupe_combinations(adequate)
    inadequate = _dedupe_combinations(inadequate)

    # O3.1: candidate quality filter -- removes Pool A candidates whose
    # excess steel is unrealistic (default: more than 50% over
    # ast_required) BEFORE ranking, so B3's "fewer bars first" priority
    # never gets the chance to surface an oversized candidate just
    # because it ties on bar count with a sensible one. Falls back to the
    # unfiltered pool if the filter would eliminate every candidate (see
    # _filter_candidates_by_quality) -- recommending something slightly
    # excessive beats recommending nothing when adequate options exist.
    adequate, quality_filtered = _filter_candidates_by_quality(adequate, ast_required, max_excess_ratio)

    # B3: strict 3-tier engineering ranking for Pool A -- fewer bars first,
    # then wider spacing, then lower excess steel. See docstring for why
    # this is a tuple sort rather than a weighted linear score.
    adequate.sort(key=lambda c: (c["count"], -c["spacing"], c["totalArea"] - ast_required))
    # Pool B: smallest shortfall first -- the "closest miss" surfaces first
    # among options that still can't be recommended.
    inadequate.sort(key=lambda c: c["shortfall"])

    if adequate:
        adequate[0]["isOptimal"] = True
        adequate[0]["reason"] = f"Recommended: {adequate[0]['count']}Y{adequate[0]['diameter']}"
        recommended = adequate[0]
    else:
        # No combination in the search space reaches ast_required within
        # max_spacing -- there is genuinely nothing to recommend. Returning
        # a zero-value placeholder (rather than e.g. the closest Pool B
        # candidate) keeps the "recommended is always adequate" guarantee
        # absolute; callers check this case explicitly via allAdequate.
        recommended = {
            "count": 0,
            "diameter": 0,
            "totalArea": 0,
            "spacing": 0,
            "isOptimal": False,
        }

    near_miss = inadequate[:5]
    return {
        "astRequired": ast_required,
        "combinations": adequate[:10],   # back-compat: existing callers read this as "the list"
        "adequate": adequate[:10],       # explicit alias, same content as combinations
        "inadequate": near_miss,         # near-miss / educational alternatives only
        "nearMiss": near_miss,           # B4: explicit alias, same content as inadequate
        "qualityFiltered": quality_filtered,  # O3.1: True if the excess-steel cap was actually applied
        "allAdequate": bool(adequate),
        "recommended": recommended,
    }


def _is_valid_combo(spacing, max_spacing):
    """B1: the single geometric validity rule for this search shape --
    rounded spacing must not exceed the detailing limit. Named and
    factored out so the validation step is visible in the code rather
    than an implicit side effect of an inline `if`. (totalArea >=
    ast_required is the adequacy test, not a validity test -- inadequate
    combinations are still valid/constructible, just insufficient; see
    the Pool A/Pool B split above.)
    """
    return spacing <= max_spacing


def _dedupe_combinations(combos):
    """B2: collapse combinations that round to the same (diameter,
    spacing) -- those are indistinguishable on a drawing, and whichever
    one has fewer bars is strictly better (same spacing, less steel; if
    bar count also ties, the one with smaller totalArea wins, though
    that case shouldn't arise since count+diameter+spacing fixes
    totalArea exactly).
    """
    best_by_key = {}
    for c in combos:
        key = (c["diameter"], c["spacing"])
        current = best_by_key.get(key)
        if current is None or (c["count"], c["totalArea"]) < (current["count"], current["totalArea"]):
            best_by_key[key] = c
    return list(best_by_key.values())


def _filter_candidates_by_quality(adequate, ast_required, max_excess_ratio):
    """O3.1: remove Pool A candidates whose excess steel exceeds
    max_excess_ratio (totalArea / ast_required <= max_excess_ratio) BEFORE
    B3's ranking runs, so an oversized candidate (e.g. 8Y32 at +395%
    excess) can't climb into the top-10 just because it ties on bar count
    with a sensible candidate (e.g. 8Y16 at +24%) and "wins" a spacing/
    excess tiebreak that only matters once bar count is already equal.

    Runs as a separate pipeline stage rather than reordering B3's
    priorities, specifically so the chosen "fewer bars, then wider
    spacing, then lower excess" philosophy is never compromised --
    quality filtering and ranking philosophy are independent decisions.

    Returns (filtered_list, was_filtered):
      filtered_list -- adequate, with any candidate over the ratio
                        removed, UNLESS that would remove every
                        candidate (see fallback below).
      was_filtered  -- True if the filter actually removed anything.
                        False both when max_excess_ratio is None
                        (filtering disabled) and when the fallback below
                        kicked in (so callers/UI can tell "no filtering
                        was applied" from "filtering was applied and
                        changed nothing" if that distinction matters).

    Fallback: if max_excess_ratio would eliminate every Pool A candidate
    (e.g. discrete bar diameters and 10mm spacing rounding mean nothing
    lands within the cap for this width/requirement -- this is common,
    not an edge case; see the module docstring), the filter is skipped
    for that call and the full, unfiltered adequate list is returned
    instead. The alternative -- letting an aggressive cap turn a real
    "10 adequate combinations exist" result into "none survive
    filtering" -- would be worse than the oversized-candidate problem
    this filter exists to solve: a missing recommendation is a bigger
    failure than an occasionally-generous one.
    """
    if max_excess_ratio is None or not adequate:
        return adequate, False

    filtered = [c for c in adequate if (c["totalArea"] / ast_required) <= max_excess_ratio]

    if not filtered:
        # Fallback: cap was too aggressive for this search space -- do
        # not report "nothing adequate" when adequate candidates exist.
        return adequate, False

    return filtered, len(filtered) < len(adequate)


BAR_COUNT_COST = 0.04      # per bar, as a fraction of the steel required
SMALL_BAR_PENALTY = 0.3    # main bars under 12 mm


def _bar_cost(c, ast_required):
    ratio = c["totalArea"] / ast_required if ast_required > 0 else 0.0
    return ratio + BAR_COUNT_COST * c["count"] + (SMALL_BAR_PENALTY if c["diameter"] < 12 else 0.0)


def select_beam_bars(ast_required, b, cover, stirrup_dia=8, agg_size=20, min_bars=2, max_bars=8,
                     max_clear_gap=None, max_dia=None):
    """Select a practical single-diameter, SINGLE-LAYER bar combination for
    beam tension or compression steel.

    Unlike optimize_reinforcement() (built for slab bars spread over a wide
    strip with a *maximum* spacing limit), beam bars sit in a narrow, fixed
    width and the binding constraint is a *minimum* clear spacing between
    bars (IS 456 Cl. 26.3.2): clear spacing >= max(bar dia, 25 mm,
    aggregate size + 5 mm). This checks that candidate bar counts/diameters
    physically fit inside the beam width (inside the stirrups and cover)
    with that minimum clear spacing honoured, then picks the combination
    with the least excess area over what's required. At least 2 bars are
    always provided per IS 456 detailing practice, even if 1 bar would
    technically satisfy the area.

    Notation uses the universal "count-diameterØ" form (e.g. "2-20Ø")
    rather than the British "2Y20" convention, since this is understood
    regardless of region/code background.

    CURRENT LIMITATION: this only considers a SINGLE tension/compression
    layer. For heavily reinforced beams where no single-layer combination
    physically fits the width (common in narrow, deep, high-moment beams),
    this correctly reports "no fit" rather than inventing an impossible
    one-layer arrangement -- a real two-layer (or more) arrangement may
    still be perfectly constructible. Multi-layer detailing (layer
    generation, vertical clear spacing between layers, and the resulting
    effective-depth adjustment) is a planned future enhancement and is not
    yet implemented.
    """
    available_width = b - 2 * cover - 2 * stirrup_dia
    candidates = []

    for diameter in VALID_BAR_DIAMETERS:
        if max_dia and diameter > max_dia:
            continue
        area_bar = (math.pi / 4) * diameter**2
        min_clear_spacing = max(diameter, 25, agg_size + 5)

        for num_bars in range(min_bars, max_bars + 1):
            total_area = num_bars * area_bar
            if total_area < ast_required:
                continue

            required_width = num_bars * diameter + (num_bars - 1) * min_clear_spacing
            if required_width > available_width:
                continue

            candidates.append({
                "count": num_bars,
                "diameter": diameter,
                "totalArea": total_area,
                "excessArea": total_area - ast_required,
                "clearSpacing": min_clear_spacing,
                "requiredWidth": required_width,
                "availableWidth": available_width,
                "notation": f"{num_bars}-{diameter}\u00d8",
            })

    if not candidates:
        return {
            "astRequired": ast_required,
            "recommended": None,
            "alternatives": [],
            "fits": False,
            "note": (
                "No single-diameter, single-layer combination fits this beam width "
                "with minimum clear spacing. This does not necessarily mean the beam "
                "is undersized -- a two-layer (or multi-layer) bar arrangement may "
                "still work; that is a current limitation of this tool (single-layer "
                "detailing only) rather than a structural failure."
            ),
        }

    # Tension bars must also not be too far apart (IS 456 Table 15, crack
    # control). If nothing meets that, keep the bars that fit; the caller's
    # check reports it.
    if max_clear_gap is not None:
        close = [c for c in candidates
                 if (available_width - c["count"] * c["diameter"]) / max(c["count"] - 1, 1) <= max_clear_gap]
        candidates = close or candidates

    # Rank by a simple cost: steel provided relative to steel required, plus
    # a small charge per bar (cutting, bending, placing) and a penalty for
    # main bars under 12 mm. "Fewest bars first" used to pick e.g. 2-32
    # (53% excess) over 4-20 (19%) for 1052 mm2.
    candidates.sort(key=lambda c: (_bar_cost(c, ast_required), c["count"]))
    recommended = candidates[0]

    return {
        "astRequired": ast_required,
        "recommended": recommended,
        "alternatives": candidates[1:5],
        "fits": True,
    }


def select_beam_bars_with_layers(ast_required, b, D, cover, stirrup_dia=8, agg_size=20,
                                  max_layers=3, max_bars_per_layer=8, max_clear_gap=None,
                                  max_dia=None):
    """Phase D engine: try a single layer first (reusing select_beam_bars()
    unchanged), and if nothing fits, automatically try 2 and then 3 layers
    before giving up. This is what replaces most "DETAILING REQUIRED"
    results with a real constructible layout, per the beam-detailing
    roadmap (D1/D2/D6).

    For multi-layer arrangements this also computes the steel centroid and
    the resulting *provided* effective depth (D4), since stacking bars in
    layers moves some of them further from the tension face than the single
    bar diameter the flexural design originally assumed.

    NOT yet implemented (documented limitations, deferred to a future pass):
    - D5: automatically re-verifying/recomputing Mu capacity against the
      provided (possibly reduced) effective depth -- this function reports
      the provided depth and lets the caller flag it for engineer review,
      it does not redesign the section.
    - D7: layout diagrams, D9: congestion warnings, D10: auto beam resizing.
    - Mixed-diameter layers (e.g. "3Y25 + 2Y20") -- only single-diameter,
      multi-layer combinations are tried here.
    """
    single = select_beam_bars(ast_required, b, cover, stirrup_dia, agg_size, max_bars=max_bars_per_layer,
                              max_clear_gap=max_clear_gap, max_dia=max_dia)
    if single["fits"]:
        rec = single["recommended"]
        return {
            "astRequired": ast_required,
            "fits": True,
            "layerCount": 1,
            "layers": [{"count": rec["count"], "diameter": rec["diameter"], "totalArea": rec["totalArea"]}],
            "totalArea": rec["totalArea"],
            "notation": rec["notation"],
            "diameter": rec["diameter"],
            "effectiveDepthProvided": None,  # single layer -- matches the flexural design's assumed d exactly
            "alternatives": single["alternatives"],
        }

    available_width = b - 2 * cover - 2 * stirrup_dia
    best = None

    for diameter in VALID_BAR_DIAMETERS:
        if max_dia and diameter > max_dia:
            continue
        area_bar = (math.pi / 4) * diameter**2
        min_clear_h = max(diameter, 25, agg_size + 5)
        bars_per_layer_max = int((available_width + min_clear_h) // (diameter + min_clear_h))
        if bars_per_layer_max < 2:
            continue

        # IS 456 Cl. 26.3.3: vertical clear distance between bar layers
        # >= 15 mm, >= 2/3 of nominal max aggregate size, and >= bar diameter
        # (greatest governs).
        vertical_clear = max(15, (2 / 3) * agg_size, diameter)

        for layer_count in range(2, max_layers + 1):
            n_total_min = math.ceil(ast_required / area_bar)
            if n_total_min > bars_per_layer_max * layer_count:
                continue  # even maxing out every layer can't reach the required area

            base, rem = divmod(n_total_min, layer_count)
            layer_counts = sorted(
                (base + (1 if i < rem else 0) for i in range(layer_count)), reverse=True
            )  # extra bars go in the layer nearest the tension face
            if any(c > bars_per_layer_max or c < 1 for c in layer_counts):
                continue

            total_area = n_total_min * area_bar

            # Distance of each layer's bar centerline from the extreme
            # tension fibre, stacking outward from the support/stirrup cage.
            y = [cover + stirrup_dia + diameter / 2]
            for _ in range(1, layer_count):
                y.append(y[-1] + diameter + vertical_clear)

            # Sanity guard: bar layers shouldn't stack past mid-depth -- if
            # they do, this isn't a constructible beam section regardless of
            # area, and a deeper/wider section is genuinely needed.
            if y[-1] + diameter / 2 > D * 0.6:
                continue

            d_layers = [D - yi for yi in y]
            d_provided = sum(c * area_bar * d for c, d in zip(layer_counts, d_layers)) / total_area

            candidate = {
                "diameter": diameter,
                "layerCount": layer_count,
                "layerBars": layer_counts,
                "totalArea": total_area,
                "excessArea": total_area - ast_required,
                "verticalClearSpacing": vertical_clear,
                "horizontalClearSpacing": min_clear_h,
                "effectiveDepthProvided": d_provided,
                "notation": " + ".join(f"{c}-{diameter}\u00d8" for c in layer_counts),
            }
            if best is None or (candidate["layerCount"], candidate["excessArea"]) < (best["layerCount"], best["excessArea"]):
                best = candidate

    if best is None:
        return {
            "astRequired": ast_required,
            "fits": False,
            "layerCount": None,
            "layers": [],
            "totalArea": 0,
            "notation": None,
            "note": (
                f"No constructible arrangement up to {max_layers} layers fits this beam "
                "section with minimum clear spacing -- increase beam width or depth, or "
                "use a higher concrete/steel grade to reduce the required steel area."
            ),
        }

    return {
        "astRequired": ast_required,
        "fits": True,
        "layerCount": best["layerCount"],
        "layers": [
            {"count": c, "diameter": best["diameter"], "totalArea": c * (math.pi / 4) * best["diameter"] ** 2}
            for c in best["layerBars"]
        ],
        "totalArea": best["totalArea"],
        "notation": best["notation"],
        "diameter": best["diameter"],
        "effectiveDepthProvided": best["effectiveDepthProvided"],
        "verticalClearSpacing": best["verticalClearSpacing"],
        "horizontalClearSpacing": best["horizontalClearSpacing"],
    }


def generate_bar_mark(element_type, bar_number):
    type_prefix = element_type[0].upper() if element_type else ""
    return f"{type_prefix}{bar_number}"


def calculate_bar_weight(diameter, length):
    """Weight = (pi/4) x d^2 x L x rho / 10^6
    where d is in mm, L is in mm, rho is 7850 kg/m^3
    Simplified: weight (kg) = (d^2 x L) / 162.28"""
    return (diameter**2 * length) / 162.28
