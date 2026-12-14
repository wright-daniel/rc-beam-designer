"""
api/main.py

Web API for RC Design Suite. Thin layer over the existing, verified design
engine: it validates input, calls the engine, and returns the engine's own
result plus the presentation pieces the desktop app already builds (summary
rows, engineering notes, recommendations, section drawing). It contains no
engineering calculations of its own.

Run locally from the repository root:

    pip install -r requirements.txt
    uvicorn api.main:app --reload

Then open http://localhost:8000/docs for the interactive API docs.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from beam_design import design_beam
from beam_loads import design_beam_from_loads
from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.svg_renderer import render_beam_cross_section
from reports.beam_bbs import bbs_to_xlsx, build_beam_bbs
from reports.beam_calc_steps import build_beam_calc_steps
from reports.beam_pdf import generate_beam_calc_pdf
from ui.notes import build_beam_notes
from ui.recommendations import build_recommendations
from validation import validate_beam_input

API_VERSION = "0.1.0"
ENGINE_VERSION = "1.2.0-dev"
DESIGN_CODE = "IS 456:2000"

app = FastAPI(
    title="RC Design Suite API",
    version=API_VERSION,
    description=(
        "Reinforced concrete member design per IS 456:2000. Preliminary design "
        "tool: results must be checked by a qualified structural engineer."
    ),
)

# The Vite dev server runs on :5173; production serves the built frontend
# from this same app, so no CORS is needed there.
_dev_origins = os.environ.get("RCDS_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _dev_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class BeamLoads(BaseModel):
    """Characteristic (unfactored) uniformly distributed loads on the span, kN/m."""

    dead: float = Field(0, ge=0, description="Dead load excluding the beam's own weight (kN/m)")
    live: float = Field(0, ge=0, description="Live (imposed) load (kN/m)")
    selfWeight: bool = Field(True, description="Add the beam's own weight (25 kN/m³)")
    spanPosition: Optional[Literal["end", "interior"]] = Field(
        None, description="Continuous beams: end span or interior span (IS 456 Tables 12 and 13)")


class BeamInput(BaseModel):
    """Beam design input (rectangular, T or L). Units: mm, N/mm², kN·m, kN, m."""

    b: float = Field(..., gt=0, description="Beam (web) width (mm)", examples=[230])
    D: float = Field(..., gt=0, description="Overall depth (mm)", examples=[450])
    cover: float = Field(..., gt=0, description="Nominal cover to stirrups (mm)", examples=[25])
    mainBarDia: int = Field(..., description="Assumed main bar diameter (mm)", examples=[16])
    fck: int = Field(..., description="Concrete grade fck (N/mm²)", examples=[25])
    fy: int = Field(..., description="Main steel grade fy (N/mm²)", examples=[500])
    mu: Optional[float] = Field(None, gt=0, description="Factored bending moment Mu (kN·m); omit when loads are given",
                                examples=[95])
    vu: Optional[float] = Field(None, ge=0, description="Factored shear Vu (kN); omit to skip shear")
    stirrupDia: Optional[int] = Field(None, description="Stirrup diameter (mm), default 8")
    stirrupLegs: Optional[int] = Field(None, description="Stirrup legs (2, 4 or 6), default 2")
    stirrupFy: Optional[int] = Field(None, description="Stirrup steel grade (N/mm²); capped at 415 in design")
    dPrime: Optional[float] = Field(None, gt=0, description="Cover to compression steel centroid (mm)")
    span: Optional[float] = Field(None, gt=0, description="Effective span (m); omit to skip deflection")
    supportType: Optional[Literal["simply_supported", "continuous", "cantilever"]] = None
    supportWidth: Optional[float] = Field(None, gt=0, description="Support width (mm) for anchorage")
    ductile: Optional[bool] = Field(None, description="Apply IS 13920:2016 ductile detailing (seismic frames)")
    loads: Optional[BeamLoads] = Field(
        None, description="Design from loads: Mu and Vu are worked out from the span and these loads")
    sectionType: Optional[Literal["rectangular", "T", "L"]] = Field(
        None, description="rectangular (default), T or L (slab acts as the compression flange)")
    Df: Optional[float] = Field(None, gt=0, description="Flange (slab) thickness (mm), for T and L beams")
    bf: Optional[float] = Field(None, gt=0, description=(
        "Flange width available (mm): web plus half the clear gap to the next beam on each flanged side. "
        "Optional when span is given; the code width (Cl. 23.1.2) is used and capped by this."))


class ReportMeta(BaseModel):
    """Optional title-block details printed on the report and schedule."""

    project: Optional[str] = Field(None, max_length=120)
    member: Optional[str] = Field(None, max_length=40)
    preparedBy: Optional[str] = Field(None, max_length=80)


class BeamExportRequest(BaseModel):
    beam: BeamInput
    meta: ReportMeta = ReportMeta()


def _clean(value: Any) -> Any:
    """Make the engine's result JSON-safe: NaN/inf become null, tuples lists."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "api": API_VERSION, "engine": ENGINE_VERSION, "code": DESIGN_CODE}


