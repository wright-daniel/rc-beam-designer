"""
ai/capabilities/engineering_explanation/context_builder.py

Implements EC-001's "Inputs (Context Builder Contract)" exactly. This is
the ONLY function permitted to read a verified engineering result dict for
this capability. It must never import an engineering calculation function
— it only reads keys that schema.standardize_result() has already placed
on the result.

Allowed fields (per EC-001):
    summary, designDriver, utilization, criticalityRanking, recommended,
    member_type

Everything else on the result dict (raw geometry inputs, intermediate
calculation values, adequate/nearMiss arrangement lists, etc.) is
deliberately left out of the returned context — not because it's secret,
but because EC-001 has no use for it and including it would let the
capability drift beyond its Complexity Budget without anyone noticing.
"""

from __future__ import annotations

from typing import Any

_ALLOWED_MEMBER_TYPES = {"beam", "column", "slab", "footing"}

_REQUIRED_RESULT_FIELDS = (
    "summary",
    "designDriver",
    "utilization",
    "criticalityRanking",
    "recommended",
)


class ContextBuilderError(ValueError):
    """Raised when the given result dict isn't a verified standardized
    result — i.e. it's missing a field EC-001 requires. This is a
    programming-error signal (wrong input was passed in), not a normal
    AI-unavailable condition, so it's allowed to raise rather than degrade
    silently — the caller passed something that was never verified."""


def build_context(result: dict[str, Any], member_type: str) -> dict[str, Any]:
    """Build the minimal EC-001 context from a verified engineering result.

    Args:
        result: the dict returned by design_beam()/design_column()/etc.,
            i.e. already passed through schema.standardize_result().
        member_type: one of "beam", "column", "slab", "footing" — used only
            to select the right fixed reasoning template, never sent to the
            model as free text influencing behavior beyond that selection.

    Returns:
        A small dict containing only the fields EC-001 is allowed to use.
    """
    if member_type not in _ALLOWED_MEMBER_TYPES:
        raise ContextBuilderError(
            f"Unknown member_type '{member_type}'; expected one of "
            f"{sorted(_ALLOWED_MEMBER_TYPES)}"
        )

    missing = [f for f in _REQUIRED_RESULT_FIELDS if f not in result]
    if missing:
        raise ContextBuilderError(
            "Result dict is missing required field(s) "
            f"{missing} — has this result actually been through "
            "schema.standardize_result()?"
        )

    return {
        "member_type": member_type,
        "summary": result["summary"],
        "designDriver": result["designDriver"],
        "utilization": result["utilization"],
        "criticalityRanking": result["criticalityRanking"],
        "recommended": result["recommended"],
    }
