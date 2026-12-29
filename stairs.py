"""
stairs.py

Straight and dog-legged stairs of reinforced concrete: the steps, the size of
the opening, and the design of the slab under the steps (the waist).

Geometry (IS 1644 and the National Building Code)
- Homes: at least 1.0 m wide, steps at most 190 mm high and at least 250 mm
  deep. Other buildings: 1.5 m, 150 mm and 300 mm.
- At most 15 steps without a landing, and landings as deep as the stair is wide.
- 2.2 m of room above the steps.
layout() takes the most comfortable steps that fit the room.

How they stand
- Everything spans one way, along the stair, between two beams that run across
  it, so the span is the distance between the middles of the beams (IS 456
  Cl. 33.1 a).
- The stair starts at one wall of the room, its "end". Dog-legged: the half-way
  landing is at that wall, on a beam of its own at half the storey height
  between the columns. Both flights span from there to the beam at the floor.
- Straight: the foot is at that wall, and the top at a beam at the floor above.
- "run" is the distance from the wall's line to the beam at the other side. Where
  the room goes on for at least 1 m, a beam across the room carries the edge of
  the floor and the stair. Otherwise the stair takes the whole length of the room.

Loads (IS 875-2): 3 kN/m2 in homes, 5 elsewhere. The waist slab weighs more per
metre of plan as it slopes, and each step half its height on average.

Units: m for the geometry, mm for thickness and bars, kN, kN.m.
"""

from __future__ import annotations

import math
from typing import Any

from code_limits import _check
from cuts import cut, weigh
from database import get_development_length, get_tau_c_max, interpolate_tau_c
from slab_panel import _spacing, _tension_factor, bar_area, min_steel_percent, moment_capacity, steel_for

CONCRETE, FINISH = 25.0, 1.0
WALL = 0.23  # m, the beam or wall at each end
WELL = 0.1  # m between the two flights
MOST_STEPS, HEADROOM = 15, 2.2
NARROW = 0.8  # m: a strip of floor beside the stair thinner than this is no use, so the stair takes it
BEYOND = 1.0  # m of floor behind the beam at the open side
COVER = 20
THICKEST = 300
KINDS = {"dog": "Dog-legged", "straight": "Straight"}
RULES = {  # width at least and at most (automatic), steps (rise, tread) from easy to steep
    "home": (1.0, 1.4, [(0.165, 0.28), (0.175, 0.27), (0.175, 0.25), (0.19, 0.25)]),
    "other": (1.5, 2.0, [(0.15, 0.30)])}
MAIN = (10, 12, 16)


class NoRoom(Exception):
    pass


def live(use: str) -> float:
    return 3.0 if use == "home" else 5.0


def spot(at: float | None, side: int, zone: float, across: float) -> float:
    """Where an opening starts, m from the left or top wall of its room. at: the place asked for, or None for a corner.
    It lies against a wall, or leaves a strip of floor on both sides that is wide enough to use; the nearest such place is taken."""
    rest = across - zone
    if rest < 1e-6:
        return 0.0
    if at is None:
        return rest if side else 0.0
    places = [0.0, rest] + ([min(max(at, NARROW), rest - NARROW)] if rest >= 2 * NARROW else [])
    return round(min(places, key=lambda p: abs(p - at)), 3) if at < rest else rest


def _across(kind: str, across: float, use: str, width: float) -> tuple[float, float, float]:
    """Width of a flight, of the well, and of the whole stair, across a room."""
    least, most, _ = RULES["home" if use == "home" else "other"]
    room = across - WALL
    flights, well = (2, WELL) if kind == "dog" else (1, 0.0)
    if width and width < least - 1e-9:
        raise NoRoom(f"a stair {'in a home' if use == 'home' else 'here'} has to be at least {least:g} m wide.")
    need = flights * (width or least) + well
    if need > room + 1e-9:
        raise NoRoom(f"it needs {need + WALL:.2f} m across, and the room is {across:.2f} m.")
    if width:
        return (width, room - flights * width if room - need < NARROW and flights == 2 else well, room) if room - need < NARROW else (width, well, need)
    full = (room - well) / flights
    return (full, well, room) if full <= most or room - need < NARROW else (least, well, need)


