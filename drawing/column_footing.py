"""drawing/column_footing.py: column cross-section with its strength curve, and footing plan and section, as SVG."""

from __future__ import annotations

from typing import Any

from column_design_rc import held_bars

HEAD = ('<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg" font-family="sans-serif">'
        '<rect width="100%" height="100%" fill="white"/>')
BLUE = "#1f5fa8"


def _text(x, y, s, size=12, anchor="start", weight="normal"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="#222">{s}</text>'


def _line(x1, y1, x2, y2, w=1.0, col="#222"):
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-width="{w}"/>'


def _rect(x, y, w, h, fill="none", stroke="black", sw=1.5, rx=0):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" rx="{rx}"/>'


def render_column(i: dict[str, Any], r: dict[str, Any]) -> str | None:
    if not r.get("bars"):
        return None
    circ = i["shape"] == "circ"
    b, D, bars, t = i["D"] if circ else i["b"], i["D"], r["bars"], r["ties"]
    k = 190 / max(b, D)
    cx, cy = 150, 155
    out = [HEAD.format(w=640, h=330), _text(20, 24, "Cross-section", 14, weight="bold")]
    c = i["cover"] + t["dia"] / 2
    if circ:
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{D / 2 * k:.1f}" fill="#eef1f4" stroke="black" stroke-width="1.5"/>')
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{(D / 2 - c) * k:.1f}" fill="none" stroke="{BLUE}" stroke-width="2"/>')
    else:
        out += [_rect(cx - b / 2 * k, cy - D / 2 * k, b * k, D * k, "#eef1f4"),
                _rect(cx - (b / 2 - c) * k, cy - (D / 2 - c) * k, (b - 2 * c) * k, (D - 2 * c) * k, stroke=BLUE, sw=2, rx=4)]
        # cross ties at the inner bars that are held
        for n, legs, vertical in ((bars["nx"], t["legsY"], True), (bars["ny"], t["legsX"], False)):
            half = ((b if vertical else D) / 2 - i["cover"] - 8 - bars["dia"] / 2) * k
            for j in held_bars(n, legs)[1:-1]:
                at = -half + 2 * half * j / (n - 1)
                far = ((D if vertical else b) / 2 - c) * k
                out.append(_line(cx + at, cy - far, cx + at, cy + far, 1.3, BLUE) if vertical else _line(cx - far, cy + at, cx + far, cy + at, 1.3, BLUE))
    for x, y in bars["positions"]:
        out.append(f'<circle cx="{cx + x * k:.1f}" cy="{cy + y * k:.1f}" r="{max(bars["dia"] / 2 * k, 3):.1f}" fill="#222"/>')
    out += [_text(cx, 275, f"{D:g} mm diameter" if circ else f"{b:g} x {D:g} mm", anchor="middle"),
            _text(cx, 292, f"{bars['notation']}, ties {t['notation']}", anchor="middle")]
    if t.get("confining"):
        out.append(_text(cx, 309, f"ends: {t['confining']['notation']}", anchor="middle"))

    # Strength curve in the direction that is used the most, with the worst case
    g = r["governing"]
    way = "y" if not circ and g["muy1"] and g["muy"] / g["muy1"] > g["mux"] / g["mux1"] else "x"
    x0, y0, w, h = 370, 270, 230, 215
    curve = [(p, m) for p, m in r["curves"][way] if p >= 0]
    pmax = max(max(p for p, _ in curve), g["pu"]) * 1.08
    mmax = max(max(m for _, m in curve), g[f"mu{way}"]) * 1.12
    px, py = (lambda m: x0 + w * m / mmax), (lambda p: y0 - h * max(p, 0) / pmax)
    pts = " ".join(f"{px(m):.1f},{py(p):.1f}" for p, m in curve)
    out += [_text(x0 - 30, 24, "What it can carry", 14, weight="bold"), _line(x0, y0, x0 + w, y0), _line(x0, y0, x0, y0 - h),
            f'<polyline points="{pts}" fill="none" stroke="{BLUE}" stroke-width="2.5"/>',
            f'<circle cx="{px(g[f"mu{way}"]):.1f}" cy="{py(g["pu"]):.1f}" r="5" fill="{"#16733a" if r["use"] <= 1 else "#b42318"}"/>',
            _text(px(g[f"mu{way}"]) + 9, py(g["pu"]) + 4, "your column", 11),
            _text(x0 + w, y0 + 18, "Moment, kN.m", 11, "end"), _text(x0 - 4, y0 - h - 8, "Load, kN", 11),
            _text(x0 - 5, py(curve[-1][0]) + 4, f"{curve[-1][0]:.0f}", 10, "end"), _text(px(max(m for _, m in curve)), y0 + 32, f"{max(m for _, m in curve):.0f}", 10, "middle"),
            _line(px(max(m for _, m in curve)), y0, px(max(m for _, m in curve)), y0 + 5),
            _text(20, 325, "Drawing to scale. Curve: bending" + ("." if circ else f" along the {'depth' if way == 'x' else 'width'}, with no bending the other way."), 10)]
    out.append("</svg>")
    return "".join(out)


def render_footing(i: dict[str, Any], r: dict[str, Any]) -> str:
    L, B, D, col = r["L"], r["B"], r["D"], r["column"]
    k = min(250 / L, 190 / B)
    cx, cy = 160, 145
    out = [HEAD.format(w=640, h=320), _text(20, 24, "Plan", 14, weight="bold"), _rect(cx - L * k / 2, cy - B * k / 2, L * k, B * k, "#eef1f4")]
    for n in range(1, 8):
        y = cy - B * k / 2 + B * k * n / 8
        x = cx - L * k / 2 + L * k * n / 8
        out += [_line(cx - L * k / 2 + 5, y, cx + L * k / 2 - 5, y, 1.2, BLUE), _line(x, cy - B * k / 2 + 5, x, cy + B * k / 2 - 5, 0.8, "#7a8794")]
    cd, cb = (i["colD"], i["colD"]) if col["circ"] else (col["D"], col["b"])
    out.append(f'<circle cx="{cx}" cy="{cy}" r="{cd * k / 2:.1f}" fill="#5b6672"/>' if col["circ"] else _rect(cx - cd * k / 2, cy - cb * k / 2, cd * k, cb * k, "#5b6672"))
    out.append(_text(cx, cy + B * k / 2 + 18, f"L {L:g} x B {B:g} mm", anchor="middle"))

    x0, w, top = 340, 270, 120
    ks = w / L
    h = max(min(D * ks, 90), 26)
    mid = x0 + w / 2
    half = max(cd * ks / 2, 8)
    out += [_text(x0, 24, "Section along the length", 14, weight="bold"), _rect(mid - half, 50, 2 * half, top - 50, "#d5dae0"), _rect(x0, top, w, h, "#eef1f4"),
            _line(x0 + 6, top + h - 7, x0 + w - 6, top + h - 7, 2.5, BLUE)]
    out += [f'<circle cx="{x0 + 14 + (w - 28) * n / 10:.1f}" cy="{top + h - 12:.1f}" r="2.5" fill="#222"/>' for n in range(11)]
    for s in (-1, 1):
        bx = mid + s * (half - 4)
        out += [_line(bx, 50, bx, top + h - 14, 2, "#222"), _line(bx, top + h - 14, bx + s * 22, top + h - 14, 2, "#222")]
    if r["bend"]:
        out += [_line(x, top + h - 7, x, top + h - 20, 2.5, BLUE) for x in (x0 + 6, x0 + w - 6)]
    for n in range(9):
        x = x0 + 8 + (w - 16) * n / 8
        out += [_line(x, top + h + 24, x, top + h + 6, 1.2, "#a35c00"), f'<path d="M{x - 3:.1f} {top + h + 10:.1f} L{x:.1f} {top + h + 4:.1f} L{x + 3:.1f} {top + h + 10:.1f} Z" fill="#a35c00"/>']
    y = top + h + 42
    out += [_text(mid, y, f"soil pressure up to {r['soil']['high']:.0f} kN/m\u00b2", 11, "middle"), _text(x0, y + 22, f"Thickness {D:g} mm"),
            _text(x0, y + 39, f"Along the length: {r['alongL']['notation']}"), _text(x0, y + 56, f"Along the width: {r['alongB']['notation']}"),
            _text(20, 312, "Plan to scale. Bars are shown for position, not number.", 10), "</svg>"]
    return "".join(out)
