"""
ground_view.py

What the boreholes say about the ground, in plain words: values worked out from
the ones typed, the soil class for earthquakes, sand that can turn liquid, and
which kinds of foundation are worth looking at, with the reason for each.

It never chooses. The kinds are compared by designing the whole building with
each of them.

- Corrected N (IS 2131:1981): for sand, gravel and silt, times
  0.77 log10(2000 / pressure of the soil above in kN/m2), at most 2; fine sand
  or silt under water above 15 counts half of what is over 15. It needs the
  unit weight of every layer above and the depth of the water; without them it
  is left out, not guessed.
- Soil class (IS 1893 Part 1:2016 Cl. 6.4.2.1 and Table 4): the average of the
  corrected N over the upper 30 m: over 30 hard, 10 to 30 medium, under 10
  soft. Rock counts as 50. The borehole must reach 30 m or rock.
- How far to bore (IS 1892:2021 Cl. 5.6.2 and 5.6.3): one borehole in the middle
  for one or two floors, at least two and none further apart than 50 m for more,
  three for over 50 m of height. Down to two widths of the largest footing below
  it, one width of a raft (6 m at least), 5 m or five diameters under a pile.
- Liquid sand (IS 1893 Table 1 note 4): under water, the corrected N should be
  at least 15 down to 5 m and 25 from 10 m in zones III to V; 10 and 20 in II.
"""

from __future__ import annotations

import math
from typing import Any

import borehole

UPPER = 30.0
ROCK_N = 50
NAMES = {"hard": "hard", "medium": "medium", "soft": "soft"}
FIRM = 30  # N from which sand is dense


def corrected(known: list[dict[str, Any]], water: float | None) -> list[float | None]:
    """The corrected N in the middle of every layer, or None where it is not known."""
    out, above, sure = [], 0.0, True
    for r in known:
        high, sure = r["bottom"] - r["top"], sure and r["unit"] is not None
        if r["kind"] == "rock" or r["n"] is None:
            out.append(None)
        elif r["kind"] in borehole.CLAY or r["kind"] == "fill":
            out.append(float(r["n"]) if r["kind"] != "fill" else None)
        elif not sure or water is None:
            out.append(None)
        else:
            mid = r["top"] + high / 2
            press = above + r["unit"] * high / 2 - 9.81 * max(mid - water, 0.0)
            n = r["n"] * min(0.77 * math.log10(2000 / max(press, 1.0)), 2.0)
            out.append(round(15 + (n - 15) / 2 if r["kind"] == "silt" and mid > water and n > 15 else n, 1))
        above += (r["unit"] or 0.0) * high
    return out


def _class(known, water) -> tuple[float | None, str]:
    """The average corrected N of the upper 30 m, or why it is not known."""
    if known[-1]["kind"] != "rock" and known[-1]["bottom"] < UPPER - 1e-9:
        return None, f"it stops at {known[-1]['bottom']:g} m, and the average over {UPPER:g} m is needed"
    total = 0.0
    for k, (r, n) in enumerate(zip(known, corrected(known, water)), 1):
        bottom = UPPER if r is known[-1] and r["kind"] == "rock" else min(r["bottom"], UPPER)
        if bottom <= r["top"]:
            break
        if r["kind"] != "rock" and n is None:
            return None, f"layer {k} needs its N-value" + ("" if r["kind"] in borehole.CLAY else ", its unit weight and those above it, and the depth of the ground water")
        total += (ROCK_N if r["kind"] == "rock" else n) * (bottom - r["top"])
    return total / UPPER, ""


def site(b: dict[str, Any]) -> dict[str, Any]:
    """The soil class for earthquakes from the boreholes: the softest of them. soil is None where one of them does not say enough."""
    bores, water = borehole.every(b), borehole.highest(b)
    if not bores:
        return {"soil": None, "n": None, "why": ""}
    found = [(*_class(o["rows"], water), o["name"]) for o in bores]
    if bad := next((f for f in found if f[0] is None), None):
        return {"soil": None, "n": None, "why": f"The soil class for earthquakes cannot be worked out from {bad[2]}: {bad[1]}. The one chosen under Ground and weather is used."}
    n = min(f[0] for f in found)
    soil = "hard" if n > 30 else "medium" if n >= 10 else "soft"
    return {"soil": soil, "n": round(n, 1), "why": f"The boreholes give an average corrected N of {n:.1f} over the upper 30 m, which is {NAMES[soil]} soil (IS 1893 Table 4)."
            + (" It is used for the earthquake." if b["soil"] == "auto" else "")}


