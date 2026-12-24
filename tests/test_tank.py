"""Water tanks on the roof: size, weight on the beams, checks, and what refuses them."""

import pytest

import building
import building_design
import fixes
import tank

BASE = {"xs": [4, 3.5, 4], "ys": [5, 4.5], "floors": 2, "storeyHeight": 3, "use": "home", "walls": "none", "inner": "none", "zone": "III", "soil": "medium", "sbc": 200, "footDepth": 1.5,
        "fck": 25, "fy": 500, "wind": 50, "sizes": {"slab": [130]}}


def test_a_day_of_water():
    # 200 m2 is 10 people at 135 litres: 1350, so the 1500 litre tank.
    assert tank.usual("home", 200) == 1500
    assert tank.usual("home", 9999) == max(tank.BOUGHT)


@pytest.mark.parametrize("kind,litres", [("plastic", 1000), ("plastic", 5000), ("concrete", 5000), ("concrete", 15000)])
def test_all_of_it_reaches_the_columns(kind, litres):
    fixed = {"sizes": {"slab": [130], **{m["id"]: [230, 450] for m in building.loads(BASE)["beams"] if "/" not in m["id"]}, **{c["id"]: [350] for c in building.loads(BASE)["columns"]}}}
    before = building.loads({**BASE, **fixed})
    after = building.loads({**BASE, **fixed, "tanks": [[0, 0, litres, kind]]})
    assert not after["back"]
    one, = after["tanks"]
    assert one["water"] == pytest.approx(litres * 9.81 / 1000)
    gain = lambda k: after["total"][k] - before["total"][k]  # noqa: E731
    assert gain("dead") == pytest.approx(one["dead"], rel=0.02)
    assert gain("live") == pytest.approx(one["water"], rel=0.02)
    # All of the water moves in an earthquake, not a quarter of it.
    assert after["earthquake"]["weight"] - before["earthquake"]["weight"] == pytest.approx(one["dead"] + one["water"], rel=0.02)


def test_wall_of_a_concrete_tank_by_hand():
    # 1.5 m of water: M = 9.81 x 1.5³ / 6 at the foot.
    crack, need, dia, gap = tank._walls(4.0, 1.5, 1.5, 150, 500)[0]
    m = 9.81 * 1.5 ** 3 / 6
    assert crack == pytest.approx(6 * m * 1e6 / (1000 * 150 ** 2) / 2.0)
    assert need == pytest.approx(max(m * 1e6 / (130 * 0.87 * (150 - 45 - 6)), 0.0024 * 150 * 1000 / 2))
    assert 1000 * 3.1416 * dia ** 2 / 4 / gap >= need


@pytest.mark.parametrize("litres", tank.CAST)
def test_every_concrete_size_passes_in_a_room_that_takes_it(litres):
    got = tank.design(tank.layout(litres, "concrete", 4.0, 5.0), 25, 500)
    assert got["verdict"] == "SAFE", got["reason"]
    assert got["use"] <= 1 and got["concrete"] > 0 and sum(got["kg"].values()) > 0


@pytest.mark.parametrize("more,why", [
    ({"stairs": [[0, 0, s, "dog", "top", 0, 0, 0] for s in (1, 2)]}, "stair"),
    ({"splits": [[0, 0, 2, "x", 0.5]]}, "extra beam"),
    ({"tanks": [[0, 0, 1000, "plastic"], [0, 0, 500, "plastic"]]}, "already"),
    ({"xs": [2, 3.5, 4], "ys": [2, 4.5], "tanks": [[0, 0, 10000, "plastic"]]}, "needs"),
])
def test_it_says_why_a_tank_does_not_go_there(more, why):
    back = building.loads({**BASE, "tanks": [[0, 0, 1000, "plastic"]], **more})["back"]
    assert any(t.startswith("The tank on A1-B2 was left out") and why in t for t in back), back


def test_only_sizes_from_the_list():
    for bad in ([0, 0, 1234, "plastic"], [0, 0, 1000, "steel"], [0, 0, -500, "plastic"]):
        assert [e["field"] for e in building.validate({**BASE, "tanks": [bad]})] == ["tanks"]


def test_it_moves_along_when_the_columns_move():
    b = {**BASE, "tanks": [[0, 0, 1000, "plastic"], [2, 1, 5000, "concrete"]]}
    got = fixes.rehoused(b, {"xs": [3.8, 3.8, 3.9], "ys": [3.2, 3.1, 3.2]})
    assert got["lost"] == 0 and len(got["set"]["tanks"]) == 2
    assert not building.loads({**BASE, "xs": [3.8, 3.8, 3.9], "ys": [3.2, 3.1, 3.2], **got["set"]})["back"]


def test_designed_and_counted_with_the_building():
    got = building_design.design({**BASE, "tanks": [[1, 0, 0, "plastic"], [2, 1, 5000, "concrete"]]})
    tanks = [p for p in got["parts"] if p["kind"] == "tank"]
    assert len(tanks) == 2 and all(p["state"] == "ok" for p in tanks)
    kind, = (k for k in got["loads"]["quantities"]["kinds"] if k["kind"] == "tank")
    assert kind["concrete"] == pytest.approx(sum(p["concrete"] for p in tanks))
    item, = (t for t in got["todo"] if t["name"] == "Water tank")
    assert item["done"]
