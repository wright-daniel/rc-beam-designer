"""
raft.py

One slab of even thickness under the whole building, for soil that is too weak
for separate footings. IS 2950 (Part 1) and IS 456:2000, by the conventional
rigid method.

Input: rooms (the bays [i, j] that stand on the ground), xs and ys (m, places of
the column lines), columns: each with id, at [i, j], colB (mm along x) and colD
(mm along y), colBarDia, colBars, colFck, pDead, pLive and the moments xDead,
xLive, yDead, yLive with their sign (positive presses towards larger x or y),
eqAxial, eqX, eqY; a lift with concrete walls comes in the same way, with "walls": true,
its outer size as colB and colD, and its own place [x, y] in m; shared fck, fy, cover, sbc, depth, water (m below ground or
None), and limits (left, top, right, bottom, m, or None) where it has to stop.
A slab under some of the columns only also gets centre, the middle [x, y] of the
building in m, and reaches, the overhangs in m to try.

Method
- The slab follows the outline of the rooms and reaches past the outer columns.
- The soil presses in a flat plane found from all column loads and moments
  together (IS 2950 Appendix D). With the raft and the earth on it, the
  pressure stays within sbc and nowhere below 0, also in an earthquake.
- An earthquake presses the columns on one side of the building and lifts those
  on the other, with 30% of the same across it.
- The slab is thick enough to press evenly: columns stand no further apart than
  1.75 / lambda (IS 2950 Cl. 5.1.1), with the soil's stiffness taken as 120
  times sbc.
- Bending: a strip along every column line, as wide as to the middle between
  the lines, is a beam turned over. Strips do not balance by themselves, so
  loads and pressure of each are brought to their mean, and never the load
  below its real value where it is the larger. Between the columns and at them
  the bending is never taken below w L2 / 10 (IS 2950 Cl. 5.1.3).
- Column lines that stand close together, up to GROUPS m, may share one strip, as
  the columns of an uneven plan rarely line up. Every way of grouping them is
  worked out and the one with the least bending is kept. A stretch of a strip
  that holds no column, or runs on more than FAR m past its last one, is carried
  by the strips that cross it.
- Bars: 75% of the bending at the columns and 60% of that between them belongs
  to the half of the strip along the columns (IS 456 Cl. 31.5.5).
- Punching around every column, also where the zone reaches the edge
  (Cl. 31.6). One-way shear at d from the column faces, without stirrups.
- On piles (pile_raft.py) the piles press up instead of the soil: the plane gives
  the load of every pile, each pile pushes on its strip where it stands, and no
  relief is taken for punching.
- Water under the raft must not lift it: 0.9 of the dead load against 1.2 of
  the push (IS 456 Cl. 20.1).
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
from code_limits import MIN_RC_GRADE, _check
from cuts import cut, weigh
from column_design_rc import breakdown, verdict
from database import get_development_length
from footing_pad import CONCRETE_COST, MIN_SPACING, STEEL_COST, _cover_weight, _transfer
from footing_shared import _bars, _closer

THIN, THICK, STEP = 300, 1500, 50
BARS = (12, 16, 20, 25)
REACH = (0.3, 0.6, 0.9, 1.2, 1.5, 2.0)  # m past the outer column lines
STIFF = 120  # soil stiffness in kN/m3 for every kN/m2 of sbc
WATER = 9.81
STATION = 0.1  # m between the sections that are looked at
AT_COLUMNS, BETWEEN = 0.75 / 0.5, 0.60 / 0.5  # bending per metre along the columns, against the mean of the strip
ELSEWHERE = 0.25 / 0.5
FAR, STAYS = 3.0, 2.0  # m of strip past its last column, and how much of a longer one stays with it
NECK = 0.6
GROUPS = (0.0, 0.6, 1.1, 1.6, 2.1, 2.6)  # m, column lines this close together may share a strip

_GROUPS = [
    ("Bending", ("bottomX", "bottomY", "topX", "topY")),
    ("Shear and punching", ("shear", "punching")),
    ("Soil", ("soilPressure", "uplift", "water", "stiff")),
    ("Bars", ("spacingMin", "anchorage", "transferBearing", "transferLength")),
    ("Durability", ("nominalCover", "concreteGrade")),
]

Rect = tuple[float, float, float, float]


# ---- The slab on the plan ----

def outline(i: dict[str, Any], reach: float) -> list[Rect]:
    """The raft as rectangles that do not overlap: left, top, right, bottom, m."""
    xs, ys = i["xs"], i["ys"]
    limits = i.get("limits") or [None] * 4
    grown = []
    for p, q in i["rooms"]:
        r = [xs[p] - reach, ys[q] - reach, xs[p + 1] + reach, ys[q + 1] + reach]
        for k in (0, 1):
            if limits[k] is not None:
                r[k] = max(r[k], limits[k])
            if limits[k + 2] is not None:
                r[k + 2] = min(r[k + 2], limits[k + 2])
        grown.append(r)
    across, down = (sorted({r[k] for r in grown} | {r[k + 2] for r in grown}) for k in (0, 1))
    out: list[Rect] = []
    for y1, y2 in zip(down, down[1:]):
        row: list[list[float]] = []
        for x1, x2 in zip(across, across[1:]):
            if any(r[0] <= x1 and r[2] >= x2 and r[1] <= y1 and r[3] >= y2 for r in grown):
                if row and row[-1][1] == x1:
                    row[-1][1] = x2
                else:
                    row.append([x1, x2])
        for x1, x2 in row:
            above = next((n for n, r in enumerate(out) if r[0] == x1 and r[2] == x2 and r[3] == y1), None)
            if above is None:
                out.append((x1, y1, x2, y2))
            else:
                out[above] = (x1, out[above][1], x2, y2)
    return out


def around(shape: list[Rect]) -> float:
    """Length of the edge of the slab, m."""
    total = 0.0
    for way in (0, 1):
        cuts = sorted({r[k] for r in shape for k in (1 - way, 3 - way)})
        rows = [sorted((r[way], r[way + 2]) for r in shape if r[1 - way] <= a + 1e-9 and r[3 - way] >= z - 1e-9) for a, z in zip(cuts, cuts[1:])]
        for (a, z), row in zip(zip(cuts, cuts[1:]), rows):
            ends = 0
            last = -math.inf
            for p, q in row:
                ends += p > last + 1e-9
                last = max(last, q)
            total += 2 * ends * (z - a)
    return total


def _section(shape) -> dict[str, float]:
    """Area, middle and stiffness of the outline."""
    area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in shape)
    x, y = (sum((r[2] - r[0]) * (r[3] - r[1]) * (r[k] + r[k + 2]) / 2 for r in shape) / area for k in (0, 1))
    ix = iy = ixy = 0.0
    for r in shape:
        w, h, u, v = r[2] - r[0], r[3] - r[1], (r[0] + r[2]) / 2 - x, (r[1] + r[3]) / 2 - y
        ix += h * w ** 3 / 12 + w * h * u * u
        iy += w * h ** 3 / 12 + w * h * v * v
        ixy += w * h * u * v
    return {"area": area, "x": x, "y": y, "ix": ix, "iy": iy, "ixy": ixy}


def _covered(shape, x, y) -> bool:
    return any(r[0] - 1e-9 <= x <= r[2] + 1e-9 and r[1] - 1e-9 <= y <= r[3] + 1e-9 for r in shape)


def _to_edge(shape, at, way: int, side: int) -> float:
    """m from a point to where the slab ends, going one way."""
    x = at[way]
    while True:
        on = [r[way + 2] if side > 0 else r[way] for r in shape if r[1 - way] - 1e-9 <= at[1 - way] <= r[3 - way] + 1e-9 and r[way] - 1e-9 <= x <= r[way + 2] + 1e-9]
        far = (max if side > 0 else min)(on, default=x)
        if abs(far - x) < 1e-9:
            return abs(x - at[way])
        x = far


# ---- The loads ----

def _cases(cols, middle) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(cases for the soil, factored cases). Each has p, mx and my of every column, with their signs, and the sideways push of all together."""
    # An earthquake turns the building about its own middle, wherever this slab lies under it.
    side = [[(c["place"][k] > middle[k] + 0.05) - (c["place"][k] < middle[k] - 0.05) for k in (0, 1)] for c in cols]
    shakes = any(c["eqAxial"] or c["eqX"] or c["eqY"] for c in cols)
    out = []
    for steady, moving in (((("DL + LL", 1.0, 1.0),), (("DL + LL ± EL", 1.0, 1.0, 1.0), ("DL ± EL", 1.0, 0.0, 1.0))), ((("1.5 (DL + LL)", 1.5, 1.5),), quake.COMBINATIONS)):
        rows = []
        for name, fd, fl in steady:
            rows.append({"name": name, "p": [fd * c["pDead"] + fl * c["pLive"] for c in cols], "mx": [fd * c["xDead"] + fl * c["xLive"] for c in cols], "my": [fd * c["yDead"] + fl * c["yLive"] for c in cols],
                         "push": [sum(fd * c.get(f"h{k}Dead", 0.0) + fl * c.get(f"h{k}Live", 0.0) for c in cols) for k in "xy"]})
        for name, fd, fl, fe in moving if shakes else ():
            for a, b in ((1, quake.OTHER_WAY), (1, -quake.OTHER_WAY), (quake.OTHER_WAY, 1), (-quake.OTHER_WAY, 1)):
                for sign in (1, -1):
                    ex, ey = fe * sign * a, fe * sign * b
                    rows.append({"name": f"{name}, mainly {'across' if abs(a) > abs(b) else 'down'} the plan",
                                 "p": [fd * c["pDead"] + fl * c["pLive"] + c["eqAxial"] * (ex * s[0] + ey * s[1]) for c, s in zip(cols, side)],
                                 "mx": [fd * c["xDead"] + fl * c["xLive"] + ex * c["eqX"] for c in cols],
                                 "my": [fd * c["yDead"] + fl * c["yLive"] + ey * c["eqY"] for c in cols],
                                 "push": [sum(fd * c.get(f"h{k}Dead", 0.0) + fl * c.get(f"h{k}Live", 0.0) + e * c.get(f"h{k}Eq", 0.0) for c in cols) for k, e in (("x", ex), ("y", ey))]})
        out.append(rows)
    return out[0], out[1]


