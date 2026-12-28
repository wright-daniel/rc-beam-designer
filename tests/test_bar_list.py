"""The bar cutting list of the whole building is the same steel as the quantities and the cost."""

import pytest

import building_design
from cuts import cut, times, weigh

HOUSE = {"xs": [4, 4, 4], "ys": [4, 4], "floors": 3, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "soil": "auto",
         "soilKind": "sand", "sbc": 200, "sbcSource": "report", "zone": "IV"}
MORE = {"ties": "all", "balconies": [["x", 1, 0, 2, 1.2]], "bumps": [["x", 0, 0, 2, 1.0]], "stairs": [[0, 0, 1, "dog", "top", "left", 1.0, 1.0]],
        "lifts": [[2, 0, "top", "auto", 0]], "tanks": [[1, 1, 1000, "plastic"]]}
CASES = {"plain": {}, "piles": {"foot": "pile"}, "raft": {"foot": "raft"}, "plot line": {"edges": [0, 0, None, None]}, "everything": MORE,
         "lift walls": {"foot": "raft", "lifts": [[2, 0, "top", "auto", 0, "concrete"]]}, "crowded": {"xs": [1.6, 4], "ys": [4], "sbc": 100}}


def design(**more):
    return building_design.design({**HOUSE, **more})["loads"]


def weights(r):
    out = {}
    for g in r["barList"]:
        kind = "slab" if g["kind"] == "balcony" else g["kind"]
        for row in g["rows"]:
            out[kind, row["dia"]] = out.get((kind, row["dia"]), 0.0) + sum(len(names) for _, names in g["at"]) * row["metres"] * row["dia"] ** 2 / 162.2
    return out


@pytest.mark.parametrize("name", CASES)
def test_the_list_weighs_what_the_quantities_say(name):
    r = design(**CASES[name])
    got = weights(r)
    want = {(k["kind"], s["dia"]): s["kg"] for k in r["quantities"]["kinds"] for s in k["steel"] if s["kg"] > 0}
    assert set(got) == set(want)
    for key, kg in want.items():
        assert got[key] == pytest.approx(kg, rel=0.005, abs=0.5), key


def test_every_part_is_in_the_list_once_on_each_floor():
    r = design(**MORE)
    seen = [(g["kind"], level, name) for g in r["barList"] for level, names in g["at"] for name in names]
    assert len({g["mark"] for g in r["barList"]}) == len(r["barList"])
    columns = [x for x in seen if x[0] == "column"]
    assert len(columns) == len(set(columns)) == sum(len(c["storeys"]) for c in r["columns"])
    assert {name for kind, _, name in seen if kind == "footing"} == {f["id"].split("/")[0] for f in r["footings"]} if "footings" in r else True
    assert {x[0] for x in seen} >= {"slab", "beam", "column", "footing", "tie", "stair", "lift", "tank", "balcony"}


def test_ground_storey_column_bars_reach_the_footing():
    r = design()
    rows = {level: g["rows"] for g in r["barList"] if g["kind"] == "column" for level, names in g["at"] if "A1" in names}
    # 1.5 m down to the footing and a 0.3 m foot more than the floor above
    assert rows[1][0]["length"] - rows[2][0]["length"] == pytest.approx(1800, abs=10)


def test_lengths_are_whole_centimetres_and_bars_of_a_raft_have_none():
    r = design(foot="raft")
    for g in r["barList"]:
        for row in g["rows"]:
            assert (row["length"] is None) == (g["kind"] == "footing")
            assert row["length"] is None or row["length"] % 10 == 0


def test_weight_by_hand():
    two = [cut("a", "", 12, 10, 3.0), cut("b", "", 12, 0, None, metres=20.0)]
    assert weigh(two)[12] == pytest.approx(50 * 144 / 162.2)
    assert weigh(times(two, 2))[12] == pytest.approx(100 * 144 / 162.2)
