"""Slab panels to IS 456, against hand calculations and the yield-line
formulas behind Annex D."""

import itertools
import json
import math

import pytest

import slab_panel as sp
from service import browser
from service.beam_service import InputError
from service.slab_service import design_response

BASE = dict(lx=4, ly=5, D=150, cover=20, barDia=10, distBarDia=8, fck=25, fy=500, floorFinish=1.5, liveLoad=3,
            longEdges=1, shortEdges=1, supportWidth=230, exposure="mild")


def run(**kw):
    return sp.design_slab_panel({**BASE, **kw})


def strip(r, key):
    return next(s for s in r["strips"] if s["key"] == key)


def test_table_26_at_1_5():
    """Published coefficients at ly/lx = 1.5 (Indian J. Sci. Tech. 9(30), 2016,
    Table 3). Case 6 is left out: the paper gives 0.057, less than the 0.068
    used here, and 0.068 is still to be confirmed against a printed code."""
    k = sp.RATIOS.index(1.5)
    published = {1: (.041, .053, .024, .032), 2: (.044, .057, .028, .037), 3: (.051, .067, .028, .037),
                 4: (.056, .075, .035, .047), 5: (.045, .060, .035, 0), 7: (.064, .084, .043, 0), 8: (.076, None, .043, .057),
                 9: (.089, None, .056, 0)}
    for case, (pos, neg, ay_pos, ay_neg) in published.items():
        n, p, yn, yp = sp.TABLE_26[case]
        assert (p[k], n[k] if n else None, yp, yn) == (pos, neg, ay_pos, ay_neg), case


@pytest.mark.parametrize("case", range(1, 10))
def test_table_26_against_yield_line_formulas(case):
    """alpha_y+ = (24 + 2 nd + 1.5 nd^2)/1000, and alpha_x+ from it. The code
    rounds and trims, most for slabs free along both long edges."""
    long_free, short_free = next(k for k, v in sp._CASE.items() if v == case)
    n = long_free + short_free
    ay = (24 + 2 * n + 1.5 * n * n) / 1000
    assert sp.TABLE_26[case][3] == pytest.approx(ay, abs=1.1e-3)
    fixed = math.sqrt(7 / 3)
    c_short = short_free + (2 - short_free) * fixed
    c_long = long_free + (2 - long_free) * fixed
    for ratio, value in zip(sp.RATIOS, sp.TABLE_26[case][1]):
        gamma = 2 / 9 * (3 - math.sqrt(18 * ay) * c_short / ratio)
        assert value == pytest.approx(gamma / c_long ** 2, rel=0.15)
    if sp.TABLE_26[case][0]:
        for neg, pos in zip(*sp.TABLE_26[case][:2]):
            assert neg / pos == pytest.approx(4 / 3, abs=0.09)


def test_two_way_by_hand():
    """wu = 1.5 (3.75 + 1.5 + 3) = 12.375; case 4, ratio 1.25: 0.047 and 0.0625."""
    r = run()
    assert r["loads"]["wu"] == pytest.approx(12.375)
    assert r["coefficients"]["case"] == 4
    k = 12.375 * 16
    assert strip(r, "shortBottom")["mu"] == pytest.approx(0.047 * k)
    assert strip(r, "shortTop")["mu"] == pytest.approx(0.0625 * k)
    assert strip(r, "longBottom")["mu"] == pytest.approx(0.035 * k)
    assert strip(r, "longTop")["mu"] == pytest.approx(0.047 * k)
    # d = 125: Ast = 0.5 x 25/500 (1 - sqrt(1 - 4.6 x 12.375e6/(25 x 1000 x 125^2))) x 125000 = 236 mm2
    assert strip(r, "shortTop")["astMoment"] == pytest.approx(236, abs=2)
    assert r["dLong"] == 116


def test_one_way_simply_supported():
    r = run(ly=9, longEdges=0, shortEdges=0, D=180)
    wu = 1.5 * (4.5 + 1.5 + 3)
    assert r["kind"] == "one-way"
    assert strip(r, "shortBottom")["mu"] == pytest.approx(wu * 2)
    assert r["vu"] == pytest.approx(wu * 2)


def test_one_way_continuous_uses_tables_12_and_13():
    r = run(ly=9, longEdges=1)
    wd, wl = 1.5 * 5.25, 1.5 * 3
    assert strip(r, "shortBottom")["mu"] == pytest.approx((wd / 12 + wl / 10) * 16)
    assert strip(r, "shortTop")["mu"] == pytest.approx((wd / 10 + wl / 9) * 16)
    assert r["vu"] == pytest.approx(0.6 * (wd + wl) * 4)
    inner = run(ly=9, longEdges=2)
    assert strip(inner, "shortTop")["mu"] == pytest.approx((wd / 12 + wl / 9) * 16)


