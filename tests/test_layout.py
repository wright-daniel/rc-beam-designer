"""Beams and columns placed room by room under plans of any shape."""

import random

import pytest

import building
import building_design
import layout
from sketch import SketchError, structure

# A plan with wings of different widths, drawn by a user.
OUTLINE = [(1, 1.5), (7.5, 1.5), (7.5, 4.5), (14, 4.5), (14, 6.5), (14.5, 6.5), (14.5, 8.5), (18.5, 8.5), (18.5, 13.5), (15, 13.5), (15, 10.5),
           (10, 10.5), (10, 13.5), (7, 13.5), (7, 10.5), (1, 10.5)]
WINGS = [[*a, *b] for a, b in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1])] + [[1, 7, 11, 7], [5, 7, 5, 10.5], [7.5, 4.5, 7.5, 7], [11, 4.5, 11, 8.5]]
REST = dict(storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=200)


def inside(x, y, walls):
    """In or on the drawn outline, by crossing count, with a hair of slack."""
    for dx in (-1e-3, 1e-3):
        for dy in (-1e-3, 1e-3):
            if sum(x + dx < x1 and min(y1, y2) < y + dy < max(y1, y2) for x1, y1, x2, y2 in walls if x1 == x2) % 2:
                return True
    return False


@pytest.mark.parametrize("spacing", ["usual", "fewer", "closer"])
def test_wings_keep_columns_on_the_walls_and_everything_passes(spacing):
    out = structure([WINGS] * 2, spacing)
    outer = WINGS[:len(OUTLINE)]
    spots = [m["at"] for m in out["marks"]]
    for x, y in out["frame"]["columns"]:
        assert inside(x, y, outer) or any(abs(x - a) < 1 for a, _ in spots), (x, y)
    # Every corner that turns outwards has its column on it, but for the step that was taken out.
    for corner in [(1, 1.5), (7.5, 1.5), (18.5, 8.5), (18.5, 13.5), (15, 13.5), (10, 13.5), (7, 13.5), (1, 10.5)]:
        assert list(corner) in out["frame"]["columns"]
    b = {**REST, **out["changes"]}
    assert building.validate(b) == []
    r = building_design.design(b)
    assert r["loads"]["back"] == [] and len(out["frame"]["columns"]) == len(r["loads"]["columns"])
    assert [p["id"] for p in r["parts"] if p["state"] != "ok"] == []
    assert max(m["span"] for m in r["loads"]["beams"]) <= layout.SPACING[spacing][1]


def test_no_load_gets_lost_on_odd_plans():
    rng, tried = random.Random(3), 0
    while tried < 60:
        walls = []
        for _ in range(rng.randint(2, 4)):
            x, y, w, h = (rng.randint(*r) / 2 for r in ((0, 24), (0, 20), (5, 20), (5, 20)))
            walls += [[x, y, x + w, y], [x + w, y, x + w, y + h], [x, y + h, x + w, y + h], [x, y, x, y + h]]
        try:
            out = structure([walls] * 2, rng.choice(["usual", "fewer", "closer"]))
        except SketchError:
            continue
        tried += 1
        b = {**REST, **out["changes"], "walls": "none", "zone": rng.choice(["II", "IV"])}
        assert building.validate(b) == []
        r = building.loads(b)
        assert r["back"] == []
        area = sum(x * y for i, x in enumerate(b["xs"]) for j, y in enumerate(b["ys"]) if [i, j, 0] not in b["off"])
        assert sum(c["footing"]["live"] for c in r["columns"]) == pytest.approx(area * (2 + 1.5) + sum(3 * x["out"] * x["length"] for x in r["balconies"]), rel=1e-3)
        rooms = [s for s in r["slabs"] for a in s["areas"] if a["level"] == 1]
        assert sum(s["lx"] * s["ly"] for s in rooms) == pytest.approx(area, rel=1e-3)
        assert max(s["lx"] for s in rooms) <= building.WIDEST + 1e-9
