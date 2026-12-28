"""
tank.py

A water tank on the roof of a building.py building, in one of two ways:

- "plastic": a bought tank on a concrete slab. The slab lies on low brick walls
  over two opposite beams of the room, so that the roof slab carries nothing.
- "concrete": a tank cast on site. It reaches from beam to beam, and its two long
  walls carry it there like deep beams.

Loads
- Water at 9.81 kN/m3, full to the brim. It counts as live load for the strength,
  and all of it moves with the building in an earthquake.
- The weight goes to the two beams evenly over the width of the tank.

Concrete tank, IS 3370 Part 2:2009 with working stresses, M30
- Steel at 130 N/mm2. Concrete not to crack: 2.0 N/mm2 in bending, 1.5 in pull.
- Walls as cantilevers from the floor under the full water depth. Round the
  corners p a²/12, with p a quarter of the depth above the floor and a not more
  than twice the depth, together with the pull of the walls across.
- Floor across the tank: q a²/8 in the middle, and at the walls their moment.
- At least 0.24% steel each way, half on each face.

Bought tanks: usual sizes, every maker differs. The tank must be strapped down.

Units: m for the geometry, mm for thickness and bars, kN, kN.m.
"""

from __future__ import annotations

import math
from typing import Any

from code_limits import _check
from cuts import cut, weigh
from lift import _slab
from slab_panel import _spacing, bar_area

WATER = 9.81
BOUGHT = {500: (0.95, 0.90), 1000: (1.10, 1.25), 1500: (1.25, 1.40), 2000: (1.40, 1.55), 3000: (1.60, 1.75), 5000: (2.05, 1.95), 10000: (2.60, 2.40)}  # litres: across, high
CAST = (2000, 3000, 5000, 7500, 10000, 15000)
KINDS = {"plastic": BOUGHT, "concrete": CAST}
STAND, BRICK = 0.45, 0.23  # m: height and thickness of the low walls
DEEPEST, FREE = 1.5, 0.2  # m of water, and of wall above it
LID, LID_LIVE = 100, 1.5  # mm, kN/m2
FCK, STEEL, BEND, PULL, LEAST = 30, 130.0, 2.0, 1.5, 0.24
COVER = 45  # mm on the water side
PER_HEAD = {"home": (135, 20), "office": (45, 10), "shop": (45, 10), "school": (45, 4), "hospital": (340, 12)}  # litres a day (IS 1172), m2 a person


class NoRoom(Exception):
    pass


def usual(use: str, area: float) -> int:
    """Litres for a day, as the next size of bought tank."""
    head, room = PER_HEAD[use]
    return next((v for v in BOUGHT if v >= head * area / room), max(BOUGHT))


def layout(litres: int, kind: str, span: float, across: float) -> dict[str, Any]:
    """Size and weight of a tank that reaches over `span`, in a room `across` wide the other way."""
    water = litres / 1000 * WATER
    if kind == "plastic":
        round_, high = BOUGHT[litres]
        wide = round_ + 0.3
        thick = next(t for t in range(125, 301, 25) if t >= 1000 * span / 22 or t == 300)
        dead = 0.04 * water + (25 * thick / 1000 + 0.5) * wide * span + 2 * 20 * STAND * BRICK * wide
        out = {"size": [round_, high], "thick": thick, "wide": wide, "tall": STAND + thick / 1000 + high}
    else:
        inside = span - 0.3
        deep = next((h for h in (1.0, 1.25, DEEPEST) if litres / 1000 / h / inside <= max(1.2, min(across - 0.6, 2 * h))), DEEPEST)
        clear = max(litres / 1000 / deep / inside, 0.9)
        deep = litres / 1000 / clear / inside
        high = deep + FREE
        wall = next((t for t in (150, 200, 250) if max(x[0] for x in _walls(inside, clear, high, t, 500)) <= 1), 250)
        floor = next((t for t in (150, 200, 250, 300) if _floor(clear, high, wall, t, 500)[0] <= 1), 300)
        wide = clear + 2 * wall / 1000
        dead = 25 * (span * wide * (floor + LID) / 1000 + 2 * (span + clear) * wall / 1000 * high) + 1.0 * span * wide
        out = {"size": [inside, clear, deep], "thick": floor, "wall": wall, "wide": wide, "tall": 0.1 + high + (floor + LID) / 1000}
    if out["wide"] > across + 1e-9:
        raise NoRoom(f"a {kind} tank for {litres} litres needs {out['wide']:.2f} m, and the room has {across:.2f} m.")
    return {**out, "litres": litres, "kind": kind, "span": span, "across": across, "water": water, "dead": dead, "high": high}


