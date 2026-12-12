"""
ai/capabilities/engineering_design_review/context_builder.py

Implements EC-002's "Stage 2 — Context Builder" exactly:

    Currently EC-001 builds context from Result Dictionary.
    EC-002 should build context from Verified Result Dictionary
    + Drawing Metadata.

build_context() is the ONLY function permitted to assemble review context
for this capability, and it computes nothing itself:

  - The verified engineering result comes straight from
    beam_design.design_beam() (already passed through
    schema.standardize_result()) — read, never recalculated.
  - The drawing metadata comes straight from
    drawing.context_builder.build_beam_drawing_context() and
    drawing.layout.compute_beam_cross_section_layout() — the exact same
    two functions ui/drawing_panel.py calls to render the on-screen
    drawing. This capability never computes a bar position or a
    congestion flag of its own; it reads the literal metadata/warning
    strings the drawing itself displays.

That second point is what makes this "the AI consuming the drawing"
(EC-002 Overall Workflow) rather than a second, parallel drawing
description that could quietly drift from what's actually drawn: the
Drawing Review section (see reasoning.py) can only ever repeat text that
also appears on the rendered drawing.
"""

from __future__ import annotations

from typing import Any

from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.layout import compute_beam_cross_section_layout

# EC-002's Overall Workflow is beam-specific end to end (Beam Inputs ->
# beam_design.py -> Drawing). Column/Slab/Footing have no drawing module
# yet (see drawing/__init__.py), so there is no drawing metadata to
# combine with their results — this capability is not implementable for
# them until that exists, same reasoning EC-001 originally used to scope
# Sprint 1 to Beam.
_ALLOWED_MEMBER_TYPES = {"beam"}

_REQUIRED_RESULT_FIELDS = (
    "verdict",
    "verdictReason",
    "verdictBreakdown",
    "summary",
    "designDriver",
    "criticalityRanking",
    "utilization",
    "recommended",
    "isDoubly",
)


class ContextBuilderError(ValueError):
    """Raised when the given (inputs, result) pair isn't a verified,
    drawable beam design — i.e. a required result field is missing, or
    the drawing context itself can't be built (see
    drawing.context_builder.DrawingContextError). This is a
    programming-error signal (wrong/incomplete data was passed in), not a
    normal "review unavailable" condition — the caller passed something
    that was never verified, or was never drawable."""


def build_context(
    inputs: dict[str, Any], result: dict[str, Any], member_type: str = "beam"
) -> dict[str, Any]:
    """Build the EC-002 context from a verified beam result plus its
    drawing metadata.

    Args:
        inputs: the same input_dict passed to design_beam() — needed
            because the drawing context requires it too (b/D/cover
            aren't echoed into the result; see
            drawing/context_builder.py's docstring).
        result: the dict returned by design_beam() (already verified via
            schema.standardize_result()).
        member_type: currently only "beam" is supported (see
            _ALLOWED_MEMBER_TYPES above).

    Returns:
        A small dict containing only the fields EC-002 is allowed to use:
        verified result fields (verdict, verdictReason, verdictBreakdown,
        summary, designDriver, criticalityRanking, utilization,
        recommended, isDoubly), a minimal section-geometry echo (b, D,
        cover — for section identification only, never recomputed), and
        the drawing's own metadata/warning strings.
    """
    if member_type not in _ALLOWED_MEMBER_TYPES:
        raise ContextBuilderError(
            f"Engineering Design Review is only implemented for "
            f"member_type='beam' so far (got '{member_type}')."
        )

    missing = [f for f in _REQUIRED_RESULT_FIELDS if f not in result]
    if missing:
        raise ContextBuilderError(
            "Result dict is missing required field(s) "
            f"{missing} — has this result actually been through "
            "schema.standardize_result()?"
        )

    try:
        drawing_context = build_beam_drawing_context(inputs, result)
    except DrawingContextError as exc:
        raise ContextBuilderError(
            f"Engineering Design Review needs a drawable beam design: {exc}"
        ) from exc

    layout = compute_beam_cross_section_layout(drawing_context)
    drawing_metadata_lines = [
        shape["text"] for shape in layout["shapes"] if shape["kind"] == "metadata_line"
    ]
    drawing_warnings = [
        shape["text"] for shape in layout["shapes"] if shape["kind"] == "warning"
    ]

    return {
        "member_type": member_type,
        "verdict": result["verdict"],
        "verdictReason": result["verdictReason"],
        "verdictBreakdown": result["verdictBreakdown"],
        "summary": result["summary"],
        "designDriver": result["designDriver"],
        "criticalityRanking": result["criticalityRanking"],
        "utilization": result["utilization"],
        "recommended": result["recommended"],
        "isDoubly": result["isDoubly"],
        "section": {
            "b": inputs["b"],
            "D": inputs["D"],
            "cover": inputs["cover"],
        },
        "drawing": {
            "metadata_lines": drawing_metadata_lines,
            "warnings": drawing_warnings,
        },
    }
