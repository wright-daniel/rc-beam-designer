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
    {"off": [[0, 0, 1], [1, 0, 2], [2, 1]]}, {"floors": 5, "off": [[0, 0, 2], [1, 1, 4]], "sizes": {"A1-B1": [300, 600], "B2": [500]}}, {"heights": [[1, 4.2], [3, 2.8]]}])
def test_every_load_reaches_the_ground(change):
    """Weights added up room by room, walls edge by edge, equal the sum on the footings."""
    b, r = make(**change)
    tall, t = B._heights(b), r["slab"] / 1000
    live = dead = 0.0
    for (i, j), k in tall.items():
        area = b["xs"][i] * b["ys"][j]
        live += area * ((k - 1) * 2.0 + 1.5)
        dead += area * (k * 25 * t + (k - 1) * 1.5 + 2.0)
    outer, inner = B.wall_weights(b)
    tall_of = lambda s: dict(map(tuple, b.get("heights") or [])).get(s, b["storeyHeight"])  # noqa: E731
    for m in r["beams"]:
        (i, j), (i2, _) = m["from"], m["to"]
        sides = [(i, j - 1), (i, j)] if i2 > i else [(i - 1, j), (i, j)]
        ks = sorted(tall.get(s, 0) for s in sides)
        for s in range(1, ks[1] + 1):  # both sides: inner wall; one side: outer
            dead += m["span"] * (tall_of(s) - m["D"] / 1000) * (inner if s <= ks[0] else outer)
        if ks[0] < ks[1]:
            dead += m["span"] * inner * B.PARAPET  # round the upper roof
        dead += m["span"] * ks[1] * 25 * m["b"] / 1000 * (m["D"] / 1000 - t)
    dead += sum(t["own"] * t["span"] for t in r["ties"])
    dead += sum(25 * (c["size"] / 1000) ** 2 * c["run"] + 25 * (c["size"] / 1000) ** 2 * 1.5 for c in r["columns"])  # and 1.5 m below ground
    assert r["total"]["live"] == pytest.approx(live)
    assert r["total"]["dead"] == pytest.approx(dead)


def test_smaller_upper_floor():
    """Bay A1-B2 stops at the ground floor: its slab is a roof, and A1 has one storey."""
    _, r = make(off=[[0, 0, 1]])
    cols = {c["id"]: c for c in r["columns"]}
    assert len(cols["A1"]["storeys"]) == 1 and len(cols["B1"]["storeys"]) == 3
    slab = next(s for s in r["slabs"] if s["id"] == "A1-B2")
    assert slab["floor"] is None and [a["level"] for a in slab["areas"]] == [1]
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


@pytest.mark.parametrize("bad,field", [({"xs": []}, "xs"), ({"xs": [0.2]}, "gap"), ({"floors": 2.5}, "floors"), ({"floors": 11}, "floors"),
                                       ({"use": "castle"}, "use"), ({"sbc": -5}, "sbc"), ({"footDepth": 9}, "footDepth"), ({"balconies": [["x", 0, 0, 2, 4]]}, "balconies"), ({"sizes": {"A1-B1": [230, -5]}}, "sizes"), ({"sizes": {"A1": [50]}}, "sizes"), ({"off": [[i, j] for i in range(3) for j in range(2)]}, "off")])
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


def total(r):
    return r["total"]["dead"] + r["total"]["live"]


def beam(r, name):
    return next(m for m in r["beams"] if m["id"] == name)


def test_split_room_by_hand():
    """Room A1-B2 (4 x 3 m) cut at x = 2 m on the ground storey only: a 3 m beam with two 2 x 3 m panels."""
    b, r = make(splits=[[0, 0, 1, "y", 0.5]], floors=2)
    s = beam(r, "A1-B2/s")
    assert s["span"] == 3 and len(s["levels"]) == 1
    live = s["levels"][0]["live"]
    assert live == pytest.approx(2.0 * 2 * (1 * 3 - 1.0))  # each side: 45 degree trapezium, 3 x 1 m less two corners of 0.5
    top = beam(r, "A1-B1")["levels"][0]
    assert top["points"][0]["at"] == 2 and top["points"][0]["live"] == pytest.approx(live / 2)
    assert beam(r, "B1-C1")["levels"][0]["points"] == []  # the next room is untouched
    whole = make(floors=2)[1]
    assert r["total"]["live"] == pytest.approx(whole["total"]["live"])
    assert len(r["columns"]) == len(whole["columns"])


def test_uneven_split_loads_the_nearer_column_more():
    _, r = make(splits=[[0, 0, 1, "y", 0.25]], floors=1)
    top = beam(r, "A1-B1")["levels"][0]
    assert top["liveEnds"][0] > top["liveEnds"][1]
    assert sum(top["deadEnds"]) == pytest.approx(top["dead"]) and sum(top["liveEnds"]) == pytest.approx(top["live"])