def _face(m: float, pull: float, thick: int, cover: int, fy: float) -> tuple[float, float, int, int]:
    """Working stress: how near to cracking (1 is the limit), mm2/m needed on this face, bar and spacing. m kN.m/m, pull kN/m."""
    crack = 6 * m * 1e6 / (1000 * thick ** 2) / BEND + pull * 1000 / (1000 * thick) / PULL
    d = thick - cover - 6
    need = max(m * 1e6 / (STEEL * 0.87 * d) + pull * 1000 / STEEL / 2, LEAST / 100 * thick * 1000 / 2)
    dia = next((x for x in (8, 10, 12, 16) if 1000 * bar_area(x) / need >= 100), 16)
    return crack, need, dia, _spacing(need, dia, min(300, thick))


def _walls(inside: float, clear: float, high: float, wall: int, fy: float) -> tuple[tuple, tuple]:
    """The upright bars at the foot and the level bars round the corners, water to the brim."""
    full, long = WATER * high, max(inside, clear)
    upright = _face(full * high ** 2 / 6, 0.0, wall, COVER, fy)
    return upright, _face(0.75 * full * min(long, 2 * high) ** 2 / 12, 0.75 * full * long / 2, wall, COVER + upright[2], fy)


def _floor(clear: float, high: float, wall: int, floor: int, fy: float) -> tuple:
    full, a = WATER * high, clear + wall / 1000
    return _face(max((full + 25 * floor / 1000 + 1.0) * a ** 2 / 8, full * high ** 2 / 6), full * high / 2, floor, COVER, fy)


