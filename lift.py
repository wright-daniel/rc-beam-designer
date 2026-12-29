"""
lift.py

A passenger lift: how much room its well takes, what it weighs on the building,
and the concrete pit under it and slab over it.

Sizes
- WELLS holds the car and the clear inside of the well for each number of people,
  with the pit and the room above the top floor for the usual speed. They are the
  outline dimensions of IS 14665 Part 1, read from a lift maker's copy of the table.
- Every maker needs a little more or less. The maker's own drawing decides.

Loads
- The car is taken to weigh its load plus 500 kg, the counterweight as much as the
  car and half its load, and the machine, ropes and rails 1000 kg together.
- IS 875-2 Cl. 6.1: beams that carry a lift are designed for twice its weight. The
  second half is counted as live load, and goes on to the columns and footings too,
  where 40% would do.
- If the car drops on its buffer, the pit floor takes four times the weight of the
  full car (EN 81-20; IS 14665 leaves it to the maker).
- The walls round the well are 230 mm brick, whatever the other walls are.

Lifts side by side
- Up to MOST lifts stand in one well, with one pit, and a steel beam between them at every floor that
  carries the rails. There is no wall between them. Room for that beam: WALL.
- Every car may drop on its buffer at the same time. The pit walls span between the corners
  or stand up from the floor, whichever needs less.

The pit is a concrete box of its own on the soil, apart from the footings, which
must lie deeper than it where they would be in its way.

Units: m for the geometry, mm for thickness and bars, kN, kN.m.
"""

from __future__ import annotations

import math
from typing import Any

from code_limits import _check
from cuts import cut, weigh
from slab_panel import _spacing, bar_area, min_steel_percent, moment_capacity, steel_for

G = 9.81
WELLS = {  # people: (kg, car, clear well, pit, from the top floor to the slab over the well), across x front to back
    4: (272, (1.1, 0.7), (1.9, 1.3), 1.35, 4.2), 6: (408, (1.1, 1.0), (1.9, 1.7), 1.35, 4.2),  # up to 0.7 m/s
    8: (544, (1.3, 1.1), (1.9, 1.9), 1.5, 4.25), 10: (680, (1.3, 1.35), (1.9, 2.1), 1.5, 4.25),  # up to 1 m/s
    13: (884, (2.0, 1.1), (2.5, 2.0), 1.5, 4.25)}
WALL = 0.23  # m, brick
WALL_WEIGHT = 5.2  # kN/m2 with plaster
MOST = 4  # lifts side by side in one well
NARROW, BEYOND = 0.8, 1.0  # m: as for stairs
COVER_SLAB = 150  # mm, over the well
COVER_DEAD, COVER_LIVE, HOOK = 25 * COVER_SLAB / 1000 + 1.5, 1.5, 10.0  # kN/m2, kN/m2, kN to hang the machine from
PIT_WALL, FLOORS = 200, (200, 250, 300, 350, 400)  # mm
BED = 0.1  # m of levelling concrete
SOIL, REST, TRAFFIC = 18.0, 0.5, 10.0  # kN/m3, earth pressure at rest, kN/m2 on the ground beside the pit


class NoRoom(Exception):
    pass


def usual(use: str) -> int:
    return 6 if use == "home" else 8


def layout(people: int, along: float, across: float, count: int = 1) -> dict[str, Any]:
    """The opening for a lift in a room of this size, m between grid lines. along: from the back of the well to its door."""
    kg, car, (wide, deep), pit, over = WELLS[people]
    zone, run = count * (wide + WALL), deep + WALL
    what = f"{count} lifts for {people} side by side need" if count > 1 else f"a lift for {people} needs"
    if zone > across + 1e-9:
        raise NoRoom(f"{what} {zone:.2f} m across, and the room is {across:.2f} m.")
    if run > along + 1e-9:
        raise NoRoom(f"{what} {run:.2f} m from back to front, and the room is {along:.2f} m.")
    whole = along - run < BEYOND
    zone, run = across if across - zone < NARROW else zone, along if whole else run
    return {"count": count, "need": [round(count * (wide + WALL), 3), round(deep + WALL, 3)], "people": people, "kg": kg, "car": list(car), "well": [round(zone - WALL, 3), round(run - WALL, 3)], "pit": pit, "over": over, "zone": zone, "run": run, "whole": whole}


