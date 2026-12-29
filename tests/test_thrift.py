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


def _sums(d):
    kinds = d["loads"]["quantities"]["kinds"]
    return sum(k["concrete"] for k in kinds), sum(s["kg"] for k in kinds for s in k["steel"])


def test_least_material_never_takes_more_of_either():
    now = building_design.design(HOUSE)
    got = thrift.cheaper(HOUSE, aim="material")
    assert got["done"] and got["plans"]
    for p in got["plans"]:
        d = building_design.design({**HOUSE, **p["set"]})
        assert all(x["state"] == "ok" for x in d["parts"])
        assert all(z <= a for a, z in zip(_sums(now), _sums(d))) and sum(_sums(d)) < sum(_sums(now))


def test_easiest_to_build_has_fewer_sizes_the_same_columns_and_costs_little_more():
    now = building_design.design(HOUSE)
    (p,) = thrift.cheaper(HOUSE, aim="build")["plans"]
    d = building_design.design({**HOUSE, **p["set"]})
    assert all(x["state"] == "ok" for x in d["parts"])
    assert thrift.ease(d) == p["ease"] and sum(p["ease"].values()) < sum(thrift.ease(now).values())
    assert p["ease"]["footing"] <= 3 < thrift.ease(now)["footing"] and "xs" not in p["set"]
    assert d["loads"]["cost"] <= 1.05 * now["loads"]["cost"]
    assert any(s.startswith("Footings in 3 sizes") for s in p["steps"])


def test_an_aim_that_is_not_known_is_refused():
    with pytest.raises(ValueError):
        thrift.cheaper(HOUSE, aim="speed")


def test_footings_in_few_sizes_are_all_designed_again():
    own, few = building_design.design(HOUSE), building_design.design({**HOUSE, "footSizes": "few"})
    size = lambda d: {p["id"]: p for p in d["parts"] if p["kind"] == "footing"}  # noqa: E731
    a, z = size(own), size(few)
    sides = lambda p: (p["rect"][2] - p["rect"][0], p["rect"][3] - p["rect"][1])  # noqa: E731
    assert len({p["size"] for p in z.values()}) <= building_design.FEW < len({p["size"] for p in a.values()})
    assert len({(p["size"], p["thick"]) for p in z.values()}) <= building_design.FEW
    for k, p in z.items():
        assert p["state"] == "ok" and all(x >= y - 1e-6 for x, y in zip(sides(p), sides(a[k])))
        assert (p["send"]["L"], p["send"]["B"], p["send"]["D"]) == (*(round(1000 * x) for x in sides(p)), p["thick"])  # its own page shows the same footing
    assert not few["loads"]["clashes"]
    assert few["loads"]["quantities"]["earth"] != own["loads"]["quantities"]["earth"]


def test_footings_are_not_made_larger_where_they_would_touch():
    tight = {**HOUSE, "floors": 4, "sbc": 110, "foot": "single"}
    own, few = building_design.design(tight), building_design.design({**tight, "footSizes": "few"})
    assert len(few["loads"]["clashes"]) <= len(own["loads"]["clashes"])
