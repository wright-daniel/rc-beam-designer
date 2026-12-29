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

import os
from pathlib import Path
from typing import Annotated, Any, Literal, Optional, Union

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from service import beam_service, building_service, column_footing_service, slab_service, wall_service
from service.beam_service import DESIGN_CODE, ENGINE_VERSION, InputError

API_VERSION = "0.1.0"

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


class PointLoad(BaseModel):
    """A load at one spot, such as another beam resting on this one (unfactored, kN)."""

    dead: float = Field(0, ge=0, description="Dead load (kN)")
    live: float = Field(0, ge=0, description="Live load (kN)")
    at: float = Field(..., gt=0, description="Distance from the left support (m); from the support for a cantilever, "
                                             "from the outer support for an end span")


class Earthquake(BaseModel):
    """Earthquake moment at the beam ends: from a frame analysis, or estimated for a regular building."""

    mode: Literal["given", "estimate"] = "estimate"
    moment: Optional[float] = Field(None, gt=0, description="given: unfactored moment at each beam end (kN·m)")
    zone: Literal["II", "III", "IV", "V"] = "III"
    soil: Literal["hard", "medium", "soft"] = "medium"
    importance: float = Field(1.0, ge=1, le=1.5)
    storeys: Optional[int] = Field(None, ge=1)
    storeyHeight: Optional[float] = Field(None, gt=0, description="m")
    bays: Optional[int] = Field(None, ge=1, description="Spans in the frame, all as long as this beam")
    frameSpacing: Optional[float] = Field(None, gt=0, description="Gap between frames (m)")
    floorWeight: Optional[float] = Field(None, gt=0, description="Average weight of a floor with walls and frame (kN/m²)")


class FrameResult(BaseModel):
    """The largest factored forces in the beam from a frame analysis (kN·m, kN), all combinations and with 1.5 (DL + LL) alone."""

    sagging: float = Field(..., gt=0)
    hogging: float = Field(..., gt=0, description="At the face of the support")
    shear: float = Field(..., gt=0)
    gravitySagging: float = Field(..., gt=0)
    gravityHogging: float = Field(..., gt=0)
    gravityShear: float = Field(..., gt=0)
    reach: Optional[float] = Field(None, ge=0, description="How far from the support hogging needs top bars (m)")
    me: float = Field(0, ge=0, description="Unfactored earthquake moment at the beam ends")


class BeamLoads(BaseModel):
    """Characteristic (unfactored) uniformly distributed loads on the span, kN/m."""

    dead: float = Field(0, ge=0, description="Dead load excluding the beam's own weight (kN/m)")
    live: float = Field(0, ge=0, description="Live (imposed) load (kN/m)")
    torsion: float = Field(0, ge=0, description="Twisting moment spread along the beam (kN·m per metre, unfactored)")
    earthquake: Optional[Earthquake] = Field(None, description="Add earthquake moments (continuous, ductile beams)")
    analysis: Optional[FrameResult] = Field(None, description="Moments and shear from a frame analysis, for a continuous beam, instead of IS 456 Tables 12 and 13")
    points: list[PointLoad] = Field([], max_length=6, description="Point loads on the span")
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
    tu: Optional[float] = Field(None, ge=0, description="Factored twisting moment Tu (kN·m), IS 456 Cl. 41; needs Vu")
    stirrupDia: Optional[int] = Field(None, description="Stirrup diameter (mm), default 8")
    maxBarDia: Optional[int] = Field(None, description="Largest main bar to choose (mm): 12 to 32. A slim column needs thin beam bars, IS 13920 Cl. 7.1")
    stirrupLegs: Optional[int] = Field(None, description="Stirrup legs (2, 4 or 6), default 2")
    stirrupFy: Optional[int] = Field(None, description="Stirrup steel grade (N/mm²); capped at 415 in design")
    dPrime: Optional[float] = Field(None, gt=0, description="Cover to compression steel centroid (mm)")
    span: Optional[float] = Field(None, gt=0, description="Effective span (m); omit to skip deflection")
    supportType: Optional[Literal["simply_supported", "continuous", "cantilever"]] = None
    supportWidth: Optional[float] = Field(None, gt=0, description="Support width (mm) for anchorage")
    ductile: Optional[bool] = Field(None, description="Apply IS 13920:2016 ductile detailing (seismic frames)")
    exposure: Optional[Literal["mild", "moderate", "severe", "very_severe", "extreme"]] = Field(
        None, description="Exposure (IS 456 Table 3); checks cover and concrete grade. Omit to skip")
    loads: Optional[BeamLoads] = Field(
        None, description="Design from loads: Mu and Vu are worked out from the span and these loads")
    sectionType: Optional[Literal["rectangular", "T", "L"]] = Field(
        None, description="rectangular (default), T or L (slab acts as the compression flange)")
    Df: Optional[float] = Field(None, gt=0, description="Flange (slab) thickness (mm), for T and L beams")
    bf: Optional[float] = Field(None, gt=0, description=(
        "Flange width available (mm): web plus half the clear gap to the next beam on each flanged side. "
        "Optional when span is given; the code width (Cl. 23.1.2) is used and capped by this."))


