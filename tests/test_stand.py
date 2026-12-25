"""Sliding, tipping and lifting of the footings (stand.py), IS 1904:1986 Cl. 17."""

import pytest

import building_design as whole
import fixes
import stand

HOUSE = {"xs": [4, 3.5], "ys": [4.5, 3.5], "floors": 2, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "IV", "soil": "medium", "sbc": 200, "soilKind": "sand"}
LIGHT = {"xs": [5], "ys": [3], "floors": 1, "storeyHeight": 3, "use": "home", "walls": "block", "zone": "V", "soil": "medium", "sbc": 100, "soilKind": "blackCotton",
         "wind": 55, "site": "open", "water": 0.5, "ties": "own"}


def low(**k):
    return {"dead": 200.0, "live": 40.0, "eqAxial": 30.0, "leanX": 1.0, "leanY": 1.0, "off": {"x": 1.0, "y": 1.0}, "moved": {"dead": 0.0, "live": 0.0}, **k}


def push(**k):
    return {"xDead": 4.0, "xLive": 1.0, "yDead": 0.0, "yLive": 0.0, "xEq": 20.0, "yEq": 10.0, "xWith": 6.0, "yWith": 3.0, **k}


def test_sliding_by_hand():
    """Down 200 - 30 + 50 = 220 kN, held 0.4 x 220 = 88. Push: hypot(4 + 20, 3) = 24.19 kN, so 3.64 times safe."""
    got = stand._slides(0.4, [low()], [push()], 50.0)
    assert (got["case"], got["way"], got["need"]) == ("push", "x", 1.5)
    assert got["down"] == pytest.approx(220) and got["safe"] == pytest.approx(3.638, abs=0.001)


def test_without_a_push_more_is_asked():
    """Only its own loads: 0.4 x 250 / 25 = 4.0 with 1.75 asked."""
    calm = push(xDead=25.0, xLive=0.0, xEq=0.0, yEq=0.0, xWith=0.0, yWith=0.0)
    got = stand._slides(0.4, [low(eqAxial=0.0)], [calm], 50.0)
    assert (got["case"], got["need"]) == ("steady", 1.75) and got["safe"] == pytest.approx(4.0)


def test_feet_that_press_against_each_other():
    """The two legs of a frame push outwards; on one footing that cancels, and so does the lift on one side."""
    pair = [low(), low(leanX=-1.0, off={"x": -1.0, "y": 1.0})]
    got = stand._slides(0.4, pair, [push(xEq=0.0, xWith=0.0), push(xEq=0.0, xWith=0.0)], 0.0)
    assert got["push"] == pytest.approx(20) and got["way"] == "y"
    assert stand._lift(pair, "x") == 0 and stand._lift(pair, "y") == 60


def test_tipping_by_hand():
    """2 x 1.5 m: down 200 - 30 + 50 = 220, held 220 x 1.0 = 220 kN.m against 10 + 40 = 50, so 4.4; down the plan 220 x 0.75 / 20 = 8.25."""
    got = stand._tips({"rect": (0, 0, 2, 1.5)}, low(), {"pDead": 200, "pLive": 40, "mxDead": 10, "eqMx": 40, "eqMy": 20}, 50.0)
    assert got["safe"] == pytest.approx(4.4) and got["need"] == 1.5


def test_water_makes_a_footing_lighter():
    p = {"rect": (0, 0, 2, 2), "thick": 500}
    dry = stand._ground(p, 1.5, None)
    assert dry == pytest.approx(4 * (25 * 0.5 + 18 * 1.0))
    assert dry - stand._ground(p, 1.5, 0.5) == pytest.approx(4 * 9.81)
    assert stand._ground(p, 1.5, 3.0) == dry


def test_a_house_stays_in_place():
    r = whole.design(HOUSE)
    got = r["loads"]["stand"]
    assert len(got["rows"]) == sum(p["kind"] == "footing" for p in r["parts"]) and got["friction"] == 0.4
    assert all(x["state"] == "ok" and x["safe"] > 1.5 for x in got["rows"])
    # A footing that presses on the soil everywhere is at least 3 times safe against tipping.
    assert all(x["tip"] >= 3 for x in got["rows"] if x["tip"] is not None)


def test_a_raft_and_piles_go_with_the_whole():
    assert whole.design({**HOUSE, "foot": "raft"})["loads"]["stand"]["by"] == "raft"
    assert whole.design({**HOUSE, "foot": "pile"})["loads"]["stand"]["by"] == "piles"


def test_a_light_house_on_slippery_soil_is_not_called_safe():
    r = whole.design(LIGHT)
    feet = [p for p in r["parts"] if p["kind"] == "footing"]
    assert all(p["state"] == "fail" and "slide" in p["reason"] for p in feet)
    assert not next(t for t in r["todo"] if t["name"] == "Footings that slide or tip")["done"]


def test_beams_in_the_ground_are_offered_and_tested():
    got = fixes.fixes(LIGHT)
    best = next(o for one in got["issues"] for o in one["options"] if o["set"] == {"ties": "all"})
    assert best["left"] == 0
    assert all(p["state"] == "ok" for p in whole.design({**LIGHT, "ties": "all"})["parts"])


def test_a_short_footing_leans_on_its_neighbours(monkeypatch):
    """Only if the group holds and the beams can pass the pull on."""
    r = whole.design(HOUSE)
    parts = [dict(p) for p in r["parts"]]
    loads = r["loads"]
    real = lambda name: whole._push(loads, name)  # noqa: E731
    big = lambda name: {k: v * (3 if name == "A1" else 1) for k, v in real(name).items()}  # noqa: E731
    row = next(x for x in stand.look(HOUSE, loads, parts, big)["rows"] if x["id"] == "A1/f")
    assert row["safe"] < row["need"] and row["with"] == 8 and row["state"] == "ok"
    weak = [{**p, "forces": {**p["forces"], "axial": 0.0}} if p["kind"] == "tie" else dict(p) for p in r["parts"]]
    row = next(x for x in stand.look(HOUSE, loads, weak, big)["rows"] if x["id"] == "A1/f")
    assert row["with"] == 0 and row["state"] == "bad"


def test_the_shortening_of_the_columns_never_makes_a_footing_look_heavier():
    """The design has 200 kN, 30 of it only moved here by the shortening. And a column that gives 30 kN away holds 170."""
    for moved in (30.0, -30.0):
        one = low(eqAxial=0.0, moved={"dead": moved, "live": 0.0})
        assert stand._slides(0.4, [one], [push()], 50.0)["down"] == pytest.approx(220)
