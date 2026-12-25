"""Slanted beams: a corner of the floor cut off by a slanted wall."""
import math

import pytest

import building
import building_design

BASE = dict(xs=[3, 4, 4], ys=[3, 4], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=200, off=[[0, 0, 0]])
CUT = [["tl", 0, 0, 0, 0, s] for s in (1, 2, 3)]


def loads(**more):
    return building.loads({**BASE, "slants": CUT, **more})


def beam_of(r):
    return next(b for b in r["beams"] if b.get("slant"))


def test_geometry_of_the_cut_corner():
    r = loads()
    b = beam_of(r)
    assert r["back"] == [] and b["id"] == "A2-B1/d"
    assert b["span"] == pytest.approx(3 * math.sqrt(2), abs=0.01)
    slab = next(s for s in r["slabs"] if s["id"].endswith("/v"))
    assert slab["area"] == pytest.approx(4.5, abs=0.01) and slab["levels"] == [1, 2, 3]
    assert slab["triangle"] == [[0, 1], [1, 0], [1, 1]] or slab["triangle"] == [(0, 1), (1, 0), (1, 1)]


def test_the_slab_shares_its_load_by_the_length_of_each_side():
    """The yield lines meet at the middle of the inside circle, so each side takes r / 2 x its length."""
    r = loads()
    long, leg = 3 * math.sqrt(2), 3.0
    whole = {}
    for b in r["beams"]:
        for row in b["levels"]:
            for kind, name, dead, live in ((s[0], s[1], s[2], s[3]) for s in row.get("src", [])):
                if kind == "slab" and name.endswith("/v") and row["level"] == 1:
                    whole[b["id"]] = live
    assert set(whole) == {"A2-B1/d", "A2-B2", "B1-B2"}
    assert sum(whole.values()) == pytest.approx(2.0 * 4.5, rel=0.02)
    assert whole["A2-B1/d"] / whole["A2-B2"] == pytest.approx(long / leg, rel=0.02)


def test_all_the_load_reaches_the_footings():
    r = loads()
    total = r["total"]
    down = sum(c["footing"]["dead"] + c["footing"]["live"] for c in r["columns"])
    assert down == pytest.approx(total["dead"] + total["live"] if isinstance(total, dict) else total, rel=0.01)


def test_the_cut_adds_a_triangle_of_floor():
    """The live load grows by exactly the triangle on two floors and the roof."""
    live = lambda r: sum(c["footing"]["live"] for c in r["columns"])
    more = live(loads()) - live(building.loads(BASE))
    roof = next(s for s in loads()["slabs"] if s["id"].endswith("/v"))["roof"]["live"]
    assert more == pytest.approx(4.5 * (2 * 2.0 + roof), rel=0.03)


@pytest.mark.parametrize("more", [
    {"xs": [6, 4, 4], "ys": [5, 4]},  # 7.8 m long
    {"xs": [1.6, 4, 4], "ys": [5, 4]},  # too sharp
])
def test_a_corner_that_does_not_work_is_left_out_and_said(more):
    r = loads(**more)
    assert not any(b.get("slant") for b in r["beams"])
    assert any("slanted" in t for t in r["back"])


def test_only_the_floors_that_are_cut():
    r = loads(slants=CUT[:2])
    assert [row["level"] for row in beam_of(r)["levels"]] == [1, 2]


def test_the_frame_gives_a_moment_between_free_and_fixed():
    d = building_design.design({**BASE, "slants": CUT})
    part = next(p for p in d["parts"] if p["id"] == "A2-B1/d")
    send = part["send"]
    top = max(1.5 * (row["dead"] + row["live"]) for row in beam_of(d["loads"])["levels"])
    span = 3 * math.sqrt(2)
    assert top * span / 24 * 0.9 < float(send["frSag"]) < top * span / 5
    assert float(send["frHog"]) > 0 and float(send["frV"]) >= top / 2 * 0.95
    assert d["done"] and all(p["verdict"] == "SAFE" for p in d["parts"])