class SlabInput(BaseModel):
    """One slab panel. Spans in m, sizes in mm, loads in kN/m² (unfactored)."""

    lx: float = Field(..., gt=0, description="Short effective span, or the projection of a cantilever (m)")
    ly: Optional[float] = Field(None, gt=0, description="Long effective span (m); not needed for a cantilever")
    D: float = Field(..., gt=0, description="Slab thickness (mm)")
    cover: float = Field(..., gt=0, description="Nominal cover (mm)")
    barDia: int = Field(..., description="Main bar, short span (mm)")
    distBarDia: int = Field(..., description="Bar for the long span and distribution steel (mm)")
    fck: int
    fy: int
    floorFinish: float = Field(..., ge=0, description="Finishes and partitions (kN/m²); self-weight is added")
    edgeLoad: Optional[float] = Field(None, ge=0, description="Wall or railing along the free edge of a cantilever (kN/m)")
    shake: Optional[float] = Field(None, ge=0, le=1, description="Share of its weight by which an earthquake shakes a cantilever up and down (IS 1893-1 Cl. 7.12.2.2)")
    liveLoad: float = Field(..., ge=0, description="Live load (kN/m²)")
    cantilever: Optional[bool] = None
    longEdges: Optional[int] = Field(None, ge=0, le=2, description="Long edges that carry on into another slab")
    shortEdges: Optional[int] = Field(None, ge=0, le=2, description="Short edges that carry on into another slab")
    cornersFree: Optional[bool] = Field(None, description="Nothing holds the corners down (Table 27)")
    supportWidth: Optional[float] = Field(None, gt=0, description="Support width (mm), default 230")
    exposure: Optional[Literal["mild", "moderate", "severe", "very_severe", "extreme"]] = None


Exposure = Literal["mild", "moderate", "severe", "very_severe", "extreme"]


class AxialLoads(BaseModel):
    """Unfactored loads at the column. kN and kN·m."""

    pDead: float = Field(0, ge=0, description="Dead load")
    pLive: float = Field(0, ge=0, description="Live load")
    mxDead: float = Field(0, ge=0, description="Dead load moment that bends the column along its depth")
    mxLive: float = Field(0, ge=0)
    myDead: float = Field(0, ge=0, description="Dead load moment that bends the column along its width")
    myLive: float = Field(0, ge=0)


class ColumnEarthquake(Earthquake):
    """Forces at the column: given (unfactored axial, mx, my), or estimated for a ground floor column."""

    axial: Optional[float] = Field(None, ge=0, description="given: push or pull (kN)")
    mx: Optional[float] = Field(None, ge=0, description="given: end moment along the depth (kN·m)")
    my: Optional[float] = Field(None, ge=0, description="given: end moment along the width (kN·m)")
    mxWith: Optional[float] = Field(None, ge=0, description="Moment along the depth while the earthquake is mainly along the width, if a frame analysis gives it; otherwise 30% of mx")
    myWith: Optional[float] = Field(None, ge=0, description="The same along the width; otherwise 30% of my")
    beamSpan: Optional[float] = Field(None, gt=0, description="estimate: distance between columns (m)")
    position: Literal["inner", "outer"] = "inner"
    both: bool = Field(True, description="Add 30% of the other direction (IS 1893 Cl. 6.3.2.2)")
    ordinary: Optional[bool] = Field(None, description="given: a frame without IS 13920 detailing, zone II only")


