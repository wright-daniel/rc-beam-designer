"""
tie_beams.py

Beams in the ground, between the columns of a building.py building. Two kinds,
because they do different work:

- "plinth": a plinth beam, its top at ground level. It carries the wall of the
  ground floor from column to column. frame.py bends it with the frame.
- "tie": a foundation tie beam, just above the footings. It carries nothing but
  itself. It keeps two footings from moving apart or together.

suggest() says which pairs of columns need one, and why. In earthquake zones IV
and V footings have to be tied together (IS 1893 Part 1 Cl. 7.12.1), except on
rock; a plinth beam does that too. Soft or filled ground is a second reason.

design() gives a beam the same bars at the top and the bottom, as a tie is
pulled, pushed and bent both ways. For the tie force T, bending is checked
together with it by straight-line interaction, which is on the safe side:
- pulled: T / (0.87 fy As) + M / MuR <= 1, all bars sharing T;
- pushed: T / Pu,max + (M + Ma) / MuR <= 1, with the extra moments of a slender
  column (IS 456 Cl. 39.7.1) both ways.

Units: m for lengths along the plan, mm for sections, kN, kN.m.
"""

from __future__ import annotations

import math
from typing import Any

from code_limits import _check
from cuts import cut, weigh
from database import get_development_length, get_tau_c_max, get_xu_max_ratio, interpolate_tau_c

COVER = 50  # mm, in contact with soil, IS 456 Cl. 26.4.2.2
ROOM = 50  # mm, stirrups at the ends: a quarter of the depth is asked there, and 20 mm stones still pass between them
LEAST = 0.05  # of the larger column load, whatever the earthquake
SOFT = ("softClay", "blackCotton", "fill", "looseSand")
BARS = [(n, dia) for dia in (12, 16, 20, 25) for n in range(2, 8)]
LINKS = [(legs, dia) for legs in (2, 4) for dia in (8, 10)]
NAMES = {"plinth": "Plinth beam", "tie": "Foundation tie beam", "strap": "Strap beam"}


def suggest(zone: str, soil_kind: str | None, wall: bool, piles: bool = False) -> tuple[str | None, str]:
    """The kind of beam that two neighbouring columns need in the ground, and why. None: no need."""
    must = ties_needed(zone, soil_kind)
    if wall:
        return "plinth", "It carries the ground floor wall." + (f" It also ties the footings together, which zone {zone} asks for." if must else " It also holds the pile caps in place." if piles else "")
    if must:
        return "tie", f"No wall stands here, but in earthquake zone {zone} footings must be tied together (IS 1893 Cl. 7.12.1)."
    if piles:
        return "tie", "Pile caps are held in place by beams both ways."
    if soil_kind in SOFT:
        return "tie", "This soil can sink unevenly. The beam keeps the two footings together."
    return None, f"No wall stands here, and zone {zone} does not ask for a tie."


def ties_needed(zone: str, soil_kind: str | None) -> bool:
    """IS 1893 Cl. 7.12.1: in zones IV and V except on rock, and on soft soil in every zone."""
    return zone in ("IV", "V") and soil_kind != "rock" or soil_kind in SOFT


def tie_force(share: float, load: float) -> float:
    """kN before load factors. share: of the building's weight that pushes sideways (Ah). load: the larger column load."""
    return max(share / 4, LEAST) * load


def _strength(area: float, b: float, d: float, fck: float, fy: float) -> float:
    """MuR in kN.m of a rectangular section, IS 456 Annex G-1.1, without counting on the bars that are pressed."""
    x = min(0.87 * fy * area / (0.36 * fck * b * d), get_xu_max_ratio(fy))
    return 0.36 * x * (1 - 0.42 * x) * b * d * d * fck / 1e6


def design(i: dict[str, Any]) -> dict[str, Any]:
    """
    i: kind, b, D, span and clear (m), column (mm, side of the narrower column that
    the beam ends on), slim (mm, the thinner side of these columns, if it is another),
    ends (how many ends have no beam going on behind the column), sag and hog
    (kN.m) and shear (kN) with load factors, hang (kN, shear of the weights alone
    with factor 1.2), axial (kN with load factor), fck, fy, ductile.
    """
    first = None
    choices = _choices(i)
    if i["ductile"]:  # a column must be 20 beam bars across (IS 13920 Cl. 7.1): thinner bars first
        choices.sort(key=lambda x: 20 * x[1] > i.get("slim", i["column"]))
    # Look at bars that are too weak in bending only if none passes, to show the nearest.
    for n, dia in _strong_enough(i, choices) or choices:
        for legs, link in LINKS:
            r = _try(i, n, dia, legs, link)
            if r["verdict"] == "SAFE":
                return r
            if first is None or len(r["bad"]) < len(first["bad"]):
                first = r
    return first or _try(i, 2, 12, 2, 8)


