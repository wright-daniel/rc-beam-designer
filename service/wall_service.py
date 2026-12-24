"""
service/wall_service.py

Retaining wall requests (plain dicts, as the web page sends them) to the
design response and the Excel schedule, in the shape of column_footing_service.py.
Three kinds of wall, each with its own engine: retaining_wall.py (cantilever),
gravity_wall.py and counterfort_wall.py.
"""

from __future__ import annotations

from typing import Any

from counterfort_wall import design_counterfort
from drawing.retaining_wall import render_wall
from drawing.wall_kinds import render_counterfort, render_gravity
from gravity_wall import design_gravity
from reports.beam_bbs import bbs_to_xlsx
from reports.wall_report import build_wall_bbs, build_wall_calc_steps
from retaining_wall import clean_strip, design_wall, validate
from service.beam_service import _strip_none
from service.column_footing_service import _checked, _response, clean
from suggestions import economy_wall, suggest_wall, suggest_wall_kind

DESIGN = {"cantilever": design_wall, "gravity": design_gravity, "counterfort": design_counterfort}
NAMES = {"cantilever": "Cantilever wall", "gravity": "Gravity wall", "counterfort": "Counterfort wall"}
SIZES = ("stem", "base", "B", "toe", "key")
LIMITS = {
    "cantilever": "The usual choice up to about 6 m. Needs bars, shuttering on both sides and room to dig for the base.",
    "gravity": "Simple to build, without bars, but it takes the most concrete and room. Best for low walls.",
    "counterfort": "Thin slabs held by ribs in the earth. Pays off for tall walls, but the shuttering is harder and filling between the ribs is slow.",
}


