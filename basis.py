"""
basis.py

What a building design rests on: every value that decides it and where it came
from, and the edition of each standard with what is still to be confirmed.
Nothing is worked out here; the values are those the design used.
"""

from __future__ import annotations

from typing import Any

import bearing
import borehole
import building
import earthquake as quake
import frame
import foundations
import joints
import stand
import wind

FROM = {"report": "Soil report", "input": "Your input", "worked": "Worked out", "code": "Indian Standard", "assumed": "Assumed by the app"}
SOIL, STRUCTURE = "soil engineer", "structural engineer"
ZONES = {"II": "II (low)", "III": "III (moderate)", "IV": "IV (high)", "V": "V (very high)"}

# (what it is used for, standard, edition with amendments, status, what the app takes from it, what it leaves out).
# checked: the rules used were compared with the printed standard. partly: so were they, but an important part of the
# rules is not worked out. confirm: something in it still needs an engineer. None of them is followed in full.
CODES = [
    ("Concrete parts", "IS 456", "2000, amendments 1 to 5", "partly", "Bending, shear, twist, columns, footings, cracks, movement, bar lengths and spacing, slab table 26.",
     "BIS lists a sixth amendment (2024) that was not compared. Fire and very harsh surroundings are not worked out."),
    ("Earthquake forces and movement", "IS 1893 (Part 1)", "2016, amendments 1 and 2", "partly", "Zones, spectra, both methods, load cases with up and down shaking, twisting, movement, uneven shapes.",
     "Floors that bend in their own plane, brick walls as stiffness, and soil that turns liquid (only a warning)."),
    ("Earthquake detailing", "IS 13920", "2016, amendments 1 and 2", "checked", "Beams, columns, joints and lift walls of concrete.", "Flat slabs and precast parts."),
    ("Weights of materials", "IS 875 (Part 1)", "2026", "checked", "Concrete, brick and block walls, plaster.", "Floor finishes are a usual value, not a sum of your layers."),
    ("People and furniture", "IS 875 (Part 2)", "1987", "checked", "Floors, roofs, stairs and balconies.", "Single heavy loads such as a safe, and a push on the railing. The load on columns is not lowered for many floors, which is on the safe side."),
    ("Wind", "IS 875 (Part 3)", "2015", "partly", "Speeds of towns, height, ground, cyclone coast, size and the push on the whole building.",
     "The printed copy held no amendments. Hills, gusts on slender buildings, windows and light roofs are not worked out."),
    ("Safe pressure of soil", "IS 6403 and IS 1904", "1981 (amendments 1 and 2) and 2021", "partly", "Strength of the layers and limits of sinking.", "The safety factor, loads at a slant and beside a slope are for a soil engineer. Footings of the neighbours are not known to the app."),
    ("Soil tests", "IS 1892", "2021", "partly", "How many boreholes and how deep for this building.", "How the tests are done is the soil laboratory's work."),
    ("Digging the pit", "IS 3764", "1992", "partly", "Sides deeper than 1.5 m, machines and piles of earth beside the pit, footings of the neighbours.", "The boards and struts themselves are not designed. Swelling and bursting of the bottom follow common practice, not this standard."),
    ("Water in the pit", "IS 9759", "1981", "partly", "Which way of pumping suits the soil.", "The number of wells and the size of the pumps are not worked out."),
    ("Sinking", "IS 8009 (Parts 1 and 2)", "1976 and 1980", "confirm", "Sinking of footings, rafts and pile groups.", "The stiffness of clay and sand from the N value is an estimate."),
    ("Piles", "IS 2911 (Part 1/Sec 2)", "2010", "confirm", "Strength of bored piles in the layers.", "A load test on site must confirm it."),
]
STATUS = {"checked": "Compared with the print", "partly": "Compared, partly used", "confirm": "To confirm"}


