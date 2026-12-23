"""
ui/recommendations.py
Recommendation card builders for each structural element.
Consumes rule tables from engineering/rules/ and returns
lists of card dicts consumed by populate_recommendations().
No tkinter dependency.
"""
from engineering.rules.beam_rules    import BEAM_RECOMMENDATION_RULES, BEAM_DEFICIT_FALLBACK
from engineering.rules.slab_rules    import SLAB_RECOMMENDATION_RULES, SLAB_DEFICIT_FALLBACK
from engineering.rules.column_rules  import (COLUMN_RECOMMENDATION_RULES, COLUMN_DEFICIT_FALLBACK,
                                              COLUMN_DETAILING_CHECK_KEYS)
from engineering.rules.footing_rules import FOOTING_RECOMMENDATION_RULES, FOOTING_DEFICIT_FALLBACK


def _build_single_recommendation_card(key, check, rules, deficit_fallback):
    """Build one recommendation card for a single check, or None if the
    check isn't flagged / has no matching rule. Factored out of
    _build_recommendation_cards so Slab can call it directly for most
    checks while special-casing development length (Main + Secondary)
    into one merged card via _build_slab_dev_length_card instead of two
    near-duplicate ones -- see build_slab_recommendations.
    """
    if check.get("status") not in ("UNSAFE", "DETAILING REQUIRED"):
        return None
    rule = rules.get(key)
    if not rule:
        return None
    required = check.get("required")
    provided = check.get("provided")
    # Sprint 2B item 2: deficit = required - provided, shown only for
    # rules where that direction is the actual shortfall (dev length,
    # minimum steel) -- not blindly applied to every rule, since for
    # e.g. maximumSteel/shear-spacing checks the failure direction is
    # reversed (provided > required) and "required - provided" there
    # would be a negative, confusing number rather than a deficit.
    deficit = None
    if rule.get("deficit_label") and isinstance(required, (int, float)) and isinstance(provided, (int, float)):
        # The check can give its own shortfall where required - provided is
        # not one; None means a bigger size there would not help.
        deficit = check["deficit"] if "deficit" in check else required - provided
    # Action text may contain a "{deficit:.0f}"-style placeholder (see
    # BEAM_RECOMMENDATION_RULES, e.g. "Increase support width by at least
    # {deficit:.0f} mm") so the suggestion uses this design's actual
    # computed shortfall instead of staying generic. Resolved here,
    # where `deficit` is already known, rather than in
    # populate_recommendations -- keeps that function a pure renderer
    # with no knowledge of template syntax. If deficit is unavailable
    # for some reason (shouldn't happen for rules that define one of
    # these templated actions, but checked defensively rather than
    # risking a crash), fall back to the fixed plain wording in
    # BEAM_DEFICIT_FALLBACK -- a numeric format spec like ":.0f"
    # can't accept a non-numeric placeholder, so the fallback has to
    # be an explicit literal per key, not a parsed/derived string.
    resolved_actions = []
    for text, impact in rule["actions"]:
        if "{deficit" in text:
            if check.get("deficit", 0) is None:
                continue
            if deficit is not None:
                resolved_actions.append((text.format(deficit=deficit), impact))
            else:
                resolved_actions.append((deficit_fallback[key], impact))
        else:
            resolved_actions.append((text, impact))
    return {
        "title": rule["title"],
        "status": check.get("status"),
        "required_label": rule["required_label"],
        "provided_label": rule["provided_label"],
        "unit": rule["unit"],
        "required": required,
        "provided": provided,
        "deficit_label": rule.get("deficit_label"),
        "deficit": deficit,
        "detail": check.get("message") or check.get("recommendation") or check.get("note"),
        "actions": resolved_actions,
    }


def _build_recommendation_cards(checks, rules, deficit_fallback):
    """Shared engine behind build_recommendations (Beam): turn UNSAFE/
    DETAILING REQUIRED checks into actionable recommendation cards, one
    per check, in check-dict order. Pure presentation -- reuses required/
    provided values and any message/recommendation/note text the design
    module already computed; adds no new engineering calculations.
    `rules` and `deficit_fallback` are the only inputs that differ between
    Beam and Slab. (Slab no longer calls this directly -- see
    build_slab_recommendations, which needs to special-case development
    length into a merged card -- but Beam's call site is unaffected.)
    """
    cards = []
    for key, check in checks.items():
        card = _build_single_recommendation_card(key, check, rules, deficit_fallback)
        if card:
            cards.append(card)
    return cards


