"""Piles in the layers of a borehole, against sums done by hand (IS 2911-1-2:2010 Annex B)."""

import math

import pytest

import borehole
import building
import building_design

BASE = dict(xs=[4, 4], ys=[4, 4], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=100, footDepth=1.5, fck=25, foot="pile")
CLAY = [[2, "fill", None, None, None, None], [10, "clay", 6, 40, None, 18], [30, "stiffClay", 25, 120, None, 19]]
D, TIP, SIDE = 0.5, math.pi / 4 * 0.25, math.pi * 0.5


def test_clay_by_hand():
    got = borehole.one_pile(borehole.rows(CLAY), 0, D, 1.5, 12)  # 0.5 m in fill, 8 m in clay, 3.5 m in stiff clay
    skin = SIDE * (1.0 * 40 * 8 + 0.36 * 120 * 3.5)  # alpha from IS 2911 Fig. 2
    assert got["skin"] == pytest.approx(skin) and got["end"] == pytest.approx(9 * 120 * TIP)
    assert got["safe"] == pytest.approx((skin + 9 * 120 * TIP) / 2.5) and got["stop"] is None
    assert [p["skin"] for p in got["parts"]][0] == 0  # fill carries nothing


def test_the_charts_of_the_pile_standard():
    assert [borehole.alpha(c) for c in (15, 40, 60, 100, 140, 400)] == [1, 1, 0.75, 0.44, 0.31, 0.27]
    nq = [borehole._bearing(p)[0] for p in (20, 25, 30, 35, 40, 45)]
    assert nq == pytest.approx([6.4, 10, 20, 48, 118, 350], rel=0.01)


def test_count_by_hand():
    layers = [[5, "silt", 5, None, None, None], [30, "sand", 20, None, None, None]]
    got = borehole.one_pile(borehole.rows(layers), 0, D, 1.5, 10)  # 3.5 m in silt, 6.5 m in sand
    skin = SIDE * (5 / 0.6 * 3.5 + 20 / 0.5 * 6.5)
    assert got["skin"] == pytest.approx(skin)
    assert got["end"] == pytest.approx(130 * 20 * TIP)  # 13 x 20 x 13 is more than the most allowed
    assert got["safe"] == pytest.approx((skin + got["end"]) / 4)


def test_sand_with_an_angle_by_hand():
    got = borehole.one_pile(borehole.rows([[40, "sand", None, None, 32, 19]]), 50, D, 1.5, 12)
    f = math.radians(32)
    # The pressure grows down to 7.5 m, 15 widths, and then stays.
    skin = SIDE * math.tan(f) * 19 * ((7.5 ** 2 - 1.5 ** 2) / 2 + 7.5 * 6)
    nq = math.exp(math.pi * math.tan(f)) * math.tan(math.pi / 4 + f / 2) ** 2
    chart = 20 * (48 / 20) ** 0.4  # IS 2911 Fig. 1: 20 at 30 degrees, 48 at 35, on a logarithmic scale
    end = TIP * (19 * 7.5 * chart + 0.5 * (19 - 9.81) * D * 2 * (nq + 1) * math.tan(f))
    assert got["skin"] == pytest.approx(skin, rel=2e-3) and got["end"] == pytest.approx(end)


def test_nothing_is_made_up():
    known = borehole.rows([[10, "clay", 12, None, None, None], [30, "sand", None, None, None, None]])
    got = borehole.one_pile(known, 0, D, 1.5, 12)
    assert got["safe"] == 0
    said = borehole.missing(known, 1.5, 13.5)
    assert any("Layer 1" in t and "shear strength" in t for t in said) and any("Layer 2" in t and "N-value" in t for t in said)


def test_weak_layer_just_below_the_tip_decides():
    good = [[12, "stiffClay", None, 120, None, None], [30, "stiffClay", None, 120, None, None]]
    weak = [[12, "stiffClay", None, 120, None, None], [30, "softClay", None, 15, None, None]]
    one = lambda rows: borehole.one_pile(borehole.rows(rows), 0, D, 1.5, 9.5)["end"]  # noqa: E731
    assert one(good) == pytest.approx(9 * 120 * TIP) and one(weak) == pytest.approx(9 * 15 * TIP)


def test_no_pile_past_the_borehole_or_into_rock():
    assert borehole.one_pile(borehole.rows(CLAY), 0, D, 1.5, 28)["stop"] == "depth"
    rock = borehole.rows([*CLAY[:2], [15, "stiffClay", None, 120, None, None], [18, "rock", None, None, None, None]])
    assert borehole.one_pile(rock, 0, D, 1.5, 13.5)["stop"] is None  # just down to it
    assert borehole.one_pile(rock, 0, D, 1.5, 14)["stop"] == "rock"


@pytest.mark.parametrize("layers, say", [
    ([[5, "clay", None, 40, None, None], [4, "sand", 10, None, None, None]], "deeper"),
    ([[5, "mud", None, None, None, None]], "kind"),
    ([[5, "clay", 300, None, None, None]], "N-value"),
    ([[5, "sand", None, 40, None, None]], "clay and silt only"),
    ([[5, "clay", None, None, 30, None]], "sand"),
    ([[5, "clay", None, float("nan"), None, None]], "strength"),
    ([[None, "clay", None, 40, None, None]], "underside"),
])
def test_wrong_layers_are_refused(layers, say):
    assert any(say in m for m in borehole.problems(layers))
    assert any(e["field"] == "layers" for e in building.validate({**BASE, "layers": layers}))


def test_building_uses_the_layers():
    plain = building_design.design(BASE)
    d = building_design.design({**BASE, "layers": CLAY})
    said = d["loads"]["piles"]
    assert said["bored"]["stop"] is None and said["length"] + 1.5 + 3 * said["dia"] / 1000 <= 30 + 1e-6
    assert said["safe"] == pytest.approx(borehole.one_pile(borehole.rows(CLAY), None, said["dia"] / 1000, 1.5, said["length"])["safe"], abs=1)
    assert said["count"] * said["length"] < plain["loads"]["piles"]["count"] * plain["loads"]["piles"]["length"]  # firmer clay further down
    assert any("layers in your soil report" in t["text"] for t in d["todo"])
    assert any("filled ground" in w for w in d["loads"]["warnings"])


def test_short_borehole_is_not_a_pass():
    d = building_design.design({**BASE, "layers": [[2, "fill", None, None, None, None], [6, "clay", None, 40, None, None]]})
    assert any(p["state"] != "ok" for p in d["parts"] if p["kind"] == "footing")
    assert any("deep enough" in t["text"] for t in d["todo"])


def test_loads_from_the_report_are_used():
    given = {"pileDia": 600, "pileLength": 15, "pileSafe": 700, "pilePull": 60, "pilePush": 3}
    few = building_design.design({**BASE, **given, "pilePush": 80, "pilePull": 200})["loads"]["piles"]
    many = building_design.design({**BASE, **given})["loads"]["piles"]
    assert few["safe"] == many["safe"] == 700 and many["count"] > few["count"]  # more piles share the push
    d = building_design.design({**BASE, **given, "pilePush": 80, "pilePull": 200})
    assert all(p["state"] == "ok" for p in d["parts"] if p["kind"] == "footing")
    assert any(e["field"] == "pilePush" for e in building.validate({**BASE, "pilePush": 50}))
