"""The changes offered for a failing building are real: applied, they give what was promised."""

import json
from pathlib import Path

import building
import building_design
import fixes
import pytest

PLAN = json.loads((Path(__file__).parent / "data" / "wings_plan.json").read_text())


def _bad(b):
    return sum(p["state"] != "ok" for p in building_design.design(b)["parts"])


def test_small_sizes_and_touching_footings_are_put_right():
    b = {**PLAN, "sizes": {"A1-B1": [230, 230], "B3": [230]}, "sbc": 100, "foot": "single"}
    r = fixes.fixes(b)
    assert r["done"] and r["before"] == _bad(b) > 0
    assert r["plan"]["left"] == _bad({**b, **r["plan"]["set"]}) < r["before"]
    assert r["issues"]
    for issue in r["issues"]:
        assert issue["why"] and issue["part"]["id"]
        for o in issue["options"]:
            assert o["why"] and o["left"] <= r["before"]
    o = next(o for i in r["issues"] for o in i["options"])
    assert _bad({**b, **o["set"]}) == o["left"]


def test_a_building_that_passes_needs_nothing():
    r = fixes.fixes(PLAN)
    assert r["done"] and r["before"] == 0 and not r["issues"] and r["plan"] is None


def test_in_slices_it_gives_the_same_answer():
    b = {**PLAN, "sizes": {"B3": [230]}}
    for _ in range(300):
        r = fixes.fixes(b, 0.2)
        if r["done"]:
            break
    assert r["done"] and r["plan"] == fixes.fixes(b)["plan"]


@pytest.mark.parametrize("spacing", ["usual", "fewer", "closer"])
def test_columns_set_out_again_keep_the_rooms(spacing):
    rough = {**PLAN, "inner": "4.6"}  # the page sends numbers as text
    new = fixes.rearranged(rough, spacing)
    assert new
    before, after = building_design.design(rough)["loads"], building_design.design({**rough, **new})["loads"]
    area = lambda r: sum(s["lx"] * s["ly"] for s in r["slabs"])  # noqa: E731
    assert area(before) == pytest.approx(area(after), rel=0.01)


def test_fewer_really_means_fewer():
    n = {s: len(building_design.design({**PLAN, **fixes.rearranged(PLAN, s)})["loads"]["columns"]) for s in ("fewer", "usual", "closer")}
    assert n["fewer"] <= n["usual"] <= n["closer"] and n["fewer"] < n["closer"]


@pytest.mark.parametrize("spacing", ["fewer", "usual", "closer"])
@pytest.mark.parametrize("xs, ys, lift, stair", [([3.5, 4], [4.5, 5, 3], (0, 1), (1, 1)), ([3, 4], [4, 4], (1, 0), (0, 0)), ([4, 3.5, 4], [5, 4.5], (2, 0), (1, 0))])
def test_stairs_and_lifts_stay_when_the_columns_move(xs, ys, lift, stair, spacing):
    b = {**PLAN, "xs": xs, "ys": ys, "floors": 3, "off": [], "goneBeams": [], "goneColumns": [], "lifts": [[*lift, "bottom", 0, 0]], "stairs": [[*stair, s, "dog", "top", 0, 0, 0] for s in (1, 2)]}
    before = building.loads(b)
    assert len(before["lifts"]) == len(before["stairs"]) == 1
    change = fixes.rearranged(b, spacing)
    assert change is not None
    after = building.loads({**b, **change})
    assert len(after["lifts"]) == len(after["stairs"]) == 1
    assert len(after["stairs"][0]["levels"]) == 2


def test_stairs_follow_a_new_drawing_and_say_when_there_is_no_room():
    b = {**PLAN, "xs": [4, 4], "ys": [4.5], "floors": 2, "off": [], "goneBeams": [], "goneColumns": [], "lifts": [[1, 0, "top", 0, 0]], "stairs": [[0, 0, 1, "dog", "top", 0, 0, 0]]}
    # The same house with another room of 3.5 m drawn on its left.
    got = fixes.rehoused(b, {"xs": [3.5, 4, 4], "ys": [4.5]}, (-3.5, 0.0))
    assert got["lost"] == 0 and got["set"]["lifts"][0][:2] == [2, 0] and got["set"]["stairs"][0][:2] == [1, 0]
    assert fixes.rehoused(b, {"xs": [4], "ys": [4.5]})["lost"] == 1