def build_recommendations(result):
    """Beam entry point -- see _build_recommendation_cards. Behavior is
    unchanged from before the Slab S2-S6 migration; only the shared logic
    moved into a parameterized helper so Slab could reuse it."""
    return _build_recommendation_cards(result.get("checks", {}), BEAM_RECOMMENDATION_RULES, BEAM_DEFICIT_FALLBACK)


def _build_slab_dev_length_card(checks):
    """Slab-only merge: Main and Secondary development-length checks share
    their support geometry (Support Width / Cover / Straight Length --
    see the Development Length Review's "Common Geometry" block), so two
    separate recommendation cards mostly repeated the same "increase
    support width" action twice. This builds one "Development Length
    Review" card instead, with one shortfall line per flagged layer and a
    single shared Suggested Actions list. The support-width action is
    sized to the LARGER of the two shortfalls -- a single geometry change
    has to clear whichever layer needs more, and doing so automatically
    clears the other. Returns None if neither layer is flagged (nothing
    to recommend).
    """
    dl = checks.get("developmentLength")
    dls = checks.get("developmentLengthSecondary")
    flagged = []
    if dl and dl.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        flagged.append(("Main Steel Shortfall", max(dl["required"] - dl["provided"], 0)))
    if dls and dls.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        flagged.append(("Secondary Steel Shortfall", max(dls["required"] - dls["provided"], 0)))
    if not flagged:
        return None

    max_deficit = max(value for _, value in flagged)
    return {
        "title": "Development Length Review",
        "detail": None,
        "lines": [(label, f"{value:.0f} mm") for label, value in flagged],
        "actions": [
            (f"Increase support width by at least {max_deficit:.0f} mm", "High"),
            ("Provide hooks/bends", "Medium"),
            ("Extend anchorage length", "Medium"),
        ],
    }


def build_slab_recommendations(result):
    """Slab entry point. Walks checks in their natural dict order (same
    position development length already occupied) and, for every check
    except developmentLength/developmentLengthSecondary, builds a card the
    same way Beam does via _build_single_recommendation_card. Those two
    checks are absorbed into a single merged card from
    _build_slab_dev_length_card instead of one card each.
    """
    checks = result.get("checks", {})
    cards = []
    for key, check in checks.items():
        if key == "developmentLengthSecondary":
            continue  # absorbed into the merged card below
        if key == "developmentLength":
            dev_card = _build_slab_dev_length_card(checks)
            if dev_card:
                cards.append(dev_card)
            continue
        card = _build_single_recommendation_card(key, check, SLAB_RECOMMENDATION_RULES, SLAB_DEFICIT_FALLBACK)
        if card:
            cards.append(card)
    return cards


