"""
borehole.py

The layers of soil that a borehole found, as the soil report gives them, and
what one bored pile carries in them. IS 2911 (Part 1/Sec 2):2010 Annex B.

A layer is [bottom, kind, n, cu, phi, unit, mv]: the depth of its underside below
the ground (m), the kind of soil (KINDS), and what the report gives, or None:
the count of the standard penetration test, the undrained shear strength
(kN/m2), the angle of friction (degrees), the unit weight (kN/m3), and for
clay how much it squeezes, mv of the consolidation test (m2/MN).

There can be more boreholes: b["layers"] is the first, b["bores"] the others,
each {name, place, layers}. A pile must pass in all of them. The highest water
found in any of them counts for all.

Nothing is made up. A layer without a strength of its own carries nothing:
- clay needs cu: skin alpha cu, end 9 cu (Annex B-2), with alpha read from Fig. 2;
- sand, gravel and silt need phi (static formula, Annex B-1, with Nq read from
  Fig. 1 for bored piles) or n (Annex B-4):
  sand and gravel, skin N / 0.50 kN/m2, end 13 N L / D up to 130 N;
  fine sand or silt that does not stick, skin N / 0.60, end 10 N L / D up to
  130 N. L is how far the pile stands in that layer. n is used as it is typed.
- fill never carries. It can also sink and hang on the pile, which is not
  worked out; the app says so.
Safe loads: the static formulas over 2.5, those from n over 4 (the usual, more
careful factor for them), the skin alone over 3 in pull.

The end of a pile is worth the weakest layer within three widths below it. The
borehole must reach that far, and a pile stops at the top of rock.
"""

from __future__ import annotations

import math
from typing import Any

CLAY = ("softClay", "clay", "stiffClay", "blackCotton")
SAND = ("silt", "looseSand", "sand", "gravel")
KINDS = {"fill": "Filled ground", "softClay": "Soft clay", "clay": "Clay", "stiffClay": "Stiff clay", "blackCotton": "Black cotton soil",
         "silt": "Silt or very fine sand", "looseSand": "Loose sand", "sand": "Sand", "gravel": "Gravel", "rock": "Rock"}
LIMITS = {"bottom": (0.2, 80, "m"), "n": (0, 200, ""), "cu": (5, 500, "kN/m²"), "phi": (20, 45, "°"), "unit": (13, 24, "kN/m³"), "mv": (0.01, 5, "m²/MN")}
FIELDS = ("bottom", "kind", "n", "cu", "phi", "unit", "mv")
WEAK = ("fill", "softClay", "looseSand", "blackCotton")
SAFETY_STATIC, SAFETY_COUNT = 2.5, 4.0
BELOW = 3.0  # widths of soil that must be known under the tip
USUAL = 18.0  # kN/m3 where the report gives no unit weight


def problems(layers: list[list[Any]]) -> list[str]:
    """What is wrong with the layers as typed."""
    out, last = [], 0.0
    if len(layers) > 20:
        return ["Use at most 20 layers"]
    for k, row in enumerate(layers, 1):
        one = dict(zip(FIELDS, row))
        if one.get("kind") not in KINDS:
            out.append(f"Layer {k}: choose the kind of soil")
            continue
        for name, (low, high, unit) in LIMITS.items():
            v = one.get(name)
            if v is None and name != "bottom":
                continue
            if name == "phi" and one["kind"] == "silt" and one.get("cu") is not None:
                low = 0  # tested without letting the water out, silt that sticks shows hardly any friction
            if v is None or not math.isfinite(v) or not low <= v <= high:
                out.append(f"Layer {k}: {dict(bottom='its underside', n='the N-value', cu='the shear strength', phi='the friction angle', unit='the unit weight', mv='the squeeze mv')[name]} must be {low:g} to {high:g} {unit}".rstrip())
        if one.get("bottom") is not None and one["bottom"] <= last:
            out.append(f"Layer {k} must end deeper than the one above it")
        last = one.get("bottom") or last
        if one.get("cu") is not None and one["kind"] not in (*CLAY, "silt"):
            out.append(f"Layer {k}: the shear strength cu is for clay and silt only")
        if one.get("mv") is not None and one["kind"] not in CLAY:
            out.append(f"Layer {k}: the squeeze mv is for clay only")
        if one.get("phi") is not None and one["kind"] not in SAND:
            out.append(f"Layer {k}: the friction angle is for sand, gravel and silt only")
    return out


def rows(layers: list[list[Any]]) -> list[dict[str, Any]]:
    out, top = [], 0.0
    for row in layers:
        one = {**dict.fromkeys(FIELDS), **dict(zip(FIELDS, row))}
        one["top"], top = top, one["bottom"]
        one["by"] = "cu" if one["cu"] is not None and (one["kind"] in CLAY or one["kind"] == "silt" and (one["phi"] or 0) < 20) else "phi" if one["kind"] in SAND and one["phi"] is not None else "n" if one["kind"] in SAND and one["n"] is not None else None
        out.append(one)
    return out


