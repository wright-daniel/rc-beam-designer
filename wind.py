"""
wind.py

The push of the wind on a building.py building, IS 875 (Part 3):2015.

- Design speed Vz = Vb k1 k2 k3 k4 (Cl. 6.3). Vb is the basic speed of the place
  (Annex A). k1 = 1 for a life of 50 years, and 1.08 or less for hospitals and
  schools (Table 1, 100 years). k2 is for the height and the ground around
  (Table 2). k3 = 1: the ground is taken as flat (Cl. 6.3.3).
  k4 is for cyclones on the coast (Cl. 6.3.4).
- Pressure pz = 0.6 Vz², and pd = Kd Ka Kc pz, at least 0.7 pz (Cl. 7.2).
  Kd = 0.9, or 1 near a cyclone coast. Ka is for the area that one column line
  holds (Table 4). Kc = 1, as the pressure inside pushes both ways.
- The whole building is pushed with pd Cf on its face (Cl. 7.4). Cf is 1.3 for
  ordinary shapes, rising to 1.6 for one six times as tall as it is wide. That
  is a little more than Fig. 4 and the walls of Table 5 give.
- Each floor takes the wind on half a storey below and above it, over the full
  width of the building there, and the roof the wind on its parapet too.
- Load factors are those of the earthquake (IS 456 Table 18), and the two never
  act together, so each part is designed for the worse of them.
- The top moves at most 1/500 of the height (IS 456 Cl. 20.5).

Not covered: gusts that shake slender buildings (over 50 m, or five times as
tall as wide, Cl. 9.1), hills, wind on single walls, windows and light roofs.

Units: m, m/s, kN.
"""

from __future__ import annotations

from typing import Any

SPEEDS = (33, 39, 44, 47, 50, 55)  # m/s
ASSUMED = 50
SITES = {"open": "Open ground or beside the sea", "few": "Fields with a few trees and houses", "town": "Town, with houses all around"}
HEIGHTS = (10, 15, 20, 30, 50)
K2 = {"open": (1.05, 1.09, 1.12, 1.15, 1.20), "few": (1.00, 1.05, 1.07, 1.12, 1.17), "town": (0.91, 0.97, 1.01, 1.06, 1.12)}
LONG_LIFE = {33: 1.05, 39: 1.06, 44: 1.07, 47: 1.07, 50: 1.08, 55: 1.08}
SWAY_LIMIT = 1 / 500
STIFFER = 0.78  # movement in daily use over that with the cracked sections of an earthquake (IS 16700: 0.7 and 0.9 for 0.35 and 0.7)
CITIES = {  # Annex A
    33: "bengaluru bangalore mysuru mysore",
    39: "ahmedabad aurangabad bhilai bhopal coimbatore gaya lakshadweep kozhikode calicut kurnool madurai mandi mangaluru mangalore nashik nasik panjim panaji pune raipur "
        "rajkot ranchi roorkee rourkela shimla srinagar thiruvananthapuram trivandrum",
    44: "hyderabad kohima mumbai nagpur surat vadodara blair",
    47: "agra ajmer almora amritsar asansol bahraich barauni bareilly bhatinda bathinda bikaner bokaro chandigarh darjeeling dehradun delhi durgapur gangtok gorakhpur imphal jabalpur jaipur "
        "jamshedpur jhansi jodhpur kanpur lucknow ludhiana moradabad nainital patiala patna tiruchirappalli trichy udaipur varanasi noida gurugram gurgaon",
    50: "bhubaneswar bhubaneshwar bhuj chennai cuttack guwahati kolkata nellore puducherry pondicherry vijayawada visakhapatnam vizag",
    55: "darbhanga"}

COAST = "bhubaneswar bhubaneshwar bhuj chennai cuttack nellore puducherry pondicherry visakhapatnam vizag vijayawada".split()  # within about 60 km of the east coast or the Gujarat coast


def between(x: float, xs: tuple, ys: tuple) -> float:
    if x <= xs[0]:
        return ys[0]
    for a, b, p, q in zip(xs, xs[1:], ys, ys[1:]):
        if x <= b:
            return p + (q - p) * (x - a) / (b - a)
    return ys[-1]


def city_speed(name: str) -> int | None:
    return next((v for v, names in CITIES.items() if name in names.split()), None)


def push(b: dict[str, Any], tall: list[float], widths: dict[str, list[tuple[float, float]]], lines: dict[str, int], important: bool, parapet: float) -> dict[str, Any]:
    """widths: for the wind along x and y, the (from, to) of the face of each storey. lines: how many column lines hold it.
    Gives for each way the force on every floor and where across the plan it acts."""
    basic = b.get("wind") or ASSUMED
    site = b.get("site") or "few"
    coast = b.get("cyclone") == "yes"
    k1 = LONG_LIFE.get(int(basic), 1.08) if important else 1.0
    k4 = (1.30 if important else 1.0) if coast else 1.0
    top = sum(tall)
    out: dict[str, Any] = {"basic": basic, "assumed": not b.get("wind"), "site": site, "coast": coast, "k1": k1, "k4": k4, "height": top + parapet, "directions": {}}
    for d, faces in widths.items():
        wide = max(z - a for a, z in faces)
        area = (top + parapet) * wide / max(lines[d] - 1, 1)
        ka = between(area, (10, 25, 100), (1.0, 0.9, 0.8))
        kd = 1.0 if coast else 0.9
        cf = between((top + parapet) / min(wide, *(max(z - a for a, z in f) for f in widths.values())), (2, 6), (1.3, 1.6))
        force, moment = [0.0] * len(tall), [0.0] * len(tall)
        rows, foot = [], 0.0
        for s, (high, (a, z)) in enumerate(zip(tall, faces)):
            head = foot + high + (parapet if s == len(tall) - 1 else 0.0)
            k2 = between(head, HEIGHTS, K2[site])
            speed = basic * k1 * k2 * k4
            p = 0.6 * speed ** 2 / 1000
            pd = max(kd * ka, 0.7) * p
            load = pd * cf * (z - a)
            rows.append({"level": s + 1, "k2": k2, "speed": speed, "pressure": pd})
            for level, part in ((s, high / 2 + (head - foot - high)), (s - 1, high / 2)):  # half to the floor above, half to the one below
                if level >= 0:
                    force[level] += load * part
                    moment[level] += load * part * (a + z) / 2
            foot += high
        out["directions"][d] = {"push": force, "at": [m / f for m, f in zip(moment, force)], "total": sum(force), "cf": cf, "ka": ka, "kd": kd, "storeys": rows}
    return out
