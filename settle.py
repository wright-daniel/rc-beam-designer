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
  too: 1.5 q B^0.7 1.71 / N^1.4 mm. For footings and rafts so is the chart of
  IS 8009 Part 1 (Fig. 9, Cl. 9.1.4) with the corrected N, doubled where water
  stands at the footing. The smallest and the largest are the ends of the
  range; the chart is usually the largest. Its corrections for depth and for a
  stiff foundation, which make it smaller, are left out.
- Clay: at once, pressure / E with E = 300 cu; in the years after, mv times
  pressure (IS 8009 Part 1 Cl. 9.2.2.3). Without mv that second and larger part
  is not known, and the app says so. A rough figure is then set beside the
  estimate: mv = 1 / (0.45 N) m2/MN (Stroud 1974), or 10 / cu, which is the same
  for cu = 4.5 N. It never makes a foundation pass; it only warns where the clay
  alone could sink it past the limit ("doubt").
- Piles (IS 8009 Part 2 Cl. 8.3, Fig. 1): the group is a footing of its own size
  at two thirds of the length. Where it passes soft clay and stands in better
  soil, what the clay holds by friction presses from a third of the clay above
  that soil, and the whole load on top of it. The pile itself is squeezed too. For one pile alone
  Vesic (1977) is worked out too, and the larger one counts. Piles that stand on
  rock only get shorter themselves; the hole must be cleaned out for that.
- Limits: IS 1904:2021 Table 1 for concrete frames. Separate footings 50 mm on
  sand and hard clay, 75 mm on plastic clay; rafts 75 and 125 mm. Two columns
  beside each other: 0.0015 of the gap between them; too much only if both ends
  of the range say so, open if one does.

