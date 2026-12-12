"""
ui/tables.py
Text builders for advisory panels: footing size advisor,
optimization advisor, footing alternatives, and the F8 helpers.
No tkinter dependency.
"""
from .formatting import _footing_design_driver_text


def build_footing_optimizer_text(optimizer):
    """Foundation Sprint F7A/F7B: pure text formatting of
    result["reinforcementOptimizer"] (footing_design.py, which calls the
    existing reinforcement_optimizer.optimize_reinforcement() unmodified
    against this footing's governing Ast and spacing limit). No ranking,
    scoring, or search logic here -- same division of responsibility as
    Column's Bar Arrangement Optimizer block: the calc layer already
    produced the adequate/inadequate pools and picked "recommended" from
    Pool A only, this only renders them. Mirrors optimize_reinforcement()'s
    own field names (count, diameter, totalArea, spacing, reason) rather
    than Column's select_column_bars field names (numBars, barDiameter,
    ...), since the two optimizer engines are different functions with
    different return shapes.

    F7B: "recommended" is now guaranteed adequate (Ast >= required) by
    the calc layer -- optimize_reinforcement() never lets an
    under-provided candidate compete for that slot. This renderer adds a
    "Near Miss Alternatives" block surfacing the closest inadequate
    (Pool B) candidates with their shortfall, clearly separated from and
    never substituted for the recommendation -- visibility into what's
    close, not an invitation to adopt it.
    """
    recommended = optimizer.get("recommended")
    adequate = optimizer.get("combinations", optimizer.get("adequate", []))
    inadequate = optimizer.get("inadequate", [])
    all_adequate = optimizer.get("allAdequate", bool(adequate))

    lines = []
    if not all_adequate or not recommended or not recommended.get("count"):
        lines.append(
            "\u26a0 No bar combination within the search space reaches the "
            "required area while respecting the spacing limit."
        )
        if inadequate:
            lines.append(
                "  Closest available options fall short -- see Near Miss "
                "Alternatives below. None of these are code-compliant as "
                "shown; the footing depth, bar diameter range, or spacing "
                "limit would need to change for an adequate arrangement to "
                "exist."
            )
    else:
        lines = [
            f"\u2713 Recommended: {recommended['count']}\u2013{recommended['diameter']:.0f} mm bars "
            f"(Y{recommended['diameter']:.0f}) @ {recommended['spacing']:.0f} mm c/c",
            f"  Ast Provided = {recommended['totalArea']:,.0f} mm\u00b2",
            "",
            "Alternative Adequate Arrangements:",
        ]
        # F7B.1: recommended is adequate[0] in optimize_reinforcement()'s
        # own construction, but this renderer doesn't assume that object
        # identity holds for every caller -- compare by the fields that
        # actually identify a bar arrangement (count, diameter, spacing)
        # rather than `is`, so a fabricated or future result dict where
        # "recommended" happens to be a separate-but-equal object still
        # gets correctly excluded from the alternatives list instead of
        # silently reintroducing the duplicate this fix is for.
        def _same_arrangement(a, b):
            return (a["count"], a["diameter"], a["spacing"]) == (b["count"], b["diameter"], b["spacing"])

        others = [combo for combo in adequate if not _same_arrangement(combo, recommended)]
        if not others:
            lines.append("\nNo other adequate arrangement found in the search space.")
        for i, combo in enumerate(others[:5], start=1):
            lines.append(
                f"\n#{i}  {combo['count']}\u2013{combo['diameter']:.0f} mm @ {combo['spacing']:.0f} mm c/c\n"
                f"     Ast Provided = {combo['totalArea']:,.0f} mm\u00b2"
            )

    # F7B: Near Miss Alternatives -- top 1-3 closest Pool B candidates,
    # always labeled with their shortfall (mm² and %) and a warning marker
    # so this block can never be mistaken for a recommendation. Shown
    # whenever Pool B has entries, independent of whether Pool A also has
    # entries -- an engineer comparing "recommended" against "what almost
    # worked" is exactly the F7B validation use case.
    if inadequate:
        ast_required = optimizer.get("astRequired")
        lines += ["", "Near Miss Alternatives (NOT code-compliant -- shown for reference only):"]
        for combo in inadequate[:3]:
            shortfall = combo.get("shortfall")
            shortfall_pct = (shortfall / ast_required * 100) if ast_required else None
            pct_text = f", {shortfall_pct:.1f}%" if shortfall_pct is not None else ""
            lines.append(
                f"\n\u26a0 {combo['count']}\u2013{combo['diameter']:.0f} mm @ {combo['spacing']:.0f} mm c/c\n"
                f"     Ast Provided = {combo['totalArea']:,.0f} mm\u00b2  "
                f"(short by {shortfall:,.0f} mm\u00b2{pct_text})"
            )

    return "\n".join(lines).rstrip()


