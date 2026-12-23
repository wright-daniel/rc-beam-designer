"""Flanged (T and L) beams, IS 456 Cl. 23.1.2 and Annex G-2.2, against hand calcs.

Hand calcs here solve the IS 456 stress-block equations directly (quadratics),
independently of flanged_beam.py's numerical solver.
"""

import math

import pytest

from beam_design import design_beam
from reports.beam_calc_steps import build_beam_calc_steps
from validation import validate_beam_input

BASE = dict(b=300, D=600, cover=25, mainBarDia=20, fck=25, fy=500, mu=150, vu=150,
            span=6, supportType="simply_supported", supportWidth=300, sectionType="T", Df=120)


def run(**kw):
    return design_beam({**BASE, **kw})


def d_of(inp):
    return inp["D"] - inp["cover"] - 8 - inp["mainBarDia"] / 2


# Effective flange width -------------------------------------------------

def test_t_beam_flange_width_simply_supported():
    r = run()
    assert r["flange"]["bf"] == pytest.approx(6000 / 6 + 300 + 6 * 120)  # 2020


def test_l_beam_flange_width_continuous():
    r = run(sectionType="L", supportType="continuous")
    l0 = 0.7 * 6000
    assert r["flange"]["l0"] == pytest.approx(l0)
    assert r["flange"]["bf"] == pytest.approx(l0 / 12 + 300 + 3 * 120)  # 1010


def test_flange_width_capped_by_available_width():
    r = run(bf=1200)
    assert r["flange"]["bf"] == 1200
    assert r["flange"]["governs"] == "actual"


def test_flange_width_without_span_uses_given_width():
    r = design_beam({**{k: v for k, v in BASE.items() if k != "span"}, "bf": 900})
    assert r["flange"]["bf"] == 900
    assert "deflection" not in r["checks"]


# Neutral axis in the flange ----------------------------------------------

def test_neutral_axis_in_flange_acts_as_rectangle_of_width_bf():
    inp = {**BASE}
    r = design_beam(inp)
    d, bf, fck, fy, mu = d_of(inp), 2020, 25, 500, 150e6
    # Mu = 0.87 fy Ast (d - 0.42 xu), xu = 0.87 fy Ast / (0.36 fck bf)
    k = 0.42 * 0.87 * fy / (0.36 * fck * bf)
    a, b, c = 0.87 * fy * k, -0.87 * fy * d, mu
    ast = (-b - math.sqrt(b * b - 4 * a * c)) / (2 * a)
    assert r["astTotal"] == pytest.approx(ast, rel=1e-6)
    assert r["xu"] <= 120
    assert not r["isDoubly"]


# Neutral axis in the web, Df/d <= 0.2 ------------------------------------

WEB = dict(b=250, D=500, cover=25, mainBarDia=20, fck=25, fy=415, vu=100, span=5,
           supportType="simply_supported", supportWidth=300, sectionType="T", Df=80, bf=600)


def test_mu_lim_flanged_df_over_d_small():
    r = design_beam({**WEB, "mu": 200})
    d = d_of(WEB)  # 457
    xu_max = 0.48 * d
    assert 80 / d <= 0.2
    mu_lim = (0.36 * 25 * 250 * xu_max * (d - 0.42 * xu_max)
              + 0.45 * 25 * (600 - 250) * 80 * (d - 40)) / 1e6
    assert r["muLim"] == pytest.approx(mu_lim, rel=1e-9)


def test_web_neutral_axis_steel_matches_quadratic():
    mu = 300.0
    r = design_beam({**WEB, "mu": mu})
    d, fck, fy, bw, bf, Df = d_of(WEB), 25, 415, 250, 600, 80
    flange_force = 0.45 * fck * (bf - bw) * Df
    m_web = mu * 1e6 - flange_force * (d - Df / 2)
    # 0.36 fck bw xu (d - 0.42 xu) = m_web
    a, b, c = 0.36 * fck * bw * 0.42, -0.36 * fck * bw * d, m_web
    xu = (-b - math.sqrt(b * b - 4 * a * c)) / (2 * a)
    assert xu > Df
    ast = (0.36 * fck * bw * xu + flange_force) / (0.87 * fy)
    assert not r["isDoubly"]
    assert r["xu"] == pytest.approx(xu, rel=1e-6)
    assert r["astTotal"] == pytest.approx(ast, rel=1e-6)


