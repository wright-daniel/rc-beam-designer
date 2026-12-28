"""
core_wall.py

Concrete walls on three sides of a lift: a back wall and two side walls, open at
the door. They stand on the raft, run up to the slab over the well, and take a
large share of the earthquake and the wind off the frames.

Stiffness (used by frame.py)
- One upright cantilever, held by the floors only through their stiffness in
  their own plane. It bends (0.70 of the full section, as for columns, IS 1893
  Cl. 6.4.3.1) and shears.
- A push along the back wall acts through the shear centre, which lies behind the
  back wall, so that the walls themselves do not twist. Their own small
  resistance to twisting is not counted.
- It is worked out twice: held firmly at the foot, and rocking on the soil under
  the raft. The first gives most force in the walls, the second most in the
  frames and most movement. Every part is designed for the worse one.

Strength (IS 13920:2016 Cl. 10, IS 456)
- Bending with axial load: the whole section with plane strains, each way and
  both signs. A side wall helps the back wall over no more than a tenth of the
  height of the walls (Cl. 10.1.5), and the other way round.
- Both ways together as for columns (IS 456 Cl. 39.6).
- Shear: the back wall takes the push along it, the two side walls share the
  other. 0.8 of a wall's length counts, and its concrete is stronger under load.
- Least steel 0.25% each way, upright with the end bars 0.25% + 1.375% of thickness over length (Table 1),
  more for a stout wall; bars on both faces, none thicker than a tenth of the wall (Cl. 10.1.8).
- Where the edge is squeezed beyond 0.2 fck, the ends and corners become boundary
  elements with 0.8% steel and close ties.

The beam over the door and the beams that meet the walls are in core_beams.py.
Not covered: a wall without a raft.
The limits were read from the printed IS 13920:2016 with its amendments 1 and 2.

Units: m for the geometry, mm for thickness and bars, kN, kN.m, N/mm2.
"""

from __future__ import annotations

import math
from typing import Any

import earthquake as quake
from code_limits import _check
from cuts import cut, weigh
from column_design_rc import breakdown, verdict
from column_section import concrete_stress, steel_stress, strain_at
from database import get_development_length, get_tau_c_max, interpolate_tau_c

THICK = (200, 250, 300)  # mm
KINDS = ("brick", "concrete")
CRACKED = 0.70
SHEAR_MODULUS = 0.4  # x E
ROOM = 1.0       # m of raft past the walls that turns with them, about twice its thickness
FRAMES = 0.25    # share of the earthquake that the frames must take alone, IS 1893 Cl. 7.2.7
NEAR = 1.5       # m of floor round the walls whose load may come to them; only used to see that they are not crushed
COVER = 25       # mm
UPRIGHT = ((10, 250), (10, 200), (10, 150), (12, 200), (12, 150), (12, 100), (16, 150), (16, 100))  # bar, spacing, on both faces
ENDS = ((4, 12), (4, 16), (6, 16), (8, 16), (8, 20), (10, 20), (12, 20), (12, 25))  # bars at each of the four ends and corners
LEVEL = ((8, 200), (8, 150), (10, 200), (10, 150), (10, 100), (12, 150), (12, 100))
_AXES = (.02, .04, .06, .08, .1, .12, .14, .16, .18, .2, .25, .3, .35, .4, .5, .6, .7, .8, .9, 1.0, 1.1, 1.3, 1.6, 2.5, 6.0)  # neutral axis, x section depth
_SLICES = 40

_GROUPS = [("Bending with axial load", ("bending", "steel")), ("Shear", ("shear", "crush", "slide")), ("Thickness", ("thin", "slender", "edge"))]

Rect = tuple[float, float, float, float]


# ---- The section ----

def section(wide: float, deep: float, thick: int) -> dict[str, Any]:
    """The walls round a well that is wide x deep m clear, with u along the back wall and v from its outer face to the door."""
    t = thick / 1000
    B, H = wide + 2 * t, deep + t
    back, side = B * t, (H - t) * t
    area = back + 2 * side
    v = (back * t / 2 + 2 * side * (t + H) / 2) / area
    iu = t * B ** 3 / 12 + 2 * ((H - t) * t ** 3 / 12 + side * ((B - t) / 2) ** 2)  # bending along the back wall
    iv = B * t ** 3 / 12 + back * (v - t / 2) ** 2 + 2 * (t * (H - t) ** 3 / 12 + side * ((t + H) / 2 - v) ** 2)
    h, b = B - t, H - t / 2  # between middle lines
    return {"t": t, "B": B, "H": H, "area": area, "v": v, "iu": iu, "iv": iv, "shearU": B * t, "shearV": 2 * H * t,
            "centre": t / 2 - 3 * b * b / (h + 6 * b)}  # v of the shear centre: behind the back wall, so below 0