_F8_BEARING_THRESHOLDS = {
    # bearing utilization ratio → footing-size classification label
    # < 0.50  → Overdesigned  (footing is substantially larger than needed)
    # < 0.75  → Conservative  (some room; a smaller footing may still pass)
    # < 0.90  → Efficient     (good balance, no action needed)
    # < 1.00  → Highly Utilized (approaching the limit, acceptable)
    # ≥ 1.00  → Near Limit    (at or above SBC -- this is a SIZE-ADVISORY
    #           band only, not a verdict. The bearing check itself uses
    #           q <= sbc (inclusive), so a ratio of exactly 1.00 is still
    #           SAFE; only ratio > 1.00 (q > sbc) is actually UNSAFE. Read
    #           result["checks"]["bearingPressure"]["status"] for the real
    #           verdict rather than assuming from this band.
}


def _f8_size_classification(bearing_ratio):
    """Map bearing utilization ratio to a size classification label.

    Mirrors _classify_capacity_utilization (footing_design.py) but uses
    a footing-size vocabulary rather than a check-status vocabulary.
    """
    if bearing_ratio is None:
        return None
    if bearing_ratio < 0.50:
        return "Overdesigned"
    if bearing_ratio < 0.75:
        return "Conservative"
    if bearing_ratio < 0.90:
        return "Efficient"
    if bearing_ratio < 1.00:
        return "Highly Utilized"
    return "Near Limit"


def _f8_confidence(bearing_ratio, size_class):
    """F8.2C: confidence level for conservative-size advisory.

    Only meaningful when size_class is Overdesigned or Conservative;
    returns None for Efficient / Highly Utilized / Near Limit.

    Bands are calibrated so that near-threshold cases (65–75%) get Low
    confidence, avoiding aggressive suggestions that might mislead on
    borderline footings.

        bearing_ratio < 0.50  → High    (>50% headroom)
        bearing_ratio < 0.65  → Medium  (35–50% headroom)
        bearing_ratio < 0.75  → Low     (25–35% headroom — near threshold)
    """
    if size_class not in ("Overdesigned", "Conservative"):
        return None
    if bearing_ratio < 0.50:
        return "High"
    if bearing_ratio < 0.65:
        return "Medium"
    return "Low"


def _f8_governing_check(result):
    """F8.2B: return the most-critical structural check and its utilization.

    Uses result['criticalityRanking'] (already computed by footing_design.py)
    rather than re-deriving it, so the advisor always matches what the
    Criticality Ranking table shows.  Returns (label, ratio, key) or
    (None, None, None) if no ranking exists.
    """
    ranking = result.get("criticalityRanking", [])
    if not ranking:
        return None, None, None
    top = ranking[0]
    # criticalityRanking entries have label / ratio / percent / status
    # the key is not carried; recover it from designDriver if it matches
    driver = result.get("designDriver")
    key = driver["key"] if driver and driver["label"] == top["label"] else None
    return top["label"], top.get("ratio"), key


