"""Where beams meet columns (joints.py), and the list of values a design rests on (basis.py)."""

import math

import pytest

import basis
import building_design
import joints

BASE = dict(xs=[4, 3.5, 4], ys=[4, 4.5], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=200)
NAMES = [f"{a}{b}" for a in "ABC" for b in (1, 2, 3)]


def _end(way, side, top, bottom, sagging, hogging, b=300, share=1.0):
    one = lambda area: [(1, math.sqrt(area * 4 / math.pi))]  # noqa: E731
    return {"id": "A1-B1", "b": b, "levels": [1], "way": way, "side": side, "share": share, "straight": True, "sagging": sagging, "hogging": hogging, "top": one(top), "bottom": one(bottom), "link": 8}


def test_the_published_inner_joint():
    """IITGN-WB-EQ5, example 4: 1,624 kN down the plan and 1,839 kN across it; 2,268 kN held by 550 x 550 mm with all faces covered."""
    down = [_end("y", s, 2374, 1319, 246, 377) for s in (0, 1)]
    over = [_end("x", s, 2261, 1746, 216, 295) for s in (0, 1)]
    assert joints.push(*[[m] for m in down], 3.0, 415) == pytest.approx(1624, abs=2)
    assert joints.push(*[[m] for m in over], 3.0, 415) == pytest.approx(1839, abs=2)
    wide = [{**m, "b": 420} for m in down + over]
    got = joints.joint({"b": 550, "D": 550}, wide, [3, 3], 1.5, 25, 415)
    assert got["faces"] == 4 and got["can"] == pytest.approx(2268, abs=2) and got["way"] == "x" and got["use"] < 1
    small = joints.joint({"b": 400, "D": 500}, wide, [3, 3], 1.5, 25, 415)
    assert small["can"] == pytest.approx(1500) and small["use"] > 1
    # Beams narrower than three quarters of the column do not hold it.
    assert joints.joint({"b": 550, "D": 550}, down + over, [3, 3], 1.5, 25, 415)["can"] == pytest.approx(2268 / 1.5, abs=2)


def test_a_long_column_counts_the_right_way():
    """300 mm across and 900 down. A beam across, 200 wide, uses 200 + 300 mm of the width; one down the plan all 300."""
    c = {"b": 300, "D": 900}
    assert joints.joint(c, [_end("x", 0, 800, 800, 100, 100, b=200)], [3], 1.5, 25, 415)["can"] == pytest.approx(5 * 500 * 300 / 1000)
    assert joints.joint(c, [_end("y", 0, 800, 800, 100, 100, b=200)], [3], 1.5, 25, 415)["can"] == pytest.approx(5 * 300 * 900 / 1000)
    # Twelve bars along the long side stand in the way of a beam across; two along the short side leave room for one down the plan.
    bars = {"nx": 12, "ny": 2, "dia": 20, "tie": 8}
    many = lambda way: {**_end(way, 0, 800, 800, 100, 100, b=300), "top": [(4, 16)]}  # noqa: E731
    assert joints.crowd(c, [many("x")], bars) and not joints.crowd(c, [many("y")], bars)


def test_the_published_roof_joint():
    """Example 5: 438 kN and 427 kN, with half a storey for the column."""
    down, over = _end("y", 0, 791, 452, 83, 139), _end("x", 0, 678, 452, 66, 105)
    assert joints.push([down], [{**down, "side": 1}], 1.5, 415) == pytest.approx(438, abs=3)
    assert joints.push([over], [{**over, "side": 1}], 1.5, 415) == pytest.approx(427, abs=3)


def test_bars_that_must_pass_between_others():
    # Three 20 mm bars along 300 mm, ties of 8: middles at -92, 0 and 92. A 16 mm bar stays 18 mm from each middle.
    assert joints.fits(2, 16, 138, 300, 3, 20, 8) == 2
    # From -69: -69, -28 and then past the middle bar at 18, 59.
    assert joints.fits(9, 16, 138, 300, 3, 20, 8) == 4
    assert joints.fits(9, 16, 138, 300, 2, 20, 8) == 4
    assert joints.fits(9, 25, 138, 300, 5, 25, 8) < joints.fits(9, 25, 138, 300, 2, 25, 8)


