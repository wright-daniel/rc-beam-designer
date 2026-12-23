"""Point loads: statics, elastic analysis of continuous spans, and the design
that follows. Expected values are standard formulas or worked by hand."""

import pytest

import beam_analysis as ba
from beam_loads import design_beam_from_loads, design_forces
from reports.beam_bbs import build_beam_bbs
from service.beam_service import InputError, design_response

BASE = dict(b=300, D=600, cover=30, mainBarDia=20, stirrupDia=8, fck=25, fy=500, span=6, supportWidth=300)


def forces(support, points, dead=0, live=0, **kw):
    return design_forces({**BASE, "supportType": support, "loads": {"dead": dead, "live": live, "selfWeight": False,
                                                                     "points": points, **kw}})


def test_central_load():
    f = forces("simply_supported", [dict(dead=40, live=20, at=3)])
    assert f["muSagging"] == pytest.approx(90 * 6 / 4)
    assert f["vu"] == pytest.approx(45)


def test_off_centre_load_with_even_load():
    # w = 1.5 x 20 = 30, P = 90 at 2 m: RA = 90 + 60 = 150, RB = 120.
    # Shear changes sign past the load: x = (150 - 90)/30 = 2 m, M = 300 - 60 = 240.
    f = forces("simply_supported", [dict(dead=40, live=20, at=2)], dead=20)
    assert (f["ra"], f["rb"], f["vu"]) == pytest.approx((150, 120, 150))
    assert f["muSagging"] == pytest.approx(240)
    # Moved to 4 m the answer mirrors.
    g = forces("simply_supported", [dict(dead=40, live=20, at=4)], dead=20)
    assert (g["muSagging"], g["vu"]) == pytest.approx((240, 150))


def test_two_loads_and_peak_between_them():
    # w = 10, P = 30 at 2 m and 30 at 4 m, L = 6: symmetric, peak at mid-span.
    f = ba.simply_supported(10, [(30, 2), (30, 4)], 6)
    assert f["mu"] == pytest.approx(10 * 36 / 8 + 30 * 2)
    assert f["x"] == pytest.approx(3)


def test_cantilever():
    f = forces("cantilever", [dict(dead=10, at=6)], dead=4)
    assert f["muHogging"] == pytest.approx(6 * 36 / 2 + 15 * 6)
    assert f["vu"] == pytest.approx(36 + 15)


def test_five_span_coefficients():
    """Standard five-span table values for an even load on all spans:
    -0.105 at the second support, +0.078 in the end span, shear 0.606."""
    m = ba._support_moments([(1.0, [])] * 5, 1.0)
    assert m[1] == pytest.approx(-0.1053, abs=5e-4)
    assert m[2] == pytest.approx(-0.0789, abs=5e-4)
    r = ba.continuous(1.0, 0.0, [], [], 1.0, "end")
    assert r["muSagging"] == pytest.approx(0.0779, abs=5e-4)
    assert r["vu"] == pytest.approx(0.606, abs=1e-3)


def test_live_load_patterns():
    """Standard five-span values for live load placed for the worst effect:
    +0.100 end span, -0.120 second support (0.1196)."""
    r = ba.continuous(0.0, 1.0, [], [], 1.0, "end")
    assert r["muSagging"] == pytest.approx(0.100, abs=1e-3)
    assert r["muHogging"] == pytest.approx(0.1196, abs=2e-3)


def test_central_point_load_five_spans():
    """Standard table, central load on every span: -0.158 PL and +0.171 PL."""
    r = ba.continuous(0.0, 0.0, [(1.0, 0.5)], [], 1.0, "end")
    assert r["muHogging"] == pytest.approx(0.158, abs=1e-3)
    assert r["muSagging"] == pytest.approx(0.171, abs=1e-3)


def test_continuous_design_uses_the_analysis():
    inp = {**BASE, "supportType": "continuous", "loads": dict(dead=10, live=5, points=[dict(dead=30, live=20, at=3)])}
    r = design_beam_from_loads(inp)
    f = r["loads"]
    assert r["providedSection"]["muR"] >= f["muSagging"]
    assert r["supportSection"]["providedSection"]["muR"] >= f["muHogging"]
    assert f["muHogging"] > design_forces({**inp, "loads": dict(dead=10, live=5)})["muHogging"]
    # Top bars reach past where the hogging ends.
    row = next(x for x in build_beam_bbs(inp, r)["rows"] if x["description"].startswith("Top bars at support"))
    assert (row["cuttingLength"] - 300) / 2 >= min(f["hogReach"] * 1000 - 150 + 600, 2850) - 1


def test_ductile_capacity_shear_counts_the_point_load():
    loads = dict(dead=10, live=5, selfWeight=False)
    inp = {**BASE, "supportType": "continuous", "ductile": True}
    r = design_beam_from_loads({**inp, "loads": {**loads, "points": [dict(dead=30, live=20, at=2)]}})
    cap = r["loads"]["capacityShear"]
    assert cap["gravityShear"] == pytest.approx(1.2 * (15 * 5.7 / 2 + 50 * 4 / 6))


@pytest.mark.parametrize("point", [dict(dead=10, at=6), dict(dead=10, at=0), dict(at=2), dict(dead=-1, live=5, at=2)])
def test_bad_point_loads_are_refused(point):
    with pytest.raises(InputError) as e:
        design_response({**BASE, "supportType": "simply_supported", "loads": {"dead": 5, "live": 0, "points": [point]}})
    assert {x["field"] for x in e.value.errors} == {"points"}


@pytest.mark.parametrize("support", ["simply_supported", "continuous", "cantilever"])
def test_steps_agree_and_are_explained(support):
    out = design_response({**BASE, "span": 3, "supportType": support,
                           "loads": {"dead": 5, "live": 5, "points": [dict(dead=20, live=10, at=1)]}})
    steps = {s["key"]: s["value"] for sec in out["steps"] for s in sec["steps"] if s["key"]}
    assert steps["vu"] == pytest.approx(out["result"]["loads"]["vu"])
    assert all(s["why"] for sec in out["steps"] for s in sec["steps"])


def test_support_width_advice_is_a_real_shortfall():
    """3-25 bars in a 230 mm support: Ld/3 = 405 mm, 230 - 30 + 200 = 400 mm available."""
    out = design_response(dict(b=230, D=450, cover=30, mainBarDia=16, stirrupDia=8, fck=25, fy=500, span=5, supportWidth=230,
                               supportType="simply_supported",
                               loads=dict(dead=12, live=8, points=[dict(dead=20, live=10, at=2.5)])))
    ld = 0.87 * 500 * 25 / (4 * 1.4 * 1.6)
    actions = [a for rec in out["recommendations"] for a, _ in rec["actions"]]
    assert f"Increase support width by at least {ld / 3 - 400:.0f} mm" in actions
    assert not any("-" in a and "mm" in a for a in actions)