def _f8_alternative_sizes(result, input_dict):
    """F8.3: suggest candidate smaller footing plan sizes.

    Does NOT redesign.  Only generates candidate plan dimensions based on
    the current SBC utilization headroom — no depth iteration, no shear
    check.  Each candidate is annotated with its estimated bearing
    utilization (scaling from the current footing area).  The caller is
    responsible for making clear these are estimates, not verified designs.

    Returns a list of dicts:
        {side: mm, area_m2: float, bearing_util_est: float}

    Only called when size_class is Overdesigned or Conservative.  Caps
    at 3 suggestions; stops before reaching < 85% of the minimum required
    area (sq(Pu / SBC)) to avoid suggesting a footing that must fail the
    bearing check.
    """
    length = result.get("length")
    bearing_ratio = result.get("utilization", {}).get("bearingPressure", {}).get("ratio")
    if not length or bearing_ratio is None:
        return []

    sbc = input_dict.get("sbc")
    pu  = input_dict.get("pu")
    if not sbc or not pu:
        return []

    import math
    min_side_mm = math.ceil(math.sqrt((pu * 1000 / sbc)) / 100) * 100  # mm, rounded up to 100

    # Step down from current size in 100 mm increments; collect up to 3
    # candidates that are (a) smaller than current and (b) ≥ min required.
    candidates = []
    step = 100
    candidate_side = length - step
    while candidate_side >= min_side_mm and len(candidates) < 3:
        # Bearing utilization scales as (current_area / candidate_area) * current_ratio
        # because q = Pu / A — reducing area raises q proportionally.
        area_ratio = (length * length) / (candidate_side * candidate_side)
        est_util = bearing_ratio * area_ratio
        if est_util <= 1.0:   # still within SBC
            candidates.append({
                "side": candidate_side,
                "area_m2": round((candidate_side / 1000) ** 2, 2),
                "bearing_util_est": est_util,
            })
        candidate_side -= step

    return candidates