def _plane(case, cols, s) -> tuple[float, float, float]:
    """The pressure q = a + bx x + by y under the whole raft, x and y from its middle, kN/m2."""
    n = sum(case["p"])
    mx = sum(p * (c["place"][0] - s["x"]) + m for p, m, c in zip(case["p"], case["mx"], cols))
    my = sum(p * (c["place"][1] - s["y"]) + m for p, m, c in zip(case["p"], case["my"], cols))
    whole = s["ix"] * s["iy"] - s["ixy"] ** 2
    return n / s["area"], (mx * s["iy"] - my * s["ixy"]) / whole, (my * s["ix"] - mx * s["ixy"]) / whole


def _press(cols, cases, shape, s) -> dict[str, Any]:
    """Largest and smallest pressure of the columns' loads at the corners, and where they come from."""
    corners = {(x - s["x"], y - s["y"]) for x, y in s.get("piles") or {(r[a], r[b]) for r in shape for a in (0, 2) for b in (1, 3)}}
    high, low = (-math.inf, ""), (math.inf, "")
    for case in cases:
        a, bx, by = _plane(case, cols, s)
        q = [a + bx * x + by * y for x, y in corners]
        high, low = max(high, (max(q), case["name"])), min(low, (min(q), case["name"]))
    return {"high": high[0], "case": high[1], "low": low[0], "lowCase": low[1]}