class ColumnInput(AxialLoads):
    """One column between two floors. Sizes in mm, height in m. The bars are chosen by the engine."""

    shape: Literal["rect", "circ"] = "rect"
    b: Optional[float] = Field(None, gt=0, description="Width; not needed for a round column")
    D: float = Field(..., gt=0, description="Depth, or diameter")
    height: float = Field(..., gt=0, description="Clear height (m)")
    ends: Literal["fixed", "partial", "pinned", "sway", "free"] = Field("fixed", description="IS 456 Table 28")
    cover: float = Field(40, gt=0)
    fck: int
    fy: int
    exposure: Optional[Exposure] = None
    ductile: Optional[bool] = Field(None, description="IS 13920:2016 detailing")
    earthquake: Optional[ColumnEarthquake] = None
    beamStrength: Optional[float] = Field(None, gt=0, description="Bending strengths of the beams at the joint, added (kN·m)")
    beamStrengthX: Optional[float] = Field(None, gt=0, description="The same, of the beams along the depth only (kN·m)")
    beamStrengthY: Optional[float] = Field(None, gt=0, description="The same, of the beams along the width only (kN·m)")
    beamBarDia: Optional[int] = Field(None, description="Largest beam bar at the joint (mm)")


class FootingEarthquake(BaseModel):
    """Unfactored earthquake forces at the bottom of the column."""

    axial: float = Field(0, ge=0)
    mx: float = Field(0, ge=0)
    my: float = Field(0, ge=0)
    mxWith: Optional[float] = Field(None, ge=0, description="Moment along the depth while the earthquake is mainly along the width, if a frame analysis gives it; otherwise 30% of mx")
    myWith: Optional[float] = Field(None, ge=0, description="The same along the width; otherwise 30% of my")
    both: bool = Field(True, description="Add 30% of the other direction (IS 1893 Cl. 6.3.2.2)")


class FootingInput(AxialLoads):
    """One pad footing under one column. Leave out L, B or D to have it chosen."""

    colShape: Literal["rect", "circ"] = "rect"
    colB: Optional[float] = Field(None, gt=0, description="Column width (mm)")
    colD: float = Field(..., gt=0, description="Column depth or diameter (mm)")
    colFck: int
    colBarDia: int
    colBars: int = Field(..., description="Number of bars in the column")
    sbc: float = Field(..., gt=0, description="Safe bearing capacity of the soil (kN/m²)")
    depth: float = Field(..., gt=0, description="Ground level to the underside (m)")
    fck: int
    fy: int
    cover: float = Field(50, gt=0)
    exposure: Optional[Exposure] = None
    earthquake: Optional[FootingEarthquake] = None
    L: Optional[float] = Field(None, gt=0, description="Length, along the column depth (mm)")
    B: Optional[float] = Field(None, gt=0, description="Width (mm)")
    D: Optional[float] = Field(None, gt=0, description="Thickness (mm)")
    offL: float = Field(0, ge=0, le=2000, description="Middle of the footing to the column, along L (mm). Moments are then about the middle.")
    offB: float = Field(0, ge=0, le=2000, description="The same along B (mm)")