def test_a_big_plan_is_never_searched_for_ever():
    """Even when only one new part fits in each turn, as on a slow computer, the search gets to its end."""
    b = dict(xs=[3.4, 3.3, 2.7], ys=[3, 3.7, 4.2], off=[[1, 0, 1]], floors=2, storeyHeight=3, use="home", walls="brick", zone="V", soil="medium", sbc=60, foot="single")
    want = fixes.fixes(b)
    assert want["before"] > 0
    for memory in (building_design._done, building_design._grown, building_design._loads, fixes._kept):
        memory.clear()
    said = []
    for _ in range(6000):
        known = len(building_design._done)
        r = fixes.fixes(b, 0.0)
        if r["done"]:
            break
        assert len(building_design._done) > known, "a turn did nothing new"
        said.append(r)
    assert r["done"] and r["plan"] == want["plan"]
    tried = [x["tried"] for x in said]
    assert tried == sorted(tried)
    # What it offers on the way can be applied as it is.
    early = next((x["plan"] for x in said if x["plan"]), None)
    if early:
        assert _bad({**b, **early["set"]}) == early["left"] < want["before"]


HOUSE = dict(xs=[4, 4], ys=[4], off=[], floors=2, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=200, foot="auto")


def _honest(b, r):
    """Whatever is offered was designed in full, and gives what it says."""
    before = building_design.design(b)
    assert r["before"] == sum(p["state"] != "ok" for p in before["parts"])
    for o in [*r["plans"], *(o for i in r["issues"] for o in i["options"])]:
        changed = {**b, **o["set"]}
        assert building.validate(changed) == []
        after = building_design.design(changed)
        assert after["done"] and o["left"] == sum(p["state"] != "ok" for p in after["parts"])
        assert o["more"] == after["loads"]["cost"] - before["loads"]["cost"]
        assert {row[0] for row in o["rows"]} >= {"Concrete", "Steel"}
        assert next(row[1] for row in o["rows"] if row[0] == "Steel") == next(row[1] for row in fixes._rows({"design": before, "bad": []}, {"design": after}) if row[0] == "Steel")


def test_one_failing_size_gets_choices_ranked_by_cost():
    b = {**HOUSE, "sizes": {"B1-B2": [230, 230]}}
    r = fixes.fixes(b)
    _honest(b, r)
    assert r["before"] == 1 and r["plans"][0]["left"] == 0
    costs = [p["cost"] for p in r["plans"] if not p["left"]]
    assert costs == sorted(costs)
    assert ["Beam B1-B2", "230 × 230 mm"] in [row[:2] for row in r["plans"][0]["rows"]] or "fck" in r["plans"][0]["set"]


def test_weak_soil_needs_two_changes_together():
    """Neither stronger concrete nor light walls is enough on its own here."""
    b = {**HOUSE, "xs": [7, 6], "ys": [3, 3], "floors": 4, "zone": "V", "sbc": 75}
    r = fixes.fixes(b)
    _honest(b, r)
    singles = [fixes.building_design.design({**b, **s}) for s in ({"walls": "block"}, {"fck": 30})]
    assert all(any(p["state"] != "ok" for p in d["parts"]) for d in singles)
    best = r["plans"][0]
    assert best["left"] == 0 and len(best["set"]) >= 2 and len(best["whys"]) >= 1