def build_footing_size_advisor(result, input_dict):
    """F8.1 + F8.2A/B/C + F8.3: classify footing size, emit advisory observations,
    and suggest candidate smaller plan sizes.

    Returns a plain string (not a list of tuples) formatted for display via
    CollapsibleSection.set_text().  All content is advisory only; no structural
    calculations are performed here and no design is modified.

    Sections:
        F8.1   Classification banner  (Overdesigned / Conservative / … / Near Limit)
        F8.2A  Metrics block          (bearing %, steel %, volume, governing check)
        F8.2B  Governing check note   (which check is closest to its limit)
        F8.2C  Confidence level       (High / Medium / Low, only for conservative cases)
        F8.3   Alternative size list  (candidate smaller sizes, estimates only)
    """
    import math

    bearing_util   = result.get("utilization", {}).get("bearingPressure", {})
    bearing_ratio  = bearing_util.get("ratio")
    bearing_pct    = bearing_ratio * 100 if bearing_ratio is not None else None

    reinf          = result.get("reinforcementEfficiency", {})
    steel_eff_pct  = reinf.get("ratio")           # already in %, e.g. 97.5
    governed_by_min = reinf.get("governingByMinimumSteel", False)
    min_steel_deficient = reinf.get("minimumSteelDeficient", False)

    length = result.get("length", 0)
    width  = result.get("width",  0)
    depth  = result.get("depth",  0)
    volume_m3 = (length / 1000) * (width / 1000) * (depth / 1000) if length and depth else None

    size_class  = _f8_size_classification(bearing_ratio)
    confidence  = _f8_confidence(bearing_ratio, size_class)
    gov_label, gov_ratio, gov_key = _f8_governing_check(result)

    if size_class is None:
        return "No advisory data available."

    lines = []

    # ── F8.1: classification banner ─────────────────────────────────────
    BANNER = {
        "Overdesigned":    "⚠ Footing is overdesigned.",
        "Conservative":    "⚠ Footing is slightly conservative.",
        "Efficient":       "✓ Footing is efficiently sized.",
        "Highly Utilized": "✓ Footing size is near optimal.",
        "Near Limit":      "⚠ Bearing pressure at or above SBC.",
    }
    lines.append(f"Classification: {size_class}")
    lines.append(BANNER.get(size_class, ""))
    lines.append("")

    # ── F8.2A: compact metrics block ────────────────────────────────────
    metrics = []
    if bearing_pct is not None:
        metrics.append(f"  Bearing Utilization : {bearing_pct:.1f}%")
    if steel_eff_pct is not None:
        if min_steel_deficient:
            label = "below IS 456 minimum"
        elif governed_by_min:
            label = "min. steel"
        else:
            label = f"{steel_eff_pct:.1f}%"
        metrics.append(f"  Steel Efficiency    : {label}")
    if volume_m3 is not None:
        metrics.append(f"  Concrete Volume     : {volume_m3:.2f} m³")
    if gov_label:
        metrics.append(f"  Governing Check     : {gov_label} ({gov_ratio * 100:.1f}%)")
    if metrics:
        lines.append("Metrics:")
        lines.extend(metrics)
        lines.append("")

    # ── F8.2C: confidence (only for conservative classifications) ────────
    if confidence:
        lines.append(f"Confidence: {confidence}")
        reason_map = {
            "High":   f"Bearing utilization is only {bearing_pct:.1f}% — substantial headroom exists.",
            "Medium": f"Bearing utilization is {bearing_pct:.1f}% — moderate headroom.",
            "Low":    f"Bearing utilization is {bearing_pct:.1f}% — near the Efficient threshold; review carefully before reducing.",
        }
        lines.append(f"  {reason_map[confidence]}")
        lines.append("")

    # ── F8.2B: governing check note ─────────────────────────────────────
    if gov_label and gov_ratio is not None:
        gov_pct = gov_ratio * 100
        if gov_key in ("oneWayShear", "punchingShear"):
            lines.append(
                f"Note: {gov_label} governs at {gov_pct:.1f}% utilization.\n"
                f"  Shear capacity is depth-dependent.  Avoid reducing footing\n"
                f"  depth without re-checking shear."
            )
        elif gov_key == "flexure":
            lines.append(
                f"Note: {gov_label} governs at {gov_pct:.1f}% utilization.\n"
                f"  Flexure demand scales with overhang.  A smaller plan reduces\n"
                f"  the cantilever and may also reduce the required steel."
            )
        elif gov_key == "bearingPressure":
            if size_class in ("Overdesigned", "Conservative"):
                lines.append(
                    f"Note: Bearing Pressure governs at {gov_pct:.1f}% utilization.\n"
                    f"  A smaller plan area will raise bearing pressure toward SBC."
                )
            # else: banner already said it — no repetition
        lines.append("")

    # ── Steel efficiency note ────────────────────────────────────────────
    if min_steel_deficient:
        lines.append(
            "Provided steel does not satisfy the IS 456 minimum reinforcement\n"
            "  requirement.  Increase the provided steel area to meet the\n"
            "  code minimum before detailing."
        )
    elif governed_by_min:
        lines.append(
            "Steel governed by IS 456 minimum, not flexure demand.\n"
            "  Normal for lightly loaded footings — no action required."
        )
    elif steel_eff_pct is not None:
        if steel_eff_pct < 50:
            lines.append(
                f"Steel efficiency is low ({steel_eff_pct:.1f}%).\n"
                f"  A shallower depth or smaller bar diameter could bring\n"
                f"  provided steel closer to the flexure demand."
            )
        elif steel_eff_pct < 75:
            lines.append(
                f"Steel efficiency is moderate ({steel_eff_pct:.1f}%).\n"
                f"  Reinforcement may be worth reviewing if economy is a priority."
            )
        # else: Excellent — metrics block already shows the number

    # ── Near Limit / UNSAFE note ─────────────────────────────────────────
    # "Near Limit" is a size-advisory classification band (bearing_ratio
    # >= 1.00) -- it does NOT necessarily mean the bearing check has
    # actually failed. The check's own status (q <= sbc, inclusive) is
    # SAFE exactly at the boundary (ratio == 100.0%), so this must read
    # the real status from result["checks"], not re-derive "UNSAFE" from
    # the ratio band alone -- doing so previously told engineers a SAFE
    # design was "flagged UNSAFE" at the 100.0% boundary.
    bearing_status = (result.get("checks", {}).get("bearingPressure") or {}).get("status")
    if size_class == "Near Limit":
        if bearing_status == "UNSAFE":
            lines.append(
                "\nBearing pressure exceeds the safe bearing capacity (UNSAFE).\n"
                "  Increasing the plan size is required before detailing."
            )
        else:
            lines.append(
                "\nBearing pressure is at the safe bearing capacity limit.\n"
                "  The design is still SAFE, but there is no further headroom; "
                "consider a modest increase in plan size for margin."
            )

    # \xe2\x94\x80\xe2\x94\x80 F8.3 \xe2\x86\x92 F8.4 cross-reference \xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\xe2\x94\x80\n    # Verified alternative configurations are generated by F8.4\n    # (generate_footing_alternatives) and displayed in the\n    # "Alternative Configurations" section below this one.\n    # No estimated/unverified sizes are emitted here.\n    if size_class in ("Overdesigned", "Conservative"):\n        lines.append("")\n        lines.append(\n            "See Alternative Configurations below for fully verified\\n"\n            "designs at nearby plan sizes (shear and punching checked)."\n        )\n
    return "\n".join(lines).rstrip()


