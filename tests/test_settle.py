"""How much a building sinks, and what the boreholes say, against sums done by hand."""

import math

import pytest

import borehole
import building
import building_design
import ground_view
import settle
from api.main import BuildingInput

BASE = dict(xs=[4, 5], ys=[4, 4], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="III", soil="auto", sbc=150, footDepth=1.5, fck=25)
SANDS = [[7, "looseSand", 7, None, 28, 17.1], [14, "sand", 15, None, 31, 18.5], [22, "silt", 36, None, 34, 19.2]]
CLAYS = [[12, "clay", 6, 40, None, 18, 0.3], [31, "stiffClay", 25, 120, None, 19, 0.08]]


def run(**more):
    return building_design.design({**BASE, **more})


def test_sand_by_hand():
    got = settle.squeeze(borehole.rows([[30, "sand", 15, None, None, None]]), 1.5, (2, 2), 600)
    # The sum of 600 / (2 + z)^2 over 3 m is 600 (1/2 - 1/5) = 180 kN/m; E = 500 x 30 kN/m2.
    assert got["low"] == pytest.approx(1000 * 180 / 15000, rel=0.01)
    # IS 8009 Part 1 Fig. 9: N 15 on a width of 2 m reads 0.0184 m for 1 kgf/cm2; twice that with water at the footing.
    assert got["high"] == pytest.approx(2 * 18.4 * 150 / 98.07, rel=0.01) and got["missing"] == []
    # Burland and Burbidge lies between, and is all there is besides the sum for a group of piles.
    piled = settle.squeeze(borehole.rows([[30, "sand", 15, None, None, None]]), 1.5, (2, 2), 600, piled=True)
    assert piled["high"] == pytest.approx(1.5 * 150 * 2 ** 0.7 * 1.71 / 15 ** 1.4, rel=0.01)


def test_the_chart_for_sand():
    read = {(5, 2): 125, (10, 1.25): 27, (10, 3): 36.5, (20, 2): 13.2, (30, 6): 10.0, (60, 2): 3.8}  # mm, off the printed chart
    for (n, wide), mm in read.items():
        assert settle.chart(n, wide, settle.KGF, 10) == pytest.approx(mm, rel=0.08)
    assert settle.chart(10, 2, 50, 1) == pytest.approx(settle.chart(10, 2, 50, 9) / 0.75)
    assert settle.chart(3, 2, 50, 9) > settle.chart(5, 2, 50, 9) and settle.chart(90, 2, 50, 9) == settle.chart(60, 2, 50, 9)


def test_a_group_of_piles_by_hand():
    f = {"length": 12, "group": (2, 2), "load": 600, "dia": 0.5, "n": 4}
    known = borehole.rows([[40, "clay", None, 50, None, None, 0.2]])
    got = settle._group(f, [], known, 1.0, 1.5)  # its own size at 1.5 + 8 m, IS 8009 Part 2 Fig. 1B
    assert got["high"] == pytest.approx(180 * 0.2 + 1000 * 180 / 15000, rel=0.01)
    # Through 6 m of soft clay into sand: a share on the clay from 5.5 to 7.5 m, all of it on the sand.
    known = borehole.rows([[7.5, "softClay", None, 20, None, None, 1.0], [40, "sand", 30, None, None, None]])
    one = borehole.one_pile(known, 1.0, 0.5, 1.5, 12)
    held = one["parts"][0]["skin"] / (one["skin"] + one["end"])
    got = settle._group(f, [], known, 1.0, 1.5)
    clay = 600 * held * (1 / 2 - 1 / 4) * (1 + 1000 / 6000)
    assert got["low"] == pytest.approx(clay + min(1000 * 180 / 22500, 1.5 * 150 * 2 ** 0.7 * 1.71 / 30 ** 1.4), rel=0.01)


def test_clay_by_hand():
    got = settle.squeeze(borehole.rows([[30, "clay", None, 50, None, None, 0.2]]), 1.5, (2, 2), 600)
    assert got["high"] == pytest.approx(180 * 0.2 + 1000 * 180 / (300 * 50), rel=0.01) and got["low"] == got["high"] and got["plastic"]


def test_what_is_missing_is_said_and_never_filled_in():
    no_mv = settle.squeeze(borehole.rows([[30, "clay", None, 50, None, None]]), 1.5, (2, 2), 600)
    assert no_mv["missing"] == [("mv", 0.0, "clay")]
    short = settle.squeeze(borehole.rows([[3, "sand", 15, None, None, None]]), 1.5, (2, 2), 600)
    assert short["missing"][0][0] == "deep" and short["high"] < 12
    assert settle.squeeze(borehole.rows([[30, "sand", None, None, 30, 18]]), 1.5, (2, 2), 600)["missing"][0][0] == "n"


def test_neighbours_and_rock():
    known = borehole.rows([[3, "sand", 15, None, None, None], [9, "rock", None, None, None, None]])
    alone = settle.squeeze(known, 1.5, (2, 2), 600)
    assert alone["low"] == pytest.approx(1000 * 600 * (1 / 2 - 1 / 3.5) / 15000, rel=0.01) and not alone["missing"]
    assert settle.squeeze(known, 1.5, (2, 2), 600, [(3, 600)])["low"] > alone["low"]


