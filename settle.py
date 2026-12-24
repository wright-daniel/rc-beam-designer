"""
settle.py

How much a building sinks, estimated from the layers of a borehole
(borehole.py). An estimate, never a test: it is given with what it leaves out.

- Pressure: what the columns press on the ground. The weight of the footing and
  the earth on it are taken to equal the earth dug out. Below the footing the
  load spreads 2 down to 1 out (IS 8009 Part 1); the other footings add theirs
  as point loads (Boussinesq).
- Depth: 1.5 times the width of the footing, or down to rock.
- Sand, gravel and silt: every slice is squeezed by pressure / E, with E from
  the N-value as the report gives it (Bowles): sand 500 (N + 15), silt
  300 (N + 6), gravel 1200 (N + 6) kN/m2. Where all of it is sand, silt or
  gravel, the method of Burland and Burbidge (1985) for 30 years is worked out
  too: 1.5 q B^0.7 1.71 / N^1.4 mm. The two are the ends of the range.
- Clay: at once, pressure / E with E = 300 cu; in the years after, mv times
  pressure (IS 8009 Part 1 Cl. 9.2.2.3). Without mv that second and larger part
  is not known, and the app says so.
- Piles: the group is a footing at two thirds of the length, wider by a quarter
  of that depth each side, and the pile itself is squeezed. For one pile alone
  Vesic (1977) is worked out too, and the larger one counts.
- Limits: IS 1904:1986 Table 1 for concrete frames. Separate footings 50 mm on
  sand and hard clay, 75 mm on plastic clay; rafts 75 and 100 mm. Two columns
  beside each other: 0.0015 of the gap between them; too much only if both ends
  of the range say so, open if one does.

With more than one borehole, the one with the most sinking counts for every
footing. A raft is taken as stiff: its tilt and bending are not worked out.
"""

from __future__ import annotations

import math
from typing import Any

import borehole

REACH = 1.5
SLICES = 40
MODULUS = {"looseSand": (500, 15), "sand": (500, 15), "silt": (300, 6), "gravel": (1200, 6)}
CLAY_E = 300  # times cu
YEARS = 1.5  # Burland and Burbidge, 30 years of steady load
PLASTIC = ("softClay", "clay", "blackCotton")
TIP = {**dict.fromkeys(borehole.CLAY, 0.06), "silt": 0.12, "looseSand": 0.18, "sand": 0.18, "gravel": 0.18}  # Vesic Cp, bored piles, the larger ones
APART = 0.0015


def _stiff(r: dict[str, Any]) -> float | None:
    """E of a layer at once, kN/m2."""
    if r["kind"] in MODULUS and r["n"] is not None:
        k, more = MODULUS[r["kind"]]
        return k * (r["n"] + more)
    return CLAY_E * r["cu"] if r["kind"] in borehole.CLAY and r["cu"] else None


def squeeze(known: list[dict[str, Any]], deep: float, size: tuple[float, float], load: float, others: list[tuple[float, float]] = ()) -> dict[str, Any]:
    """mm that a footing size m across, deep m down, with load kN sinks. others: (distance m, kN) of the footings around it.

    low, high: the range; plastic: most of it is clay; missing: what could not be counted.
    """
    long, wide = max(size), min(size)
    down = deep + REACH * wide
    rock = next((r["top"] for r in known if r["kind"] == "rock"), None)
    if rock is not None:
        down = min(down, rock)
    total = clay = count = 0.0
    all_sand, missing = True, []
    step = (down - deep) / SLICES
    for n in range(SLICES if step > 0 else 0):
        z = (n + 0.5) * step
        r = borehole.at(known, deep + z)
        if r is None:
            missing.append(("deep", known[-1]["bottom"], down))
            all_sand = False
            break
        p = load / ((long + z) * (wide + z)) + sum(3 * q * z ** 3 / (2 * math.pi * (d * d + z * z) ** 2.5) for d, q in others)
        e = _stiff(r)
        one = 1000 * p * step / e if e else 0.0
        if r["kind"] in borehole.CLAY and r["mv"] is not None:
            one += p * step * r["mv"]
        elif r["kind"] in borehole.CLAY:
            missing.append(("mv", r["top"], r["kind"]))
        elif e is None:
            missing.append(("n", r["top"], r["kind"]))
        if r["kind"] in borehole.SAND and r["n"]:
            count += r["n"] * step
        else:
            all_sand = False
        total += one
        clay += one if r["kind"] in PLASTIC else 0.0
    low = total
    if all_sand and step > 0:
        shape = (1.25 * (long / wide) / (long / wide + 0.25)) ** 2
        thin = min((down - deep) / wide ** 0.75, 1.0)
        low = thin * (2 - thin) * shape * YEARS * load / (long * wide) * wide ** 0.7 * 1.71 / (count / (down - deep)) ** 1.4
    return {"low": min(low, total), "high": max(low, total), "plastic": clay > total / 2, "missing": list(dict.fromkeys(missing))}


