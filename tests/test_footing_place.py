"""Footings off the middle of their column: towards the load, and inside a plot line."""

import math

import pytest

import building
import building_design
import footing_edge
import footing_pad

PLAN = {"xs": [4, 3.5, 4], "ys": [4, 4.5], "floors": 3, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "zone": "IV", "soil": "auto", "sbc": 200, "fck": 25, "fy": 500}
PAD = {"colShape": "rect", "colB": 300, "colD": 300, "colFck": 25, "colBarDia": 16, "colBars": 8, "pDead": 500, "pLive": 200, "sbc": 200, "depth": 1.5, "fck": 25, "fy": 500, "cover": 50}


def _feet(b):
    r = building_design.design(b)
    return r, {p["columns"][0]: p for p in r["parts"] if p["kind"] == "footing"}


def test_equal_loads_stay_in_the_middle():
    _, feet = _feet(PLAN)
    assert all(p["off"] == [0, 0] for p in feet.values() if len(p["columns"]) == 1)


def test_long_span_moves_the_footing_away_from_it():
    _, feet = _feet({**PLAN, "xs": [7, 3], "ys": [6, 6], "floors": 1})
    x, _ = feet["A1"]["off"]
    # The beam of 7 m turns the column so that the load presses to the outside, here the left.
    assert x < 0 and 2 * abs(x) <= feet["A1"]["lean"][0]
    assert feet["A1"]["state"] == "ok"


def test_off_the_middle_is_designed_for_the_longer_side():
    middle = footing_pad.design_footing({**PAD, "L": 2400, "B": 2100, "D": 450})
    off = footing_pad.design_footing({**PAD, "L": 2400, "B": 2100, "D": 450, "offL": 200})
    assert off["alongL"]["a"] == pytest.approx(middle["alongL"]["a"] + 200)
    assert off["alongL"]["mu"] > middle["alongL"]["mu"]
    assert off["alongB"]["mu"] == pytest.approx(middle["alongB"]["mu"])


@pytest.mark.parametrize("edges", [[0, None, None, None], [None, 0, None, 0.2], [0, 0, None, None], [0.5, None, 0.5, None], [0, 0, 0, 0]])
def test_footings_stay_inside_the_plot(edges):
    r, feet = _feet({**PLAN, "edges": edges})
    left, top, right, bottom = r["loads"]["plot"]
    for p in feet.values():
        a, b, c, d = p["rect"]
        inside = (left is None or a >= left - 1e-6) and (top is None or b >= top - 1e-6) and (right is None or c <= right + 1e-6) and (bottom is None or d <= bottom + 1e-6)
        assert inside or p["state"] != "ok"
        assert inside, p["id"]
    assert not [p["id"] for p in r["parts"] if p["state"] != "ok"]


def test_a_strap_is_a_beam_of_the_building():
    r, feet = _feet({**PLAN, "edges": [0, None, None, None]})
    straps = [t for t in r["loads"]["ties"] if t["kind"] == "strap"]
    assert {t["id"] for t in straps} == {"A1-B1/e", "A2-B2/e", "A3-B3/e"}
    assert feet["A1"]["line"] == "strap"
    # It replaces the foundation tie beam between the same two columns.
    assert not [t for t in r["loads"]["ties"] if t["kind"] == "tie" and any(t["from"] == s["from"] and t["to"] == s["to"] for s in straps)]
    # A second look at the same building finds the same beams, not twice as many.
    again, _ = _feet({**PLAN, "edges": [0, None, None, None]})
    assert len(again["loads"]["ties"]) == len(r["loads"]["ties"])


def test_no_column_further_in_is_told():
    _, feet = _feet({**PLAN, "xs": [4], "ys": [4], "floors": 2, "edges": [0, 0, 0, 0]})
    for p in feet.values():
        assert p["state"] == "ok" or "raft" in p["reason"] or p["fails"]


def test_strap_statics():
    """P at e outside the middle of the footing; moments about the far column give the reaction."""
    ways = {"x": {"c0": 0.15, "span": 4.0, "both": False, "hold": 500, "most": 3.0}}
    row = {"name": "", "p": 400.0, "mx": 0.0, "my": 0.0}
    size = {"x": 1.5, "y": 2.0}
    r, lift = footing_edge._reaction(row, ways, size)
    e = 1.5 / 2 - 0.15
    assert r * (4.0 - e) == pytest.approx(400.0 * 4.0)
    assert lift["x"] == pytest.approx(r - 400.0)
    m, _ = footing_edge._strap_forces([row], "x", ways, size, 0.15)
    x0 = 400.0 / (r / 1.5) - 0.15  # where shear is 0
    assert m == pytest.approx(abs(400.0 * x0 - r / 1.5 * (x0 + 0.15) ** 2 / 2), rel=0.02)
    assert math.isfinite(m)


def test_edges_are_checked():
    assert [e["field"] for e in building.validate({**PLAN, "edges": [0, 0, 9, None]})] == ["edges"]
    assert building.validate({**PLAN, "edges": [0, None, 1.2, None]}) == []
