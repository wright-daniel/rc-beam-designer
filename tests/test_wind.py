"""Wind on the building (IS 875-3): the push by hand, and what the frames do with it."""

import pytest

import building
import building_design
import frame
import wind

BASE = {"xs": [4, 4, 4], "ys": [5, 5], "floors": 3, "storeyHeight": 3, "use": "home", "walls": "brick", "inner": "usual", "zone": "II", "soil": "medium", "sbc": 200, "footDepth": 1.5, "fck": 25, "fy": 500}


def run(**more):
    b = {**BASE, **more}
    assert not building.validate(b)
    r = building.loads(b)
    return r, frame.analyse(b, r)


def test_push_by_hand():
    # One storey of 4 m, 10 m wide both ways, no parapet, open ground, 50 m/s, held by 3 lines.
    got = wind.push({"wind": 50, "site": "open"}, [4.0], {"x": [(0, 10)], "y": [(0, 10)]}, {"x": 3, "y": 3}, False, 0.0)["directions"]["x"]
    speed = 50 * 1.05
    ka = 1.0 - 0.1 * (20 - 10) / 15  # each line holds 4 x 10 / 2 m2
    pressure = 0.6 * speed ** 2 * 0.9 * ka / 1000
    assert got["storeys"][0]["speed"] == pytest.approx(speed)
    assert got["total"] == pytest.approx(pressure * 1.3 * 10 * 2)  # the lower half goes to the ground
    assert got["at"] == [pytest.approx(5)]


def test_pressure_has_a_floor():
    # A very wide face: Ka 0.8 times Kd 0.9 is 0.72, still over the least of 0.7.
    got = wind.push({"wind": 33}, [3.0] * 4, {"x": [(0, 90)] * 4, "y": [(0, 10)] * 4}, {"x": 2, "y": 9}, False, 1.0)["directions"]["x"]
    assert got["kd"] * got["ka"] == pytest.approx(0.72)


@pytest.mark.parametrize("change", [{"wind": 55}, {"site": "open"}, {"cyclone": "yes"}])
def test_harder_wind_pushes_harder(change):
    calm, hard = (run(**{"wind": 44, "site": "town", **c})[1] for c in ({}, change))
    assert hard["sway"]["wind"]["directions"]["x"]["total"] > calm["sway"]["wind"]["directions"]["x"]["total"]


def test_the_worse_of_wind_and_earthquake_is_used():
    calm, storm = run(wind=33, site="town"), run(wind=55, site="open", cyclone="yes")
    assert not calm[1]["sway"]["wind"]["directions"]["y"]["worse"]
    assert storm[1]["sway"]["wind"]["directions"]["y"]["worse"]
    most = lambda got: max(c[k] for rows in got[1]["columns"].values() for c in rows for k in ("eqX", "eqY"))  # noqa: E731
    assert most(storm) > 1.1 * most(calm)  # the earthquake counts with 30% of the other way, the wind does not


def test_only_an_unknown_speed_is_called_assumed():
    assert any("wind speed is assumed" in w for w in building.loads(BASE)["warnings"])
    assert not any("wind speed" in w for w in building.loads({**BASE, "wind": 50})["warnings"])


def test_city_gives_the_speed():
    got = building.describe("2 floor house in Bhubaneswar, 10 x 12 m")["changes"]
    assert (got["wind"], got["cyclone"]) == (50, "yes")
    assert building.describe("house in Delhi")["changes"]["wind"] == 47


def test_the_design_says_what_the_wind_does():
    got = building_design.design({**BASE, "wind": 50, "cyclone": "yes"})
    item, = (t for t in got["todo"] if t["name"] == "Wind")
    assert item["done"] and "50 m/s" in item["text"]
    assert got["loads"]["frame"]["sway"]["wind"]["sway"] <= wind.SWAY_LIMIT
