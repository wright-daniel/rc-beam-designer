"""Safe soil pressure from the layers (bearing.py), against sums by hand with the printed tables of IS 6403:1981."""

import math

import pytest

import bearing
import borehole
import building as B
import building_design as D

HOUSE = {"xs": [4, 4], "ys": [4, 4], "floors": 2, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "zone": "III", "soil": "medium",
         "soilKind": "sand", "sbc": 200, "sbcSource": "report"}
SAND = [[15, "sand", 20, None, None, 18, None]]
CLAY = [[15, "clay", None, 60, None, 18, 0.1]]


def rows(layers):
    return borehole.rows(layers)


def test_table_1():
    assert bearing.factors(30) == pytest.approx((18.40, 22.40)) and bearing.factors(40) == pytest.approx((64.20, 109.41))
    assert 18.40 < bearing.factors(32.5)[0] < (18.40 + 33.30) / 2  # never more than a straight line between two rows


def test_dense_sand_by_hand():
    # phi 40, square 2 m, 1.5 m deep, dry: q = 27. 27 x 63.2 x 1.2 + 0.5 x 2 x 18 x 109.41 x 0.6
    got = bearing.strength(rows([[15, "sand", None, None, 40, 18, None]]), 20, 1.5, (2, 2))
    assert got["net"] == pytest.approx(27 * 63.2 * 1.2 + 18 * 109.41 * 0.6, rel=1e-6)


def test_water_at_the_footing_halves_the_width_part():
    # Water at 1.5 m does not change q, only W' = 0.5; half way down one width it is 0.75.
    size, layers = (2, 2), rows([[15, "sand", None, None, 40, 18, None]])
    q, w = 27 * 63.2 * 1.2, 18 * 109.41 * 0.6
    assert bearing.strength(layers, 1.5, 1.5, size)["net"] == pytest.approx(q + 0.5 * w)
    assert bearing.strength(layers, 2.5, 1.5, size)["net"] == pytest.approx(q + 0.75 * w)
    assert bearing.strength(layers, 0, 1.5, size)["net"] == pytest.approx((27 - 9.81 * 1.5) * 63.2 * 1.2 + 0.5 * w)
    assert bearing.strength(layers, None, 1.5, size)["net"] == bearing.strength(layers, 0, 1.5, size)["net"]


def test_loose_sand_gives_way_locally():
    # phi 28: only the local formula, with atan(0.67 tan 28) = 19.61 degrees.
    got = bearing.strength(rows([[15, "looseSand", None, None, 28, 17, None]]), 20, 1.0, (1.5, 1.5))["net"]
    nq, ny = bearing.factors(math.degrees(math.atan(0.67 * math.tan(math.radians(28)))))
    assert 3.94 < nq < 6.40 and got == pytest.approx(17 * (nq - 1) * 1.2 + 0.5 * 1.5 * 17 * ny * 0.6)


def test_n_value_through_figure_1():
    one = lambda n: bearing._angle({"phi": None, "n": n}, float(n))  # noqa: E731
    assert one(10) == 30 and one(30) == 36 and one(3) is None
    assert bearing._angle({"phi": 33, "n": 50}, 50.0) == 33  # the measured angle comes first


def test_silt_that_sticks_by_hand():
    # c 40, phi 7, tested without letting the water out. Under 28 degrees only the local formula: 2/3 c and atan(0.67 tan 7) = 4.70 degrees.
    layers = [[15, "silt", 7, 40, 7, 19, None]]
    assert borehole.problems(layers) == [] and borehole.problems([[15, "silt", 7, None, 7, 19, None]])  # so little friction only together with c
    low = math.degrees(math.atan(0.67 * math.tan(math.radians(7))))
    nc, (nq, ny) = 5.14 + (6.49 - 5.14) * low / 5, bearing.factors(low)
    got = bearing.strength(rows(layers), 20, 1.5, (2, 2))["net"]
    assert got == pytest.approx(2 / 3 * 40 * nc * 1.2 + 28.5 * (nq - 1) * 1.2 + 19 * ny * 0.6, rel=0.002)
    assert got > 5 * bearing.strength(rows([[15, "silt", 7, 0.0, 7, 19, None]]), 20, 1.5, (2, 2))["net"]


