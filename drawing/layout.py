"""
drawing/layout.py

Beam Drawing Module v2 — Phase 1/9 (orchestrator).

compute_beam_cross_section_layout() is the ONLY place that turns
geometry (geometry_builder.py) and metadata/warnings (metadata_builder.py)
into a single, absolute-positioned list of shapes a renderer can draw
with zero engineering logic of its own. It computes NO geometry itself
(that's geometry_builder's job) and invents NO wording (that's
metadata_builder's job) — it only lays out fixed regions (header,
drawing, metadata, warnings — Phase 9) and offsets everything into them.

This is a full v2 redesign of what was previously a single monolithic
function: the old layout.py computed bar positions, note text, AND
canvas placement all in one place. That mixing is exactly what the v2
spec's "Files to Modify" section calls out — geometry, metadata, and
layout are now three separate, independently testable modules.
"""

from __future__ import annotations

from typing import Any

from drawing.geometry_builder import compute_beam_geometry
from drawing.metadata_builder import compute_beam_metadata, compute_beam_warnings

MARGIN = 16
HEADER_H = 22
LEFT_DIM_SPACE = 42  # room for the vertical dimension line + rotated label
DIM_LABEL_GAP = 40   # room below the beam for the horiz. dimension line
                     # (geometry_builder's dim_offset=22) + its label
                     # (+14, see renderers) + a little padding — must
                     # stay >= dim_offset + label_offset or the dimension
                     # label collides with the metadata strip below it
GAP = 10
METADATA_LINE_H = 16
WARNING_LINE_H = 16
AS_LABEL_GAP = 8

_AVG_CHAR_PX = {9: 5.0, 10: 5.6, 12: 6.6}


def _text_width_px(text: str, font_px: int) -> float:
    return len(text) * _AVG_CHAR_PX.get(font_px, 6.0)


