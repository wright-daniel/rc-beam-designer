"""Lifts: size of the well, the way their weight goes into the building, and the pit."""

import pytest

import building
import building_design
import fixes
import lift

BASE = {"xs": [4, 3.5, 4], "ys": [5, 4.5], "floors": 3, "storeyHeight": 3, "use": "home", "walls": "none", "inner": "none", "zone": "II", "soil": "medium", "sbc": 200, "footDepth": 2.4,
        "fck": 25, "fy": 500, "ties": "own", "sizes": {"slab": [130]}}


def floors(b):
    """kN that reach the columns from the floors and beams alone: what a lift changes."""
    r = building.loads(b)
    return r, sum(x["dead"] for m in r["beams"] for x in m["levels"]), sum(x["live"] for m in r["beams"] for x in m["levels"])


def test_the_well_must_fit_the_room():
    got = lift.layout(6, 5, 4)
    assert (got["zone"], got["run"], got["whole"]) == (pytest.approx(2.13), pytest.approx(1.93), False)
    assert lift.layout(6, 2.5, 2.5)["whole"]  # under 1 m would be left in front, and under 0.8 m beside
    assert lift.layout(6, 2.5, 2.5)["well"] == pytest.approx([2.27, 2.27])
    for along, across in ((1.8, 4), (4, 2)):
        with pytest.raises(lift.NoRoom):
            lift.layout(6, along, across)


def test_weights_by_hand():
    w = lift.weights(544)
    car = 1044
    assert w["still"] == pytest.approx((car + car + 272 + 1000) * 9.81 / 1000)
    assert w["fall"] == pytest.approx(4 * (car + 544) * 9.81 / 1000)


@pytest.mark.parametrize("place", [["top", 0], ["bottom", 1], ["left", 0], ["right", 1], ["top", 0, 8, "brick", 1, 0.9], ["right", 0, 8, "brick", 1, 1.3],
                                   ["left", 1, 8, "brick", 2, None], ["left", 0, 4, "brick", 2, 0.0], ["bottom", 0, 6, "brick", 1, 1.2]])
def test_all_of_the_lift_reaches_the_beams(place):
    # Room C1-D2, 4 m x 5 m, at the corner of the building. No walls anywhere but round the well.
    beams = {f"{a}/s" if a == "C1-D2" else a: [230, 400] for a in ("C1-D2",)}
    b = {**BASE, "sizes": {**BASE["sizes"], **beams}}
    before, dead0, live0 = floors(b)
    after, dead1, live1 = floors({**b, "lifts": [[2, 0, *(place if len(place) > 2 else [*place, 8])]]})
    assert not after["back"]
    one, = after["lifts"]
    count = place[4] if len(place) > 2 else 1
    w, hole = lift.weights(one["kg"], count), one["zone"] * one["run"]
    if count == 1 and one["people"] == 8:
        assert hole == pytest.approx(2.13 * 2.13)
    high = 3 + 3 + one["over"] - 3  # storeys 2 and 3, and what sticks out above the roof
    walls = 5.2 * high * 2 * (one["zone"] + one["run"])
    floor, roof = (sum(v["dead"] for v in [before["slabs"][0][k]]) for k in ("floor", "roof"))
    down = {m["id"]: m for m in after["beams"]}
    # The new beam at the door weighs something too, and other beams may have another size.
    own = lambda r: sum(m["b"] / 1000 * (m["D"] - 130) / 1000 * 25 * m["span"] * len(m["levels"]) for m in r["beams"])  # noqa: E731
    expect = walls + 5.25 * hole + w["still"] - (2 * floor + roof) * hole
    inside = [m for m in after["beams"] if m["id"].endswith("/s")]
    held = sum(x["dead"] for m in inside for x in m["levels"])  # it rests on other beams, so its load is in the sum twice
    assert (dead1 - own(after)) - (dead0 - own(before)) - held == pytest.approx(expect, rel=0.01)
    assert down
    held = sum(x["live"] for m in inside for x in m["levels"])
    live = lambda k: before["slabs"][0][k]["live"]  # noqa: E731
    assert live1 - live0 - held == pytest.approx(w["still"] + 2 * w["load"] + 1.5 * hole - (2 * live("floor") + live("roof")) * hole, rel=0.01)


@pytest.mark.parametrize("change, why", [
    ({"floors": 1}, "no floor above"), ({"tall": [[2, 0, 2]], "lifts": [[1, 0, "top", 0, 6]], "stairs": [[1, 0, 1, "dog", "top", 0, 0, 0]]}, "stair"),
    ({"splits": [[2, 0, 2, "x", 0.5]]}, "extra beam"), ({"xs": [4, 3.5, 2]}, "across")])
def test_says_why_it_does_not_fit(change, why):
    r = building.loads({**BASE, "lifts": [[2, 0, "top", 0, 6]], **change})
    assert not r["lifts"]
    assert any(x.startswith("The lift in ") and why in x for x in r["back"])


def test_door_does_not_open_to_the_outside():
    small = {**BASE, "xs": [4, 3.5, 2.3], "ys": [2.3, 4.5]}
    assert "outside" in building.loads({**small, "lifts": [[2, 0, "bottom", 0, 6]]})["back"][0]
    assert building.loads({**small, "lifts": [[2, 0, "top", 0, 6]]})["lifts"]