class WallInput(BaseModel):
    """One metre of a retaining wall. Leave out a size to have it chosen; gravity and counterfort walls choose all of theirs."""

    kind: Optional[Literal["gravity", "counterfort"]] = Field(None, description="Left out: a cantilever wall")
    slope: float = Field(0, ge=0, le=35, description="Slope of the ground behind (degrees)")
    strip: float = Field(0, ge=0, description="Load on a strip behind the wall, such as a road (kN/m²)")
    stripFrom: float = Field(0, ge=0, description="From the wall to the strip (m)")
    stripWidth: Optional[float] = Field(None, gt=0, description="Width of the strip (m)")

    height: float = Field(..., gt=0, description="Ground in front to the ground behind (m)")
    depth: float = Field(..., gt=0, description="Ground in front to the underside of the base (m)")
    gamma: float = Field(..., gt=0, description="Weight of the earth (kN/m³)")
    phi: float = Field(..., gt=0, description="Angle of friction of the earth (degrees)")
    mu: float = Field(..., gt=0, description="Friction between the base and the ground")
    sbc: float = Field(..., gt=0, description="Safe bearing capacity of the soil (kN/m²)")
    surcharge: float = Field(0, ge=0, description="Load on the ground behind (kN/m²)")
    water: float = Field(0, ge=0, description="Water behind the wall, above the underside of the base (m)")
    drain: Optional[Literal["yes"]] = Field(None, description="Gravel, filter cloth and weep holes are built; part of the water is still counted")
    earth: Optional[str] = Field(None, max_length=20, description="Where the soil values come from: a usual kind of earth, or 'own' for a soil report")
    zone: Optional[Literal["II", "III", "IV", "V"]] = None
    length: Optional[float] = Field(None, gt=0, description="Length of the wall, for the bar schedule (m)")
    fck: int
    fy: int
    cover: float = Field(50, gt=0)
    exposure: Optional[Exposure] = None
    stem: Optional[float] = Field(None, gt=0, description="Thickness at the foot (mm)")
    base: Optional[float] = Field(None, gt=0, description="Thickness of the base (mm)")
    B: Optional[float] = Field(None, gt=0, description="Width of the base (mm)")
    toe: Optional[float] = Field(None, ge=0, description="Base in front of the wall (mm)")
    key: Optional[float] = Field(None, ge=0, description="Key below the base, 0 for none (mm)")


class ReportMeta(BaseModel):
    """Optional title-block details printed on the report and schedule."""

    project: Optional[str] = Field(None, max_length=120)
    member: Optional[str] = Field(None, max_length=40)
    preparedBy: Optional[str] = Field(None, max_length=80)


class SlabExportRequest(BaseModel):
    slab: SlabInput
    meta: ReportMeta = ReportMeta()


class ColumnExportRequest(BaseModel):
    column: ColumnInput
    meta: ReportMeta = ReportMeta()


class FootingExportRequest(BaseModel):
    footing: FootingInput
    meta: ReportMeta = ReportMeta()


class WallExportRequest(BaseModel):
    wall: WallInput
    meta: ReportMeta = ReportMeta()


class BeamExportRequest(BaseModel):
    beam: BeamInput
    meta: ReportMeta = ReportMeta()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "api": API_VERSION, "engine": ENGINE_VERSION, "code": DESIGN_CODE}


def _call(fn, *args):
    try:
        return fn(*args)
    except InputError as exc:
        raise HTTPException(status_code=422, detail=exc.errors)


@app.post("/api/beam/design")
def beam_design(payload: BeamInput) -> dict[str, Any]:
    return _call(beam_service.design_response, payload.model_dump(exclude_none=True))


@app.post("/api/beam/report.pdf")
def beam_report(req: BeamExportRequest) -> Response:
    meta = req.meta.model_dump(exclude_none=True)
    pdf = _call(beam_service.report_pdf, req.beam.model_dump(exclude_none=True), meta)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{beam_service.safe_name(meta)}-calculation.pdf"'},
    )


@app.post("/api/beam/bbs.xlsx")
def beam_bbs(req: BeamExportRequest) -> Response:
    meta = req.meta.model_dump(exclude_none=True)
    data = _call(beam_service.bbs_xlsx, req.beam.model_dump(exclude_none=True), meta)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{beam_service.safe_name(meta)}-BBS.xlsx"'},
    )