def _pile(known, water, dia, top, length, load, n) -> float | None:
    """mm that one pile alone sinks: squeezed itself, at its end and along its side (Vesic 1977). None if its end is not known."""
    got = borehole.one_pile(known, water, dia, top, length)
    r = next((x for x in reversed(known) if x["top"] < top + length - 1e-9 and x["kind"] != "rock"), None)
    if got["stop"] or not got["end"] or r is None or r["kind"] not in TIP:
        return None
    end = load / n * got["end"] / (got["end"] + got["skin"])
    side, area = load / n - end, math.pi / 4 * dia ** 2
    worst, cp = got["end"] / area, TIP[r["kind"]]
    return 1000 * (cp * end / (dia * worst) + (0.93 + 0.16 * math.sqrt(length / dia)) * cp * side / (length * worst))


def _shorter(dia: float, length: float, load: float, n: int, fck: float) -> float:
    """mm the piles themselves are squeezed, as if two thirds of the load went down the whole length."""
    return 2 / 3 * load / n * length / (math.pi / 4 * dia ** 2 * 5000 * math.sqrt(fck) * 1000) * 1000


def _say(missing: list[tuple], name: str) -> list[str]:
    out = []
    for m in missing:
        if m[0] == "deep":
            out.append(f"{name} stops at {m[1]:g} m, but the load is felt down to about {m[2]:.0f} m. What lies below is not counted.")
        elif m[0] == "mv":
            out.append(f"{name}: the {borehole.KINDS[m[2]].lower()} from {m[1]:g} m has no squeeze value (mv, from a consolidation test). Clay goes on sinking for years, and that part is not counted.")
        else:
            out.append(f"{name}: the {borehole.KINDS[m[2]].lower()} from {m[1]:g} m has no N-value, so its part is not counted." if m[2] != "fill" else f"{name}: filled ground from {m[1]:g} m can sink by any amount. It is not counted.")
    return out