def test_whole_building_passes_with_footings_under_the_pit_and_says_so_when_not():
    b = {**BASE, "walls": "brick", "zone": "IV", "sizes": {}, "ties": "auto", "lifts": [[2, 0, "top", 0, 6]]}
    ok = building_design.design(b)
    part = next(p for p in ok["parts"] if p["kind"] == "lift")
    assert part["state"] == "ok" and all(p["state"] == "ok" for p in ok["parts"])
    box = part["rect"]
    assert box[2] - box[0] == pytest.approx(1.9 + 0.4) and box[3] - box[1] == pytest.approx(1.7 + 0.4)
    kinds = {k["kind"]: k for k in ok["loads"]["quantities"]["kinds"]}
    assert kinds["lift"]["concrete"] > 2 and sum(s["kg"] for s in kinds["lift"]["steel"]) > 100
    shallow = {**b, "footDepth": 1.5}
    bad = [p for p in building_design.design(shallow)["parts"] if p["state"] != "ok"]
    assert [p["kind"] for p in bad] == ["lift"] and "same place" in bad[0]["reason"]
    plan = fixes.fixes(shallow)["plan"]
    assert plan["left"] == 0 and set(plan["set"]) == {"footDepth"}


def test_ground_water_can_lift_the_pit():
    one = building.loads({**BASE, "lifts": [[2, 0, "top", 0, 8]]})["lifts"][0]
    dry, wet = (lift.design(one, 3, 25, 500, 200, water) for water in (None, 0.0))
    assert dry["verdict"] == "SAFE" and "float" not in dry["checks"]
    up = 1.2 * 10 * (1.5 + wet["floor"] / 1000) * 2.3 * 2.3
    assert wet["checks"]["float"]["required"] == pytest.approx(up)


def test_a_lift_stands_where_it_is_asked_for():
    start = lambda *how, **k: building.loads({**BASE, "xs": [4, 3.5, 6], "lifts": [[2, 0, "top", *how]], **k})["lifts"][0]["start"]  # noqa: E731
    assert start(0, 6) == 0 and start(1, 6) == pytest.approx(6 - 2.13)  # corners, as before
    assert start(0, 6, "brick", 1, 1.7) == pytest.approx(1.7)
    assert start(1, 6, "brick", 1, 0.3) == 0 and start(0, 6, "brick", 1, 0.6) == pytest.approx(0.8)  # no floor under 0.8 m wide
    assert start(0, 6, "brick", 1, 3.5) == pytest.approx(6 - 2.13) and start(0, 6, "brick", 1, 99) == pytest.approx(6 - 2.13)
    r = building.loads({**BASE, "xs": [4, 3.5, 6], "lifts": [[2, 0, "top", 0, 6, "brick", 1, 1.7]]})
    beside = [s for s in r["slabs"] if s.get("strip")]
    assert [s["id"][-2:] for s in beside] == ["/b", "/c"] and [s["ly"] for s in beside] == pytest.approx([1.7, 6 - 2.13 - 1.7])


def test_lifts_side_by_side_share_one_well():
    b = {**BASE, "xs": [4, 3.5, 7], "walls": "brick", "zone": "IV", "sizes": {}, "ties": "auto", "footDepth": 2.6}
    d = building_design.design({**b, "lifts": [[2, 0, "top", 0, 6, "brick", 3, None]]})
    one, = d["loads"]["lifts"]
    assert one["count"] == 3 and one["zone"] == pytest.approx(7) and one["well"][0] == pytest.approx(7 - 0.23)  # 0.61 m beside would be no use
    part = next(p for p in d["parts"] if p["kind"] == "lift")
    assert part["state"] == "ok" and all(p["state"] == "ok" for p in d["parts"])
    assert "3 lifts side by side" in part["bars"][0]["text"] and any("fire office" in w for w in d["loads"]["warnings"])
    too_many = building.loads({**BASE, "lifts": [[2, 0, "top", 0, 6, "brick", 3, None]]})["back"][0]
    assert "3 lifts for 6 side by side need 6.39 m across, and the room is 4.00 m" in too_many
    assert "lifts" in str(building.validate({**BASE, "lifts": [[2, 0, "top", 0, 6, "brick", 5, None]]}))
    assert "lifts" in str(building.validate({**BASE, "lifts": [[2, 0, "top", 0, 6, "brick", 1, -1]]}))


def test_pit_of_several_lifts_by_hand():
    one = {**lift.layout(6, 5, 7, 2), "core": None}
    d = lift.design(one, 3, 25, 500, 200, None)
    # The long pit wall stands up from the floor: earth at rest and 10 kN/m2 on the ground, 1.35 m high.
    assert d["checks"]["wall"]["required"] == pytest.approx(1.5 * 0.5 * (18 * 1.35 ** 3 / 6 + 10 * 1.35 ** 2 / 2))
    assert d["loads"]["fall"] == pytest.approx(2 * lift.weights(408)["fall"])
    alone = lift.design(lift.layout(6, 5, 7), 3, 25, 500, 200, None)
    assert d["checks"]["punch"]["provided" if d["floor"] == alone["floor"] else "required"] == alone["checks"]["punch"]["provided" if d["floor"] == alone["floor"] else "required"]


def test_concrete_walls_go_round_several_lifts():
    b = {**BASE, "xs": [5.5, 3.5, 5.5], "floors": 5, "walls": "brick", "zone": "IV", "sizes": {}, "ties": "auto", "footDepth": 3}
    d = building_design.design({**b, "lifts": [[0, 0, "top", 0, 6, "concrete", 2, None]]})
    core = next(p for p in d["parts"] if p["kind"] == "core")
    assert d["loads"]["lifts"][0]["core"]["hang"] > 2 * 0.5 * lift.weights(408)["still"]
    assert core["state"] == "ok"
