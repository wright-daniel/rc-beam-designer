"""drawing/retaining_wall.py: cut through a retaining wall with its bars and drainage, as SVG. To scale."""

from __future__ import annotations

import math
from typing import Any

from drawing.column_footing import BLUE, HEAD, _line, _text

EARTH, GREY = "#efe4d2", "#eef1f4"


def render_wall(i: dict[str, Any], r: dict[str, Any]) -> str:
    g = r["geometry"]
    H, B, key = g["H"], g["B"], g["key"]
    W, Ht = 640, 500
    lean = math.tan(math.radians(i.get("slope") or 0.0))
    rise = g["heel"] * lean
    k = min(330 / (H + key + rise), 330 / B)
    x0, y0 = 70, 50 + rise * k  # underside of the base is at y0 + H*k
    X = lambda x: x0 + x * k  # noqa: E731
    Y = lambda y: y0 + (H - y) * k  # noqa: E731  height above the underside
    back = g["toe"] + g["stem"]
    front_top = back - g["top"]
    base = g["base"]
    right = X(B) + 30
    c = i["cover"] / 1000
    poly = lambda pts, fill, stroke="none": f'<path d="M{" L".join(f"{X(a):.1f} {Y(b):.1f}" for a, b in pts)} Z" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'  # noqa: E731
    out = [HEAD.format(w=W, h=Ht), _text(20, 24, "Cut through the wall", 14, weight="bold")]
    # earth behind and in front
    out.append(f'<rect x="{X(back):.1f}" y="{Y(H):.1f}" width="{right - X(back):.1f}" height="{H * k:.1f}" fill="{EARTH}"/>')
    out.append(f'<rect x="{x0 - 40}" y="{Y(i["depth"]):.1f}" width="{X(g["toe"] + g["stem"]) - x0 + 40:.1f}" height="{i["depth"] * k:.1f}" fill="{EARTH}"/>')
    end = Y(H) - (right - X(back)) * lean  # the ground may rise behind
    if lean:
        out.append(f'<path d="M{X(back):.1f} {Y(H) + 1:.1f} L{right:.1f} {Y(H) + 1:.1f} L{right:.1f} {end:.1f} Z" fill="{EARTH}"/>')
    # gravel behind the wall
    out.append(f'<rect x="{X(back):.1f}" y="{Y(H) + 0.3 * k:.1f}" width="{max(0.3 * k, 5):.1f}" height="{(g["hs"] - 0.3) * k:.1f}" fill="#cfd3d8"/>')
    out += [_line(X(back), Y(H), right, end, 1.2, "#7a5a2e"), _line(x0 - 40, Y(i["depth"]), X(g["toe"]), Y(i["depth"]), 1.2, "#7a5a2e")]
    hw = r["water"]
    if hw:
        out += [f'<line x1="{X(back):.1f}" y1="{Y(hw):.1f}" x2="{right:.1f}" y2="{Y(hw):.1f}" stroke="{BLUE}" stroke-width="1.4" stroke-dasharray="6 3"/>', _text(right - 6, Y(hw) - 5, "water", 11, "end")]
    shape = [(0, 0), (g["toe"], 0)] + ([(g["toe"], -key), (back, -key)] if key else []) + [(back, 0), (B, 0), (B, base), (back, base), (back, H), (front_top, H), (g["toe"], base), (0, base)]
    out.append(poly(shape, GREY, "black"))
    # weep holes, 1.5 m apart above the ground in front
    y = i["depth"] + 0.3
    while y < H - 0.5:
        t = g["toe"] + (front_top - g["toe"]) * (y - base) / g["hs"]
        out.append(_line(X(t), Y(y), X(back), Y(y + 0.05), 4, "white"))
        out.append(_line(X(t), Y(y), X(back), Y(y + 0.05), 1.2, "#6b7785"))
        y += 1.5
    # bars
    path = lambda pts, col, w: f'<path d="M{" L".join(f"{X(a):.1f} {Y(b):.1f}" for a, b in pts)}" fill="none" stroke="{col}" stroke-width="{w}"/>'  # noqa: E731
    leg = min(r["leg"] / 1000, back - 2 * c)
    st = r["stemBars"]
    out.append(path([(back - c, H - c), (back - c, 1.4 * c), (back - c - leg, 1.4 * c)], BLUE, 2.6))
    if st["stop"]:
        out.append(path([(back - c - 5 / k, base + st["stop"] / 1000), (back - c - 5 / k, 1.8 * c)], BLUE, 1.8))
    out.append(path([(front_top + c, H - c), (g["toe"] + c, base), (g["toe"] + c, c * 1.4)], "#7a8794", 1.3))
    out.append(path([(c, base / 2), (c, c), (B - c, c), (B - c, base / 2)], "#a35c00", 2.4))
    out.append(path([(c, base / 2), (c, base - c), (B - c, base - c), (B - c, base / 2)], "#2e7d4f", 2.4))
    if key:
        out.append(path([(g["toe"] + c, base - c), (g["toe"] + c, -key + c), (back - c, -key + c), (back - c, base - c)], BLUE, 1.6))
    n = max(int(g["hs"] / 0.25), 3)
    for j in range(1, n):
        y = base + g["hs"] * j / n
        f = g["toe"] + (front_top - g["toe"]) * j / n
        out += [f'<circle cx="{X(a) + dx:.1f}" cy="{Y(y):.1f}" r="1.8" fill="#222"/>' for a, dx in ((back - c, -4 if not st["stop"] or y > base + st["stop"] / 1000 else -9), (f + c, 4))]
    # sizes
    yb = Y(-key) + 18
    marks = [0, g["toe"], back, B]
    out.append(_line(X(0), yb, X(B), yb, 1, "#666"))
    out += [_line(X(m), yb - 4, X(m), yb + 4, 1, "#666") for m in marks]
    for a, b, v in ((0, g["toe"], r["toe"]), (g["toe"], back, r["stem"]), (back, B, r["heel"])):
        if v:
            out.append(_text((X(a) + X(b)) / 2, yb + (15 if (b - a) * k > 26 or a == 0 else 27), f"{v:g}", 11, "middle"))
    out.append(_text((X(0) + X(B)) / 2, yb + 42, f"base {r['B']:g} mm wide, {r['base']:g} mm thick" + (f", key {r['key']:g} mm deep" if key else ""), 12, "middle"))
    out.append(_text(X(front_top) - 6, Y(H) - 8, f"{r['top']:g} mm", 11, "middle"))
    xh = x0 - 28
    out += [_line(xh, Y(H), xh, Y(i["depth"]), 1, "#666"), _line(xh - 4, Y(H), xh + 4, Y(H), 1, "#666"), _line(xh, Y(i["depth"]), xh, Y(0), 1, "#666"), _line(xh - 4, Y(0), xh + 4, Y(0), 1, "#666"),
            _text(xh + 5, (Y(H) + Y(i["depth"])) / 2, f"{i['height']:g} m", 11), _text(xh + 5, (Y(i["depth"]) + Y(0)) / 2 + 14, f"{i['depth']:g} m", 11)]
    # bar list, coloured as drawn
    x, y = 440, 70
    list_ = [(BLUE, "Main bars, earth side", st["notation"] + (f", every second one stops {st['stop']:g} mm up" if st["stop"] else "")), ("#a35c00", "Toe bars, bottom", r["toeBars"]["notation"]),
             ("#2e7d4f", "Heel bars, top", r["heelBars"]["notation"]), ("#7a8794", "Upright bars, front", r["front"]["notation"]), ("#222", "Along the wall, each face", r["along"]["notation"]),
             ("#222", "Along the base, top and bottom", r["baseAlong"]["notation"]), ("#6b7785", "Weep holes", "75 to 100 mm pipes, 1.5 m apart")]
    for col, name, text in list_:
        out += [_line(x, y - 4, x + 14, y - 4, 3, col), _text(x + 20, y, name, 11.5, weight="bold")]
        words, line, lines = text.split(" "), "", []
        for w in words:
            if len(line) + len(w) > 28:
                lines.append(line)
                line = ""
            line = f"{line} {w}".strip()
        for t in lines + [line]:
            y += 14
            out.append(_text(x + 20, y, t, 11))
        y += 20
    out += [_text(20, Ht - 10, "To scale. Grey strip: gravel that leads water to the weep holes.", 10), "</svg>"]
    return "".join(out)