def test_what_cannot_be_solved_says_why():
    heavy = {**HOUSE, "xs": [6], "ys": [2, 5, 7.5], "floors": 8, "storeyHeight": 3.5, "zone": "V", "sbc": 50}
    known, guessed = fixes.fixes(heavy), fixes.fixes({**heavy, "sbc": None, "soilKind": "blackCotton"})
    for r, kind in ((known, "unsupported"), (guessed, "missing")):
        assert not any(p["left"] == 0 for p in r["plans"])
        said = [i["outcome"] for i in r["issues"] if i["part"]["kind"] == "footing"]
        assert said and all(o["kind"] == kind and o["text"] for o in said)


def test_nothing_in_the_plan_is_changed_silently():
    """The soil, the earthquake zone, the use and the floors are the user's, and never part of a plan."""
    for sbc in (60, 100):
        b = {**HOUSE, "floors": 4, "zone": "V", "sbc": sbc, "sizes": {"B1": [230]}}
        for p in fixes.fixes(b)["plans"]:
            assert all({**b, **p["set"]}.get(k) == b.get(k) for k in ("sbc", "soil", "soilKind", "zone", "use", "floors", "storeyHeight", "wind"))


def test_walls_past_the_beams_stay_when_the_columns_move():
    b = {**HOUSE, "bumps": [["x", 0, 0, s, 0.8] for s in (1, 2)]}
    for spacing in ("fewer", "usual", "closer"):
        change = fixes.rearranged(b, spacing)
        r = building.loads({**b, **change})
        assert sum(x["length"] for x in r["balconies"] if x["storey"] == 2) == pytest.approx(4)


def _stepped(gap, **more):
    """Two storeys with a ground floor room along the front that stands `gap` m further out."""
    return dict(xs=[gap, 4, 4], ys=[4, 4, 3.5], off=[[0, 0], [0, 1], [0, 2, 1], [1, 2, 1], [2, 2, 1]], floors=2, storeyHeight=3, use="home", walls="brick", inner="usual", zone="III", soil="medium",
                sbc=150, footDepth=1.5, fck=25, goneColumns=[[1, 3, 1]], goneBeams=[["y", 1, 2, 1]], **more)


@pytest.mark.parametrize("gap", [0.6, 0.8, 1.2])
def test_columns_that_stand_too_close_are_set_back(gap):
    """No size passes for the beam between them, so the search must not end there."""
    b = _stepped(gap)
    assert not building.validate(b)
    r = fixes.fixes(b)
    _honest(b, r)
    assert r["before"] == 2 and r["plan"]["left"] == 0 and r["plan"]["more"] < 0
    assert "too close" in r["issues"][0]["title"] and "stronger concrete does not help" in r["issues"][0]["why"]
    then = {**b, **r["plan"]["set"]}
    assert {(s, out) for _, _, _, s, out in then["bumps"]} == {(1, gap)}  # the room is as large as before
    assert then["xs"] == b["xs"] and (then["fck"], then["sbc"], then["walls"]) == (25, 150, "brick")
    narrower = [o for o in r["issues"][0]["options"] if "narrower" in o["why"]]
    assert narrower and "your choice" in narrower[0]["why"] and all(p["set"] != narrower[0]["set"] for p in r["plans"])


def test_the_same_step_on_every_side():
    b = _stepped(0.8)
    turned = {**b, "xs": b["ys"], "ys": b["xs"], "off": [[o[1], o[0], *o[2:]] for o in b["off"]], "goneColumns": [[3, 1, 1]], "goneBeams": [["x", 2, 1, 1]]}
    mirrored = {**b, "xs": [4, 4, 0.8], "off": [[2 - o[0], *o[1:]] for o in b["off"]], "goneColumns": [[2, 3, 1]], "goneBeams": [["y", 2, 2, 1]]}
    for one in (turned, mirrored):
        assert not building.validate(one)
        r = fixes.fixes(one)
        assert r["before"] == 2 and r["plan"]["left"] == 0 and _bad({**one, **r["plan"]["set"]}) == 0


def test_one_column_of_a_close_pair_can_go():
    b = {**HOUSE, "xs": [4, 0.9, 4], "ys": [4, 4]}
    r = fixes.fixes(b)
    _honest(b, r)
    assert r["plan"]["left"] == 0 and "Leave out columns" in r["plan"]["steps"][0]


