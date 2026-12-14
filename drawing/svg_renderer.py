"""
drawing/svg_renderer.py

Beam Drawing Module v2 — Phase 1 ("Renderer should never think. Only
draw."). render_beam_cross_section() serializes a layout (layout.py)
into SVG markup. Every coordinate and every string is already computed
upstream — this module contains no engineering logic and no layout
decisions, only shape-kind -> SVG-element mapping.
"""

from __future__ import annotations

from typing import Any

from drawing.layout import compute_beam_cross_section_layout

_ARROW = 4  # px, dimension-line tick/arrow size


def _multiline_text(x: float, y: float, text: str, style: str, line_height: float = 13) -> list[str]:
    """One <text> per line — a literal "\\n" inside a single SVG <text>
    element does not line-break, unlike Tkinter's Canvas.create_text."""
    return [
        f'<text x="{x}" y="{y + i * line_height}" {style}>{line}</text>'
        for i, line in enumerate(text.split("\n"))
    ]


def render_beam_cross_section(context: dict[str, Any]) -> str:
    layout = compute_beam_cross_section_layout(context)
    width, height = layout["width"], layout["height"]

    svg_parts = [
        f'<svg viewBox="0 0 {width:.0f} {height:.0f}" '
        f'xmlns="http://www.w3.org/2000/svg" font-family="sans-serif">',
        '<rect width="100%" height="100%" fill="white"/>',
    ]

    for shape in layout["shapes"]:
        kind = shape["kind"]
        if kind == "header":
            svg_parts.append(
                f'<text x="{shape["x"]}" y="{shape["y"]}" font-size="13" '
                f'font-weight="bold" fill="#333">{shape["text"]}</text>'
            )
        elif kind == "outline":
            svg_parts.append(
                f'<rect x="{shape["x"]}" y="{shape["y"]}" width="{shape["w"]}" '
                f'height="{shape["h"]}" fill="none" stroke="black" stroke-width="2"/>'
            )
        elif kind == "outline_poly":
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in shape["points"])
            svg_parts.append(
                f'<polygon points="{pts}" fill="none" stroke="black" stroke-width="2"/>'
            )
        elif kind == "cover_line":
            svg_parts.append(
                f'<rect x="{shape["x"]}" y="{shape["y"]}" width="{shape["w"]}" '
                f'height="{shape["h"]}" fill="none" stroke="gray" stroke-width="1" '
                f'stroke-dasharray="4,3"/>'
            )
        elif kind == "stirrup_outline":
            svg_parts.append(
                f'<rect x="{shape["x"]}" y="{shape["y"]}" width="{shape["w"]}" '
                f'height="{shape["h"]}" fill="none" stroke="steelblue" stroke-width="1.5"/>'
            )
        elif kind == "bar":
            svg_parts.append(
                f'<circle cx="{shape["cx"]:.1f}" cy="{shape["cy"]:.1f}" '
                f'r="{shape["r"]:.1f}" fill="black"/>'
            )
        elif kind == "as_label":
            svg_parts.append(
                f'<text x="{shape["x"]:.1f}" y="{shape["y"]:.1f}" font-size="12" '
                f'font-style="italic" fill="#333">{shape["text"]}</text>'
            )
        elif kind == "dim_h":
            x1, x2, y = shape["x1"], shape["x2"], shape["y"]
            svg_parts.append(f'<line x1="{x1}" y1="{shape["ext_from_y"]}" x2="{x1}" y2="{y}" stroke="gray" stroke-width="0.75"/>')
            svg_parts.append(f'<line x1="{x2}" y1="{shape["ext_from_y"]}" x2="{x2}" y2="{y}" stroke="gray" stroke-width="0.75"/>')
            svg_parts.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="black" stroke-width="1"/>')
            for tx in (x1, x2):
                svg_parts.append(f'<line x1="{tx}" y1="{y - _ARROW}" x2="{tx}" y2="{y + _ARROW}" stroke="black" stroke-width="1"/>')
            svg_parts.append(
                f'<text x="{(x1 + x2) / 2:.1f}" y="{y + 14:.1f}" font-size="11" '
                f'text-anchor="middle" fill="#333">{shape["text"]}</text>'
            )
        elif kind == "dim_v":
            y1, y2, x = shape["y1"], shape["y2"], shape["x"]
            svg_parts.append(f'<line x1="{shape["ext_from_x"]}" y1="{y1}" x2="{x}" y2="{y1}" stroke="gray" stroke-width="0.75"/>')
            svg_parts.append(f'<line x1="{shape["ext_from_x"]}" y1="{y2}" x2="{x}" y2="{y2}" stroke="gray" stroke-width="0.75"/>')
            svg_parts.append(f'<line x1="{x}" y1="{y1}" x2="{x}" y2="{y2}" stroke="black" stroke-width="1"/>')
            for ty in (y1, y2):
                svg_parts.append(f'<line x1="{x - _ARROW}" y1="{ty}" x2="{x + _ARROW}" y2="{ty}" stroke="black" stroke-width="1"/>')
            mid_y = (y1 + y2) / 2
            svg_parts.append(
                f'<text x="{x - 8:.1f}" y="{mid_y:.1f}" font-size="11" fill="#333" '
                f'text-anchor="middle" transform="rotate(-90 {x - 8:.1f} {mid_y:.1f})">{shape["text"]}</text>'
            )
        elif kind == "metadata_line":
            svg_parts.append(
                f'<text x="{shape["x"]}" y="{shape["y"]}" font-size="12" '
                f'fill="#222">{shape["text"]}</text>'
            )
        elif kind == "warning":
            svg_parts.extend(_multiline_text(
                shape["x"], shape["y"], shape["text"], 'font-size="11" fill="darkorange"'
            ))

    svg_parts.append("</svg>")
    return "\n".join(svg_parts)