def _choices(i: dict[str, Any]) -> list[tuple[int, int]]:
    """Bars that fit the width, the least steel first."""
    inner = i["b"] - 2 * COVER - 2 * 8
    return [(n, dia) for n, dia in sorted(BARS, key=lambda x: (x[0] * x[1] ** 2, x[1])) if n * dia + (n - 1) * max(dia, 25) <= inner]


def _strong_enough(i: dict[str, Any], choices: list[tuple[int, int]]) -> list[tuple[int, int]]:
    m = max(i["sag"], i["hog"])
    return [(n, dia) for n, dia in choices if _strength(n * math.pi / 4 * dia ** 2, i["b"], i["D"] - COVER - 8 - dia / 2, i["fck"], i["fy"]) >= m]


def hopeless(i: dict[str, Any]) -> bool:
    """No bars or stirrups can make this size pass, found without a full design."""
    return i["shear"] * 1000 > get_tau_c_max(i["fck"]) * i["b"] * (i["D"] - COVER - 8 - 6) or not _strong_enough(i, _choices(i))


def _try(i: dict[str, Any], n: int, dia: int, legs: int, link: int) -> dict[str, Any]:
    b, D, fck, fy = i["b"], i["D"], i["fck"], i["fy"]
    d = D - COVER - link - dia / 2
    aside = b - COVER - link - dia / 2
    each = n * math.pi / 4 * dia ** 2
    strong = _strength(each, b, d, fck, fy)
    side = _strength(2 * math.pi / 4 * dia ** 2, D, aside, fck, fy)  # one corner bar at the top and one at the bottom
    m, t = max(i["sag"], i["hog"]), i["axial"]
    c: dict[str, Any] = {}

    if t:
        pull = t * 1000 / (0.87 * fy * 2 * each) + m / strong
        c["pull"] = _check("Pulled and bent together, all bars sharing the pull (IS 456 Cl. 38)", "Pull with bending", 1.0, pull, pull <= 1, "of its strength", "\u2264",
                           f"Tie force {t:.0f} kN with load factor (IS 1893 Cl. 7.12.1).", "Use more steel or a deeper beam.")
        most = 0.4 * fck * (b * D - 2 * each) + 0.67 * fy * 2 * each
        long = i["clear"] * 1000
        extra = [t * size / 2e6 * (long / size) ** 2 if long / size > 12 else 0.0 for size in (D, b)]
        push = t * 1000 / most + (m + extra[0]) / strong + extra[1] / side
        c["push"] = _check("Pushed and bent together (IS 456 Cl. 39.3 and 39.7.1)", "Push with bending", 1.0, push, push <= 1, "of its strength", "\u2264", None, "Use a larger beam.")
    else:
        c["bending"] = _check("Bending strength, top and bottom (Annex G-1.1)", "Bending", m, strong, strong >= m, "kN\u00b7m", "\u2265", None, "Use more steel or a deeper beam.")

    least = 0.85 / fy * b * d
    if i["ductile"]:
        least = max(least, 0.24 * math.sqrt(fck) / fy * b * d)
    c["least"] = _check(f"Least steel at each face ({'IS 13920 Cl. 6.2.1' if i['ductile'] else 'IS 456 Cl. 26.5.1.1'})", "Least steel", least, each, each >= least, "mm\u00b2", "\u2265", None, "Use more steel.")
    ratio = 0.025 if i["ductile"] else 0.04
    c["most"] = _check(f"Most steel at each face, {100 * ratio:g}% (Cl. 26.5.1.1)", "Most steel", ratio * b * D, each, each <= ratio * b * D, "mm\u00b2", "\u2264", None, "Use a larger beam.")

    # Shear. The beam bent to its strength at both ends, in an earthquake, may be the larger.
    v = i["shear"]
    if i["ductile"]:
        v = max(v, i["hang"] + 1.4 * 2 * strong / max(i["clear"], 0.5))
    tau = v * 1000 / (b * d)
    top = get_tau_c_max(fck)
    c["shearMax"] = _check("Shear stress \u2264 \u03c4c,max (Table 20)", "Shear", top, tau, tau <= top, "N/mm\u00b2", "\u2264", None, "Use a larger beam.")
    # Pulled concrete is cracked, and so is a hinge in an earthquake: then the stirrups take it all.
    concrete = 0.0 if t or i["ductile"] else interpolate_tau_c(fck, 100 * each / (b * d)) * b * d / 1000
    area = legs * math.pi / 4 * link ** 2
    grade = min(fy, 415)
    raw = min(0.87 * grade * area / (0.4 * b), 0.75 * d, 300)
    if v > concrete:
        raw = min(raw, 0.87 * grade * area * d / ((v - concrete) * 1000))
    wide = _step(raw)
    close = _step(min(raw, d / 4, 6 * dia, 100)) if i["ductile"] else wide
    if i["ductile"]:
        wide = _step(min(raw, d / 2))
    c["links"] = _check("Room between stirrups to place the concrete", "Stirrup spacing", ROOM, close, close >= ROOM, "mm", "\u2265", None, "Use a larger beam or thicker stirrups.", fail="DETAILING REQUIRED")

    # Sagging, continuous over the columns.
    pt = 100 * each / (b * d)
    fs = 0.58 * fy * min(1.0, m / strong)
    den = 0.225 + 0.00322 * fs + 0.625 * math.log10(pt)
    allowed = 26 * (min(2.0, 1 / den) if den > 0 else 2.0)
    c["deflection"] = _check("Deflection, span / effective depth (Cl. 23.2.1)", "Deflection", allowed, i["span"] * 1000 / d, i["span"] * 1000 / d <= allowed, "L/d", "\u2264", None, "Use a deeper beam.")

    # Where the beam ends, its bars turn into the column and run on until they grip.
    ld = get_development_length(fck, fy, dia)
    flat = max(i["column"] - 40 - 10, 0)
    leg = max(_up(ld - flat - 8 * dia, 10), 12 * dia)
    c["anchorage"] = _check("Bars straight into an end column before they bend (Cl. 26.2.2)", "Anchorage", 8 * dia, flat, flat >= 8 * dia, "mm", "\u2265",
                            f"The full grip is {ld:.0f} mm: {flat:.0f} mm straight, the bend, and a {leg:.0f} mm leg.", "Use thinner bars or a wider column.", fail="DETAILING REQUIRED")
    if i["ductile"]:
        shape = b / D
        c["shape"] = _check("Width at least 0.3 of the depth and 200 mm (IS 13920 Cl. 6.1)", "Shape", 0.3, shape, shape >= 0.3 and b >= 200, "b/D", "\u2265", None, "Use a wider beam.", fail="DETAILING REQUIRED")

    bad = [x for x in c.values() if x["status"] != "SAFE"]
    verdict = "UNSAFE" if any(x["status"] == "UNSAFE" for x in bad) else "DETAILING REQUIRED" if bad else "SAFE"
    reason = "All checks satisfied." if not bad else f"The beam does not pass: {', '.join(x['shortName'].lower() for x in bad)}."
    stirrups = f"{legs}-legged {link} mm @ {wide} mm c/c" + (f", and @ {close} mm over {_up(2 * d, 50):.0f} mm at both ends" if close < wide else "")
    use = max(c["pull"]["provided"], c["push"]["provided"]) if t else m / strong
    return {"verdict": verdict, "reason": reason, "checks": c, "bad": bad, "use": use, "strength": strong, "n": n, "dia": dia, "leg": leg, "bend": flat + 4 * dia + leg,
            "detail": {"over": None, "ld": _up(ld, 10), "legs": legs, "link": link, "usual": wide, "close": [_up(2 * d, 50), close] if close < wide else None, "leg": leg},
            "bars": [("Bottom bars", f"{n}-{dia} mm"), ("Top bars in the middle", f"{n}-{dia} mm"), ("Stirrups", stirrups),
                     ("At an end column", f"bend every bar into the column, with a {leg:.0f} mm leg")],
            "cuts": (bent := _cuts(i, n, dia, legs, link, wide, close, d, flat + 4 * dia + leg)), "kg": weigh(bent)}


def _cuts(i, n, dia, legs, link, wide, close, d, tail) -> list[dict[str, Any]]:
    """The bars in one span. The long ones run through the columns between spans."""
    ends = min(2 * 2 * d, i["clear"] * 1000)
    count = math.ceil(ends / close) + math.ceil((i["clear"] * 1000 - ends) / wide) + 1
    round_ = (2 * (i["b"] + i["D"] - 4 * COVER) + 20 * link + (legs - 2) * (i["D"] - 2 * COVER + 20 * link)) / 1000
    return [cut("Top and bottom bars", "Bent into the end column" if i["ends"] else "Straight", dia, 2 * n, i["span"] + i["ends"] * tail / 1000),
            cut(f"Stirrups, {legs}-legged", "Closed link, 135 deg hooks", link, count, round_, f"{i['b'] - 2 * COVER:.0f} x {i['D'] - 2 * COVER:.0f} outside")]


def _step(v: float) -> int:
    return max(int(math.floor(v / 5 + 1e-9) * 5), 5)


def _up(v: float, step: int) -> float:
    return math.ceil(v / step - 1e-9) * step
