"""Simple drawings, as a user makes them, must give a building that passes on ordinary footings."""

import pytest

import building_design
import sketch

USUAL = {"storeyHeight": 3, "use": "home", "walls": "brick", "soil": "auto", "soilKind": "unknown", "sbcSource": "report", "inner": "usual", "footDepth": 1.5, "fck": 25, "fy": 500, "zone": "III", "foot": "auto"}


def box(x, y, p, q):
    return [[x, y, p, y], [p, y, p, q], [p, q, x, q], [x, q, x, y]]


DRAWINGS = {
    "one room": box(0, 0, 4, 3),
    "three rooms": box(0, 0, 10, 8) + [[5, 0, 5, 8], [5, 4, 10, 4]],
    "six rooms": box(0, 0, 12, 9) + [[4, 0, 4, 9], [8, 0, 8, 9], [0, 4.5, 12, 4.5]],
    "L shape": [[0, 0, 12, 0], [12, 0, 12, 5], [12, 5, 6, 5], [6, 5, 6, 10], [6, 10, 0, 10], [0, 10, 0, 0], [6, 0, 6, 5], [0, 5, 6, 5]],
    "small rooms": box(0, 0, 9, 9) + [[3, 0, 3, 9], [6, 0, 6, 9], [0, 3, 9, 3], [0, 6, 9, 6]],
    "open hall": box(0, 0, 14, 7),
}


@pytest.mark.parametrize("spacing", ["usual", "fewer", "closer"])
@pytest.mark.parametrize("name", DRAWINGS)
def test_every_layout_of_a_simple_drawing_passes(name, spacing):
    for floors in (1, 2, 4):
        made = sketch.structure([DRAWINGS[name]] * floors, spacing)
        got = building_design.design({**USUAL, **made["changes"], "floors": floors})
        assert [(p["id"], p["reason"]) for p in got["parts"] if p["state"] != "ok"] == []
        assert not got["loads"]["piles"]
        if floors < 4:  # four floors on soil that is only assumed can need a raft
            assert got["loads"]["raft"] is None
