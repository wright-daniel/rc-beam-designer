"""The beam over a lift door, the beams that meet the lift walls and the ties, checked by hand."""

import math

import pytest

import building_design
import core_beams
import core_wall

S = core_wall.section(1.9, 1.7, 200)


def _door(**also):
    return core_beams.door({"b": 230, "D": 450, "clear": 1.9, "storey": 3.0, "section": S, "shear": 600.0, "load": 30.0, "fck": 25, "fy": 500, **also})


def test_share_through_the_door_by_hand():
    # Bending 1.9^3 / (12 x 0.35 x I), shear 1.2 x 1.9 / (0.4 x 0.35 x A), then x 2.1^2 / 3 against 0.5 x 0.4 x 2.3 x 0.2.
    i, a = 0.23 * 0.45 ** 3 / 12, 0.23 * 0.45
    beam = 1 / (1.9 ** 3 / (12 * 0.35 * i) + 1.2 * 1.9 / (0.4 * 0.35 * a))
    front = beam * 2.1 ** 2 / 3
    assert core_beams.through_door(230, 450, 1.9, 3.0, S) == pytest.approx(front / (front + 0.5 * 0.4 * 2.3 * 0.2))
    assert core_beams.through_door(230, 900, 1.9, 3.0, S) > 2 * core_beams.through_door(230, 450, 1.9, 3.0, S)


def test_the_door_beam_is_stronger_in_shear_than_in_bending():
    one = _door()
    assert one["push"] == pytest.approx(one["share"] * 600 * 3 / 2.1)
    n, dia = one["bars"]
    strong = core_beams._strength(n, dia, 230, 450 - 40 - dia / 2, 25, 500)
    assert strong >= 1.5 * one["push"] * 1.9 / 2 + 30 * 1.9 ** 2 / 12
    assert one["shear"] >= 1.4 * 2 * strong / 1.9 + 30 * 1.9 / 2 - 1e-6
    assert all(c["status"] == "SAFE" for c in one["checks"].values())


def test_a_short_deep_beam_under_a_hard_shear_gets_crossing_bars():
    one = _door(D=900, clear=1.2, shear=1500.0)
    assert one["cross"]
    n, dia = one["cross"]
    slope = math.atan(800 / 1200)
    assert one["checks"]["hold"]["provided"] == pytest.approx(n * math.pi / 4 * dia ** 2 * 1.74 * 500 * math.sin(slope) / 1000)
    assert "crossing" in one["text"]


def test_too_much_for_the_beam_is_said():
    assert any(c["status"] == "UNSAFE" for c in _door(shear=6000.0)["checks"].values())


def test_a_short_piece_of_beam_has_the_shear_of_its_hinges():
    one = core_beams.meeting({"b": 300, "D": 600, "clear": 1.0, "sagging": 100.0, "hogging": 150.0, "load": 40.0, "dia": 12, "fck": 25, "fy": 500})
    assert one["shear"] == pytest.approx(1.4 * 250 / 1 + 20)
    assert one["ok"] and one["hold"] == pytest.approx(0.87 * 500 * one["legs"] * math.pi * 25 * (600 - 46) / one["gap"] / 1000)


def test_a_tie_by_hand():
    one = core_beams.tie(100.0, 125, 25, 500)
    assert one["force"] == 150 and one["bars"] == (2, 16)  # 2 x 201 mm2 x 0.435 = 175 kN
    assert one["past"] >= 150 / (2 * 0.28 * 125)


def _building(**also):
    return {"xs": [4, 3.5, 4], "ys": [4, 4, 3.5], "off": [], "floors": 6, "storeyHeight": 3, "use": "home", "walls": "brick", "inner": "usual", "zone": "IV", "soil": "medium", "sbc": 200,
            "fck": 25, "fy": 500, "footDepth": 2.8, "lifts": [[1, 1, "top", 0, 6, "concrete"]], **also}


def test_the_building_joins_the_walls_to_its_beams():
    d = building_design.design(_building())
    core = next(p for p in d["parts"] if p["kind"] == "core")
    labels = {b["label"]: b["text"] for b in core["bars"]}
    assert core["verdict"] == "SAFE", core["reason"]
    assert "Beam over the door, on every floor" in labels
    # The well stands in the corner at B2: the beam behind it is left with 1 m up to C2, the one beside it with 2 m down to B3.
    assert {k.split(",")[0] for k in labels if k.startswith("Beam B") or k.startswith("Beam C")} == {"Beam B2-C2", "Beam B2-B3"}
    assert "Ties to the back wall, on every floor" in labels and "Ties to the side walls, on every floor" in labels


@pytest.mark.parametrize("end", ["top", "bottom", "left", "right"])
def test_every_way_round_has_its_door_beam(end):
    d = building_design.design(_building(floors=4, zone="III", lifts=[[1, 1, end, 1, 6, "concrete"]]))
    core = next(p for p in d["parts"] if p["kind"] == "core")
    assert sum("over the door" in b["label"] for b in core["bars"]) == 1


def test_a_brick_lift_has_no_such_beams():
    d = building_design.design(_building(lifts=[[1, 1, "top", 0, 6, "brick"]]))
    assert not any(p["kind"] == "core" for p in d["parts"])
