"""
ai/capabilities/engineering_design_review/reasoning.py

The Reasoning Strategy for EC-002: fixed templates that produce the six
sections from EC-002's "Engineering Review Structure" —

    1. Overall Review
    2. Structural Behaviour
    3. Drawing Review
    4. Code Compliance
    5. Engineering Observations
    6. Closing Summary

— from an EC-002 context dict (ai.capabilities.engineering_design_review
.context_builder.build_context()). Every sentence below reads a field
that's already on `context`; nothing here recalculates a ratio, guesses a
bar arrangement, or proposes a change to the design (EC-002 Stage 5).

Same Sprint-1-style deterministic template renderer as
ai.capabilities.engineering_explanation.reasoning — see that module's
docstring for why this is a fixed text renderer rather than a call to a
real local model in this sandboxed environment. EC-002 is a second
capability behind the identical AIProvider contract, not a new kind of
thing; swapping either capability's renderer for a real model later means
changing ai/providers/local_provider.py's dispatch only.

Two structural safeguards worth calling out explicitly, both carried over
from findings in EC-001's own reasoning.py:

  - Section 3 (Drawing Review) only ever repeats strings already present
    in context["drawing"]["metadata_lines"] / ["warnings"] — the same
    text the drawing itself renders (see context_builder.py). It never
    describes a bar position or count that isn't already one of those
    strings.
  - Section 5 (Engineering Observations) only applies the reassuring
    "Overdesigned/Conservative/Efficient" classification language to a
    criticalityRanking entry whose own status is SAFE. A classification
    assumes a passing check; pairing it with a check that is itself
    UNSAFE or flagged DETAILING REQUIRED produced self-contradictory
    sentences in EC-001's Sprint 3 (e.g. "does not satisfy" followed by
    "comfortable margin") — the same guard is applied here from the
    start rather than found by a later regression.
"""

from __future__ import annotations

from typing import Any

from ai.exceptions import AITaskUnsupportedError

_OBSERVATION_LANGUAGE = {
    "Overdesigned": "carries a substantial reserve beyond the demand on it",
    "Conservative": "carries a comfortable reserve beyond the demand on it",
    "Efficient": "is efficiently utilized relative to its capacity",
    "Highly Utilized": "is highly utilized, with limited spare capacity",
    "Near Limit": "sits close to its design limit",
}


def render(context: dict[str, Any]) -> dict[str, str]:
    """Render the six EC-002 sections for the given context. Raises
    AITaskUnsupportedError for member types this capability doesn't cover
    yet — callers must not treat that as a crash, only as "this
    capability isn't available for this member type yet" (same contract
    EC-001's render() already uses)."""
    member_type = context.get("member_type")
    if member_type != "beam":
        raise AITaskUnsupportedError(
            f"Engineering Design Review is not yet implemented for "
            f"member_type='{member_type}' (implemented so far: beam)."
        )

    return {
        "overall_review": _render_overall_review(context),
        "structural_behaviour": _render_structural_behaviour(context),
        "drawing_review": _render_drawing_review(context),
        "code_compliance": _render_code_compliance(context),
        "engineering_observations": _render_engineering_observations(context),
        "closing_summary": _render_closing_summary(context),
    }


def _sanitize_summary(summary: str) -> str:
    """schema.py's frozen v1.0 summary text for an UNSAFE verdict carries
    a generic boilerplate clause — "Revise section geometry or
    reinforcement." — written for report headers, meant to prompt a
    redesign. That clause is exactly what EC-002 Stage 5 forbids
    surfacing ("Do not recommend changes"). schema.py stays frozen and
    shared (Constitution: the engineering engine is the source of truth),
    so — same fix, same layer EC-001's reasoning.py already applies this
    at — this is fixed here, where EC-002 builds its own text from the
    summary field, not at the source."""
    return summary.replace(
        " Revise section geometry or reinforcement.", ""
    ).strip()


def _render_overall_review(context: dict[str, Any]) -> str:
    verdict = context["verdict"]
    summary = _sanitize_summary(context["summary"])
    return f"{summary} Overall status: {verdict}."


def _render_structural_behaviour(context: dict[str, Any]) -> str:
    is_doubly = context["isDoubly"]
    driver = context["designDriver"] or {}
    driver_label = driver.get("label", "the governing check")

    beam_type = "Doubly reinforced" if is_doubly else "Singly reinforced"
    lines = [f"{beam_type} section."]
    if is_doubly:
        lines.append(
            "Compression reinforcement is present in this section, in "
            "addition to tension reinforcement, to carry the design "
            "moment."
        )
    else:
        lines.append(
            "Tension reinforcement alone carries the design moment; no "
            "compression reinforcement is present in this section."
        )
    lines.append(f"Governing check: {driver_label}.")
    return " ".join(lines)


def _render_drawing_review(context: dict[str, Any]) -> str:
    drawing = context["drawing"]
    metadata_lines = drawing["metadata_lines"]
    warnings = drawing["warnings"]
    is_doubly = context["isDoubly"]

    beam_type = "doubly reinforced" if is_doubly else "singly reinforced"
    lines = [f"The drawing confirms a {beam_type} section."]

    if metadata_lines:
        lines.append("Drawn reinforcement: " + "; ".join(metadata_lines) + ".")

    if warnings:
        # The drawing's own warning glyph ("\u26a0 ") is presentation, not
        # content — stripped here, but the fact underneath is repeated
        # verbatim from what the drawing itself flags.
        cleaned = [w.lstrip("\u26a0").strip() for w in warnings]
        lines.append(
            "The drawing flags the following for engineering attention: "
            + " ".join(cleaned)
        )
    else:
        lines.append(
            "No unverified detailing has been introduced; all "
            "reinforcement shown on the drawing matches the verified "
            "design."
        )
    return " ".join(lines)


def _render_code_compliance(context: dict[str, Any]) -> str:
    breakdown = context["verdictBreakdown"]
    if not breakdown:
        return "No category-level check breakdown is available for this result."
    parts = [f"{entry['label']}: {entry['status']}" for entry in breakdown]
    return "Verified check categories \u2014 " + "; ".join(parts) + "."


def _render_engineering_observations(context: dict[str, Any]) -> str:
    ranking = context["criticalityRanking"] or []
    is_doubly = context["isDoubly"]
    observations: list[str] = []

    for entry in ranking[:3]:
        label = entry.get("label", "This check")
        status = entry.get("status", "SAFE")
        percent = entry.get("percent", "N/A")
        if status == "SAFE":
            classification = entry.get("classification", "")
            phrase = _OBSERVATION_LANGUAGE.get(
                classification, f"is noted at {percent} utilization"
            )
            observations.append(f"{label} {phrase} ({percent}).")
        else:
            # See module docstring: a non-SAFE entry never gets the
            # reassuring classification phrase, only a plain restatement.
            observations.append(f"{label} is currently at {percent} ({status}).")

    if is_doubly:
        observations.append(
            "Compression reinforcement is present in this design, "
            "consistent with a doubly reinforced section."
        )

    if not observations:
        return "No utilization data is available to observe."
    return " ".join(observations)


def _render_closing_summary(context: dict[str, Any]) -> str:
    verdict = context["verdict"]
    driver = context["designDriver"] or {}
    driver_label = driver.get("label", "the governing check")
    return (
        "This review summarizes verified engineering results and drawing "
        "metadata for the beam; no additional calculations were "
        f"performed. The design is currently {verdict}, governed by "
        f"{driver_label}."
    )