# ---- Strips along the column lines ----

def _grouped(lines, near: float) -> list[list[int]]:
    """Column lines in strips, each no wider than `near` from its first line to its last."""
    out: list[list[int]] = []
    for n, at in lines:
        if out and at - first <= near + 1e-9:
            out[-1].append(n)
        else:
            out.append([n])
            first = at
    return out


def _hold(s: dict[str, float], strip) -> list[list[tuple[float, float]]]:
    """The piles of a strip, by station: place along and across."""
    way, out = strip["way"], [[] for _ in strip["spots"]]
    for at in s["piles"]:
        k = int((at[way] - strip["from"]) / strip["step"])
        if 0 <= k < len(out) and any(p <= at[way] < q and abs(at[1 - way] - y) <= w / 2 + 1e-9 for p, q, w, y in strip["pieces"]):
            out[k].append((at[way], at[1 - way]))
    return out


def _necks(runs, pieces) -> list[tuple[float, float]]:
    """The runs of a strip, also cut in the middle of a neck: where a notch leaves less than NECK of its usual width. The strips that cross it carry on there."""
    out = []
    for a, z in runs:
        cuts = sorted({v for p, q, *_ in pieces if a <= p and q <= z for v in (p, q)})
        wide = [sum(w for p, q, w, _ in pieces if p <= u + 1e-9 and q >= v - 1e-9) for u, v in zip(cuts, cuts[1:])]
        usual = sum(w * (v - u) for w, u, v in zip(wide, cuts, cuts[1:])) / (z - a)
        thin: list[list[float]] = []
        for w, u, v in zip(wide, cuts, cuts[1:]):
            if w < NECK * usual:
                if thin and thin[-1][1] == u:
                    thin[-1][1] = v
                else:
                    thin.append([u, v])
        at = [a, *((u + v) / 2 for u, v in thin if u > a and v < z), z]
        out += list(zip(at, at[1:]))
    return out


