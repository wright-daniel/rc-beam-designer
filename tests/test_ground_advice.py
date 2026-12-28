"""What decides the foundation, the pit, and where every soil value came from."""

import pytest

import building_design
import foundations
import ground_advice

BASE = dict(xs=[4, 5], ys=[4, 4], floors=3, storeyHeight=3, use="home", walls="brick", zone="III", soil="auto", sbc=150, footDepth=1.5)
SAND = [[7, "looseSand", 7, None, 28, 17.1], [14, "sand", 15, None, 31, 18.5], [22, "silt", 36, None, 34, 19.2]]


def look(**more):
    got = building_design.design({**BASE, **more})
    return got["loads"]["advice"], got["loads"]


def by(rows):
    return {x["what"]: x for x in rows}


def test_nothing_is_called_fine_without_boreholes():
    a, _ = look()
    f = by(a["factors"])
    for what in ("Safe pressure of the soil", "How much it sinks", "Uneven sinking", "Ground water", "How even the soil is", "Neighbours"):
        assert f[what]["state"] == "open", what
    assert by(a["digging"])["Bottom of the pit"]["state"] == "open"
    assert a["trace"] == []


def test_loose_sand_with_high_water():
    a, r = look(layers=SAND, water=1)
    f, d = by(a["factors"]), by(a["digging"])
    assert f["Safe pressure of the soil"]["state"] == "bad" and r["bearing"]["over"]
    assert f["How much it sinks"]["state"] == "bad"
    assert "0.60 m above" in d["Water in the pit"]["text"] and "wells" in d["Water in the pit"]["text"]
    assert "loose sand" in d["Ground around the pit"]["text"]
    assert d["Bottom of the pit"]["state"] == "look"


def test_a_shallow_pit_in_firm_dry_soil_may_stand():
    a, _ = look(footDepth=1.0, layers=[[12, "stiffClay", 20, 120, None, 19]], water=8, plot=None)
    d = by(a["digging"])
    assert d["Sides of the pit"]["state"] == "ok" and d["Water in the pit"]["state"] == "ok"
    assert by(look(footDepth=1.6)[0]["digging"])["Sides of the pit"]["state"] == "look"


def rows(cu):
    return [{"top": 0, "bottom": 4, "kind": "softClay", "n": None, "cu": cu, "phi": None, "unit": 18, "mv": None, "by": "cu"},
            {"top": 4, "bottom": 9, "kind": "sand", "n": 20, "cu": None, "phi": 33, "unit": 19, "mv": None, "by": "phi"}]


def test_soft_clay_swells_up_into_a_deep_pit():
    """By hand: 5.14 x 12 / (18 x 3 + 10) = 0.96; with 25 kN/m2 it is 2.0."""
    bad = by(ground_advice._bottom(rows(12), None, 3.0, "B"))["Bottom of the pit"]
    assert bad["state"] == "bad" and "1.0 times" in bad["text"]
    good = by(ground_advice._bottom(rows(25), None, 3.0, "B"))["Bottom of the pit"]
    assert good["state"] == "ok" and "2.0 times" in good["text"]


def test_water_under_the_clay_bursts_the_bottom():
    """By hand: 1 m of clay weighs 18; water standing 3 m above the sand pushes 29.4."""
    got = by(ground_advice._bottom(rows(25), 1.0, 3.0, "B"))["Water under the clay"]
    assert got["state"] == "bad" and "weighs 18" in got["text"] and "with 29" in got["text"]
    assert "Water under the clay" not in by(ground_advice._bottom(rows(25), 1.0, 1.0, "B"))  # 54 against 29


def test_the_plot_line_is_looked_at():
    near = by(look(edges=[0, None, None, None])[0]["factors"])["Neighbours"]
    far = by(look(edges=[20, 20, 20, 20])[0]["factors"])["Neighbours"]
    assert near["state"] == "look" and "next door" in near["text"]
    assert far["state"] == "ok"


def test_every_value_says_where_it_came_from():
    a, r = look(layers=[[3, "softClay", 3, 30, None, 17], [12, "sand", 25, None, None, None]], water=1)
    t = {(x["layer"], x["what"]): x for x in a["trace"]}
    assert t[1, "Shear strength"]["how"] == "report" and t[1, "Shear strength"]["value"] == "30 kN/m²"
    assert t[1, "Squeeze mv"]["how"] == "missing" and "not counted" in t[1, "Squeeze mv"]["use"]
    assert t[2, "Friction angle"]["how"] == "worked"
    assert t[2, "Unit weight"]["how"] == "assumed"
    decides = {(x["bore"], x["layer"]) for x in r["bearing"]["rows"]}
    assert {(x["bore"], x["layer"]) for x in a["trace"] if "decides" in x["use"]} == decides
    assert all(x["use"] for x in a["trace"])


def test_the_gap_between_footings():
    feet = [{"at": [0, 0], "size": [2, 2]}, {"at": [3, 0], "size": [2, 2]}, {"at": [3, 1.5], "size": [1, 1.4]}]
    assert ground_advice._gaps(feet[:2]) == pytest.approx(1)
    assert ground_advice._gaps(feet) == pytest.approx(-0.2)


@pytest.mark.parametrize("foot", ["single", "raft", "pile"])
def test_it_works_for_every_kind_of_foundation(foot):
    a, r = look(foot=foot, layers=SAND, water=2)
    assert len(a["factors"]) >= 7 and len(a["digging"]) >= 4
    assert f"{r['footDepth'] + foundations.BED:.2f} m" in by(a["factors"])["Ground water"]["text"]