def on_plan(well: Rect, end: str, thick: int) -> dict[str, Any]:
    """The walls on the plan, m. well: its clear inside; end: the side of the back wall."""
    left, top, right, bottom = well
    t = thick / 1000
    down = end in ("top", "bottom")
    s = section(*((right - left, bottom - top) if down else (bottom - top, right - left)), thick)
    first = end in ("top", "left")
    outer = {"top": (left - t, top - t, right + t, bottom), "bottom": (left - t, top, right + t, bottom + t),
             "left": (left - t, top - t, right, bottom + t), "right": (left, top - t, right + t, bottom + t)}[end]
    low, high = (outer[1], outer[3]) if down else (outer[0], outer[2])
    along = lambda v: low + v if first else high - v  # noqa: E731
    middle = (left + right) / 2 if down else (top + bottom) / 2
    point = lambda v: (middle, along(v)) if down else (along(v), middle)  # noqa: E731
    x1, y1, x2, y2 = outer
    if down:
        back = (x1, y1, x2, y1 + t) if first else (x1, y2 - t, x2, y2)
        a, z = (y1 + t, y2) if first else (y1, y2 - t)
        walls = [back, (x1, a, x1 + t, z), (x2 - t, a, x2, z)]
    else:
        back = (x1, y1, x1 + t, y2) if first else (x2 - t, y1, x2, y2)
        a, z = (x1 + t, x2) if first else (x1, x2 - t)
        walls = [back, (a, y1, z, y1 + t), (a, y2 - t, z, y2)]
    return {"section": s, "walls": walls, "outer": outer, "along": "x" if down else "y", "middle": point(s["v"]), "push": point(s["centre"]), "backAt": point(t / 2)}


# ---- Stiffness ----

class Core:
    """The walls pushed one way, with the same questions answered as frame.Line. tall: m, the first one from the raft."""

    def __init__(self, name: str, tall: list[float], ei: float, ga: float, turn: float | None = None):
        from frame import solve  # here, because frame.py uses this file
        self.name, self.tall, self.top = name, tall, len(tall)
        z = [sum(tall[:k + 1]) for k in range(self.top)]
        flex = [[(min(p, q) ** 2 * (3 * max(p, q) - min(p, q)) / (6 * ei) + min(p, q) / ga + (p * q / turn if turn else 0.0)) for q in z] for p in z]
        inverse = solve(flex, [[1.0 if r == c else 0.0 for r in range(self.top)] for c in range(self.top)])
        self.stiff = [[inverse[c][r] for c in range(self.top)] for r in range(self.top)]

    def forces(self, moved: list[float]) -> dict[str, Any]:
        """The push of every floor, and the shear and the moment at the foot of every storey."""
        push = [sum(k * m for k, m in zip(row, moved)) for row in self.stiff]
        shear = [sum(push[k:]) for k in range(self.top)]
        moment = [0.0] * (self.top + 1)
        for k in range(self.top - 1, -1, -1):
            moment[k] = moment[k + 1] + shear[k] * self.tall[k]
        return {"push": push, "columns": {}, "beams": {}, "core": {"shear": shear, "moment": moment[:-1], "push": push}}


def turning(s: dict[str, Any], way: str, soil: float) -> float:
    """kN.m for a turn of 1 at the foot, on soil of this stiffness in kN/m3. way: "u" along the back wall, "v" across it."""
    u, v = s["B"] + 2 * ROOM, s["H"] + 2 * ROOM
    return soil * (v * u ** 3 if way == "u" else u * v ** 3) / 12


# ---- Strength ----

def _strips(s: dict[str, Any], way: str, flip: bool, tall: float) -> tuple[list[tuple[float, float]], float, float]:
    """Slices of the section from its squeezed edge: (depth, area), the whole depth and the depth of the middle of the area, mm."""
    t, B, H, reach = s["t"], s["B"], s["H"], tall / 10
    if way == "u":
        D, middle = B, B / 2
        side = min(H, t + reach)
        blocks = [(0.0, t, side), (t, B - t, t), (B - t, B, side)]
    else:
        D, middle = H, s["v"]
        blocks = [(0.0, t, min(B, 2 * (t + reach))), (t, H, 2 * t)]
    out = []
    for a, z, width in blocks:
        n = max(round((z - a) / D * _SLICES), 4)
        step = (z - a) / n
        out += [(1000 * (a + (k + 0.5) * step), 1e6 * step * width) for k in range(n)]
    if flip:
        out, middle = [(1000 * D - y, a) for y, a in out], D - middle
    return out, 1000 * D, 1000 * middle


