"""Beams in the ground: where they go, hand checks of their strength, and their place in the whole building."""

import math

import pytest

import building as B
import building_design as whole
import frame
import tie_beams

BASE = dict(xs=[4, 4], ys=[4, 3], floors=2, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=200, footDepth=1.5)
TIE = dict(kind="tie", b=230, D=300, span=4.0, clear=3.7, column=300, ends=0, sag=5.0, hog=5.0, shear=6.0, hang=5.0, axial=0.0, fck=25, fy=500, ductile=False)


def names(r, kind):
    return {t["id"] for t in r["ties"] if t["kind"] == kind}


def test_where_they_go():
    """A wall asks for a plinth beam. Without a wall, only the zone or the soil asks for a tie."""
    r = B.loads({**BASE, "inner": "none"})
    assert len(names(r, "plinth")) == 8 and not names(r, "tie")
    assert {t["span"] for t in r["untied"]} == {4, 3} and not any(t["want"] for t in r["untied"])
    assert len(names(B.loads({**BASE, "inner": "none", "zone": "IV"}), "tie")) == 4
    assert len(names(B.loads({**BASE, "inner": "none", "soilKind": "blackCotton", "sbc": None}), "tie")) == 4
    rock = B.loads({**BASE, "inner": "none", "zone": "V", "soilKind": "rock"})
    assert not names(rock, "tie") and not any(t["axial"] for t in rock["ties"])


def test_added_and_left_out_by_hand():
    r = B.loads({**BASE, "inner": "none", "zone": "IV", "tieSet": [["x", 0, 1, 0], ["x", 0, 0, 0]]})
    assert "A2-B2/t" not in names(r, "tie") and "A1-B1/t" not in names(r, "plinth")
    assert any("No beam in the ground at" in w and "its own footing" in w for w in r["warnings"])
    one = B.loads({**BASE, "ties": "own", "tieSet": [["y", 1, 0, 1]], "inner": "none"})
    assert [t["id"] for t in one["ties"]] == ["B1-B2/t"]
    assert len(B.loads({**BASE, "ties": "all", "inner": "none"})["ties"]) == 12


def test_a_plinth_beam_rests_on_the_long_one():
    """With the middle column gone, the line past it carries the beams that end there."""
    r = B.loads({**BASE, "xs": [4, 4], "ys": [3, 3], "goneColumns": [[1, 1, 1]]})
    assert r["back"] == []
    long = next(t for t in r["ties"] if t["points"])
    assert long["kind"] == "plinth" and long["span"] == max(t["span"] for t in r["ties"]) and long["points"][0]["at"] == pytest.approx(long["span"] / 2)
    carried = sum(t["dead"] - sum(p["dead"] for p in t["points"]) for t in r["ties"])
    on = B.loads({**BASE, "xs": [4, 4], "ys": [3, 3]})
    assert carried == pytest.approx(sum((t["own"] + t["wall"]) * t["span"] for t in r["ties"]))
    assert sum(t["wall"] * t["span"] for t in r["ties"]) == pytest.approx(sum(t["wall"] * t["span"] for t in on["ties"]), rel=0.1)  # wall height follows the beam above


def test_strength_by_hand():
    """Two 12 mm bars at each face of 230 x 300: d = 300 - 50 - 8 - 6 = 236 mm."""
    r = tie_beams.design(TIE)
    assert r["verdict"] == "SAFE" and (r["n"], r["dia"]) == (2, 12)
    area = 2 * math.pi / 4 * 144
    x = 0.87 * 500 * area / (0.36 * 25 * 230)
    assert r["strength"] == pytest.approx(0.87 * 500 * area * (236 - 0.42 * x) / 1e6, rel=1e-6)


