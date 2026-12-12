"""
drawing/context_builder.py

build_beam_drawing_context() is the ONLY function permitted to read
geometry inputs and a verified beam result for drawing purposes. It never
computes anything — it only selects and passes through fields that
already exist, exactly like ai/capabilities/*/context_builder.py does for
explanations. The parallel is deliberate: same discipline, different
output.

Unlike EC-001's Context Builder, this one needs TWO sources: the original
input dict the user provided (design_beam() does not echo b/D/cover back
into its result) and the verified result itself.
"""

from __future__ import annotations

from typing import Any


class DrawingContextError(ValueError):
    """Raised when required geometry or result fields are missing — a
    programming error (wrong/incomplete data was passed in), not a normal
    'drawing unavailable' condition."""


_REQUIRED_INPUT_FIELDS = ("b", "D", "cover", "mainBarDia")
_REQUIRED_RESULT_FIELDS = ("recommended", "isDoubly", "asc")
# `shear` is intentionally not required: a beam design may legitimately
# have no shear check if `vu` was never supplied as an input. The renderer
# treats its absence as "no stirrups to draw," not as an error.


def build_beam_drawing_context(
    inputs: dict[str, Any], result: dict[str, Any]
) -> dict[str, Any]:
    """Build the minimal drawing context for a beam cross-section.

    Args:
        inputs: the same input_dict passed to design_beam() — geometry
            isn't echoed into the result, so it has to come from here.
        result: the dict returned by design_beam() (already verified).

    Returns:
        A small dict containing only what the SVG renderer needs.
    """
    missing_inputs = [f for f in _REQUIRED_INPUT_FIELDS if f not in inputs]
    if missing_inputs:
        raise DrawingContextError(
            f"Missing required geometry input field(s): {missing_inputs}"
        )
    missing_result = [f for f in _REQUIRED_RESULT_FIELDS if f not in result]
    if missing_result:
        raise DrawingContextError(
            f"Missing required result field(s): {missing_result} — has "
            "this result actually come from design_beam()?"
        )

    top_bars = None
    if result["isDoubly"]:
        compression_bars = result.get("compressionBars") or {}
        if compression_bars.get("fits"):
            # Only pass through fields the engine already verified via
            # select_beam_bars_with_layers — count, diameter, notation.
            # Multi-layer arrangements (layerCount > 1) are deliberately
            # excluded: a single schematic row is all Level 1/2 of the
            # drawing hierarchy supports (see Sprint 8 scope); staggered
            # or stacked layers would be inventing layout this capability
            # never verified.
            if compression_bars.get("layerCount", 1) == 1:
                layers = compression_bars.get("layers") or []
                top_bars = {
                    "count": layers[0].get("count") if layers else None,
                    "diameter": compression_bars.get("diameter"),
                    "notation": compression_bars.get("notation"),
                }

    return {
        "b": inputs["b"],
        "D": inputs["D"],
        "cover": inputs["cover"],
        "main_bar_dia": inputs["mainBarDia"],
        "recommended": result["recommended"],
        "shear": result.get("shear"),  # optional — see note above
        "is_doubly": result["isDoubly"],
        "asc": result["asc"],
        "top_bars": top_bars,
    }
