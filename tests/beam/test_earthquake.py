"""Earthquake moments: estimate, combinations and the beam designed for them."""

import pytest

import earthquake
from service.beam_service import InputError, design_response

EST = dict(mode="estimate", zone="IV", soil="medium", importance=1.0, storeys=3, storeyHeight=3, bays=3, frameSpacing=4,
           floorWeight=12)


def beam(eq=None, position="interior", **over):
    loads = dict(dead=12, live=8, spanPosition=position)
    if eq:
        loads["earthquake"] = eq
    return {**dict(b=300, D=500, cover=30, mainBarDia=16, stirrupDia=8, fck=25, fy=500, span=5, supportWidth=300, ductile=True,
                   supportType="continuous", loads=loads), **over}


def test_coefficient_matches_published_example():
    """Zone III, five storeys of 3 m, bare frame, medium soil: Ta 0.572 s, Sa/g 2.379, Ah 0.0381."""
    t = 0.075 * 15 ** 0.75
    assert t == pytest.approx(0.572, abs=1e-3)
    sa = earthquake.spectrum(t, "medium")
    assert sa == pytest.approx(2.379, abs=2e-3)
    assert 0.16 / 2 / 5 * sa == pytest.approx(0.0381, abs=1e-4)


def test_estimate_by_hand():
    e = earthquake.estimate(EST, 5)
    vb = 0.24 / 2 / 5 * 2.5 * (12 * 4 * 15 * 3)
    assert e["vb"] == pytest.approx(vb) == pytest.approx(129.6)
    # Forces 1 : 4 : 9 up the height, so storey 2 carries 13/14 of the base shear.
    assert e["me"] == pytest.approx(vb * (1 + 13 / 14) * 3 / (4 * 3))


def test_portal_moment_balances_the_joint():
    """Inner column shears V/n above and below, mid-height hinges, two beams share the moment."""
    e = earthquake.estimate(EST, 5)
    column_moments = (e["above"] + e["below"]) / e["bays"] * e["storeyHeight"] / 2
    assert 2 * e["me"] == pytest.approx(column_moments)


def test_combinations_by_hand():
    lo = design_response(beam(dict(mode="given", moment=80)))["result"]["loads"]
    gk, qk, L = lo["gk"], 8, 5
    hd, hl = gk * L * L / 12, qk * L * L / 9
    assert lo["muHogging"] == pytest.approx(max(1.5 * (hd + hl), 1.2 * (hd + hl) + 96, 1.5 * hd + 120))
    # 0.9 DL + 1.5 EL at the support face, or a point further in: never less than the end value
    assert lo["muSagging"] >= 1.5 * 80 - 0.9 * hd
    assert lo["vu"] >= 1.5 * 0.55 * gk * L + 1.5 * 2 * 80 / L - 1e-9


def test_bigger_earthquake_needs_more_steel_and_cracks_stay_on_gravity():
    plain, quake = design_response(beam())["result"], design_response(beam(dict(mode="given", moment=80)))["result"]
    assert quake["supportSection"]["astTotal"] > plain["supportSection"]["astTotal"]
    assert quake["crack"]["ms"] == pytest.approx(plain["crack"]["ms"])
    assert "Earthquake moments are not included" in plain["verdictReason"]
    assert "not included" not in quake["verdictReason"]
    assert quake["checks"]["ductileSeismicForces"]["status"] == "SAFE"


@pytest.mark.parametrize("position", ["end", "interior"])
@pytest.mark.parametrize("points", [[], [dict(dead=20, live=10, at=1.5)]])
def test_never_less_than_gravity_and_every_step_explained(position, points):
    b = beam(EST, position)
    b["loads"]["points"] = points
    out = design_response(b)
    lo = out["result"]["loads"]
    for k, v in lo["earthquake"]["gravity"].items():
        assert lo[k] >= v
    assert all(s["why"] for sec in out["steps"] for s in sec["steps"])


@pytest.mark.parametrize("change, field", [
    (dict(supportType="simply_supported"), "supportType"), (dict(ductile=False), "ductile")])
def test_needs_a_ductile_continuous_beam(change, field):
    with pytest.raises(InputError) as e:
        design_response(beam(EST, **change))
    assert field in [x["field"] for x in e.value.errors]


def test_report_has_the_earthquake():
    from service.beam_service import report_pdf
    assert report_pdf(beam(EST))[:4] == b"%PDF"
