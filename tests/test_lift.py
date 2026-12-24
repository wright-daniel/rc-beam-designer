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


@pytest.mark.parametrize("place", [["top", 0], ["bottom", 1], ["left", 0], ["right", 1]])
def test_all_of_the_lift_reaches_the_beams(place):
    # Room C1-D2, 4 m x 5 m, at the corner of the building. No walls anywhere but round the well.
    beams = {f"{a}/s" if a == "C1-D2" else a: [230, 400] for a in ("C1-D2",)}
    b = {**BASE, "sizes": {**BASE["sizes"], **beams}}
    before, dead0, live0 = floors(b)
    after, dead1, live1 = floors({**b, "lifts": [[2, 0, *place, 8]]})
    assert not after["back"]
    one, = after["lifts"]
    w, hole = lift.weights(544), 2.13 * 2.13
    assert one["zone"] * one["run"] == pytest.approx(hole)
    high = 3 + 3 + 1.25  # storeys 2 and 3, and what sticks out above the roof
    walls = 5.2 * high * 4 * 2.13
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