def test_a_close_pair_does_not_hide_what_else_is_wrong():
    b = _stepped(0.8)
    b = {**b, "floors": 4, "sbc": 60}
    r = fixes.fixes(b)
    _honest(b, r)
    assert len(r["issues"]) == 2 and r["issues"][1]["part"]["kind"] == "footing"
    assert len(r["plan"]["steps"]) == 2 and r["plan"]["left"] == 0


def _tower(gap=1, **more):
    """A stair tower of three storeys that stands `gap` m further out than the lower wing beside it."""
    return dict(xs=[gap, 3, 4, 4], ys=[4, 3, 4, 3.5], off=[[0, 2], [0, 3], [1, 2, 1], [1, 3, 1], [2, 2, 1], [2, 3, 1], [3, 2, 1], [3, 3, 1], [3, 0, 2], [3, 1, 2]], floors=3, storeyHeight=3, use="home",
                walls="brick", inner="usual", zone="III", soil="medium", sbc=150, footDepth=2.1, fck=25, goneColumns=[[1, 0, 1], [1, 1, 1]], goneBeams=[["y", 1, j, s] for j in (0, 1) for s in (1, 2, 3)],
                stairs=[[0, 0, s, "dog", "top", 0, 0, 0] for s in (1, 2)], lifts=[[2, 0, "top", 0, 0]], **more)


def _ways(b):
    d = building_design.design(b)
    return fixes._apart(b, fixes._too_short(d, [p for p in d["parts"] if p["state"] != "ok"]))


def test_a_stair_tower_beside_a_lower_wing_gets_a_change_too():
    """The stair stands in the narrow strip, so the columns of the tower cannot be set back."""
    b = _tower()
    r = fixes.fixes(b)
    _honest(b, r)
    assert r["before"] == 2 and r["plan"]["left"] == 0 and fixes._placed({**b, **r["plan"]["set"]}) == fixes._placed(b)


def test_moving_a_line_of_columns_keeps_every_wall():
    b = _tower(splits=[[1, 2, 1, "y", 0.5]])
    change = next(c for c, title, _ in _ways(b)[1] if title.startswith("Move"))
    then = {**b, **change}
    assert then["xs"] == [2, 2, 4, 4] and sum(then["xs"]) == sum(b["xs"])
    assert sorted(then["bumps"]) == [["y", 1, 2, 1, 1.0], ["y", 1, 3, 1, 1.0]]  # the wing goes on to its old wall
    assert 2 + 2 * then["splits"][0][4] == 1 + 3 * 0.5  # and the inner wall stays where it was
    assert _bad(then) == 0


def test_a_straightened_wall_says_that_it_changes_the_rooms():
    b = _tower()
    change, _, why = next(o for o in _ways(b)[2] if o[1].startswith("Straighten"))
    then = {**b, **change}
    assert "your choice" in why and then["xs"] == [4, 4, 4] and _bad(then) == 0
    assert building._heights(then)[(0, 2)] == 1 and then["lifts"][0][:2] == [1, 0]
    assert fixes._placed(then) == fixes._placed(b)


def test_close_columns_both_ways_get_a_change():
    b = {**HOUSE, "xs": [1, 4, 4], "ys": [0.8, 4, 4], "off": [[0, 1], [0, 2]], "floors": 2}
    r = fixes.fixes(b)
    _honest(b, r)
    assert r["before"] > 0 and r["plan"]["left"] == 0


def test_a_beam_that_ends_on_another_beam_beside_concrete_lift_walls():
    """Such an end has no column, which once stopped the whole design."""
    b = _tower()
    b["lifts"] = [[2, 0, "top", 0, 0, "concrete"]]
    for i in (1, 2, 3):
        for j in (1, 2):
            one = {**b, "goneColumns": [*b["goneColumns"], [i, j, 1]]}
            assert building_design.design(one)["done"]