@app.post("/api/slab/design")
def slab_design(payload: SlabInput) -> dict[str, Any]:
    return _call(slab_service.design_response, payload.model_dump(exclude_none=True))


def _schedule(make, request: dict[str, Any], meta: ReportMeta) -> Response:
    details = meta.model_dump(exclude_none=True)
    return Response(
        content=_call(make, request, details),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{beam_service.safe_name(details)}-BBS.xlsx"'},
    )


@app.post("/api/slab/bbs.xlsx")
def slab_bbs(req: SlabExportRequest) -> Response:
    return _schedule(slab_service.bbs_xlsx, req.slab.model_dump(exclude_none=True), req.meta)


@app.post("/api/column/design")
def column_design(payload: ColumnInput) -> dict[str, Any]:
    return _call(column_footing_service.column_response, payload.model_dump(exclude_none=True))


@app.post("/api/column/bbs.xlsx")
def column_bbs(req: ColumnExportRequest) -> Response:
    return _schedule(column_footing_service.column_xlsx, req.column.model_dump(exclude_none=True), req.meta)


@app.post("/api/footing/design")
def footing_design(payload: FootingInput) -> dict[str, Any]:
    return _call(column_footing_service.footing_response, payload.model_dump(exclude_none=True))


@app.post("/api/footing/bbs.xlsx")
def footing_bbs(req: FootingExportRequest) -> Response:
    return _schedule(column_footing_service.footing_xlsx, req.footing.model_dump(exclude_none=True), req.meta)


@app.post("/api/wall/design")
def wall_design(payload: WallInput) -> dict[str, Any]:
    return _call(wall_service.wall_response, payload.model_dump(exclude_none=True))


@app.post("/api/wall/compare")
def wall_compare(payload: WallInput) -> dict[str, Any]:
    return _call(wall_service.compare_response, payload.model_dump(exclude_none=True))


@app.post("/api/wall/bbs.xlsx")
def wall_bbs(req: WallExportRequest) -> Response:
    return _schedule(wall_service.wall_xlsx, req.wall.model_dump(exclude_none=True), req.meta)


Layer = Union[tuple[float, str, Optional[float], Optional[float], Optional[float], Optional[float]],
              tuple[float, str, Optional[float], Optional[float], Optional[float], Optional[float], Optional[float]]]


class Bore(BaseModel):
    """One more borehole, in the same words as `layers`."""
    name: Optional[str] = Field(None, max_length=40)
    place: Optional[str] = Field(None, max_length=10)
    water: Optional[float] = Field(None, description="Ground water in it, m below the ground")
    layers: list[Layer]