def _strips(i, cols, shape, near: float = 0.0) -> list[dict[str, Any]] | None:
    """A strip along every column line or group of them, both ways, cut where the slab ends. None if a part of the slab hangs on no strip."""
    out, empty = [], []
    for way in (0, 1):
        lines = [i["xs"], i["ys"]][1 - way]
        groups = _grouped([(n, lines[n]) for n in sorted({c["at"][1 - way] for c in cols})], near)
        middle = [(lines[g[0]] + lines[g[-1]]) / 2 for g in groups]
        for n, group in enumerate(groups):
            low = (middle[n - 1] + middle[n]) / 2 if n else -math.inf
            high = (middle[n] + middle[n + 1]) / 2 if n + 1 < len(groups) else math.inf
            pieces = []
            for r in shape:
                from_, far = max(r[1 - way], low), min(r[3 - way], high)
                if far - from_ > 1e-6:
                    pieces.append((r[way], r[way + 2], far - from_, (from_ + far) / 2))
            runs: list[list[float]] = []
            for a, z, *_ in sorted(pieces):
                if runs and a <= runs[-1][1] + 1e-9:
                    runs[-1][1] = max(runs[-1][1], z)
                else:
                    runs.append([a, z])
            for a, z in _necks(runs, pieces):
                on = sorted((k for k, c in enumerate(cols) if c["at"][1 - way] in group and a <= c["place"][way] <= z), key=lambda k: cols[k]["place"][way])
                if not on:
                    empty += [(way, max(p, a), min(q, z), y - w / 2, y + w / 2) for p, q, w, y in pieces if min(q, z) > max(p, a)]
                    continue
                first, last = cols[on[0]]["place"][way], cols[on[-1]]["place"][way]
                for p, q in ((a, first - STAYS), (last + STAYS, z)):
                    if q - p > FAR - STAYS:
                        empty += [(way, max(p, u), min(q, v), y - w / 2, y + w / 2) for u, v, w, y in pieces if min(q, v) > max(p, u)]
                        a, z = (q, z) if p == a else (a, p)
                mine = [(max(p, a), min(q, z), w, y) for p, q, w, y in pieces if min(q, z) - max(p, a) > 1e-6]
                count = max(math.ceil((z - a) / STATION), 10)
                step = (z - a) / count
                mids = [a + (k + 0.5) * step for k in range(count)]
                spots = []  # the slab at every station: position, area per station, moment of that area across
                for x in mids:
                    here = [(w, y) for p, q, w, y in mine if p <= x < q]
                    wide = sum(w for w, _ in here)
                    spots.append((x, wide, sum(w * y for w, y in here) / wide if wide else 0.0))
                out.append({"way": way, "cols": on, "from": a, "to": z, "step": step, "spots": spots, "pieces": mine})
    # A stretch with no column hangs on the strips that cross it, so none of those may be empty there.
    for n, (way, p, q, u, v) in enumerate(empty):
        for way2, p2, q2, u2, v2 in empty[n + 1:]:
            if way2 != way and min(q, v2) - max(p, u2) > 1e-6 and min(v, q2) - max(u, p2) > 1e-6:
                return None
    return out


def _forces(strip, cols, cases, s) -> list[dict[str, Any]]:
    """The largest bending (bottom and top in tension, kN.m/m) and shear (kN/m) of the strip at every section between stations."""
    way, step, spots = strip["way"], strip["step"], strip["spots"]
    here = [cols[k] for k in strip["cols"]]
    at = [c["place"][way] for c in here]
    half = [c[("colB", "colD")[way]] / 2000 for c in here]
    sections = []
    # Where the slab steps, the bending spreads into the full width at 45 degrees.
    side = max(round(sum(w for _, w, _ in spots) / len(spots) / 4 / step), 1)
    run = [0.0]
    for _, w, _ in spots:
        run.append(run[-1] + w)
    for k in range(1, len(spots)):
        x = strip["from"] + k * step
        a, z = max(k - side, 0), min(k + side, len(spots))
        wide = (run[z] - run[a]) / (z - a)
        gap = min(abs(x - a) - h for a, h in zip(at, half))
        sections.append({"x": x, "wide": wide, "face": gap, "bottom": 0.0, "top": 0.0, "shear": 0.0, "bottomCase": "", "topCase": "", "shearCase": "", "k": k})
    held = {n: k for k, n in enumerate(strip["cols"])}
    piles = _hold(s, strip) if s.get("piles") else None
    # What presses up at every station: the slab's width, or the piles that stand there.
    press = [w for _, w, _ in spots]
    if piles and len({k for k, some in enumerate(piles) if some}) > 1:
        press = [len(some) / step for some in piles]
    area = sum(press) * step
    mean = sum(w * x for w, (x, _, _) in zip(press, spots)) * step / area
    turn = sum(w * (x - mean) ** 2 for w, (x, _, _) in zip(press, spots)) * step
    for case in cases:
        a, bx, by = _plane(case, cols, s)
        along, across, m0, m1 = (bx, by, s["x"], s["y"]) if way == 0 else (by, bx, s["y"], s["x"])
        if piles:
            soil = [sum(a + along * (x - m0) + across * (y - m1) for x, y in some) / step for some in piles]
        else:
            soil = [w * (a + along * (x - m0) + across * (y - m1)) for x, w, y in spots]
        load = [case["p"][n] for n in held]
        bend = [case["mx" if way == 0 else "my"][n] for n in held]
        total, up = sum(load), sum(soil) * step
        target = (total + up) / 2 if up > total > 0.3 * up else total
        if total and target != total:
            load, bend = [p * target / total for p in load], [m * target / total for m in bend]
        # What is missing for balance is added in a straight line.
        level = (target - up) / area
        wrong = sum(p * (x - mean) + m for p, x, m in zip(load, at, bend)) - sum(q * (x - mean) for q, (x, _, _) in zip(soil, spots)) * step
        slope = wrong / turn
        v = m = 0.0
        waiting = sorted(zip(at, load, bend))
        n = 0
        for sec in sections:
            x0, w = spots[sec["k"] - 1][0], press[sec["k"] - 1]
            q = (soil[sec["k"] - 1] + w * (level + slope * (x0 - mean))) * step
            m += v * step + q * step / 2
            v += q
            while n < len(waiting) and waiting[n][0] <= sec["x"]:
                x, p, extra = waiting[n]
                v -= p
                m -= p * (sec["x"] - x) - extra
                n += 1
            wide = sec["wide"]
            if wide < 0.05:
                continue
            if sec["face"] >= -step / 2:
                if m / wide > sec["bottom"]:
                    sec.update(bottom=m / wide, bottomCase=case["name"])
                if -m / wide > sec["top"]:
                    sec.update(top=-m / wide, topCase=case["name"])
            if abs(v) / wide > sec["shear"]:
                sec.update(shear=abs(v) / wide, shearCase=case["name"])
    return sections


