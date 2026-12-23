"""Whole-building loads: equilibrium, hand checks and the description reader."""

import pytest

import building as B

BASE = dict(xs=[4, 4, 4], ys=[3, 4.5], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=200)


def make(**k):
    b = {**BASE, **k}
    assert B.validate(b) == []
    return b, B.loads(b)


@pytest.mark.parametrize("change", [{}, {"off": [[0, 0]]}, {"xs": [2, 7], "ys": [2.5]}, {"floors": 1}, {"off": [[1, 0], [1, 1]]}])
def test_every_load_reaches_the_ground(change):
    """Weights added up from the drawing equal the sum on the footings."""
    b, r = make(**change)
    n, s = b["floors"], r["sizes"]
    area = sum(b["xs"][i] * b["ys"][j] for i, j in B._bays(b))
    live = area * ((n - 1) * 2.0 + 1.5)
    dead = area * (n * 25 * s["slab"] / 1000 + (n - 1) * 1.5 + 2.0)
    outer, inner = B.WALLS["brick"][1:]
    clear = b["storeyHeight"] - s["beamD"] / 1000
    for m in r["beams"]:
        per = outer if m["outer"] else inner
        dead += m["span"] * (n * per * clear + (inner * B.PARAPET if m["outer"] else 0) + n * 25 * s["beamB"] / 1000 * (s["beamD"] - s["slab"]) / 1000 + B.TIE_BEAM)
    dead += sum(n * 25 * (c["size"] / 1000) ** 2 * clear for c in r["columns"])
    assert r["total"]["live"] == pytest.approx(live)
    assert r["total"]["dead"] == pytest.approx(dead)


def test_inner_column_by_hand():
    """B2 carries 4 x 3.75 m: live 15 x (2 + 2 + 1.5) = 82.5 kN."""
    _, r = make()
    c = next(c for c in r["columns"] if c["id"] == "B2")
    assert c["footing"]["live"] == pytest.approx(82.5)
    assert [s["level"] for s in c["storeys"]] == [1, 2, 3]
    assert c["storeys"][0]["dead"] > c["storeys"][1]["dead"] > c["storeys"][2]["dead"]


def test_beam_page_gets_the_real_column_width():
    _, r = make()
    assert {m["send"]["supportWidth"] for m in r["beams"]} == {min(c["size"] for c in r["columns"])}


def test_equal_spans_cancel_dead_moments():
    _, r = make()
    c = next(c for c in r["columns"] if c["id"] == "B1")
    assert c["moments"]["xDead"] == pytest.approx(0)
    assert c["moments"]["xLive"] > 0


def test_removed_corner_room_has_no_corner_column():
    _, r = make(off=[[0, 0]])
    assert "A1" not in {c["id"] for c in r["columns"]}
    assert any("twists" in w for w in r["warnings"])


def test_tall_buildings_in_earthquake_zones_are_flagged():
    assert any("too small" in w for w in make(floors=8)[1]["warnings"])
    assert not any("too small" in w for w in make(floors=3)[1]["warnings"])
    assert not any("too small" in w for w in make(floors=8, zone="II")[1]["warnings"])


@pytest.mark.parametrize("bad,field", [({"xs": []}, "xs"), ({"xs": [1]}, "gap"), ({"floors": 2.5}, "floors"), ({"floors": 11}, "floors"),
                                       ({"use": "castle"}, "use"), ({"sbc": -5}, "sbc"), ({"off": [[i, j] for i in range(3) for j in range(2)]}, "off")])
def test_bad_input_is_refused(bad, field):
    assert field in [e["field"] for e in B.validate({**BASE, **bad})]


@pytest.mark.parametrize("text,want", [
    ("3 floor house, 12 by 9 m, zone IV", dict(floors=3, zone="IV", use="home")),
    ("G+2 apartment 30x40 in Pune, soft soil", dict(floors=3, zone="III", soil="soft")),
    ("two storey office 40 ft x 60 ft Delhi, aac block walls, 3.5 m high", dict(floors=2, use="office", walls="block", storeyHeight=3.5)),
])
def test_description(text, want):
    got = B.describe(text)["changes"]
    assert {k: got.get(k) for k in want} == want
    assert B.validate({**BASE, **got}) == []


def test_description_sizes():
    got = B.describe("house 12 by 9 m")["changes"]
    assert sum(got["xs"]) == pytest.approx(12) and sum(got["ys"]) == pytest.approx(9)
    feet = B.describe("30 x 40 house")["changes"]
    assert sum(feet["xs"]) == pytest.approx(9.144, abs=0.03) and sum(feet["ys"]) == pytest.approx(12.192, abs=0.03)
    assert B.describe("hello")["changes"] == {}
