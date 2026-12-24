"""drawing/wall_kinds.py: cuts through a gravity wall and a counterfort wall, as SVG. To scale."""

from __future__ import annotations

import math
from typing import Any

from drawing.column_footing import BLUE, HEAD, _line, _text
from drawing.retaining_wall import EARTH, GREY

W, HT = 640, 500


def _frame(i, H: float, B: float, back_top: float, front_low: float, below: float = 0.0):
    """Scale, helpers and the ground of a cut whose toe is at x = 0."""
    lean = math.tan(math.radians(i.get("slope") or 0.0))
    reach = B - back_top + 0.4
    k = min(330 / (H + below + reach * lean), 330 / (B + 0.4))
    x0, y0 = 70, 50 + reach * lean * k
    X = lambda x: x0 + x * k  # noqa: E731
    Y = lambda y: y0 + (H - y) * k  # noqa: E731
    path = lambda pts, fill="none", col="none", w=1.5, z=" Z": f'<path d="M{" L".join(f"{X(a):.1f} {Y(b):.1f}" for a, b in pts)}{z}" fill="{fill}" stroke="{col}" stroke-width="{w}"/>'  # noqa: E731
    end = B + 0.4
    out = [HEAD.format(w=W, h=HT), _text(20, 24, "Cut through the wall", 14, weight="bold"),
           path([(back_top, 0), (end, 0), (end, H + (end - back_top) * lean), (back_top, H)], EARTH), path([(-0.4, 0), (front_low, 0), (front_low, i["depth"]), (-0.4, i["depth"])], EARTH),
           path([(back_top, H), (end, H + (end - back_top) * lean)], col="#7a5a2e", z=""), path([(-0.4, i["depth"]), (front_low, i["depth"])], col="#7a5a2e", z="")]
    return k, X, Y, path, out


def _heights(i, H, X, Y):
    x = X(0) - 28
    out = [_line(x, Y(H), x, Y(0), 1, "#666")] + [_line(x - 4, Y(v), x + 4, Y(v), 1, "#666") for v in (H, i["depth"], 0)]
    return out + [_text(x + 5, (Y(H) + Y(i["depth"])) / 2, f"{i['height']:g} m", 11), _text(x + 5, (Y(i["depth"]) + Y(0)) / 2 + 4, f"{i['depth']:g} m", 11)]


def _widths(marks, X, y):
    out = [_line(X(marks[0][0]), y, X(marks[-1][1]), y, 1, "#666")]
    for n, (a, b, v) in enumerate(m for m in marks if m[2]):
        out += [_line(X(p), y - 4, X(p), y + 4, 1, "#666") for p in (a, b)] + [_text((X(a) + X(b)) / 2, y + (15 if n % 2 == 0 or X(b) - X(a) > 40 else 27), f"{v:g}", 11, "middle")]
    return out


def _water(r, X, Y, a, b):
    hw = r["water"]
    return [f'<line x1="{X(a):.1f}" y1="{Y(hw):.1f}" x2="{X(b):.1f}" y2="{Y(hw):.1f}" stroke="{BLUE}" stroke-width="1.4" stroke-dasharray="6 3"/>', _text(X(b) - 4, Y(hw) - 5, "water", 11, "end")] if hw else []


def _list(rows):
    out, y = [], 70
    for col, name, text in rows:
        out += [_line(440, y - 4, 454, y - 4, 3, col), _text(460, y, name, 11.5, weight="bold")]
        line, lines = "", []
        for w in text.split(" "):
            if len(line) + len(w) > 28:
                lines, line = lines + [line], ""
            line = f"{line} {w}".strip()
        for t in lines + [line]:
            y += 14
            out.append(_text(460, y, t, 11))
        y += 19
    return out


def render_gravity(i: dict[str, Any], r: dict[str, Any]) -> str:
    H, B, f, T = r["geometry"]["H"], r["B"] / 1000, r["front"] / 1000, r["top"] / 1000
    front = lambda y: f * y / H  # noqa: E731
    back = lambda y: B - r["back"] / 1000 * y / H  # noqa: E731
    k, X, Y, path, out = _frame(i, H, B, f + T, front(i["depth"]))
    out.append(path([(f + T, H), (f + T + 0.3, H), (B + 0.3, 0), (B, 0)], "#cfd3d8"))
    out += _water(r, X, Y, f + T, B + 0.4)
    out.append(path([(0, 0), (f, H), (f + T, H), (B, 0)], GREY, "black"))
    y = i["depth"] + 0.3
    while y < H - 0.5:
        out += [_line(X(front(y)), Y(y), X(back(y + 0.05)), Y(y + 0.05), 4, "white"), _line(X(front(y)), Y(y), X(back(y + 0.05)), Y(y + 0.05), 1.2, "#6b7785")]
        y += 1.5
    out += _heights(i, H, X, Y) + _widths([(0, f, r["front"]), (f, f + T, r["top"]), (f + T, B, r["back"])], X, Y(0) + 18)
    out += [_text(X(B / 2), Y(0) + 60, f"{r['B']:g} mm wide at the bottom, {r['top']:g} mm at the top", 12, "middle")]
    out += _list([("#333", "Plain concrete", f"M{i['fck']}, no bars, {r['concrete']:.1f} m3 for every metre"), ("#6b7785", "Weep holes", "75 to 100 mm pipes, 1.5 m apart"), ("#cfd3d8", "Gravel behind", "300 mm, with filter cloth"),
                  ("#333", "Joints", "Rough and clean between lifts. A gap through the wall every 5 to 7 m, as it has no bars against cracks")])
    return "".join(out + ["</svg>"])