# ---- Punching ----

def _zone(c, edges, d) -> list[dict[str, Any]]:
    """The ways in which a column can punch through: all round, or out to one or two edges.

    d in mm, edges in mm from the middle of the column: left, right, top, bottom.
    """
    b, h = c["colB"] + d, c["colD"] + d
    out = []
    for left in (True, False):
        for right in (True, False):
            for top in (True, False):
                for bottom in (True, False):
                    sides = (left, right, top, bottom)
                    if sum(sides) < 2 or (sum(sides) == 2 and (left == right)):
                        continue  # an open pair of opposite sides is not a corner
                    if any(on and e < size / 2 for on, e, size in zip(sides, edges, (b, b, h, h))):
                        continue  # no room for this side
                    x1, x2 = (-b / 2 if left else -edges[0]), (b / 2 if right else edges[1])
                    y1, y2 = (-h / 2 if top else -edges[2]), (h / 2 if bottom else edges[3])
                    if any(math.isinf(v) for v in (x1, x2, y1, y2)):
                        continue
                    lines = [(x, (y1 + y2) / 2, 0.0, y2 - y1) for x, on in ((x1, left), (x2, right)) if on]
                    lines += [((x1 + x2) / 2, y, x2 - x1, 0.0) for y, on in ((y1, top), (y2, bottom)) if on]
                    length = sum(u + v for _, _, u, v in lines)
                    gx, gy = sum(x * (u + v) for x, _, u, v in lines) / length, sum(y * (u + v) for _, y, u, v in lines) / length
                    jx = sum(d * (u ** 3 / 12 + (u + v) * (x - gx) ** 2) + u * d ** 3 / 12 for x, _, u, v in lines)
                    jy = sum(d * (v ** 3 / 12 + (u + v) * (y - gy) ** 2) + v * d ** 3 / 12 for _, y, u, v in lines)
                    out.append({"length": length, "area": (x2 - x1) * (y2 - y1), "gx": gx, "gy": gy, "jx": jx, "jy": jy,
                                "far": (max(x2 - gx, gx - x1), max(y2 - gy, gy - y1)), "size": (x2 - x1, y2 - y1), "sides": sum(sides)})
    return out


def _punching(i, cols, cases, planes, s, edges, d) -> dict[str, Any]:
    fck = i["fck"]
    worst = None
    for n, c in enumerate(cols):
        ks = min(1.0, 0.5 + min(c["colB"], c["colD"]) / max(c["colB"], c["colD"]))
        allowed = ks * 0.25 * math.sqrt(fck)
        for z in _zone(c, edges[n], d):
            u, w = z["size"]
            share = [1 - 1 / (1 + 2 / 3 * math.sqrt(p / q)) for p, q in ((u, w), (w, u))]
            for case, (a, bx, by) in zip(cases, planes):
                q = a + bx * (c["place"][0] - s["x"]) + by * (c["place"][1] - s["y"])
                v = case["p"][n] - (0.0 if s.get("piles") else max(q, 0.0) * z["area"] / 1e6)
                if v <= 0:
                    continue
                tau = v * 1000 / (z["length"] * d)
                for m, g, j, far, k in ((case["mx"][n], z["gx"], z["jx"], z["far"][0], share[0]), (case["my"][n], z["gy"], z["jy"], z["far"][1], share[1])):
                    tau += k * (abs(m) * 1e6 + abs(v * 1000 * g)) * far / j
                if worst is None or tau / allowed > worst["tau"] / worst["allowed"]:
                    worst = {"tau": tau, "allowed": allowed, "column": c["id"], "case": case["name"], "sides": z["sides"], "v": v, "length": z["length"]}
    return worst or {"tau": 0.0, "allowed": 0.25 * math.sqrt(fck), "column": cols[0]["id"], "case": "", "sides": 4, "v": 0.0, "length": 0.0}


# ---- One size ----

