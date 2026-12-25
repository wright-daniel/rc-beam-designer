"""Cheaper versions of a building that already passes."""
import pytest

import building_design
import thrift

HOUSE = dict(xs=[4.5, 3], ys=[4.5, 4.5], floors=2, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=150)


@pytest.fixture(scope="module")
def found():
    return thrift.cheaper(HOUSE)


def test_every_version_is_cheaper_and_passes_when_designed_from_scratch(found):
    now = building_design.design(HOUSE)
    assert found["done"] and found["passes"] and len(found["plans"]) == 2
    for p in found["plans"]:
        d = building_design.design({**HOUSE, **p["set"]})
        assert all(x["state"] == "ok" for x in d["parts"])
        assert d["loads"]["cost"] == p["cost"] < 0.99 * now["loads"]["cost"]
        assert p["left"] == 0 and p["estimate"] is None


def test_nothing_in_the_lists_of_the_whole_building_gets_worse(found):
    now = building_design.design(HOUSE)
    fine = {t["name"] for t in now["todo"] if t["done"]}
    for p in found["plans"]:
        d = building_design.design({**HOUSE, **p["set"]})
        assert fine <= {t["name"] for t in d["todo"] if t["done"]}


def test_only_sizes_and_the_layout_are_touched(found):
    """Never the loads, the soil, the earthquake or the concrete under M25."""
    for p in found["plans"]:
        for k in ("use", "walls", "zone", "soil", "sbc", "soilKind", "footDepth", "wind", "storeyHeight", "floors", "fy"):
            assert p["set"].get(k, HOUSE.get(k)) == HOUSE.get(k)
        assert p["set"].get("fck", 25) >= 25


def test_it_can_be_done_a_little_at_a_time(found):
    b = {**HOUSE, "soilRef": "slices"}
    calls = 0
    while not (r := thrift.cheaper(b, 0.05))["done"]:
        calls += 1
        assert calls < 2000
    assert calls > 1
    assert [p["set"] for p in r["plans"]] == [p["set"] for p in found["plans"]]


def test_a_building_that_fails_is_not_made_cheaper():
    r = thrift.cheaper({**HOUSE, "sizes": {"A1": [230]}})
    assert r["done"] and not r["passes"] and r["plans"] == []


def test_sizes_chosen_by_hand_stay_where_the_columns_stay():
    b = {**HOUSE, "sizes": {"slab": [160], "B2": [450]}}
    stay = [p for p in thrift.cheaper(b)["plans"] if "xs" not in p["set"]]
    assert stay
    for p in stay:
        assert p["set"]["sizes"]["slab"] == [160] and p["set"]["sizes"]["B2"] == [450]


def test_strong_concrete_goes_back_to_m25_but_not_in_salty_ground():
    one = {**HOUSE, "fck": 35, "xs": [3, 3], "ys": [3], "floors": 1}
    assert any(p["set"].get("fck") == 25 for p in thrift.cheaper(one)["plans"])
    assert not any("fck" in p["set"] for p in thrift.cheaper({**one, "salts": "yes"})["plans"])
