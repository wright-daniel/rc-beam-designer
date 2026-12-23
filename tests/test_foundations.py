"""Shared footings against sums done by hand, and the rule that no two footings touch."""

import json
import math
from pathlib import Path

import pytest

import building_design
from footing_shared import design_shared
from foundations import CLEAR, arrange, clashes, gap

PLAN = json.loads((Path(__file__).parent / "data" / "wings_plan.json").read_text())


def _column(x, dead=600, live=200, **more):
    return {"x": x, "colB": 400, "colD": 400, "colBarDia": 16, "colBars": 8, "colFck": 25, "pDead": dead, "pLive": live, **more}


def _shared(*columns, **more):
    return design_shared({"fck": 25, "fy": 500, "cover": 50, "sbc": 150, "depth": 1.5, "columns": list(columns), **more})


def test_two_equal_columns_by_hand():
    r = _shared(_column(0), _column(2.5))
    assert r["verdict"] == "SAFE"
    L, B = r["L"] / 1000, r["B"] / 1000
    assert -r["start"] == pytest.approx(L - 2.5 + r["start"], abs=0.001)  # centred
    # Even pressure: 1600 kN of columns, plus the footing and earth above it.
    assert r["soil"]["high"] == pytest.approx(1600 / (L * B) + r["soil"]["cover"], rel=0.002)
    # Factored, 1.5 x 800 = 1200 kN each; the soil pushes up 2400/L per metre.
    w, end = 2400 / L, (L - 2.5) / 2
    assert r["along"]["bottom"] == pytest.approx(max(w * (end - 0.2) ** 2 / 2, w * (end + 0.2) ** 2 / 2 - 1200 * 0.2), rel=0.01)
    assert r["along"]["top"] == pytest.approx(max(1200 * 1.25 - w * (L / 2) ** 2 / 2, 0), rel=0.01)


def test_uneven_loads_move_the_footing_under_them():
    r = _shared(_column(0, 400, 100), _column(3, 900, 300))
    middle = r["start"] + r["L"] / 2000
    assert middle == pytest.approx(3 * 1200 / 1700, abs=0.02)
    assert r["verdict"] == "SAFE" and r["soil"]["high"] <= 150


def test_out_of_line_column_is_covered():
    r = _shared(_column(0), _column(2.5, y=0.5))
    assert r["middle"] == pytest.approx(0.25)
    assert r["verdict"] == "SAFE" and r["B"] >= 400 + 500


def test_earthquake_makes_it_no_smaller():
    quake = {"axial": 150, "mx": 60, "my": 40}
    calm, shaken = _shared(_column(0), _column(2.5)), _shared(_column(0, earthquake=quake), _column(2.5, earthquake=quake))
    assert shaken["verdict"] == "SAFE"
    assert shaken["cost"] >= calm["cost"]


def test_gap_between_rectangles():
    assert gap((0, 0, 1, 1), (1.5, 0, 2, 1)) == pytest.approx(0.5)
    assert gap((0, 0, 1, 1), (0.8, 0.5, 2, 2)) == pytest.approx(-0.2)
    assert gap((0, 0, 1, 1), (4, 5, 6, 6)) == pytest.approx(5)


def test_nothing_changes_where_nothing_touches():
    def base(x):
        return {"at": (x, 0), "base": {"columns": [str(x)], "rect": (x - 1, -1, x + 1, 1), "design": {"verdict": "SAFE"}}}

    def never(*_):
        raise AssertionError("joined without need")

    assert len(arrange({"0": base(0), "4": base(4)}, never)) == 2


def _footings(d):
    return [p for p in d["parts"] if p["kind"] == "footing"]


def test_weak_soil_joins_footings_until_none_touch():
    d = building_design.design({**PLAN, "sbc": 100, "foot": "auto"})
    feet = _footings(d)
    assert d["loads"]["clashes"] == []
    assert any(len(p["columns"]) > 1 for p in feet)
    assert sorted(c for p in feet for c in p["columns"]) == sorted(c["id"] for c in d["loads"]["columns"])  # each column once
    assert clashes([{"rect": p["rect"]} for p in feet]) == []
    assert all(p["state"] == "ok" for p in feet)
    # The soil under every footing carries at least the loads on its columns.
    service = {c["id"]: c["footing"]["dead"] + c["footing"]["live"] for c in d["loads"]["columns"]}
    for p in feet:
        area = (p["rect"][2] - p["rect"][0]) * (p["rect"][3] - p["rect"][1])
        assert area * 100 > sum(service[c] for c in p["columns"])


def test_kept_single_the_touching_ones_fail():
    d = building_design.design({**PLAN, "sbc": 100, "foot": "single"})
    assert d["loads"]["clashes"]
    named = {x for c in d["loads"]["clashes"] for x in (c["a"], c["b"])}
    for p in _footings(d):
        close = any(gap(p["rect"], q["rect"]) < CLEAR - 1e-6 for q in _footings(d) if q is not p)
        assert close == bool(named & {p["id"], *p["columns"]})
        assert not close or p["state"] == "fail"


def test_good_soil_keeps_every_footing_single():
    d = building_design.design({**PLAN, "sbc": 200, "foot": "auto"})
    assert all(len(p["columns"]) == 1 for p in _footings(d)) and not d["loads"]["clashes"]
    assert math.isfinite(d["loads"]["cost"]) and d["loads"]["footConcrete"] > 0