def _bar_set(i, needs, D, dia, layer) -> dict[str, dict[str, Any]]:
    """The bars of one way across the plan: along the columns and elsewhere at the bottom, and at the top."""
    d = D - i["cover"] - dia * (0.5 + layer)
    out = {"columns": _bars(AT_COLUMNS * needs["bottom"], d, D, dia, i), "between": _bars(ELSEWHERE * needs["bottom"], d, D, dia, i), "top": _bars(BETWEEN * needs["top"], d, D, dia, i, 0.5)}
    tau = needs["shear"](d) / d
    for k in ("columns", "between", "top"):
        out[k] = _closer(out[k], tau, i)
    out["tau"], out["d"] = tau, d
    return out


def _needs(g, cols, way) -> dict[str, Any]:
    mine = [sec for strip in g["strips"] if strip["way"] == way for sec in strip["sections"]]
    top = max(mine, key=lambda x: x["top"])
    bottom = max(mine, key=lambda x: x["bottom"])
    least, s = 0.0, g["section"]
    for strip in g["strips"]:
        at = [cols[k]["place"] for k in strip["cols"]]
        if strip["way"] != way or len(at) < 2:
            continue
        for p, z in zip(at, at[1:]):
            mid = [(p[k] + z[k]) / 2 for k in (0, 1)]
            least = max(least, (z[way] - p[way]) ** 2 / 10 * g["spread"] * max(a + bx * (mid[0] - s["x"]) + by * (mid[1] - s["y"]) for a, bx, by in g["planes"]))
    return {"bottom": max(bottom["bottom"], least), "top": max(top["top"], least), "least": least, "bottomCase": bottom["bottomCase"], "topCase": top["topCase"],
            "shear": lambda d: max((x["shear"] for x in mine if x["face"] >= d / 1000 - 1e-6), default=0.0)}


def _length(i, cols, strips, D) -> tuple[float, float]:
    """(widest spacing of columns on a strip, on average; 1.75 / lambda), m."""
    e = 5000 * math.sqrt(i["fck"]) * 1000
    lam = (STIFF * i["sbc"] * 12 / (4 * e * (D / 1000) ** 3)) ** 0.25
    apart = 0.0
    for strip in strips:
        on = sorted(cols[k]["place"][strip["way"]] for k in strip["cols"] if not cols[k].get("walls"))
        if len(on) > 1:
            apart = max(apart, (on[-1] - on[0]) / (len(on) - 1))
    return apart, 1.75 / lam


def _try(i, cols, g, D, dia) -> dict[str, Any]:
    s, slab = g["section"], g["slab"]["area"]
    sets = {k: _bar_set(i, g["needs"][k], D, dia, n) for n, k in enumerate("xy")}
    cover = _cover_weight(i, D)
    steel = []
    for way, one in (("across", sets["x"]), ("down", sets["y"])):
        for k, what, part in (("columns", "Bottom bars along the columns", 0.5), ("between", "Bottom bars between the columns", 0.5), ("top", "Top bars", 1.0)):
            steel.append(cut(f"{what}, {way} the plan", "Straight, lapped", dia, 0, None, f"@ {one[k]['spacing']} c/c", part * slab * 1000 / max(one[k]["spacing"], 10)))
    kg = sum(weigh(steel).values())
    r = {"D": D, "barDia": dia, "reach": g["reach"], "shape": g["shape"], "area": slab, "sets": sets, "needs": g["needs"], "cuts": steel, "steel": kg, "cost": slab * D / 1000 * CONCRETE_COST + kg * STEEL_COST,
         "soil": {"cover": cover, "high": g["press"]["high"] + cover / g["spread"], "low": g["press"]["low"] + cover / g["spread"], "case": g["press"]["case"], "lowCase": g["press"]["lowCase"]},
         "punching": _punching(i, cols, g["strength"], g["planes"], s, g["edges"], D - i["cover"] - dia)}
    r["asks"] = [quake.ask(*quake.PRESSURE, i["sbc"], {way: {**x, "need": x["need"] + cover / g["spread"]} for way, x in g["apart"].items()})]
    r["stiff"] = _length(i, cols, g["strips"], D)
    push = WATER * max(i["depth"] - i["water"], 0.0) * slab if i.get("water") is not None else 0.0
    r["water"] = {"push": push, "hold": sum(c["pDead"] for c in cols) + cover * slab}
    d2 = D - i["cover"] - 1.5 * dia
    r["transfers"] = [_transfer({**i, **c}, [{"p": case["p"][n], "mx": case["mx"][n], "my": case["my"][n]} for case in g["strength"]], 2 * min(e[2:]), 2 * min(e[:2]), c["colB"], c["colD"], D, d2)
                      for n, (c, e) in enumerate(zip(cols, g["edges"])) if not c.get("walls")]  # the walls' bars are in core_wall.py
    r["checks"] = _checks(i, cols, g, r)
    if g.get("more"):
        g["more"](g, r)
    r["verdictBreakdown"] = breakdown(r["checks"], g.get("groups") or _GROUPS)
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], g.get("name") or "raft")
    return r


