"""
bearing.py

The safe pressure on the soil, worked out from the layers of a borehole
(borehole.py) for a footing of a given size and depth. IS 6403:1981.

There is no one safe pressure for a soil: it depends on how wide, long and deep
the footing is. An estimate, for a soil engineer to confirm. A value from a soil
report is never replaced by it, only compared with it.

1. Strength (Cl. 5). What presses the soil out sideways at failure, over and
   above the weight of the earth dug out (net):
     sand, gravel, silt:  q (Nq - 1) sq + 0.5 B unit Ny sy W'
     clay:                5.14 cu sc
     silt that sticks, with c and phi of one test:  c Nc sc is added to the first
   Nc, Nq and Ny from Table 1. The friction angle is the one typed, or read from
   Fig. 1 with the corrected N. Loose soil gives way locally first: factors for
   atan(0.67 tan phi) and two thirds of c. Between 28 and 36 degrees, the borders of loose and dense
   in Fig. 1, the two are mixed (Table 3). Shape factors of a rectangle
   (Table 2). W' is 0.5 with water at the footing, 1 from one width below. q is
   the effective weight of the soil above. Depth factors, which help, are left
   out: the code allows them only for well compacted earth beside the footing.
   Loads are taken as upright.
2. Every layer down to twice the width counts, not only the one the footing
   stands in: the load spreads 2 down to 1 out, and the lower layer is
   checked as a footing of that larger size. The weakest decides.
3. Over a safety factor of 3.
4. Sinking (Cl. 6.1 b). The net pressure at which the upper end of the estimate in
   settle.py reaches the limit of IS 1904 Table 1, for this footing alone. What its
   neighbours add is in the sinking of the whole building.
5. The smaller of 3 and 4. The footing designs compare the whole pressure,
   with the footing and the earth on it, so the weight of the earth dug out is
   added back: "safe" is that value.

Not worked out, and said so: rock, filled ground, a layer without a strength,
sand with N under 4, a borehole that ends within one width below the footing.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import Any

import borehole
import ground_view
import settle

SAFETY = 3.0
TABLE = ((0, 1.00, 0.00), (5, 1.57, 0.45), (10, 2.47, 1.22), (15, 3.94, 2.65), (20, 6.40, 5.39), (25, 10.66, 10.88), (30, 18.40, 22.40), (35, 33.30, 48.03),
         (40, 64.20, 109.41), (45, 134.88, 271.76), (50, 319.07, 762.89))  # Table 1: phi, Nq, Ny
NC = 5.14
NC_TABLE = ((0, 5.14), (5, 6.49), (10, 8.35), (15, 10.98), (20, 14.83), (25, 20.72), (30, 30.14), (35, 46.12), (40, 75.31), (45, 138.88), (50, 266.89))  # Table 1: phi, Nc
FIG1 = ((4, 28), (10, 30), (17, 32), (23, 34), (30, 36), (38, 38), (47, 40), (57, 42), (70, 44))  # corrected N, phi. Fig. 1 starts at 10; 4 is the border of very loose
LOOSE, DENSE = 28.0, 36.0  # degrees
DEEP = 2.0  # widths below the footing that count
MOST, LEAST = 1000, 50  # kN/m2 that the app can design with
LOAD = 14.0  # kN per m2 of floor, only to guess how large the footings get


def factors(phi: float) -> tuple[float, float]:
    """Nq and N gamma, Table 1; between its lines as a curve, which gives less than a straight line."""
    (a, q, y), (b, r, z) = next((m, n) for m, n in zip(TABLE, TABLE[1:]) if phi <= n[0])
    t = (phi - a) / (b - a)
    return q * (r / q) ** t, y * (z / y) ** t if y else z * t


def _fails(q: float, half: float, phi: float, flat: float, water: float, c: float = 0.0) -> float:
    """Net pressure at failure of soil with friction. half: 0.5 B unit; flat: B / L; c: cohesion."""
    def one(angle, c):
        nq, ny = factors(angle)
        return c * borehole.curve(NC_TABLE, angle) * (1 + 0.2 * flat) + q * (nq - 1) * (1 + 0.2 * flat) + half * ny * (1 - 0.4 * flat) * water
    share = min(max((phi - LOOSE) / (DENSE - LOOSE), 0.0), 1.0)
    return share * one(phi, c) + (1 - share) * one(math.degrees(math.atan(0.67 * math.tan(math.radians(phi)))), 2 / 3 * c)


def _angle(r: dict[str, Any], fixed: float | None) -> float | None:
    if r["phi"] is not None:
        return r["phi"]
    n = fixed if fixed is not None else r["n"]
    return borehole.curve(FIG1, n) if n is not None and n >= FIG1[0][0] else None


def strength(known: list[dict[str, Any]], water: float | None, deep: float, size: tuple[float, float]) -> dict[str, Any]:
    """The net pressure at failure under a footing size m, deep m down. water None: taken at the ground, the worst.

    why: the reason it cannot be worked out. layer: the number of the one that decides.
    """
    long, wide = max(size), min(size)
    here = borehole.at(known, deep)
    if here is None:
        return {"why": f"stops at {known[-1]['bottom']:g} m, above the underside of the footings"}
    if here["kind"] == "rock":
        return {"why": "has rock under the footings. Its strength must be tested; the soil formulas do not hold for it"}
    if known[-1]["kind"] != "rock" and known[-1]["bottom"] < deep + wide - 1e-9:
        return {"why": f"stops at {known[-1]['bottom']:g} m, less than one footing width below the footings"}
    wet, best, notes = water if water is not None else 0.0, None, []
    for k, (r, fixed) in enumerate(zip(known, ground_view.corrected(known, water)), 1):
        if r["bottom"] <= deep + 1e-9 or r["top"] >= deep + DEEP * wide - 1e-9:
            continue
        if r["kind"] == "rock":
            break
        name = f"layer {k} ({borehole.KINDS[r['kind']].lower()})"
        if r["kind"] == "fill":
            return {"why": f"has filled ground under the footings, {name}"}
        z = max(r["top"], deep)
        more = z - deep
        w, h = wide + more, long + more
        spread = w * h / (wide * long)
        if r["kind"] in borehole.CLAY:
            if r["cu"] is None:
                return {"why": f"gives no shear strength for {name}"}
            q = NC * r["cu"] * (1 + 0.2 * w / h)
        else:
            sticks = r["kind"] == "silt" and r["cu"] is not None
            phi = (r["phi"] or 0.0) if sticks else _angle(r, fixed)
            if phi is None:
                return {"why": f"gives an N-value under {FIG1[0][0]} for {name}, too loose for the formulas" if r["n"] is not None else f"gives no N-value or friction angle for {name}"}
            if r["phi"] is None and fixed is None:
                notes.append(f"{name}: N is used as typed. Correcting it needs the unit weights and the water depth.")
            above = borehole._pressure(known, wet, z, 1000)
            q = _fails(above, 0.5 * w * (r["unit"] or borehole.USUAL), phi, w / h, 0.5 + 0.5 * min(max((wet - z) / w, 0.0), 1.0), r["cu"] if sticks else 0.0)
        if r["unit"] is None:
            notes.append(f"{name}: no unit weight, so {borehole.USUAL:g} kN/m³ is taken.")
        if best is None or q * spread < best[0]:
            best = (q * spread, k, r["kind"])
    return {"why": None, "net": best[0], "layer": best[1], "kind": best[2], "notes": notes}


def _over(known, deep: float) -> float:
    """Weight of the earth dug out, with the water in it, kN/m2."""
    return sum((r["unit"] or borehole.USUAL) * max(min(r["bottom"], deep) - r["top"], 0.0) for r in known)


def dug_out(b: dict[str, Any]) -> float:
    """Weight of the earth over the underside of the footings, kN/m2: the least of the boreholes, or usual soil."""
    deep = b.get("footDepth") or 1.5
    return min((_over(o["rows"], deep) for o in borehole.every(b) if o["rows"][-1]["bottom"] >= deep), default=borehole.USUAL * deep)


def one(known, water, deep, size, raft: bool = False) -> dict[str, Any]:
    """Everything about one footing over one borehole, kN/m2."""
    got = strength(known, water, deep, size)
    if got["why"]:
        return got
    unit = 100.0  # kN/m2, to see how much it sinks; the sinking grows in step with it
    s = settle.squeeze(known, deep, size, unit * size[0] * size[1], water=water)
    limit = (125 if s["plastic"] else 75) if raft else 75 if s["plastic"] else 50
    by_strength, by_sinking = got["net"] / SAFETY, unit * limit / s["high"] if s["high"] > 0 else math.inf
    net = min(by_strength, by_sinking)
    return {**got, "strength": by_strength, "sinking": by_sinking, "limit": limit, "by": "strength" if by_strength <= by_sinking else "sinking",
            "allowed": net, "earth": _over(known, deep), "safe": net + _over(known, deep), "open": bool(s["missing"])}


def worst(bores, water, deep, size, raft: bool = False) -> dict[str, Any]:
    """The borehole in which this footing is allowed least. One that cannot be worked out stops the answer."""
    found = []
    for o in bores:
        got = one(o["rows"], water, deep, size, raft)
        if got["why"]:
            return {"why": f"{o['name']} {got['why']}."}
        found.append({**got, "bore": o["name"]})
    return min(found, key=lambda g: g["safe"])


@lru_cache(maxsize=256)
def _value(text: str) -> str:
    b = json.loads(text)
    bores, water, deep = borehole.every(b), borehole.highest(b), b["footDepth"]
    if b["foot"] == "raft":
        got = worst(bores, water, deep, (sum(b["xs"]), sum(b["ys"])), True)
        return json.dumps(got if got["why"] else {**got, "wide": None})
    reach = [max((a + c) / 2 for a, c in zip([0, *g], [*g, 0])) for g in (b["xs"], b["ys"])]
    load = LOAD * reach[0] * reach[1] * (b["floors"] + 1)
    low, wide = None, 1.0
    while wide <= 6.0 + 1e-9:
        got = worst(bores, water, deep, (wide, wide))
        if got["why"]:
            # A borehole that ends too early for wide footings still speaks for narrow ones, but not for these.
            return json.dumps(got)
        if low is None or got["safe"] < low["safe"]:
            low = {**got, "wide": wide}
        if low["allowed"] * wide * wide >= 1.25 * load:
            break
        wide += 0.25
    return json.dumps(low)


def value(b: dict[str, Any]) -> dict[str, Any] | None:
    """One pressure to design all footings with: the smallest for every width from 1 m to the largest that this building is likely to need.

    None: no layers. why: it cannot be worked out.
    """
    if not borehole.every(b) or not b.get("xs") or not b.get("ys"):
        return None
    keys = ("layers", "bores", "water", "xs", "ys", "floors")
    got = json.loads(_value(json.dumps({**{k: b.get(k) for k in keys}, "footDepth": b.get("footDepth") or 1.5, "foot": "raft" if b.get("foot") == "raft" else None})))
    if got["why"]:
        return got
    if got["safe"] < LEAST:
        return {"why": f"The layers allow only about {got['safe']:.0f} kN/m² in {got['bore']}, too little for footings.", "weak": True}
    return {**got, "sbc": min(math.floor(got["safe"] / 5 + 1e-9) * 5, MOST)}


def building(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    """The safe pressure for every footing as designed, beside what it presses and the value it was designed with.

    state: "none" no layers or not to be worked out; "ok" all footings press less than the layers allow; "low" some press more.
    """
    used, source = r["ground"]["sbc"], r["ground"]["source"]
    all_of_it = value(b)
    out: dict[str, Any] = {"state": "none", "used": used, "value": None, "rows": [], "over": [], "notes": [], "text": ""}
    if all_of_it is None:
        return out
    if all_of_it["why"]:
        out["text"] = f"The safe pressure cannot be worked out from the layers. {all_of_it['why']}"
        return out
    out["value"], out["by"] = all_of_it["sbc"], all_of_it["by"]
    bores, water, deep, seen = borehole.every(b), borehole.highest(b), r["footDepth"], {}
    unknown = ""
    for f in settle._feet(r, parts):
        if "n" in f:  # piles
            continue
        size = tuple(sorted((round(v, 2) for v in f["size"]), reverse=True))
        got = seen.get((size, f["slab"])) or worst(bores, water, deep, size, f["slab"])
        seen[(size, f["slab"])] = got
        if got["why"]:
            unknown = got["why"]
            continue
        press = f["load"] / (f["size"][0] * f["size"][1]) + _over(next(o["rows"] for o in bores if o["name"] == got["bore"]), deep)
        # Designed for no more than the soil allows: then no case of the load is over it. Otherwise the steady load decides.
        over = used > got["safe"] * 1.02 and press > got["safe"] * 1.02
        out["over"] += [f["id"]] if over else []
        out["notes"] += [f"{got['bore']}, {n}" if len(bores) > 1 else n[0].upper() + n[1:] for n in got["notes"]]
        out["rows"].append({"id": f["id"], "size": [size[0], size[1]], "atFailure": round(got["net"]), "strength": round(got["strength"]),
                            "sinking": None if got["sinking"] == math.inf else round(got["sinking"]), "safe": round(got["safe"]), "earth": round(got["earth"]), "press": round(press),
                            "by": got["by"], "layer": got["layer"], "bore": got["bore"], "over": over, "open": got["open"]})
    out["notes"] = list(dict.fromkeys(out["notes"]))
    if water is None:
        out["notes"].insert(0, "No water depth is given, so water is taken to stand at the ground for the strength. That is the worst case.")
    if any(x["open"] for x in out["rows"]):
        out["notes"].append("Part of the sinking is not known, so the true limit from sinking can be lower. See Sinking.")
    out["rows"].sort(key=lambda x: (not x["over"], x["safe"]))
    if unknown:
        out["notes"].append(f"Not worked out for the largest footings: {unknown}")
    if out["rows"]:
        out["state"] = "low" if out["over"] else "open" if unknown else "ok"
    figure = f"The layers allow about {out['value']:g} kN/m² for this building ({'how much it sinks' if out['by'] == 'sinking' else 'the strength of the soil'} decides)."
    if source != "layers":
        whose = {"report": "Your soil report says", "own": "You typed", "assumed": "The app assumed"}[source]
        ratio = used / out["value"]
        figure += f" {whose} {used:g}" + (", about the same." if 0.85 <= ratio <= 1.15 else ", which is more. Ask the soil engineer why before building." if ratio > 1 else ", which is on the careful side.")
    if out["over"]:
        names = [i.split("/")[0] for i in out["over"]]
        figure += f" {', '.join(names[:4])}{' and others press' if len(names) > 4 else ' presses' if len(names) == 1 else ' press'} harder on the soil than the layers allow."
    out["text"] = figure
    return out
