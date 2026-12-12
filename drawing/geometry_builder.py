"""
drawing/geometry_builder.py

Beam Drawing Module v2 — Phase 1/2/7/8.

compute_beam_geometry() is responsible ONLY for numbers: beam outline,
cover line, stirrup outline, bar positions (bottom + top), dimension
line coordinates, and the auto-scale factor. It knows nothing about
notation strings ("3-32Ø"), warning wording, or metadata formatting —
that's metadata_builder.py's job. This split mirrors the reason
layout.py was originally split from svg_renderer.py: geometry computed
once, consumed by anything that needs coordinates (a renderer, a test,
a future DXF exporter) without re-deriving it.

calculate_bar_positions() is the one required function from the v2 spec:
bottom and top rows call the exact same function (only the row's y and
count/diameter differ) — there is deliberately no separate
"calculate_top_positions" that could drift from the bottom-row math.
"""

from __future__ import annotations

from typing import Any, Optional

# Auto-scaling (Phase 8): scale = min(available_w / beam_w, available_h /
# beam_h), same formula as the spec. "Available" here is a fixed target
# drawing region rather than the live Tkinter canvas size — see the
# module-level note in ui/drawing_panel.py for why a true resize-driven
# scale wasn't done in this pass.
DRAWING_REGION_W = 380.0  # px
DRAWING_REGION_H = 420.0  # px
MIN_SCALE = 0.25
MAX_SCALE = 2.2


def compute_scale(b: float, D: float) -> float:
    raw = min(DRAWING_REGION_W / b, DRAWING_REGION_H / D)
    return max(MIN_SCALE, min(MAX_SCALE, raw))


def calculate_bar_positions(
    beam_width_px: float, cover_px: float, stirrup_px: float,
    bar_dia_px: float, number_of_bars: int, y: float,
) -> tuple[list[tuple[float, float, float]], bool]:
    """Equal center-to-center spacing, centered in the beam width, offset
    inside the stirrup by cover + stirrup diameter + bar radius. Used
    identically for the bottom row and the top row — only `y` and the
    count/diameter arguments differ between the two calls.

    Returns (positions, congested) where positions is a list of
    (x, y, radius) in the same coordinate space as beam_width_px (i.e.
    the beam's local x=0 left face — caller offsets by x0), and
    congested is True if the verified count/diameter could not fit
    without clamping to minimum non-overlapping spacing.
    """
    bar_r = max(3.0, bar_dia_px / 2)
    inset = cover_px + stirrup_px + bar_r
    if number_of_bars == 1:
        return [(beam_width_px / 2, y, bar_r)], False

    usable_width = beam_width_px - 2 * inset
    step = usable_width / (number_of_bars - 1)
    min_step = 2 * bar_r  # bars touching, not overlapping
    congested = False
    if step < min_step:
        # Honest-geometry rule (unchanged from v1): the verified count/
        # diameter genuinely doesn't fit in one row at this width. Clamp
        # to the minimum non-overlapping spacing and flag it, rather than
        # drawing physically impossible overlapping bars or inventing a
        # multi-layer arrangement the verified result never specified.
        step = min_step
        congested = True
    positions = [(inset + i * step, y, bar_r) for i in range(number_of_bars)]
    return positions, congested


def compute_beam_geometry(
    b: float, D: float, cover: float,
    stirrup_dia: Optional[float],
    bottom_count: Optional[int], bottom_dia: float,
    top_count: Optional[int], top_dia: Optional[float],
) -> dict[str, Any]:
    """All geometry in absolute px, with (0, 0) as this drawing's own
    local origin — layout.py offsets everything into the final canvas."""
    scale = compute_scale(b, D)
    bw, bh = b * scale, D * scale
    cover_px = cover * scale
    stirrup_px = (stirrup_dia * scale) if stirrup_dia is not None else 0.0

    outline = {"x": 0.0, "y": 0.0, "w": bw, "h": bh}
    cover_rect = {
        "x": cover_px, "y": cover_px,
        "w": bw - 2 * cover_px, "h": bh - 2 * cover_px,
    }
    stirrup_rect = None
    if stirrup_dia is not None:
        stirrup_rect = {
            "x": cover_px, "y": cover_px,
            "w": bw - 2 * cover_px, "h": bh - 2 * cover_px,
        }

    bottom_bars: list[tuple[float, float, float]] = []
    bottom_congested = False
    if bottom_count:
        bar_dia_px = bottom_dia * scale
        bar_r = max(3.0, bar_dia_px / 2)
        bottom_y = bh - (cover_px + stirrup_px + bar_r)
        bottom_bars, bottom_congested = calculate_bar_positions(
            bw, cover_px, stirrup_px, bar_dia_px, bottom_count, bottom_y
        )

    top_bars: list[tuple[float, float, float]] = []
    top_congested = False
    if top_count:
        bar_dia_px = top_dia * scale
        bar_r = max(3.0, bar_dia_px / 2)
        top_y = cover_px + stirrup_px + bar_r
        top_bars, top_congested = calculate_bar_positions(
            bw, cover_px, stirrup_px, bar_dia_px, top_count, top_y
        )

    # Dimension lines (Phase 7): horizontal (width) below the section,
    # vertical (depth) to the left. Extension lines run from the beam's
    # own corners out to the dimension line itself, per standard
    # engineering-drawing convention.
    dim_offset = 22.0
    dim_h = {
        "x1": 0.0, "x2": bw, "y": bh + dim_offset,
        "ext_from_y": bh, "text": f"{b:.0f}",
    }
    dim_v = {
        "y1": 0.0, "y2": bh, "x": -dim_offset,
        "ext_from_x": 0.0, "text": f"{D:.0f}",
    }

    return {
        "scale": scale, "bw": bw, "bh": bh,
        "outline": outline, "cover_rect": cover_rect, "stirrup_rect": stirrup_rect,
        "bottom_bars": bottom_bars, "bottom_congested": bottom_congested,
        "top_bars": top_bars, "top_congested": top_congested,
        "dim_h": dim_h, "dim_v": dim_v,
    }