class BuildingInput(BaseModel):
    """A regular building on a column grid (building.py). Gaps in m."""

    xs: list[float]
    ys: list[float]
    off: list[list[int]] = Field(default_factory=list, description="Bays [i, j] with no room, or [i, j, k] with rooms on the lowest k storeys")
    sizes: dict[str, list[float]] = Field(default_factory=dict, description="Members sized by hand, mm: beams [b, D], columns [side]")
    floors: int
    storeyHeight: float
    open: list[list[int]] = Field(default_factory=list, description="[i, j, storey] with columns only")
    splits: list[tuple[int, int, int, str, float]] = Field(default_factory=list, description="[i, j, storey, direction, share] extra beam in a room")
    partitions: list[tuple[int, int, int, float]] = Field(default_factory=list, description="[i, j, storey, metres of wall on the slab]")
    balconies: list[tuple[str, int, int, int, float]] = Field(default_factory=list, description="[direction, i, j, storey, metres out]")
    bumps: list[tuple[str, int, int, int, float]] = Field(default_factory=list, description="Rooms that go on past their outer beam: [direction, i, j, storey, metres out]")
    slants: list[tuple[str, int, int, int, int, int]] = Field(default_factory=list, description="Slanted outside walls: [corner cut off (tl, tr, bl or br), first cell i, j, last cell p, q, storey]")
    footDepth: float = 1.5
    use: str = "home"
    walls: str = "brick"
    zone: str = "III"
    edges: Optional[list[Optional[float]]] = Field(None, description="[left, top, right, bottom]: free ground outside the columns' faces up to the plot line (m), None where there is plenty")
    foot: Optional[str] = Field(None, description="Footings that would touch: auto (join, or a raft), single, x or y (join along these only), raft, or pile")
    pileDia: Optional[float] = Field(None, description="Width of the piles, mm. Left out: chosen")
    pileLength: Optional[float] = Field(None, description="Length of the piles below their caps, m. Left out: chosen")
    pileSafe: Optional[float] = Field(None, description="Safe load of one such pile from the soil report, kN")
    pilePull: Optional[float] = Field(None, description="Safe pull on one such pile from the soil report, kN")
    pilePush: Optional[float] = Field(None, description="Safe sideways push on one such pile from the soil report, kN")
    layers: list[Layer] = Field(default_factory=list, description="Layers of a borehole from the top: [underside m, kind, N, cu kN/m², friction angle, unit weight kN/m³, mv m²/MN] (borehole.py)")
    boreName: Optional[str] = Field(None, max_length=40)
    borePlace: Optional[str] = Field(None, max_length=10)
    bores: list[Bore] = Field(default_factory=list, max_length=9, description="More boreholes")
    soil: str = "medium"
    sbc: Optional[float] = Field(None, description="kN/m². Left out: a careful value for soilKind is assumed")
    sbcSource: Optional[str] = Field(None, description="report, own, or layers: worked out from the soil layers")
    soilKind: Optional[str] = None
    water: Optional[float] = Field(None, description="Ground water, m below the ground")
    settlement: Optional[float] = Field(None, description="Expected settlement from the soil report, mm")
    salts: Optional[str] = None
    slope: Optional[str] = None
    heights: list[tuple[int, float]] = Field(default_factory=list, description="[storey, m] where it differs from storeyHeight")
    goneColumns: list[tuple[int, int, int]] = Field(default_factory=list, description="[i, j, s] column stops below storey s; 1 means no column")
    goneBeams: list[tuple[str, int, int, int]] = Field(default_factory=list, description="[direction, i, j, storey]")
    footSizes: Optional[Literal["own", "few"]] = Field(None, description="Separate footings each as small as they can be, or in three sizes at most")
    feet: Optional[Literal["held", "soil"]] = Field(None, description="Column feet in an earthquake: held firmly, or designed for soil that gives way as well")
    ties: Optional[Literal["auto", "all", "own"]] = Field(None, description="Beams in the ground: where needed, everywhere, or only those in tieSet")
    tieSet: list[tuple[str, int, int, int]] = Field(default_factory=list, description="[direction, i, j, 1 added or 0 left out]")
    lifts: list[tuple[int, int, str, int, int] | tuple[int, int, str, int, int, str] | tuple[int, int, str, int, int, str, int] | tuple[int, int, str, int, int, str, int, Optional[float]]] = Field(default_factory=list, description="[i, j, wall behind it, side 0 or 1, people, walls]; 0 people is the usual size, walls are brick (as when left out) or concrete; then how many lifts side by side, and m from the left or top wall of the room to them, or null for the corner")
    tanks: list[tuple[int, int, int, Literal["plastic", "concrete"]]] = Field(default_factory=list, description="[i, j, litres, kind] water tanks on the roof; 0 litres is a day's water")
    wind: Optional[int] = Field(None, description="Basic wind speed of the place, m/s (IS 875-3 Annex A). Left out: 50 is assumed")
    site: Optional[Literal["open", "few", "town"]] = Field(None, description="What stands around the building")
    cyclone: Optional[Literal["yes", "no"]] = Field(None, description="Within 60 km of a cyclone coast")
    stairs: list[tuple[int, int, int, str, str, int, float, float] | tuple[int, int, int, str, str, int, float, float, Optional[float]]] = Field(default_factory=list, description="[i, j, storey, dog or straight, wall of the landing or foot, side 0 or 1, width m, landing m, and m from the left or top wall to it or null for the corner]; 0 m is automatic")
    wallOut: Optional[float] = Field(None, description="Outer wall thickness, mm")
    wallIn: Optional[float] = Field(None, description="Inner wall thickness, mm")
    inner: Union[str, float] = Field("beams", description="How inner walls are counted (building.py)")
    fck: Optional[float] = None
    fy: Optional[float] = None


