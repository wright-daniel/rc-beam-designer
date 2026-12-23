"""
suggestions.py

What to change when a design does not pass, and why. Each option is found by
designing the member again with a change, so an option is only offered if the
full design then comes out safe. Options are ranked by a rough cost of
concrete, steel and shuttering.

One change is looked for first. Two changes together are tried only if no
single change works.
"""

from __future__ import annotations

import math
from itertools import combinations, product
from typing import Any, Callable

MAX_OPTIONS = 3
# Rough Indian rates, 2026, for ranking only (see COST_NOTE).
M25_RATE, GRADE_STEP, STEEL_RATE, FORM_RATE = 4700.0, 120.0, 70.0, 350.0
COST_NOTE = ("Costs are rough, to compare the options: M25 concrete ₹4,700 per m³ (about ₹600 more per grade), steel ₹70 per kg "
             "fixed, shuttering ₹350 per m². Local rates differ.")

# Topic of a check: (starts of check keys, what goes wrong)
_TOPICS = [
    ("cover", ("nominalCover",), "The concrete layer over the steel is too thin for these surroundings, so the bars could rust."),
    ("grade", ("concreteGrade", "ductileConcreteGrade"), "The concrete is weaker than the code allows here."),
    ("deflection", ("deflection",), "It would sag too much: it is too thin for its span."),
    ("shear", ("shear", "ductileCapacityShear"), "Near the supports the load would crack it diagonally."),
    ("shape", ("ductileWidth", "ductileDepthSpan"), "Its shape does not suit an earthquake frame."),
    ("anchorage", ("developmentLength", "anchorage"), "The bars do not run far enough into the support to grip the concrete."),
    ("crack", ("crackWidth", "barSpacingMax"), "Cracks could open too wide."),
    ("sideways", ("lateralStability",), "It is long and narrow, so it could buckle sideways."),
    ("bending", ("bending", "momentCapacity", "neutralAxis", "maximumSteel", "effectiveDepth", "provided", "ductile", "minimumSteel",
                 "spacing", "barSize"),
     "It is not strong enough in bending, or the steel it needs does not fit."),
]

_WHY = {
    "D": {
        "bending": "A deeper section holds the steel further from the squeezed concrete, like a longer lever, so the same bars resist "
                   "more bending.",
        "deflection": "Stiffness grows roughly with the cube of the depth, so a little extra depth cuts sagging a lot.",
        "shear": "More depth gives more concrete to carry the shear.",
        "anchorage": "With more depth the bars are pulled less hard, so they need less grip.",
        "crack": "With more depth the steel is stretched less, so cracks stay thinner.",
        "shape": "The depth then suits the span and width.",
    },
    "b": {
        "bending": "A wider beam has more concrete to take the squeeze and more room for bars.",
        "shear": "A wider beam spreads the shear over more concrete.",
        "deflection": "A wider beam is a little stiffer.",
        "anchorage": "There is room for more, smaller bars, and small bars need less length to grip.",
        "crack": "There is room for more, smaller bars, which keep cracks thin.",
        "sideways": "A wider beam is much harder to push over sideways.",
        "shape": "The beam is then wide enough for its depth.",
    },
    "fck": {
        "bending": "Stronger concrete takes more squeeze, so the section can use more steel.",
        "shear": "Stronger concrete carries more shear.",
        "deflection": "Stronger concrete changes how much steel is needed, which helps the sagging limit a little.",
        "anchorage": "Stronger concrete grips the bars better, so they need less length.",
        "crack": "Stronger concrete helps to hold cracks closed.",
        "grade": "It meets the smallest grade allowed.",
    },
    "stirrups": {"shear": "Stirrups tie the diagonal cracks together, so more stirrup steel carries more shear."},
    "supportWidth": {"anchorage": "A wider support gives the bars more length to grip."},
    "bars": {
        "bending": "Bars of another size fit the space better.",
        "anchorage": "Smaller bars need less length to grip.",
        "crack": "Smaller bars set closer keep cracks thin.",
        "deflection": "The bars sit slightly lower, which gives a little more working depth.",
    },
}
_CAUTION = {
    "D": "Check the headroom below it.",
    "b": "Check that it still lines up with the wall or column.",
    "fck": "Only worth it if the whole floor is cast with this grade.",
    "supportWidth": "The wall or column must really be this wide.",
}
_RANK = {"SAFE": 0, "NOT EVALUATED": 0, "DETAILING REQUIRED": 1, "UNSAFE": 2}