def every(b: dict[str, Any]) -> list[dict[str, Any]]:
    """All boreholes of a building: {name, place, rows}."""
    first = [{"name": b.get("boreName") or "Borehole 1", "place": b.get("borePlace"), "rows": rows(b["layers"])}] if b.get("layers") else []
    return first + [{"name": o.get("name") or f"Borehole {k}", "place": o.get("place"), "rows": rows(o["layers"])} for k, o in enumerate(b.get("bores") or [], 2) if o.get("layers")]


def highest(b: dict[str, Any]) -> float | None:
    """The highest ground water found, m below the ground."""
    return min((w for w in (b.get("water"), *(o.get("water") for o in b.get("bores") or [])) if w is not None), default=None)


def weakest(bores: list[list[dict[str, Any]]], water: float | None, wide: float, top: float, length: float) -> tuple[int, dict[str, Any]]:
    """The borehole in which one pile carries least, and what it carries there."""
    return min(enumerate(one_pile(known, water, wide, top, length) for known in bores), key=lambda x: x[1]["safe"])


def at(known: list[dict[str, Any]], z: float) -> dict[str, Any] | None:
    """The layer at a depth. At the border of two, the lower one."""
    return next((r for r in known if r["top"] <= z + 1e-9 and z < r["bottom"] - 1e-9), None)


def curve(points: tuple[tuple[float, float], ...], x: float) -> float:
    """A value between points read from a chart; past its ends, the end value."""
    x = min(max(x, points[0][0]), points[-1][0])
    (a, u), (b, v) = next((p, q) for p, q in zip(points, points[1:]) if x <= q[0])
    return u + (v - u) * (x - a) / (b - a)


ALPHA = ((40, 1.0), (50, 0.86), (60, 0.75), (70, 0.65), (80, 0.56), (100, 0.44), (120, 0.36), (140, 0.31), (160, 0.28), (180, 0.27))  # IS 2911 Fig. 2
NQ = ((25, math.log(10)), (30, math.log(20)), (35, math.log(48)), (40, math.log(118)), (45, math.log(350)))  # IS 2911 Fig. 1, a logarithmic chart


def alpha(cu: float) -> float:
    """Share of the strength of clay that sticks to a pile, IS 2911 (Part 1/Sec 2):2010 Fig. 2."""
    return curve(ALPHA, cu)


def _pressure(known, water: float, z: float, wide: float) -> float:
    """Weight of the soil above depth z less the lift of the water, kN/m2. It stops growing 15 widths down."""
    z, out = min(z, 15 * wide), 0.0
    for r in known:
        a, b = r["top"], min(r["bottom"], z)
        if b <= a:
            break
        out += (r["unit"] or USUAL) * (b - a) - 9.81 * max(b - max(a, water), 0.0)
    return out


def _bearing(phi: float) -> tuple[float, float]:
    """Nq for bored piles (IS 2911 Fig. 1; Prandtl's below 25 degrees, where the chart ends) and N gamma (IS 6403)."""
    f = math.radians(phi)
    nq = math.exp(math.pi * math.tan(f)) * math.tan(math.pi / 4 + f / 2) ** 2
    return min(nq, 10.0) if phi < 25 else math.exp(curve(NQ, phi)), 2 * (nq + 1) * math.tan(f)


def _skin(r, known, water, wide, a, b) -> float:
    """Friction on the side between two depths in one layer, kN/m2 times m, at failure."""
    if r["by"] == "cu":
        return alpha(r["cu"]) * r["cu"] * (b - a)
    if r["by"] == "phi":
        n = 12
        k = (1.0 if r["phi"] >= 30 else 0.8) * math.tan(math.radians(r["phi"]))
        return sum(k * _pressure(known, water, a + (j + 0.5) * (b - a) / n, wide) for j in range(n)) * (b - a) / n
    if r["by"] == "n":
        return r["n"] / (0.60 if r["kind"] == "silt" else 0.50) * (b - a)
    return 0.0


def _end(r, known, water, wide, tip, stands) -> float:
    """Pressure under the tip at failure, kN/m2, if this layer decides it."""
    if r["by"] == "cu":
        return 9 * r["cu"]
    if r["by"] == "phi":
        nq, ny = _bearing(r["phi"])
        return 0.5 * ((r["unit"] or USUAL) - 9.81) * wide * ny + _pressure(known, water, tip, wide) * nq
    if r["by"] == "n":
        return min((10 if r["kind"] == "silt" else 13) * r["n"] * stands / wide, 130 * r["n"])
    return 0.0


