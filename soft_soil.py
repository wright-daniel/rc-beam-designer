"""
soft_soil.py

What an earthquake does when the soil under the footings gives way a little.

The design holds the foot of every column firmly. Real soil lets a footing turn
and sink a little. The columns then hand moment from their foot to their top and
to the beams, and the building moves further. This file works that out for a
finished design, and tells which parts would then be asked for more than they
can take.

How
- Under each column the soil is a bed of springs: STIFF kN/m3 for every kN/m2 of
  safe pressure, as for the raft (raft.py). The footing sinks with stiffness
  k A and turns with k I, I about its own middle.
- Under a joined footing or a raft each column gets the part of it that is
  nearest to that column. That the parts hold each other from turning is left
  out, so the building moves a little more here than it would.
- Nobody knows this stiffness well, so it is worked out twice: with half and with
  twice of it. The feet held firmly are the third case.
- The earthquake force stays that of the code for the building as designed or
  more: a softer building gets no smaller force than the static method gives.

Not covered: feet that slide, the earth beside the footings, soil that loses its
strength (liquefaction), and piles, which are held as firmly as before.
An estimate: a soil engineer gives the real stiffness.
"""

from __future__ import annotations

from typing import Any

import frame
import impact

STIFF = frame.STIFF_SOIL
TIMES = (0.5, 2.0)
CELLS = 60  # along each side of a joined foundation

PILES = "This building stands on piles, which reach firmer soil. How far they give way needs a pile test, so it is not worked out here."
ROCK = "This building stands on rock, which gives way so little that the feet of the columns can be taken as held firmly."
UNKNOWN = "Not every footing could be designed, so there is nothing to stand the building on yet. Fix the footings first."


def why_not(b: dict[str, Any], parts: list[dict[str, Any]]) -> str | None:
    feet = [p for p in parts if p["kind"] == "footing"]
    if any(p.get("piles") for p in feet) or b.get("foot") in ("pile", "aim"):
        return PILES
    if b.get("soilKind") == "rock":
        return ROCK
    return None if feet and all(p.get("rect") and p.get("columns") for p in feet) else UNKNOWN


def _pieces(p: dict[str, Any], at: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float, float]]:
    """{column: (area m2, I for turning along x, along y in m4)} of the part of a foundation nearest to each column."""
    blocks = p.get("shape") or [p["rect"]]
    names = p["columns"]
    if len(names) == 1:
        x0, y0, x1, y1 = p["rect"]
        w, h = x1 - x0, y1 - y0
        return {names[0]: (w * h, h * w ** 3 / 12, w * h ** 3 / 12)}
    left, up = min(k[0] for k in blocks), min(k[1] for k in blocks)
    dx, dy = (max(k[2] for k in blocks) - left) / CELLS, (max(k[3] for k in blocks) - up) / CELLS
    sums = {name: [0.0] * 5 for name in names}
    for i in range(CELLS):
        x = left + (i + 0.5) * dx
        for j in range(CELLS):
            y = up + (j + 0.5) * dy
            if any(k[0] <= x <= k[2] and k[1] <= y <= k[3] for k in blocks):
                s = sums[min(names, key=lambda n: (at[n][0] - x) ** 2 + (at[n][1] - y) ** 2)]
                for n, v in enumerate((1.0, x, y, x * x, y * y)):
                    s[n] += v
    out = {}
    for name, (n, x, y, xx, yy) in sums.items():
        n = max(n, 1.0)
        out[name] = (n * dx * dy, dx * dy * (xx - x * x / n + n * dx * dx / 12), dx * dy * (yy - y * y / n + n * dy * dy / 12))
    return out


def springs(b: dict[str, Any], done: dict[str, Any]) -> list[dict[str, Any]] | None:
    """For half and twice the likely stiffness: {"times", way: {column: (kN/m, kN.m per turn of 1)}}. None if the feet stay held."""
    if why_not(b, done["parts"]):
        return None
    r = done["loads"]
    across = [sum(b["xs"][:i]) for i in range(len(b["xs"]) + 1)]
    down = [sum(b["ys"][:j]) for j in range(len(b["ys"]) + 1)]
    at = {c["id"]: (across[c["at"][0]], down[c["at"][1]]) for c in r["columns"]}
    under: dict[str, tuple[float, float, float]] = {}
    for p in done["parts"]:
        if p["kind"] == "footing":
            under.update(_pieces(p, at))
    k = STIFF * r["ground"]["sbc"]
    return [{"times": t, "x": {c: (t * k * a, t * k * ix) for c, (a, ix, _) in under.items()}, "y": {c: (t * k * a, t * k * iy) for c, (a, _, iy) in under.items()}} for t in TIMES]


def _moves(sway: dict[str, Any]) -> dict[str, Any]:
    ways = sway["directions"]
    out: dict[str, Any] = {"drift": sway["drift"], "stability": max(w["stability"] for w in ways.values()), "roof": max(w["storeys"][-1]["far"] for w in ways.values())}
    modes = {d: w.get("modes") for d, w in ways.items()}
    if all(modes.values()):
        out["period"] = {d: max(m, key=lambda one: one["share"])["period"] for d, m in modes.items()}
    return out


def look(b: dict[str, Any], done: dict[str, Any]) -> dict[str, Any]:
    """The building with feet that give way, next to feet held firmly. done: building_design.design(b)."""
    why = why_not(b, done["parts"])
    if why:
        return {"why": why}
    r = {**done["loads"], "springs": None}
    if b.get("feet") == "soil":
        soils = done["loads"]["springs"]
    else:
        soils = springs(b, done)
    cases, uses, pictures = [], [], []
    for one in (None, *soils):
        got = frame.analyse(b, r, apart=True, feet=[one] if one else None)
        ranked = impact.impact(b, done, got)
        cases.append({"times": one and one["times"], **_moves(got["sway"])})
        pictures.append({d: way["picture"] for d, way in got["sway"]["directions"].items()})
        uses.append({(p["kind"], p["id"]): p for p in ranked["parts"] if p["kind"] in ("beam", "column") or p.get("form") == "pad"})
    parts = []
    for key, p in uses[0].items():
        worst = max((u[key] for u in uses[1:]), key=lambda x: x["quake"])
        parts.append({"id": p["id"], "kind": p["kind"], "state": p["state"], "storey": worst["storey"], "governs": worst["governs"], "held": p["quake"], "soft": worst["quake"], "levels": worst.get("levels"), "over": worst["quake"] > 1.0005 and p["quake"] <= 1.0005})
    parts.sort(key=lambda p: -p["soft"])
    softest = max((1, 2), key=lambda n: cases[n]["roof"])
    colours = {f"{p['kind']} {p['id'].split('/')[0]}": {"use": p["soft"], "over": p["over"], "state": p["state"], "levels": p.pop("levels")} for p in reversed(parts)}  # the worst of a name comes last
    left = [name for name, there in (("the lift walls", any(p["kind"] == "core" for p in done["parts"])), ("joined footings and rafts", any(p["kind"] == "footing" and p.get("form") != "pad" and len(p["columns"]) > 1 for p in done["parts"]))) if there]
    return {"why": None, "designed": b.get("feet") == "soil", "limit": frame.DRIFT_LIMIT, "stiff": STIFF * r["ground"]["sbc"], "cases": cases,
            "over": [p for p in parts if p["over"]], "most": sorted(parts, key=lambda p: p["held"] - p["soft"])[:5], "count": len(parts), "left": left,
            "picture": {"held": pictures[0], "soft": pictures[softest]}, "uses": colours}