@pytest.mark.parametrize("zone", ["II", "V"])
def test_a_finished_building_has_sound_joints(zone):
    d = building_design.design({**BASE, "zone": zone})
    assert all(p["state"] == "ok" for p in d["parts"])
    rows = d["loads"]["joints"]
    assert {x["id"] for x in rows} == {c["id"] for c in d["loads"]["columns"]}
    for x in rows:
        assert not x["open"] and not x["crowded"] and x["use"] <= 1.0005
        assert (x["level"] is None) == (zone == "II")
    assert next(t for t in d["todo"] if t["name"].startswith("Joints"))["done"]


def test_a_small_column_fails_at_its_joint_and_a_larger_one_does_not():
    b = dict(xs=[6.5, 6.5], ys=[6, 6], floors=2, storeyHeight=3, use="office", walls="brick", zone="III", soil="medium", sbc=250)
    small = building_design.design({**b, "sizes": {"B2": [450, 300]}})
    joint = next(x for x in small["loads"]["joints"] if x["id"] == "B2")
    assert joint["use"] > 1 or joint["open"]
    assert next(p for p in small["parts"] if p["kind"] == "column" and p["id"] == "B2")["state"] != "ok"
    assert not next(t for t in small["todo"] if t["name"].startswith("Joints"))["done"]
    big = building_design.design({**b, "sizes": {"B2": [600, 600]}})
    assert next(x for x in big["loads"]["joints"] if x["id"] == "B2")["use"] < joint["use"]


def test_crowded_bars_get_a_size_with_room():
    seen = 0
    for sides in ([450, 300], [600, 300], [300, 450]):
        b = dict(xs=[6, 7], ys=[6, 7], floors=1, storeyHeight=3, use="office", walls="brick", zone="II", soil="medium", sbc=250, sizes={n: sides for n in NAMES})
        for x in building_design.design(b)["loads"]["joints"]:
            if not x["crowded"]:
                continue
            seen += 1
            assert x["roomy"][0] > sides[0] and x["roomy"][1] > sides[1]
            again = building_design.design({**b, "sizes": {**b["sizes"], x["id"]: x["roomy"]}})
            assert not next(y for y in again["loads"]["joints"] if y["id"] == x["id"])["crowded"]
            break
    assert seen


def test_every_value_says_where_it_came_from():
    got = building_design.design({**BASE, "sbcSource": "report"})["loads"]["basis"]
    by = {x["what"]: x for x in got["rows"]}
    assert len(by) == len(got["rows"]) and all(x["from"] in basis.FROM and x["value"] for x in got["rows"])
    assert by["Safe soil pressure"]["from"] == "report" and by["Safe soil pressure"]["ask"] is None
    assert by["Concrete"]["from"] == "assumed" and by["Wind speed"]["from"] == "assumed" and by["Wind speed"]["ask"]
    typed = building_design.design({**BASE, "sbcSource": "own", "fck": 30, "wind": 44})["loads"]["basis"]
    by = {x["what"]: x for x in typed["rows"]}
    assert by["Concrete"] == {**by["Concrete"], "from": "input", "value": "M30"} and by["Wind speed"]["from"] == "input"
    assert by["Safe soil pressure"]["ask"] == "soil engineer"
    assert not any(c["what"] == "Piles" for c in got["codes"])


def test_the_largest_bar_is_kept():
    beam = {"b": 300, "D": 500, "cover": 30, "mainBarDia": 16, "fck": 25, "fy": 500, "mu": 150, "vu": 90}
    from service import beam_service
    free = beam_service.run_design(dict(beam))[1]["tensionBars"]
    thin = beam_service.run_design({**beam, "maxBarDia": 12})[1]
    assert free["diameter"] > 12 and thin["tensionBars"]["diameter"] <= 12 and thin["verdict"] == "SAFE"
    with pytest.raises(beam_service.InputError):
        beam_service.run_design({**beam, "maxBarDia": 13})


def test_a_slim_column_gets_thin_beam_bars():
    """IS 13920 Cl. 7.1: 300 mm is 20 bars of 15 mm, so only bars of 12 mm may meet this column."""
    r = building_design.design({"xs": [4, 3.5], "ys": [4.5, 3.5], "floors": 2, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "IV",
                      "soil": "medium", "sbc": 200, "sizes": {"B2": [300, 600]}})
    of = {p["id"]: p for p in r["parts"]}
    assert of["B2"]["state"] == "ok"
    met = [i for i in of if of[i]["kind"] in ("beam", "tie") and "B2" in i.split("/")[0].split("-")]
    assert len(met) == 8
    assert all(int(b["text"].split("-")[1].split()[0]) <= 12 for i in met for b in of[i]["bars"] if "bars" in b["label"])
