"""
bar_detail.py

Where the bars of a designed beam or column stop and how its stirrups or ties are
spread, in mm, for the drawings on the page, in the PDF and in the CAD file. The
same rules as the bar bending schedules in reports/.
"""

from __future__ import annotations

import math
from typing import Any

from beam_loads import support_bar_extension
from database import get_development_length


def _up(v: float, step: int) -> int:
    return int(math.ceil(v / step - 1e-9) * step)


def beam_detail(i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any]:
    """over: how far the extra top bars run past a support's face, None without any. ld: length in which the thickest bar grips.
    usual, close: spacing of the stirrups, and [length, spacing] of the close ones at both ends."""
    sup, ductile, shear = r.get("supportSection"), r.get("ductile"), r.get("shear") or {}
    layers = [x for sel in (r.get("tensionBars"), (sup or {}).get("topBars")) for x in (sel or {}).get("layers") or []]
    over = [support_bar_extension(i, r.get("loads"), x["diameter"]) for x in ((sup or {}).get("topBars") or {}).get("layers") or []] if i.get("span") else []
    return {"over": _up(max(over), 10) if over else None, "ld": _up(get_development_length(i["fck"], i["fy"], max((x["diameter"] for x in layers), default=12)), 10),
            "legs": i.get("stirrupLegs") or shear.get("legs") or 2, "link": i.get("stirrupDia") or shear.get("stirrupDia") or 8,
            "usual": ductile["midSpacing"] if ductile else shear.get("spacingAdopted"), "close": [ductile["endZoneLength"], ductile["endSpacing"]] if ductile else None}


def column_detail(i: dict[str, Any], r: dict[str, Any]) -> dict[str, Any] | None:
    """lap: overlap of the bars of two storeys. close: as above, at the top and the bottom of a storey."""
    t, bars = r.get("ties") or {}, r.get("bars")
    if not bars or not t.get("spacing"):
        return None
    ends = t.get("confining")
    lap = max(get_development_length(i["fck"], i["fy"], bars["dia"]), 30 * bars["dia"])
    return {"lap": _up(lap, 10), "link": t["dia"], "usual": t["spacing"], "close": [_up(ends["length"], 50), ends["spacing"]] if ends and ends["spacing"] > 0 else None}