def weights(kg: float, count: int = 1) -> dict[str, float]:
    """kN, of all the lifts in the well. still: everything that hangs at the top without people; load: the people; fall: on the pit floor if the car drops."""
    car = kg + 500
    still, load = (car + car + kg / 2 + 1000) * G / 1000, kg * G / 1000
    one = {"car": car * G / 1000, "still": still, "load": load, "fall": 4 * (car + kg) * G / 1000}
    return {k: count * v for k, v in one.items()}


def well(b, one) -> tuple[float, float, float, float]:
    """The clear inside of a well on the plan, m: left, top, right, bottom."""
    (i, j), (p, q) = one["room"]
    left, top, right, bottom = sum(b["xs"][:i]), sum(b["ys"][:j]), sum(b["xs"][:p + 1]), sum(b["ys"][:q + 1])
    down, a, half = one["end"] in ("top", "bottom"), one["start"], WALL / 2
    low, high = (left, top) if down else (top, left)
    end = {"top": top, "left": left, "bottom": bottom - one["run"], "right": right - one["run"]}[one["end"]]
    across, along = (low + a + half, low + a + one["zone"] - half), (end + half, end + one["run"] - half)
    return (across[0], along[0], across[1], along[1]) if down else (along[0], across[0], along[1], across[1])


def _slab(name: str, mu: float, thick: int, cover: int, fck: float, fy: float) -> tuple[dict[str, Any], int, int]:
    """Bars for a moment per metre: the check, the bar and its spacing."""
    for dia in (10, 12, 16):
        d = thick - cover - dia / 2
        need = steel_for(mu, d, fck, fy)
        spacing = _spacing(max(need or 0.0, min_steel_percent(fy) / 100 * thick * 1000), dia, min(3 * d, 300))
        strong = moment_capacity(bar_area(dia) * 1000 / max(spacing, 10), d, fck, fy)
        if need is not None and spacing >= 100:
            break
    ok = need is not None and spacing >= 75 and strong >= mu
    return _check(f"Bending strength of the {name} (Annex G-1.1)", f"Bending of the {name}", mu, strong, ok, "kN·m/m", "≥"), dia, spacing