With more than one borehole, the one with the most sinking counts for every
footing. A raft is taken as stiff: its tilt and bending are not worked out.
"""

from __future__ import annotations

import math
from typing import Any

import borehole
import ground_view

REACH = 1.5
SLICES = 40
MODULUS = {"looseSand": (500, 15), "sand": (500, 15), "silt": (300, 6), "gravel": (1200, 6)}
CLAY_E = 300  # times cu
STROUD = 0.45  # MN/m2 per blow: 1 / mv of clay without a consolidation test
YEARS = 1.5  # Burland and Burbidge, 30 years of steady load
PLASTIC = ("softClay", "clay", "blackCotton")
TIP = {**dict.fromkeys(borehole.CLAY, 0.06), "silt": 0.12, "looseSand": 0.18, "sand": 0.18, "gravel": 0.18}  # Vesic Cp, bored piles, the larger ones
APART = 0.0015
# IS 8009 Part 1 Fig. 9: metres for 1 kgf/cm2 on a footing 6 m wide, by corrected N, and the part of it for narrower ones.
CHART = tuple((n, math.log(v)) for n, v in ((5, 0.165), (10, 0.0407), (15, 0.0227), (20, 0.0155), (25, 0.0122), (30, 0.0100), (35, 0.0084), (40, 0.0070), (45, 0.0062), (50, 0.0056), (55, 0.0051), (60, 0.0046)))
NARROW = ((1.25, 0.68), (2, 0.81), (3, 0.90), (4, 0.96), (6, 1.0))
KGF = 98.07  # kN/m2


def _stiff(r: dict[str, Any]) -> float | None:
    """E of a layer at once, kN/m2."""
    if r["kind"] in MODULUS and r["n"] is not None:
        k, more = MODULUS[r["kind"]]
        return k * (r["n"] + more)
    return CLAY_E * r["cu"] if r["kind"] in borehole.CLAY and r["cu"] else None


def chart(n: float, wide: float, press: float, dry: float) -> float:
    """mm that a footing wide m across sinks on sand under press kN/m2, IS 8009 Part 1 Fig. 9. n: corrected; dry: m from the footing down to the water."""
    one = math.exp(borehole.curve(CHART, n)) * (5 / n) ** 2 if n < 5 else math.exp(borehole.curve(CHART, n))
    return 1000 * one * borehole.curve(NARROW, wide) * press / KGF / (0.5 + 0.5 * min(max(dry / wide, 0.0), 1.0))


def _guess(r: dict[str, Any]) -> float | None:
    """A rough mv of clay that was not tested for it, m2/MN."""
    return 1 / (STROUD * r["n"]) if r["n"] else 4.5 / STROUD / r["cu"] if r["cu"] else None


def squeeze(known: list[dict[str, Any]], deep: float, size: tuple[float, float], load: float, others: list[tuple[float, float]] = (), *,
            water: float | None = None, until: float | None = None, piled: bool = False) -> dict[str, Any]:
    """mm that a footing size m across, deep m down, with load kN sinks. others: (distance m, kN) of the footings around it.

    water: its depth, taken at the footing where it is not known. until: count nothing below this depth. piled: a group of piles, not a footing.

    low, high: the range; plastic: most of it is clay; missing: what could not be counted.
    """
    long, wide = max(size), min(size)
    down = deep + REACH * wide
    rock = next((r["top"] for r in known if r["kind"] == "rock"), None)
    if rock is not None:
        down = min(down, rock)
    if until is not None:
        down = min(down, until)
    fixed = [r["n"] if n is None else n for r, n in zip(known, ground_view.corrected(known, water))]
    total = clay = count = counted = later = guess = soft = 0.0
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
            later += p * step * r["mv"]
        elif r["kind"] in borehole.CLAY:
            missing.append(("mv", r["top"], r["kind"]))
            more = p * step * (_guess(r) or 0.0)
            guess += more
            soft += more if r["kind"] in PLASTIC else 0.0
        elif e is None:
            missing.append(("n", r["top"], r["kind"]))
        if r["kind"] in borehole.SAND and r["n"]:
            count += r["n"] * step
            counted += fixed[known.index(r)] * step
        else:
            all_sand = False
        total += one
        clay += one if r["kind"] in PLASTIC else 0.0
    ways = [total]
    if all_sand and step > 0:
        shape = (1.25 * (long / wide) / (long / wide + 0.25)) ** 2
        thin = min((down - deep) / wide ** 0.75, 1.0)
        ways.append(thin * (2 - thin) * shape * YEARS * load / (long * wide) * wide ** 0.7 * 1.71 / (count / (down - deep)) ** 1.4)
        if not piled:
            ways.append(chart(counted / (down - deep), wide, load / (long * wide), water - deep if water is not None else 0.0))
    return {"low": min(ways), "high": max(ways), "plastic": clay > total / 2, "later": later, "missing": list(dict.fromkeys(missing)),
            "guess": guess, "soft": clay + soft > (total + guess) / 2}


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


def _group(f, others, known, water, deep) -> dict[str, Any]:
    """The ground under a group of piles, IS 8009 Part 2 Fig. 1B, or 1D where it passes soft clay into better soil."""
    tip = deep + f["length"]
    above = [r for r in known if r["kind"] in PLASTIC and r["bottom"] < tip - 1e-9 and r["bottom"] > deep]
    stands = borehole.at(known, tip - 1e-6)
    if not above or not stands or stands["kind"] in PLASTIC:
        return squeeze(known, deep + 2 * f["length"] / 3, f["group"], f["load"], others, piled=True)
    top = above[-1]["bottom"]
    one = borehole.one_pile(known, water, f["dia"], deep, f["length"])
    held = sum(p["skin"] for p in one["parts"] if p["bottom"] <= top + 1e-6) / max(one["skin"] + one["end"], 1e-9)
    clay = squeeze(known, top - (top - deep) / 3, f["group"], f["load"] * held, [(d, q * held) for d, q in others], until=top, piled=True)
    rest = squeeze(known, top, f["group"], f["load"], others, piled=True)
    return {"low": clay["low"] + rest["low"], "high": clay["high"] + rest["high"], "plastic": clay["high"] > rest["high"], "later": clay["later"] + rest["later"],
            "guess": clay["guess"] + rest["guess"], "soft": clay["high"] + clay["guess"] > rest["high"] + rest["guess"], "missing": list(dict.fromkeys(clay["missing"] + rest["missing"]))}


def _sink(f, feet, known, water, deep, fck) -> dict[str, Any]:
    others = [(math.dist(f["at"], o["at"]), o["load"]) for o in feet if o is not f]
    if "n" not in f:
        return squeeze(known, deep, f["size"], f["load"], others, water=water)
    if any(r["kind"] == "rock" and abs(r["top"] - deep - f["length"]) < 0.11 for r in known):
        # On rock only the piles themselves are squeezed: at most by the whole load down their whole length.
        most = 1.5 * _shorter(f["dia"], f["length"], f["load"], f["n"], fck)
        return {"low": 2 / 3 * most, "high": most, "plastic": False, "later": 0.0, "missing": [], "guess": 0.0, "soft": False}
    got = _group(f, others, known, water, deep)
    alone, more = _pile(known, water, f["dia"], deep, f["length"], f["load"], f["n"]), _shorter(f["dia"], f["length"], f["load"], f["n"], fck)
    return {**got, "low": got["low"] + more, "high": max(got["high"], alone or 0.0) + more}


def building(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    """The sinking of every footing, and what may be said about it.

    state: "none" nothing to work it out from; "over" more than the limit; "open" something is missing; "ok".
    """
    given, bores = b.get("settlement"), borehole.every(b)
    feet, water = _feet(r, parts), borehole.highest(b)
    out: dict[str, Any] = {"state": "none", "short": False, "given": given, "feet": [], "missing": [], "apart": None, "pairs": []}
    if not bores or not feet:
        out["text"] = ("Your soil report expects " + f"{given:g} mm." if given else "Not worked out: the app has no soil layers. Passing the pressure check does not show how much the building sinks.")
        return out
    rough: list[dict[str, Any]] = []
    for f in feet:
        tried = [{**_sink(f, feet, o["rows"], water, r["footDepth"], b.get("fck") or 25), "bore": o["name"]} for o in bores]
        worst = max(tried, key=lambda x: x["high"])
        limit = (125 if worst["plastic"] else 75) if f["slab"] else 75 if worst["plastic"] else 50
        out["feet"].append({"id": f["id"], "low": round(worst["low"]), "high": round(worst["high"]), "limit": limit, "bore": worst["bore"], "later": round(worst["later"])})
        for one in tried:
            if one["guess"]:
                rough.append({"mm": round(one["high"] + one["guess"]), "limit": (125 if one["soft"] else 75) if f["slab"] else 75 if one["soft"] else 50, "bore": one["bore"]})
            out["missing"] += _say(one["missing"], one["bore"])
    out["missing"] = list(dict.fromkeys(out["missing"]))
    # One borehole can say "stops at" for many depths: keep the deepest.
    for o in bores:
        same = [m for m in out["missing"] if m.startswith(f"{o['name']} stops at")]
        keep = max(same, key=lambda m: float(m.split("about ")[1].split(" m")[0]), default=None)
        out["missing"] = [m for m in out["missing"] if m not in same or m == keep]
    out["doubt"] = None
    if rough and (most := max(rough, key=lambda g: g["mm"] / g["limit"]))["mm"] > most["limit"]:
        out["doubt"] = most
        out["missing"].insert(0, f"The clay in {most['bore']} could make it sink about {most['mm']} mm in the end, more than the {most['limit']} mm allowed. That is a rough figure from the N-value or the shear strength. "
                                 "A soil engineer must test the clay (consolidation test) before this foundation is chosen.")
    known_short = out["short"] = bool(out["missing"])
    top = max(out["feet"], key=lambda f: f["high"] / f["limit"])
    out.update({k: top[k] for k in ("low", "high", "limit", "bore")}, worst=top["id"], piled=any("n" in f for f in feet))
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
    # Every pair, the most uneven first: how much, and as one part in so many of the gap between them.
    out["pairs"] = [{"a": ends[0], "b": ends[1], "gap": round(gap, 2), "mm": round(use * 1000 * APART * gap), "limit": round(1000 * APART * gap, 1), "part": round(1 / (use * APART)) if use > 1e-6 else None,
                     "state": "ok" if use <= 1 else "over" if least > 1 else "open"} for use, least, ends, gap in sorted(pairs, key=lambda p: (-(p[1] > 1), -p[0]))]
    if pairs:
        use, least, ends, gap = max(pairs, key=lambda p: (p[1] > 1, p[0]))
        out["apart"] = {"a": ends[0], "b": ends[1], "mm": round(use * 1000 * APART * gap), "limit": round(1000 * APART * gap, 1), "ok": use <= 1, "sure": use <= 1 or least > 1}
    uneven = out["apart"] and not out["apart"]["ok"]
    if uneven and not out["apart"]["sure"]:  # the two methods do not agree on it
        out["missing"].append(f"The estimate is too rough to say that columns {out['apart']['a']} and {out['apart']['b']} sink evenly enough. A soil engineer must work that out.")
    over = top["high"] > top["limit"] or (uneven and out["apart"]["sure"])
    out["state"] = "over" if over else "open" if out["missing"] else "ok"
    about = f"{top['low']} to {top['high']} mm" if top["high"] > top["low"] else f"{top['high']} mm"
    text = f"Estimated from the soil layers: {'at least ' if known_short else ''}{about}" + (f" at {top['id'].split('/')[0]}" if len(feet) > 1 else "") + f". IS 1904:2021 allows about {top['limit']} mm here."
    if out["apart"]:
        d = out["apart"]
        text += f" Columns {d['a']} and {d['b']} may sink {d['mm']} mm differently; about {d['limit']:g} mm is allowed."
    if given:
        text += f" Your soil report expects {given:g} mm."
    out["text"] = text
    return out
