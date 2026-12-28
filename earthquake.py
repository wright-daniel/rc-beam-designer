"""
earthquake.py

Earthquake moments at the ends of a frame beam, and their combination with
the gravity loads.

Codes: IS 1893 (Part 1):2016 (the 2025 edition was withdrawn in March 2026),
IS 456:2000 Table 18.

The beam-end moment ME (unfactored) is either given, from a frame analysis,
or estimated here for a regular building:

1. Base shear by the equivalent static method, Vb = Ah W, with
   Ah = (Z/2)(I/R)(Sa/g), R = 5 for a ductile (IS 13920) frame, not less than
   Table 7. The period is the shorter of the bare-frame and the brick-infilled
   value, which gives the larger force.
2. Forces up the height in proportion to W h^2 (Cl. 7.6.3), equal floors.
3. Portal method: points of zero moment at mid-height of columns and middle
   of beams, inner columns carry twice the shear of outer ones. Then at a
   floor, ME = (V above + V below) h / (4 bays).

The estimate suits a first design of a regular building. It leaves out
twisting of the building in plan and soft storeys.

Up and down (Cl. 6.3.3 and 6.4.6): vertical(). In a whole building 30% of it acts
with every sideways push (Cl. 6.3.4), and what sticks out gets five times it.

Combinations (gravity 1.5 (DL + LL) is done in beam_loads):
    1.2 (DL + LL +/- EL),  1.5 (DL +/- EL),  0.9 DL +/- 1.5 EL
"""

from __future__ import annotations

from typing import Any

import beam_analysis

ZONE_FACTOR = {"II": 0.10, "III": 0.16, "IV": 0.24, "V": 0.36}      # Table 3
MIN_PERCENT = {"II": 0.7, "III": 1.1, "IV": 1.6, "V": 2.4}          # Table 7
SOIL = {"hard": (0.40, 1.0), "medium": (0.55, 1.36), "soft": (0.67, 1.67)}  # Cl. 6.4.2
IMPORTANCE = (1.0, 1.2, 1.5)
RESPONSE_REDUCTION = 5.0  # special moment-resisting frame, Table 9
ORDINARY = 3.0  # frame without IS 13920 detailing, allowed in zone II only, Table 9
OTHER_WAY = 0.3  # share of the other directions, IS 1893 Cl. 6.3.4.1
STICKS_OUT = 5.0  # times the up and down shake, for balconies and the like, Cl. 7.12.2.2


def vertical(zone: str, importance: float) -> float:
    """Av: the share of its weight by which a building is shaken up and down, Cl. 6.4.6. The spectrum is always at its top, 2.5."""
    return 2 / 3 * ZONE_FACTOR[zone] / 2 * 2.5 * importance / (ORDINARY if zone == "II" else RESPONSE_REDUCTION)


def direction(axis: str, other: float) -> str:
    """How a load case names the way the ground shakes."""
    return f"{axis} + 30% {'y' if axis == 'x' else 'x'}" if other else axis


def way_of(case: str) -> str:
    """Which way the ground mainly shakes in a load case, from its name: "x", "y", or "steady" without an earthquake."""
    if "EL" not in case:
        return "steady"
    return "x" if case.endswith("mainly across the plan") or ", x" in case else "y"


OTHER = {"x": "y", "y": "x"}


def turned(case: str) -> str:
    """The name of a load case with x and y in each other's place."""
    name, comma, way = case.partition(", ")
    return name + comma + way.translate(str.maketrans("xy", "yx"))


def by_way(cases, need) -> dict[str, dict]:
    """The largest need(case) without an earthquake and for each way of it: {way: {need, case}}. cases have a name."""
    out: dict[str, dict] = {}
    for c in cases:
        way, n = way_of(c["name"]), need(c)
        if way not in out or n > out[way]["need"]:
            out[way] = {"need": n, "case": c["name"]}
    return out


def ask(name: str, unit: str, of: str, can: float, ways: dict[str, dict]) -> dict:
    """What a foundation is asked for, by_way(), next to what it can take. For impact.py."""
    return {"name": name, "unit": unit, "of": of, "can": can, "ways": ways}


PRESSURE = ("Pressure on the soil", "kN/m\u00b2", "what the soil may carry")


def at_once(eq: dict, axis: str, other: float) -> dict[str, float]:
    """The two moments of an earthquake mainly along `axis`. A frame analysis gives the second one as mxWith or myWith, because
    a building that also twists can bend a column the other way by more than 30% of that way's own moment."""
    m = {}
    for a in "xy":
        given = eq.get(f"m{a}With")
        m[a] = (eq.get("m" + a) or 0.0) if a == axis else given if given is not None and other else other * (eq.get("m" + a) or 0.0)
    return m


COMBINATIONS = [("1.2 (DL + LL ± EL)", 1.2, 1.2, 1.2), ("1.5 (DL ± EL)", 1.5, 0.0, 1.5), ("0.9 DL ± 1.5 EL", 0.9, 0.0, 1.5)]


