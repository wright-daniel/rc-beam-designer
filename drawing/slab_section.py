"""drawing/slab_section.py: a section through the slab along the short span, as SVG."""

from __future__ import annotations

from typing import Any


def render_slab_section(i: dict[str, Any], r: dict[str, Any]) -> str:
    strips = {s["key"]: s for s in r["strips"]}
    cant = r["kind"] == "cantilever"
    L, R, top, h = 60, 580, 80, 46  # slab outline; thickness is not to scale
    bottom = top + h
    out = ['<svg viewBox="0 0 640 270" width="640" height="270" xmlns="http://www.w3.org/2000/svg" font-family="sans-serif">',
           '<rect width="100%" height="100%" fill="white"/>']

    def text(x, y, s, size=12, anchor="start", weight="normal"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="#222">{s}</text>')

    def line(x1, y1, x2, y2, w=3.0, col="#1f5fa8"):
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="{w}"/>')

    def dots(x1, x2, y, n):
        for k in range(n):
            out.append(f'<circle cx="{x1 + (x2 - x1) * k / (n - 1):.1f}" cy="{y}" r="3" fill="#222"/>')

    text(20, 24, "Section along the short span" if not cant else "Section through the cantilever", 14, weight="bold")
    out.append(f'<rect x="{L}" y="{top}" width="{R - L}" height="{h}" fill="#eef1f4" stroke="black" stroke-width="1.5"/>')
    for x in ([L] if cant else [L, R - 34]):
        out.append(f'<rect x="{x}" y="{bottom}" width="34" height="44" fill="#d5dae0" stroke="black" stroke-width="1.5"/>')
    if cant:
        s = strips["top"]
        line(L + 6, top + 9, R - 8, top + 9)
        line(R - 8, top + 8, R - 8, bottom - 8)
        dots(L + 50, R - 25, top + 16, 9)
        text(320, 60, f"Top bars {s['notation']}", anchor="middle")
        text(320, 190, f"Distribution {strips['dist']['notation']}", anchor="middle")
    else:
        line(L + 6, bottom - 9, R - 6, bottom - 9)
        dots(L + 45, R - 45, bottom - 16, 9)
        text(320, 190, f"Bottom, short span: {strips['shortBottom']['notation']}", anchor="middle")
        other = strips.get("longBottom") or strips["dist"]
        text(320, 207, f"{'Bottom, long span' if 'longBottom' in strips else 'Distribution'}: {other['notation']}", anchor="middle")
        long_on = i.get("longEdges") or 0
        for side in (0, 1):
            on = side < long_on  # the left edge is the continuing one when only one is
            s = strips["shortTop"] if on and "shortTop" in strips else strips.get("shortEdgeTop")
            if not s:
                continue
            reach = 156 if on else 62
            a, b = (L + 6, L + reach) if side == 0 else (R - reach, R - 6)
            line(a, top + 9, b, top + 9)
            text(L if side == 0 else R, 60, f"{'Over support' if on else 'Edge top'}: {s['notation']}",
                 anchor="start" if side == 0 else "end")
    line(L, 228, R, 228, 1, "#222")
    for x in (L, R):
        line(x, 222, x, 234, 1, "#222")
    text(320, 245, f"Short span lx = {i['lx']:g} m" if not cant else f"Projection = {i['lx']:g} m", anchor="middle")
    text(R + 10, top + h / 2 + 4, f"{i['D']:g} mm")
    text(20, 262, "Not to scale", 10)
    out.append("</svg>")
    return "".join(out)