def _build_column_detailing_card(checks):
    """Column 2.0 Sprint 2: merge tieSpacing/minimumBarCount/tieDiameter
    into a single 'Detailing Review' card. Extended for spiral columns to
    also cover spiralPitch, spiralDiameter, helixVolumeRatio -- the same
    "one card, not three near-duplicates" rationale applies. All lookups
    use checks.get(...) so tied-only keys silently yield None for spiral
    results and vice versa, keeping the function safe for both types.
    Returns None if none of the detailing checks are flagged.
    """
    bars        = checks.get("minimumBarCount")
    tie_dia     = checks.get("tieDiameter")
    tie_spacing = checks.get("tieSpacing")
    arrangement = checks.get("barArrangementFeasibility")
    sp_pitch    = checks.get("spiralPitch")
    sp_dia      = checks.get("spiralDiameter")
    helix       = checks.get("helixVolumeRatio")

    lines = []
    actions = []

    # ── Shared check ──────────────────────────────────────────────────────
    if bars and bars.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        deficit = max(bars["required"] - bars["provided"], 0)
        lines.append(("Minimum Bar Count Deficit", f"{deficit:.0f} bar{'s' if deficit != 1 else ''}"))
        actions.append((f"Provide at least {bars['required']:.0f} longitudinal bars", "High"))

    # ── Tied-column detailing ─────────────────────────────────────────────
    if tie_dia and tie_dia.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        deficit = max(tie_dia["required"] - tie_dia["provided"], 0)
        lines.append(("Tie Diameter Shortfall", f"{deficit:.0f} mm"))
        actions.append((f"Increase tie diameter to at least {tie_dia['required']:.0f} mm", "High"))
    if tie_spacing and tie_spacing.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        excess = max(tie_spacing["provided"] - tie_spacing["required"], 0)
        lines.append(("Tie Spacing Excess", f"{excess:.0f} mm"))
        actions.append((f"Reduce tie spacing by at least {excess:.0f} mm", "High"))
        actions.append(("Increase confinement near column ends", "Medium"))
    if arrangement and arrangement.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        deficit = max(arrangement["required"] - arrangement["provided"], 0)
        lines.append((
            "Bar Clear Spacing Deficit",
            f"{deficit:.0f} mm short of the {arrangement['required']:.0f} mm minimum",
        ))
        actions.append(("Review bar arrangement (consider fewer, larger-diameter bars)", "High"))
        actions.append(("Increase column section size", "Medium"))

    # ── Spiral-column detailing ───────────────────────────────────────────
    if sp_dia and sp_dia.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        deficit = max(sp_dia["required"] - sp_dia["provided"], 0)
        lines.append(("Spiral Diameter Shortfall", f"{deficit:.0f} mm"))
        actions.append((f"Increase spiral bar diameter to at least {sp_dia['required']:.0f} mm", "High"))
    if sp_pitch and sp_pitch.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        pitch_val = sp_pitch.get("provided", 0)
        min_p = sp_pitch.get("required", 0)
        max_p = sp_pitch.get("maxAllowed", 0)
        lines.append(("Spiral Pitch Out of Range", f"{pitch_val:.0f} mm (valid: {min_p:.0f}–{max_p:.0f} mm)"))
        actions.append((
            f"Adjust pitch to be between {min_p:.0f} mm and {max_p:.0f} mm (IS 456 Cl. 26.5.3.2(a))",
            "High",
        ))
        actions.append(("Increase column diameter to enlarge core diameter and widen pitch range", "Medium"))
    if arrangement and arrangement.get("status") in ("UNSAFE", "DETAILING REQUIRED") and sp_dia:
        # barArrangementFeasibility fires for spiral too; action wording differs
        pass  # already appended above -- no duplicate
    if helix and helix.get("status") in ("UNSAFE", "DETAILING REQUIRED"):
        lines.append((
            "Helix Volume Ratio (IS 456 Cl. 39.4.1)",
            f"Provided {helix['provided']:.5f} < Required {helix['required']:.5f}",
        ))
        actions.append((
            "The 5% capacity enhancement (IS 456 Cl. 39.4) has not been applied. "
            "Use a smaller pitch or larger spiral bar to satisfy Cl. 39.4.1.",
            "Medium",
        ))

    if not lines:
        return None

    return {
        "title": "Detailing Review",
        "detail": None,
        "lines": lines,
        "actions": actions,
    }


def build_column_recommendations(result):
    """Column 2.0 Sprint 2 entry point. Capacity and Reinforcement checks
    each get their own card via the shared single-check builder (same as
    Beam); the three Detailing checks (tieSpacing/minimumBarCount/
    tieDiameter) are absorbed into one merged card instead of up to
    three near-duplicate ones -- see _build_column_detailing_card.

    Deliberately does NOT add "SAFE design" advisory cards (e.g. "Column
    is lightly loaded" / "near capacity") even though an earlier draft of
    this spec described them as recommendation cards: that would duplicate
    build_column_notes, which already surfaces those exact observations
    (same capacity-utilization classification, now column_design.
    _classify_capacity_utilization as of Sprint 4A) as Engineering Notes.
    Recommendations are reserved for UNSAFE/DETAILING REQUIRED checks
    only, everywhere else in this codebase (see build_recommendations /
    build_slab_recommendations) -- adding a passing-design recommendation
    card here would be the inconsistency, not the fix.
    """
    checks = result.get("checks", {})
    cards = []
    for key, check in checks.items():
        if key in COLUMN_DETAILING_CHECK_KEYS:
            continue  # merged below, not handled per-check
        card = _build_single_recommendation_card(
            key, check, COLUMN_RECOMMENDATION_RULES, COLUMN_DEFICIT_FALLBACK
        )
        if card:
            cards.append(card)
    detailing_card = _build_column_detailing_card(checks)
    if detailing_card:
        cards.append(detailing_card)
    return cards


def build_footing_recommendations(result):
    """Foundation Sprint F6 entry point. See _build_recommendation_cards
    (shared engine) -- behavior is one card per flagged check, in
    check-dict order, same as Beam. Pure presentation over the
    required/provided/status fields footing_design.py already computes;
    adds no new engineering calculations. Recommendations are reserved
    for UNSAFE/DETAILING REQUIRED checks only (build_footing_notes
    already covers passing-but-noteworthy observations) -- same
    division of responsibility as every other module.
    """
    return _build_recommendation_cards(
        result.get("checks", {}), FOOTING_RECOMMENDATION_RULES, FOOTING_DEFICIT_FALLBACK
    )