def test_the_tie_force_is_added_to_the_bending():
    r = tie_beams.design({**TIE, "axial": 60.0})
    area = 2 * r["n"] * math.pi / 4 * r["dia"] ** 2
    assert r["checks"]["pull"]["provided"] == pytest.approx(60e3 / (0.87 * 500 * area) + 5 / r["strength"])
    # As a column 3.7 m long and 230 mm wide it is slender: P b/2000 (l/b)^2 more moment.
    assert 3700 / 230 > 12 and r["checks"]["push"]["provided"] > 60e3 / (0.4 * 25 * 230 * 300 + 0.67 * 500 * area) + 5 / r["strength"]
    assert tie_beams.design({**TIE, "axial": 400.0})["checks"]["pull"]["provided"] > r["checks"]["pull"]["provided"] or tie_beams.design({**TIE, "axial": 400.0})["dia"] > r["dia"]
    assert tie_beams.design({**TIE, "axial": 2000.0})["verdict"] == "UNSAFE"


def test_tie_force():
    assert tie_beams.tie_force(0.04, 1000) == 50  # never under 5 %
    assert tie_beams.tie_force(0.4, 1000) == pytest.approx(100)  # a quarter of the share


def test_frame_with_a_beam_at_the_ground_is_in_balance():
    """The plinth beam holds the columns, so they bend less and the building moves less."""
    h, deep, L, push = 3.0, 1.5, 4.0, 20.0
    bare = frame.Line({(c, 1): (9000.0, 2e6, h + deep) for c in range(2)}, [("m", 1, 0, 1, L, 7000.0)])
    held = frame.Line({(c, k): (9000.0, 2e6, h if k else deep) for c in range(2) for k in (0, 1)}, [("m", 1, 0, 1, L, 7000.0), ("t", 0, 0, 1, L, 4000.0)])
    a, z = (line.forces([push * line.moves[0][line.at[1]]]) for line in (bare, held))
    assert held.moves[0][held.at[1]] < bare.moves[0][bare.at[1]]
    for k, tall in ((1, h), (0, deep)):  # the push goes down through both storeys
        assert sum(-(z["columns"][(c, k)]["top"] + z["columns"][(c, k)]["bottom"]) / tall for c in range(2)) == pytest.approx(push)
    assert abs(z["columns"][(0, 0)]["bottom"]) < abs(a["columns"][(0, 1)]["bottom"])


@pytest.fixture(scope="module")
def shaky():
    return whole.design({**BASE, "zone": "IV", "inner": "none"})


def test_in_the_whole_building(shaky):
    ties = [p for p in shaky["parts"] if p["kind"] == "tie"]
    assert len(ties) == 12 and all(p["state"] == "ok" for p in ties)
    by_id = {t["id"]: t for t in shaky["loads"]["ties"]}
    foot = {name: p["levels"]["top"] for p in shaky["parts"] if p["kind"] == "footing" for name in p["columns"]}
    for p in ties:
        t = by_id[p["id"]]
        most = max(shaky["loads"]["frame"]["columns"][n][0]["dead"] + shaky["loads"]["frame"]["columns"][n][0]["live"] for n in p["id"][:-2].split("-"))
        assert p["forces"]["axial"] >= 1.5 * 0.05 * most * 0.99
        ends = [foot[n] for n in p["id"][:-2].split("-")]
        assert p["levels"]["top"] == 0 if t["kind"] == "plinth" else p["levels"]["bottom"] == pytest.approx(max(ends))
    todo = next(t for t in shaky["todo"] if t["name"] == "Beams in the ground")
    assert todo["done"] and todo["text"].startswith("8 plinth beams and 4 foundation tie beams")
    tie = next(k for k in shaky["loads"]["quantities"]["kinds"] if k["kind"] == "tie")
    assert tie["concrete"] > 1 and sum(s["kg"] for s in tie["steel"]) > 100


def test_steel_by_hand():
    r = tie_beams.design({**TIE, "ends": 2})
    kg = r["kg"][12] / (144 / 162.2)
    assert kg == pytest.approx(4 * (4.0 + 2 * r["bend"] / 1000))


def test_a_small_size_of_mine_fails_and_is_kept():
    r = whole.design({**BASE, "walls": "brick", "xs": [6, 6], "sizes": {"A1-B1/t": [200, 200]}})
    p = next(p for p in r["parts"] if p["id"] == "A1-B1/t")
    assert p["mine"] and p["size"].startswith("200 × 200") and p["state"] == "fail"