def liquid(b: dict[str, Any]) -> list[str]:
    """Warnings about sand under water that is too loose for an earthquake."""
    water, out = borehole.highest(b), []
    if water is None:
        return out
    low, high = (10, 20) if b["zone"] == "II" else (15, 25)
    for o in borehole.every(b):
        for k, (r, n) in enumerate(zip(o["rows"], corrected(o["rows"], water)), 1):
            if r["kind"] not in ("silt", "looseSand", "sand") or r["bottom"] <= water or r["top"] >= 20:
                continue
            mid = (max(r["top"], water) + min(r["bottom"], 20)) / 2
            need = low + (high - low) * min(max((mid - 5) / 5, 0.0), 1.0)
            count = n if n is not None else r["n"]
            if count is not None and count < need:
                out.append(f"{o['name']}, layer {k} ({borehole.KINDS[r['kind']].lower()}) is under water with {'a corrected ' if n is not None else 'an '}N of {count:g}, and IS 1893 wants about {need:.0f} there. "
                           "It could turn liquid in an earthquake. A soil engineer must check that before anything is built.")
    return out


def _firm(known, deep: float) -> dict[str, Any] | None:
    """The first dense or hard layer below a depth."""
    return next((r for r in known if r["bottom"] > deep and (r["kind"] == "rock" or (r["n"] or 0) >= FIRM or (r["cu"] or 0) >= 100)), None)


def _probe(b, r, bores, feet) -> list[str]:
    """How many boreholes this building asks for and how deep, beside what there is."""
    if not feet:
        return []
    across, down, storeys = sum(b["xs"]), sum(b["ys"]), b["floors"]
    along = lambda side: math.ceil(side / 50) + 1 if side > 50 else 1  # noqa: E731
    count = 3 if sum({int(s): h for s, h in b.get("heights") or []}.get(s, b["storeyHeight"]) for s in range(1, int(storeys) + 1)) > 50 else 1 if storeys <= 2 else max(2, along(across) * along(down))
    deep = r["footDepth"]
    if "n" in feet[0]:
        reach, under = max(deep + f["length"] + max(5.0, 5 * f["dia"]) for f in feet), "piles like these"
    elif feet[0]["slab"]:
        reach, under = deep + max(6.0, min(feet[0]["size"])), "one slab"
    else:
        reach, under = deep + 2 * max(min(f["size"]) for f in feet), "footings like these"
    asks = f"at least {count} borehole{'s' if count > 1 else ''}, about {math.ceil(reach)} m deep for {under} (IS 1892:2021)"
    if not bores:
        return [f"When you order a soil test, ask for {asks}."]
    out = []
    if len(bores) < count:
        out.append(f"You gave {len(bores)} borehole{'s' if len(bores) > 1 else ''}. This building asks for {asks}.")
    short = [o for o in bores if o["rows"][-1]["kind"] != "rock" and o["rows"][-1]["bottom"] < reach - 0.05]
    if short:
        out.append(f"{' and '.join(o['name'] for o in short[:3])} {'stops' if len(short) == 1 else 'stop'} at {min(o['rows'][-1]['bottom'] for o in short):g} m. For {under} IS 1892:2021 asks for about {reach:.0f} m, or down to rock.")
    return out


def _differ(bores, deep) -> list[str]:
    if len(bores) < 2:
        return []
    out, here = [], [borehole.at(o["rows"], deep) for o in bores]
    kinds = {h["kind"] if h else None for h in here}
    if len(kinds) > 1:
        out.append("The soil under the footings is not the same everywhere: " + ", ".join(f"{borehole.KINDS[h['kind']].lower() if h else 'not reached'} in {o['name']}" for h, o in zip(here, bores)) + ".")
    tops = [(r["top"], o["name"]) for o in bores if (r := _firm(o["rows"], 0.0))]
    if tops and max(tops)[0] - min(tops)[0] > 2:
        out.append(f"Firm soil starts at {min(tops)[0]:g} m in {min(tops)[1]} and at {max(tops)[0]:g} m in {max(tops)[1]}.")
    if len(tops) < len(bores) and tops:
        out.append("Some boreholes did not reach firm soil: " + ", ".join(o["name"] for o in bores if not _firm(o["rows"], 0.0)) + ".")
    return out


def cover(b: dict[str, Any], r: dict[str, Any]) -> float:
    """Share of the ground under the building that footings need."""
    gone = [list(o)[:3] for o in b.get("off") or []]
    ground = sum(b["xs"][i] * b["ys"][j] for i in range(len(b["xs"])) for j in range(len(b["ys"])) if [i, j, 1] not in gone)
    return (r["total"]["dead"] + r["total"]["live"]) / r["ground"]["sbc"] / ground