def render_counterfort(i: dict[str, Any], r: dict[str, Any]) -> str:
    g = r["geometry"]
    H, B, base, toe, back, key, c = g["H"], g["B"], g["base"], g["toe"], g["toe"] + g["stem"], g["key"], i["cover"] / 1000
    k, X, Y, path, out = _frame(i, H, B, back, toe, key + 0.0)
    out += _water(r, X, Y, back, B + 0.4)
    out.append(path([(back, H), (B, base), (back, base)], "#dde3ea", "black", 1.2))
    out.append(path([(0, 0), (toe, 0)] + ([(toe, -key), (back, -key)] if key else []) + [(back, 0), (B, 0), (B, base), (back, base), (back, H), (toe, H), (toe, base), (0, base)], GREY, "black"))
    out.append(path([(back + 0.02, H - c), (B - c * 1.6, base), (B - c * 1.6, 1.4 * c), (max(B - 1.0, toe), 1.4 * c)], col=BLUE, w=2.8, z=""))
    n = max(int(g["hs"] / 0.4), 4)
    for j in range(1, n):
        y = base + g["hs"] * j / n
        out.append(path([(toe + c, y), (back + g["heel"] * (1 - j / n) - c, y)], col="#2e7d4f", w=1.1, z=""))
        out += [f'<circle cx="{X(a):.1f}" cy="{Y(y) - 4:.1f}" r="1.8" fill="#222"/>' for a in (toe + c, back - c)]
    n = max(int(g["heel"] / 0.4), 3)
    for j in range(1, n):
        out.append(path([(back + g["heel"] * j / n, c), (back + g["heel"] * j / n, base + g["hs"] * (1 - j / n) - c)], col="#b0472f", w=1.1, z=""))
    out.append(path([(c, base / 2), (c, c), (B - c, c)], col="#a35c00", w=2.2, z=""))
    out += _heights(i, H, X, Y) + _widths([(0, toe, r["toe"]), (toe, back, r["stem"]), (back, B, r["heel"])], X, Y(-key) + 18)
    out.append(_text(X(B / 2), Y(-key) + 60, f"base {r['B']:g} mm wide, {r['base']:g} mm thick" + (f", key {key * 1000:g} mm deep" if key else ""), 12, "middle"))
    out += _list([(BLUE, "Rib bars, sloping back", r["ribBars"].get("notation", "do not fit")), ("#2e7d4f", "Level ties, wall to rib", r["levelTies"]["notation"]), ("#b0472f", "Upright ties, heel to rib", r["uprightTies"]["notation"]),
                  ("#222", "Along the wall, both faces", r["stemBars"]["notation"]), ("#222", "Upright in the wall, both faces", r["upright"]["notation"]), ("#a35c00", "Toe bars, bottom", r["toeBars"]["notation"]),
                  ("#222", "Along the heel, top and bottom", r["heelBars"]["notation"])])
    # from above: two spacings
    s, y = 170 / (2 * r["span"]), 400
    out += [_text(440, y - 14, "Seen from above", 11.5, weight="bold"), f'<rect x="440" y="{y}" width="170" height="{max(r["stem"] * s, 5):.1f}" fill="{GREY}" stroke="black"/>']
    for m in range(3):
        x = 440 + m * r["span"] * s
        w = max(r["rib"] * s, 4)
        out.append(f'<rect x="{min(max(x - w / 2, 440), 610 - w):.1f}" y="{y + max(r["stem"] * s, 5):.1f}" width="{w:.1f}" height="{min(r["heel"] * s, 45):.1f}" fill="#dde3ea" stroke="black"/>')
    out.append(_text(525, y + 70, f"ribs {r['rib']:g} mm thick, {r['span']:g} mm apart", 11, "middle"))
    return "".join(out + ["</svg>"])