def _checks(i, cols, g, r) -> dict[str, dict[str, Any]]:
    c: dict[str, dict[str, Any]] = {}
    q, thicker = r["soil"], "Make the raft thicker."
    c["soilPressure"] = _check("Pressure on the soil ≤ safe bearing capacity (IS 456 Cl. 34.1)", "Soil pressure", i["sbc"], q["high"], q["high"] <= i["sbc"] * (1 + 1e-9), "kN/m²", "≤",
                               f"Worst case: {q['case']}. Includes the raft and the earth above it.", "Let the raft reach further out, or improve the soil.")
    c["uplift"] = _check("The raft presses on the soil everywhere", "No lifting", 0.0, q["low"], q["low"] >= 0, "kN/m²", "≥", None, "Let the raft reach further out.")
    push, hold = 1.2 * r["water"]["push"], 0.9 * r["water"]["hold"]
    if push:
        c["water"] = _check("Water in the ground does not lift the building (Cl. 20.1)", "Floating", push, hold, hold >= push, "kN", "≥", None, "Put the raft higher, or make it heavier.")
    apart, most = r["stiff"]
    c["stiff"] = _check("Stiff enough to press evenly (IS 2950 Cl. 5.1.1)", "Stiffness", most, apart, apart <= most, "m between columns", "≤", None, thicker)
    for k, name in (("x", "across"), ("y", "down")):
        one = r["sets"][k]
        s = min((one["columns"], one["between"]), key=lambda x: x["muR"] / max(x["mu"], 1e-9) if not x["tooThin"] else 0)
        c["bottom" + k.upper()] = _check(f"Bending {name} the plan at the columns, bottom bars", "Bending", s["mu"], s["muR"], not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN·m/m", "≥", s["notation"], thicker)
        s = one["top"]
        c["top" + k.upper()] = _check(f"Bending {name} the plan between the columns, top bars", "Bending", s["mu"], s["muR"], not s["tooThin"] and s["muR"] >= s["mu"] * (1 - 1e-9), "kN·m/m", "≥", s["notation"], thicker)
    tight = [(one["tau"], min(one[k]["tauC"] for k in ("columns", "between", "top"))) for one in r["sets"].values()]
    tau, tau_c = max(tight, key=lambda x: x[0] / x[1])
    c["shear"] = _check("One-way shear, without stirrups (Cl. 40.2)", "Shear", tau_c, tau, tau <= tau_c, "N/mm²", "≤", None, thicker)
    p = r["punching"]
    c["punching"] = _check("Punching around a column (Cl. 31.6.3)", "Punching", p["allowed"], p["tau"], p["tau"] <= p["allowed"], "N/mm²", "≤", f"Worst at {p['column']}: {p['case']}.", thicker)
    closest = min(one[k]["spacing"] for one in r["sets"].values() for k in ("columns", "between", "top"))
    c["spacingMin"] = _check("Closest bar spacing, room for concrete (Cl. 26.3.2)", "Bar spacing", MIN_SPACING, closest, closest >= MIN_SPACING, "mm", "≥", None, thicker)
    # The bars run on under all columns; only past the outer ones can they be too short.
    ld = get_development_length(i["fck"], i["fy"], r["barDia"])
    worst = (math.inf, 0.0, 0.0)
    for strip in g["strips"]:
        on = [cols[k] for k in strip["cols"]]
        size, place = ("colB", "colD")[strip["way"]], strip["way"]
        s = r["sets"]["xy"[place]]["columns"]
        for col, end, side in ((on[0], strip["from"], -1), (on[-1], strip["to"], 1)):
            face = col["place"][place] + side * col[size] / 2000
            run = abs(end - face) * 1000 - i["cover"] + 8 * r["barDia"]
            mu = max((x["bottom"] for x in strip["sections"] if (x["x"] - face) * side >= -STATION and x["face"] < 2 * STATION), default=0.0)
            need = min(AT_COLUMNS * mu / s["muR"], 1.0) * ld
            if run - need < worst[0]:
                worst = (run - need, need, run)
    c["anchorage"] = _check("Bars past the outer columns are long enough (Cl. 26.2.1)", "Anchorage", worst[1], worst[2], worst[2] >= worst[1], "mm", "≥", "Counts a 90° bend at the edge of the raft.", "Let the raft reach further out, or use thinner bars.")
    full = [(t["bearing"] + 0.67 * i["fy"] * (t["have"] + t["extra"] * math.pi / 4 * col["colBarDia"] ** 2) / 1000, t, col) for t, col in zip(r["transfers"], [c for c in cols if not c.get("walls")])]
    capacity, t, col = min(full, key=lambda x: x[0] / x[1]["pu"])
    c["transferBearing"] = _check("Column loads pass into the raft (Cl. 34.4)", "Load transfer", t["pu"], capacity, capacity >= t["pu"], "kN", "≥",
                                  f"Add {t['extra']} dowels of {col['colBarDia']} mm beside the bars of {col['id']}." if t["extra"] else "Concrete bearing plus the column bars.")
    t = max(r["transfers"], key=lambda x: x["ldCompression"])
    c["transferLength"] = _check("Column bars grip in the raft (Cl. 26.2, 34.4)", "Column bar length", t["ldCompression"], t["available"], t["available"] >= t["ldCompression"], "mm", "≥", None, thicker)
    c["nominalCover"] = _check("Nominal cover for foundations (Cl. 26.4.2.2)", "Cover", 50.0, i["cover"], i["cover"] >= 50, "mm", "≥")
    c["concreteGrade"] = _check("Concrete grade (Cl. 6.1.2)", "Concrete grade", MIN_RC_GRADE, i["fck"], i["fck"] >= MIN_RC_GRADE, "N/mm²", "≥")
    return c


def _ground(i, cols, reach, on=None) -> dict[str, Any] | None:
    """Everything that does not depend on the thickness, for one reach. on: from the outline to the piles under it, as _section() gives the soil."""
    shape = outline(i, reach)
    if not all(_covered(shape, c["place"][0] + a * c["colB"] / 2000, c["place"][1] + b * c["colD"] / 2000) for c in cols for a in (-1, 1) for b in (-1, 1)):
        return None
    slab = _section(shape)
    s = on(shape) if on else slab
    if s is None:
        return None
    soil, strength = _cases(cols, i.get("centre") or (s["x"], s["y"]))
    return {"reach": reach, "shape": shape, "section": s, "slab": slab, "spread": s["area"] / slab["area"], "soil": soil, "strength": strength, "press": _press(cols, soil, shape, s), "apart": quake.by_way(soil, lambda case: _press(cols, [case], shape, s)["high"]),
            "planes": [_plane(case, cols, s) for case in strength],
            "edges": [[1000 * _to_edge(shape, c["place"], way, side) for way in (0, 1) for side in (-1, 1)] for c in cols]}


def _carried(i, cols, g) -> bool:
    """Fill in the strips with the least bending and what they need. False if no grouping carries the whole slab."""
    best = None
    seen = []
    for near in GROUPS:
        strips = _strips(i, cols, g["shape"], near)
        if strips is None or [x["cols"] for x in strips] in seen:
            continue
        seen.append([x["cols"] for x in strips])
        for strip in strips:
            strip["sections"] = _forces(strip, cols, g["strength"], g["section"])
        tried = {**g, "strips": strips}
        needs = {k: _needs(tried, cols, n) for n, k in enumerate("xy")}
        score = sum(n[k] for n in needs.values() for k in ("bottom", "top"))
        if best is None or score < best[0] - 1e-6:
            best = (score, strips, needs)
    if best:
        g["strips"], g["needs"] = best[1:]
    return best is not None


def _bad(r) -> tuple[int, float]:
    return sum(x["status"] == "UNSAFE" for x in r["checks"].values()), r["cost"]


def _thinnest(i, cols, g, deepest, best, failed):
    """The cheapest slab that passes on this ground, and the nearest that does not, against those found before."""
    found = None
    for D in range(THIN, deepest + 1, STEP):
        if found and D > found + 3 * STEP:
            break
        apart, most = _length(i, cols, g["strips"], D)
        if D < deepest and (apart > most or _punching(i, cols, g["strength"], g["planes"], g["section"], g["edges"], D - i["cover"] - 12)["tau"] > 0.25 * math.sqrt(i["fck"])):
            continue
        for dia in BARS:
            r = _try(i, cols, g, D, dia)
            if r["verdict"] == "SAFE":
                found = found or D
                if best is None or r["cost"] < best["cost"] - 1:
                    best = r
            elif failed is None or _bad(r) < _bad(failed):
                failed = r
    return best, failed


def design(inputs: dict[str, Any]) -> dict[str, Any] | None:
    """The cheapest raft that passes, or the one that comes nearest. None if a raft cannot be worked out for this plan."""
    i = dict(inputs)
    cols = [{**c, "place": tuple(c.get("place") or (i["xs"][c["at"][0]], i["ys"][c["at"][1]]))} for c in i["columns"]]
    if any(len({c["at"][k] for c in cols}) < 2 for k in (0, 1)):
        return None
    deepest = max(THIN, min(THICK, STEP * math.floor(i["depth"] * 1000 / STEP + 1e-9)))
    best = failed = None
    seen = set()
    grounds = [g for reach in i.get("reaches") or REACH if (g := _ground(i, cols, reach))]
    if not grounds:
        return None
    fits = [g for g in grounds if g["press"]["high"] + _cover_weight(i, THIN) <= i["sbc"] and g["press"]["low"] + _cover_weight(i, THIN) >= 0]
    for g in (fits or grounds[-1:])[:3]:
        if tuple(g["shape"]) in seen:
            continue
        seen.add(tuple(g["shape"]))
        if not _carried(i, cols, g):
            continue
        best, failed = _thinnest(i, cols, g, deepest, best, failed)
    return best or failed
