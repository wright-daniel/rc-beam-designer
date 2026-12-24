"""Piles and their caps against sums done by hand, and how the building uses them."""

import math

import pytest

import building
import building_design
import fixes
import piles

CLAY = {"type": "clay", "cu": 50.0, "alpha": 0.7}


def test_a_guessed_strength_never_uses_more_than_the_older_values():
    assert [piles.soil("clay", s, None)["alpha"] for s in (50, 100, 200)] == [0.7, 0.5, 0.4]
    assert piles.soil("clay", 450, None)["alpha"] < 0.3


def _house(floors=5, **more):
    return {"xs": [4, 4], "ys": [4, 4], "off": [], "floors": floors, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "IV", "soil": "medium",
            "soilKind": "unknown", "fck": 25, "fy": 500, "footDepth": 1.5, **more}


def _column(p=1000.0, m=0.0, h=0.0, **more):
    case = lambda f: {"name": "A", "p": f * p, "mx": f * m, "my": 0.0, "hx": f * h, "hy": 0.0}  # noqa: E731
    return {"id": "A1", "at": [0.0, 0.0], "sides": [400, 400], "colB": 400, "colD": 400, "colFck": 25, "colBarDia": 16, "colBars": 8, "fck": 25, "fy": 500, "depth": 1.5,
            "soil": [case(1.0)], "strength": [case(1.5)], **more}


def test_one_pile_in_clay_by_hand():
    got = piles.capacity(CLAY, 400, 12, 1.5)
    skin, end = 0.7 * 50 * math.pi * 0.4 * 12, 9 * 50 * math.pi * 0.04
    assert got["skin"] == pytest.approx(skin)
    assert got["safe"] == pytest.approx((skin + end) / 2.5)
    assert got["pull"] == pytest.approx(skin / 3 + (25 - 9.81) * math.pi * 0.04 * 12)


def test_a_block_of_sixteen_piles_sinks_before_the_piles_do():
    """Textbook case: 16 piles 0.4 m wide, 12 m long, 1.5 m apart, c = 50, alpha 0.7: the sides of the block carry 8232 kN, the piles alone 8445."""
    side = 3 * 1.5 + 0.4
    tip = 9 * 50 * side ** 2
    assert piles.mass(CLAY, side * side, 4 * side, 0, 12) * 2.5 - tip == pytest.approx(8232, abs=1)
    assert 16 * piles.capacity(CLAY, 400, 12, 1.5)["skin"] == pytest.approx(8445, abs=5)


def test_one_pile_in_sand_by_hand():
    s = piles.soil("sand", 245, 0.0)
    got = piles.capacity(s, 500, 10, 1.5)
    wet, tan = 18 - 9.81, math.tan(math.radians(32))
    # The pressure grows down to 7.5 m (15 x 0.5) and then stays.
    growing, steady = (1.5 + 7.5) / 2 * wet * 6.0, 7.5 * wet * 4.0
    assert got["skin"] == pytest.approx((growing + steady) * tan * math.pi * 0.5, rel=0.005)
    assert math.pi * 0.0625 * 7.5 * wet * 23.18 < got["end"] < math.pi * 0.0625 * 7.5 * wet * 29


def test_water_makes_sand_weaker():
    dry, wet = (piles.capacity(piles.soil("sand", 245, w), 500, 12, 1.5)["safe"] for w in (30.0, 0.0))
    assert dry > 1.5 * wet


def test_pile_loads_by_hand():
    at = [(x, y) for x in (-0.75, 0.75) for y in (-0.75, 0.75)]
    # 1000 / 4 -+ 150 x 0.75 / (4 x 0.75^2)
    assert sorted(piles._reactions(at, 1000, 150, 0)) == pytest.approx([200, 200, 300, 300])


def test_sideways_push_by_hand():
    d, length = 500, 15
    got = piles.sideways(CLAY, d, length, 25)
    ei = 25e6 * math.pi / 64 * 0.5 ** 4
    r = (ei / (0.5 * 180 * 100 / 1.5 * 0.3)) ** 0.25
    assert got["least"] == pytest.approx(3.5 * r)
    # A beam on springs with its head held straight: y = H / (2 b^3 E I) x 1 / 2 with b = 1 / (r sqrt 2)
    b = 1 / (r * math.sqrt(2))
    assert got["y"] == pytest.approx(1000 / (4 * ei * b ** 3))
    assert got["m"] == pytest.approx(1 / (2 * b))


