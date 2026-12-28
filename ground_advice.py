"""
ground_advice.py

What decides the foundation, how to dig for it, and where every soil value came
from. It only reads the finished design; it changes nothing in it.

- factors: the things that decide the kind of foundation, with what was found.
- digging: the sides of the pit, water, the bottom of the pit and the ground of
  the neighbours.
    Sides: deeper than 1.5 m they are held up, or sloped (IS 3764:1992 Cl. 5.1.1).
    Bottom in clay: 5.14 cu over the weight of the soil beside it and 10 kN/m2 of
    things standing there; 1.5 is wanted. 5.14 is for a long pit, the lowest.
    Clay over wet sand or gravel: the weight of the clay left over the push of the
    water below it; 1.2 is wanted. Water is taken to push as high as it was found.
    Machines and lorries stay the depth of the pit away (Cl. 9.1).
    No pit goes under a footing that stands beside it (Cl. 4.1.3). The app does not
    know the footings of the neighbours, so it looks at the plot line.
    How to keep water out: IS 9759:1981, sumps in clay and gravel, wells around the pit in sand.
- trace: every value of every layer: typed, worked out from what, or missing, and
  what it is used for.

state: "ok", "look" something to do or watch, "bad" not allowed so, "open" not known.
"""

from __future__ import annotations

import math
from typing import Any

import bearing
import borehole
import foundations
import ground_view
import settle

STAND = 1.5  # m that sides may stand upright, IS 3764
BESIDE = 10.0  # kN/m2 on the ground beside the pit
HEAVE, BLOW = 1.5, 1.2
WATER = 9.81
RAIN = 1.0  # m that water may rise in the rains before it must be looked at


def _row(what: str, state: str, text: str, clause: str = "") -> dict[str, str]:
    return {"what": what, "state": state, "text": text, "clause": clause}


def _gaps(feet: list[dict[str, Any]]) -> float | None:
    """The least clear distance between two footings, m. Under 0 they overlap."""
    boxes = [(f["at"][0] - f["size"][0] / 2, f["at"][1] - f["size"][1] / 2, f["at"][0] + f["size"][0] / 2, f["at"][1] + f["size"][1] / 2) for f in feet]
    out = []
    for k, a in enumerate(boxes):
        for c in boxes[k + 1:]:
            x, y = max(a[0], c[0]) - min(a[2], c[2]), max(a[1], c[1]) - min(a[3], c[3])
            out.append(math.hypot(x, y) if x > 0 and y > 0 else max(x, y))
    return min(out, default=None)


