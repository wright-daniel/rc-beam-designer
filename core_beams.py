"""
core_beams.py

What joins the concrete walls round a lift (core_wall.py) to the floors: the beam
over the door, the beams that meet the walls, and the steel that pulls the
earthquake out of the floors into the walls.

Beam over the door
- The beam along the front of the well is cast with the ends of both side walls.
  When the walls bend along the back wall, their front ends move up and down
  against each other, and this beam holds them together. The share of the push that
  goes round through it is found from its stiffness against that of the back wall,
  as in a closed tube. The walls themselves are designed as if it did not help.
- It hinges before the walls do: stirrups are for the shear when it reaches its own
  strength at both ends (IS 13920 Cl. 6.3.3).
- A short one under a hard shear gets crossing diagonal bars that take all of it
  (IS 13920, coupled walls: above 0.1 sqrt(fck) x clear span / depth).

Beams that meet a wall
- A frame beam beside or behind the well runs into the wall and is held there. What
  is left of it up to the next column is short, so when both ends hinge its shear
  is higher than over its whole span. Its hoops are for that shear, all the way.

Ties
- The push of a floor on the walls reaches them through the beam in line with each
  wall: half by pulling on one side, half by pressing on the other. Extra bars take
  1.5 times the largest pull, and run on until the slab has handed it over.

An engineer must confirm the share through the door beam and the ties: the first is
an estimate of this app, and IS 13920 gives no rule for the second.

Units: m for the geometry, mm for sections and bars, kN, kN.m, N/mm2.
"""

from __future__ import annotations

import math
from typing import Any

from code_limits import _check
from cuts import cut
from database import get_development_length, get_tau_c_max

E_SHEAR = 0.4   # shear modulus, x E
SOFT = 0.35     # share of a beam's stiffness left when it is cracked
WALL_SOFT = 0.5
SURE = 1.5      # earthquake factor
HINGE = 1.4     # beam strength when it hinges against its design strength, IS 13920 Cl. 6.3.3
BARS = ((2, 16), (3, 16), (4, 16), (3, 20), (4, 20), (3, 25), (4, 25))
TIES = ((2, 12), (2, 16), (4, 12), (4, 16), (4, 20), (6, 20), (8, 20), (8, 25))
CROSS = ((4, 12), (4, 16), (4, 20), (4, 25))
HOOPS = (100, 90, 80, 70, 60, 50)
COVER = 30


def _area(dia: float) -> float:
    return math.pi / 4 * dia ** 2


def _strength(n: int, dia: int, b: float, d: float, fck: float, fy: float) -> float:
    """kN.m of bars on one face."""
    force = 0.87 * fy * n * _area(dia)
    return force * (d - 0.42 * force / (0.36 * fck * b)) / 1e6


def _hoops(shear: float, b: float, D: float, dia: float, fy: float) -> tuple[int, int, float, bool]:
    """Hoops of 8 or 10 mm for a shear in kN, with nothing counted for the concrete: legs, spacing, strength, enough."""
    d = D - COVER - 10 - dia / 2
    most = min(d / 4, 6 * dia, 100)  # IS 13920 Cl. 6.3.5
    best = None
    for legs in (2, 4) if b >= 300 else (2,):
        for gap in HOOPS:
            if gap > most:
                continue
            best = (legs, gap, 0.87 * fy * legs * _area(10) * d / gap / 1000)
            if best[2] >= shear:
                return (*best, True)
    best = best or (2, HOOPS[-1], 0.87 * fy * 2 * _area(10) * d / HOOPS[-1] / 1000)
    return (*best, best[2] >= shear)


def through_door(b: float, D: float, clear: float, storey: float, s: dict[str, Any]) -> float:
    """Share of the push along the back wall that goes round through the beams over the doors. s: core_wall.section."""
    wide, deep = b / 1000, D / 1000
    beam = 1 / (clear ** 3 / (12 * SOFT * wide * deep ** 3 / 12) + 1.2 * clear / (E_SHEAR * SOFT * wide * deep))
    front = beam * (s["B"] - s["t"]) ** 2 / storey
    back = WALL_SOFT * E_SHEAR * s["shearU"]
    return front / (front + back)


def _hoop(what: str, clear: float, gap: float, legs: int, b: float, D: float) -> dict[str, Any]:
    return cut(what, "Closed link, 135 deg hooks", 10, (clear * 1000 / gap + 1) * legs / 2, 2 * (b + D) / 1000)