def test_mirrored_corners_give_the_same_beam():
    first = building_design.design({**BASE, "slants": CUT})
    other = building_design.design({**BASE, "xs": BASE["xs"][::-1], "off": [[2, 0, 0]], "slants": [["tr", 2, 0, 2, 0, s] for s in (1, 2, 3)]})
    pick = lambda d: next(p for p in d["parts"] if p["id"].endswith("/d"))
    for k in ("frSag", "frHog", "frV"):
        assert float(pick(first)["send"][k]) == pytest.approx(float(pick(other)["send"][k]), rel=0.02)


def test_load_still_reaches_the_footings_without_the_column_at_the_square_corner():
    r = loads(goneColumns=[[1, 1, 1]])
    whole = loads()
    live = lambda r: sum(c["footing"]["live"] for c in r["columns"])
    assert beam_of(r) and live(r) == pytest.approx(live(whole), rel=0.01)


def test_the_columns_at_the_ends_of_a_slanted_beam_stay():
    r = loads(goneColumns=[[1, 0, 1]])
    assert beam_of(r) and any("Column B1 is back" in t for t in r["back"])


def slanted(**more):
    d = building_design.design({**BASE, "slants": CUT, **more})
    return d, next(p for p in d["parts"] if p["id"].endswith("/d"))


def test_twist_of_the_slab_by_hand():
    """Without an earthquake: 0.0513 w (2r)² along the beam, and the slab on its face, or the twist that cracks it if that is less."""
    d, p = slanted(zone="II")
    m = beam_of(d["loads"])
    row = max(m["levels"], key=lambda x: x["twistDead"] + x["twistLive"])
    # w = 4 and 2 kN/m2, r = 0.9 m, a beam 230 wide
    assert building._slant_twist((4.0, 2.0), {"radius": 0.9}, 230) == pytest.approx((0.0513 * 4 * 1.8 ** 2 + 4 * 0.9 * 2 / 3 * 0.115, 0.0513 * 2 * 1.8 ** 2 + 2 * 0.9 * 2 / 3 * 0.115))
    tu = 1.5 * p["send"]["torsion"] * p["send"]["span"] / 2
    assert tu == pytest.approx(1.5 * (row["twistDead"] + row["twistLive"]), rel=0.01)
    assert tu <= building.cracks_in_twist({}, (m["b"], m["D"])) + 0.05
    assert p["verdict"] == "SAFE"


def test_cracking_twist_by_hand():
    area, edge = 230 * 450, 2 * (230 + 450)
    assert building.cracks_in_twist({"fck": 25}, (230, 450)) == pytest.approx(0.33 * math.sqrt(20) * area ** 2 / edge / 1e6)


def test_an_earthquake_asks_for_all_the_twist_the_beam_can_draw():
    d, p = slanted(zone="V")
    m = beam_of(d["loads"])
    assert 1.5 * p["send"]["torsion"] * p["send"]["span"] / 2 == pytest.approx(building.cracks_in_twist(d["input"] if "input" in d else {}, (m["b"], m["D"])), rel=0.01)
    assert p["verdict"] == "SAFE"
    assert any(b["label"].startswith("Side bars") for b in p["bars"])


def test_only_the_slanted_beam_is_twisted_by_it():
    d, _ = slanted()
    assert not any(p["send"].get("torsion") for p in d["parts"] if p["kind"] == "beam" and not p["id"].endswith("/d"))


def test_the_twist_bends_the_columns_away_from_the_slab_side():
    """The way from the beam to the square corner is at right angles to the beam."""
    m = beam_of(loads())
    assert m["inner"]["x"] * m["slant"]["x"] + m["inner"]["y"] * m["slant"]["y"] == pytest.approx(0)
    assert m["inner"]["x"] > 0 and m["inner"]["y"] > 0  # the top left corner is cut off
