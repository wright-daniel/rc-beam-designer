"""Columns that crowd together in one corner get one small footing, not a raft under the whole building."""
import pytest

import building
import building_design
import fixes
import foundations
import sketch
import thrift

# A plan drawn by a user: three columns stand within 2 m of each other at the top right.
X = dict(zip("ABCDEFGHIJKLM", [0, 3.1, 6.1, 6.5, 9.1, 10.45, 12, 14.6, 15.4, 17.91, 19.3, 20.9, 22.7]))
Y = {1: 0, 2: 1.7, 3: 4.4, 4: 8.6, 5: 12.5}
LINES = "A1-M1 A3-L3 A4-M4 A5-C5 E5-M5 A1-A3 B1-B5 D1-D3 F1-F3 H1-H4 J1-J4 L1-L4 M1-M2 L2-M2 C3-C5 E3-E5 G3-G5 I4-I5 K4-K5 M4-M5 A4-A5 H2-L2"
WALLS = [[X[a[0]], Y[int(a[1])], X[b[0]], Y[int(b[1])]] for a, b in (one.split("-") for one in LINES.split())]


def plan(floors, **more):
    b = dict(storeyHeight=3, heights=[[1, 4]], use="home", walls="block", soil="auto", soilKind="unknown", sbcSource="own", inner="usual", footDepth=3.1, fck=25, fy=500, zone="III", wind=50, site="few", sbc=400)
    return {**b, **sketch.structure([WALLS] * floors, "usual")["changes"], "floors": floors, **more}


def feet(d):
    return [p for p in d["parts"] if p["kind"] == "footing"]


@pytest.fixture(scope="module")
def weak():
    return building_design.design(plan(5, sbc=200))


def test_no_raft_and_every_part_passes(weak):
    assert weak["loads"]["raft"] is None and not weak["loads"]["clashes"]
    assert [p["id"] for p in weak["parts"] if p["state"] != "ok"] == []
    joined = [p for p in feet(weak) if len(p["columns"]) > 1]
    assert joined and max(len(p["columns"]) for p in joined) <= 4


def test_the_raft_costs_much_more(weak):
    raft = building_design.design(plan(5, sbc=200, foot="raft"))
    assert raft["loads"]["cost"] > 1.2 * weak["loads"]["cost"]


def test_the_small_pad_carries_its_columns(weak):
    pads = [p for p in feet(weak) if len(p["columns"]) > 1]
    assert pads
    for p in pads:
        left, top, right, bottom = p["rect"]
        area = (right - left) * (bottom - top)
        load = p["send"]["pDead"] + p["send"]["pLive"]
        assert load / area + building.EARTH * 3.1 * 0.8 <= 200 * 1.05
        assert p["use"] <= 1


def test_the_footings_do_not_touch(weak):
    rects = [p["rect"] for p in feet(weak)]
    assert all(foundations.gap(a, b) >= foundations.CLEAR - 0.002 for k, a in enumerate(rects) for b in rects[k + 1:])


@pytest.mark.parametrize("foot", ["x", "y"])
def test_shared_footings_that_were_asked_for_pass(foot):
    d = building_design.design(plan(5, foot=foot))
    assert d["loads"]["raft"] is None and all(p["state"] == "ok" for p in feet(d))


def test_the_fix_for_touching_footings_is_not_a_raft():
    b = plan(4, foot="single")
    found = fixes.fixes(b)
    assert found["plan"]["set"]["foot"] == "auto" and found["plan"]["left"] == 0
    assert found["plan"]["steps"] == ["Shared footings where single ones touch"]
    assert abs(found["plan"]["more"]) < 0.02 * found["plan"]["cost"]


def test_a_net_value_has_the_soil_added_openly():
    b = dict(xs=[4], ys=[4], floors=2, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=150, footDepth=2)
    assert building.ground(b)["sbc"] == 150 and "typed" not in building.ground(b)
    net = building.ground({**b, "sbcNet": "yes"})
    assert net["sbc"] == 150 + 18 * 2 and net["typed"] == 150 and "186" in net["why"]
    assert building.validate({**b, "sbcNet": "maybe"})
    small, big = (sum((r - l) * (u - o) for l, o, r, u in (p["rect"] for p in feet(building_design.design(x)))) for x in ({**b, "sbcNet": "yes"}, b))
    assert small < big


def test_a_saving_says_what_really_changes():
    def design(slab, beams, fck=25, raft=None):
        return {"loads": {"quantities": {"fck": fck}, "raft": raft, "piles": None, "slab": slab, "columns": [], "ties": [], "beams": [{"id": k, "b": 230, "D": d} for k, d in beams.items()]}}
    now = design(130, {"a": 400, "b": 400, "c": 400}, 30, "needed")
    then = design(120, {"a": 350, "b": 450, "c": 400})
    assert thrift._names(now, then, False) == ["M25 concrete instead of M30", "Footings instead of a raft", "Thinner slabs, 120 mm instead of 130 mm", "1 smaller and 1 larger beams"]
    assert thrift._names(then, design(120, {"a": 350, "b": 500, "c": 400}), False) == ["Larger beams (1 of 3)"]


def test_a_column_that_fails_does_not_ask_for_a_raft():
    d = building_design.design(plan(4, sizes={"A1": [230, 230]}))
    failed = [p["id"] for p in d["parts"] if p["state"] != "ok"]
    assert "A1" in failed
    assert d["loads"]["raft"] is None


def test_a_very_short_beam_is_tried_smaller_when_its_largest_size_fails():
    d = building_design.design(plan(5, sizes={"slab": [130]}))
    m = next(p for p in d["parts"] if p["id"] == "K1-K2" and p["kind"] == "beam")
    assert m["state"] == "ok" and not m["mine"]
    assert [p["id"] for p in d["parts"] if p["state"] != "ok"] == []