def test_wall_with_no_beam_below_is_spread_on_the_slab():
    """A wall on storey 2 alone stands on the slab below it, at least a third of its weight per metre."""
    plain, r = make(floors=2)[1], make(floors=2, partitions=[[0, 0, 2, 3.0]])[1]
    wall = 2.9 * (3 - r["slab"] / 1000)  # 0.115 x 20 + 0.6 of plaster
    assert r["slabs"][0]["floor"]["dead"] - plain["slabs"][0]["floor"]["dead"] == pytest.approx(max(wall * 3 / 12, wall / 3))
    assert make(floors=2, partitions=[[0, 0, 1, 3.0]])[1]["total"] == plain["total"]  # on the ground it rests on the soil


def test_balcony_by_hand():
    """1.2 m out from A1-B1 on the 1st floor: 4 x 1.2 m at 3 kN/m2, no new columns, only that beam loaded."""
    plain, r = make(floors=2)[1], make(floors=2, balconies=[["x", 0, 0, 2, 1.2]])[1]
    assert len(r["columns"]) == len(plain["columns"]) and len(r["balconies"]) == 1
    assert r["total"]["live"] - plain["total"]["live"] == pytest.approx(4 * 1.2 * 3)
    assert beam(r, "A1-B1")["levels"][0]["live"] - beam(plain, "A1-B1")["levels"][0]["live"] == pytest.approx(14.4)
    assert beam(r, "A1-B1")["levels"][1]["live"] == beam(plain, "A1-B1")["levels"][1]["live"]
    send = r["balconies"][0]["send"]
    assert send["type"] == "cantilever" and send["lx"] == 1.2


@pytest.mark.parametrize("spot", [["x", 0, 1, 2, 1.0], ["x", 0, 0, 1, 1.0]])
def test_balcony_needs_an_outer_wall_above_ground(spot):
    assert make(floors=2, balconies=[spot])[1]["balconies"] == []


def test_open_ground_floor_keeps_columns_but_not_walls():
    full, r = make(floors=2)[1], make(floors=2, open=[[i, j, 1] for i in range(3) for j in range(2)])[1]
    assert len(r["columns"]) == len(full["columns"]) and r["total"]["live"] == pytest.approx(full["total"]["live"])
    assert r["total"]["dead"] < full["total"]["dead"]
    assert any("soft storey" in w for w in r["warnings"])


def test_deeper_footings_are_wider():
    low, deep = make(footDepth=1)[1], make(footDepth=3)[1]
    assert all(c["footing"]["side"] >= a["footing"]["side"] for a, c in zip(low["columns"], deep["columns"]))
    assert deep["columns"][4]["footing"]["side"] > low["columns"][4]["footing"]["side"]
    assert deep["columns"][0]["footing"]["send"]["depth"] == 3


def test_ideas_work_when_applied():
    b, r = make(xs=[7, 3], ys=[7], floors=2, sizes={"A1-B1": [230, 300]}, balconies=[["x", 0, 0, 2, 2.0]], footDepth=0.6)
    found = B.ideas(b)
    assert len(found) == 3
    for idea in found:
        assert B.validate({**b, **idea["set"]}) == [] and idea["why"]
    beam_idea = next(i for i in found if "extra beam" in i["title"])
    after = B.loads({**b, **beam_idea["set"]})
    assert after["slab"] < r["slab"] and after["total"]["concrete"] < r["total"]["concrete"]
    assert B.ideas(make(floors=2)[0]) == [] or all("why" in i for i in B.ideas(make(floors=2)[0]))


def frame_weight(r, b):
    """What the sizes themselves weigh, so that buildings with other beams can be compared."""
    beams = sum(x["own"] * m["span"] for m in r["beams"] for x in m["levels"])
    ties = sum(t["own"] * t["span"] for t in r["ties"])
    return beams + ties + sum(25 * (c["size"] / 1000) ** 2 * (c["run"] + b["footDepth"]) for c in r["columns"])


@pytest.mark.parametrize("change", [
    {"goneColumns": [[1, 1, 1]]}, {"goneColumns": [[1, 1, 2]]}, {"goneColumns": [[1, 0, 1]]}, {"goneColumns": [[1, 1, 1]], "splits": [[0, 0, 1, "y", 0.3], [1, 1, 2, "x", 0.6]]},
    {"goneBeams": [["y", 2, 1, 1], ["y", 2, 1, 2]], "zone": "II"}, {"goneBeams": [["x", 1, 2, 1]], "zone": "II"}])