def rows(b: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    """b: the building as entered. r: the loads of its design."""
    out: list[dict[str, Any]] = []

    def add(group, what, value, source, note="", ask=None):
        out.append({"group": group, "what": what, "value": value, "from": source, "note": note, "ask": ask})

    ground, sway = r["ground"], r["frame"]["sway"]
    typed = lambda *names: "input" if all(b.get(k) is not None for k in names) else "assumed"  # noqa: E731

    name, live = building.USES[b["use"]]
    add("Loads", "People and furniture on the floors", f"{live:g} kN/m² ({name.lower()})", "code", "IS 875 (Part 2) Table 1, for the use you chose.")
    add("Loads", "People on the roof", f"{building.ROOF_LIVE:g} kN/m²", "code", "IS 875 (Part 2) Table 2, a roof people can walk on.")
    add("Loads", "Floor finish, and finish with waterproofing on the roof", f"{building.FINISH:g} and {building.ROOF_FINISH:g} kN/m²", "assumed", "Thick stone, or a garden on the roof, weighs more.", STRUCTURE)
    add("Loads", "Weight of reinforced concrete", f"{building.CONCRETE:g} kN/m³", "code", "IS 456 Cl. 19.2.1, and within the range of IS 875 (Part 1).")
    kind, density, out_mm, in_mm = building.WALLS[b["walls"]]
    if density:
        add("Loads", "Outer walls", f"{kind.lower()}, {b.get('wallOut') or out_mm:g} mm", typed("wallOut"), f"{density:g} kN/m³ and plaster on both faces. Doors and windows are not taken off.")
        inner = b.get("inner") or "beams"
        how = {"beams": "on every inner beam", "none": "none, an open hall", "usual": "a usual number, spread over the floors", "many": "many, spread over the floors"}.get(inner) or f"{float(inner):g} m of wall for each m² of floor"
        add("Loads", "Inner walls", how if inner == "none" else f"{b.get('wallIn') or in_mm:g} mm, {how}", "input" if b.get("inner") else "assumed", "" if inner == "none" else "Weight only. Walls are never counted as strength.")
    add("Loads", "Wall round the roof", f"{r['parapet']:g} m high", "assumed")
    if r["balconies"]:
        add("Loads", "Balconies", f"{building.balcony_live(b, 1.0)[0]:g} kN/m² and a railing of {building.RAILING:g} kN/m", "code", "IS 875 (Part 2) Table 1 for the people, or 1.5 kN/m along the edge if that is worse. The railing is assumed. Each balcony is also shaken up and down (IS 1893 Cl. 7.12.2.2).")

    for key, what, usual, mark in (("fck", "Concrete", building.FCK, "M"), ("fy", "Steel", building.FY, "Fe")):
        add("Materials", what, f"{mark}{b.get(key) or usual:g}", typed(key), "The bars must stretch at least 14.5% before they break: order a grade marked D, such as Fe 500D (IS 13920 Cl. 5.3)." if key == "fy" and b["zone"] != "II" else "")
    add("Materials", "Concrete over the bars", f"slabs 20, beams {joints.BEAM_COVER}, columns {joints.COVER}, footings 50 mm", "assumed", "For ordinary surroundings (IS 456 Table 16). Near the sea or in harsh soil it must be more.", STRUCTURE)

    source = {"report": "report", "own": "input", "layers": "worked", "assumed": "assumed"}[ground["source"]]
    add("Loads", "Columns that get shorter under the weight", "counted, floor by floor", "assumed",
        "Every floor is taken as made level when it is cast. Walls and finishes come when the frame stands. Each part is designed for the worse of with and without it. "
        "Concrete that keeps giving way for years is taken to change columns and beams alike. The small lean of an uneven building under its own weight is left out.", STRUCTURE)
    add("Soil", "Safe soil pressure", f"{ground['sbc']:g} kN/m²", source, ground["why"] or (("Taken as the whole pressure, with the footing and the soil on it. " if source in ("report", "own") else "") + "Typed as the value of a soil report." if source == "report" else "Entered without a soil report."), None if source == "report" else SOIL)
    add("Soil", "Kind of soil", ground["name"], "input" if ground["kind"] not in (None, "unknown") else "assumed", "", None if ground["kind"] not in (None, "unknown") else SOIL)
    wet = borehole.highest(b)
    add("Soil", "Water in the ground", f"{wet:g} m deep" if wet is not None else "not given", "input" if wet is not None else "assumed", "" if wet is not None else "Taken as below the footings.", None if wet is not None else SOIL)
    add("Soil", "Underside of the footings", f"{r['footDepth']:g} m below the ground", typed("footDepth"), f"On {foundations.BED * 1000:.0f} mm of plain concrete.")
    if ground["source"] == "layers":
        add("Soil", "Safety factor on the strength of the soil", f"{bearing.SAFETY:g}", "assumed", "2.5 to 3 is usual. IS 6403 gives no number.", SOIL)
    if r.get("piles"):
        given = b.get("pileSafe") is not None
        add("Soil", "Load one pile can carry", f"{b['pileSafe']:g} kN" if given else "from the soil values here", "input" if given else "worked", "A load test on site must confirm it.", SOIL)
    add("Soil", "Feet of the columns", "on soil that gives way a little" if b.get("feet") == "soil" else "held firmly", "input" if b.get("feet") == "soil" else "assumed",
        f"Springs of {frame.STIFF_SOIL:g} times the safe pressure, once half and once twice as stiff." if b.get("feet") == "soil" else "The view \"If the soil gives way\" shows what changes.", SOIL if b.get("feet") == "soil" else None)
    add("Soil", "Friction under the footings", f"{stand.friction(b):g}", "assumed", "For the kind of soil. Used for sliding of the footings and of the whole building.", SOIL)

    ductile = b["zone"] != "II"
    add("Earthquake and wind", "Earthquake zone", ZONES[b["zone"]], "input", f"Zone factor {quake.ZONE_FACTOR[b['zone']]:g}, IS 1893 Table 3.")
    add("Earthquake and wind", "Soil class in an earthquake", ground["soil"], "worked" if b["soil"] == "auto" else "input", "From the kind of soil or the layers." if b["soil"] == "auto" else "", SOIL if b["soil"] == "auto" else None)
    add("Earthquake and wind", "Importance", f"{r['importance']:g}", "code", "IS 1893 Table 8, for the use of the building.")
    add("Earthquake and wind", "Force lowered because the bars can stretch", f"{quake.RESPONSE_REDUCTION if ductile else frame.ORDINARY:g} times", "code",
        "IS 1893 Table 9, for a frame " + ("built with the close ties and stirrups of IS 13920. Without them on site, this does not hold." if ductile else "without earthquake detailing, which zone II allows."), STRUCTURE)
    if any(m.get("slant") for m in r["beams"]):
        add("Earthquake and wind", "Twist in the slanted beams", "all they can take before they crack" if ductile else "from the slab on one side", "assumed",
            "IS 456 Cl. 41.1 lets such twist be left out. Here it is designed for. The twist that cracks a beam is by ACI 318.", STRUCTURE)
    add("Earthquake and wind", "Cracked concrete", f"beams {frame.BEAM_CRACKED:.0%}, columns {frame.COLUMN_CRACKED:.0%} of their full stiffness", "code", "IS 1893 Cl. 6.4.3.")
    blow = sway["wind"]
    add("Earthquake and wind", "Wind speed", f"{blow['basic']:g} m/s", "assumed" if blow["assumed"] else "input", "No place was given." if blow["assumed"] else "", STRUCTURE if blow["assumed"] else None)
    add("Earthquake and wind", "Shape of the land", f"{wind.SITES[blow['site']].lower()}, flat", "input", "On a hill the wind is stronger.")
    return out


def look(b: dict[str, Any], r: dict[str, Any]) -> dict[str, Any]:
    piled = bool(r.get("piles"))
    codes = [{"what": a, "code": c, "edition": e, "status": s, "note": n, "left": x} for a, c, e, s, n, x in CODES if piled or a != "Piles"]
    return {"rows": rows(b, r), "codes": codes}