def factors(b: dict[str, Any], r: dict[str, Any], feet: list[dict[str, Any]]) -> list[dict[str, str]]:
    bores, water, deep = borehole.every(b), borehole.highest(b), r["footDepth"]
    ground, sink, look = r["ground"], r["settle"], r["bearing"]
    out = []
    loads = sorted((c["footing"]["dead"] + c["footing"]["live"], c["id"]) for c in r["columns"])
    if loads:
        (low, a), (high, z) = loads[0], loads[-1]
        uneven = high > 3 * low
        out.append(_row("Loads of the columns", "look" if uneven else "ok", f"From {low:.0f} kN at {a} to {high:.0f} kN at {z}, without safety factors." + (" The large difference makes the columns sink unevenly on footings of their own." if uneven else "")))
    whose = {"report": "from your soil report", "own": "that you typed", "assumed": "assumed by the app", "layers": "worked out from the layers"}[ground["source"]]
    text = f"{ground['sbc']:g} kN/m², {whose}."
    if look["over"]:
        text += f" The layers allow less under {len(look['over'])} of the footings."
    out.append(_row("Safe pressure of the soil", "bad" if look["over"] else "open" if ground["source"] in ("assumed", "own") else "look" if ground["source"] == "layers" else "ok", text, "IS 6403, IS 1904"))
    used = ground_view.cover(b, r)
    out.append(_row("Room for footings", "look" if used > 0.5 else "ok", f"At this pressure footings need about {100 * used:.0f}% of the ground under the building."))
    if len(feet) > 1 and (gap := _gaps(feet)) is not None:
        out.append(_row("Space between the footings", "bad" if gap < -0.005 else "look" if gap < 0.3 else "ok", f"The closest two overlap by {-gap:.2f} m." if gap < -0.005 else f"The closest two are {max(gap, 0):.2f} m apart." + (" There is hardly room to work between them." if gap < 0.3 else "")))
    if sink["state"] == "none":
        given = sink["given"]
        out.append(_row("How much it sinks", "look" if given else "open", f"Your soil report expects {given:g} mm. The app cannot check it without the layers." if given else "Not known. It needs the soil layers, or the figure of a soil report.", "IS 8009, IS 1904"))
        out.append(_row("Uneven sinking", "open", "Not known, for the same reason.", "IS 1904 Table 1"))
    else:
        over = sink["high"] > sink["limit"]
        out.append(_row("How much it sinks", "bad" if over else "open" if sink["short"] else "ok", f"{'At least ' if sink['short'] else ''}{sink['low']}{'' if sink['low'] == sink['high'] else ' to ' + str(sink['high'])} mm; {sink['limit']} mm is allowed." + (" Part of the ground could not be counted." if sink["short"] else ""), "IS 8009, IS 1904"))
        if d := sink["apart"]:
            n = sum(p["state"] != "ok" for p in sink["pairs"])
            out.append(_row("Uneven sinking", "ok" if d["ok"] else "bad" if d["sure"] else "open", f"{d['a']} and {d['b']} differ most: {d['mm']} mm, {d['limit']:g} mm is allowed." + (f" {n} pairs of columns are over the limit or not sure." if n > 1 else ""), "IS 1904 Table 1"))
        elif feet and feet[0]["slab"]:
            out.append(_row("Uneven sinking", "look", "One stiff slab evens it out. How much the slab tilts and bends is not worked out."))
    bed = deep + foundations.BED
    out.append(_row("Ground water", "open" if water is None else "look" if water < bed + RAIN else "ok", "Its depth is not given." if water is None else f"At {water:g} m, and the pit goes down to {bed:.2f} m." + (" Water makes the soil weaker and the digging harder." if water < bed + RAIN else "")))
    differ = r["groundView"]["differ"]
    out.append(_row("How even the soil is", "open" if len(bores) < 2 else "look" if differ else "ok",
                    " ".join(differ) if differ else f"The {len(bores)} boreholes found much the same soil under the footings." if len(bores) > 1 else "One borehole cannot show whether the soil changes across the plot." if bores else "Not known without boreholes."))
    out.append(_row("Neighbours", *_beside(r, feet, bed)))
    return out


def _beside(r: dict[str, Any], feet: list[dict[str, Any]], bed: float) -> tuple[str, str, str]:
    """How near the pit comes to the plot line."""
    lines = [(v, k) for k, v in enumerate(r.get("plot") or []) if v is not None]
    if not lines or not feet:
        return "open", "No plot line is given, so the app cannot tell how near the pit comes to other buildings.", "IS 3764 Cl. 4.1.3"
    edge = foundations.BED_LIP
    near = min(min(f["at"][k % 2] - f["size"][k % 2] / 2 - v if k < 2 else v - f["at"][k % 2] - f["size"][k % 2] / 2 for f in feet) - edge for v, k in lines)
    near = max(near, 0.0)
    if near >= bed:
        return "ok", f"The pit stays {near:.1f} m from the plot line, more than its depth.", "IS 3764 Cl. 4.1.3"
    return "look", (f"The pit comes to {near:.1f} m from the plot line and is {bed:.2f} m deep. " if near > 0.05 else f"The pit reaches the plot line and is {bed:.2f} m deep. ") + \
        "Find out how deep the footings next door go before digging. If the pit goes lower than they do, their soil must be held up first, and the pit dug in short pieces.", "IS 3764 Cl. 4.1.3"