def test_clay_by_hand():
    got = bearing.one(rows(CLAY), 1.0, 1.5, (3, 2))
    assert got["net"] == pytest.approx(5.14 * 60 * (1 + 0.2 * 2 / 3)) and got["strength"] == pytest.approx(got["net"] / 3)
    assert got["safe"] == pytest.approx(min(got["strength"], got["sinking"]) + 1.5 * 18)


def test_a_soft_layer_below_decides():
    layers = [[3, "stiffClay", None, 120, None, 19, 0.1], [20, "softClay", None, 25, None, 17, 0.4]]
    got = bearing.strength(rows(layers), 1, 1.5, (2, 2))
    # 1.5 m down the load has spread to 3.5 x 3.5 m.
    assert got["layer"] == 2 and got["net"] == pytest.approx(5.14 * 25 * 1.2 * 3.5 ** 2 / 4)
    assert bearing.strength(rows(layers), 1, 1.5, (0.6, 0.6))["layer"] == 1  # too narrow to reach it


def test_sinking_limit_is_where_the_estimate_reaches_it():
    import settle
    known = rows(SAND)
    got = bearing.one(known, 2, 1.5, (3, 3))
    assert settle.squeeze(known, 1.5, (3, 3), got["sinking"] * 9, water=2)["high"] == pytest.approx(got["limit"])


@pytest.mark.parametrize("layers, says", [
    ([[15, "fill", 10, None, None, 17, None]], "filled ground"), ([[15, "rock", None, None, None, None, None]], "rock"),
    ([[15, "clay", 10, None, None, 18, None]], "no shear strength"), ([[15, "sand", None, None, None, 18, None]], "no N-value"),
    ([[15, "looseSand", 2, None, None, 16, None]], "too loose"), ([[2, "sand", 20, None, None, 18, None]], "stops at")])
def test_nothing_is_made_up(layers, says):
    got = bearing.value({**HOUSE, "layers": layers, "water": 3})
    assert says in got["why"]
    ground = B.ground({**HOUSE, "layers": layers, "water": 3, "sbcSource": "layers", "sbc": None})
    assert ground["source"] == "assumed" and says in ground["why"]


def test_weakest_borehole_counts():
    alone = bearing.value({**HOUSE, "layers": CLAY, "water": 3})
    both = bearing.value({**HOUSE, "layers": CLAY, "water": 3, "bores": [{"name": "BH-2", "layers": [[15, "clay", None, 40, None, 18, 0.1]]}]})
    assert both["sbc"] < alone["sbc"] and both["bore"] == "BH-2"


def design(**more):
    return D.design({**HOUSE, **more})


def test_a_report_is_compared_and_never_replaced():
    got = design(layers=CLAY, water=3)["loads"]
    assert got["ground"]["sbc"] == 200 and got["ground"]["source"] == "report"
    look = got["bearing"]
    assert look["value"] < 200 and "which is more" in look["text"] and look["rows"]
    assert got["bearing"]["state"] == ("low" if look["over"] else "ok")


def test_designing_with_the_estimate_keeps_every_footing_inside_it():
    for layers in (CLAY, SAND):
        got = design(layers=layers, water=3, sbcSource="layers", foot="single")
        look, ground = got["loads"]["bearing"], got["loads"]["ground"]
        assert ground["source"] == "layers" and ground["sbc"] == look["value"] and look["state"] == "ok"
        assert not next(t for t in got["todo"] if t["name"] == "Soil report")["done"]


def test_without_layers_nothing_changes():
    assert design()["loads"]["bearing"]["state"] == "none"
    assert B.ground({**HOUSE, "sbcSource": "layers"})["sbc"] == 200  # falls back on the figure typed, and says so
    assert "No checked soil layers" in B.ground({**HOUSE, "sbcSource": "layers"})["why"]