def test_nothing_gets_lost_when_a_part_is_taken_out(change):
    """Slabs, live load and tie beams stay the same, whatever carries them. No walls, as their height follows the beam depth."""
    grid = dict(xs=[4, 3.5, 4], ys=[3, 3.5, 3], walls="none", floors=3, footDepth=1.5)
    b, r = make(**{**grid, "zone": "III", **change})
    c, plain = make(**{**grid, "zone": "III", **change, "goneColumns": [], "goneBeams": []})
    assert r["back"] == [] and r["total"]["live"] == pytest.approx(plain["total"]["live"])
    slabs = lambda q: 25 * q["slab"] / 1000 * q["total"]["area"]  # noqa: E731
    assert r["total"]["dead"] - frame_weight(r, b) - slabs(r) == pytest.approx(plain["total"]["dead"] - frame_weight(plain, c) - slabs(plain))


def test_long_beam_by_hand():
    """B2 out of a 4 + 4 by 3 + 3 m floor: the beams run the short way, 6 m, with the beams across resting in the middle."""
    b, r = make(xs=[4, 4], ys=[3, 3], goneColumns=[[1, 1, 1]], walls="none", floors=1, zone="II", sbc=300)
    assert "B2" not in {c["id"] for c in r["columns"]}
    long = beam(r, "B1-B3")
    assert long["long"] and long["span"] == 6 and [p["at"] for p in long["levels"][0]["points"]] == [3, 3]
    # Each 4 x 3 m room gives a triangle 3 x 1.5 / 2 = 2.25 m2 to a short side and 3.75 m2 to a long side, at 1.5 kN/m2.
    assert long["levels"][0]["live"] == pytest.approx(1.5 * (4 * 2.25 + 2 * 2 * 3.75 / 2))
    ends = {c["id"]: c["footing"]["live"] for c in r["columns"]}
    assert ends["B1"] == pytest.approx(ends["B3"]) and sum(ends.values()) == pytest.approx(8 * 6 * 1.5)


@pytest.mark.parametrize("out,why", [([0, 0, 1], "corner"), ([9, 9, 1], "no column")])
def test_columns_that_must_stay(out, why):
    _, r = make(goneColumns=[out])
    assert why in r["back"][0] and any(why in w for w in r["warnings"])


def test_two_columns_in_line_can_go_if_one_beam_can_span_it():
    gone = [[1, 1, 1], [2, 1, 1]]
    b, r = make(xs=[2, 2, 2], ys=[3, 3], walls="none", floors=1, zone="II", goneColumns=gone)
    assert r["back"] == [] and beam(r, "A2-D2")["span"] == 6 and [p["at"] for p in beam(r, "A2-D2")["levels"][0]["points"]] == [2, 2, 4, 4]
    assert sum(c["footing"]["live"] for c in r["columns"]) == pytest.approx(6 * 6 * 1.5)
    back = make(xs=[4, 4, 4], ys=[3, 3, 3], goneColumns=gone)[1]["back"]
    assert len(back) == 0  # each on its own 6 m beam the other way
    back = make(xs=[4, 4, 4], ys=[3.5, 3.5, 3.5], goneColumns=[[1, 1, 1], [1, 2, 1], [2, 1, 1]])[1]["back"]
    assert back  # somewhere a beam would rest on nothing


@pytest.mark.parametrize("out,why", [(["x", 0, 0, 1], "edge"), (["y", 1, 0, 1], "only beam"), (["y", 1, 1, 1], "the only beam")])
def test_beams_that_must_stay(out, why):
    assert why in make(goneBeams=[out])[1]["back"][0]


def test_one_slab_over_two_rooms():
    b, r = make(xs=[3, 2, 4], ys=[3, 4, 3], goneBeams=[["y", 1, 1, 1]], floors=1)
    slab = next(s for s in r["slabs"] if s["id"] == "A2-C3")
    assert (slab["lx"], slab["ly"]) == (4, 5) and slab["areas"] == [{"level": 1, "room": ((0, 1), (1, 1))}]
    assert "B2-B3" not in {m["id"] for m in r["beams"]}


def test_wall_thickness_and_inner_walls():
    assert B.wall_weights({"walls": "brick"}) == pytest.approx((5.2, 2.9))
    assert B.wall_weights({"walls": "block", "wallOut": 150, "wallIn": 75}) == pytest.approx((11 * 0.15 + 0.6, 11 * 0.075 + 0.6))
    _, r = make(floors=2, inner="usual")
    clear = 3 - r["slab"] / 1000
    floor = r["slabs"][0]["floor"]["dead"]
    assert floor == pytest.approx(25 * r["slab"] / 1000 + 1.5 + 2.9 * clear / 3)
    assert beam(r, "B1-B2")["levels"][0]["wall"] == 0 and beam(r, "A1-A2")["levels"][0]["wall"] > 0
    assert make(floors=2, inner="0.05")[1]["slabs"][0]["floor"]["dead"] == pytest.approx(25 * r["slab"] / 1000 + 1.5 + 1.0)  # IS 875-2: 1 kN/m2 at least


