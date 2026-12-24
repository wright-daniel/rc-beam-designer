"""
suggestions.py

What to change when a design does not pass, and why. Each option is found by
designing the member again with a change, so an option is only offered if the
full design then comes out safe. Options are ranked by a rough cost of
concrete, steel and shuttering.

The search goes in stages: single changes, then two together, then all the
sizes and grades together. If no size works at all, the layout is changed
instead: a shorter span or projection, a beam or column underneath, or less
load. When nothing is found, `outcome` says what kind of end it is, because "no
size in the range" and "the soil is not known" need different things next.

economy_*: the other way round. When a design passes, smaller sizes and other
bars are designed in full too, and offered if they pass and cost clearly less.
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
    ("squash", ("strength", "axialStress"), "The load and bending together are more than the column can carry."),
    ("slender", ("slenderLimit",), "It is too tall for its thickness, so it could buckle."),
    ("strongColumn", ("strongColumn",), "The beams are stronger than the column, so in an earthquake the column would fail first."),
    ("ties", ("tie", "confin"), "The ties cannot hold the bars and the concrete core firmly enough."),
    ("overturning", ("overturning",), "The earth behind could tip the wall over."),
    ("sliding", ("sliding",), "The earth behind could push the wall forward."),
    ("soil", ("soil", "uplift"), "It presses on the ground harder than the ground can safely take, or lifts at one side."),
    ("punching", ("punching",), "The column could punch through the footing."),
    ("transfer", ("transfer",), "The column load cannot pass safely into the footing."),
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
        "shape": "The proportions then suit an earthquake frame.",
        "squash": "A bigger column has more concrete to share the load, and bars further apart resist bending better.",
        "slender": "A thicker column is much harder to buckle.",
        "strongColumn": "A bigger column is stronger in bending than the beams, so the beams give way first and the building stands.",
        "ties": "The bars and ties have more room.",
        "punching": "A thicker footing gives the column more concrete to push through.",
        "transfer": "The column bars have more length to grip, and the load spreads wider.",
    },
    "b": {
        "bending": "A wider beam has more concrete to take the squeeze and more room for bars.",
        "shear": "A wider beam spreads the shear over more concrete.",
        "deflection": "A wider beam is a little stiffer.",
        "anchorage": "There is room for more, smaller bars, and small bars need less length to grip.",
        "crack": "There is room for more, smaller bars, which keep cracks thin.",
        "sideways": "A wider beam is much harder to push over sideways.",
        "shape": "It is then wide enough for an earthquake frame.",
        "squash": "A wider column has more concrete to share the load.",
        "slender": "The thin side decides buckling, so thickening it helps most.",
        "strongColumn": "A wider column is stronger in bending, so the beams give way first and the building stands.",
        "ties": "The bars and ties have more room.",
    },
    "fck": {
        "bending": "Stronger concrete takes more squeeze, so the section can use more steel.",
        "shear": "Stronger concrete carries more shear.",
        "deflection": "Stronger concrete changes how much steel is needed, which helps the sagging limit a little.",
        "anchorage": "Stronger concrete grips the bars better, so they need less length.",
        "crack": "Stronger concrete helps to hold cracks closed.",
        "grade": "It meets the smallest grade allowed.",
        "squash": "Stronger concrete carries more load in the same size.",
        "strongColumn": "Stronger concrete makes the column a little stronger than the beams.",
        "punching": "Stronger concrete is harder to punch through.",
        "transfer": "Stronger concrete can take more pressure under the column.",
    },
    "lx": {
        "bending": "Bending grows with the square of the span, so half the span leaves a quarter of the bending.",
        "deflection": "A shorter span sags far less for the same thickness.",
        "shear": "Less load reaches each support.",
        "anchorage": "The bars are pulled less hard, so they need less grip.",
        "crack": "The steel is stretched less, so cracks stay thinner.",
        "sideways": "A shorter beam cannot buckle sideways so easily.",
    },
    "load": {
        "bending": "Bending falls in step with the load.",
        "deflection": "Less load means less steel stress, which helps the sagging limit.",
        "shear": "Less load reaches the supports.",
        "anchorage": "The bars are pulled less hard.",
        "crack": "The steel is stretched less.",
    },
    "size": {
        "soil": "A bigger base spreads the load over more ground, so the pressure drops.",
        "transfer": "A bigger base lets the load spread out below the column.",
        "anchorage": "The bars have more length to grip.",
    },
    "stirrups": {"shear": "Stirrups tie the diagonal cracks together, so more stirrup steel carries more shear."},
    "supportWidth": {"anchorage": "A wider support gives the bars more length to grip."},
    "depth": {k: "A deeper base leaves room for a thicker footing." for k in ("bending", "shear", "punching", "transfer")},
    "bars": {
        "bending": "Bars of another size fit the space better.",
        "anchorage": "Smaller bars need less length to grip.",
        "crack": "Smaller bars set closer keep cracks thin.",
        "deflection": "The bars sit slightly lower, which gives a little more working depth.",
    },
}
_WHY["both"] = _WHY["D"]
_WHY["stem"] = {
    "bending": "A thicker wall holds the steel further from the squeezed face, like a longer lever.",
    "shear": "A thicker wall has more concrete to carry the shear.",
    "anchorage": "The bars have more length to grip.",
    **{k: "A thicker wall is heavier, and its base grows with it." for k in ("overturning", "sliding", "soil")},
}
_WHY["wallBase"] = {
    "bending": "A thicker base holds the steel further from the squeezed face, like a longer lever.",
    "shear": "A thicker base has more concrete to carry the shear.",
    "anchorage": "The bars are pulled less hard, and the wall bars go deeper.",
    **{k: "A thicker base is heavier, so the wall sits more firmly." for k in ("overturning", "sliding", "soil")},
}
_WHY["wide"] = {
    "overturning": "More earth stands on the wider heel and holds the wall down, further from the edge it would tip over.",
    "sliding": "More earth stands on the wider heel, so the base rubs harder on the ground.",
    "soil": "A wider base spreads the load over more ground.",
}
_WHY["key"] = {"sliding": "The key bites into the ground, which then pushes back."}
_WHY["toe"] = {
    "overturning": "With more of the base in front, the wall and the earth stand further from the edge it would tip over.",
    "sliding": "The base keeps enough weight on it to rub on the ground.",
    "soil": "The load then comes down nearer the middle of the base, so the ground is pressed more evenly.",
    **{k: "The part of the base that was overloaded gets shorter, so it bends less." for k in ("bending", "shear")},
    "anchorage": "The bars get more length to grip.",
}
_WHY["lower"] = {k: "The push grows with the square of the height, so a lower wall is pushed far less." for k in ("overturning", "sliding", "soil", "bending", "shear", "anchorage")}
_WHY["drain"] = {k: "Water pushes harder than earth. Drains let much of it out. The design still counts what stays behind." for k in ("overturning", "sliding", "soil", "bending", "shear")}
_WHY["deeper"] = {k: "A deeper base has room to be thicker." for k in ("bending", "shear", "anchorage")}
_WHY["auto"] = {**_WHY["stem"], **_WHY["wide"], "bending": "Each part gets the thickness and steel its load needs.", "anchorage": "The bars have more length to grip."}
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
             site_note: str | None = None, layouts: Callable | None = None, caution: dict[str, str] = _CAUTION,
             hopeless: str = "Nothing within normal limits makes this pass. Reduce the load, or change the layout.",
             cost_note: str = COST_NOTE, texts: dict[str, str] | None = None, patience: int = 1000, stages: list[Callable] | None = None,
             enough: int = 1, outcome: Callable | None = None, sizes: dict[str, str] | None = None, really: Callable | None = None,
             always: Callable | None = None) -> dict[str, Any] | None:
    """layouts(passes) lists the options to offer when no size works; see
    _layout. passes(changes) gives the result if that design is safe.
    patience: how many more passing choices to try after the best so far.
    stages: more levers for each later stage, used until `enough` options are
    found; always: levers that are used whatever the stages found, so the
    cheapest answer is never missed. sizes: what to compare before and after, {result or input key: name}.
    really(names, changes) keeps the names of what an option in fact changes.
    outcome(failing) says what stands in the way when nothing is found."""
    if result["verdict"] == "SAFE":
        return None
    failing = [{**f, "text": (texts or {}).get(f["topic"], f["text"])} for f in _failing(result)]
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
        best, since = None, 0
        for changes in sets:
            got = attempt(changes)
            if got:
                since += 1
                if since > patience:
                    break
                price = cost(*got)
                if best is None or price < best["cost"] - 1:
                    best = {"names": names, "changes": {**fixes, **changes}, "cost": price, "result": got[1]}
                    since = 0
        if best and all(f["changes"] != best["changes"] for f in found):
            found.append(best)

    if fixes or (site_note and attempt({})):
        cheapest((), [{}])
    if not found:
        for name, choices in levers.items():
            cheapest((name,), choices)
    if not found and not stages:
        for one, two in combinations([n for n in ("D", "b", "size", "fck", "bars", "supportWidth") if n in levers], 2):
            cheapest((one, two), _around_first_pass(levers[one], levers[two], attempt) if one == "D" else
                     [{**x, **y} for x, y in product(levers[one], levers[two])])
    if not found and not stages and all(levers.get(n) for n in ("D", "b", "fck")):
        # every second width and grade: the last of each is always among them
        cheapest(("D", "b", "fck"), _around_first_pass(levers["D"], [{**x, **y} for x, y in product(levers["b"][::-2][::-1], levers["fck"][::-2][::-1])], attempt))
    for stage in stages or ():
        if len(found) >= enough:
            break
        for names, choices in stage():
            cheapest(names, choices)
    for names, choices in always() if always else ():
        cheapest(names, choices)

    found.sort(key=lambda f: f["cost"])
    if not found and layouts:
        found = [{"cost": None, **f, "changes": {**fixes, **f["changes"]} if f["changes"] else {}} for f in layouts(attempt)]
    try:
        price = cost(inputs, result)
    except Exception:  # the design that fails has no bars that could be priced
        price = None

    def rows(f):
        r = f.get("result")
        out = []
        for k, name in (sizes or {}).items():
            a, b = (x.get(k) if x.get(k) is not None else y.get(k) for x, y in ((result, inputs), (r or {}, {**inputs, **f["changes"]})))
            if a is not None and b is not None and abs(a - b) > 1e-9:
                unit = {"fck": "", "height": " m", "depth": " m", "water": " m", "lx": " m", "span": " m"}.get(k, " mm")
                show = (lambda v: f"M{v:g}") if k == "fck" else (lambda v: f"{round(v, 2):g}{unit}" if v else "none")  # noqa: B023
                out.append([name, show(a), show(b)])
        return out

    options = []
    for f in found[:MAX_OPTIONS]:
        if really:
            f["names"] = really(f["names"], f["changes"])
        whys = []
        after = {(w, k): c for w, k, c in _all_checks(f["result"])} if f.get("result") else {}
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
        if f.get("why"):
            whys.insert(0, {"topic": "layout", "text": f["why"], "before": _numbers({}), "after": None, "name": ""})
        title = f.get("title") or (label(f["changes"], inputs) if f["changes"] else "")
        if site_note and not f.get("title"):
            title = f"{title}, and {site_note[0].lower()}{site_note[1:]}" if title else site_note
        options.append({"title": title, "changes": f["changes"], "cost": None if f["cost"] is None else round(f["cost"], -1), "why": whys,
                        "more": None if f["cost"] is None or price is None else round(f["cost"] - price, -1), "rows": rows(f), "open": [n["text"] for n in outcome(failing, f["changes"])["open"]] if outcome else [],
                        "checks": len(_all_checks(f["result"])) if f.get("result") and f["result"]["verdict"] == "SAFE" else None,
                        "caution": (" ".join(x for x in (f["caution"], site_note and site_note + ".") if x) if f.get("title") else None) or " ".join(caution[n] for n in f["names"] if n in caution) or None})
    changed_layout = bool(found) and found[0]["cost"] is None
    return {
        "outcome": None if options else _ending(failing, hopeless, outcome),
        "problems": [{"text": p["text"], "name": p["where"] + p["check"]["name"], **_numbers(p["check"])} for p in failing],
        "options": options,
        "costNote": "" if changed_layout else cost_note,
        "none": hopeless if not options else (
            "No thickness, concrete or bar size within normal limits makes this pass as it stands. The layout has to change."
            if changed_layout else None),
    }


def _ending(failing, hopeless: str, outcome: Callable | None) -> dict[str, Any]:
    """Why nothing was found: the checks that decide, the kind of end, and what is needed next."""
    said = outcome(failing, {}) if outcome else {"kind": "limit", "open": []}
    return {"kind": said["kind"], "text": hopeless, "governing": [p["where"] + p["check"]["name"] for p in failing[:3]], "needs": [n["text"] for n in said["open"]]}


def _layout(names, changes, result, title, why=None, caution=None) -> dict[str, Any]:
    """One change of layout. `changes` is empty if the form cannot make it."""
    return {"names": names, "changes": changes, "result": result, "title": title, "why": why, "caution": caution}


def _largest(values: list[float], sizes: list[dict[str, Any]], make: Callable, attempt: Callable):
    """The largest value that passes with any of the sizes, as (value,
    changes, result). Smaller values are easier, so the range is halved."""
    def passing(v):
        for size in sizes:
            changes = {**make(v), **size}
            got = attempt(changes)
            if got:
                return v, changes, got[1]
        return None

    low, high, best = 0, len(values) - 1, None
    while low <= high:
        mid = (low + high) // 2
        got = passing(values[mid])
        if got:
            best, low = got, mid + 1
        else:
            high = mid - 1
    return best


def _below(top: float, step: float, bottom: float) -> list[float]:
    """Round values below top, rising."""
    n = math.ceil(top / step - 1e-9) - 1
    return [round(k * step, 3) for k in range(math.ceil(bottom / step - 1e-9), n + 1)]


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


def _beam_cost(inputs: dict[str, Any]) -> Callable:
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

    return cost


def suggest_beam(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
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
    return _suggest(raw, inputs, result, run, levers, fixes, _beam_cost(inputs), lambda c, i: _describe(c, i, names), site_note,
                    _beam_layouts(raw, inputs, deepest), sizes={"span": "Span", "b": "Width", "D": "Depth", "fck": "Concrete", "cover": "Cover", "supportWidth": "Support width"},
                    hopeless="Nothing within normal limits makes this pass. Shorten the span with another beam or column, or reduce "
                             "the load. Bending grows with the square of the span, so a shorter span helps most.")


def _beam_layouts(raw: dict[str, Any], i: dict[str, Any], deepest: float) -> Callable:
    span, loads = i.get("span"), raw.get("loads")
    cantilever = i.get("supportType") == "cantilever"

    def layouts(attempt):
        if not span or not loads or loads.get("analysis"):  # moments typed in directly do not follow the span
            return []
        out = []
        b, D = i["b"], i["D"]
        sizes = [{}] + [{"b": max(b, w), "D": x} for w, x in ((b, _up(D * 1.3)), (300, _up(D * 1.7)), (400, _up(deepest)))
                        if x <= deepest]
        size = lambda c: f", {c['b']:g} x {c['D']:g} mm" if "D" in c else ""  # noqa: E731
        points = loads.get("points") or []
        if cantilever and not points:
            for s in sizes:
                changes = {"supportType": "simply_supported", **s}
                got = attempt(changes)
                if got:
                    out.append(_layout(("lx",), changes, got[1], f"Put a column under the free end{size(changes)}",
                                       "Held at both ends, the same beam bends only a quarter as much and sags far less.",
                                       "The new column needs its own footing."))
                    break
        elif not points:
            for parts, words in ((2, "one more column in the middle"), (3, "two more columns, evenly spaced")):
                for s in sizes:
                    changes = {"span": round(span / parts, 2), **s}
                    got = attempt(changes)
                    if got:
                        out.append(_layout(("lx",), changes, got[1],
                                           f"Add {words}, so each span is {changes['span']:g} m{size(changes)}", None,
                                           "The new columns need their own footings."))
                        break
                if out:
                    break
        reach = max([p["at"] for p in points], default=0.0)
        best = _largest(_below(span, 0.1, max(0.5, reach + 0.1, span * 0.3)), sizes, lambda v: {"span": v}, attempt)
        if best and not (out and best[0] <= out[0]["changes"].get("span", 0)):
            v, changes, r = best
            out.append(_layout(("lx",), changes, r, f"{'Shorten the projection' if cantilever else 'Shorten the span'} from {span:g} to "
                               f"{v:g} m{size(changes)}"))
        live = loads.get("live") or 0
        if live and not points:
            best = _largest(_below(live, 0.5, 0.5), sizes, lambda v: {"loads": {**loads, "live": v}}, attempt)
            if best:
                v, changes, r = best
                changes = {k: x for k, x in changes.items() if k != "loads"} | {"live": v}
                out.append(_layout(("load",), changes, r, f"Limit the live load to {v:g} kN/m{size(changes)}", None,
                                   "Only if the real use of the floor allows it."))
        return out

    return layouts


def _up(x: float, step: int = 50) -> int:
    return int(math.ceil(x / step) * step)


def _slab_cost(i, r):
    from reports.slab_bbs import build_slab_bbs

    area = i["lx"] * (i.get("ly") or 1.0)
    return area * (i["D"] / 1000 * _concrete(i["fck"]) + FORM_RATE) + build_slab_bbs(i, r)["totalWeight"] * STEEL_RATE


def suggest_slab(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    fixes = _durability_fixes(result, inputs)
    levers = {
        "D": [{"D": x} for x in _steps(inputs["D"], 10, min(max(2.5 * inputs["D"], 200), 300))],
        "fck": _grades(inputs, fixes),
        "bars": [{"barDia": x, "distBarDia": y} for x in (8, 10, 12, 16) for y in (8, 10, 12) if y <= x
                 and (x, y) != (inputs["barDia"], inputs["distBarDia"])],
        "supportWidth": [{"supportWidth": x} for x in (230, 300) if x > (inputs.get("supportWidth") or 230)],
    }
    names = {"D": "thickness", "cover": "cover", "supportWidth": "support width", "barDia": "main bars", "distBarDia": "other bars"}
    return _suggest(raw, inputs, result, run, levers, fixes, _slab_cost, lambda c, i: _describe(c, i, names),
                    layouts=_slab_layouts(inputs, run, fixes), sizes={"lx": "Short span", "D": "Thickness", "barDia": "Main bars", "distBarDia": "Other bars", "fck": "Concrete", "cover": "Cover"},
                    hopeless="Nothing within normal limits makes this pass. Shorten the span with another beam, or reduce the load. "
                             "Bending grows with the square of the span, so a shorter span helps most.")


def _slab_layouts(i: dict[str, Any], run: Callable, fixes: dict[str, Any]) -> Callable:
    D, lx, ly, live = i["D"], i["lx"], i.get("ly"), i["liveLoad"]
    bars = [{"barDia": x, "distBarDia": y} for x, y in ((10, 8), (12, 8), (12, 10), (16, 10), (16, 12))]
    thick = lambda t: [{"D": t, **x} for x in ([{}] + bars if t == D else bars)]  # noqa: E731
    deepest = max(D, 300)
    size = lambda c: f", {c['D']:g} mm thick" if c.get("D", D) != D else ""  # noqa: E731

    def cantilever(attempt):
        out = []
        ribs = _cantilever_beams(i, run, fixes)
        if ribs:
            out.append(ribs)
        last = None
        for t in (deepest, D):
            best = _largest(_below(lx, 0.05, 0.5), thick(t), lambda v: {"lx": v}, attempt)
            if best and best[0] != last:
                v, changes, r = best
                last = v
                keep = "" if t != D else f" and keep the {D:g} mm thickness"
                out.append(_layout(("lx",), changes, r, f"Shorten the projection from {lx:g} to {v:g} m{size(changes)}{keep}",
                                   "A balcony slab is held at one edge only, so it bends four times as much as a slab of the same "
                                   "span held at both edges."))
            if t == D == deepest:
                break
        if len(out) < MAX_OPTIONS and live:
            best = _largest(_below(live, 0.5, 1.5), thick(D) + (thick(deepest) if deepest != D else []), lambda v: {"liveLoad": v}, attempt)
            if best:
                out.append(_less_load(best))
        return out

    def _less_load(best):
        v, changes, r = best
        return _layout(("load",), changes, r, f"Limit the live load to {v:g} kN/m²{size(changes)}", None,
                       "Only if the real use of the floor allows it.")

    def panel(attempt):
        out = []
        splits = [("one beam underneath, across the middle of the long span", lx, ly / 2),
                  ("one beam underneath, along the middle of the short span", lx / 2, ly),
                  ("two beams underneath, in thirds of the long span", lx, ly / 3)]
        for words, one, two in splits:
            short, long_ = sorted((round(one, 2), round(two, 2)))
            edges = {"longEdges": max(i.get("longEdges") or 0, 1) if short != round(lx, 2) else i.get("longEdges") or 0,
                     "shortEdges": max(i.get("shortEdges") or 0, 1) if short == round(lx, 2) else i.get("shortEdges") or 0}
            got = next(((c, g) for t in dict.fromkeys((D, min(_up(D * 1.25, 10), deepest), deepest)) for s in thick(t)
                        for c in [{"lx": short, "ly": long_, **edges, **s}] for g in [attempt(c)] if g), None)
            if got:
                changes, (_, r) = got
                out.append(_layout(("lx",), changes, r, f"Add {words}, so each panel is {short:g} x {long_:g} m{size(changes)}", None,
                                   "Design the new beam on the Beam page. Check the headroom below it."))
                break
        if live:
            best = _largest(_below(live, 0.5, 1.5), thick(D) + (thick(deepest) if deepest != D else []), lambda v: {"liveLoad": v}, attempt)
            if best:
                out.append(_less_load(best))
        return out

    return cantilever if i.get("cantilever") else panel


def _cantilever_beams(i: dict[str, Any], run: Callable, fixes: dict[str, Any]) -> dict[str, Any] | None:
    """Beams that project from the building with a thin slab across them. The
    beam and the slab are both designed in full."""
    from service.beam_service import run_design as run_beam

    lx, base = i["lx"], {**i, **fixes}
    for spacing in (3.0, 2.5, 2.0):
        slab = None
        for t, bar in ((125, 8), (125, 10), (150, 10), (175, 10), (200, 12)):
            try:
                _, r = run({**{k: v for k, v in base.items() if k != "cantilever"}, "lx": spacing, "ly": max(2.5 * spacing, lx),
                            "D": t, "barDia": bar, "distBarDia": 8, "longEdges": 1, "shortEdges": 0, "supportWidth": 300})
            except Exception:
                continue
            if r["verdict"] == "SAFE":
                slab = (t, bar)
                break
        if not slab:
            continue
        # The first inner beam carries a little more than its strip (Table 13).
        w = 1.2 * spacing
        for b, depth in ((300, 450), (300, 600), (300, 750), (400, 750), (400, 900), (400, 1050), (500, 1200), (500, 1400), (600, 1500)):
            if depth > lx * 1000 / 3:
                break
            beam = {"b": b, "D": depth, "cover": max(base["cover"], 30), "mainBarDia": 20, "stirrupDia": 10 if depth > 900 else 8,
                    "fck": base["fck"], "fy": base["fy"], "span": lx, "supportType": "cantilever", "supportWidth": 300,
                    "loads": {"dead": (25 * slab[0] / 1000 + i["floorFinish"]) * w, "live": i["liveLoad"] * w}}
            if i.get("exposure"):
                beam["exposure"] = i["exposure"]
            try:
                _, r = run_beam(beam)
            except Exception:
                continue
            if r["verdict"] == "SAFE" or all(f["topic"] == "anchorage" for f in _failing(r)):
                return _layout((), {}, None, f"Keep the {lx:g} m projection, but put beams under it: {b} x {depth} mm every {spacing:g} m, "
                               f"with a {slab[0]} mm slab across them",
                               f"The slab then spans only {spacing:g} m between beams, and a {depth} mm deep beam is far stiffer and "
                               f"stronger than a {i['D']:g} mm slab. This keeps the full projection.",
                               "Both were designed in full as a first size. Design the beam on the Beam page as a cantilever. It pulls "
                               "hard on what holds it: it must run back into a beam or slab behind, and the building must be heavy "
                               "enough not to tip.")
    return None


# ---- Cheaper, and still safe ----

WORTH = 0.06  # a saving below this is not worth a change
_SAVES = {
    "D": "Less concrete and less shuttering. The bars sit closer to the squeezed concrete, so a little more steel does the work, and it still costs less.",
    "b": "Less concrete. The bars still fit side by side with room for the concrete to flow between them.",
    "both": "A smaller section needs less concrete, less shuttering and shorter ties. More of its strength is then used.",
    "bars": "Bars of this size come closer to the steel that is needed, so less is left over.",
    "auto": "The smallest size that the ground and the load allow.",
}


def _economy(raw, inputs, result, run, sets: list[tuple[str, dict[str, Any]]], cost, label, use, crowded, caution: dict[str, str] = _CAUTION) -> dict[str, Any] | None:
    """Cheaper designs that pass every check. sets: (reason, changes) to try.
    use(result): how much of its strength it uses. crowded(inputs, result): too much steel to build easily."""
    if result["verdict"] != "SAFE":
        return None
    try:
        now = cost(inputs, result)
    except Exception:
        return None
    if not now:
        return None
    found = []
    for name, changes in sets:
        try:
            i, r = run({**raw, **changes})
            if r["verdict"] == "SAFE" and not crowded(i, r):
                found.append({"name": name, "changes": changes, "cost": cost(i, r), "use": use(r)})
        except Exception:  # this section cannot be designed
            continue
    found = sorted((f for f in found if f["cost"] < (1 - WORTH) * now), key=lambda f: f["cost"])
    best = found[:1]
    if best:  # and one that changes something else, for when the first does not suit
        best += [f for f in found[1:] if f["name"] != best[0]["name"]][:1] or [f for f in found[1:] if f["changes"].get("D") != best[0]["changes"].get("D")][:1]
    saving = 1 - best[0]["cost"] / now if best else 0.0
    return {
        "level": "much" if saving > 0.2 else "some" if best else "good", "saving": saving, "cost": round(now, -1), "use": use(result), "costNote": COST_NOTE if best else "",
        "options": [{"title": label(f["changes"], inputs), "changes": f["changes"], "cost": round(f["cost"], -1), "saving": 1 - f["cost"] / now, "use": f["use"],
                     "why": _SAVES[f["name"]], "caution": caution.get(f["name"])} for f in best]}


def _down(now: float, step: int, low: float, most: int) -> list[int]:
    first = math.ceil(now / step) * step - step
    return [x for x in range(int(first), int(low) - 1, -step)][:most]


def economy_beam(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    b, D = inputs["b"], inputs["D"]
    narrow = [x for x in (230, 250, 300, 350, 400, 450, 500, 600) if x < b][-2:]
    lower = _down(D, 50, max(200, (inputs.get("span") or 0) * 1000 / 20), 5)
    sets = [("D", {"D": x}) for x in lower] + [("b", {"b": w}) for w in narrow] + [("both", {"b": w, "D": x}) for w in narrow for x in lower[:4]]

    def crowded(i, r):
        both = (r, r.get("supportSection") or {})
        return any((sec.get(k) or {}).get("totalArea", 0) > 0.015 * i["b"] * r["d"] for sec in both for k in ("tensionBars", "topBars"))

    def use(r):
        out = [need / have for sec, need in ((r, (r.get("loads") or {}).get("muSagging") or inputs.get("mu") or 0.0), (r.get("supportSection") or {}, (r.get("supportSection") or {}).get("mu") or 0.0))
               if (have := (sec.get("providedSection") or {}).get("muR"))]
        return max(out, default=0.0)

    names = {"D": "depth", "b": "width"}
    return _economy(raw, inputs, result, run, sets, _beam_cost(inputs), lambda c, i: _describe(c, i, names), use, crowded, caution={})


def economy_slab(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    bars = [(x, y) for x, y in ((8, 8), (10, 8), (12, 8)) if (x, y) != (inputs["barDia"], inputs["distBarDia"])]
    lower = _down(inputs["D"], 10, 100, 5)
    sets = [("D", {"D": x}) for x in lower] + [("bars", {"barDia": x, "distBarDia": y}) for x, y in bars] \
        + [("D", {"D": t, "barDia": x, "distBarDia": y}) for t in lower for x, y in bars[:2]]
    names = {"D": "thickness", "barDia": "main bars", "distBarDia": "other bars"}
    return _economy(raw, inputs, result, run, sets, _slab_cost, lambda c, i: _describe(c, i, names),
                    lambda r: max((s["mu"] / s["muR"] for s in r["strips"] if s.get("muR")), default=0.0), lambda i, r: False, caution={})


def economy_column(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    circ, D = inputs["shape"] == "circ", inputs["D"]
    low = 300 if inputs.get("ductile") else 230
    if circ:
        sets = [("both", {"D": x}) for x in _down(D, 50, low, 5)]
    else:
        b = inputs["b"]
        sets = [("both", {"b": b - s, "D": D - s}) for s in range(50, 251, 50) if min(b, D) - s >= low] + [("D", {"D": x}) for x in _down(D, 50, low, 4)] \
            + [("b", {"b": x}) for x in _down(b, 50, low, 4)]
    names = {"D": "diameter" if circ else "depth", "b": "width"}
    text = "Less concrete, less shuttering and shorter ties. More of the column's strength is then used."
    out = _economy(raw, inputs, result, run, sets, _column_cost, lambda c, i: _describe(c, i, names), lambda r: r["use"],
                   lambda i, r: r["bars"]["pt"] > 2.5, caution={k: "Keep the same size on the floors above, or smaller." for k in ("both", "D", "b")})
    for o in (out or {}).get("options", ()):
        o["why"] = text
    return out


def economy_footing(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    given = [k for k in ("L", "B", "D") if inputs.get(k)]
    if result["verdict"] != "SAFE":
        return None
    if not given:  # the design already looks for the cheapest size
        return {"level": "good", "saving": 0.0, "cost": round(result["cost"], -1), "use": result["soil"]["high"] / inputs["sbc"], "costNote": "", "options": []}
    try:
        _, best = run({**raw, "L": None, "B": None, "D": None})
    except Exception:
        return None
    now = {k: result[k] for k in ("L", "B", "D")}
    names = {"D": "thickness", "L": "length", "B": "width"}
    return _economy(raw, inputs, result, run, [("auto", {k: best[k] for k in ("L", "B", "D")})], _footing_cost, lambda c, i: _describe(c, now, names),
                    lambda r: r["soil"]["high"] / inputs["sbc"], lambda i, r: False, caution={})


def _column_cost(i, r):
    from reports.column_report import build_column_bbs

    around = math.pi * i["D"] if i["shape"] == "circ" else 2 * (i["b"] + i["D"])
    return i["height"] * (r["gross"] / 1e6 * _concrete(i["fck"]) + around / 1000 * FORM_RATE) + build_column_bbs(i, r)["totalWeight"] * STEEL_RATE


def _footing_cost(i, r):
    return r["L"] * r["B"] / 1e6 * r["D"] / 1000 * _concrete(i["fck"]) + 2 * (r["L"] + r["B"]) * r["D"] / 1e6 * FORM_RATE + r["steel"] * STEEL_RATE


def suggest_column(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    circ = inputs["shape"] == "circ"
    D, b = inputs["D"], None if circ else inputs["b"]

    fixes = _durability_fixes(result, inputs)
    levers = {"D": [{"D": x} for x in _steps(D, 50, max(900, 2 * D))], "fck": _grades(inputs, fixes)}
    if not circ:
        levers["b"] = [{"b": x} for x in _steps(b, 50, max(750, 2 * b))]
        # square, or the same amount more each way, in rising area
        both = [{"b": x, "D": x} for x in _steps(max(b, D), 50, 750)] + [{"b": b + s, "D": D + s} for s in range(50, 301, 50)]
        levers["both"] = sorted(both, key=lambda c: c["b"] * c["D"])
    names = {"D": "diameter" if circ else "depth", "b": "width", "cover": "cover"}
    return _suggest(raw, inputs, result, run, levers, fixes, _column_cost, lambda c, i: _describe(c, i, names), patience=2,
                    sizes={**({"D": "Diameter"} if circ else {"b": "Width", "D": "Depth"}), "fck": "Concrete", "cover": "Cover"},
                    caution={"D": "Check that it fits the wall and room layout.", "both": "Check that it fits the wall and room layout.", "b": "Check that it fits the wall and room layout.",
                             "fck": "Only worth it if the columns of the whole floor use this grade."},
                    hopeless="No column up to 900 mm or M40 carries this. Add more columns so each one carries less, or use a wall instead.")


def suggest_footing(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    now = {**inputs, **{k: result[k] for k in ("L", "B", "D")}}

    fixes = _durability_fixes(result, inputs)
    levers: dict[str, list[dict[str, Any]]] = {"fck": _grades(inputs, fixes)}
    given = [k for k in ("L", "B", "D") if inputs.get(k)]
    if "D" in given:
        levers["D"] = [{"D": x} for x in _steps(inputs["D"], 50, min(1500, inputs["depth"] * 1000))]
    if "L" in given or "B" in given or any(f["topic"] == "anchorage" for f in _failing(result)):  # grow in proportion, on a 50 mm grid
        levers["size"] = [{"L": _up(now["L"] + s), "B": _up(now["B"] + s)} for s in range(50, 4001, 50) if max(now["L"], now["B"]) + s <= 6000]
    if not given and any(k in ("shear", "punching", "transfer", "bending") for k in (f["topic"] for f in _failing(result))):
        levers["depth"] = [{"depth": round(x, 2)} for x in (1.0, 1.25, 1.5, 1.75, 2.0) if x > inputs["depth"]]
    names = {"D": "thickness", "L": "length", "B": "width", "cover": "cover"}

    def label(c, i):
        if "depth" in c:
            return f"Go down to {c['depth']:g} m, so there is room for a thicker footing"
        return _describe(c, now, names)

    def outcome(failing, changes):
        ground = any(f["topic"] == "soil" for f in failing) and not changes
        return {"kind": "judgement" if ground else "limit", "open": [
            *([{"text": "A soil engineer can say whether firmer ground lies deeper, or whether to use piles."}] if ground else []),
            *([{"text": "The soil report must confirm the strength of the ground at the new depth."}] if "depth" in changes else [])]}

    return _suggest(raw, inputs, result, run, levers, fixes, _footing_cost, label, patience=3, outcome=outcome,
                    sizes={"L": "Length", "B": "Width", "D": "Thickness", "depth": "Depth in the ground", "fck": "Concrete", "cover": "Cover"},
                    texts={"shear": "Close to the column, the push of the soil would crack it diagonally.",
                           "anchorage": "The bars are too short past the column to grip the concrete."},
                    caution={"size": "Check that it stays inside the plot and clear of the next footing.", "D": "Check the depth of digging.",
                             "depth": "Deeper digging costs more than shown here. Check the soil report for that depth."},
                    hopeless="No single footing up to 6 x 6 m keeps the soil within its limit. Join the footings into a raft, use piles down to firmer ground, or "
                             "add columns so each one carries less. A deeper level with firmer soil may also do: check the soil report.")


# ---------------------------------------------------------------- retaining walls

_WALL_SIZES = ("stem", "base", "B", "toe", "key")
_WALL_NAMES = {"stem": "wall thickness", "base": "base thickness", "B": "base width", "toe": "part in front", "cover": "cover"}


def _wall_cost(i, r):
    return r["cost"]


def _wall_label(result):
    now = {k: result[k] for k in _WALL_SIZES}

    def label(c, i):
        parts = [t for t in (_describe(c, {**i, **now}, _WALL_NAMES) if any(k in c and c[k] != now.get(k) for k in (*_WALL_NAMES, "fck")) else "",) if t]
        if "key" in c and c["key"] != now["key"]:
            parts.append(f"a key {c['key']:g} mm deep under the wall" if c["key"] else "no key")
        if "depth" in c:
            parts.insert(0, f"go down to {c['depth']:g} m")
        if "drain" in c:
            parts.insert(0, "build drains behind the wall")
        text = ", ".join(t[:1].lower() + t[1:] for t in parts)
        return text[:1].upper() + text[1:]
    return label


def _wall_auto(raw, run, sizes=_WALL_SIZES) -> dict[str, Any] | None:
    """The cheapest wall that passes when these sizes are left to the app."""
    try:
        _, best = run({**raw, **{k: None for k in sizes}})
    except Exception:
        return None
    return {k: best[k] for k in _WALL_SIZES} if best["verdict"] == "SAFE" else None


_WALL_LEVER = {"B": "wide", "toe": "toe", "key": "key", "stem": "stem", "base": "wallBase"}
_WALL_ROWS = {"height": "Height held", "depth": "Depth of the base", "stem": "Wall thickness", "base": "Base thickness", "B": "Base width", "toe": "In front of the wall",
              "heel": "Behind the wall", "key": "Key", "fck": "Concrete", "water": "Water designed for"}
_DEPTHS = (1.0, 1.25, 1.5, 2.0, 3.0)


def suggest_wall(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    """The soil, the load, the water that comes and the earthquake are never
    changed. Setting some sizes free and keeping the others lets the design
    itself find the cheapest value of the free ones (retaining_wall._choose)."""
    if result["verdict"] == "SAFE":
        return None
    fixes = _durability_fixes(result, inputs)
    now = {k: int(result[k]) for k in _WALL_SIZES}
    given = any(inputs.get(k) is not None for k in _WALL_SIZES)

    def free(sizes, **more):
        """The cheapest passing wall with only these sizes changed."""
        best = _wall_auto({**raw, **fixes, **more, **now}, run, sizes)
        # sizes the app chose stay its own to choose, so the boxes stay empty
        return [{**more, **(best if given else {})}] if best else []

    drain = [{"drain": "yes"}] if inputs.get("water") and inputs.get("drain") != "yes" else []
    deeper = [{"depth": x} for x in _DEPTHS if x > inputs["depth"]]
    grades = _grades(inputs, fixes)
    every, every_lever = tuple(_WALL_SIZES), tuple(_WALL_LEVER.values())

    def first(names, changes):
        """The first two of these that work with all sizes free, for the cheaper one."""
        out = []
        for c in changes:
            out += free(every, **c)
            if len(out) == 2:
                break
        return names, out

    def singles():
        out = [((_WALL_LEVER[k],), free((k,))) for k in _WALL_SIZES] if given else []
        out += [(("drain",), [{**(now if given else {}), **d}]) for d in drain]
        return out + ([] if given else [first(("deeper",), deeper), first(("fck",), grades)])

    def pairs():
        if not given:
            return [first(("drain", "deeper"), [{**x, **y} for x in drain for y in deeper]), first(("drain", "fck"), [{**x, **y} for x in drain for y in grades]),
                    first(("deeper", "fck"), [{**x, **y} for x in deeper for y in grades[-1:]])]
        out = [((_WALL_LEVER[a], _WALL_LEVER[b]), free((a, b))) for a, b in combinations(_WALL_SIZES, 2)]
        return out + [(("drain", _WALL_LEVER[k]), free((k,), **d)) for d in drain for k in _WALL_SIZES]

    def threes():
        return [(tuple(_WALL_LEVER[k] for k in c), free(c)) for c in combinations(_WALL_SIZES, 3)] if given else []

    def whole():
        if not given:
            return []
        return [(every_lever, free(every)), (every_lever, free(tuple(k for k in every if k != "key"))), (("drain", *every_lever), [c for d in drain for c in free(every, **d)])]

    def ground():
        out = [first(("deeper", *every_lever), deeper), first(("fck", *every_lever), grades)] if given else []
        return out + [first(("drain", "deeper", "fck", *every_lever), [{**x, **y, **z} for x in drain or [{}] for y in deeper for z in grades[-1:]])]

    def outcome(failing, changes):
        out = []
        kind = "limit"
        if raw.get("earth") not in (None, "own"):
            out.append({"text": "The values of the earth are usual ones, not from a soil report. A report can show stronger or weaker ground, and then the sizes change."})
        if any(f["topic"] == "soil" for f in failing) and not changes:
            kind = "judgement"
            out.append({"text": "The ground cannot carry this wall. A soil engineer can say whether to improve it, go deeper or use piles."})
        if raw.get("earth") not in (None, "own") and not changes:
            kind = "missing"
        if inputs.get("zone") and inputs.get("water"):
            out.append({"text": "The extra push of water shaken by an earthquake is not included. An engineer must judge it."})
            kind = "unsupported" if not changes and kind == "limit" else kind
        if changes.get("drain") or (inputs.get("drain") == "yes" and changes):
            out.append({"text": "The drains need filter cloth, an outlet that stays open, and cleaning before every monsoon."})
        if "depth" in changes:
            out.append({"text": "The soil report must confirm the strength of the ground at the new depth."})
        if changes.get("key"):
            out.append({"text": "The key only works against undisturbed ground that is never dug away."})
        return {"kind": kind, "open": out}

    def layouts(attempt):
        best = _largest(_below(inputs["height"], 0.25, max(0.5, inputs["height"] / 3)), [{}], lambda v: {"height": v, **({k: None for k in _WALL_SIZES} if given else {})}, attempt)
        if not best:
            return []
        v, changes, r = best
        changes = {"height": v, **({k: r[k] for k in _WALL_SIZES} if given else {})}
        return [_layout(("lower",), changes, r, f"Hold {v:g} m of earth with this wall instead of {inputs['height']:g} m", None,
                        "Slope the rest of the ground back safely, or hold it with a second wall further back. A second wall close behind would load this one, so an engineer must place it.")]

    def really(names, changes):
        kept = [n for n in names if n not in _WALL_LEVER.values() or any(_WALL_LEVER.get(k) == n and v != now.get(k) for k, v in changes.items())]
        return tuple(sorted(kept, key=lambda n: ("drain", "key", "wide").index(n) if n in ("drain", "key", "wide") else 9))  # the reason that says most first

    return _suggest(raw, inputs, result, run, {}, fixes, _wall_cost, _wall_label(result), patience=2, stages=[singles, pairs, threes, ground], enough=2, always=whole, really=really, layouts=layouts, outcome=outcome,
                    sizes=_WALL_ROWS, cost_note="Costs are rough, for one metre of wall: concrete, steel, shuttering, digging, and gravel with pipes where drains are added.",
                    texts={"soil": "It presses on the ground harder than the ground can safely take, or the heel lifts.", "shear": "Where the wall meets the base, the load would crack it diagonally.",
                           "anchorage": "The bars are too short past the wall to grip the concrete."},
                    caution={"wide": "Check that there is room to dig behind the wall.", "toe": "Check that the base stays inside your plot.",
                             "deeper": "Deeper digging needs its sides held up."},
                    hopeless="No wall of this kind up to 900 mm thick, on a base up to 1200 mm thick and 9 m wide, holds this. Compare the other kinds of wall below. "
                             "Walls held by anchors or piles need an engineer.")


def suggest_wall_kind(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    """For a gravity or counterfort wall. The app chooses all their sizes, so a
    failure means that no size passes: drains, a deeper base, stronger concrete
    or a lower wall are left. Soil, loads and earthquake are never changed."""
    if result["verdict"] == "SAFE":
        return None
    fixes = _durability_fixes(result, inputs)
    drain = [{"drain": "yes"}] if inputs.get("water") and inputs.get("drain") != "yes" else []
    deeper = [{"depth": x} for x in _DEPTHS if x > inputs["depth"]]
    grades = _grades(inputs, fixes)

    def label(c, i):
        parts = (["build drains behind the wall"] if "drain" in c else []) + ([f"go down to {c['depth']:g} m"] if "depth" in c else []) + ([f"use M{c['fck']:g} concrete"] if "fck" in c else []) + \
            ([f"cover of {c['cover']:g} mm"] if "cover" in c else [])
        text = ", ".join(parts)
        return text[:1].upper() + text[1:]

    def singles():
        return [(("drain",), drain), (("deeper",), deeper), (("fck",), grades)]

    def pairs():
        return [(("drain", "deeper"), [{**x, **y} for x in drain for y in deeper]), (("deeper", "fck"), [{**x, **y} for x in deeper for y in grades[-1:]])]

    def layouts(attempt):
        best = _largest(_below(inputs["height"], 0.25, max(0.5, inputs["height"] / 3)), [{}], lambda v: {"height": v}, attempt)
        if not best:
            return []
        v, _, r = best
        return [_layout(("lower",), {"height": v}, r, f"Hold {v:g} m of earth with this wall instead of {inputs['height']:g} m", None, "Slope the rest of the ground back safely, or ask an engineer about a second wall further back.")]

    return _suggest(raw, inputs, result, run, {}, fixes, _wall_cost, label, patience=2, stages=[singles, pairs], enough=2, layouts=layouts,
                    sizes=({"height": "Height held", "depth": "Depth of the base", "top": "Thickness at the top", "front": "Front leans back by", "back": "Grows behind by", "B": "Width at the bottom", "fck": "Concrete", "water": "Water designed for"}
                           if inputs["kind"] == "gravity" else _WALL_ROWS),
                    cost_note="Costs are rough, for one metre of wall.", texts={"soil": "It presses on the ground harder than the ground can safely take, or the back lifts."},
                    caution={"deeper": "Deeper digging needs its sides held up."}, hopeless="No size of this kind of wall holds this. Compare the other kinds below.")


def economy_wall(raw: dict[str, Any], inputs: dict[str, Any], result: dict[str, Any], run: Callable) -> dict[str, Any] | None:
    if result["verdict"] != "SAFE":
        return None

    def use(r):
        return max(r["checks"][k]["required"] / r["checks"][k]["provided"] for k in ("overturning", "sliding"))

    if inputs.get("kind") or all(inputs.get(k) is None for k in _WALL_SIZES):  # the design already looks for the cheapest
        return {"level": "good", "saving": 0.0, "cost": round(result["cost"], -1), "use": use(result), "costNote": "", "options": []}
    best = _wall_auto(raw, run)
    return _economy(raw, inputs, result, run, [("auto", best)] if best else [], _wall_cost, _wall_label(result), use, lambda i, r: False, caution={})
