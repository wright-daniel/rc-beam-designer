"""Stairs: steps that fit the room, a published example, and their place in a whole building."""

import pytest

import building as B
import building_design as whole
import fixes
import stairs as S

BASE = dict(xs=[4, 3, 4], ys=[5, 4], floors=3, storeyHeight=3, use="home", walls="brick", zone="II", soil="medium", sbc=200, footDepth=1.5, inner="usual")


def at(i, j, *how, storeys=(1, 2)):
    return [[i, j, s, *how] for s in storeys]


def test_published_example():
    """IIT Kharagpur, Limit State Method, lesson 20, example 9.1: a flight of 2.7 m between landings, per 1.5 m width."""
    near, far, moment = S.statics(5.1, [(0, 0.75, 1.5 * 8.25), (0.75, 3.45, 1.5 * 22.9), (3.45, 5.1, 1.5 * 16.5)])
    assert (near, far, moment) == pytest.approx((69.76, 73.10, 102.08), abs=0.01)


def test_load_of_the_steps_by_hand():
    """Rise 160, tread 270, waist 250 mm: 7.265 for the sloping slab, 2.0 for the steps, 1.0 finish."""
    g = {"kind": "dog", "rise": 0.16, "tread": 0.27, "going": [2.7, 2.7], "landing": 1.5, "run": 4.4, "width": 1.5, "zone": 3.1, "top": 0.0}
    steps, flat = S.pieces(g, 250, "school")
    assert steps[2] == pytest.approx(7.265 + 2.0 + 1.0, abs=0.002) and steps[3] == 5
    assert flat[2] == 7.25


@pytest.mark.parametrize("kind, height, along, across, use", [
    ("dog", 3, 5, 3, "home"), ("dog", 3, 3, 2.4, "home"), ("dog", 3.6, 7, 4, "school"), ("dog", 4.5, 6, 5, "office"), ("straight", 3, 7, 3, "home"), ("straight", 2.6, 5, 1.4, "home")])
def test_steps_follow_the_rules(kind, height, along, across, use):
    g = S.layout(kind, [height], along, across, use)[0]
    home = use == "home"
    assert g["rise"] * g["risers"] == pytest.approx(height) and g["rise"] <= (0.19 if home else 0.15) + 1e-9 and g["tread"] >= (0.25 if home else 0.30)
    assert max(g["flights"]) <= 15 and sum(g["flights"]) == g["risers"] and g["width"] >= (1.0 if home else 1.5)
    assert g["landing"] >= g["width"] - 1e-9 or len(g["flights"]) == 1
    assert g["run"] <= along + 1e-9 and g["zone"] <= across
    assert max(g["going"]) + g["landing"] + S.WALL == pytest.approx(g["run"]) if kind == "dog" else sum(g["going"]) + g["landing"] + g["top"] + S.WALL == pytest.approx(g["run"])


def test_rooms_that_are_too_small_say_what_is_missing():
    with pytest.raises(S.NoRoom, match="across"):
        S.layout("dog", [3], 5, 2, "home")
    with pytest.raises(S.NoRoom, match="along.*dog-legged"):
        S.layout("straight", [3], 4, 3, "home")
    with pytest.raises(S.NoRoom, match="at least 1.5 m wide"):
        S.layout("dog", [3], 8, 5, "school", 1.0)


def test_storeys_of_different_height_share_one_run():
    a, z = S.layout("dog", [3.6, 3.0], 6, 3, "home")
    assert a["run"] == z["run"] and z["landing"] > a["landing"] and a["risers"] > z["risers"]


def test_a_thin_slab_fails_and_a_low_storey_has_no_headroom():
    g = S.layout("dog", [3], 5, 3, "home")[0]
    assert S.design(g, 100, "home", 25, 500)["verdict"] == "UNSAFE"
    low = S.layout("dog", [2.4], 5, 3, "home")[0]
    r = S.design(low, 150, "home", 25, 500)
    assert r["checks"]["headroom"]["status"] == "UNSAFE" and S.design(low, 150, "home", 25, 500, above=False)["verdict"] == "SAFE"