def test_soil_without_a_report():
    known = B.ground({"soilKind": "sand", "soil": "auto", "sbc": 180, "sbcSource": "report", "water": 1})
    assert (known["sbc"], known["source"], known["soil"]) == (180, "report", "medium")
    dry, wet = (B.ground({"soilKind": "sand", "soil": "auto", "sbc": None, "water": w}) for w in (None, 1.0))
    assert (dry["sbc"], dry["source"]) == (245, "assumed") and wet["sbc"] == round(245 / 2)
    b, r = make(sbc=None, soilKind="clay", soil="auto")
    assert r["ground"]["sbc"] == 150 and "assumed" in r["assumptions"][-1]


def test_taller_ground_floor_reaches_the_column_page():
    _, r = make(heights=[[1, 4.5]])
    c = r["columns"][0]
    assert c["send"]["height"] == pytest.approx(4.5 - max(m["D"] for m in r["beams"] if "A1" in m["id"].split("-")) / 1000, abs=0.01)
    assert c["send"]["eqStoreyHeight"] == 4.5


def _worst_moments(spans, dead, live):
    """Exact: the three-moment equation with live load on every set of spans, for a line held on simple supports."""
    n, out = len(spans), [[0.0, 0.0] for _ in spans]
    for on in range(2 ** n):
        w = [dead + (live if on >> k & 1 else 0) for k in range(n)]
        a = [[0.0] * (n + 1) for _ in range(n + 1)]
        rhs = [0.0] * (n + 1)
        a[0][0] = a[n][n] = 1.0
        for k in range(1, n):
            p, q = spans[k - 1], spans[k]
            a[k][k - 1], a[k][k], a[k][k + 1] = p, 2 * (p + q), q
            rhs[k] = -(w[k - 1] * p ** 3 + w[k] * q ** 3) / 4
        for k in range(1, n + 1):  # tridiagonal
            f = a[k][k - 1] / a[k - 1][k - 1]
            a[k] = [x - f * y for x, y in zip(a[k], a[k - 1])]
            rhs[k] -= f * rhs[k - 1]
        m = [0.0] * (n + 1)
        for k in reversed(range(n + 1)):
            m[k] = (rhs[k] - (a[k][k + 1] * m[k + 1] if k < n else 0.0)) / a[k][k]
        for k, L in enumerate(spans):
            sag = max(m[k] + (m[k + 1] - m[k]) * t / 50 + w[k] * L * L * t / 50 * (1 - t / 50) / 2 for t in range(51))
            out[k] = [max(out[k][0], sag), max(out[k][1], -m[k], -m[k + 1])]
    return out


@pytest.mark.parametrize("spans", [[4], [4, 4], [3, 4.5], [6, 3], [3, 5, 3], [5, 2.5, 5], [2, 4, 3, 6], [3, 6, 6]])  # where the tables hold, the code gives them
def test_raised_load_covers_uneven_lines(spans):
    """The moments of Tables 12 and 13 under the raised load are not below the exact ones."""
    import beam_loads
    for dead, live in ((20, 5), (15, 15)):
        for k, (sag, hog) in enumerate(_worst_moments(spans, dead, live)):
            up = B._raise_load(spans, k)
            pos = "interior" if up == 1 and 0 < k < len(spans) - 1 else "end"
            f = beam_loads.design_forces({"b": 230, "D": 400, "span": spans[k], "supportType": "continuous", "fy": 500,
                                          "loads": {"dead": up * dead, "live": up * live, "selfWeight": False, "spanPosition": pos}})
            assert f["muSagging"] / 1.5 >= 0.97 * sag, (spans, k, "sag")
            assert f["muHogging"] / 1.5 >= 0.97 * hog, (spans, k, "hog")


def test_people_on_a_balcony():
    """IS 875-2 Table 1: 3 kN/m2 for homes and at least 4 elsewhere, or 1.5 kN/m along the edge."""
    assert B.balcony_live({"use": "home"}, 1.2) == (3, 3)
    assert B.balcony_live({"use": "home"}, 0.75) == (3, pytest.approx(4))  # 1.5 x 0.75 = 4 x 0.75² / 2
    assert B.balcony_live({"use": "school"}, 1.5) == (4, 4)


def test_towns_of_annex_e():
    zone = lambda t: next(z for z, names in B.CITIES.items() if t in names.split())  # noqa: E731
    assert [zone(t) for t in ("jamshedpur", "cuttack", "patna", "darbhanga")] == ["II", "III", "IV", "V"]
    every = " ".join(B.CITIES.values()).split()
    assert len(every) == len(set(every))
