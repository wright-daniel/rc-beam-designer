"""
service/wall_service.py

Retaining wall requests (plain dicts, as the web page sends them) to the
design response and the Excel schedule, in the shape of column_footing_service.py.
"""

from __future__ import annotations

from typing import Any

from drawing.retaining_wall import render_wall
from reports.beam_bbs import bbs_to_xlsx
from reports.wall_report import build_wall_bbs, build_wall_calc_steps
from retaining_wall import design_wall, validate
from service.beam_service import _strip_none
from service.column_footing_service import _checked, _response
from suggestions import economy_wall, suggest_wall


def run_wall(request: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = _checked("wall", request, validate)
    return inputs, design_wall(inputs)


def wall_response(request: dict[str, Any]) -> dict[str, Any]:
    i, r = run_wall(request)
    notes = [("Soil", "The strength, weight and slope angle of the soil must come from a soil report."),
             ("Drainage", "Put a layer of gravel behind the wall and 75 to 100 mm weep holes 1.5 m apart, just above the ground in front. "
                          + (f"The wall is designed for the {r['water']:.2f} m of water the drains leave, not for a dry wall. Put filter cloth around the gravel, slope the pipes "
                             "down to the front, close the ground above with 300 mm of clay, and clean the holes before every monsoon." if i.get("water") and i.get("drain") == "yes" else
                             "The wall is designed for the water you entered." if i.get("water") else "This design counts on it: water trapped behind the wall can more than double the push.")),
             ("Building it", "Fill behind the wall only when the concrete is strong, in thin layers, and keep heavy machines away from it. Leave a joint through the wall every 20 to 30 m.")]
    if r["key"]:
        notes.append(("Building it", "Cast the key straight against undisturbed ground, and never dig away the earth in front of the wall."))
    if r["earthquake"]:
        notes.append(("Earthquake", "Half the zone factor is used sideways, for a wall that can move a little. An engineer must confirm it for a wall that cannot move or that people depend on."))
    if r["earthquake"] and i.get("water"):
        notes.append(("Earthquake", "The extra push of shaking water is not included."))
    notes.append(("Not covered", "Sloping ground or a building close behind the wall, basement walls held at the top, a slide of the whole hillside, and how far the top leans."))
    return _response(i, r, build_wall_calc_steps(i, r), build_wall_bbs(i, r), notes, suggest_wall(request, i, r, run_wall), economy_wall(request, i, r, run_wall), render_wall(i, r))


def wall_xlsx(request: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    i, r = run_wall(request)
    meta = _strip_none(meta or {})
    return bbs_to_xlsx(build_wall_bbs(i, r, meta.get("member") or "W1"), meta)
