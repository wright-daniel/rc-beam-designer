"""IS 456 limits outside the strength equations, and IS 13920 Cl. 6.3.4,
checked against hand calculations."""

import math

import pytest

from beam_design import design_beam
from beam_loads import design_beam_from_loads
from reports.beam_bbs import build_beam_bbs
from reports.beam_calc_steps import build_beam_calc_steps
from validation import validate_beam_input

BASE = dict(b=230, D=450, cover=30, mainBarDia=16, fck=25, fy=500, mu=95, vu=80, span=5,
            supportType="simply_supported", supportWidth=230)


def run(**kw):
    return design_beam({**BASE, **kw})


def status(r, key):
    return r["checks"][key]["status"]


# --- IS 13920 Cl. 6.3.4 -------------------------------------------------------

def test_seismic_stirrups_carry_all_the_shear():
    r = run(ductile=True, vu=120)
    sh = r["shear"]
    asv, d = 2 * math.pi / 4 * 64, r["providedSection"]["dProvided"]
    assert sh["vus"] == pytest.approx(120)
    assert sh["spacingRequired"] == pytest.approx(min(0.87 * 415 * asv * d / 120e3, 0.75 * d, 300))
    plain = run(vu=120)["shear"]
    assert plain["vus"] == pytest.approx(120 - plain["tauC"] * 230 * plain["vu"] * 1000 / plain["tauV"] / 230 / 1000)
    assert sh["spacingAdopted"] < plain["spacingAdopted"]


# --- Durability ----------------------------------------------------------------

@pytest.mark.parametrize("exposure,cover,fck,cover_ok,grade_ok", [
    ("mild", 20, 20, True, True),
    ("moderate", 25, 25, False, True),
    ("moderate", 30, 20, True, False),
    ("severe", 45, 30, True, True),
    ("severe", 40, 30, False, True),
    ("severe", 40, 35, True, True),   # Table 16 note: 5 mm less from M35
    ("very_severe", 45, 35, True, True),
    ("extreme", 70, 40, False, True),
])
def test_cover_and_grade_by_exposure(exposure, cover, fck, cover_ok, grade_ok):
    r = run(exposure=exposure, cover=cover, fck=fck)
    assert (status(r, "nominalCover") == "SAFE") is cover_ok
    assert (status(r, "concreteGrade") == "SAFE") is grade_ok
    if not (cover_ok and grade_ok):
        assert r["verdict"] == "UNSAFE" and "durability" in r["verdictReason"]


def test_exposure_is_optional_but_m15_is_never_accepted():
    assert "nominalCover" not in run()["checks"]
    assert status(run(fck=15, mu=60), "concreteGrade") == "UNSAFE"
    assert not validate_beam_input({**BASE, "exposure": "coastal"}).is_valid


# --- Bar gaps, Table 15 ----------------------------------------------------------

@pytest.mark.parametrize("fy,limit", [(250, 300), (415, 180), (500, 150)])
def test_wide_beam_gets_enough_bars_for_crack_control(fy, limit):
    r = run(b=450, fy=fy, mu=60)
    layer = r["tensionBars"]["layers"][0]
    gap = (450 - 60 - 16 - layer["count"] * layer["diameter"]) / (layer["count"] - 1)
    assert gap <= limit
    assert r["checks"]["barSpacingMax"]["required"] == limit
    assert r["checks"]["barSpacingMax"]["provided"] == pytest.approx(gap)


# --- Compression bars held by links ------------------------------------------------

def test_links_hold_compression_bars():
    r = run(mu=190, vu=60)
    smallest = min(x["diameter"] for x in r["compressionBars"]["layers"])
    limit = min(230, 16 * smallest, 300)
    assert r["checks"]["compressionLinks"]["required"] == limit
    assert r["shear"]["spacingAdopted"] <= limit
    no_shear = {k: v for k, v in {**BASE, "mu": 190}.items() if k != "vu"}
    bbs = build_beam_bbs(no_shear, design_beam(no_shear))
    spacing = float(bbs["rows"][-1]["note"].split("@ ")[1].split(" ")[0])
    assert spacing <= limit


def test_midspan_stirrups_not_wider_than_support_section_needs():
    inp = dict(b=230, D=500, cover=30, mainBarDia=16, fck=25, fy=500, span=6, supportType="continuous",
               supportWidth=300, loads=dict(dead=25, live=15, selfWeight=True, spanPosition="end"))
    r = design_beam_from_loads(inp)
    assert r["shear"]["spacingAdopted"] <= r["supportSection"]["shear"]["spacingAdopted"]


