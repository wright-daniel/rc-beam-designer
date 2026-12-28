"""Walls drawn by hand turned into column lines and rooms, with inner walls as weight."""

import math

import pytest

import building
import building_design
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
                                        ([[0, 0, 4, 3]], "outside walls"), (box(0, 0, 90, 4), "paper")])
def test_what_cannot_be_built_is_explained(walls, said):
    with pytest.raises(SketchError, match=said):
        structure([walls])


@pytest.mark.parametrize("step", [0.4, 0.5, 0.9])
def test_small_step_in_the_outline_shares_one_line(step):
    """This used to be refused: "two corners of the outline are closer than 1 m"."""
    walls = [[0, 0, 5, 0], [5, 0, 5, step], [5, step, 9, step], [9, step, 9, 8], [9, 8, 0, 8], [0, 8, 0, 0]]
    c, r, out = build(walls)
    # The beams run straight, and the floor still goes out to the wall that was drawn.
    past = sum(c["xs"][i] * out_by for _, i, _, s, out_by in c["bumps"] if s == 1)
    assert sum(c["ys"]) == pytest.approx(8 - step) and c["off"] == []
    assert past == pytest.approx(5 * step) and sum(c["xs"]) * sum(c["ys"]) + past == pytest.approx(5 * 8 + 4 * (8 - step))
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


# A plan drawn by a user: the corner at the bottom right was left out of the structure.
STEPS = [(0, 0.7), (3.4, 0.7), (3.4, 3.1), (5.3, 3.1), (5.3, 2), (8, 2), (8, 0.7), (10.5, 0.7), (10.5, 3), (12.9, 3), (12.9, 0), (18, 0), (18, 11.7), (15, 11.7), (15, 10.1), (13.6, 10.1),
         (13.6, 10.9), (10.8, 10.9), (10.8, 10.1), (5.7, 10.1), (5.7, 12.5), (0, 12.5), (0, 8.7), (2, 8.7), (2, 6.7), (0, 6.7)]


@pytest.mark.parametrize("spacing", ["usual", "fewer"])
def test_every_part_that_was_drawn_gets_a_floor(spacing):
    out = structure([[[*a, *b] for a, b in zip(STEPS, STEPS[1:] + STEPS[:1])]] * 2, spacing)
    drawn = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(STEPS, STEPS[1:] + STEPS[:1]))) / 2
    c = out["changes"]
    b = {**REST, **c}
    assert building.validate(b) == []
    floor = sum(x * y for i, x in enumerate(c["xs"]) for j, y in enumerate(c["ys"]) if [i, j, 0] not in c["off"])
    past = sum((c["xs"][i] if d == "x" else c["ys"][j]) * by for d, i, j, s, by in c["bumps"] if s == 1)
    assert past > 0 and drawn - 0.01 <= floor + past <= drawn + 0.3  # one wall moves 0.1 m onto its neighbour
    r = building.loads(b)
    # A slab under and over each, the lower one with the wall of the upper floor at its edge.
    rows = {(x["id"], x["storey"]): x for x in r["balconies"]}
    assert len(rows) == len(c["bumps"]) and {x["bump"] for x in r["balconies"]} == {"wall", "roof"}
    wall = next(x for x in r["balconies"] if x["bump"] == "wall")
    assert wall["send"]["edgeLoad"] > building.wall_weights(b)[0] * 3 > 10


# ---- Slanted walls ----

def test_a_slanted_inner_wall_is_weight():
    c, r, _ = build(box(0, 0, 8, 8) + [[2, 2, 5, 6]])
    assert c["bumps"] == [] and c["inner"] == pytest.approx(5 / 64, abs=0.001)
    assert c["xs"] == [4, 4] and c["ys"] == [4, 4]


@pytest.mark.parametrize("flip", [False, True])
def test_a_cut_corner_keeps_its_columns_inside(flip):
    """2 m off the corner of an 8 m square: no column in the corner, and the slab carries as much as the triangle weighs."""
    walls = [[0, 0, 6, 0], [6, 0, 8, 2], [8, 2, 8, 8], [8, 8, 0, 8], [0, 8, 0, 0]]
    if flip:
        walls = [[8 - x if k % 2 == 0 else x for k, x in enumerate(w)] for w in walls]
    c, r, out = build(walls)
    line = (lambda x, y: (8 - x) - y) if flip else (lambda x, y: x - y)
    assert all(line(x, y) <= 6 + 1e-6 for x, y in out["frame"]["columns"])
    assert len(c["slants"]) == 2 and c["slants"][0][0] == ("tl" if flip else "tr") and c["bumps"] == []
    (beam,) = [b for b in r["beams"] if b.get("slant")]
    assert beam["span"] == pytest.approx(2 * math.sqrt(2), abs=0.01)


def test_a_cut_too_small_for_a_beam_steps_back():
    """1.2 m off the corner: the beams stay straight, and the slab reaches out to the wall."""
    c, r, out = build([[0, 0, 6.8, 0], [6.8, 0, 8, 1.2], [8, 1.2, 8, 8], [8, 8, 0, 8], [0, 8, 0, 0]])
    assert c["slants"] == [] and {b[4] for b in c["bumps"]} == {0.6}  # 1.2 x 1.2 / (1.2 + 1.2)
    assert any("slanted" in w for w in out["why"])


def test_a_wall_that_hardly_slants_gets_one_straight_beam():
    c, r, out = build([[0, 0, 8, 0.8], [8, 0.8, 8, 8], [8, 8, 0, 8], [0, 8, 0, 0]])
    assert sum(c["ys"]) == pytest.approx(7.2)
    assert {b[4] for b in c["bumps"]} == {round(8 * 0.8 / 8.8, 3)}


def test_a_long_slant_steps_back_at_least_a_metre_at_a_time():
    c, r, out = build([[0, 0, 9, 3], [9, 3, 9, 9], [9, 9, 0, 9], [0, 9, 0, 0]])
    assert max(b[4] for b in c["bumps"]) <= 1.3 and min(c["ys"]) >= 1
    assert all(y >= x / 3 - 1e-6 for x, y in out["frame"]["columns"])


def test_eight_sides():
    c, r, out = build([[2, 0, 6, 0], [6, 0, 8, 2], [8, 2, 8, 6], [8, 6, 6, 8], [6, 8, 2, 8], [2, 8, 0, 6], [0, 6, 0, 2], [0, 2, 2, 0]])
    assert len(c["off"]) == 4 and len({(x, y) for x, y in out["frame"]["columns"]} & {(0, 0), (8, 0), (0, 8), (8, 8)}) == 0


@pytest.mark.parametrize("step", [0.6, 1.0, 1.2])
def test_a_small_step_out_gets_no_columns_of_its_own(step):
    """A beam as short as that passes no earthquake check, so the floor sticks out to the wall instead."""
    out = structure([[[3, 0, 11, 0], [11, 0, 11, 11.5], [11, 11.5, 3 - step, 11.5], [3 - step, 11.5, 3 - step, 8], [3 - step, 8, 11, 8], [3, 0, 3, 8]], box(3, 0, 11, 8)])
    b = {**REST, **out["changes"]}
    assert building.validate(b) == [] and min(b["xs"] + b["ys"]) > 1.4
    assert {(o[3], o[4]) for o in b["bumps"]} == {(1, step)}
    assert all(p["state"] == "ok" for p in building_design.design(b)["parts"])
