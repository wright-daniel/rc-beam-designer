"""
drawing/metadata_builder.py

Beam Drawing Module v2 — Phase 1/4/5/6.

compute_beam_metadata() produces exactly two things: a short metadata
strip (bottom/top/stirrup notation — nothing an engineer doesn't need,
nothing already shown in the Results panel) and a warnings list (each
entry a single line, only present when something is actually unusual).
It never computes a coordinate — that's geometry_builder.py's job.

Per Phase 4 of the spec, this deliberately does NOT repeat b, D, or
cover (already in the Results panel), and does NOT explain routine,
successfully-drawn reinforcement (if the bars are drawn, the drawing
already says so — no "shown schematically" caption is needed). A
warning only appears for something that ISN'T shown, or isn't normal.
"""

from __future__ import annotations

from typing import Any, Optional


def compute_beam_metadata(
    recommended: dict[str, Any],
    top_notation: Optional[str],
    shear: Optional[dict[str, Any]],
) -> list[str]:
    lines = [f"Bottom: {recommended.get('notation', 'N/A')}"]
    if top_notation:
        lines.append(f"Top: {top_notation}")
    stirrup_label = shear.get("notation") if shear else None
    lines.append(f"Stirrups: {stirrup_label or 'not checked (no vu supplied)'}")
    return lines


def compute_beam_warnings(
    bottom_congested: bool, bottom_notation: str,
    is_doubly: bool, top_bars: Optional[dict[str, Any]],
    top_congested: bool, asc: float,
) -> list[str]:
    warnings: list[str] = []
    if bottom_congested:
        warnings.append(
            f"Bottom reinforcement ({bottom_notation}) congested — shown at "
            f"minimum spacing; actual detailing may need multiple layers."
        )
    if is_doubly:
        top_count = top_bars.get("count") if top_bars else None
        if top_count and top_congested:
            top_notation = top_bars.get("notation")
            warnings.append(
                f"Top reinforcement ({top_notation}) congested — shown at "
                f"minimum spacing; actual detailing may need multiple layers."
            )
        elif not top_count:
            # No verified single-layer compression arrangement — see
            # Sprint 8's rule in context_builder.py. Drawing a layout here
            # would be inventing geometry the verified result never
            # specified, so this is the one case where we say "not shown"
            # rather than draw anything.
            warnings.append(
                f"Compression reinforcement not shown — {asc:.0f} mm\u00b2 "
                f"required, no verified single-layer arrangement."
            )
    return warnings