# --- Side-face steel, Cl. 26.5.1.3 -----------------------------------------------------

def test_side_face_steel_only_over_750_deep():
    assert run(D=750, mu=200).get("sideFaceBars") is None
    inp = {**BASE, "b": 300, "D": 900, "mu": 300}
    r = design_beam(inp)
    s = r["sideFaceBars"]
    assert s["required"] == pytest.approx(0.001 * 300 * 900)
    assert s["area"] == pytest.approx(2 * s["perFace"] * math.pi / 4 * s["dia"] ** 2) and s["area"] >= 270
    assert s["spacing"] <= 300
    row = next(x for x in build_beam_bbs(inp, r)["rows"] if x["description"] == "Side-face bars")
    assert row["count"] == 2 * s["perFace"]


# --- Sideways stability, Cl. 23.3 ---------------------------------------------------------

def test_lateral_stability_limits():
    r = run(b=200, D=700, span=14, mu=150)
    d = r["providedSection"]["dProvided"]
    c = r["checks"]["lateralStability"]
    assert c["required"] == pytest.approx(min(60 * 200, 250 * 200 ** 2 / d))
    assert c["provided"] == 14000 - 230 and c["status"] == "DETAILING REQUIRED"
    assert "lateralStability" not in run(sectionType="T", Df=125)["checks"]
    cant = run(b=200, supportType="cantilever", span=3)
    assert cant["checks"]["lateralStability"]["required"] == pytest.approx(
        min(25 * 200, 100 * 200 ** 2 / cant["providedSection"]["dProvided"]))


# --- Deflection over 10 m, Cl. 23.2.1(b) -----------------------------------------------------

@pytest.mark.parametrize("span,support,factor", [
    (10, "simply_supported", 1), (12.5, "simply_supported", 0.8), (12.5, "continuous", 0.8), (12, "cantilever", 1)])
def test_long_span_factor(span, support, factor):
    r = run(b=400, D=1200, mu=900, vu=200, span=span, supportType=support)
    bd = r["checks"]["deflection"]["breakdown"]
    assert bd["spanFactor"] == pytest.approx(factor)
    assert bd["allowableLd"] == pytest.approx(
        bd["basicRatio"] * factor * bd["modificationFactorTension"] * bd["modificationFactorCompression"])


def test_long_cantilever_needs_a_calculated_deflection():
    r = run(b=600, D=2400, mu=2500, vu=300, span=10.5, supportType="cantilever")
    assert status(r, "deflection") == "DETAILING REQUIRED"


# --- Anchorage at the point of zero moment, Cl. 26.2.3.3(c) ------------------------------------

def test_point_of_inflection_anchorage():
    r = run(supportType="continuous")
    c = r["checks"]["developmentLengthTension"]
    ps, dia = r["providedSection"], r["tensionBars"]["diameter"]
    assert c["breakdown"]["piLimit"] == pytest.approx(
        ps["muR"] * 1e6 / 80e3 + max(ps["dProvided"], 12 * dia))
    tight = run(supportType="continuous", mu=40, vu=400)
    assert status(tight, "developmentLengthTension") == "DETAILING REQUIRED"


# --- Earthquake moments are flagged, and every step is explained ---------------------------------

def test_seismic_design_from_gravity_loads_says_sway_moments_are_missing():
    inp = {k: v for k, v in BASE.items() if k not in ("mu", "vu")}
    r = design_beam_from_loads({**inp, "ductile": True, "supportType": "continuous",
                                "loads": dict(dead=12, live=8, selfWeight=True)})
    assert status(r, "ductileSeismicForces") == "NOT EVALUATED"
    assert r["verdict"] == "SAFE" and "Earthquake moments are not included" in r["verdictReason"]


@pytest.mark.parametrize("kw", [
    {}, dict(mu=190), dict(sectionType="T", Df=125), dict(sectionType="L", Df=125, supportType="cantilever", span=2),
    dict(ductile=True), dict(b=300, D=900, mu=300, exposure="severe"), dict(supportType="continuous", span=11)])
def test_every_step_has_a_plain_explanation(kw):
    inp = {**BASE, **kw}
    for sec in build_beam_calc_steps(inp, design_beam(dict(inp))):
        assert sec["intro"], sec["title"]
        for st in sec["steps"]:
            assert st["why"], st["label"]
