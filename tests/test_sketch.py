"""Walls drawn by hand turned into column lines and rooms, with inner walls as weight."""

import pytest

import building
from sketch import SketchError, structure

REST = dict(floors=2, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=200)


def box(x1, y1, x2, y2):
    return [[x1, y1, x2, y1], [x2, y1, x2, y2], [x2, y2, x1, y2], [x1, y2, x1, y1]]


def build(walls):
    out = structure([walls] * 2)
    b = {**REST, **out["changes"]}
    assert building.validate(b) == []
    return out["changes"], building.loads(b), out


def test_plain_box_gets_even_lines():
    c, r, _ = build(box(2, 2, 14, 10))
    assert sum(c["xs"]) == 12 and sum(c["ys"]) == 8
    assert max(c["xs"] + c["ys"]) <= 6 and c["off"] == []


def test_inner_walls_become_column_lines():
    c, _, _ = build(box(0, 0, 8, 7) + [[4, 0, 4, 7], [0, 3.5, 8, 3.5]])
    assert c["xs"] == [4, 4] and c["ys"] == [3.5, 3.5] and c["splits"] == []


def test_close_walls_are_weight_and_not_columns():
    """A 1.2 m passage in a 9 m house: one side is a column line, the other only adds its weight."""
    c, r, out = build(box(0, 0, 9, 4) + [[4, 0, 4, 4], [5.2, 0, 5.2, 4]])
    assert len(c["xs"]) == 2 and min(c["xs"]) >= 3.8
    assert c["splits"] == [] and c["inner"] == pytest.approx(8 / 36, abs=0.001)
    assert any("8 m of inner walls" in w for w in out["why"])


def test_short_wall_is_counted():
    c, _, _ = build(box(0, 0, 4, 4) + [[2, 0, 2, 1.5]])
    assert c["splits"] == c["partitions"] == [] and c["inner"] == pytest.approx(1.5 / 16, abs=0.001)


def test_l_shape():
    walls = [[0, 0, 5, 0], [5, 0, 5, 4], [5, 4, 9, 4], [9, 4, 9, 8], [9, 8, 0, 8], [0, 8, 0, 0]]
    c, r, _ = build(walls)
    assert c["xs"] == [5, 4] and c["ys"] == [4, 4] and c["off"] == [[1, 0, 0]]
    assert len(r["columns"]) == 8


def test_small_misses_at_corners_are_closed():
    c, _, _ = build([[0, 0, 4, 0], [4.2, 0, 4.2, 4], [4.2, 4, 0, 4], [0, 4, 0, 0]])
    assert len(c["xs"]) == 1


@pytest.mark.parametrize("walls,said", [([], "outside walls"), ([[0, 0, 9, 0], [9, 0, 9, 9], [0, 9, 0, 0], [0, 9, 2, 9]], "do not close"),
                                        ([[0, 0, 4, 3]], "straight"), (box(0, 0, 90, 4), "paper")])
def test_what_cannot_be_built_is_explained(walls, said):
    with pytest.raises(SketchError, match=said):
        structure([walls])


@pytest.mark.parametrize("step", [0.4, 0.5, 0.9])
def test_small_step_in_the_outline_shares_one_line(step):
    """This used to be refused: "two corners of the outline are closer than 1 m"."""
    walls = [[0, 0, 5, 0], [5, 0, 5, step], [5, step, 9, step], [9, step, 9, 8], [9, 8, 0, 8], [0, 8, 0, 0]]
    c, r, out = build(walls)
    assert sum(c["ys"]) == pytest.approx(8) and c["off"] == []
    assert any("steps in or out" in w for w in out["why"]) and out["marks"]


def test_open_corner_and_door_are_closed_and_shown():
    c, _, out = build([[0, 0, 3, 0], [4, 0, 8, 0], [8, 0, 8, 6], [7.2, 6, 0, 6], [0, 6, 0, 0]])
    assert sum(c["xs"]) == 8 and sum(c["ys"]) == 6
    assert len(out["marks"]) == 2 and any("2 gaps" in w for w in out["why"])


def test_failure_says_where():
    with pytest.raises(SketchError) as err:
        structure([box(0, 0, 8, 8), [[0, 0, 9, 0], [9, 0, 9, 9], [0, 9, 0, 0], [0, 9, 2, 9]]])
    assert err.value.storey == 2 and [2, 9] in err.value.marks and "1st floor" in str(err.value)


def test_floors_drawn_differently_share_column_lines():
    """A small ground floor under a wider first floor, and a set-back second floor."""
    out = structure([box(0, 0, 4, 8), box(0, 0, 8, 8) + [[4, 0, 4, 8], [0, 4, 8, 4]], box(0, 4, 4, 8)])
    b = {**REST, **out["changes"]}
    assert building.validate(b) == []
    r = building.loads(b)
    assert b["xs"] == [4, 4] and b["ys"] == [4, 4] and b["floors"] == 3
    assert sorted(b["open"]) == [[1, 0, 1], [1, 1, 1]] and [0, 0, 2] in b["off"] and [1, 1, 2] in b["off"]
    assert len(r["columns"]) == 9
    assert r["total"]["area"] == pytest.approx(64 + 64 + 16, abs=0.5)  # slabs over each storey: the first one also carries the rooms over open ground


def test_columns_can_be_further_apart():
    counts = [structure([box(0, 0, 18, 12)], s)["frame"]["columns"] for s in ("fewer", "usual", "closer")]
    assert len(counts[0]) < len(counts[1]) < len(counts[2])


def test_large_plans_stay_within_the_grid():
    assert len(structure([box(0, 0, 40, 30)])["changes"]["xs"]) <= building.MAX_BAYS


def test_rough_drawings_always_give_a_structure_or_a_reason():
    """Rooms dropped at random on half-metre squares."""
    import random

    rng, made = random.Random(4), 0
    for _ in range(150):
        plans = []
        for _ in range(rng.choice([1, 1, 2])):
            walls = []
            for _ in range(rng.randint(1, 6)):
                x, y = rng.randint(0, 20) / 2, rng.randint(0, 16) / 2
                walls += box(x, y, x + rng.randint(3, 12) / 2, y + rng.randint(3, 12) / 2)
            plans.append(walls)
        try:
            out = structure(plans)
        except SketchError as err:
            assert str(err)
            continue
        made += 1
        b = {**REST, **out["changes"]}
        assert building.validate(b) == []
        building.loads(b)
    assert made > 140