def _bottom(known, water: float | None, bed: float, name: str) -> list[dict[str, str]]:
    """Whether the bottom of the pit holds, in one borehole."""
    here, out = borehole.at(known, bed), []
    if here is None:
        return [_row("Bottom of the pit", "open", f"{name} does not reach the bottom of the pit.")]
    above = bearing._over(known, bed) + BESIDE
    if here["kind"] in borehole.CLAY:
        if here["cu"] is None:
            out.append(_row("Bottom of the pit", "open", f"{name}: the clay there has no shear strength, so whether it swells up into the pit is not known."))
        else:
            safe = bearing.NC * here["cu"] / above
            out.append(_row("Bottom of the pit", "ok" if safe >= HEAVE else "bad", f"{name}: the clay is {safe:.1f} times safe against swelling up into the pit; {HEAVE:g} is wanted." + ("" if safe >= HEAVE else " Dig in short pieces, or hold the sides with sheets driven deeper. An engineer must plan it.")))
        under = next((x for x in known if x["top"] >= here["bottom"] - 1e-9 and x["kind"] not in borehole.CLAY and x["kind"] != "rock"), None)
        if under and water is not None and water < under["top"]:
            push = WATER * (under["top"] - water)
            held = sum((x["unit"] or borehole.USUAL) * max(min(x["bottom"], under["top"]) - max(x["top"], bed), 0.0) for x in known)
            if held < BLOW * push:
                out.append(_row("Water under the clay", "bad", f"{name}: the clay left under the pit weighs {held:.0f} kN/m², and water in the {borehole.KINDS[under['kind']].lower()} below it can push up with {push:.0f}. The bottom can burst. The water there must be lowered first.", "IS 9759"))
    elif water is not None and water < bed and here["kind"] in borehole.SAND and here["kind"] != "gravel":
        out.append(_row("Bottom of the pit", "look", f"{name}: water rising through {borehole.KINDS[here['kind']].lower()} turns it loose. Lower the water to below the bottom before digging the last part, not by pumping from the pit itself.", "IS 9759 Cl. 9"))
    return out


def digging(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]], feet: list[dict[str, Any]]) -> list[dict[str, str]]:
    bores, water = borehole.every(b), borehole.highest(b)
    bed = r["footDepth"] + foundations.BED
    lift = max((p["low"] for p in parts if p["kind"] == "lift" and p.get("low")), default=0.0)
    down = max(bed, lift)
    where = f"{down:.2f} m deep" + (", under the lift" if lift > bed else "")
    loose = sorted({borehole.KINDS[x["kind"]].lower() for o in bores for x in o["rows"] if x["top"] < down and x["kind"] in borehole.WEAK})
    if down > STAND:
        sides = _row("Sides of the pit", "look", f"The pit is {where}. Deeper than {STAND:g} m, its sides must be held up with boards and struts, or cut back to a slope that an engineer accepts." + (f" The {' and '.join(loose)} there can slide sooner." if loose else ""), "IS 3764 Cl. 5.1.1")
    else:
        sides = _row("Sides of the pit", "look" if loose or not bores else "ok", f"The pit is {where}. Up to {STAND:g} m the sides may stand upright in firm soil" + (f", but there is {' and '.join(loose)} here, so hold them up." if loose else "." if bores else ". The soil is not known here, so look at it while digging."), "IS 3764 Cl. 5.1.2 note 2")
    out = [sides]
    if water is None:
        out.append(_row("Water in the pit", "open", "The depth of the ground water is not given. Ask for it in the driest month and in the rains."))
    elif water < down:
        soils = {x["kind"] for o in bores if (x := borehole.at(o["rows"], down - 0.01))}
        if not bores:
            way = "How to pump it out depends on the soil."
        elif soils & {"sand", "looseSand", "silt"}:
            way = "In sand or silt, pump from small wells around the pit, so that the water falls below its bottom."
        elif "gravel" in soils:
            way = "In gravel a lot of water comes in. A trial of the pumping shows how large the pumps must be."
        else:
            way = "Pumping from a small sump in a corner of the pit is usually enough here."
        out.append(_row("Water in the pit", "look", f"Water stands {down - water:.2f} m above the bottom of the pit. {way} Pump until the earth is put back.", "IS 9759"))
        soft = sorted({borehole.KINDS[x["kind"]].lower() for o in bores for x in o["rows"] if x["bottom"] > water and x["top"] < down + 5 and x["kind"] in ("softClay", "looseSand", "blackCotton", "fill")})
        if soft:
            out.append(_row("Ground around the pit", "look", f"Lowering the water lets the {' and '.join(soft)} around the pit sink, and with it what stands there. Watch the buildings next door for cracks.", "IS 9759"))
    elif water < down + RAIN:
        out.append(_row("Water in the pit", "look", f"The water was found {water - down:.2f} m below the bottom of the pit. In the rains it can rise into it. Have a pump ready."))
    else:
        out.append(_row("Water in the pit", "ok", f"The water was found {water - down:.1f} m below the bottom of the pit. It may stand higher in the rains."))
    if not bores:
        out.append(_row("Bottom of the pit", "open", "Not known without the soil layers."))
    found = [x for o in bores for x in _bottom(o["rows"], water, down, o["name"])]
    order = ("bad", "open", "look", "ok")
    for what in dict.fromkeys(x["what"] for x in found):  # the worst borehole speaks for all
        out.append(min((x for x in found if x["what"] == what), key=lambda x: order.index(x["state"])))
    out.append(_row("Neighbours", *_beside(r, feet, down)))
    out.append(_row("Beside the pit", "look", f"Keep machines and lorries at least {down if down <= 6 else 6:.1f} m from its edge, and nothing piled up near it.", "IS 3764 Cl. 8.2 and 9.1"))
    return out


