"""
service/slab_service.py

Turns a slab request (plain dict, as the web page sends it) into the design
response and the Excel schedule. Same shape as service/beam_service.py.
"""

from __future__ import annotations

from typing import Any

from drawing.slab_section import render_slab_section
from reports.beam_bbs import bbs_to_xlsx
from reports.slab_bbs import build_slab_bbs
from reports.slab_calc_steps import build_slab_calc_steps
from crack_width import advice
from service.beam_service import DESIGN_CODE, ENGINE_VERSION, InputError, _first_per_field, _strip_none, clean
from load_path import from_slab
from limits import range_errors
from slab_panel import design_slab_panel, validate
from suggestions import economy_slab, suggest_slab


def run_design(slab: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = _strip_none(dict(slab))
    errors = validate(inputs) + range_errors("slab", inputs)
    if errors:
        raise InputError(_first_per_field(errors))
    return inputs, design_slab_panel(inputs)


def _notes(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, str]]:
    notes = []
    c = r["coefficients"] or {}
    crack = r.get("crack")
    if crack and crack["advised"] < crack["width"] <= crack["limit"]:
        notes.append(("Cracks", advice(crack)))
    if c.get("table") == "Tables 12 and 13":
        notes.append(("Assumption", "The span and support moments hold for three or more spans that differ by not more than 15%, "
                                    "with an even load."))
    if c.get("table") == "Table 26":
        notes.append(("Assumption", "Corners must be held down by walls above or by beams cast with the slab."))
        if c.get("case") != 1:
            notes.append(("Assumption", "If the slab next door is much smaller or larger, its edge moment differs. Use the larger."))
    if r["kind"] == "cantilever":
        notes.append(("Safety", "Check that the building behind the support is heavy enough to stop the slab tipping, keep the "
                                "props in place until the concrete is strong, and make sure workers do not push the top bars down."))
    if r["kind"] == "one-way" and i.get("shortEdges"):
        notes.append(("Detailing", "Put minimum steel on top over the short edges that carry on, about 0.3 of the short span to each "
                                   "side."))
    notes.append(("Not covered", "Walls or heavy equipment standing directly on the slab, holes, flat slabs on columns without beams, "
                                 "and fire rating. Check these separately."))
    return [{"category": a, "text": t} for a, t in notes]


def design_response(slab: dict[str, Any]) -> dict[str, Any]:
    inputs, result = run_design(slab)
    return clean({
        "meta": {"engine": ENGINE_VERSION, "code": DESIGN_CODE},
        "input": inputs,
        "result": result,
        "steps": build_slab_calc_steps(inputs, result),
        "bbs": build_slab_bbs(inputs, result),
        "notes": _notes(inputs, result),
        "recommendations": [],
        "suggestions": suggest_slab(slab, inputs, result, run_design),
        "economy": economy_slab(slab, inputs, result, run_design),
        "passOn": from_slab(inputs, result),
        "svg": render_slab_section(inputs, result),
    })


def bbs_xlsx(slab: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    inputs, result = run_design(slab)
    meta = _strip_none(meta or {})
    return bbs_to_xlsx(build_slab_bbs(inputs, result, meta.get("member") or "S1"), meta)