def spectrum(period: float, soil: str) -> float:
    corner, k = SOIL[soil]
    return 2.5 if period <= corner else k / min(period, 4.0)


def estimate(eq: dict[str, Any], span: float) -> dict[str, Any]:
    """ME at the ends of a beam at the worst floor of a regular frame."""
    zone, soil, imp = eq["zone"], eq["soil"], eq["importance"]
    n, h, bays = int(eq["storeys"]), eq["storeyHeight"], int(eq["bays"])
    height = n * h
    base = bays * span
    t_bare = 0.075 * height ** 0.75
    t_infill = 0.09 * height / base ** 0.5
    period = min(t_bare, t_infill)
    sa = spectrum(period, soil)
    ah = ZONE_FACTOR[zone] / 2 * imp / RESPONSE_REDUCTION * sa
    ah_min = MIN_PERCENT[zone] / 100
    floor = eq["floorWeight"] * eq["frameSpacing"] * base
    weight = floor * n
    vb = max(ah, ah_min) * weight
    squares = [(j * h) ** 2 for j in range(1, n + 1)]
    forces = [vb * s / sum(squares) for s in squares]
    shears = [sum(forces[j:]) for j in range(n)] + [0.0]  # storey 1 upwards, 0 above the roof
    level = max(range(n), key=lambda j: shears[j] + shears[j + 1])
    below, above = shears[level], shears[level + 1]
    return {"source": "estimate", "zone": zone, "Z": ZONE_FACTOR[zone], "soil": soil, "I": imp, "R": RESPONSE_REDUCTION,
            "height": height, "base": base, "tBare": t_bare, "tInfill": t_infill, "period": period, "sa": sa,
            "ah": ah, "ahMin": ah_min, "ahUsed": max(ah, ah_min), "floorWeight": floor, "weight": weight, "vb": vb,
            "below": below, "above": above, "level": level + 1, "storeyHeight": h, "bays": bays, "storeys": n,
            "me": (below + above) * h / (4 * bays)}


def end_moment(eq: dict[str, Any], span: float) -> dict[str, Any]:
    if eq["mode"] == "given":
        return {"source": "given", "me": eq["moment"]}
    return estimate(eq, span)


def _points(points, mirror, L, fd, fl):
    return [(fd * (p.get("dead") or 0.0) + fl * (p.get("live") or 0.0), L - p["at"] if mirror else p["at"]) for p in points]


def combine(out: dict[str, Any], eq: dict[str, Any], hog_dead: float, hog_live: float, v_dead: float, v_live: float,
            points: list[dict[str, Any]], hanger: float) -> None:
    """Raise the factored gravity forces in `out` (continuous beam) to cover
    the earthquake combinations. hog_* and v_* are unfactored support
    moments and shears of the dead and live load.

    Gravity hogging relieves the sagging side, so there only the dead load
    is counted, and none at the outer support of an end span."""
    L, gk, qk, me = out["span"], out["gk"], out["qk"], eq["me"]
    interior = out.get("spanPosition") == "interior"
    sag = hog = shear = reach = 0.0
    rows = []
    for name, fd, fl, fe in COMBINATIONS:
        w, m_e = fd * gk + fl * qk, fe * me
        c_sag = 0.0
        # x = 0 at an inner support; the far support is inner only for an interior span.
        near, far = fd * hog_dead, fd * hog_dead if interior else 0.0
        for mirror in (False, True) if points else (False,):
            pts = _points(points, mirror, L, fd, fl)
            for sign in (1, -1):
                ml, mr = -near + sign * m_e, -far - sign * m_e
                c_sag = max(c_sag, beam_analysis.peak_sagging(w, pts, L, ml, mr)[0])
                v0 = beam_analysis.shear_left(w, pts, L) + (mr - ml) / L
                for k in range(201):
                    x = L * k / 200
                    if beam_analysis.moment_at(x, v0, ml, w, pts) < -hanger:
                        reach = max(reach, min(x, L - x))
        c_hog = fd * hog_dead + fl * hog_live + m_e
        c_v = fd * v_dead + fl * v_live + 2 * m_e / L
        rows.append({"name": name, "sagging": c_sag, "hogging": c_hog, "shear": c_v})
        sag, hog, shear = max(sag, c_sag), max(hog, c_hog), max(shear, c_v)
    gravity = {"muSagging": out["muSagging"], "muHogging": out["muHogging"], "vu": out["vu"]}
    out["earthquake"] = {**eq, "gravity": gravity, "combinations": rows}
    out.update(muSagging=max(sag, gravity["muSagging"]), muHogging=max(hog, gravity["muHogging"]), vu=max(shear, gravity["vu"]))
    out["hogReach"] = max(out.get("hogReach") or 0.0, min(reach + L / 200, L / 2))