def door(i: dict[str, Any]) -> dict[str, Any]:
    """b, D (mm), clear, storey (m), section, shear (kN, the largest along the back wall in one storey), load (kN/m, factored), fck, fy."""
    b, D, clear, fck, fy = i["b"], i["D"], i["clear"], i["fck"], i["fy"]
    s = i["section"]
    share = through_door(b, D, clear, i["storey"], s)
    push = share * i["shear"] * i["storey"] / (s["B"] - s["t"])
    own = i["load"] * clear / 2
    moment = SURE * push * clear / 2 + i["load"] * clear ** 2 / 12
    least = 0.24 * math.sqrt(fck) / fy * b * D
    for n, dia in BARS:
        d = D - COVER - 10 - dia / 2
        strong = _strength(n, dia, b, d, fck, fy)
        if strong >= moment and n * _area(dia) >= least and (n - 1) * (dia + max(dia, 25)) + dia <= b - 2 * (COVER + 10):
            break
    shear = max(HINGE * 2 * strong / clear, SURE * push) + own
    tau, most = shear * 1000 / (b * d), get_tau_c_max(fck)
    c = {"bend": _check("Bending of the beam over the lift door (IS 456 Annex G)", "Bending over the lift door", moment, strong, strong >= moment, "kN·m", "≥"),
         "crush": _check("Largest shear over the lift door (IS 456 Table 20)", "Shear over the lift door", most, tau, tau <= most, "N/mm²", "≤")}
    legs, gap, hold, enough = _hoops(shear, b, D, dia, fy)
    cross = None
    if (SURE * push + own) * 1000 / (b * d) > 0.1 * math.sqrt(fck) * clear * 1000 / D or (not enough and clear * 1000 < 4 * D):
        slope = math.atan((D - 2 * (COVER + 20)) / (clear * 1000))
        need = (SURE * push + own) * 1000 / (1.74 * fy * math.sin(slope))
        for count, size in CROSS:
            if count * _area(size) >= need:
                break
        hold = count * _area(size) * 1.74 * fy * math.sin(slope) / 1000
        cross = (count, size)
        shear, enough = SURE * push + own, hold >= SURE * push + own
    c["hold"] = _check("Shear when the beam over the lift door hinges (IS 13920 Cl. 6.3.3)" if not cross else "Crossing bars over the lift door (IS 13920, coupled walls)",
                       "Shear steel over the lift door", shear, hold, enough, "kN", "≥")
    grip = 50 * math.ceil(1.5 * get_development_length(fck, fy, max(dia, cross[1] if cross else 0)) / 50)
    text = (f"{b:g} × {D:g} mm, cast with the ends of both side walls. {n}-{dia} mm at the top and at the bottom, running {grip} mm past each side of the door, "
            f"with {legs}-legged 10 mm hoops @ {gap} mm c/c over the door")
    if cross:
        text += f", and {cross[0]}-{cross[1]} mm crossing bars each way from corner to corner"
    steel = [cut("Beam over the lift door, top and bottom", "Straight", dia, 2 * n, clear + 2 * grip / 1000), _hoop("Hoops over the lift door", clear, gap, legs, b, D)]
    if cross:
        steel.append(cut("Crossing bars over the lift door", "Straight, from corner to corner", cross[1], 2 * cross[0], math.hypot(clear, D / 1000) + 2 * grip / 1000))
    return {"checks": c, "text": text, "cuts": steel, "share": share, "push": push, "shear": shear, "cross": cross, "bars": (n, dia)}


def meeting(i: dict[str, Any]) -> dict[str, Any]:
    """b, D (mm), clear (m, from the wall to the column), sagging, hogging (kN.m, its strengths), load (kN/m, factored), dia, fck, fy."""
    b, D = i["b"], i["D"]
    shear = HINGE * (i["sagging"] + i["hogging"]) / i["clear"] + i["load"] * i["clear"] / 2
    tau = shear * 1000 / (b * (D - 50))
    legs, gap, hold, enough = _hoops(shear, b, D, i["dia"], i["fy"])
    most = get_tau_c_max(i["fck"])
    return {"shear": shear, "legs": legs, "gap": gap, "hold": hold, "tau": tau, "most": most, "ok": enough and tau <= most,
            "cuts": [_hoop("Hoops from the wall to the column", i["clear"], gap, legs, b, D)]}


def tie(pull: float, slab: float, fck: float, fy: float) -> dict[str, Any]:
    """Bars for a pull in kN (not factored), and how far they run past the wall so that a slab this thick (mm) hands it over."""
    force = SURE * pull
    for n, dia in TIES:
        strong = 0.87 * fy * n * _area(dia) / 1000
        if strong >= force:
            break
    grip = get_development_length(fck, fy, dia) / 1000
    hand = force / (2 * 0.28 * slab)  # m: 0.28 N/mm2 is the least the concrete carries in shear, IS 456 Table 19, on both sides
    return {"force": force, "strong": strong, "bars": (n, dia), "past": round(math.ceil((hand + grip) * 10) / 10, 1), "grip": 50 * math.ceil(1000 * grip / 50)}
