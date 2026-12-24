"""Sloping ground, strips of load, gravity and counterfort walls: hand calculations, equilibrium and random walls."""

import json
import math
import random

import pytest

import retaining_wall as rw
from counterfort_wall import _build, design_counterfort
from gravity_wall import _cut, design_gravity
from retaining_wall import design_wall, validate
from service import browser, wall_service
from service.beam_service import InputError

BASE = {"height": 4.0, "depth": 1.0, "gamma": 18, "phi": 30, "mu": 0.5, "sbc": 200, "fck": 25, "fy": 500, "cover": 50}
EVERY = {"cantilever": design_wall, "gravity": design_gravity, "counterfort": design_counterfort}


def test_slope_pressure_against_tables():
    # Rankine's table for phi = 30: Ka along the slope is 0.350 at 10 degrees and 0.414 at 20
    for slope, table in ((10, 0.350), (20, 0.414)):
        assert rw._ka(30, slope) / math.cos(math.radians(slope)) == pytest.approx(table, abs=0.001)
    assert rw._ka(30, 1e-9) == pytest.approx(rw._ka(30))


def test_earthquake_formula_ends_in_rankine():
    for slope in (0, 10, 20):
        assert rw._kae(30, 0.0, 0.0, 1, slope) == pytest.approx(rw._ka(30, slope), rel=1e-9)
        assert rw._kae(30, 0.08, 0.0, 1, slope) > rw._ka(30, slope)


def test_sloping_ground_by_hand():
    size = {"stem": 400, "base": 500, "B": 3400, "toe": 800, "key": 0}
    r = design_wall({**BASE, **size, "slope": 15})
    first, k = r["rows"][0], rw._ka(30, 15)
    H = 5.0 + 2.2 * math.tan(math.radians(15))
    assert first["P"] == pytest.approx(k * 9 * H * H)
    assert first["Mo"] == pytest.approx(k * 9 * H**3 / 3)
    assert first["drag"] == pytest.approx(first["P"] * math.tan(math.radians(15)))
    wedge = next(x for x in r["weights"] if x["name"] == "Sloping earth")
    assert wedge["w"] == pytest.approx(18 * 2.2 * 2.2 * math.tan(math.radians(15)) / 2)
    assert first["W"] == pytest.approx(sum(x["w"] for x in r["weights"]))


def test_too_steep_a_slope_is_refused():
    assert any(e["field"] == "slope" for e in validate({**BASE, "slope": 30}))
    assert not validate({**BASE, "slope": 20})
    assert any(e["field"] == "slope" for e in validate({**BASE, "slope": 20, "zone": "V"}))


def test_strip_of_load():
    # A very wide strip is a load everywhere, against a wall that cannot move: K = 1
    p, m = rw._strip_push(10, 0, 5000, 4)
    assert p == pytest.approx(10 * 4, rel=0.01) and m == pytest.approx(10 * 8, rel=0.01)
    near, far = rw._strip_push(20, 1, 2, 5)[0], rw._strip_push(20, 6, 2, 5)[0]
    assert near > far > 0
    assert design_wall({**BASE, "strip": 30, "stripFrom": 1, "stripWidth": 3})["cost"] > design_wall(BASE)["cost"]


def test_gravity_wall_by_hand():
    i = {**BASE, "water": 0.0, "surcharge": 0.0}
    r = _cut(i, {"top": 500, "front": 0, "back": 2000}, rw._cases(i)[0], 5.0, 5.0, 0.0)
    W, M = 24 * 2.5 + 24 * 5 + 18 * 5, 60 * 0.25 + 120 * (0.5 + 2 / 3) + 90 * (2.5 - 2 / 3)
    assert r["W"] == pytest.approx(W) and r["Ms"] == pytest.approx(M)
    assert r["P"] == pytest.approx(75) and r["Mo"] == pytest.approx(125)
    assert r["over"] == pytest.approx(M / 125) and r["slide"] == pytest.approx(0.5 * W / 75)
    x = (M - 125) / W
    assert r["soil"][0]["qToe"] == pytest.approx(W / 2.5 * (1 + 6 * (1.25 - x) / 2.5))


def test_gravity_wall_is_never_stretched():
    r = design_gravity({**BASE, "zone": "IV"})
    assert r["verdict"] == "SAFE" and r["steel"] == 0
    assert r["checks"]["bendingTension"]["provided"] >= -1e-9


def test_counterfort_by_hand():
    i = {**BASE, "height": 6.0, "depth": 1.0, "water": 0.0, "surcharge": 0.0}
    r = _build(i, {"stem": 250, "base": 500, "B": 4500, "toe": 1000, "key": 0, "span": 3000, "rib": 300})
    hs = 6.5
    assert r["press"] == pytest.approx(18 / 3 * hs)
    assert r["stemBars"]["mu"] == pytest.approx(1.5 * 39 * 9 / 10)
    assert r["ribBars"]["mu"] == pytest.approx(1.5 * 3 * hs**3)  # Ka gamma h^3 / 6 = h^3
    assert r["ribBars"]["vu"] == pytest.approx(1.5 * 3 * 3 * hs**2)
    lean = 3.25 / hs
    assert r["ribBars"]["net"] == pytest.approx(r["ribBars"]["vu"] - r["ribBars"]["mu"] * 1000 * lean / r["ribBars"]["d"])
    # the steel alone, at its lever arm, carries the moment
    assert r["ribBars"]["astProvided"] * 0.87 * 500 * r["ribBars"]["d"] / 1e6 > r["ribBars"]["mu"]
    # the level ties can hang the whole push of the slab on the rib
    assert r["levelTies"]["astProvided"] * 0.87 * 415 / 1000 >= 1.5 * 39 * 2.7


