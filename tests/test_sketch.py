"""Walls drawn by hand turned into column lines and rooms, with inner walls as weight."""

import pytest

import building
from sketch import SketchError, structure

REST = dict(floors=2, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=200)


def box(x1, y1, x2, y2):
    return [[x1, y1, x2, y1], [x2, y1, x2, y2], [x2, y2, x1, y2], [x1, y2, x1, y1]]


def build(walls):
    out = structure(walls, 2)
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
    assert c["xs"] == [5, 4] and c["ys"] == [4, 4] and c["off"] == [[1, 0]]
    assert len(r["columns"]) == 8


def test_small_misses_at_corners_are_closed():
    c, _, _ = build([[0, 0, 4, 0], [4.2, 0, 4.2, 4], [4.2, 4, 0, 4], [0, 4, 0, 0]])
    assert len(c["xs"]) == 1


@pytest.mark.parametrize("walls,said", [([], "outside walls"), ([[0, 0, 4, 0], [4, 0, 4, 4], [0, 4, 0, 0], [0, 4, 2, 4]], "do not close"),
                                        ([[0, 0, 4, 3]], "straight"), (box(0, 0, 90, 4), "paper")])
def test_what_cannot_be_built_is_explained(walls, said):
    with pytest.raises(SketchError, match=said):
        structure(walls, 1)
