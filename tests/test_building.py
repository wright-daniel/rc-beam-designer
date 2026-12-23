"""Whole-building loads: equilibrium, hand checks and the description reader."""

import pytest

import building as B

BASE = dict(xs=[4, 4, 4], ys=[3, 4.5], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=200)


def make(**k):
    b = {**BASE, **k}
    assert B.validate(b) == []
    return b, B.loads(b)


@pytest.mark.parametrize("change", [
    {}, {"off": [[0, 0]]}, {"xs": [2, 7], "ys": [2.5]}, {"floors": 1}, {"off": [[1, 0], [1, 1]]},
    {"off": [[0, 0, 1], [1, 0, 2], [2, 1]]}, {"floors": 5, "off": [[0, 0, 2], [1, 1, 4]], "sizes": {"A1-B1": [300, 600], "B2": [500]}}])
def test_every_load_reaches_the_ground(change):
    """Weights added up room by room, walls edge by edge, equal the sum on the footings."""
    b, r = make(**change)
    tall, t = B._heights(b), r["slab"] / 1000
    live = dead = 0.0
    for (i, j), k in tall.items():
        area = b["xs"][i] * b["ys"][j]
        live += area * ((k - 1) * 2.0 + 1.5)
        dead += area * (k * 25 * t + (k - 1) * 1.5 + 2.0)
    outer, inner = B.WALLS["brick"][1:]
    for m in r["beams"]:
        (i, j), (i2, _) = m["from"], m["to"]
        sides = [(i, j - 1), (i, j)] if i2 > i else [(i - 1, j), (i, j)]
        ks = sorted(tall.get(s, 0) for s in sides)
        clear = b["storeyHeight"] - m["D"] / 1000
        dead += m["span"] * clear * (ks[0] * inner + (ks[1] - ks[0]) * outer)  # both sides: inner wall; one side: outer
        if ks[0] < ks[1]:
            dead += m["span"] * inner * B.PARAPET  # round the upper roof
        dead += m["span"] * (ks[1] * 25 * m["b"] / 1000 * (m["D"] / 1000 - t) + B.TIE_BEAM)
    dead += sum(c["own"] * len(c["storeys"]) for c in r["columns"])
    assert r["total"]["live"] == pytest.approx(live)
    assert r["total"]["dead"] == pytest.approx(dead)


def test_smaller_upper_floor():
    """Bay A1-B2 stops at the ground floor: its slab is a roof, and A1 has one storey."""
    _, r = make(off=[[0, 0, 1]])
    cols = {c["id"]: c for c in r["columns"]}
    assert len(cols["A1"]["storeys"]) == 1 and len(cols["B1"]["storeys"]) == 3
    slab = next(s for s in r["slabs"] if s["id"] == "A1-B2")
    assert slab["floor"] is None and slab["storeys"] == 1
    step = next(m for m in r["beams"] if m["id"] == "B1-B2")
    low = step["levels"][0]
    assert low["wall"] == pytest.approx(5.2 * (3 - step["D"] / 1000))  # outer wall at the step, not an inner one
    assert any("step" in w for w in r["warnings"])


def test_sizes_grow_with_the_load_and_can_be_set_by_hand():
    light = {m["id"]: m for m in make(walls="none", floors=1, zone="II")[1]["beams"]}
    heavy = {m["id"]: m for m in make(use="office", floors=5)[1]["beams"]}
    assert heavy["B2-C2"]["b"] * heavy["B2-C2"]["D"] > light["B2-C2"]["b"] * light["B2-C2"]["D"]
    _, r = make(sizes={"B2-C2": [230, 300], "B2": [600]}, use="office", floors=5)
    beam = next(m for m in r["beams"] if m["id"] == "B2-C2")
    assert (beam["b"], beam["D"], beam["mine"], beam["small"]) == (230, 300, True, True)
    column = next(c for c in r["columns"] if c["id"] == "B2")
    assert column["size"] == 600 and not column["small"] and column["send"]["b"] == 600
    assert any("Too small" in w and "B2-C2" in w for w in r["warnings"])


def test_empty_top_storeys_do_not_count():
    assert make(floors=3, off=[[i, j, 2] for i in range(3) for j in range(2)])[1]["total"] == make(floors=2)[1]["total"]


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


@pytest.mark.parametrize("bad,field", [({"xs": []}, "xs"), ({"xs": [1]}, "gap"), ({"floors": 2.5}, "floors"), ({"floors": 11}, "floors"),
                                       ({"use": "castle"}, "use"), ({"sbc": -5}, "sbc"), ({"sizes": {"A1-B1": [230, -5]}}, "sizes"), ({"sizes": {"A1": [50]}}, "sizes"), ({"off": [[i, j] for i in range(3) for j in range(2)]}, "off")])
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


@pytest.mark.parametrize("shape", "LTU")
def test_described_shapes(shape):
    got = B.describe(f"2 floor {shape} shaped house 12 x 12 m")["changes"]
    b, r = make(**got)
    assert 0 < len(r["slabs"]) < len(b["xs"]) * len(b["ys"])