def build_footing_alternatives_text(alt_data):
    """Format the F8.4/F8.5 alternatives dict as a plain multi-line string.

    alt_data is the dict returned by generate_footing_alternatives().
    Returns an empty string if no alternatives were generated.
    """
    if not alt_data:
        return ""
    alts = alt_data.get("alternatives", [])
    if not alts:
        return "No alternative configurations could be generated for this footing."

    current       = alt_data.get("current", {})
    best_econ     = alt_data.get("bestEconomy")
    best_balance  = alt_data.get("bestBalance")
    best_perf     = alt_data.get("bestPerformance")

    lines = []

    # ── Recommended picks (F8.5) ─────────────────────────────────────────
    # If all three best picks resolve to the current design, the
    # three-row block would just repeat identical data.  Emit a
    # single note explaining why instead.
    picks = [
        ("Best Economy    ", best_econ),
        ("Best Balance    ", best_balance),
        ("Best Performance", best_perf),
    ]
    all_current = all(p is not None and p.get("_isCurrent") for _, p in picks)

    if all_current:
        lines.append(
            "Best picks: current design\n"
            "  The current design is the minimum viable plan size for\n"
            "  this load and SBC.  Going smaller would exceed the safe\n"
            "  bearing capacity.  The table below shows larger\n"
            "  alternatives — more material, greater bearing margin."
        )
    else:
        lines.append("Best picks:")
        for label, pick in picks:
            if pick is None:
                continue
            tag = " ← current" if pick.get("_isCurrent") else ""
            lines.append(
                f"  {label}: {pick['length']:.0f} × {pick['length']:.0f} × {pick['depth']:.0f} mm"
                f"  (vol {pick['_concreteVolume']:.2f} m³,"
                f" steel ~{pick['_steelWeight']:.0f} kg,"
                f" bearing {pick['_bearingUtil'] * 100:.1f}%){tag}"
            )
    lines.append("")

    # ── Full table ────────────────────────────────────────────────────────
    header = (
        f"{'Size (L×W×D mm)':<26}"
        f"{'Bearing':>9}"
        f"{'Shear':>8}"
        f"{'Vol m³':>8}"
        f"{'Steel kg':>10}"
        f"  {'Flags'}"
    )
    lines.append(header)
    lines.append("─" * 72)

    for alt in alts:
        util    = alt.get("utilization", {})
        bearing = util.get("bearingPressure", {}).get("ratio", 0.0) * 100
        shear   = max(
            util.get("oneWayShear",   {}).get("ratio", 0.0),
            util.get("punchingShear", {}).get("ratio", 0.0),
        ) * 100
        vol     = alt["_concreteVolume"]
        steel   = alt["_steelWeight"]
        is_cur  = alt.get("_isCurrent", False)

        # Build flag string: mark the best-in-class picks
        flags = []
        if is_cur:
            flags.append("◆ current")
        if best_econ     and alt["length"] == best_econ["length"]     and not is_cur:
            flags.append("★ economy")
        if best_balance  and alt["length"] == best_balance["length"]  and not is_cur:
            flags.append("★ balance")
        if best_perf     and alt["length"] == best_perf["length"]     and not is_cur:
            flags.append("★ perf.")
        # Detailing note
        has_detailing = any(
            c.get("status") == "DETAILING REQUIRED"
            for c in alt.get("checks", {}).values()
        )
        if has_detailing:
            flags.append("⚠ detailing")

        size_str = f"{alt['length']:.0f} × {alt['length']:.0f} × {alt['depth']:.0f}"
        flag_str = "  ".join(flags) if flags else ""

        lines.append(
            f"{size_str:<26}"
            f"{bearing:>8.1f}%"
            f"{shear:>7.1f}%"
            f"{vol:>8.2f}"
            f"{steel:>10.0f}"
            f"  {flag_str}"
        )

    lines.append("─" * 72)
    lines.append(
        "All entries are fully verified designs (flexure, shear, punching).\n"
        "Detailing checks (bar spacing, development length) may still require\n"
        "review — entries flagged ⚠ detailing have at least one detailing issue."
    )

    return "\n".join(lines)


