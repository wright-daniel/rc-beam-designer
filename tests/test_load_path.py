"""Loads handed from slab to beam to column to footing, and 30% of the other
earthquake direction. The expected numbers are worked out apart from the code."""

import math

import pytest

from service.beam_service import design_response as beam
from service.column_footing_service import column_response as column, footing_response as footing
from service.slab_service import design_response as slab

SLAB = dict(lx=4, ly=5, D=150, cover=20, barDia=8, distBarDia=8, fck=25, fy=500, floorFinish=1.5, liveLoad=3, longEdges=1, shortEdges=1)
BEAM = dict(b=300, D=500, cover=30, mainBarDia=16, fck=25, fy=500, span=5, loads=dict(dead=15, live=8))
COLUMN = dict(shape="rect", b=400, D=500, height=3, ends="fixed", cover=40, fck=25, fy=500, pDead=600, pLive=250)
QUAKE = dict(mode="given", axial=100, mx=80, my=60)


def _mid_moment(load, L, n=4000):
    """Mid-span moment of a simple beam under load(x), by adding thin strips."""
    dx = L / n
    xs = [(k + 0.5) * dx for k in range(n)]
    left = sum(load(x) * (L - x) / L * dx for x in xs)
    return left * L / 2 - sum(load(x) * (L / 2 - x) * dx for x in xs if x < L / 2)


@pytest.mark.parametrize("ly", [4, 5, 6.5, 8])
def test_two_way_slab_loads_give_the_real_mid_span_moment(ly):
    out = slab({**SLAB, "ly": ly, "D": 180})
    g, lx = 0.18 * 25 + 1.5, 4
    long, short = out["passOn"]["ways"]
    for way, L in ((long, ly), (short, lx)):
        depth = lambda x: min(x, L - x, lx / 2)  # 45 degree lines  # noqa: E731
        assert way["add"]["dead"] * L * L / 8 == pytest.approx(_mid_moment(lambda x: g * depth(x), L), rel=0.003)
        assert way["set"]["span"] == L
    # Even loads must not lose any of the slab's weight
    assert 2 * long["add"]["dead"] * ly + 2 * short["add"]["dead"] * lx >= g * lx * ly


def test_one_way_and_cantilever_slabs():
    one, = slab({**SLAB, "ly": 9, "D": 200, "longEdges": 0})["passOn"]["ways"]
    assert one["add"] == {"dead": pytest.approx(6.5 * 2), "live": pytest.approx(3 * 2)}
    alone, held = slab({**SLAB, "lx": 1.5, "cantilever": True})["passOn"]["ways"]
    assert alone["add"]["torsion"] == pytest.approx((5.25 + 3) * 1.5 ** 2 / 2, abs=0.01)
    assert "torsion" not in held["add"] and held["set"]["torsion"] == ""


def test_beam_reactions():
    own = 25 * 0.3 * 0.5
    inner, outer = beam(BEAM)["passOn"]["ways"]
    assert outer["add"] == {"pDead": pytest.approx((15 + own) * 2.5, abs=0.01), "pLive": 20}
    assert inner["add"]["pDead"] == pytest.approx(2 * outer["add"]["pDead"], abs=0.02)
    point = beam({**BEAM, "loads": dict(dead=0, live=0, selfWeight=False, points=[dict(dead=100, live=40, at=1)])})["passOn"]["ways"][1]
    assert point["add"] == {"pDead": 80, "pLive": 32}
    inner, outer = beam({**BEAM, "supportType": "continuous"})["passOn"]["ways"]
    assert outer["joint"]["mxDead"] == pytest.approx((15 + own) * 25 / 12, abs=0.01)
    assert inner["joint"] == {"mxDead": 0, "mxLive": pytest.approx(8 * 25 / 12, abs=0.01)}
    assert inner["add"]["pDead"] == pytest.approx(1.15 * (15 + own) * 5, abs=0.01)
    held, = beam({**BEAM, "span": 2, "supportType": "cantilever"})["passOn"]["ways"]
    assert held["joint"]["mxDead"] == pytest.approx((15 + own) * 2, abs=0.01)