def _run_design(payload: BeamInput) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = payload.model_dump(exclude_none=True)
    loads = inputs.get("loads")
    errors = []
    if loads:
        inputs.pop("mu", None)
        inputs.pop("vu", None)
        if not inputs.get("span"):
            errors.append({"field": "span", "message": "Enter the span to design from loads."})
        if not (loads.get("dead") or loads.get("live") or loads.get("selfWeight", True)):
            errors.append({"field": "loads", "message": "Enter at least one load."})
    elif not inputs.get("mu"):
        errors.append({"field": "mu", "message": "Enter the factored moment Mu, or design from loads."})

    validation = validate_beam_input({**inputs, "mu": inputs.get("mu") or 1})
    errors += [{"field": e.field, "message": e.message} for e in validation.errors]
    if errors:
        raise HTTPException(status_code=422, detail=errors)

    try:
        if loads:
            result = design_beam_from_loads(inputs)
            # Downstream reports read the main section's Mu and Vu from the input.
            inputs["mu"] = (result["loads"]["muHogging"] if result["designSection"].startswith("support")
                            else result["loads"]["muSagging"])
            inputs["vu"] = result["loads"]["designShear"]
        else:
            result = design_beam(inputs)
    except (ValueError, ZeroDivisionError) as exc:  # engine refuses the section
        raise HTTPException(status_code=422, detail=[{"field": None, "message": str(exc)}])
    return inputs, result


@app.post("/api/beam/design")
def beam_design(payload: BeamInput) -> dict[str, Any]:
    inputs, result = _run_design(payload)

    try:
        svg = render_beam_cross_section(build_beam_drawing_context(inputs, result))
    except DrawingContextError:
        svg = None

    return _clean({
        "meta": {"engine": ENGINE_VERSION, "code": DESIGN_CODE},
        "input": inputs,
        "result": result,
        "steps": build_beam_calc_steps(inputs, result),
        "bbs": build_beam_bbs(inputs, result),
        "notes": [{"category": c, "text": t} for c, t in build_beam_notes(result)],
        "recommendations": build_recommendations(result),
        "svg": svg,
    })


def _safe_name(meta: ReportMeta) -> str:
    raw = meta.member or "beam"
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in raw)[:40] or "beam"


@app.post("/api/beam/report.pdf")
def beam_report(req: BeamExportRequest) -> Response:
    inputs, result = _run_design(req.beam)
    pdf = generate_beam_calc_pdf(inputs, result, req.meta.model_dump(exclude_none=True))
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{_safe_name(req.meta)}-calculation.pdf"'},
    )


@app.post("/api/beam/bbs.xlsx")
def beam_bbs(req: BeamExportRequest) -> Response:
    inputs, result = _run_design(req.beam)
    meta = req.meta.model_dump(exclude_none=True)
    bbs = build_beam_bbs(inputs, result, meta.get("member") or "B1")
    if bbs is None:
        raise HTTPException(
            status_code=422,
            detail=[{"field": "span", "message": "Enter the span to generate a bar bending schedule."}],
        )
    return Response(
        content=bbs_to_xlsx(bbs, meta),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{_safe_name(req.meta)}-BBS.xlsx"'},
    )


# Serve the built React app (web/dist) when it exists, so one process can
# host both the API and the page in production.
_dist = Path(__file__).resolve().parent.parent / "web" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
