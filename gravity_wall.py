"""
gravity_wall.py

A gravity retaining wall: plain concrete, without bars, that holds the earth by
its weight. IS 456:2000 Table 5 and IS 14458 (Part 2):1997, with the loads,
soil and safety factors of retaining_wall.py. For one metre of its length.

The section is a trapezoid from the ground behind down to the founding level:
`top` wide at the top, leaning back by `front` on the front and growing by
`back` on the earth side (mm). The app chooses all three for the lowest cost.

Method
- The earth pushes on the upright plane through the back of the wall at each
  level, and the earth between the plane and the sloping back rests on the wall.
- Cuts through the wall every eighth of its height are checked as the base is:
  the whole cut stays pressed together, so plain concrete is never stretched,
  and rubbing across the cut (0.6) holds 1.5 times the push.
- Water behind also lifts at every cut, as it does under the base.
"""

from __future__ import annotations

import math
from typing import Any

import retaining_wall as rw
from code_limits import _check
from column_design_rc import breakdown, verdict

PLAIN_UNIT = 24.0
TOPS = (300, 400, 500, 600)
STEP = 100
CUTS = 8
JOINT = 0.6  # rubbing between two lifts of concrete with a rough joint
# IS 456 Table 5 (plain concrete) and Table 21 (direct working stress, N/mm2)
PLAIN_GRADE = {"mild": 15, "moderate": 15, "severe": 20, "very severe": 20, "extreme": 25}
PRESS = {15: 4.0, 20: 5.0, 25: 6.0, 30: 8.0, 35: 9.0, 40: 10.0}
PLAIN_COST = 4500.0  # per m3 of M20 without bars, a rough figure like the others
MAX_WIDTH = 9000


def _cut(i, s, case, z: float, H: float, hw: float) -> dict[str, Any]:
    """The wall above a level z m below the ground behind, about the front edge there."""
    T, f, b = s["top"] / 1000, s["front"] / 1000 * z / H, s["back"] / 1000 * z / H
    w = f + T + b
    up = b * math.tan(math.radians(i.get("slope") or 0.0))
    wet = max(hw - (H - z), 0.0)
    soaked = (i["gamma"] + 2.0) if wet > z / 2 else i["gamma"]
    ws = [("Wall, middle", PLAIN_UNIT * T * z, f + T / 2, z / 2), ("Wall, front part", PLAIN_UNIT * f * z / 2, f * 2 / 3, z / 3),
          ("Wall, back part", PLAIN_UNIT * b * z / 2, f + T + b / 3, z / 3), ("Earth on the back", soaked * b * z / 2, w - b / 3, z * 2 / 3),
          ("Sloping earth", i["gamma"] * b * up / 2, w - b / 3, z + up / 3)]
    lift = 1 - case["kv"]
    drag = rw._drag(i, z + up, z - wet + up)
    N = lift * sum(x[1] for x in ws) + drag
    M = lift * sum(x[1] * x[2] for x in ws) + drag * w
    P, Mo = (p + q for p, q in zip(rw._push(i, case, z + up, z - wet + up), rw._strip(i, case, z)))
    if case["eq"]:
        P += case["kh"] * sum(x[1] for x in ws)
        Mo += case["kh"] * sum(x[1] * x[3] for x in ws)
    U = 0.5 * rw.WATER_UNIT * wet * w
    upM = U * 2 * w / 3
    out = []
    q = ((i.get("surcharge") or 0.0) + (i.get("strip") or 0.0 if (i.get("stripFrom") or 0.0) < b else 0.0)) * b
    for load in ((0.0, q) if q else (0.0,)):
        n = N + load - U
        x = (M + load * (w - b / 2) - upM - Mo) / n if n > 0 else -1.0
        e = w / 2 - x
        out.append({"N": n, "x": x, "e": e, "qToe": n / w * (1 + 6 * e / w), "qHeel": n / w * (1 - 6 * e / w), "load": load, "case": case["name"], "eq": case["eq"]})
    return {"case": case["name"], "eq": case["eq"], "kv": case["kv"], "w": w, "z": z, "W": N, "Ms": M, "P": P, "Mo": Mo, "uplift": U, "upliftM": upM, "passive": 0.0, "drag": drag, "over": M / (Mo + upM),
            "slide": i["mu"] * (N - U) / P, "joint": JOINT * (N - U) / P, "needOver": rw.OVERTURNING_EQ if case["eq"] else rw.OVERTURNING, "needSlide": rw.SLIDING_EQ if case["eq"] else rw.SLIDING, "soil": out,
            "parts": [{"name": a, "w": v, "x": x, "y": y} for a, v, x, y in ws if v > 0]}


def _inside(c, grade) -> bool:
    return c["joint"] >= rw.FACTOR and all(min(s["qToe"], s["qHeel"]) >= -1e-9 and max(s["qToe"], s["qHeel"]) <= PRESS[grade] * 1000 for s in c["soil"])