CASES = [dict(stairs=at(1, 0, "dog", "top", 0, 0, 0)), dict(stairs=at(1, 1, "dog", "bottom", 0, 0, 0)), dict(xs=[5, 3, 4], stairs=at(0, 0, "dog", "top", 1, 0, 0)),
         dict(xs=[6, 3, 4], stairs=at(0, 1, "dog", "left", 1, 1.0, 0)), dict(xs=[6, 3, 4], stairs=at(0, 1, "dog", "right", 0, 1.0, 1.4)), dict(ys=[7, 4], stairs=at(1, 0, "straight", "top", 0, 0, 0)),
         dict(stairs=at(0, 0, "straight", "bottom", 1, 1.1, 0)), dict(stairs=at(1, 0, "dog", "top", 0, 0, 0, storeys=(2, 3))), dict(xs=[7, 3, 4], stairs=at(0, 0, "dog", "top", 1, 1.0, 0, 1.4)), dict(xs=[7, 3, 4], stairs=at(0, 1, "dog", "bottom", 0, 1.0, 0, 9.0)), dict(ys=[7, 4], xs=[4, 5, 4], stairs=at(1, 0, "straight", "top", 0, 1.0, 0, 2.0)),
         dict(stairs=at(0, 0, "dog", "top", 0, 0, 0, storeys=(1, 3)))]


@pytest.mark.parametrize("change", CASES)
def test_every_load_reaches_the_ground(change):
    b = {**BASE, "walls": "none", **change}
    r = B.loads(b)
    assert not any("stair" in w and "left out" in w for w in r["warnings"]) and r["stairs"]
    holes = {k["level"]: one for one in r["stairs"] for k in one["levels"]}
    slab, area = r["slab"] / 1000, sum(b["xs"]) * sum(b["ys"])
    dead = live = 0.0
    for level in (1, 2, 3):
        roof, one = level == 3, holes.get(level)
        floor = area - (one["zone"] * one["run"] if one else 0.0)
        dead += floor * (25 * slab + (2.0 if roof else 1.5))
        live += floor * (1.5 if roof else 2.0)
    foot = [0.0, 0.0]
    for one in r["stairs"]:
        for k in one["levels"]:
            g = k["geometry"]
            flights = 2 if g["kind"] == "dog" else 1
            near_far = S.reactions(g, one["waist"], "home")
            dead += flights * sum(near_far["dead"])
            live += flights * sum(near_far["live"])
            if k["level"] == 1:  # the lowest step stands on the ground, not on the building
                n = 0 if g["kind"] == "dog" else 1
                foot = [near_far["dead"][n], near_far["live"][n]]
            if g["kind"] == "dog":
                dead += one["landing"]["own"] * one["across"]
    dead += sum(x["own"] * m["span"] for m in r["beams"] for x in m["levels"]) + sum(t["own"] * t["span"] for t in r["ties"])
    dead += sum(25 * (c["size"] / 1000) ** 2 * (c["run"] + 1.5) for c in r["columns"])
    assert r["total"]["live"] == pytest.approx(live - foot[1])
    assert r["total"]["dead"] == pytest.approx(dead + sum(b["xs"]) * 0 - foot[0])


def test_reasons_for_leaving_a_stair_out():
    out = lambda **k: next((w for w in B.loads({**BASE, **k})["warnings"] if "left out" in w), "")  # noqa: E731
    assert "extra beam" in out(stairs=at(1, 0, "dog", "top", 0, 0, 0), splits=[[1, 0, 1, "x", 0.5]])
    assert "column at both corners" in out(stairs=at(0, 0, "dog", "bottom", 0, 0, 0), goneColumns=[[1, 1, 1]])
    assert "the room is 2.00 m" in out(xs=[4, 2, 4], stairs=at(1, 0, "dog", "top", 0, 0, 0))