def _steps(kind: str, height: float, rise: float) -> tuple[int, list[int]]:
    n = math.ceil(height / rise - 1e-9)
    if kind == "dog":
        n += n % 2
        return n, [n // 2, n // 2]
    return (n, [n]) if n <= MOST_STEPS else (n, [math.ceil(n / 2), n // 2])


def layout(kind: str, heights: list[float], along: float, across: float, use: str, width: float = 0.0, landing: float = 0.0) -> list[dict[str, Any]]:
    """The stair on each storey of a stack, all with the same run, for a room of this size (m between grid lines)."""
    wide, well, zone = _across(kind, across, use, width)
    rest = max(landing or 0.0, wide)
    shortest = None
    for rise, tread in RULES["home" if use == "home" else "other"][2]:
        out = []
        for h in heights:
            n, flights = _steps(kind, h, rise)
            going = [round((k - 1) * tread, 4) for k in flights]
            deep = rest if kind == "dog" or len(flights) > 1 else 0.0
            run = (max(going) if kind == "dog" else sum(going)) + deep + WALL
            out.append({"kind": kind, "height": h, "risers": n, "flights": flights, "rise": h / n, "tread": tread, "going": going, "landing": deep, "width": wide, "well": well, "zone": zone, "run": run})
        if max(max(g["flights"]) for g in out) > MOST_STEPS:
            raise NoRoom(f"the storey is too high for flights of {MOST_STEPS} steps.")
        run = max(g["run"] for g in out)
        shortest = min(run, shortest or run)
        if run > along + 1e-9:
            continue
        whole = along - run < BEYOND
        run = along if whole else run
        for g in out:
            spare = run - g["run"]  # a deeper half-way landing, or a flat piece at the top of a straight stair
            g.update(run=run, whole=whole, top=0.0 if kind == "dog" else spare)
            if kind == "dog":
                g["landing"] += spare
        return out
    if not width and wide > RULES["home" if use == "home" else "other"][0] + 1e-9:  # narrower flights need less landing
        return layout(kind, heights, along, across, use, RULES["home" if use == "home" else "other"][0], landing)
    raise NoRoom(f"it needs {shortest:.2f} m along the stair, and the room is {along:.2f} m." + (" A dog-legged stair is shorter." if kind == "straight" else ""))


def slope(g: dict[str, Any]) -> float:
    """Length along the slope over length on the plan."""
    return math.hypot(g["rise"], g["tread"]) / g["tread"]


def pieces(g: dict[str, Any], waist: float, use: str) -> list[tuple[float, float, float, float, float]]:
    """(from, to, dead, live, width) of one flight with its landing, in kN/m2 of plan,
    measured from the beam at the floor (dog-legged) or at the top (straight)."""
    t, q = waist / 1000, live(use)
    steps = CONCRETE * t * slope(g) + CONCRETE * g["rise"] / 2 + FINISH, q
    flat = CONCRETE * t + FINISH, q
    if g["kind"] == "dog":
        start = WALL / 2 + max(g["going"])
        return [(0.0, start, *steps, g["width"]), (start, g["run"], *flat, g["zone"] / 2)]
    up = g["top"] + WALL / 2
    out = [(0.0, up, *flat, g["width"])] if g["top"] else []
    at = up if out else 0.0
    last = up + g["going"][-1]
    out.append((at, last if len(g["going"]) > 1 else g["run"], *steps, g["width"]))
    if len(g["going"]) > 1:
        out += [(last, last + g["landing"], *flat, g["width"]), (last + g["landing"], g["run"], *steps, g["width"])]
    return out


def statics(run: float, rows: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    """Reactions at the start and the end, and the largest moment, of a simple span under (from, to, kN/m)."""
    far = sum(w * (z - a) * (a + z) / 2 for a, z, w in rows) / run
    near = sum(w * (z - a) for a, z, w in rows) - far
    best = 0.0
    for a, z, w in rows:
        # Shear at the start of this piece, and where it runs out.
        v = near - sum(p * (min(y, a) - x) for x, y, p in rows if x < a)
        for at in (a, z, min(max(a + v / w, a), z) if w else a):
            best = max(best, near * at - sum(p * (min(y, at) - x) * (at - (x + min(y, at)) / 2) for x, y, p in rows if x < at))
    return near, far, best


def reactions(g: dict[str, Any], waist: float, use: str) -> dict[str, tuple[float, float]]:
    """kN from one flight: {"dead": (at the floor or top, at the wall), "live": ...}."""
    rows = pieces(g, waist, use)
    return {k: statics(g["run"], [(a, z, p[n] * w) for a, z, *p, w in rows])[:2] for n, k in enumerate(("dead", "live"))}


def first_waist(g: dict[str, Any]) -> int:
    return max(int(math.ceil(g["run"] * 1000 / 26 / 10) * 10), 150)


def design(g: dict[str, Any], waist: int, use: str, fck: float, fy: float, above: bool = True) -> dict[str, Any]:
    """The slab of a flight and its landing, per metre of width. above: another flight runs over this one."""
    rows = [(a, z, 1.5 * (dead + q)) for a, z, dead, q, _ in pieces(g, waist, use)]
    near, far, mu = statics(g["run"], rows)
    vu = max(near, far)
    tried = [_with(g, waist, fck, fy, mu, vu, dia, above) for dia in MAIN]
    good = [r for r in tried if r["verdict"] == "SAFE"]
    return next((r for r in good if r["spacing"] >= 100), None) or (good or tried)[0]  # thin bars, unless they would stand very close


def _with(g, waist, fck, fy, mu, vu, dia, above) -> dict[str, Any]:
    d = waist - COVER - dia / 2
    least = min_steel_percent(fy) / 100 * waist * 1000
    need = steel_for(mu, d, fck, fy)
    c: dict[str, Any] = {}
    area = max(need or 0.0, least)
    spacing = _spacing(area, dia, min(3 * d, 300)) if need else 80
    c["bars"] = _check("Room between the main bars to place the concrete", "Bar spacing", 75, spacing, spacing >= 75, "mm", "≥", None, "Use a thicker waist.")
    spacing = max(spacing, 10)
    have = bar_area(dia) * 1000 / spacing
    strong = moment_capacity(have, d, fck, fy)
    c["bending"] = _check("Bending strength of the waist slab (Annex G-1.1)", "Bending", mu, strong, strong >= mu and need is not None, "kN·m/m", "≥", None, "Use a thicker waist.")
    # Deflection. More steel makes the slab stiffer.
    basic, ratio = 20.0, g["run"] * 1000 / d
    while True:
        factor = _tension_factor(fy, min(need or area, have), have, d)[0]
        if ratio <= basic * factor or spacing <= 80:
            break
        spacing -= 10
        have = bar_area(dia) * 1000 / spacing
    strong = moment_capacity(have, d, fck, fy)
    c["bending"]["provided"] = strong
    c["deflection"] = _check("Deflection, span / effective depth (Cl. 23.2.1)", "Deflection", basic * factor, ratio, ratio <= basic * factor, "L/d", "≤", None, "Use a thicker waist.")
    tau = vu * 1000 / (1000 * d)
    k = 1.3 if waist <= 150 else 1.0 if waist >= 300 else 1.6 - 0.002 * waist
    allowed = min(k * interpolate_tau_c(fck, 100 * have / (1000 * d)), get_tau_c_max(fck) / 2)
    c["shear"] = _check("Shear stress ≤ k τc, no stirrups in a slab (Cl. 40.2.1.1)", "Shear", allowed, tau, tau <= allowed, "N/mm²", "≤", None, "Use a thicker waist.")
    grip = get_development_length(fck, fy, dia)
    room = 1.3 * strong * 1000 / vu + 12 * dia  # Cl. 26.2.3.3, every bar goes on into the beam
    c["anchorage"] = _check("Grip of the bars at the beams (Cl. 26.2.3.3)", "Anchorage", grip, room, room >= grip, "mm", "≥", None, "Use thinner bars.")
    rise, tread = g["rise"] * 1000, g["tread"] * 1000
    easy = 2 * rise + tread
    c["steps"] = _check("Comfortable steps, 2 × height + depth", "Steps", "550 to 700", easy, 550 <= easy <= 700, "mm", "in", None, "Change the room or the storey height.", fail="DETAILING REQUIRED")
    if above:
        clear = g["height"] - waist * slope(g) / 1000 - g["rise"]
        c["headroom"] = _check("Room above the steps, under the next flight (IS 1644)", "Headroom", HEADROOM, clear, clear >= HEADROOM, "m", "≥", None, "Make the storey higher.")
    bad = [x for x in c.values() if x["status"] != "SAFE"]
    verdict = "UNSAFE" if any(x["status"] == "UNSAFE" for x in bad) else "DETAILING REQUIRED" if bad else "SAFE"
    cross = _spacing(least, 8, min(5 * d, 300))
    top = _spacing(max(have / 2, least), dia, min(3 * d, 300))
    r = {"verdict": verdict, "reason": "All checks satisfied." if not bad else f"The stair does not pass: {', '.join(x['shortName'].lower() for x in bad)}.", "checks": c,
         "use": mu / strong if strong else 0.0, "mu": mu, "vu": vu, "d": d, "dia": dia, "spacing": spacing, "cross": cross, "top": top, "waist": waist, "grip": grip,
         "bars": [("Main bars along the stair, at the bottom", f"{dia} mm @ {spacing} mm c/c"),
                  ("Top bars at both ends", f"{dia} mm @ {top} mm c/c, {math.ceil(g['run'] * 0.25 * 20) / 20:.2f} m long past the beam"),
                  ("Bars across", f"8 mm @ {cross} mm c/c"),
                  ("Where the slope meets a landing", f"do not bend the bottom bars round the inner corner: let them cross and run {grip:.0f} mm on")]}
    r["cuts"] = _cuts(g, r)
    r["kg"] = weigh(r["cuts"])
    return r


def _cuts(g, r) -> list[dict[str, Any]]:
    """The bars in all flights and landings of one storey."""
    count = 2 if g["kind"] == "dog" else 1
    each = g["zone"] / count
    long = sum(g["going"][:1] if g["kind"] == "dog" else g["going"]) * (slope(g) - 1) + g["run"]
    top = 0.25 * g["run"] + r["grip"] / 1000
    return [cut("Bottom bars up the flight", "Bent along the slope", r["dia"], count * (each * 1000 / r["spacing"] + 1), long + 2 * r["grip"] / 1000, "crossing at the corners"),
            cut("Top bars at both ends of the flight", "Bent at the end", r["dia"], 2 * count * (each * 1000 / r["top"] + 1), top),
            cut("Bars across the flight", "Straight", 8, count * (long * 1000 / r["cross"] + 1 + 2 * (0.25 * g["run"] * 1000 / r["cross"] + 1)), each)]


def measures(g: dict[str, Any], waist: float) -> tuple[float, float]:
    """Concrete (m3) and shuttering (m2) of one storey, without the beams."""
    count = 2 if g["kind"] == "dog" else 1
    going = sum(g["going"])
    t = waist / 1000
    # The steps reach from beam to beam; the rest is flat.
    sloped = going * g["width"]
    flat = g["landing"] * g["zone"] + g["top"] * g["width"]
    concrete = sloped * (t * slope(g) + g["rise"] / 2) + flat * t
    form = sloped * slope(g) + flat + g["risers"] * g["rise"] * g["width"] + count * 2 * going * t
    return concrete, form


def foot(load: float, pressure: float) -> float:
    """m, the width of the strip of plain concrete in the ground under the first step. load: kN per metre."""
    return max(math.ceil(load * 1.1 / pressure / 0.05 - 1e-9) * 0.05, 0.6)