def _cost(i, s, H) -> float:
    area = (s["top"] + (s["front"] + s["back"]) / 2) / 1000 * H
    B = (s["top"] + s["front"] + s["back"]) / 1000
    return area * (PLAIN_COST + 100 * (i["fck"] - 20)) + 2 * H * rw.FORM_COST + B * i["depth"] * rw.DIG_COST + (rw.GRAVEL * H * rw.DRAIN_COST if i.get("drain") == "yes" else 0.0)


def _all(i, s, H, hw):
    cases = rw._cases(i)
    return [_cut(i, s, c, H, H, hw) for c in cases], [_cut(i, s, c, H * k / CUTS, H, hw) for k in range(1, CUTS) for c in cases]


def _choose(i, H, hw) -> dict[str, int] | None:
    best = None
    cases = rw._cases(i)
    high = int(min(MAX_WIDTH, 1500 * H) // STEP * STEP)

    def passes(s):
        if not all(rw._stands(i, [_cut(i, s, c, H, H, hw)]) for c in cases):
            return False
        return all(_inside(_cut(i, s, c, H * k / CUTS, H, hw), i["fck"]) for k in range(CUTS, 0, -1) for c in cases)

    for top in TOPS:
        for front in range(0, int(H * 500), 2 * STEP):
            for back in range(0, high, STEP):
                s = {"top": top, "front": front, "back": back}
                if best and _cost(i, s, H) >= best[0]:
                    break
                if passes(s):
                    best = (_cost(i, s, H), s)
                    break
    return best and best[1]


def design_gravity(inputs: dict[str, Any]) -> dict[str, Any]:
    i = {"water": 0.0, "surcharge": 0.0, **inputs}
    H, hw = i["height"] + i["depth"], rw.standing_water(i)
    s = _choose(i, H, hw)
    if s is None:  # nothing passes: show a well-proportioned one
        s = {"top": 300, "front": 200, "back": int(math.ceil(max(H * 600 - 500, 0) / STEP) * STEP)}
    rows, cuts = _all(i, s, H, hw)
    B = s["top"] + s["front"] + s["back"]
    r: dict[str, Any] = {"kind": "gravity", **s, "B": B, "rows": rows, "geometry": {"H": H, "B": B / 1000}, "ka": rw._ka(i["phi"], i.get("slope") or 0.0), "weights": rows[0]["parts"],
                         "kae": max((c["k"] for c in rw._cases(i) if c["eq"]), default=None), "earthquake": bool(i.get("zone")), "water": hw, "steel": 0.0,
                         "concrete": (s["top"] + (s["front"] + s["back"]) / 2) / 1000 * H, "dig": B / 1000 * i["depth"], "cost": _cost(i, s, H)}
    if rows[0]["drag"]:
        r["weights"].append({"name": "Pull of the sloping earth", "w": rows[0]["drag"], "x": B / 1000, "y": 0.0})
    r["blocked"] = None
    if i.get("drain") == "yes" and i.get("water"):
        full = _all(i, s, H, i["water"])[0]
        r["blocked"] = {"over": min(full, key=lambda x: x["over"] / x["needOver"])["over"], "slide": min(full, key=lambda x: x["slide"] / x["needSlide"])["slide"],
                        "falls": min(x[k] for x in full for k in ("over", "slide")) < 1.0, "stands": rw._stands(i, full)}
    c = rw.standing_checks(i, r, "Make the wall wider.")
    every = cuts + rows
    low = min(((min(x["qToe"], x["qHeel"]), q) for q in every for x in q["soil"]), key=lambda x: x[0])
    top = max(max(x["qToe"], x["qHeel"]) for q in every for x in q["soil"])
    j = min(every, key=lambda q: q["joint"])
    at = lambda q: f"Worst {H - q['z']:.1f} m above the underside, {q['case']}."  # noqa: E731
    c["bendingTension"] = _check("No stretching anywhere in the concrete", "No stretching", 0.0, low[0] / 1000, low[0] >= -1e-6, "N/mm\u00b2", "\u2265", at(low[1]), "Make the wall wider.")
    c["bendingPress"] = _check("Squeezing of the concrete (IS 456 Table 21)", "Squeezing", PRESS[i["fck"]], top / 1000, top / 1000 <= PRESS[i["fck"]], "N/mm\u00b2", "\u2264")
    c["shearJoint"] = _check("Sliding along a joint in the concrete", "Sliding at a joint", rw.FACTOR, j["joint"], j["joint"] >= rw.FACTOR, "times", "\u2265", at(j), "Make the wall wider.")
    grade = PLAIN_GRADE.get(i.get("exposure") or "", 15)
    c["concreteGrade"] = _check("Grade of plain concrete (Table 5)", "Concrete grade", grade, i["fck"], i["fck"] >= grade, "N/mm\u00b2", "\u2265", None, f"Use M{grade} or better.")
    r["checks"] = c
    r["verdictBreakdown"] = breakdown(c, [("Tipping over", "overturning"), ("Sliding", "sliding"), ("Soil", ("soil", "uplift")), ("Inside the wall", ("bending", "shear")), ("Durability", "concreteGrade")])
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], "wall")
    if r["verdict"] == "SAFE" and not r["earthquake"]:
        r["verdictReason"] = "All checks satisfied for the loads entered. Earthquake forces are not included."
    return r