def compute_beam_cross_section_layout(context: dict[str, Any]) -> dict[str, Any]:
    b = context["b"]
    D = context["D"]
    cover = context["cover"]
    main_bar_dia = context["main_bar_dia"]
    recommended = context["recommended"]
    shear = context["shear"]
    is_doubly = context["is_doubly"]
    asc = context["asc"]
    top_bars = context.get("top_bars")

    stirrup_dia = shear.get("stirrupDia") if shear else None
    bottom_count = recommended.get("count")
    bottom_dia = recommended.get("diameter", main_bar_dia)
    top_count = top_bars.get("count") if top_bars else None
    top_dia = top_bars.get("diameter") if top_bars else None

    geo = compute_beam_geometry(
        b, D, cover, stirrup_dia,
        bottom_count, bottom_dia, top_count, top_dia,
    )
    bw, bh = geo["bw"], geo["bh"]

    # Flanged beam: the flange overhang is drawn to scale up to 0.75 x the
    # web width per side, then cut short (the real bf is printed below).
    flange = context.get("flange")
    left_px = right_px = 0.0
    if flange:
        scale = geo["scale"]
        sides = 2 if flange["type"] == "T" else 1
        over_px = (flange["bf"] - b) / sides * scale
        drawn = min(over_px, 0.75 * bw)
        right_px = drawn
        left_px = drawn if sides == 2 else 0.0
        df_px = flange["Df"] * scale

    top_notation = top_bars.get("notation") if (top_bars and top_count) else None
    metadata_lines = compute_beam_metadata(recommended, top_notation, shear)
    if flange:
        cut = " (flange cut short)" if right_px < over_px - 1e-6 else ""
        metadata_lines.insert(0, f"{flange['type']}-beam: bf = {flange['bf']:.0f}, Df = {flange['Df']:.0f}{cut}")
    side = context.get("side_bars")
    if side:
        metadata_lines.append(f"Sides: {side['notation']}")
    bottom_notation = recommended.get("notation", "N/A")
    warnings = compute_beam_warnings(
        geo["bottom_congested"], bottom_notation,
        is_doubly, top_bars, geo["top_congested"], asc,
    )

    # --- Region layout (Phase 9): header -> drawing -> metadata -> warnings
    x0 = MARGIN + LEFT_DIM_SPACE + left_px
    y0 = MARGIN + HEADER_H + GAP

    shapes: list[dict[str, Any]] = [
        {"kind": "header", "x": x0, "y": MARGIN, "text": "Beam Cross-Section"},
        ({"kind": "outline_poly", "points": [
            (x0 - left_px, y0), (x0 + bw + right_px, y0), (x0 + bw + right_px, y0 + df_px),
            (x0 + bw, y0 + df_px), (x0 + bw, y0 + bh), (x0, y0 + bh), (x0, y0 + df_px),
            (x0 - left_px, y0 + df_px)]}
         if flange else
         {"kind": "outline", "x": x0 + geo["outline"]["x"], "y": y0 + geo["outline"]["y"],
          "w": geo["outline"]["w"], "h": geo["outline"]["h"]}),
        {"kind": "cover_line", "x": x0 + geo["cover_rect"]["x"], "y": y0 + geo["cover_rect"]["y"],
         "w": geo["cover_rect"]["w"], "h": geo["cover_rect"]["h"]},
    ]
    if geo["stirrup_rect"] is not None:
        shapes.append({
            "kind": "stirrup_outline",
            "x": x0 + geo["stirrup_rect"]["x"], "y": y0 + geo["stirrup_rect"]["y"],
            "w": geo["stirrup_rect"]["w"], "h": geo["stirrup_rect"]["h"],
        })

    for cx, cy, r in geo["bottom_bars"]:
        shapes.append({"kind": "bar", "cx": x0 + cx, "cy": y0 + cy, "r": r})
    if geo["bottom_bars"]:
        last_x, last_y, _ = geo["bottom_bars"][-1]
        shapes.append({
            "kind": "as_label", "x": x0 + bw + AS_LABEL_GAP, "y": y0 + last_y, "text": "As",
        })

    for cx, cy, r in geo["top_bars"]:
        shapes.append({"kind": "bar", "cx": x0 + cx, "cy": y0 + cy, "r": r})
    if geo["top_bars"]:
        last_x, last_y, _ = geo["top_bars"][-1]
        shapes.append({
            "kind": "as_label", "x": x0 + bw + AS_LABEL_GAP, "y": y0 + max(last_y, (df_px + 12) if flange else 0),
            "text": "As\u2032",
        })

    if side:
        scale = geo["scale"]
        r = max(2.5, side["dia"] * scale / 2)
        inset = (cover + (stirrup_dia or 0)) * scale
        for i in range(1, side["perFace"] + 1):
            cy = y0 + inset + (bh - 2 * inset) * i / (side["perFace"] + 1)
            for cx in (x0 + inset + r, x0 + bw - inset - r):
                shapes.append({"kind": "bar", "cx": cx, "cy": cy, "r": r})

    # Dimension lines (Phase 7) — horizontal below, vertical to the left.
    dim_h = geo["dim_h"]
    shapes.append({
        "kind": "dim_h",
        "x1": x0 + dim_h["x1"], "x2": x0 + dim_h["x2"], "y": y0 + dim_h["y"],
        "ext_from_y": y0 + dim_h["ext_from_y"], "text": dim_h["text"],
    })
    dim_v = geo["dim_v"]
    shapes.append({
        "kind": "dim_v",
        "y1": y0 + dim_v["y1"], "y2": y0 + dim_v["y2"], "x": x0 + dim_v["x"] - left_px,
        "ext_from_x": x0 + dim_v["ext_from_x"], "text": dim_v["text"],
    })

    # Hogging section (cantilever): the tension bars are at the top. Mirror
    # the bars and their labels about the beam's mid-depth; the outline,
    # cover and stirrup rectangles are symmetric already.
    if context.get("hogging"):
        for sh in shapes:
            if sh["kind"] == "bar":
                sh["cy"] = 2 * y0 + bh - sh["cy"]
            elif sh["kind"] == "as_label":
                sh["y"] = 2 * y0 + bh - sh["y"]
        swap = {"Bottom:": "Top:", "Top:": "Bottom:"}
        metadata_lines = [next((swap[k] + t[len(k):] for k in swap if t.startswith(k)), t)
                          for t in metadata_lines]
        metadata_lines.sort(key=lambda t: 0 if t.startswith("Top:") else 1 if t.startswith("Bottom:") else 2)

    # Metadata strip, directly below the dimensioned drawing.
    metadata_top = y0 + bh + DIM_LABEL_GAP + GAP
    for i, text in enumerate(metadata_lines):
        shapes.append({
            "kind": "metadata_line", "x": x0, "y": metadata_top + i * METADATA_LINE_H,
            "text": text,
        })

    # Warnings — a separate area, only present when non-empty (Phase 6).
    warnings_top = metadata_top + len(metadata_lines) * METADATA_LINE_H + GAP
    for i, text in enumerate(warnings):
        shapes.append({
            "kind": "warning", "x": x0, "y": warnings_top + i * WARNING_LINE_H,
            "text": f"\u26a0 {text}",
        })

    content_bottom = warnings_top + len(warnings) * WARNING_LINE_H

    width_candidates = [x0 + bw + right_px + MARGIN + 28]  # +28: room for As/As' label
    width_candidates += [x0 + _text_width_px(t, 12) + MARGIN for t in metadata_lines]
    width_candidates += [x0 + _text_width_px(t, 11) + MARGIN for t in warnings]
    width = max(width_candidates)
    height = content_bottom + MARGIN

    return {
        "width": width, "height": height, "x0": x0, "y0": y0,
        "bw": bw, "bh": bh, "shapes": shapes,
    }