def _options(b, r, bores, differ) -> list[dict[str, Any]]:
    """Kinds of foundation, whether each is worth looking at, and why."""
    deep, sbc = r["footDepth"], r["ground"]["sbc"]
    part = cover(b, r)
    here = [h for o in bores if (h := borehole.at(o["rows"], deep))]
    fill = any(h["kind"] == "fill" for h in here) or (not bores and b.get("soilKind") == "fill")
    rock = all(h["kind"] == "rock" for h in here) if here else b.get("soilKind") == "rock"
    weak = [t for o in bores for t in borehole.warnings(o["rows"], deep) if t.startswith("Weaker")]
    firm = [f for o in bores if (f := _firm(o["rows"], deep))]
    deeper = len(firm) == len(bores) and bool(bores) and all(f["top"] > deep + 1 for f in firm)
    walls = any(one.get("core") for one in r["lifts"])
    sinks, doubt = r.get("settle", {}).get("state") == "over", bool(r.get("settle", {}).get("doubt"))
    share = f"At {sbc:g} kN/m² the footings need about {100 * part:.0f}% of the ground under the building"
    out = []
    if walls:
        out.append(("single", False, "The concrete lift walls need one slab to stand on."))
        out.append(("shared", False, "The concrete lift walls need one slab to stand on."))
    elif fill:
        out.append(("single", False, f"There is filled ground at {deep:g} m. Footings must stand on natural soil."))
        out.append(("shared", False, f"There is filled ground at {deep:g} m."))
    else:
        out.append(("single", part < 0.8, share + (", so there is room for separate ones." if part < 0.5 else ", so some may touch." if part < 0.8 else ", so they would touch.") + (" " + weak[0] if weak else "")))
        out.append(("shared", 0.5 <= part < 0.9, "Joining the footings that touch can help." if 0.5 <= part < 0.9 else "Only needed where two columns stand so close that their footings touch." if part < 0.5 else "Too much of the ground is needed; one slab is simpler."))
    raft = [t for t, on in (("the lift walls need it", walls), ("the footings need more than half of the ground", part > 0.5), ("weaker soil lies under the footings, and a slab spreads the load", bool(weak)),
                            ("the boreholes differ, and a slab evens out the sinking", bool(differ)), ("the footings chosen now sink too much", sinks)) if on]
    out.append(("raft", bool(raft) and not (fill and not walls), f"Look at it because {'; '.join(raft)}." if raft and not (fill and not walls) else "Filled ground cannot carry a slab either." if fill else "Nothing here asks for one slab: it usually costs more."))
    if rock:
        out.append(("pile", False, "Rock carries footings well."))
    else:
        top = max((f["top"] for f in firm), default=0)
        need = [t for t, on in (("there is filled ground under the footings", fill), ("the footings need most of the ground", part > 0.8), ("the footings chosen now sink too much", sinks), ("clay under the foundation could sink too much over the years", doubt and not sinks), ("weaker soil lies under the footings", bool(weak))) if on]
        why = f"Look at them because {'; '.join(need)}." if need else "Shallow foundations look possible here, and piles usually cost more."
        why += f" Firm soil starts at about {top:g} m." if deeper else " The boreholes found no firm soil deeper down, so the piles would work mostly by friction." if bores and need and not firm else " No borehole shows what lies deeper." if not bores and need else ""
        out.append(("pile", bool(need), why))
    return [{"kind": k, "look": look, "why": why} for k, look, why in out]


def view(b: dict[str, Any], r: dict[str, Any], feet: list[dict[str, Any]] = ()) -> dict[str, Any]:
    """feet: the footings as designed, from settle.py."""
    bores, water, deep = borehole.every(b), borehole.highest(b), r["footDepth"]
    differ = _differ(bores, deep)
    lines = []
    if not bores:
        lines.append(("The foundations are worked out from the soil strength you entered." if b.get("sbc") else "The foundations are worked out from an assumed soil strength.")
                     + " What lies in layers below, weaker soil deeper down, and how much the building sinks are not known.")
    for o in bores:
        here, firm = borehole.at(o["rows"], deep), _firm(o["rows"], deep)
        lines.append((f"{o['name']}: " if len(bores) > 1 else "") + (f"The footings stand in {borehole.KINDS[here['kind']].lower()}" if here else "The borehole does not reach the footings")
                     + (f"; firm soil starts at {firm['top']:g} m." if firm and firm is not here else "." if firm else "; no firm soil was found below."))
    if bores and water is not None:
        lines.append(f"Ground water at {water:g} m" + (", above the underside of the footings." if water < deep else "."))
    lines += _probe(b, r, bores, feet)
    derived = [{"name": o["name"], "layers": [{"n": n, "nq": round(borehole._bearing(x["phi"])[0], 1) if x["phi"] is not None else None, "ny": round(borehole._bearing(x["phi"])[1], 1) if x["phi"] is not None else None}
                                              for x, n in zip(o["rows"], corrected(o["rows"], water))]} for o in bores]
    return {"lines": lines, "differ": differ, "site": site(b), "options": _options(b, r, bores, differ), "derived": derived}
