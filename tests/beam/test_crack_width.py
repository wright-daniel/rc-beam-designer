"""Crack width to IS 456 Annex F, against a calculation done by hand."""

import math

import pytest

from beam_design import design_beam
from crack_width import crack_width, neutral_axis


def test_hand_calculation():
    """b 300, h 600, d 550, 4-20 (1257 mm2), M25, Ms 150 kN.m, 40 mm to the bar.
    m = 200000/12500 = 16; x: 150 x^2 = 20106 (550 - x) -> x = 212.6;
    Icr = 300 x^3/3 + 20106 (337.4)^2 = 3.249e9; fs = 16 x 150e6 x 337.4 / Icr = 249."""
    r = crack_width(150, 300, 600, 550, 1256.6, 20, 40, (300 - 100) / 3, 25, edge=True)
    assert r["m"] == pytest.approx(16)
    assert r["x"] == pytest.approx(212.6, abs=0.3)
    assert r["fs"] == pytest.approx(249, abs=1.5)
    e1 = 249.2 / 2e5 * 387.4 / 337.4
    em = e1 - 300 * 387.4 ** 2 / (3 * 2e5 * 1256.6 * 337.4)
    acr = math.sqrt(2) * 50 - 10  # the corner is further from a bar than mid-gap
    assert r["acr"] == pytest.approx(acr)
    assert r["width"] == pytest.approx(3 * acr * em / (1 + 2 * (acr - 40) / 387.4), rel=0.01)


def test_flanged_neutral_axis_balances():
    b, bw, df, d, mas = 1000, 250, 100, 600, 60000
    x = neutral_axis(b, d, mas, bw, df)
    assert x > df
    assert b * df * (x - df / 2) + bw * (x - df) ** 2 / 2 == pytest.approx(mas * (d - x))


def test_strict_surroundings_warn_but_do_not_fail():
    beam = dict(b=300, D=600, cover=45, stirrupDia=8, mainBarDia=20, fck=30, fy=500, mu=140, vu=100, exposure="severe")
    r = design_beam(beam)
    c = r["checks"]["crackWidth"]
    assert 0.1 < c["provided"] <= 0.3
    assert c["status"] == "SAFE" and "0.1 mm" in c["message"]
    mild = design_beam({**beam, "exposure": "mild"})["checks"]["crackWidth"]
    assert "message" not in mild


def test_over_general_limit_needs_detailing():
    r = crack_width(150, 300, 600, 540, 900, 32, 50, 170, 25, edge=True)
    from crack_width import crack_check
    assert r["width"] > 0.3
    assert crack_check(r, None)["status"] == "DETAILING REQUIRED"