@pytest.fixture(scope="module")
def shaky():
    return whole.design({**BASE, "zone": "IV", "stairs": at(1, 0, "dog", "top", 0, 0, 0)})


def test_in_the_whole_building(shaky):
    assert shaky["loads"]["back"] == [] and all(p["state"] == "ok" for p in shaky["parts"])
    p = next(p for p in shaky["parts"] if p["kind"] == "stair")
    assert p["title"] == "Dog-legged stair" and any("half-way landing" in x["label"] for x in p["bars"])
    todo = next(t for t in shaky["todo"] if t["name"] == "Stairs")
    assert not todo["done"] and "engineer" in todo["text"]  # never finished in an earthquake zone


def test_columns_beside_the_landing_get_close_ties(shaky):
    ties = {p["id"]: next(x["text"] for x in p["bars"] if x["label"] == "Ties") for p in shaky["parts"] if p["kind"] == "column"}
    assert {name for name, text in ties.items() if "whole height" in text} == {"B1", "C1"}


def test_the_opening_is_not_counted_as_slab():
    kinds = lambda b: {k["kind"]: k for k in whole.design(b)["loads"]["quantities"]["kinds"]}  # noqa: E731
    plain, r = kinds(BASE), whole.design({**BASE, "stairs": at(1, 0, "dog", "top", 0, 0, 0)})
    got = {k["kind"]: k for k in r["loads"]["quantities"]["kinds"]}
    one = r["loads"]["stairs"][0]
    depth = r["loads"]["slab"] / whole.design(BASE)["loads"]["slab"]
    assert got["slab"]["concrete"] / depth == pytest.approx(plain["slab"]["concrete"] - 2 * one["zone"] * one["run"] * r["loads"]["slab"] / 1000 / depth, rel=1e-3)
    g = one["levels"][0]["geometry"]
    t, slope = one["waist"] / 1000, S.slope(g)
    by_hand = 2 * (2 * g["going"][0] * g["width"] * (t * slope + g["rise"] / 2) + g["landing"] * g["zone"] * t + 0.23 * (one["beam"][1] / 1000 - t) * one["across"])
    assert got["stair"]["concrete"] == pytest.approx(by_hand) and plain["stair"]["concrete"] == 0


def test_a_stair_stays_in_its_room_when_the_columns_are_set_out_again():
    b = {**BASE, "stairs": at(1, 0, "dog", "top", 0, 0, 0)}
    change = fixes.rearranged(b, "usual")
    assert len(change["stairs"]) == 2 and B.loads({**b, **change})["stairs"]


def test_older_buildings_open_as_before():
    r = B.loads(BASE)
    assert r["stairs"] == [] and r["back"] == []


def test_a_stair_stands_where_it_is_asked_for():
    wide = {**BASE, "xs": [7, 3, 4]}
    one = lambda *how: B.loads({**wide, "stairs": at(0, 0, *how)})["stairs"][0]  # noqa: E731
    corner, middle, hand = one("dog", "top", 0, 1.0, 0), one("dog", "top", 0, 1.0, 0, 2.0), one("dog", "top", 1, 1.0, 0, 2.0)
    assert corner["start"] == 0 and middle["start"] == hand["start"] == pytest.approx(2.0)
    assert (middle["side"], hand["side"]) == (0, 1)  # which flight goes up first is a choice of its own
    r = B.loads({**wide, "stairs": at(0, 0, "dog", "top", 0, 1.0, 0, 2.0)})
    assert len([s for s in r["slabs"] if s.get("strip")]) == 2


def test_a_moved_stair_keeps_its_place_when_the_columns_are_set_out_again():
    b = {**BASE, "xs": [6, 3, 4], "stairs": at(0, 0, "dog", "top", 0, 1.0, 0, 1.2)}
    change = fixes.rearranged(b, "usual")
    assert len(change["stairs"]) == 2 and all(len(o) == 9 for o in change["stairs"]) and B.loads({**b, **change})["stairs"]