def trace(b: dict[str, Any], r: dict[str, Any], feet: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """how: "report" typed from the soil report, "worked" from other values, "assumed", "missing"."""
    out, water, deep = [], borehole.highest(b), r["footDepth"]
    decides = {(x["bore"], x["layer"]) for x in r["bearing"]["rows"]}
    reach = max((deep + settle.REACH * min(f["size"]) if "n" not in f else deep + f["length"] + settle.REACH * min(f["group"]) for f in feet), default=deep)
    piled = any("n" in f for f in feet)
    carries = max((deep + bearing.DEEP * min(f["size"]) for f in feet), default=deep)
    for o in borehole.every(b):
        for k, (x, fixed) in enumerate(zip(o["rows"], ground_view.corrected(o["rows"], water)), 1):
            sinks = x["bottom"] > deep and x["top"] < reach and x["kind"] != "rock"
            bears = "safe pressure, decides it" if (o["name"], k) in decides else "safe pressure" if x["bottom"] > deep and x["top"] < carries and not piled else ""
            uses = lambda *names: ", ".join(n for n in names if n) or "nothing here"  # noqa: E731
            pile = "piles" if piled and x["bottom"] > deep else ""
            rows: list[tuple[str, str, str, str, str]] = []
            clay, sand = x["kind"] in borehole.CLAY, x["kind"] in borehole.SAND
            if x["n"] is not None:
                rows.append(("N-value", f"{x['n']:g}", "report", "Standard penetration test, IS 2131", uses("sinking" if sinks and sand else "", pile if x["by"] == "n" else "", "corrected N" if fixed is not None and sand else "")))
            elif sand:
                rows.append(("N-value", "", "missing", "", "sinking cannot be counted here" if sinks else "nothing here"))
            if sand and fixed is not None:
                rows.append(("Corrected N", f"{fixed:g}", "worked", "From N, the soil above and the water (IS 2131)", uses(bears if x["phi"] is None else "", "sinking" if sinks else "", "earthquake")))
            if clay or x["cu"] is not None:
                rows.append(("Shear strength", f"{x['cu']:g} kN/m²", "report", "The report says by which test", uses(bears, "sinking" if sinks and clay else "", pile if x["by"] == "cu" else "")) if x["cu"] is not None
                            else ("Shear strength", "", "missing", "", "safe pressure cannot be worked out" if bears else "nothing here"))
            if sand and x["phi"] is not None:
                rows.append(("Friction angle", f"{x['phi']:g}°", "report", "The report says by which test", uses(bears, pile if x["by"] == "phi" else "")))
            elif sand and x["cu"] is None and (angle := bearing._angle(x, fixed)) is not None:
                rows.append(("Friction angle", f"{angle:.1f}°", "worked", f"Read from the {'corrected ' if fixed is not None else ''}N (IS 6403 Fig. 1)", uses(bears)))
            if clay:
                rows.append(("Squeeze mv", f"{x['mv']:g} m²/MN", "report", "Consolidation test", uses("slow sinking" if sinks else "")) if x["mv"] is not None
                            else ("Squeeze mv", "", "missing", "", "slow sinking is not counted" if sinks else "nothing here"))
            if x["kind"] != "rock":
                rows.append(("Unit weight", f"{x['unit']:g} kN/m³", "report", "Density test", "weight of the soil above") if x["unit"] is not None else ("Unit weight", f"{borehole.USUAL:g} kN/m³", "assumed", "A usual value, because none is given", "weight of the soil above"))
            out += [{"bore": o["name"], "layer": k, "top": x["top"], "bottom": x["bottom"], "kind": x["kind"], "what": w, "value": v, "how": h, "note": note, "use": use} for w, v, h, note, use in rows]
    return out


def look(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    feet = settle._feet(r, parts)
    return {"factors": factors(b, r, feet), "digging": digging(b, r, parts, feet), "trace": trace(b, r, feet)}