def _bars_at(s: dict[str, Any], way: str, flip: bool) -> list[float]:
    """Depth of the four groups of bars at the ends and corners, mm."""
    t, B, H = 1000 * s["t"], 1000 * s["B"], 1000 * s["H"]
    at = [t, t, B - t, B - t] if way == "u" else [t, t, H - t, H - t]
    D = B if way == "u" else H
    return [D - y for y in at] if flip else at


def _curves(s: dict[str, Any], way: str, flip: bool, tall: float, fck: float, fy: float) -> list[tuple[float, ...]]:
    """For every depth of the neutral axis: force and moment of the concrete, of steel spread evenly (per mm2 of
    steel per mm2 of wall), and of steel at the ends (per mm2 at each of the four). N, N.mm about the middle of the area."""
    strips, D, middle = _strips(s, way, flip, tall)
    ends = _bars_at(s, way, flip)
    out = []
    for k in _AXES:
        xu = k * D
        row = [0.0] * 6
        for y, a in strips:
            e = strain_at(y, xu, D)
            c = concrete_stress(e, fck)
            f = steel_stress(e, fy) - c
            row[0] += c * a
            row[1] += c * a * (middle - y)
            row[2] += f * a
            row[3] += f * a * (middle - y)
        for y in ends:
            e = strain_at(y, xu, D)
            f = steel_stress(e, fy) - concrete_stress(e, fck)
            row[4] += f
            row[5] += f * (middle - y)
        out.append(tuple(row))
    return out


def capacity(curve: list[tuple[float, ...]], p: float, spread: float, end: float) -> float:
    """kN.m that the section carries with an axial load p in kN. spread: share of steel; end: mm2 at each end."""
    last = None
    for c0, m0, c1, m1, c2, m2 in curve:
        n, m = (c0 + spread * c1 + end * c2) / 1000, (m0 + spread * m1 + end * m2) / 1e6
        if n >= p:
            if last is None:
                return 0.0
            return max(last[1] + (m - last[1]) * (p - last[0]) / (n - last[0]), 0.0)
        last = (n, m)
    return 0.0


def _area(dia: float) -> float:
    return math.pi / 4 * dia ** 2


def cases(force: dict[str, Any], dead: float, live: float, near: float, lean: float, jolt: float = 0.0) -> list[dict[str, Any]]:
    """Factored forces at the foot of one storey. force: its moments and shears from the earthquake and the wind (frame.py).
    near: load of the floors beside it that may come to the walls. lean: moment of the steady load, across the back wall.
    jolt: the share of the dead load that an earthquake adds or takes away by shaking up and down."""
    out = [{"name": "1.5 (DL + LL)", "p": 1.5 * (dead + live + near), "mu": 0.0, "mv": 1.5 * lean, "vu": 0.0, "vv": 0.0, "shake": False, "way": "steady"}]
    for name, fd, fl, fe in quake.COMBINATIONS:
        for one in force:
            for more in (0.0, near) if fd > 1 else (0.0,):
                out.append({"name": name, "p": (fd + math.copysign(fe * jolt, fd - 1)) * dead + fl * live + fd * more, "mu": fe * one["mu"], "mv": fe * one["mv"] + fd * lean, "vu": fe * one["vu"], "vv": fe * one["vv"], "shake": True, "way": one.get("way")})
    return out


