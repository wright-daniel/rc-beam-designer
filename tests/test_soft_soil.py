"""Feet that turn and sink a little in an earthquake (soft_soil.py), against hand calculations."""

import pytest

import building_design
import frame
import impact
import soft_soil
from service import building_service

BASE = {"xs": [4, 3.5, 4], "ys": [4, 4.5], "floors": 4, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "IV", "soil": "medium", "sbc": 200}


def test_a_post_on_a_turning_foot_by_hand():
    ei, ea, h, turn = 30000.0, 4e6, 3.0, 20000.0
    # Bending of the post, and the turn of its foot carried up to the top.
    want = 1 / (h ** 3 / (3 * ei) + h ** 2 / turn)
    line = frame.Line({("A", 1): (ei, ea, h)}, [], (), {"A": (50000.0, turn)})
    assert line.stiff[0][0] == pytest.approx(want)
    got = line.forces([0.01])["columns"][("A", 1)]
    assert abs(got["bottom"]) == pytest.approx(want * 0.01 * h) and got["top"] == pytest.approx(0, abs=1e-9)


def test_very_stiff_springs_are_held_feet():
    columns = {(c, k): (30000.0, 4e6, 3.0) for c in "AB" for k in (1, 2)}
    beams = [(f"b{k}", k, "A", "B", 4.0, 20000.0) for k in (1, 2)]
    held, stiff = frame.Line(columns, beams), frame.Line(columns, beams, (), {c: (1e13, 1e13) for c in "AB"})
    for a, b in zip(held.stiff, stiff.stiff):
        assert a == pytest.approx(b, rel=1e-5)
    one, two = held.forces([0.01, 0.02]), stiff.forces([0.01, 0.02])
    for key, f in one["columns"].items():
        assert f == pytest.approx(two["columns"][key], rel=1e-4)


def test_forces_balance_on_springs():
    line = frame.Line({(c, k): (30000.0, 4e6, 3.0) for c in "AB" for k in (1, 2)}, [(f"b{k}", k, "A", "B", 4.0, 20000.0) for k in (1, 2)], (), {c: (60000.0, 15000.0) for c in "AB"})
    f = line.forces([0.01, 0.02])
    # Turning about the ground: the push at the floors against the moments at the feet and the pair of loads in the columns.
    over = f["push"][0] * 3 + f["push"][1] * 6
    feet = sum(abs(f["columns"][(c, 1)]["bottom"]) for c in "AB")
    assert over == pytest.approx(feet + abs(f["columns"][("A", 1)]["axial"]) * 4, rel=1e-6)
    assert f["columns"][("A", 1)]["axial"] == pytest.approx(-f["columns"][("B", 1)]["axial"])


def test_the_soil_under_one_footing_and_under_a_joined_one():
    one = soft_soil._pieces({"rect": [0, 0, 2, 3], "columns": ["A1"]}, {})
    assert one["A1"] == pytest.approx((6, 3 * 2 ** 3 / 12, 2 * 3 ** 3 / 12))
    two = soft_soil._pieces({"rect": [0, 0, 6, 2], "columns": ["A1", "B1"]}, {"A1": (1.5, 1), "B1": (4.5, 1)})
    for name in two:
        assert two[name] == pytest.approx((6, 2 * 3 ** 3 / 12, 3 * 2 ** 3 / 12), rel=1e-6)


def test_softer_soil_moves_more_and_the_base_push_never_drops():
    d = building_design.design(BASE)
    before = [(p["id"], p["use"]) for p in d["parts"]]
    got = soft_soil.look(BASE, d)
    held, soft, stiff = got["cases"]
    assert held["roof"] < stiff["roof"] < soft["roof"] and held["period"]["x"] < stiff["period"]["x"] < soft["period"]["x"]
    assert [(p["id"], p["use"]) for p in d["parts"]] == before
    springs = soft_soil.springs(BASE, d)
    one = frame.analyse(BASE, d["loads"], feet=[springs[0]])
    for way, firm in d["loads"]["frame"]["sway"]["directions"].items():
        assert one["sway"]["directions"][way]["base"] >= 0.999 * min(firm["base"], firm["base"] / firm.get("raised", 1))


@pytest.mark.parametrize("change", [{}, {"foot": "raft"}, {"sbc": 100, "soil": "soft", "zone": "V", "floors": 3}, {"lifts": [[1, 0, "bottom", 0, 6, "concrete"]]}])
def test_designed_for_both_nothing_goes_over(change):
    b = {**BASE, **change, "feet": "soil"}
    d = building_design.design(b)
    got = soft_soil.look(b, d)
    assert got["designed"] and not got["over"]
    assert all(c["drift"] <= got["limit"] for c in got["cases"])
    # The held case is still part of it: nothing is asked for less than before.
    firm = impact.impact(b, d, frame.analyse(b, {**d["loads"], "springs": None}, apart=True))
    now = {(p["kind"], p["id"]): p["quake"] for p in impact.impact(b, d)["parts"]}
    assert all(now[(p["kind"], p["id"])] >= p["quake"] - 1e-6 for p in firm["parts"])


@pytest.mark.parametrize("change,why", [({"foot": "pile", "sbc": 100}, "piles"), ({"soilKind": "rock", "sbc": 600}, "rock")])
def test_where_it_does_not_apply_it_says_why(change, why):
    b = {**BASE, **change}
    assert why in soft_soil.look(b, building_design.design(b))["why"]
    b["feet"] = "soil"  # and the design stays as it was
    held = building_design.design({**b, "feet": "held"})
    assert building_design.design(b)["loads"]["cost"] == held["loads"]["cost"]


def test_the_service_answers_in_turns():
    got = building_service.soft_soil_response({**BASE, "seconds": 100})
    assert got["done"] and got["count"] > 20
    turns = 0
    while not building_service.design_response({**BASE, "floors": 5, "feet": "soil", "seconds": 0.05})["done"]:
        turns += 1
        assert turns < 400


def test_the_picture_shows_the_feet_that_turn():
    d = building_design.design(BASE)
    got = soft_soil.look(BASE, d)
    held, soft = got["picture"]["held"], got["picture"]["soft"]
    softest = max(got["cases"], key=lambda c: c["roof"])
    under = next(s for s in soft_soil.springs(BASE, d) if s["times"] == softest["times"])
    for way in ("x", "y"):
        assert "feet" not in held[way] and abs(soft[way]["floors"][-1][way == "y"]) > abs(held[way]["floors"][-1][way == "y"])
        feet = soft[way]["feet"]
        assert set(feet) == {c["id"] for c in d["loads"]["columns"]}
        # The soil takes up what the earthquake lifts and presses: the forces under all feet balance.
        lifted = [feet[c][way][0] * k for c, (k, _) in under[way].items()]
        assert max(map(abs, lifted)) > 0.1 and abs(sum(lifted)) < 0.02 * sum(map(abs, lifted))
    top = max(p["soft"] for p in got["most"] + got["over"])
    assert max(u["use"] for u in got["uses"].values()) >= top