def test_a_building_without_layers_works_and_says_so():
    loads = run()["loads"]
    assert loads["settle"]["state"] == "none" and "Not worked out" in loads["settle"]["text"]
    assert "not known" in loads["groundView"]["lines"][0] and len(loads["groundView"]["options"]) == 4


def test_a_building_on_sand():
    got = run(layers=SANDS, water=2, foot="single")
    s = got["loads"]["settle"]
    # 150 kN/m2 on loose sand under water is too much by the chart of IS 8009.
    assert s["state"] == "over" and not s["short"] and 0 < s["low"] < s["limit"] == 50 < s["high"] and len(s["feet"]) == 9
    assert s["apart"]["limit"] in (6, 7.5)
    raft = run(layers=SANDS, water=2, foot="raft")["loads"]["settle"]
    assert raft["limit"] == 75 and raft["high"] < s["high"]
    assert run(layers=SANDS, water=2, foot="pile")["loads"]["settle"]["high"] < s["high"]
    dense = run(layers=[[30, "sand", 30, None, None, 19]], water=2, foot="single")["loads"]["settle"]
    assert dense["high"] < 50 and dense["state"] in ("ok", "open")
    # Never ticked off by an estimate.
    assert not next(t for t in got["todo"] if t["name"] == "How much it sinks")["done"]


def test_soft_clay_sinks_too_much():
    got = run(layers=[[20, "softClay", 2, 15, None, 16, 1.2], [40, "sand", 40, None, None, 19]], sbc=80)["loads"]
    assert got["settle"]["state"] == "over"
    assert next(o for o in got["groundView"]["options"] if o["kind"] == "pile")["look"]


def test_the_worst_borehole_counts():
    two = [{"name": "BH-02", "place": "tl", "water": 1.0, "layers": CLAYS}]
    b = {**BASE, "layers": SANDS, "water": 2, "bores": two}
    assert borehole.highest(b) == 1.0 and [o["name"] for o in borehole.every(b)] == ["Borehole 1", "BH-02"]
    one, both, other = (run(foot="pile", pileDia=450, pileLength=12, water=1, **k)["loads"]["piles"] for k in ({"layers": SANDS}, {"layers": SANDS, "bores": two}, {"layers": CLAYS}))
    assert both["safe"] == min(one["safe"], other["safe"])
    view = run(layers=SANDS, water=2, bores=two)["loads"]["groundView"]
    assert "not the same everywhere" in view["differ"][0] and len(view["derived"]) == 2


def test_bad_layers_in_any_borehole_are_refused():
    bad = {"name": "BH-02", "place": None, "water": None, "layers": [[5, "clay", 6, 40, None, 18], [4, "sand", 9, None, None, None]]}
    assert any("BH-02" in e["message"] for e in building.validate({**BASE, "bores": [bad]}))
    assert borehole.problems([[5, "sand", 6, None, None, 18, 0.3]]) == ["Layer 1: the squeeze mv is for clay only"]


def test_corrected_n():
    n = ground_view.corrected(borehole.rows(SANDS), 2)
    press = 17.1 * 3.5 - 9.81 * 1.5
    assert n[0] == pytest.approx(7 * 0.77 * math.log10(2000 / press), abs=0.05)
    deep = 17.1 * 7 + 18.5 * 7 + 19.2 * 4 - 9.81 * 16  # silt under water: half of what is over 15
    assert n[2] == pytest.approx(15 + (36 * 0.77 * math.log10(2000 / deep) - 15) / 2, abs=0.05)
    assert ground_view.corrected(borehole.rows(SANDS), None) == [None] * 3
    assert ground_view.corrected(borehole.rows([[5, "sand", 9, None, None, None], [9, "sand", 9, None, None, 18]]), 1) == [None, None]


def test_soil_class_only_from_enough_data():
    short = ground_view.site({**BASE, "layers": SANDS, "water": 2})
    assert short["soil"] is None and "30 m" in short["why"]
    assert run(layers=SANDS, water=2)["loads"]["ground"]["soil"] == run()["loads"]["ground"]["soil"]
    full = {**BASE, "layers": CLAYS, "water": 2}
    assert ground_view.site(full)["n"] == pytest.approx((12 * 6 + 18 * 25) / 30, abs=0.05) and building.ground(full)["soil"] == "medium"
    assert building.ground({**full, "soil": "soft"})["soil"] == "soft"  # what the user chose stays


def test_sand_that_can_turn_liquid():
    assert len(ground_view.liquid({**BASE, "layers": SANDS, "water": 2})) >= 2
    assert ground_view.liquid({**BASE, "layers": SANDS, "water": None}) == [] and ground_view.liquid({**BASE, "layers": CLAYS, "water": 1}) == []