def design(i: dict[str, Any]) -> dict[str, Any]:
    """wide, deep (clear, m), thick (mm), tall (m of each storey, the first one from the raft), up (m above the top floor),
    fck, fy, ductile, raft (mm, or None), storeys: for each its forces [{mu, mv, vu, vv}], dead, live, near, lean."""
    s = section(i["wide"], i["deep"], i["thick"])
    fck, fy, t, whole = i["fck"], i["fy"], i["thick"], sum(i["tall"])
    rows = [(k, c) for k, one in enumerate(i["storeys"]) for c in cases(one["forces"], one["dead"], one["live"], one["near"], one["lean"], i.get("jolt") or 0.0)]
    curves = {(way, flip): _curves(s, way, flip, whole, fck, fy) for way, flip in (("u", False), ("v", False), ("v", True))}
    area = s["area"] * 1e6
    # How hard the edge is squeezed, as if nothing cracked.
    far = {"u": s["B"] / 2, "v": max(s["v"], s["H"] - s["v"])}
    squeeze = max(c["p"] / s["area"] + c["mu"] * far["u"] / s["iu"] + c["mv"] * far["v"] / s["iv"] for _, c in rows if c["shake"]) / 1000 / fck
    ringed = i["ductile"] and squeeze > 0.2
    zone = max(t, 200, 50 * math.ceil(0.15 * 1000 * min(s["B"], s["H"]) / 50)) if ringed else max(t, 200)  # mm from the end or corner
    slim = whole / max(s["B"], s["H"])
    least = max(0.0025, 0.0025 + 0.5 * (2 - slim) * max(LEVEL[0][0] ** 2 * math.pi / 2 / LEVEL[0][1] / t - 0.0025, 0.0)) if slim < 2 else 0.0025

    def used(spread: float, end: float, rows=rows) -> tuple[float, dict[str, Any]]:
        puz = (0.45 * fck * area + 0.75 * fy * (spread * area + 4 * end)) / 1000
        worst = (0.0, {})
        for k, c in rows:
            most = capacity(curves["u", False], c["p"], spread, end), min(capacity(curves["v", f], c["p"], spread, end) for f in (False, True))
            power = min(max(1 + (c["p"] / puz - 0.2) / 0.6, 1.0), 2.0)
            u = 99.0 if min(most) <= 0 else (c["mu"] / most[0]) ** power + (c["mv"] / most[1]) ** power
            if u > worst[0]:
                worst = (u, {**c, "storey": k + 1, "mostU": most[0], "mostV": most[1]})
        return worst

    net = 0.0025 * area + 3 * 0.01375 * t * t  # mm2, the ends with the rest, over the three walls
    options = []
    for dia, gap in UPRIGHT:
        spread = 2 * _area(dia) / gap / t
        if spread < least or gap > min(1000 * s["H"] / 5, 3 * t, 450) or dia > t / 10:
            continue
        for n, big in ENDS:
            if n * _area(big) >= (0.008 * zone * t if ringed else 0) and big <= t / 10 and big >= dia and spread * area + 4 * n * _area(big) >= net:
                options.append((spread * area + 4 * n * _area(big), spread, dia, gap, n, big))
    options.sort()
    chosen = None
    for total, spread, dia, gap, n, big in options:
        got = used(spread, n * _area(big))
        chosen = (total, spread, dia, gap, n, big, got)
        if got[0] <= 1:
            break
    total, spread, dia, gap, n, big, (bend, at) = chosen

    # Shear of each wall: the back wall along itself, each side wall with half of the other push.
    need, shears = None, []
    for name, long, key, share in (("back", 1000 * s["B"], "vu", 1.0), ("side", 1000 * s["H"], "vv", 0.5)):
        for k, c in rows:
            v = share * c[key]
            tau = v * 1000 / (t * 0.8 * long)
            hold = interpolate_tau_c(fck, min(100 * (spread + 2 * n * _area(big) / (t * long)), 3.0)) * min(1 + 3 * c["p"] * 1000 / (area * fck), 1.5)
            row = {"wall": name, "storey": k + 1, "case": c["name"], "v": v, "tau": tau, "hold": hold, "more": max(tau - hold, 0.0), "long": long}
            shears.append((c["way"], row))
            if need is None or (row["more"], tau) > (need["more"], need["tau"]):
                need = row
    shortest = 1000 * min(s["B"], s["H"])
    for bar, step in LEVEL:
        flat = 2 * _area(bar) / step / t
        if flat >= 0.0025 and step <= min(shortest / 5, 3 * t, 450) and 0.87 * fy * flat >= need["more"]:
            break
    strong = need["hold"] + 0.87 * fy * flat
    ways = {}  # the same bars under the steady loads, and under each way of the earthquake
    for way in ("steady", "x", "y"):
        if some := [x for x in rows if x[1]["way"] == way]:
            got, row = used(spread, n * _area(big), some), max((x for w, x in shears if w == way), key=lambda x: x["tau"] / (x["hold"] + 0.87 * fy * flat))
            ways[way] = {"bend": got[0], "at": got[1], "shear": row["tau"] / (row["hold"] + 0.87 * fy * flat), "push": row["v"], "wall": row["wall"], "storey": row["storey"], "case": row["case"],
                         "hold": (row["hold"] + 0.87 * fy * flat) * t * 0.8 * row["long"] / 1000}
    slide = min(((0.8 * (c["p"] + 0.87 * fy * total / 1000) / max(math.hypot(c["vu"], c["vv"]), 1e-9)), math.hypot(c["vu"], c["vv"])) for _, c in rows if c["shake"])

    c: dict[str, dict[str, Any]] = {}
    thicker = "Make the walls thicker, or let the frames take more."
    c["thin"] = _check("Thickness of a wall that resists earthquakes (IS 13920 Cl. 10.1.2)", "Wall thickness", 150, t, t >= 150, "mm", "≥")
    slender = 0.75 * max(i["tall"][1:] or i["tall"]) * 1000 / t
    c["slender"] = _check("Height between floors against thickness (IS 456 Cl. 32.2.3)", "Slenderness", 30, slender, slender <= 30, "", "≤")
    c["bending"] = _check("Bending both ways with axial load (IS 456 Cl. 39.6)", "Bending of the lift walls", 1.0, bend, bend <= 1, "", "≤",
                          f"Worst on storey {at.get('storey', 1)}: {at.get('name', '')}.", thicker)
    c["steelMost"] = _check("Upright steel, at most 4% (IS 456 Cl. 26.5.3.1)", "Upright steel", 4.0, 100 * total / area, total <= 0.04 * area, "%", "≤", None, thicker)
    c["shear"] = _check("Shear along the walls (IS 13920 Cl. 10.2)", "Shear of the lift walls", need["tau"], strong, strong >= need["tau"], "N/mm²", "≥", f"Worst in the {need['wall']} wall: {need['case']}.", thicker)
    hardest = max(share * c_[key] * 1000 / (t * 0.8 * long) for long, key, share in ((1000 * s["B"], "vu", 1.0), (1000 * s["H"], "vv", 0.5)) for _, c_ in rows)
    c["crush"] = _check("Largest shear the concrete can pass (IS 456 Table 20)", "Crushing by shear", get_tau_c_max(fck), hardest, hardest <= get_tau_c_max(fck), "N/mm²", "≤", None, thicker)
    c["slide"] = _check("Sliding where one pour meets the next (IS 13920 Cl. 10)", "Sliding between pours", slide[1], slide[0] * slide[1], slide[0] >= 1, "kN", "≥", None, thicker)
    if i.get("raft"):
        foot = 50 * math.ceil(max(12 * big, get_development_length(fck, fy, big) - (i["raft"] - 75) - 4 * big) / 50)  # IS 456 Cl. 26.2.1; a bend counts as 8 bar sizes, 4 of them past it
    b = breakdown(c, _GROUPS)
    says = verdict(b, "wall")
    ties = min(t / 3, 6 * big, 100) if ringed else 0
    ties = 25 * math.floor(ties / 25) if ringed else 0

    lap = 50 * big / 1000
    high = whole - (i.get("raft") or 0) / 1000 + i["up"]
    floors = len(i["tall"])
    up, walls = high / floors + lap, s["area"] / (t / 1000 * (s["B"] + 2 * s["H"]))  # the corners count once
    steel = [cut("Upright bars, one storey", "Straight", dia, floors * spread * area / _area(dia), up, f"{1000 * lap:.0f} lap"),
             cut("Upright bars at ends and corners, one storey", "Straight", big, floors * 4 * n, up, f"{1000 * lap:.0f} lap")]
    for long, count in ((s["B"], 1), (s["H"], 2)):  # 10% for the hooks and corners
        steel.append(cut("Level bars", "Hooked round the end bars", bar, count * flat * t * walls * high * 1000 / _area(bar), 1.1 * long))
    if ringed:
        steel.append(cut("Closed ties at ends and corners", "Closed link, 135 deg hooks", 8, 4 * high * 1000 / ties, 3 * (zone + t) / 1000))
    foot_text = [("Foot", f"The upright bars go down to the bottom bars of the raft and bend outwards there, {foot} mm long")] if i.get("raft") else []
    bars = [("Walls", f"{t} mm thick on the back and both sides, from the raft to the slab over the well"),
            ("Upright bars", f"{dia} mm @ {gap} mm c/c on both faces"),
            ("Ends and corners", f"{n}-{big} mm at each of the two ends and two corners, over {zone} mm"
             + (f", with 8 mm closed ties @ {ties} mm c/c up the full height" if ringed else "")),
            ("Level bars", f"{bar} mm @ {step} mm c/c on both faces, hooked round the end bars"), *foot_text]
    return {"verdict": says[0], "reason": says[1].replace("The wall does", "The lift walls do"), "checks": c, "use": max(bend, need["tau"] / max(strong, 1e-9)), "bars": bars, "kg": weigh(steel), "cuts": steel,
            "section": s, "concrete": s["area"] * high, "form": 2 * (s["B"] + 2 * s["H"]) * high, "high": high, "squeeze": squeeze, "ringed": ringed, "zone": zone, "ties": ties,
            "upright": [dia, gap], "ends": [n, big], "level": [bar, step], "at": at, "ways": ways, "shear": need, "steel": total}
