"""
service/column_footing_service.py

Column and footing requests (plain dicts, as the web page sends them) to the
design response and the Excel schedule, in the shape of slab_service.py.
"""

from __future__ import annotations

from typing import Any

from bar_detail import column_detail
from column_design_rc import design_column, validate as validate_column
from drawing.column_footing import render_column, render_footing
from footing_pad import design_footing, validate as validate_footing
from load_path import from_column
from limits import range_errors
from reports.beam_bbs import bbs_to_xlsx
from reports.column_report import build_column_bbs, build_column_calc_steps
from reports.footing_report import build_footing_bbs, build_footing_calc_steps
from service.beam_service import DESIGN_CODE, ENGINE_VERSION, InputError, _first_per_field, _strip_none, clean
from suggestions import economy_column, economy_footing, suggest_column, suggest_footing

_EQ_FIELDS = {"eqAxial": "axial", "eqMx": "mx", "eqMy": "my", "eqMxWith": "mxWith", "eqMyWith": "myWith", "eqStoreys": "storeys", "eqStoreyHeight": "storeyHeight", "eqBays": "bays",
              "eqFrameSpacing": "frameSpacing", "eqFloorWeight": "floorWeight", "eqBeamSpan": "beamSpan"}


def _checked(member: str, request: dict[str, Any], validate) -> dict[str, Any]:
    inputs = _strip_none(dict(request))
    eq = inputs.get("earthquake")
    if eq:
        inputs["earthquake"] = eq = _strip_none(dict(eq))
    flat = {**inputs, **{field: (eq or {}).get(k) for field, k in _EQ_FIELDS.items()}}
    errors = range_errors(member, flat) + validate(inputs)
    if errors:
        raise InputError(_first_per_field(errors))
    return inputs


def run_column(request: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = _checked("column", request, validate_column)
    return inputs, design_column(inputs)


def run_footing(request: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = _checked("footing", request, validate_footing)
    return inputs, design_footing(inputs)


def _response(inputs, result, steps, bbs, notes, suggestions, economy, svg, pass_on=None) -> dict[str, Any]:
    return clean({"meta": {"engine": ENGINE_VERSION, "code": DESIGN_CODE}, "input": inputs, "result": result, "steps": steps, "bbs": bbs,
                  "notes": [{"category": a, "text": t} for a, t in notes], "recommendations": [], "suggestions": suggestions, "economy": economy, "svg": svg, "passOn": pass_on})


def column_response(request: dict[str, Any]) -> dict[str, Any]:
    i, r = run_column(request)
    eq = r["earthquake"]
    notes = [("Assumption", "The larger end moment is taken over the full height, which is on the safe side.")]
    if eq and eq["source"] == "estimate":
        notes.append(("Earthquake", "The forces are an estimate for the ground floor of a regular building, taken the same in both directions. An engineer must "
                                    "confirm them with a frame analysis."))
    if eq:
        notes.append(("Earthquake", ("The full earthquake along one side comes together with 30% along the other (IS 1893 Cl. 6.3.2.2)." if eq["both"] else
                                    "The earthquake acts along one side at a time. That is only for regular buildings with frames square to each other.")))
    if i["ends"] == "sway":
        notes.append(("Assumption", "1.2 is for a frame that can move sideways with stiff beams. With weak beams the effective height is larger."))
    if i.get("ductile") and not i.get("beamStrength"):
        notes.append(("Earthquake", "Shear is based on the column's own bending strength, the most it can ever feel. Enter the beam strengths for a lighter design."))
    if i.get("ductile"):
        notes.append(("Detailing", "Carry the closer ties through the beam joint and at least 300 mm into the footing. Lap bars only in the middle half of the height."))
    notes.append(("Not covered", "Walls joined to the column, fire rating, and the beam-column joint itself."))
    return {"detail": clean(column_detail(i, r)),
            **_response(i, r, build_column_calc_steps(i, r), build_column_bbs(i, r), notes, suggest_column(request, i, r, run_column), economy_column(request, i, r, run_column),
                        render_column(i, r), from_column(i, r))}


def footing_response(request: dict[str, Any]) -> dict[str, Any]:
    i, r = run_footing(request)
    t = r["transfer"]
    notes = [("Soil", "The safe bearing capacity must come from a soil report. The whole pressure, with the footing and earth above, is kept within it, which is on the safe side."),
             ("Detailing", f"Bend the column bars at the bottom, with a leg of at least {t['leg']:.0f} mm resting on the mesh.")]
    if i.get("earthquake"):
        notes.append(("Earthquake", "The soil limit is not raised for earthquakes and no edge may lift. IS 1893 allows more on some soils; an engineer can decide."))
    notes.append(("Not covered", "Settlement, ground water, sliding, footings at a boundary wall, footings shared by two columns, rafts and piles."))
    return _response(i, r, build_footing_calc_steps(i, r), build_footing_bbs(i, r), notes, suggest_footing(request, i, r, run_footing),
                     economy_footing(request, i, r, run_footing), render_footing(i, r))


def column_xlsx(request: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    i, r = run_column(request)
    meta = _strip_none(meta or {})
    bbs = build_column_bbs(i, r, meta.get("member") or "C1")
    if not bbs:
        raise InputError([{"field": "D", "message": "No bars fit this column, so there is no schedule."}])
    return bbs_to_xlsx(bbs, meta)


def footing_xlsx(request: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    i, r = run_footing(request)
    meta = _strip_none(meta or {})
    return bbs_to_xlsx(build_footing_bbs(i, r, meta.get("member") or "F1"), meta)