def test_the_reasons_follow_the_soil():
    look = lambda b: {o["kind"]: o["look"] for o in run(**b)["loads"]["groundView"]["options"]}  # noqa: E731
    assert look({"layers": [[4, "fill", None, None, None, None], [30, "sand", 40, None, None, None]]}) == {"single": False, "shared": False, "raft": False, "pile": True}
    good = look({"layers": [[30, "sand", 40, None, None, None]], "sbc": 250})
    assert good["single"] and not good["raft"] and not good["pile"]
    assert not look({"soilKind": "rock", "sbc": 400})["pile"]


def test_the_api_takes_old_and_new_layers():
    got = BuildingInput(**{**BASE, "layers": SANDS, "bores": [{"name": "B", "layers": CLAYS}]}).model_dump()
    assert len(got["layers"][0]) == 6 and len(got["bores"][0]["layers"][0]) == 7


def test_how_far_to_bore():
    """IS 1892:2021 Table 2 and Cl. 5.6.3.2."""
    lines = lambda **k: " ".join(run(**k)["loads"]["groundView"]["lines"])  # noqa: E731
    small = lines(floors=2, foot="single")
    assert "at least 1 borehole," in small and "IS 1892:2021" in small
    assert "at least 2 boreholes" in lines(floors=3, foot="single")
    shallow = lines(floors=3, layers=[[4, "sand", 30, None, None, 19]], foot="single")
    assert "You gave 1 borehole." in shallow and "Borehole 1 stops at 4 m" in shallow
    assert "stops at" not in lines(floors=3, layers=[[4, "sand", 30, None, None, 19], [6, "rock"]], foot="single")
    deep = lines(floors=3, layers=[[12, "sand", 30, None, None, 19]], foot="pile", pileDia=450, pileLength=12)
    assert "piles like these" in deep and "about 18 m" in deep  # 1.5 deep, 12 long and 5 more


def test_a_raft_on_soft_clay_may_sink_125_mm():
    """IS 1904:2021 Table 1; it was 100 in the edition of 1986."""
    assert run(layers=CLAYS, water=2, foot="raft")["loads"]["settle"]["limit"] == 125


SOFT = [[1, "clay", 12, 72], [3, "clay", 8, 48], [12, "sand", 14], [19.5, "clay", 4, 24], [27, "sand", 22], [28.5, "sand", 50], [34, "rock"]]


def test_deep_clay_without_a_squeeze_test_is_not_passed_over_in_silence():
    """A slab that presses on soft clay far down: only the first part of the sinking can be worked out, so say what the rest could be."""
    raft = run(xs=[4, 4, 4], ys=[4, 4, 4], floors=6, layers=SOFT, water=0, sbcSource="layers", foot="raft")["loads"]
    s = raft["settle"]
    assert s["state"] == "open" and s["high"] < s["limit"]  # what is known stays apart from the rough figure
    assert s["doubt"]["mm"] > s["doubt"]["limit"] and "rough figure" in s["missing"][0] and "consolidation test" in s["missing"][0]
    assert any("clay under the foundation" in o["why"] for o in raft["groundView"]["options"] if o["kind"] in ("raft", "pile"))
    tested = [[*r, None, None, 0.05] if r[1] == "clay" else r for r in SOFT]
    s = run(xs=[4, 4, 4], ys=[4, 4, 4], floors=6, layers=tested, water=0, sbcSource="layers", foot="raft")["loads"]["settle"]
    assert s["doubt"] is None  # a test always wins over the rough figure


def test_rough_squeeze_by_hand():
    clay = lambda *r: borehole.rows([[30, "clay", *r]])[0]  # noqa: E731
    assert settle._guess(clay(10, None)) == pytest.approx(1 / 4.5) == pytest.approx(settle._guess(clay(None, 45)))
    got = settle.squeeze(borehole.rows([[30, "clay", 10, 45]]), 1.5, (2, 2), 600)
    assert got["guess"] == pytest.approx(180 / 4.5, rel=0.01) and got["high"] == pytest.approx(1000 * 180 / 13500, rel=0.01)


def test_piles_go_down_to_rock_that_is_near_and_hardly_sink():
    got = run(xs=[4, 4, 4], ys=[4, 4, 4], floors=6, layers=SOFT, water=0, sbcSource="layers", foot="pile")["loads"]
    assert got["piles"]["length"] == 27  # 1.5 m of cap and earth, then to the rock at 28.5 m
    assert got["settle"]["state"] == "ok" and got["settle"]["high"] <= 5 and "shorter ones" in got["settle"]["text"]


def test_a_slab_never_falls_back_on_a_typed_value_that_is_not_in_use():
    short = [[3, "clay", 6, 36], [13, "sand", 30]]  # too short for a slab 12 m wide
    use = lambda foot: run(xs=[4, 4, 4], ys=[4, 4, 4], layers=short, water=4, sbc=400, sbcSource="layers", footDepth=2, foot=foot)["loads"]["ground"]  # noqa: E731
    feet, slab = use("single"), use("raft")
    assert slab["sbc"] == feet["sbc"] < 400 and slab["source"] == "layers" and "go deeper" in slab["why"]


def test_long_borehole_logs_fit():
    assert not borehole.problems([[k + 1, "sand", 10] for k in range(40)])
    assert borehole.problems([[k + 1, "sand", 10] for k in range(41)])