# Within a topic, the checks whose numbers say most to a reader
_CLEAREST = ("momentCapacity", "bending", "maximumSteel", "provided")


def _topic(key: str) -> tuple[str, str]:
    # the longest matching start wins: "ductileCapacityShear" is shear, not "ductile"
    best = max(((len(p), t, text) for t, prefixes, text in _TOPICS for p in prefixes if key.startswith(p)), default=None)
    return (best[1], best[2]) if best else ("bending", _TOPICS[-1][2])


def _all_checks(r: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    out = [("", k, c) for k, c in r["checks"].items()]
    return out + [("At the support: ", k, c) for k, c in ((r.get("supportSection") or {}).get("checks") or {}).items()]


def _failing(r: dict[str, Any]) -> list[dict[str, Any]]:
    """One entry per topic, with the worst check of that topic."""
    found: dict[str, dict[str, Any]] = {}
    for where, key, c in _all_checks(r):
        if _RANK.get(c["status"], 0) == 0:
            continue
        topic, text = _topic(key)
        req, prov = c.get("required"), c.get("provided")
        ratio = 1.0
        if req and prov and math.isfinite(req) and math.isfinite(prov):
            ratio = max(req / prov, prov / req)
        score = (_RANK[c["status"]], -next((i for i, p in enumerate(_CLEAREST) if key.startswith(p)), len(_CLEAREST)), ratio)
        if topic not in found or score > found[topic]["score"]:
            found[topic] = {"topic": topic, "text": text, "score": score, "where": where, "key": key, "check": c}
    order = [t for t, _, _ in _TOPICS]
    return sorted(found.values(), key=lambda f: (-f["score"][0], order.index(f["topic"])))


def _numbers(c: dict[str, Any], like: dict[str, Any] | None = None) -> dict[str, Any]:
    """like: the failing check, so before and after use the same rule."""
    out = {k: c.get(k) for k in ("required", "provided", "unit", "comparator")}
    b = c.get("breakdown") or {}
    if like and like.get("deficit") and b.get("embedment") and b.get("ld"):  # length into the support, Ld/3
        out.update(required=b["ld"] / 3, provided=b["embedment"])
    return out


def _suggest(raw, inputs, result, run, levers: dict[str, list[dict[str, Any]]], fixes: dict[str, Any], cost, label,
             site_note: str | None = None) -> dict[str, Any] | None:
    if result["verdict"] == "SAFE":
        return None
    failing = _failing(result)
    if not failing:
        return None

    def attempt(changes):
        try:
            used, r = run({**raw, **fixes, **changes})
        except Exception:  # the changed section cannot be designed: not an option
            return None
        # site_note settles the anchorage on site, so that may stay open.
        ok = r["verdict"] == "SAFE" or (site_note and all(f["topic"] == "anchorage" for f in _failing(r)))
        return (used, r) if ok else None

    found: list[dict[str, Any]] = []

    def cheapest(names, sets):
        best = None
        for changes in sets:
            got = attempt(changes)
            if got:
                price = cost(*got)
                if best is None or price < best["cost"] - 1:
                    best = {"names": names, "changes": {**fixes, **changes}, "cost": price, "result": got[1]}
        if best:
            found.append(best)

    if fixes or (site_note and attempt({})):
        cheapest((), [{}])
    if not found:
        for name, choices in levers.items():
            cheapest((name,), choices)
    if not found:
        for one, two in combinations([n for n in ("D", "b", "fck", "bars", "supportWidth") if n in levers], 2):
            cheapest((one, two), _around_first_pass(levers[one], levers[two], attempt) if one == "D" else
                     [{**x, **y} for x, y in product(levers[one], levers[two])])

    found.sort(key=lambda f: f["cost"])
    options = []
    for f in found[:MAX_OPTIONS]:
        whys = []
        after = {(w, k): c for w, k, c in _all_checks(f["result"])}
        for p in failing:
            text = next((_WHY[n][p["topic"]] for n in f["names"] if p["topic"] in _WHY[n]), None)
            if p["topic"] == "cover" and "cover" in f["changes"]:
                text = "A thicker layer keeps water and air away from the steel."
            if p["topic"] == "grade" and "fck" in f["changes"]:
                text = _WHY["fck"]["grade"]
            if p["topic"] == "anchorage" and site_note:
                text = "Bars that run on past the support have the length they need to grip."
            now = None if p["topic"] == "anchorage" and site_note else after.get((p["where"], p["key"]))
            whys.append({"topic": p["topic"], "text": text, "before": _numbers(p["check"]), "after": _numbers(now, p["check"]) if now else None,
                         "name": p["where"] + (p["check"].get("shortName") or p["check"]["name"])})
        title = label(f["changes"], inputs) if f["changes"] else ""
        if site_note:
            title = f"{title}, and {site_note[0].lower()}{site_note[1:]}" if title else site_note
        options.append({"title": title, "changes": f["changes"], "cost": round(f["cost"], -1), "why": whys,
                        "caution": " ".join(_CAUTION[n] for n in f["names"] if n in _CAUTION) or None})
    return {
        "problems": [{"text": p["text"], "name": p["where"] + p["check"]["name"], **_numbers(p["check"])} for p in failing],
        "options": options,
        "costNote": COST_NOTE,
        "none": None if options else (
            "No change of size, concrete or bars within normal limits makes this pass. Shorten the span with another beam or column, "
            "or reduce the load. Bending grows with the square of the span, so a shorter span helps most."),
    }


def _around_first_pass(depths, others, attempt) -> list[dict[str, Any]]:
    """For each other change, the smallest depth that passes and the next two:
    the cheapest is nearly always there, and this keeps the page quick."""
    out = []
    for other in others:
        low, high = 0, len(depths) - 1
        while high > 0 and not attempt({**depths[high], **other}):
            high //= 2  # too deep can fail too, for example in an earthquake frame
        while low < high:
            mid = (low + high) // 2
            low, high = (low, mid) if attempt({**depths[mid], **other}) else (mid + 1, high)
        out += [{**d, **other} for d in depths[low:low + 3]]
    return out


def _steps(now: float, step: int, top: float) -> list[float]:
    first = math.floor(now / step) * step + step
    return list(range(int(first), int(top) + 1, step))


def _durability_fixes(result: dict[str, Any], inputs: dict[str, Any]) -> dict[str, Any]:
    """Cover and grade have one plain answer: what the code asks for."""
    fixes: dict[str, Any] = {}
    c = result["checks"]
    grades = [c[k]["required"] for k in ("concreteGrade", "ductileConcreteGrade") if k in c and c[k]["status"] == "UNSAFE"]
    if grades:
        fixes["fck"] = int(max(grades))
    if (c.get("nominalCover") or {}).get("status") == "UNSAFE":
        fixes["cover"] = c["nominalCover"]["required"]
    return fixes


def _grades(inputs, fixes) -> list[dict[str, Any]]:
    return [{"fck": g} for g in (20, 25, 30, 35, 40) if g > fixes.get("fck", inputs["fck"])]


def _describe(changes: dict[str, Any], inputs: dict[str, Any], names: dict[str, str]) -> str:
    parts = [f"{names[k]} {inputs.get(k):g} → {v:g} mm" if inputs.get(k) else f"{names[k]} {v:g} mm"
             for k, v in changes.items() if k in names and v != inputs.get(k)]
    if "fck" in changes:
        parts.append(f"concrete M{inputs['fck']:g} → M{changes['fck']:g}")
    if "stirrupLegs" in changes:
        parts.append(f"stirrups {changes['stirrupLegs']}-legged, {changes['stirrupDia']} mm")
    text = " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
    return text[0].upper() + text[1:]


def _concrete(fck: float) -> float:
    return M25_RATE + GRADE_STEP * (fck - 25)


def suggest_beam(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    from reports.beam_bbs import build_beam_bbs

    flanged = inputs.get("sectionType") in ("T", "L")

    def cost(i, r):
        length = i.get("span") or 1.0
        bbs = build_beam_bbs(i, r)
        if bbs:
            steel = bbs["totalWeight"]
        else:
            area = sum((r.get(k) or {}).get("totalArea") or 0 for k in ("tensionBars", "compressionBars", "topBars"))
            sh = r.get("shear") or {}
            link = (sh.get("asv") or 100) / (sh.get("spacingAdopted") or 200) * (i["b"] + i["D"])
            steel = (area + link) * 7850e-6
        depth = i["D"] - (i.get("Df") or 0 if flanged else 0)
        return length * (i["b"] * depth * 1e-6 * _concrete(i["fck"]) + (i["b"] + 2 * depth) / 1000 * FORM_RATE) + steel * STEEL_RATE

    b, D = inputs["b"], inputs["D"]
    legs, dia = inputs.get("stirrupLegs") or 2, inputs.get("stirrupDia") or 8
    fixes = _durability_fixes(result, inputs)
    deepest = min(max(2.5 * D, 600), 1500)
    if inputs.get("ductile") and inputs.get("span"):  # IS 13920 Cl. 6.1
        deepest = min(deepest, (inputs["span"] * 1000 - (inputs.get("supportWidth") or 230)) / 4)
    levers = {
        "D": [{"D": x} for x in _steps(D, 50, deepest)],
        "b": [{"b": x} for x in (230, 250, 300, 350, 400, 450, 500, 600) if x > b],
        "fck": _grades(inputs, fixes),
        "stirrups": [{"stirrupLegs": n, "stirrupDia": s} for n in (2, 4) for s in (8, 10, 12) if n >= legs and s >= dia
                     and (n, s) != (legs, dia)],
        "supportWidth": [{"supportWidth": x} for x in (230, 300, 350, 400, 450, 500, 600) if x > (inputs.get("supportWidth") or 230)],
    }
    site_note = None
    if inputs.get("supportType") == "cantilever":
        anchor = result["checks"].get("developmentLengthTension") or {}
        if anchor.get("status") == "DETAILING REQUIRED":
            site_note = "Run the top bars on past the support face, into the beam or slab behind it, for the full length Ld"
            if set(f["topic"] for f in _failing(result)) == {"anchorage"}:
                site_note += f" ({anchor['required']:.0f} mm)"
            levers.pop("supportWidth")
    names = {"D": "depth", "b": "width", "cover": "cover", "supportWidth": "support width"}
    return _suggest(raw, inputs, result, run, levers, fixes, cost, lambda c, i: _describe(c, i, names), site_note)


def suggest_slab(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    from reports.slab_bbs import build_slab_bbs

    def cost(i, r):
        area = i["lx"] * (i.get("ly") or 1.0)
        return area * (i["D"] / 1000 * _concrete(i["fck"]) + FORM_RATE) + build_slab_bbs(i, r)["totalWeight"] * STEEL_RATE

    fixes = _durability_fixes(result, inputs)
    levers = {
        "D": [{"D": x} for x in _steps(inputs["D"], 10, min(max(2.5 * inputs["D"], 200), 300))],
        "fck": _grades(inputs, fixes),
        "bars": [{"barDia": x, "distBarDia": y} for x in (8, 10, 12, 16) for y in (8, 10, 12) if y <= x
                 and (x, y) != (inputs["barDia"], inputs["distBarDia"])],
        "supportWidth": [{"supportWidth": x} for x in (230, 300) if x > (inputs.get("supportWidth") or 230)],
    }
    names = {"D": "thickness", "cover": "cover", "supportWidth": "support width", "barDia": "main bars", "distBarDia": "other bars"}
    return _suggest(raw, inputs, result, run, levers, fixes, cost, lambda c, i: _describe(c, i, names))