def _feet(r: dict[str, Any], parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out, all_of_it = [], r["total"]["dead"] + r["total"]["live"]
    for p in parts:
        if p["kind"] != "footing" or not p.get("rect"):
            continue
        a, b, c, d = p["rect"]
        slab = bool(p.get("shape"))
        load = max(p["send"]["pDead"] + p["send"]["pLive"], all_of_it if slab else 0.0)
        one = {"id": p["id"], "columns": p["columns"], "at": ((a + c) / 2, (b + d) / 2), "size": (c - a, d - b), "load": load, "slab": slab}
        if slab:  # an uneven plan: the same area in the same proportions
            part = math.sqrt(min(p["area"] / ((c - a) * (d - b)), 1.0))
            one["size"] = ((c - a) * part, (d - b) * part)
        if p.get("piles"):
            one["n"], dia = len(p["piles"]), p["pile"]["dia"] / 1000
            xs, ys = ([q[k] for q in p["piles"]] for k in (0, 1))
            one.update(dia=dia, length=p["pile"]["length"], group=(max(xs) - min(xs) + dia, max(ys) - min(ys) + dia))
        out.append(one)
    return out


def _sink(f, feet, known, water, deep, fck) -> dict[str, Any]:
    others = [(math.dist(f["at"], o["at"]), o["load"]) for o in feet if o is not f]
    if "n" not in f:
        return squeeze(known, deep, f["size"], f["load"], others)
    wider = f["length"] / 3  # a quarter of two thirds of the length, on both sides
    got = squeeze(known, deep + 2 * f["length"] / 3, tuple(v + wider for v in f["group"]), f["load"], others)
    alone, more = _pile(known, water, f["dia"], deep, f["length"], f["load"], f["n"]), _shorter(f["dia"], f["length"], f["load"], f["n"], fck)
    return {**got, "low": got["low"] + more, "high": max(got["high"], alone or 0.0) + more}


def building(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    """The sinking of every footing, and what may be said about it.

    state: "none" nothing to work it out from; "over" more than the limit; "open" something is missing; "ok".
    """
    given, bores = b.get("settlement"), borehole.every(b)
    feet, water = _feet(r, parts), borehole.highest(b)
    out: dict[str, Any] = {"state": "none", "short": False, "given": given, "feet": [], "missing": [], "apart": None}
    if not bores or not feet:
        out["text"] = ("Your soil report expects " + f"{given:g} mm." if given else "Not worked out: the app has no soil layers. Passing the pressure check does not show how much the building sinks.")
        return out
    for f in feet:
        tried = [{**_sink(f, feet, o["rows"], water, r["footDepth"], b.get("fck") or 25), "bore": o["name"]} for o in bores]
        worst = max(tried, key=lambda x: x["high"])
        limit = (100 if worst["plastic"] else 75) if f["slab"] else 75 if worst["plastic"] else 50
        out["feet"].append({"id": f["id"], "low": round(worst["low"]), "high": round(worst["high"]), "limit": limit, "bore": worst["bore"]})
        for one in tried:
            out["missing"] += _say(one["missing"], one["bore"])
    out["missing"] = list(dict.fromkeys(out["missing"]))
    # One borehole can say "stops at" for many depths: keep the deepest.
    for o in bores:
        same = [m for m in out["missing"] if m.startswith(f"{o['name']} stops at")]
        keep = max(same, key=lambda m: float(m.split("about ")[1].split(" m")[0]), default=None)
        out["missing"] = [m for m in out["missing"] if m not in same or m == keep]
    known_short = out["short"] = bool(out["missing"])
    top = max(out["feet"], key=lambda f: f["high"] / f["limit"])
    out.update({k: top[k] for k in ("low", "high", "limit", "bore")}, worst=top["id"])
    of = {name: (f, s) for f, s in zip(feet, out["feet"]) for name in f["columns"]}
    at = {c["id"]: c["at"] for c in r["columns"]}
    spot = {name: (sum(b["xs"][:i]), sum(b["ys"][:j])) for name, (i, j) in at.items()}
    pairs = []
    for m in r["beams"]:
        ends = [next((k for k, v in at.items() if tuple(v) == tuple(m[e])), None) for e in ("from", "to")] if m.get("from") else []
        if len(ends) == 2 and all(k in of for k in ends) and of[ends[0]][0] is not of[ends[1]][0]:
            gap = math.dist(spot[ends[0]], spot[ends[1]])
            least, most = sorted(abs(of[ends[0]][1][k] - of[ends[1]][1][k]) / (1000 * APART * gap) for k in ("low", "high"))
            pairs.append((most, least, ends, gap))
    if pairs:
        use, least, ends, gap = max(pairs, key=lambda p: (p[1] > 1, p[0]))
        out["apart"] = {"a": ends[0], "b": ends[1], "mm": round(use * 1000 * APART * gap), "limit": round(1000 * APART * gap, 1), "ok": use <= 1, "sure": use <= 1 or least > 1}
    uneven = out["apart"] and not out["apart"]["ok"]
    if uneven and not out["apart"]["sure"]:  # the two methods do not agree on it
        out["missing"].append(f"The estimate is too rough to say that columns {out['apart']['a']} and {out['apart']['b']} sink evenly enough. A soil engineer must work that out.")
    over = top["high"] > top["limit"] or (uneven and out["apart"]["sure"])
    out["state"] = "over" if over else "open" if out["missing"] else "ok"
    about = f"{top['low']} to {top['high']} mm" if top["high"] > top["low"] else f"{top['high']} mm"
    text = f"Estimated from the soil layers: {'at least ' if known_short else ''}{about}" + (f" at {top['id'].split('/')[0]}" if len(feet) > 1 else "") + f". IS 1904 allows about {top['limit']} mm here."
    if out["apart"]:
        d = out["apart"]
        text += f" Columns {d['a']} and {d['b']} may sink {d['mm']} mm differently; about {d['limit']:g} mm is allowed."
    if given:
        text += f" Your soil report expects {given:g} mm."
    out["text"] = text
    return out