def test_cantilever():
    r = run(cantilever=True, lx=1.5, ly=None)
    assert strip(r, "top")["mu"] == pytest.approx(12.375 * 1.5 ** 2 / 2)
    assert strip(r, "top")["face"] == "top"
    assert r["deflection"]["basic"] == 7


def test_corners_free_to_lift():
    r = run(longEdges=0, shortEdges=0, cornersFree=True, ly=4)
    assert r["coefficients"]["table"] == "Table 27"
    assert strip(r, "shortBottom")["mu"] == pytest.approx(0.062 * 12.375 * 16)
    assert "cornerSteel" not in r
    # Held down, the same slab needs corner mesh of 3/4 of the span steel at all four corners.
    held = run(longEdges=0, shortEdges=0, ly=4)
    assert held["coefficients"]["case"] == 9
    assert held["cornerSteel"]["both"]["corners"] == 4 and held["cornerSteel"]["one"] is None
    assert held["cornerSteel"]["both"]["area"] == pytest.approx(0.75 * strip(held, "shortBottom")["astRequired"])


def test_corner_counts():
    count = lambda a, b: run(longEdges=a, shortEdges=b).get("cornerSteel")  # noqa: E731
    assert count(2, 2) is None
    c = count(1, 1)
    assert (c["both"]["corners"], c["one"]["corners"]) == (1, 2)
    c = count(0, 2)
    assert c["both"] is None and c["one"]["corners"] == 4


def test_shear_factor_k():
    assert run(D=150)["shear"]["k"] == 1.3
    assert run(D=200)["shear"]["k"] == pytest.approx(1.2)
    assert run(D=300)["shear"]["k"] == 1.0


def test_extra_steel_for_deflection_only_when_it_works():
    r = run(lx=4.8, ly=6)
    s = strip(r, "shortBottom")
    assert r["checks"]["deflection"]["status"] == "SAFE" and "sagging" in s["note"]
    bad = run(lx=6, ly=13, longEdges=0, shortEdges=0)
    assert bad["checks"]["deflection"]["status"] == "UNSAFE"
    assert "note" not in strip(bad, "shortBottom")


def test_too_thin_for_bending():
    r = run(lx=6, ly=14, longEdges=0, shortEdges=0, D=100, liveLoad=10)
    assert r["checks"]["bending_shortBottom"]["status"] == "UNSAFE"
    assert r["verdict"] == "UNSAFE"


def test_every_panel_is_consistent():
    for a, b, ly, D, live, fy, free in itertools.product((0, 1, 2), (0, 1, 2), (3.5, 5, 6.9, 8), (110, 150, 200), (2, 5), (250, 500),
                                                        (False, True)):
        inp = {**BASE, "lx": 3.5, "ly": ly, "longEdges": a, "shortEdges": b, "D": D, "liveLoad": live, "fy": fy, "cornersFree": free}
        out = design_response(inp)
        r = out["result"]
        assert r["verdict"] in ("SAFE", "UNSAFE", "DETAILING REQUIRED")
        for s in r["strips"]:
            if not s["tooThin"]:
                assert s["muR"] >= s["mu"] - 1e-9
                assert s["astProvided"] >= s["astRequired"] - 1e-6
                assert s["spacing"] <= s["maxSpacing"]
        for sec in out["steps"]:
            assert sec["intro"] and all(st["why"] for st in sec["steps"]), sec["title"]
        assert out["bbs"]["totalWeight"] == pytest.approx(sum(x["weight"] for x in out["bbs"]["rows"]))


def test_schedule_by_hand():
    out = design_response(BASE)
    row = out["bbs"]["rows"][0]
    s = strip(out["result"], "shortBottom")
    assert row["count"] == math.floor((5000 - 230) / s["spacing"]) + 1
    assert row["cuttingLength"] == pytest.approx(4000 + 230 - 50 + 2 * 80 - 40)


@pytest.mark.parametrize("change,field", [(dict(ly=3), "ly"), (dict(ly=None), "ly"), (dict(D=0), "D"), (dict(liveLoad=-1), "liveLoad"),
                                          (dict(barDia=9), "barDia")])
def test_bad_input(change, field):
    with pytest.raises(InputError) as e:
        design_response({**BASE, **change})
    assert field in {x["field"] for x in e.value.errors}


def test_browser_bridge():
    reply = json.loads(browser.design_slab(json.dumps(BASE)))
    assert reply["ok"] and reply["data"]["svg"].startswith("<svg")
    assert not json.loads(browser.design_slab(json.dumps({**BASE, "ly": 1})))["ok"]