def test_earthquake_data_goes_along_with_the_beam():
    eq = dict(mode="estimate", zone="IV", soil="soft", importance=1.2, storeys=4, storeyHeight=3.2, bays=3, frameSpacing=4, floorWeight=12)
    out = beam({**BEAM, "D": 600, "supportType": "continuous", "ductile": True, "loads": {**BEAM["loads"], "earthquake": eq}})
    inner, outer = out["passOn"]["ways"]
    cap = out["result"]["loads"]["capacityShear"]
    assert inner["set"]["beamStrength"] == pytest.approx(cap["msagging"] + cap["mhogging"], abs=0.01)
    assert outer["set"]["beamStrength"] == pytest.approx(max(cap["msagging"], cap["mhogging"]), abs=0.01)
    assert (inner["set"]["eqZone"], inner["set"]["eqStoreys"], inner["set"]["eqBeamSpan"], inner["set"]["ductile"]) == ("IV", 4, 5, "yes")


def test_column_to_footing():
    out = column({**COLUMN, "mxDead": 20})
    f = out["passOn"]["ways"][0]["set"]
    assert f["pDead"] == pytest.approx(600 + 25 * 0.4 * 0.5 * 3) and f["mxDead"] == 20 and f["quake"] == ""
    body = {k: f[k] for k in ("colShape", "colB", "colD", "colFck", "colBarDia", "colBars", "pDead", "pLive", "mxDead")}
    assert footing({**body, "sbc": 200, "depth": 1.5, "fck": 25, "fy": 500, "cover": 50})["result"]["verdict"] == "SAFE"


def test_nothing_is_handed_on_from_a_failed_or_loadless_design():
    assert slab({**SLAB, "lx": 6, "ly": 7, "D": 100, "liveLoad": 10})["passOn"] is None
    assert beam({**{k: v for k, v in BEAM.items() if k != "loads"}, "mu": 80, "vu": 60})["passOn"] is None


def test_thirty_percent_of_the_other_direction():
    both = column({**COLUMN, "ductile": True, "earthquake": QUAKE})["result"]["cases"]
    one = column({**COLUMN, "ductile": True, "earthquake": {**QUAKE, "both": False}})["result"]["cases"]
    x = next(c for c in both if c["name"] == "1.5 (DL + EL), x + 30% y")
    assert (x["mx0"], x["my0"]) == (pytest.approx(120), pytest.approx(0.3 * 90))
    assert x["pu"] == pytest.approx(1.5 * 615 + 1.5 * 100 * 1.3)
    alone = next(c for c in one if c["name"] == "1.5 (DL + EL), x")
    assert alone["my0"] == 0 and alone["pu"] == pytest.approx(1.5 * 615 + 150)
    assert max(c["use"] for c in both) <= 1
    # A round column feels the two together
    circ = {**COLUMN, "shape": "circ", "D": 500, "ductile": True, "earthquake": {"mode": "given", "mx": 80, "my": 80}}
    c = next(c for c in column(circ)["result"]["cases"] if c["quake"])
    assert math.hypot(c["mx0"], c["my0"]) == pytest.approx(1.2 * 80 * math.hypot(1, 0.3))


def test_footing_gets_thirty_percent_too():
    base = dict(colShape="rect", colB=400, colD=500, colFck=25, colBarDia=16, colBars=8, pDead=600, pLive=250, sbc=200, depth=1.5, fck=25, fy=500, cover=50)
    eq = dict(axial=50, mx=80, my=80)
    both = footing({**base, "earthquake": eq})["result"]
    one = footing({**base, "earthquake": {**eq, "both": False}})["result"]
    assert both["verdict"] == one["verdict"] == "SAFE"
    assert both["L"] * both["B"] > one["L"] * one["B"]