def build_optimization_advisor_text(advisor):
    branch = advisor.get("branch")

    if branch == "minimum_steel":
        current = advisor["currentDimension"]
        best = advisor.get("bestSafe")
        savings = advisor.get("savings")
        below_threshold = advisor.get("belowThresholdCandidate")
        boundary = advisor.get("boundary")
        lines = [
            "Governing Condition: Minimum Steel",
            "",
            f"Current section ({current:.0f}\u00d7{current:.0f} mm) is governed by the",
            "minimum steel requirement, not by load -- the column is larger",
            "than structurally required.",
        ]
        if best and savings:
            # Sprint 4C: only ever shown once the candidate clears the
            # area-reduction value-filter threshold -- savings is the
            # quantified justification, not just "smaller and SAFE".
            dim = best["trialDimension"]
            steel_eff_note = ""
            if best.get("reinforcementEfficiency", {}).get("governingByMinimumSteel"):
                steel_eff_note = " (code minimum governs, not load demand)"
            lines += [
                "",
                "Recommendation: Reduce section size.",
                "",
                f"Best Option: {dim:.0f}\u00d7{dim:.0f} mm  ({best['verdict']})",
                f"  Concrete reduction   = {savings['concreteVolumeReductionPct']:.1f}%",
                f"  Capacity utilization = {savings['utilizationPct']:.0f}%"
                if savings.get('utilizationPct') is not None else "",
                f"  Steel efficiency     = {savings['steelEfficiencyPct']:.0f}%{steel_eff_note}"
                if savings.get('steelEfficiencyPct') is not None else "",
                f"  Confidence           = {savings['confidence']}",
            ]
        elif below_threshold:
            # Sprint 4C value filter: a smaller SAFE section exists, but
            # the material saving doesn't clear the 10% threshold -- say
            # so explicitly rather than silently doing nothing, so the
            # engineer knows the tool considered it and chose not to push it.
            dim = below_threshold["trialDimension"]
            lines += [
                "",
                f"A smaller SAFE section exists ({dim:.0f}\u00d7{dim:.0f} mm),",
                "but the material saving is marginal (<10% reduction in",
                "concrete area). Current design retained.",
            ]
        else:
            lines += ["", "No smaller preferred section remains SAFE -- current size already near the practical minimum."]

        # Optimization Boundary Visualization (post-4C review): the search
        # already walks downward and stops at the first non-SAFE size
        # (column_design._search_smaller_sections) -- that stopping point
        # IS the next preferred size below whichever candidate is shown
        # above, with the real verdictReason already attached. This block
        # only reframes that same data as an explicit three-row
        # Current/Recommended/Next-Size-Down comparison, proving the
        # recommended size isn't arbitrary -- it's the last SAFE step
        # before the actual engineering boundary. No new search, no new
        # numbers; "recommended" here is whichever candidate the value
        # filter actually surfaced above (best, or below_threshold if the
        # saving wasn't large enough to call it a recommendation).
        shown_candidate = best or below_threshold
        if boundary and shown_candidate:
            cdim = shown_candidate["trialDimension"]
            bdim = boundary["trialDimension"]
            candidate_row_label = "Recommended" if best else "Smaller (not worth it)"
            lines += [
                "",
                "Optimization Boundary:",
                f"  {'Current':<22}: {current:.0f}\u00d7{current:.0f} mm",
                f"  {candidate_row_label:<22}: {cdim:.0f}\u00d7{cdim:.0f} mm  ({shown_candidate['verdict']})",
                f"  {'Next Size Down':<22}: {bdim:.0f}\u00d7{bdim:.0f} mm  ({boundary['verdict']})",
                f"  {'Reason':<22}: {boundary.get('verdictReason', '')}",
            ]
        elif boundary:
            # No SAFE/below-threshold candidate at all (current size is
            # already the smallest preferred size) -- boundary still
            # shows where failure would begin one step further down,
            # without a "Recommended" row since there is no recommendation.
            bdim = boundary["trialDimension"]
            lines += [
                "",
                "Optimization Boundary:",
                f"  {'Current':<22}: {current:.0f}\u00d7{current:.0f} mm",
                f"  {'Next Size Down':<22}: {bdim:.0f}\u00d7{bdim:.0f} mm  ({boundary['verdict']})",
                f"  {'Reason':<22}: {boundary.get('verdictReason', '')}",
            ]
        text = "\n".join(lines)
        return text.rstrip(), best["verdict"] if best else None

    if branch == "congestion":
        current = advisor["currentDimension"]
        next_size = advisor.get("nextSize")
        lines = [
            "Governing Condition: Bar Spacing (Congestion)",
            "",
            f"Current section ({current:.0f}\u00d7{current:.0f} mm) has bars too close",
            "together for comfortable placement and tying.",
            "",
            "Recommendation: Increase section size, not steel quantity --",
            "adding more steel at this size would worsen the congestion.",
        ]
        if next_size:
            dim = next_size["trialDimension"]
            lines += [
                "",
                f"Suggested: {dim:.0f}\u00d7{dim:.0f} mm",
                f"  Verdict = {next_size['verdict']}",
                f"  Bar Fit = {next_size.get('barFit', {}).get('status', 'N/A')}",
            ]
        else:
            lines += ["", "Already at the largest preferred section size."]
        return "\n".join(lines).rstrip(), next_size["verdict"] if next_size else None

    if branch == "load_capacity":
        bo = advisor.get("barOptimizer", {})
        recommended = bo.get("recommended")
        lines = [
            "Governing Condition: Load Capacity (near limit)",
            "",
            "Recommendation: keep the current section size for now.",
            "",
            "Step 1 -- review the Bar Arrangement Optimizer below before",
            "changing anything else:",
        ]
        if recommended:
            lines.append(
                f"  Suggested: {recommended['numBars']}-{recommended['barDiameter']:.0f} mm "
                f"(Steel Efficiency = {recommended['steelEfficiency'] * 100:.0f}%)"
            )
        else:
            lines.append("  No alternative bar arrangement available.")
        lines += [
            "",
            "If that does not give enough margin, next options (not yet",
            "computed by this tool) are: a higher concrete grade, or a",
            "larger section.",
        ]
        return "\n".join(lines).rstrip(), None

    # branch == "not_applicable": spiral columns skip the rectangular
    # section-size search -- the advisor is meaningful only for square/
    # rectangular tied columns where the PREFERRED_COLUMN_DIMENSIONS list
    # defines "next smaller size". Mark it explicitly so the panel is
    # informative rather than showing a generic "balanced" message.
    if branch == "not_applicable":
        return (
            "Optimization Advisor is not available for spiral columns.\n\n"
            "The section-size search applies only to square tied columns.\n"
            "To optimise a spiral column, adjust the diameter, concrete\n"
            "grade, or bar arrangement manually."
        ), None

    # branch == "balanced" (or unrecognised -- fail safe to the same message)
    return (
        "No optimization opportunity identified.\n\n"
        "Current design is well balanced across capacity, steel, and detailing."
    ), None