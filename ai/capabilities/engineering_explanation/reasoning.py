"""
ai/capabilities/engineering_explanation/reasoning.py

The Reasoning Strategy for EC-001: one fixed template per member type,
producing two SEPARATE strings — facts and interpretation — per EC-001's
"Output Structure: Facts vs Interpretation".

Implements Beam (Sprint 1) and Column (Sprint 2) — per AVR-1's resolution,
these are member-type extensions of the same capability (EC-001), not
separate capabilities. Slab/Footing remain unimplemented until their own
sprint.

IMPORTANT — what this module is, and isn't:
This is currently a deterministic text renderer, not a call to a language
model. RCDesignSuite's sandboxed build environment has no path to a real
local model backend (no access to model-weight hosts), so Sprint 1 proves
the architecture — Context Builder -> AIService -> Provider -> UI ->
failure handling — using a stand-in that satisfies the exact same
AIProvider contract a real model would. Swapping this for a real local
model (llama.cpp / Ollama) later means changing ai/providers/local_provider.py
only; nothing here, in AIService, or in the UI needs to change, because
they were never written to know the difference.
"""

from __future__ import annotations

from typing import Any

from ai.exceptions import AITaskUnsupportedError

_MARGIN_LANGUAGE = {
    "Overdesigned": "a comfortable margin before reaching its design limit",
    "Near Limit": "only a narrow margin before reaching its design limit",
    "Efficient": "an efficient, well-utilized margin relative to its design limit",
}

_STATUS_LANGUAGE = {
    "SAFE": "the design satisfies this check",
    "DETAILING REQUIRED": (
        "the structural capacity is adequate, but detailing needs attention "
        "before construction"
    ),
    "UNSAFE": "the design does not currently satisfy this check",
}


def render(context: dict[str, Any]) -> tuple[str, str]:
    """Render (facts_text, interpretation_text) for the given EC-001
    context. Raises AITaskUnsupportedError for member types Sprint 1/2
    don't implement yet — callers must not treat that as a crash, only
    as "this capability isn't available for this member type yet"."""
    member_type = context["member_type"]
    if member_type == "beam":
        return _render_beam(context)
    if member_type == "column":
        return _render_column(context)
    raise AITaskUnsupportedError(
        f"Engineering Explanation is not yet implemented for "
        f"member_type='{member_type}' (implemented so far: beam, column)."
    )


def _reinforcement_notation(recommended: dict[str, Any]) -> str:
    """Not every module's 'recommended' dict includes a pre-built
    'notation' string (beam's optimizer does; column's doesn't) — build one
    from count/diameter when it's missing, rather than special-casing each
    member type's renderer."""
    if "notation" in recommended:
        return recommended["notation"]
    count = recommended.get("count")
    diameter = recommended.get("diameter")
    if count is not None and diameter is not None:
        return f"{count}-{diameter}\u00d8"
    return "N/A"


def _sanitize_summary(summary: str) -> str:
    """Sprint 3 finding: schema.py's own frozen v1.0 summary text for an
    UNSAFE verdict includes a generic boilerplate clause — "Revise section
    geometry or reinforcement." — intended for report headers. That clause
    is a recommendation to change the design, which crosses EC-001's
    Engineering Boundary the moment it's surfaced verbatim in Facts.

    schema.py is frozen and verified (see test_schema_validation.py) and
    is never modified for AI purposes (Constitution: the engineering
    engine is the source of truth). So this is fixed here, at the point
    EC-001 builds its own Facts text from the summary field — not at the
    source, and not by changing what Inputs EC-001 is allowed to read."""
    return summary.replace(
        " Revise section geometry or reinforcement.", ""
    ).strip()


def _render_template(context: dict[str, Any], member_label: str) -> tuple[str, str]:
    """Shared rendering logic for every member type — the template shape
    (Facts: summary/governing/most-critical/recommended; Interpretation:
    governing + margin + recommendation) is identical across member types,
    per EC-001's Reasoning Strategy. Only member_label (e.g. "beam",
    "column") varies the wording."""
    driver = context["designDriver"] or {}
    top_check = (context["criticalityRanking"] or [{}])[0]
    recommended = context["recommended"] or {}
    notation = _reinforcement_notation(recommended)

    facts_lines = [
        _sanitize_summary(context["summary"]),
        f"Governing check: {driver.get('label', 'N/A')} "
        f"({driver.get('status', 'N/A')})",
        f"Most critical check: {top_check.get('label', 'N/A')} at "
        f"{top_check.get('percent', 'N/A')} ({top_check.get('classification', 'N/A')})",
        f"Recommended reinforcement: {notation if notation != 'N/A' else 'not available for this result'}",
    ]
    facts_text = "\n".join(facts_lines)

    status = driver.get("status", "SAFE")
    status_phrase = _STATUS_LANGUAGE.get(status, "the check result is noted above")

    if status == "UNSAFE":
        # Sprint 3 finding: a check's `classification` (e.g. "Overdesigned")
        # describes margin using a "low ratio = safer" assumption that does
        # not hold for every check type — for some checks a failing result
        # can still carry a classification that reads as reassuring. Pairing
        # that classification-derived margin language with an UNSAFE status
        # produced self-contradictory sentences (e.g. "does not satisfy this
        # check" followed by "comfortable margin"). For UNSAFE results, the
        # margin/classification language is dropped entirely in favor of a
        # plain factual restatement — still no recommendation, just no
        # potentially misleading reassurance either.
        interpretation_text = (
            f"This {member_label} is governed by {driver.get('label', 'the listed check')}, "
            f"where {status_phrase}. The {top_check.get('label', 'governing')} check is "
            f"the most affected, currently at {top_check.get('percent', 'N/A')}."
        )
    else:
        classification = top_check.get("classification", "")
        margin_phrase = _MARGIN_LANGUAGE.get(
            classification, "a margin relative to its design limit"
        )
        interpretation_text = (
            f"This {member_label} is governed by {driver.get('label', 'the listed check')}, "
            f"where {status_phrase}. Based on the {top_check.get('label', 'governing')} "
            f"check, the design currently sits with {margin_phrase}."
        )

    if notation != "N/A":
        interpretation_text += (
            f" The recommended reinforcement, {notation}, reflects this governing check."
        )

    return facts_text, interpretation_text


def _render_beam(context: dict[str, Any]) -> tuple[str, str]:
    return _render_template(context, "beam")


def _render_column(context: dict[str, Any]) -> tuple[str, str]:
    return _render_template(context, "column")