def one_pile(known: list[dict[str, Any]], water: float | None, wide: float, top: float, length: float) -> dict[str, Any]:
    """What a pile wide m across carries from depth top to top + length, kN. known: rows()."""
    water = water or 0.0
    tip, around, under = top + length, math.pi * wide, math.pi / 4 * wide ** 2
    parts, skin, safe = [], 0.0, 0.0
    for r in known:
        a, b = max(r["top"], top), min(r["bottom"], tip)
        if b - a <= 1e-9 or r["kind"] == "rock":
            continue
        q = _skin(r, known, water, wide, a, b) * around
        skin += q
        safe += q / (SAFETY_COUNT if r["by"] == "n" else SAFETY_STATIC)
        parts.append({"kind": r["kind"], "top": round(a, 2), "bottom": round(b, 2), "by": r["by"], "skin": round(q, 1)})
    rock = next((r["top"] for r in known if r["kind"] == "rock"), None)
    reach = known[-1]["bottom"]
    stop = None
    if rock is not None and tip > rock + 1e-9:
        stop = "rock"
    elif rock is None and tip + BELOW * wide > reach + 1e-9:
        stop = "depth"
    end = 0.0
    if not stop:
        # The layer the pile stands in, and those just below; rock below is stronger, so it does not count.
        near = [r for r in known if r["bottom"] > tip - 1e-6 and r["top"] < tip + BELOW * wide - 1e-9 and r["kind"] != "rock"]
        if rock is not None and abs(rock - tip) < 1e-6:
            near = [r for r in known if abs(r["bottom"] - tip) < 1e-6]
        ends = [(_end(r, known, water, wide, tip, max(min(tip, r["bottom"]) - max(r["top"], top), 0.0)) * under, r) for r in near]
        end, weak = min(((e / (SAFETY_COUNT if r["by"] == "n" else SAFETY_STATIC), r) for e, r in ends), key=lambda x: x[0], default=(0.0, None))
        safe += end
        end *= SAFETY_COUNT if weak and weak["by"] == "n" else SAFETY_STATIC
    return {"skin": skin, "end": end, "safe": 0.0 if stop else safe, "parts": parts, "stop": stop}


def mass(known, water: float | None, area: float, around: float, top: float, length: float) -> float | None:
    """Safe load in kN of the whole group sinking as one block, where it stands on clay. None on other soil."""
    under = at(known, top + length)
    if not under or under["by"] != "cu":
        return None
    side = sum(_skin(r, known, water or 0.0, 1.0, max(r["top"], top), min(r["bottom"], top + length)) for r in known if min(r["bottom"], top + length) > max(r["top"], top) and r["kind"] != "rock")
    return (9 * under["cu"] * area + side * around) / SAFETY_STATIC


def missing(known: list[dict[str, Any]], top: float, tip: float | None = None) -> list[str]:
    """What the report does not say, and what that does to the answer."""
    out = []
    down = tip if tip is not None else known[-1]["bottom"]
    for k, r in enumerate(known, 1):
        if r["bottom"] <= top or r["top"] >= down or r["kind"] in ("rock", "fill"):
            continue
        name = f"Layer {k} ({KINDS[r['kind']].lower()})"
        if r["by"] is None:
            out.append(f"{name} has no {'shear strength' if r['kind'] in CLAY else 'N-value or friction angle'}, so it is taken to carry nothing.")
        elif r["by"] == "phi" and r["unit"] is None:
            out.append(f"{name} has no unit weight, so {USUAL:g} kN/m³ is taken.")
    if any(r["kind"] in ("fill", "softClay") and r["bottom"] > top for r in known if r["top"] < down):
        out.append("Fill or soft clay beside a pile can sink and hang on it, which adds load (negative skin friction). That is not worked out. A soil engineer must judge it.")
    return out


def warnings(known: list[dict[str, Any]], deep: float) -> list[str]:
    """What the layers mean for footings deep m below the ground."""
    here = at(known, deep)
    if here is None:
        return [f"The borehole stops at {known[-1]['bottom']:g} m, above the underside of the footings. Bore deeper."]
    out = []
    if here["kind"] == "fill":
        out.append(f"At {deep:g} m the borehole found filled ground. Footings must go down to natural soil, at least {here['bottom']:g} m here.")
    else:
        soft = next((r for r in known if r["top"] >= here["bottom"] - 1e-9 and r["top"] < deep + 5 and r["kind"] in WEAK and here["kind"] not in WEAK), None)
        if soft:
            out.append(f"Weaker soil ({KINDS[soft['kind']].lower()}) starts at {soft['top']:g} m, under the footings. The safe bearing capacity in the report must allow for it.")
    if known[-1]["kind"] != "rock" and known[-1]["bottom"] < deep + 5:
        out.append(f"The borehole goes only {known[-1]['bottom'] - deep:.1f} m below the footings. IS 1892 asks for about one and a half times the width of the foundation.")
    return out
