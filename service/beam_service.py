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

from beam_design import design_beam
from beam_loads import design_beam_from_loads
from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.svg_renderer import render_beam_cross_section
from reports.beam_bbs import bbs_to_xlsx, build_beam_bbs
from reports.beam_calc_steps import build_beam_calc_steps
from ui.notes import build_beam_notes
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
        if not (loads.get("dead") or loads.get("live") or loads.get("points") or loads.get("selfWeight", True)):
            errors.append({"field": "loads", "message": "Enter at least one load."})
    elif not inputs.get("mu"):
        errors.append({"field": "mu", "message": "Enter the factored moment Mu, or design from loads."})

    validation = validate_beam_input({**inputs, "mu": inputs.get("mu") or 1})
    errors += [{"field": e.field, "message": e.message} for e in validation.errors]
    if errors:
        raise InputError(errors)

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
        svg = render_beam_cross_section(build_beam_drawing_context(inputs, result))
    except DrawingContextError:
        svg = None
    return clean({
        "meta": {"engine": ENGINE_VERSION, "code": DESIGN_CODE},
        "input": inputs,
        "result": result,
        "steps": build_beam_calc_steps(inputs, result),
        "bbs": build_beam_bbs(inputs, result),
        "notes": [{"category": c, "text": t} for c, t in build_beam_notes(result)],
        "recommendations": build_recommendations(result),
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
