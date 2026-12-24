"""
service/beam_service.py

One place that turns a beam request (plain dict, as the web page sends it)
into the design response and the PDF / Excel exports. Used by api/main.py
(FastAPI) and by the in-browser build, where it runs under Pyodide. It has
no web framework imports.
"""

from __future__ import annotations

import math
from typing import Any

from bar_detail import beam_detail
from beam_design import design_beam
from beam_loads import design_beam_from_loads
from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.svg_renderer import render_beam_cross_section
from limits import range_errors
from reports.beam_bbs import bbs_to_xlsx, build_beam_bbs
from reports.beam_calc_steps import build_beam_calc_steps
from ui.notes import build_beam_notes
from load_path import from_beam
from suggestions import economy_beam, suggest_beam
from ui.recommendations import build_recommendations
from validation import validate_beam_input

ENGINE_VERSION = "1.2.0-dev"
DESIGN_CODE = "IS 456:2000"


class InputError(Exception):
    """Input the engine cannot design. errors: [{field, message}]."""

    def __init__(self, errors: list[dict[str, Any]]):
        super().__init__("; ".join(e["message"] for e in errors))
        self.errors = errors


def clean(value: Any) -> Any:
    """JSON-safe copy: NaN/inf become None, tuples lists."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def _strip_none(d: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in d.items():
        if v is None:
            continue
        out[k] = _strip_none(v) if isinstance(v, dict) else v
    return out


# Results of a frame analysis, and the fields of the beam page that take them.
FRAME_FIELDS = {"sagging": "frSag", "hogging": "frHog", "shear": "frV", "gravitySagging": "frSagG", "gravityHogging": "frHogG", "gravityShear": "frVG",
                "reach": "frReach", "me": "frMe"}
_EQ_FIELDS = {"storeys": "eqStoreys", "storeyHeight": "eqStoreyHeight", "bays": "eqBays", "frameSpacing": "eqFrameSpacing",
              "floorWeight": "eqFloorWeight"}


def _range_errors(inputs: dict[str, Any]) -> list[dict[str, Any]]:
    loads = inputs.get("loads") or {}
    errors = range_errors("beam", {**inputs, **{k: loads.get(k) for k in ("dead", "live", "torsion")}})
    for n, p in enumerate(loads.get("points") or [], start=1):
        errors += [{"field": "points", "message": f"Point load {n}: {e['message'].lower()}"} for e in range_errors(
            "beam", p, {"dead": "pointDead", "live": "pointLive"})]
    if loads.get("analysis"):
        if inputs.get("supportType") != "continuous":
            errors.append({"field": "supportType", "message": "Moments from a frame analysis are for a beam joined to its columns. Choose Continuous."})
        errors += range_errors("beam", loads["analysis"], FRAME_FIELDS)
    eq = loads.get("earthquake")
    if eq:
        if not inputs.get("ductile"):
            errors.append({"field": "ductile", "message": "Earthquake moments need IS 13920 ductile detailing."})
        if inputs.get("supportType") != "continuous":
            errors.append({"field": "supportType", "message": "A beam in an earthquake frame is joined to its columns. "
                                                              "Choose Continuous."})
        fields = {"moment": "eqMoment"} if eq["mode"] == "given" else _EQ_FIELDS
        errors += [{"field": key, "message": "Enter a value"} for name, key in fields.items() if eq.get(name) is None]
        errors += range_errors("beam", eq, fields)
    return errors


def _first_per_field(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One message beside each field; point loads can have several."""
    seen, out = set(), []
    for e in errors:
        if e["field"] in seen and e["field"] not in (None, "points"):
            continue
        seen.add(e["field"])
        out.append(e)
    return out


def run_design(beam: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and design. Returns (inputs as used, engine result)."""
    inputs = _strip_none(dict(beam))
    loads = inputs.get("loads")
    errors: list[dict[str, Any]] = []
    if loads:
        loads.setdefault("selfWeight", True)
        inputs.pop("mu", None)
        inputs.pop("vu", None)
        inputs.pop("tu", None)
        if not inputs.get("span"):
            errors.append({"field": "span", "message": "Enter the span to design from loads."})
        if loads.get("earthquake"):
            loads["earthquake"] = {"mode": "estimate", "zone": "III", "soil": "medium", "importance": 1.0, **loads["earthquake"]}
        if not (loads.get("dead") or loads.get("live") or loads.get("points") or loads.get("selfWeight", True)):
            errors.append({"field": "loads", "message": "Enter at least one load."})
    elif not inputs.get("mu"):
        errors.append({"field": "mu", "message": "Enter the factored moment Mu, or design from loads."})

    validation = validate_beam_input({**inputs, "mu": inputs.get("mu") or 1})
    errors += [{"field": e.field, "message": e.message} for e in validation.errors]
    errors += _range_errors(inputs)
    if errors:
        raise InputError(_first_per_field(errors))

    try:
        if loads:
            result = design_beam_from_loads(inputs)
            # Downstream reports read the main section's Mu and Vu from the input.
            inputs["mu"] = (result["loads"]["muHogging"] if result["designSection"].startswith("support")
                            else result["loads"]["muSagging"])
            inputs["vu"] = result["loads"]["designShear"]
            if result["loads"].get("tu"):
                inputs["tu"] = result["loads"]["tu"]
        else:
            result = design_beam(inputs)
    except (ValueError, ZeroDivisionError) as exc:  # engine refuses the section
        raise InputError([{"field": None, "message": str(exc)}])
    return inputs, result


def design_response(beam: dict[str, Any]) -> dict[str, Any]:
    inputs, result = run_design(beam)
    try:
        if not (result.get("tensionBars") or {}).get("fits"):
            raise DrawingContextError("no bar arrangement to draw")
        svg = render_beam_cross_section(build_beam_drawing_context(inputs, result))
    except DrawingContextError:
        svg = None
    return clean({"detail": beam_detail(inputs, result), 
        "meta": {"engine": ENGINE_VERSION, "code": DESIGN_CODE},
        "input": inputs,
        "result": result,
        "steps": build_beam_calc_steps(inputs, result),
        "bbs": build_beam_bbs(inputs, result),
        "notes": [{"category": c, "text": t} for c, t in build_beam_notes(result)],
        "recommendations": build_recommendations(result),
        "suggestions": suggest_beam(beam, inputs, result, run_design),
        "economy": economy_beam(beam, inputs, result, run_design),
        "passOn": from_beam(inputs, result),
        "svg": svg,
    })


def report_pdf(beam: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    from reports.beam_pdf import generate_beam_calc_pdf

    inputs, result = run_design(beam)
    return generate_beam_calc_pdf(inputs, result, _strip_none(meta or {}))


def bbs_xlsx(beam: dict[str, Any], meta: dict[str, Any] | None = None) -> bytes:
    inputs, result = run_design(beam)
    meta = _strip_none(meta or {})
    bbs = build_beam_bbs(inputs, result, meta.get("member") or "B1")
    if bbs is None:
        raise InputError([{"field": "span", "message": "Enter the span to generate a bar bending schedule."}])
    return bbs_to_xlsx(bbs, meta)


def safe_name(meta: dict[str, Any] | None) -> str:
    raw = (meta or {}).get("member") or "beam"
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in raw)[:40] or "beam"
