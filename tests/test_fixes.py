"""The changes offered for a failing building are real: applied, they give what was promised."""

import json
from pathlib import Path

import building_design
import fixes
import pytest

PLAN = json.loads((Path(__file__).parent / "data" / "wings_plan.json").read_text())


def _bad(b):
    return sum(p["state"] != "ok" for p in building_design.design(b)["parts"])


def test_small_sizes_and_touching_footings_are_put_right():
    b = {**PLAN, "sizes": {"A1-B1": [230, 230], "B3": [230]}, "sbc": 100, "foot": "single"}
    r = fixes.fixes(b)
    assert r["done"] and r["before"] == _bad(b) > 0
    assert r["plan"]["left"] == _bad({**b, **r["plan"]["set"]}) < r["before"]
    assert r["issues"]
    for issue in r["issues"]:
        assert issue["why"] and issue["part"]["id"]
        for o in issue["options"]:
            assert o["why"] and o["left"] <= r["before"]
    o = next(o for i in r["issues"] for o in i["options"])
    assert _bad({**b, **o["set"]}) == o["left"]


def test_a_building_that_passes_needs_nothing():
    r = fixes.fixes(PLAN)
    assert r["done"] and r["before"] == 0 and not r["issues"] and r["plan"] is None


def test_in_slices_it_gives_the_same_answer():
    b = {**PLAN, "sizes": {"B3": [230]}}
    for _ in range(300):
        r = fixes.fixes(b, 0.2)
        if r["done"]:
            break
    assert r["done"] and r["plan"] == fixes.fixes(b)["plan"]


@pytest.mark.parametrize("spacing", ["usual", "fewer", "closer"])
def test_columns_set_out_again_keep_the_rooms(spacing):
    rough = {**PLAN, "inner": "4.6"}  # the page sends numbers as text
    new = fixes.rearranged(rough, spacing)
    assert new
    before, after = building_design.design(rough)["loads"], building_design.design({**rough, **new})["loads"]
    area = lambda r: sum(s["lx"] * s["ly"] for s in r["slabs"])  # noqa: E731
    assert area(before) == pytest.approx(area(after), rel=0.01)


def test_fewer_really_means_fewer():
    n = {s: len(building_design.design({**PLAN, **fixes.rearranged(PLAN, s)})["loads"]["columns"]) for s in ("fewer", "usual", "closer")}
    assert n["fewer"] <= n["usual"] <= n["closer"] and n["fewer"] < n["closer"]