class BuildingDesign(BuildingInput):
    seconds: Optional[float] = Field(None, gt=0, le=60, description="Stop after this long; ask again to carry on")


class BuildingSavings(BuildingDesign):
    aim: Literal["cost", "material", "build"] = Field("cost", description="Lowest cost, least material, or easiest to build")


Metres = Annotated[float, Field(ge=1, le=10)]


class BuildingLayout(BuildingInput):
    spacing: Union[Literal["usual", "fewer", "closer"], tuple[Metres, Metres, Metres, Metres, Metres]] = Field("usual", description="Or the five numbers of layout.rule")


class Part(BaseModel):
    kind: Literal["slab", "balcony", "beam", "column", "footing"]
    form: dict[str, Any]


class Sketch(BaseModel):
    plans: list[Annotated[list[tuple[float, float, float, float]], Field(max_length=200)]] = Field(..., min_length=1, max_length=10, description="The walls of each storey, from the ground up")
    spacing: Literal["usual", "fewer", "closer"] = "usual"


class BuildingText(BaseModel):
    text: str = Field(..., max_length=500)


@app.post("/api/building/loads")
def building_loads(payload: BuildingInput) -> dict[str, Any]:
    return _call(building_service.building_response, payload.model_dump())


@app.post("/api/building/fixes")
def building_fixes(payload: BuildingDesign) -> dict[str, Any]:
    return _call(building_service.fixes_response, payload.model_dump())


@app.post("/api/building/cheaper")
def building_cheaper(payload: BuildingSavings) -> dict[str, Any]:
    return _call(building_service.cheaper_response, payload.model_dump())


@app.post("/api/building/rearrange")
def building_rearrange(payload: BuildingLayout) -> dict[str, Any]:
    return _call(building_service.rearrange_response, payload.model_dump())


class Rehouse(BaseModel):
    old: BuildingInput = Field(alias="from")
    to: dict[str, Any]
    shift: list[float] = Field(default=[0.0, 0.0], min_length=2, max_length=2)


@app.post("/api/building/rehouse")
def building_rehouse(payload: Rehouse) -> dict[str, Any]:
    return _call(building_service.rehouse_response, {"from": payload.old.model_dump(), "to": payload.to, "shift": payload.shift})


@app.post("/api/building/columns")
def building_columns(payload: BuildingInput) -> list[dict[str, Any]]:
    return _call(building_service.columns_response, payload.model_dump())


@app.post("/api/building/ideas")
def building_ideas(payload: BuildingInput) -> list[dict[str, Any]]:
    return _call(building_service.ideas_response, payload.model_dump())


@app.post("/api/building/design")
def building_design(payload: BuildingDesign) -> dict[str, Any]:
    return _call(building_service.design_response, payload.model_dump())


@app.post("/api/building/impact")
def building_impact(payload: BuildingDesign) -> dict[str, Any]:
    return _call(building_service.impact_response, payload.model_dump())


@app.post("/api/building/soft-soil")
def building_soft_soil(payload: BuildingDesign) -> dict[str, Any]:
    return _call(building_service.soft_soil_response, payload.model_dump())


@app.post("/api/building/advice")
def building_advice(payload: Part) -> dict[str, Any]:
    return _call(building_service.advice_response, payload.model_dump())


@app.post("/api/building/sketch")
def building_sketch(payload: Sketch) -> dict[str, Any]:
    return _call(building_service.sketch_response, payload.model_dump())


@app.post("/api/building/describe")
def building_describe(payload: BuildingText) -> dict[str, Any]:
    return building_service.describe_response(payload.model_dump())


# Serve the built React app (web/dist) when it exists, so one process can
# host both the API and the page in production.
_dist = Path(__file__).resolve().parent.parent / "web" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