def test_mu_lim_uses_yf_when_df_over_d_large():
    inp = dict(WEB, D=400, Df=120)
    r = design_beam({**inp, "mu": 100})
    d = d_of(inp)  # 357
    xu_max = 0.48 * d
    assert 120 / d > 0.2
    yf = min(0.15 * xu_max + 0.65 * 120, 120)
    mu_lim = (0.36 * 25 * 250 * xu_max * (d - 0.42 * xu_max)
              + 0.45 * 25 * 350 * yf * (d - yf / 2)) / 1e6
    assert r["muLim"] == pytest.approx(mu_lim, rel=1e-9)


def test_doubly_reinforced_flanged_balanced_steel():
    r = design_beam({**WEB, "mu": 420})
    d = d_of(WEB)
    xu_max = 0.48 * d
    assert r["isDoubly"]
    c_lim = 0.36 * 25 * 250 * xu_max + 0.45 * 25 * 350 * 80
    assert r["ast1"] == pytest.approx(c_lim / (0.87 * 415), rel=1e-9)
    assert r["asc"] > 0


# Provided steel ---------------------------------------------------------

@pytest.mark.parametrize("kind", ["T", "L"])
@pytest.mark.parametrize("mu", [60, 150, 300])
def test_provided_steel_capacity_covers_moment(kind, mu):
    r = run(sectionType=kind, mu=mu)
    ps = r["providedSection"]
    assert r["checks"]["momentCapacity"]["status"] == "SAFE"
    assert r["checks"]["neutralAxis"]["status"] == "SAFE"
    assert ps["muR"] >= mu


def test_provided_capacity_hand_check_in_flange():
    r = run(mu=150)
    ps = r["providedSection"]
    xu = 0.87 * 500 * ps["astProvided"] / (0.36 * 25 * 2020)
    assert ps["xu"] == pytest.approx(xu)
    mu_r = 0.87 * 500 * ps["astProvided"] * (ps["dProvided"] - 0.42 * xu) / 1e6
    assert ps["muR"] == pytest.approx(mu_r)


def test_flanged_needs_less_steel_than_rectangular_web():
    t = run(mu=300)
    rect = run(mu=300, sectionType="rectangular")
    assert t["astTotal"] < rect["astTotal"]


# Shear, minimum steel, deflection ----------------------------------------

def test_shear_and_min_steel_use_web_width():
    r = run()
    d = r["d"]
    assert r["shear"]["tauV"] == pytest.approx(150e3 / (300 * r["providedSection"]["dProvided"]))
    assert r["checks"]["minimumSteel"]["required"] == pytest.approx(0.85 * 300 * d / 500)


def test_deflection_uses_bf_and_flange_factor():
    r = run()
    bd = r["checks"]["deflection"]["breakdown"]
    ps = r["providedSection"]
    assert bd["pt"] == pytest.approx(100 * r["tensionBars"]["totalArea"] / (2020 * ps["dProvided"]))
    ratio = 300 / 2020  # < 0.3
    assert ratio < 0.3 and bd["flangeFactor"] == pytest.approx(0.8)
    assert bd["allowableLd"] == pytest.approx(20 * 0.8 * bd["modificationFactorTension"]
                                             * bd["modificationFactorCompression"])
    assert ps


def test_flange_factor_interpolates():
    from flanged_beam import deflection_factor
    assert deflection_factor({"bw": 300, "bf": 600}) == pytest.approx(0.8 + 0.2 * (0.5 - 0.3) / 0.7)


# Cantilever, validation, reports ------------------------------------------

def test_cantilever_is_designed_as_rectangle():
    r = run(supportType="cantilever")
    rect = run(supportType="cantilever", sectionType="rectangular")
    assert "flange" not in r
    assert "rectangle" in r["flangeNote"]
    assert r["astTotal"] == pytest.approx(rect["astTotal"])


@pytest.mark.parametrize("kw,field", [
    (dict(Df=None), "Df"),
    (dict(Df=600), "Df"),
    (dict(bf=250), "bf"),
    (dict(span=None, bf=None), "bf"),
    (dict(sectionType="I"), "sectionType"),
])
def test_validation(kw, field):
    inp = {**BASE, **kw}
    res = validate_beam_input(inp)
    assert not res.is_valid
    assert field in [e.field for e in res.errors]


def test_calc_steps_show_flange():
    inp = {**WEB, "mu": 300}
    r = design_beam(inp)
    sections = build_beam_calc_steps(inp, r)
    titles = [s["title"] for s in sections]
    assert "T-beam flange" in titles
    keys = {st.get("key") for s in sections for st in s["steps"]}
    assert {"bf", "xuDesign", "muLim"} <= keys
    mulim = next(st for s in sections for st in s["steps"] if st.get("key") == "muLim")
    assert mulim["clause"] == "Annex G-2.2"