def design(one: dict[str, Any], fck: float, fy: float) -> dict[str, Any]:
    steel: list[dict[str, Any]] = []
    span, wide = one["span"], one["wide"]

    def put(what: str, shape: str, dia: int, gap: float, length: float, over: float, times: float = 1.0) -> None:
        steel.append(cut(what, shape, dia, times * (over * 1000 / gap + 1), length))

    c: dict[str, Any] = {}
    if one["kind"] == "plastic":
        round_, high = one["size"]
        for thick in range(one["thick"], 301, 25):
            load = 1.5 * (one["water"] * 1.04)
            own = 1.5 * (25 * thick / 1000 + 0.5) * wide
            mu = (load / 4 * (span - round_ / 2) + own * span ** 2 / 8) / wide
            c["bend"], dia, gap = _slab("slab under the tank", mu, thick, 25, fck, fy)
            d = thick - 25 - dia / 2
            tau = (load / 2 + own * span / 2) / wide / d
            c["shear"] = _check("Shear without stirrups, at the least steel (IS 456 Table 19)", "Shear in the slab under the tank", 0.28, tau, tau <= 0.28, "N/mm²", "≤")
            c["sag"] = _check("Deflection, span / effective depth (IS 456 Cl. 23.2.1)", "Deflection of the slab under the tank", 26, 1000 * span / d, 1000 * span / d <= 26, "", "≤")
            if all(x["status"] == "SAFE" for x in c.values()):
                break
        cross = _spacing(1.2 * thick, 8, 300)
        put("Slab under the tank, bottom", "Straight", dia, gap, span + 0.2, wide)
        put("Slab under the tank, across", "Straight", 8, cross, wide, span)
        concrete, form = span * wide * thick / 1000, span * wide + 2 * (span + wide) * thick / 1000
        bars = [("Tank", f"{one['litres']} litres, about {round_:.2f} m across and {high:.2f} m high. Usual sizes: check the maker's"),
                ("Slab under it", f"{thick} mm thick, {wide:.2f} m wide, over the whole {span:.2f} m from beam to beam"),
                ("Bars in it", f"{dia} mm @ {gap} mm c/c at the bottom from beam to beam, and 8 mm @ {cross} mm c/c across"),
                ("It stands on", f"brick walls {BRICK * 1000:.0f} mm thick and {STAND * 1000:.0f} mm high, on the beams and not on the roof slab"),
                ("Hold it down", "with steel straps to the slab, against wind and earthquakes")]
    else:
        inside, clear, deep = one["size"]
        wall, floor, high = one["wall"], one["thick"], one["high"]
        (up, need, up_dia, up_gap), (level, _, dia, gap) = _walls(inside, clear, high, wall, fy)
        base, _, floor_dia, floor_gap = _floor(clear, high, wall, floor, fy)
        a = clear + wall / 1000
        for k, name, v in (("up", "walls, upright", up), ("level", "walls, round the corners", level), ("base", "floor", base)):
            c[k] = _check(f"No cracks in the {name} (IS 3370-2)", f"Cracking of the {name}", 1.0, v, v <= 1.0, "of the limit", "≤")
        # The two long walls as beams from support to support.
        load = (one["dead"] + WATER * inside * clear * high + LID_LIVE * span * wide) / 2
        arm = 0.6 * (high + floor / 1000)
        bottom = load * span / 8 * 1000 / (STEEL * arm)
        n = max(2, math.ceil(bottom / bar_area(12)))
        tau = load / 2 * 1000 / (wall * 800 * high)
        spare = 2000 * bar_area(up_dia) / up_gap - need  # upright bars that the water does not use, as stirrups
        holds = min(0.22 + spare * STEEL / (wall * 1000), 2.2)
        c["beam"] = _check("Shear in the long walls, with their upright bars (IS 456 Annex B-5)", "Shear in the long walls", holds, tau, tau <= holds, "N/mm²", "≤")
        lid_check, lid_dia, lid_gap = _slab("cover slab", 1.5 * (25 * LID / 1000 + LID_LIVE) * a ** 2 / 8, LID, 25, FCK, fy)
        c["lid"] = lid_check
        around = 2 * (span + clear)
        put("Walls, upright", "Bent into the floor", up_dia, up_gap, high + 0.6, around, 2)
        put("Walls, level", "Round the corners", dia, gap, around + 1.6, high, 2)
        put("Floor, across", "Bent up at both ends", floor_dia, floor_gap, wide + 0.4, span, 2)
        put("Floor, along", "Bent up at both ends", floor_dia, floor_gap, span + 0.4, wide, 2)
        put("Cover slab, across", "Straight", lid_dia, lid_gap, wide, span)
        put("Cover slab, along", "Straight", 8, 250, span, wide)
        steel.append(cut("Bottom of the long walls", "Straight", 12, 2 * n, span + 0.6))
        concrete = span * wide * (floor + LID) / 1000 + around * wall / 1000 * high
        form = 2 * around * high + 2 * span * wide
        bars = [("Tank", f"{one['litres']} litres: {inside:.2f} × {clear:.2f} m inside, water {deep:.2f} m deep, walls {high:.2f} m high"),
                ("Concrete", f"M{FCK} or better with a waterproofing additive, walls {wall} mm and floor {floor} mm thick, cover slab {LID} mm with a manhole"),
                ("Upright bars in the walls", f"{up_dia} mm @ {up_gap} mm c/c on both faces, bent into the floor"),
                ("Level bars in the walls", f"{dia} mm @ {gap} mm c/c on both faces, running round the corners"),
                ("Bottom of the long walls", f"{n} bars of 12 mm from beam to beam, because these walls carry the tank"),
                ("Bars in the floor", f"{floor_dia} mm @ {floor_gap} mm c/c both ways, top and bottom"),
                ("Bars in the cover slab", f"{lid_dia} mm @ {lid_gap} mm c/c across, 8 mm @ 250 mm c/c along"),
                ("Before use", "Fill it for 7 days and look for leaks (IS 3370-1), before any plaster")]
    bad = [x for x in c.values() if x["status"] != "SAFE"]
    bars.append(("Weight on the building", f"{one['water']:.0f} kN of water and {one['dead']:.0f} kN of tank and slab, half on each of two beams"))
    use = max((x["required"] / x["provided"] if x["comparator"] == "≥" else x["provided"] / x["required"]) if x["provided"] and x["required"] else 0.0 for x in c.values())
    return {"verdict": "UNSAFE" if bad else "SAFE", "reason": "All checks satisfied." if not bad else f"The tank does not pass: {', '.join(x['shortName'].lower() for x in bad)}. Choose a smaller tank or a smaller room.",
            "checks": c, "use": use, "concrete": concrete, "form": form, "kg": weigh(steel), "cuts": steel, "bars": bars}