def _random(rnd):
    i = {**BASE, "height": rnd.choice([1.5, 3, 4.5, 6]), "depth": rnd.choice([1.0, 1.5]), "phi": rnd.choice([27, 30, 34]), "sbc": rnd.choice([200, 300]), "surcharge": rnd.choice([0, 5, 10]), "zone": rnd.choice([None, "III", "IV"])}
    if rnd.random() < 0.5:
        i["slope"] = rnd.choice([5, 10, 15])
    if rnd.random() < 0.4:
        i.update(strip=20, stripFrom=rnd.choice([0, 1, 3]), stripWidth=3)
    if rnd.random() < 0.4:
        i.update(water=1.5, drain=rnd.choice([None, "yes"]))
    return {k: v for k, v in i.items() if v is not None}


def test_random_walls_pass_or_say_why():
    rnd, passed = random.Random(4), 0
    for _ in range(14):
        i = _random(rnd)
        assert not validate(i)
        for name, design in EVERY.items():
            r = design(i)
            bad = [k for k, c in r["checks"].items() if c["status"] == "UNSAFE"]
            assert (r["verdict"] == "SAFE") == (not bad), (name, i)
            assert rw._stands({"water": 0.0, "surcharge": 0.0, **i}, r["rows"]) or bad
            passed += r["verdict"] == "SAFE"
    assert passed >= 34


def test_blocked_drains_are_worse_and_never_hidden():
    for kind in EVERY:
        r = EVERY[kind]({**BASE, "water": 3.5, "drain": "yes"})
        assert r["blocked"]["over"] < r["checks"]["overturning"]["provided"]
        assert r["blocked"]["slide"] < r["checks"]["sliding"]["provided"]
        assert EVERY[kind]({**BASE, "water": 3.5})["blocked"] is None


def test_comparison_never_recommends_a_failing_wall():
    easy = wall_service.compare_response({**BASE, "stem": 300})
    assert [x["kind"] for x in easy["rows"]] == ["cantilever", "gravity", "counterfort"]
    assert easy["best"] == min((x for x in easy["rows"] if x["passes"]), key=lambda x: x["cost"])["kind"]
    hard = wall_service.compare_response({**BASE, "height": 7.0, "sbc": 60, "zone": "V"})
    assert hard["best"] is None and all(x["fails"] for x in hard["rows"])


def test_tall_walls_favour_ribs():
    cost = lambda h: {x["kind"]: x["cost"] for x in wall_service.compare_response({**BASE, "height": h, "depth": 1.5, "sbc": 300})["rows"]}  # noqa: E731
    low, tall = cost(2.5), cost(7.5)
    assert low["cantilever"] < low["counterfort"] and tall["counterfort"] < tall["cantilever"]


@pytest.mark.parametrize("kind", ["gravity", "counterfort"])
def test_whole_answer(kind):
    d = wall_service.wall_response({**BASE, "kind": kind, "slope": 10, "water": 2, "drain": "yes", "zone": "III", "length": 10})
    assert d["result"]["kind"] == kind and d["svg"].startswith("<svg") and len(d["steps"]) >= 4
    states = {g["name"]: g["state"] for g in d["ground"]}
    assert states["Slide of the whole hillside"] == states["Sinking of the ground"] == "open"
    assert states["Water behind the wall"] == "assumed"
    assert (d["bbs"]["rows"] == []) == (kind == "gravity")
    assert wall_service.wall_xlsx({**BASE, "kind": kind})[:2] == b"PK"


@pytest.mark.parametrize("kind", ["gravity", "counterfort"])
def test_failing_kinds_get_passing_fixes(kind):
    request = {**BASE, "height": 6.0, "sbc": 110, "zone": "IV", "water": 3, "kind": kind}
    d = wall_service.wall_response(request)
    assert d["result"]["verdict"] == "UNSAFE" and d["suggestions"]["problems"]
    for o in d["suggestions"]["options"]:
        assert not set(o["changes"]) & {"sbc", "phi", "gamma", "mu", "zone", "surcharge", "water"}
        assert wall_service.wall_response({**request, **o["changes"]})["result"]["verdict"] == "SAFE"


def test_browser_and_bad_input():
    reply = json.loads(browser.compare_walls(json.dumps(BASE)))
    assert "gravity" in json.dumps(reply)
    with pytest.raises(InputError):
        wall_service.compare_response({**BASE, "strip": 20})
    with pytest.raises(InputError):
        wall_service.wall_response({**BASE, "slope": -5})