def run_wall(request: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = clean_strip(_checked("wall", request, validate))
    return inputs, DESIGN[inputs.get("kind") or "cantilever"](inputs)


def wall_response(request: dict[str, Any]) -> dict[str, Any]:
    i, r = run_wall(request)
    kind = i.get("kind") or "cantilever"
    drained = i.get("water") and i.get("drain") == "yes"
    notes = [("Soil", "The strength, weight and slope angle of the soil must come from a soil report."),
             ("Drainage", "Put a layer of gravel behind the wall and 75 to 100 mm weep holes 1.5 m apart, just above the ground in front. "
                          + (f"The wall is designed for the {r['water']:.2f} m of water the drains leave, not for a dry wall. Put filter cloth around the gravel, slope the pipes "
                             "down to the front, close the ground above with 300 mm of clay, and clean the holes before every monsoon." if drained else
                             "The wall is designed for the water you entered." if i.get("water") else "This design counts on it: water trapped behind the wall can more than double the push.")),
             ("Building it", "Fill behind the wall only when the concrete is strong, in thin layers, and keep heavy machines away from it. "
                             + ("Leave a gap through the wall every 5 to 7 m: it has no bars against cracks." if kind == "gravity" else "Leave a joint through the wall every 20 to 30 m."))]
    if r.get("blocked"):
        b = r["blocked"]
        notes.append(("Drainage", f"If the drains block, the safety falls to {b['over']:.2f} against tipping and {b['slide']:.2f} against sliding. " +
                      ("The wall could then move or fall over, so cleaning is not optional." if b["falls"] else "It would still stand, but with less margin than the code asks." if not b["stands"] else "It still has the margin the code asks.")))
    if i.get("slope"):
        notes.append(("Drainage", "Catch the rain running down the slope in a lined drain along the top of the wall, before it soaks in behind."))
    if r.get("key"):
        notes.append(("Building it", "Cast the key straight against undisturbed ground, and never dig away the earth in front of the wall."))
    if r["earthquake"]:
        notes.append(("Earthquake", "Half the zone factor is used sideways, for a wall that can move a little. An engineer must confirm it for a wall that cannot move or that people depend on."))
    if r["earthquake"] and i.get("water"):
        notes.append(("Earthquake", "The extra push of shaking water is not included."))
    if i.get("strip"):
        notes.append(("Assumption", "The strip of load is taken to run along the whole wall. A single heavy wheel or a building close behind needs an engineer."))
    if kind == "counterfort":
        notes.append(("Assumption", "The slabs are taken as running over many ribs. The last spacing at each end of the wall bends more: make it about a quarter shorter, or let an engineer design it."))
    notes.append(("Not covered", "Basement walls held at the top, a slide of the whole hillside, how much the ground sinks, and how far the top leans."))
    advice = suggest_wall(request, i, r, run_wall) if kind == "cantilever" else suggest_wall_kind(request, i, r, run_wall)
    economy = economy_wall(request, i, r, run_wall)
    svg = {"cantilever": render_wall, "gravity": render_gravity, "counterfort": render_counterfort}[kind](i, r)
    return {**_response(i, r, build_wall_calc_steps(i, r), build_wall_bbs(i, r), notes, advice, economy, svg), "ground": ground_checks(i, r)}


def ground_checks(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, str]]:
    """Everything a retaining wall needs checked, and what was not done here."""
    c = r["checks"]
    done = lambda k: "ok" if c[k]["status"] == "SAFE" else "fails"  # noqa: E731
    dry = not i.get("water")
    rows = [("Tipping over", done("overturning"), f"{c['overturning']['provided']:.2f} times, at least {c['overturning']['required']:.2f}."),
            ("Sliding", done("sliding"), f"{c['sliding']['provided']:.2f} times, at least {c['sliding']['required']:.2f}."),
            ("Pressure on the ground", done("soilPressure"), f"{r['pressure']['high']:.0f} of {i['sbc']:.0f} kN/m². " + ("The strength is one you typed. It must come from a soil report." if i.get("earth") == "own" else "The earth values are usual ones, not measured.")),
            ("Water behind the wall", "assumed" if dry or i.get("drain") == "yes" else "ok", "None is counted. That is only true if water can never collect there." if dry else
             f"Designed for {r['water']:.2f} m" + (f" of the {i['water']:g} m that can come. The rest depends on clean drains." if i.get("drain") == "yes" else ", with no help from drains.")),
            ("Earthquake", "ok" if i.get("zone") else "open", f"Zone {i['zone']} is included in all of the above." if i.get("zone") else "Left out. Choose your zone to include it."),
            ("Slide of the whole hillside", "open", "Not worked out. A soil engineer must check it" + (", above all here, with sloping ground behind." if i.get("slope") else " for walls over about 6 m, on slopes or on soft clay." if i["height"] <= 6 else ": this wall is tall enough to need it.")),
            ("Sinking of the ground", "open", "Not worked out. The soil report must say how much this pressure makes the ground sink.")]
    return [{"name": a, "state": b, "text": t} for a, b, t in rows]


def compare_response(request: dict[str, Any]) -> dict[str, Any]:
    """The three kinds for the same ground, each at its cheapest size."""
    rows = []
    for kind in DESIGN:
        i, r = run_wall({**request, **{k: None for k in SIZES}, "kind": None if kind == "cantilever" else kind})
        size = f"{r['top']:g} mm at the top, {r['B']:g} mm at the bottom" if kind == "gravity" else f"wall {r['stem']:g} mm, base {r['B']:g} × {r['base']:g} mm" + (f", key {r['key']:g} mm" if r["key"] else "") + \
            (f", ribs {r['rib']:g} mm every {r['span'] / 1000:g} m" if kind == "counterfort" else "")
        rows.append({"kind": kind, "name": NAMES[kind], "size": size, "concrete": r["concrete"], "steel": r["steel"], "dig": r["dig"], "cost": round(r["cost"], -1), "passes": r["verdict"] == "SAFE",
                     "fails": [g["label"] for g in r["verdictBreakdown"] if g["status"] == "UNSAFE"], "limit": LIMITS[kind]})
    good = [x for x in rows if x["passes"]]
    best = min(good, key=lambda x: x["cost"])["kind"] if good else None
    return clean({"rows": rows, "best": best})


def wall_xlsx(request: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    i, r = run_wall(request)
    meta = _strip_none(meta or {})
    return bbs_to_xlsx(build_wall_bbs(i, r, meta.get("member") or "W1"), meta)
