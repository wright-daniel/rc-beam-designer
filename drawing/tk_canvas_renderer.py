"""
drawing/tk_canvas_renderer.py

Beam Drawing Module v2 — Phase 1 ("Renderer should never think. Only
draw."). draw_beam_cross_section() draws the same layout (layout.py)
directly onto a Tkinter Canvas widget, using stdlib Canvas primitives
only — no new dependency (no cairosvg, no system libraries). Tkinter
has no native SVG support, and pulling in an SVG rasterizer just to
preview a drawing we already compute ourselves would be a heavier
dependency than this capability's value justifies.

This module and svg_renderer.py are two thin, independent serializers of
the exact same layout.compute_beam_cross_section_layout() output — neither
computes geometry itself, so a fix to the geometry math (e.g. the Sprint 5
bar/stirrup bug) automatically applies to both.
"""

from __future__ import annotations

from typing import Any

from drawing.layout import compute_beam_cross_section_layout

_ARROW = 4  # px, dimension-line tick/arrow size


def draw_beam_cross_section(canvas, context: dict[str, Any]) -> None:
    """Draws onto an existing tkinter.Canvas. Does not create or resize
    the canvas itself — the caller owns that (see ui/drawing_panel.py)."""
    canvas.delete("all")
    layout = compute_beam_cross_section_layout(context)

    for shape in layout["shapes"]:
        kind = shape["kind"]
        if kind == "header":
            canvas.create_text(
                shape["x"], shape["y"], text=shape["text"], anchor="nw",
                font=("", 11, "bold"), fill="#333",
            )
        elif kind == "outline":
            canvas.create_rectangle(
                shape["x"], shape["y"], shape["x"] + shape["w"], shape["y"] + shape["h"],
                outline="black", width=2,
            )
        elif kind == "outline_poly":
            flat = [c for pt in shape["points"] for c in pt]
            canvas.create_polygon(*flat, fill="", outline="black", width=2)
        elif kind == "cover_line":
            canvas.create_rectangle(
                shape["x"], shape["y"], shape["x"] + shape["w"], shape["y"] + shape["h"],
                outline="gray", width=1, dash=(4, 3),
            )
        elif kind == "stirrup_outline":
            canvas.create_rectangle(
                shape["x"], shape["y"], shape["x"] + shape["w"], shape["y"] + shape["h"],
                outline="steel blue", width=1,
            )
        elif kind == "bar":
            r = shape["r"]
            canvas.create_oval(
                shape["cx"] - r, shape["cy"] - r, shape["cx"] + r, shape["cy"] + r,
                fill="black", outline="",
            )
        elif kind == "as_label":
            canvas.create_text(
                shape["x"], shape["y"], text=shape["text"], anchor="w",
                font=("", 10, "italic"), fill="#333",
            )
        elif kind == "dim_h":
            x1, x2, y = shape["x1"], shape["x2"], shape["y"]
            ext_y = shape["ext_from_y"]
            canvas.create_line(x1, ext_y, x1, y, fill="gray")
            canvas.create_line(x2, ext_y, x2, y, fill="gray")
            canvas.create_line(x1, y, x2, y, fill="black")
            canvas.create_line(x1, y - _ARROW, x1, y + _ARROW, fill="black")
            canvas.create_line(x2, y - _ARROW, x2, y + _ARROW, fill="black")
            canvas.create_text(
                (x1 + x2) / 2, y + 12, text=shape["text"], font=("", 9), fill="#333",
            )
        elif kind == "dim_v":
            y1, y2, x = shape["y1"], shape["y2"], shape["x"]
            ext_x = shape["ext_from_x"]
            canvas.create_line(ext_x, y1, x, y1, fill="gray")
            canvas.create_line(ext_x, y2, x, y2, fill="gray")
            canvas.create_line(x, y1, x, y2, fill="black")
            canvas.create_line(x - _ARROW, y1, x + _ARROW, y1, fill="black")
            canvas.create_line(x - _ARROW, y2, x + _ARROW, y2, fill="black")
            canvas.create_text(
                x - 10, (y1 + y2) / 2, text=shape["text"], font=("", 9), fill="#333",
                angle=90,
            )
        elif kind == "metadata_line":
            canvas.create_text(
                shape["x"], shape["y"], text=shape["text"], anchor="nw",
                font=("", 10),
            )
        elif kind == "warning":
            canvas.create_text(
                shape["x"], shape["y"], text=shape["text"], anchor="nw",
                font=("", 9), fill="dark orange",
            )

    canvas.config(scrollregion=(0, 0, layout["width"], layout["height"]))