def test_cap_bending_by_hand():
    four = next(x for n, x in piles.LAYOUTS if n.startswith("4 "))
    g = piles.cap(_column(1200), four, 500)
    assert g["verdict"] == "SAFE"
    assert (g["L"], g["B"]) == (2300, 2300)
    # Two piles of 1.5 x 1200 / 4 kN, 0.75 - 0.2 m from the face, over 2.3 m
    assert g["sets"]["x"]["mu"] == pytest.approx(2 * 450 * 0.55 / 2.3)
    assert g["checks"]["punching"]["provided"] <= 0.25 * math.sqrt(25)


def test_push_and_lever_of_the_cap_reach_the_piles():
    four = next(x for n, x in piles.LAYOUTS if n.startswith("4 "))
    c = _column(800, m=60, h=40)
    g = piles.cap(c, four, 500)
    u = piles.under(c, g, CLAY, piles.capacity(CLAY, 500, 15, 1.5), 500, 15)
    w = 2.3 ** 2 * (25 * g["D"] / 1000 + 18 * (1.5 - g["D"] / 1000))
    assert u["most"] == pytest.approx((800 + w) / 4 + (60 + 40 * g["D"] / 1000) * 0.75 / (4 * 0.75 ** 2))
    assert u["push"] == pytest.approx(10)


def test_steel_and_grade_limits():
    for d in piles.DIAMETERS:
        for s in piles._pile_bars(d, 25, 500):
            assert s["n"] >= 6 and s["dia"] >= 12 and s["area"] >= 0.004 * math.pi / 4 * d ** 2
    four = piles.LAYOUTS[1][1]
    assert piles.cap(_column(fck=20), four, 450)["checks"]["concreteGrade"]["status"] == "UNSAFE"


def test_a_heavy_house_on_weak_soil_stands_on_piles():
    d = building_design.design(_house(foot="pile"))
    one, feet = d["loads"]["piles"], [p for p in d["parts"] if p["kind"] == "footing"]
    assert one["bad"] == 0 and all(p["state"] == "ok" for p in feet)
    assert one["count"] == sum(len(p["piles"]) for p in feet)
    load = sum(p["send"]["pDead"] + p["send"]["pLive"] for p in feet)
    assert one["count"] * one["safe"] > load
    assert not d["loads"]["raft"] and not d["loads"]["clashes"]
    kinds = {k["kind"]: k for k in d["loads"]["quantities"]["kinds"]}
    assert kinds["pile"]["concrete"] == pytest.approx(one["count"] * piles.volume(one["dia"], one["length"]))
    assert d["loads"]["quantities"]["bored"]["length"] == one["count"] * one["length"]
    assert all(p["levels"]["top"] < 0 for p in feet)
    # Every pair of neighbouring columns is held together.
    assert len(d["loads"]["ties"]) == 12


def test_the_load_from_a_soil_report_is_used():
    d = building_design.design(_house(foot="pile", pileDia=600, pileLength=18, pileSafe=700))["loads"]["piles"]
    assert (d["dia"], d["length"], d["safe"], d["given"]) == (600, 18, 700, True)


def test_a_report_load_needs_its_size():
    assert "pileSafe" in {e["field"] for e in building.validate(_house(foot="pile", pileSafe=700))}


def test_piles_are_offered_and_really_pass():
    b = _house(7, zone="V")
    f = fixes.fixes(b)
    assert f["plan"]["left"] == 0 and f["plan"]["set"]["foot"] == "pile"
    assert any("test-loaded" in x for x in f["plan"]["open"]) and any("only assumed" in x for x in f["plan"]["open"])
    after = building_design.design({**b, **f["plan"]["set"]})
    assert all(p["state"] == "ok" for p in after["parts"])


def test_old_choices_stay_without_piles():
    assert building_design.design(_house(2))["loads"]["piles"] is None