def design(one: dict[str, Any], ground_storey: float, fck: float, fy: float, sbc: float, water: float | None) -> dict[str, Any]:
    """The pit floor and walls, and the slab over the well."""
    wide, deep = one["well"]
    count = one.get("count", 1)
    pit, load = one["pit"], weights(one["kg"], count)
    outer = (wide + 2 * PIT_WALL / 1000, deep + 2 * PIT_WALL / 1000)
    round_, area = 2 * (wide + deep + 2 * PIT_WALL / 1000), outer[0] * outer[1]
    short = min(wide, deep) + PIT_WALL / 1000
    long = max(wide, deep) + PIT_WALL / 1000
    c: dict[str, Any] = {}

    def lean(low: float, wet: float) -> float:
        """Moment at the foot of a pit wall that stands up from the floor, kN.m/m."""
        return REST * (SOIL * pit ** 3 / 6 + TRAFFIC * pit ** 2 / 2) + 10 * wet ** 3 / 6

    for floor in FLOORS:
        down = WALL_WEIGHT * ground_storey * round_ + 25 * PIT_WALL / 1000 * pit * round_ + load["fall"]
        pressure = down / area + 25 * floor / 1000
        low = pit + floor / 1000
        wet = max(low - water, 0.0) if water is not None else 0.0
        push = REST * (SOIL * pit + TRAFFIC) + 10 * wet
        stand = count > 1 and lean(low, wet) < push * long ** 2 / 10  # a long wall stands up from the floor
        side = 1.5 * (lean(low, wet) if stand else push * long ** 2 / 10)
        mu = max(1.5 * down / area * short ** 2 / 8, side if stand else 0.0)
        c["floor"], dia, gap = _slab("pit floor", mu, floor, 50, fck, fy)
        d = floor - 50 - dia / 2
        tau, allowed = 1.5 * load["fall"] / count * 1000 / (4 * (300 + d) * d), 0.25 * math.sqrt(fck)
        c["punch"] = _check("Punching of the buffer through the pit floor (Cl. 31.6.3)", "Punching at the buffer", allowed, tau, tau <= allowed, "N/mm²", "≤")
        if all(x["status"] == "SAFE" for x in c.values()):
            break
    c["soil"] = _check("Pressure on the soil under the pit", "Soil pressure under the pit", sbc, pressure, pressure <= sbc, "kN/m²", "≤")
    c["wall"], wall_dia, wall_gap = _slab("pit walls", side, PIT_WALL, 40, fck, fy)
    if wet:
        weight = 25 * (area * floor / 1000 + PIT_WALL / 1000 * pit * round_) + WALL_WEIGHT * ground_storey * round_
        up = 10 * wet * area
        c["float"] = _check("Weight against ground water lifting the pit (IS 456 Cl. 20.1)", "Floating up in ground water", 1.2 * up, 0.9 * weight, 0.9 * weight >= 1.2 * up, "kN", "≥")
    span = min(wide, deep) + WALL
    c["cover"], top_dia, top_gap = _slab("slab over the well", 1.5 * ((COVER_DEAD + COVER_LIVE) * span ** 2 / 8 + HOOK * span / 4), COVER_SLAB, 20, fck, fy)
    pairs = [(x["required"], x["provided"], x["comparator"]) for x in c.values()]
    bad = [x for x in c.values() if x["status"] != "SAFE"]
    cross = _spacing(min_steel_percent(fy) / 100 * PIT_WALL * 1000 / 2, 8, 300)
    steel = []

    def put(what: str, shape: str, dia: int, gap: float, length: float, over: float, times: int = 1) -> None:
        steel.append(cut(what, shape, dia, times * (over * 1000 / gap + 1), length))

    for a, z in (outer, outer[::-1]):
        put("Pit floor, top and bottom", "Turned up into the walls", dia, gap, a + 2 * floor / 1000, z, 2)
        put("Slab over the well", "Straight", top_dia, top_gap, a + 0.1, z)
    level, up_ = ((8, cross), (wall_dia, wall_gap)) if stand else ((wall_dia, wall_gap), (8, cross))
    put("Pit walls, level", "Round the corners", *level, round_ + 1.6, pit, 2)
    put("Pit walls, upright", "Bent into the floor", *up_, pit + 0.6, round_, 2)
    lid = (wide + 2 * WALL) * (deep + 2 * WALL)
    concrete = {"pit": area * floor / 1000 + round_ * PIT_WALL / 1000 * pit, "top": lid * COVER_SLAB / 1000}
    form = 2 * round_ * pit + 2 * (outer[0] + outer[1]) * floor / 1000 + lid + 2 * (wide + deep + 4 * WALL) * COVER_SLAB / 1000
    return {"verdict": "UNSAFE" if bad else "SAFE", "reason": "All checks satisfied." if not bad else f"The lift does not pass: {', '.join(x['shortName'].lower() for x in bad)}.",
            "checks": c, "use": max((r / p if sign == "≥" else p / r) if r and p else 0.0 for r, p, sign in pairs), "floor": floor, "low": round(low + BED, 3), "outer": outer, "pressure": pressure,
            "concrete": concrete, "form": form, "kg": weigh(steel), "cuts": steel, "loads": load,
            "bars": [("Cars and well" if count > 1 else "Car and well", (f"{count} lifts side by side, each for " if count > 1 else "") + f"{one['people']} people or {one['kg']} kg. Car {one['car'][0]:g} × {one['car'][1]:g} m, well {wide:.2f} × {deep:.2f} m clear inside" + (", with a steel beam between the lifts at every floor for their rails" if count > 1 else "")),
                     ("Pit", f"{pit:g} m deep below the ground floor, with a {floor} mm floor and {PIT_WALL} mm walls of waterproof concrete"),
                     ("Bars in the pit floor", f"{dia} mm @ {gap} mm c/c both ways, top and bottom, turned up into the walls"),
                     ("Bars in the pit walls", f"{level[0]} mm @ {level[1]} mm c/c level and {up_[0]} mm @ {up_[1]} mm c/c upright, on both faces"),
                     ("Slab over the well", f"{COVER_SLAB} mm, {top_dia} mm @ {top_gap} mm c/c both ways at the bottom, with a hook for {HOOK:g} kN{' over each lift' if count > 1 else ''}"),
                     ("Walls round the well", "230 mm brick, with a concrete band at every floor and half-way between floors to fix the rails to"),
                     ("Weight counted", f"{load['still'] + load['load']:.0f} kN hangs at the top, counted twice for the jolts (IS 875-2 Cl. 6.1)")]}
