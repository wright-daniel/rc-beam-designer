"""Concrete, steel and shuttering of a whole building (quantities.py), against sums done by hand."""

import math

import pytest

import building_design as whole
import quantities
from reports.beam_bbs import build_beam_bbs
from service import beam_service

ROOM = {"xs": [4], "ys": [4], "floors": 1, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "zone": "II", "soil": "medium", "sbc": 200, "sbcSource": "report"}
HOUSE = {**ROOM, "xs": [4, 3.5, 4], "ys": [4, 3.5], "floors": 3, "zone": "III"}


def _by_kind(b):
    r = whole.design(b)
    return r, {k["kind"]: k for k in r["loads"]["quantities"]["kinds"]}


def test_one_room_by_hand():
    r, q = _by_kind(ROOM)
    loads = r["loads"]
    t, (b, D), c = loads["slab"] / 1000, (loads["beams"][0][k] / 1000 for k in "bD"), loads["columns"][0]["size"] / 1000
    assert {(m["b"], m["D"]) for m in loads["beams"]} == {(b * 1000, D * 1000)} and {x["size"] for x in loads["columns"]} == {c * 1000}
    clear = 4 - c
    lip = 16 * 0.115
    assert q["slab"]["concrete"] == pytest.approx((16 + lip) * t)
    assert q["beam"]["concrete"] == pytest.approx(4 * clear * b * (D - t))
    assert q["beam"]["form"] == pytest.approx(4 * clear * (b + 2 * (D - t)))
    assert q["slab"]["form"] == pytest.approx(16 - 4 * clear * b - 4 * c * c + 16 * t)
    feet = [[float(v) / 1000 for v in p["bars"][0]["text"].replace(" mm", "").replace(" thick", "").replace(", ", " × ").split(" × ")] for p in r["parts"] if p["kind"] == "footing"]
    assert q["footing"]["concrete"] == pytest.approx(sum(x * y * z for x, y, z in feet))
    assert q["footing"]["form"] == pytest.approx(sum(2 * (x + y) * z for x, y, z in feet))
    assert q["column"]["concrete"] == pytest.approx(sum(c * c * (4.5 - t - z) for _, _, z in feet))


def test_column_steel_by_hand():
    r, q = _by_kind(ROOM)
    bars = 0.0
    for p in (p for p in r["parts"] if p["kind"] == "column"):
        n, dia = (int(v) for v in p["bars"][0]["text"].split(" ")[0].split("-"))
        lap = q_lap(p)
        bars += n * dia * dia / 162.2 * (4.5 + lap + quantities.STARTER_LEG)
    main = {int(p["bars"][0]["text"].split(" ")[0].split("-")[1]) for p in r["parts"] if p["kind"] == "column"}
    ties = {int(p["bars"][1]["text"].split(" ")[0]) for p in r["parts"] if p["kind"] == "column"}
    assert not main & ties
    assert sum(s["kg"] for s in q["column"]["steel"] if s["dia"] in main) == pytest.approx(bars)


def q_lap(p):
    from database import get_development_length
    dia = int(p["bars"][0]["text"].split(" ")[0].split("-")[1])
    return math.ceil(max(get_development_length(25, 500, dia), 30 * dia) / 10) / 100


def test_bars_over_a_column_are_shared():
    p = next(p for p in whole.design(HOUSE)["parts"] if p["id"] == "B1-B2")
    i, r = beam_service.run_design(whole.request("beam", p["send"]))
    bbs = build_beam_bbs(i, r)
    over = sum(x["weight"] for x in bbs["rows"] if x["description"].startswith("Top bars at support"))
    count = sum(x["count"] for x in bbs["rows"] if x["description"].startswith("Top bars at support"))
    one = sum(x["count"] for x in r["supportSection"]["topBars"]["layers"])
    got = sum(quantities.beam_steel(i, r).values())
    assert count == 2 * one
    assert got == pytest.approx(bbs["totalWeight"] - over / 2)


def test_everything_is_counted_once_per_floor():
    (_, one), (r, three) = _by_kind({**HOUSE, "zone": "II", "floors": 1}), _by_kind({**HOUSE, "zone": "II"})
    assert three["slab"]["concrete"] / one["slab"]["concrete"] == pytest.approx(3 * r["loads"]["slab"] / whole.design({**HOUSE, "zone": "II", "floors": 1})["loads"]["slab"])
    q = r["loads"]["quantities"]
    assert q["missing"] == 0
    assert sum(k["concrete"] for k in q["kinds"][:3]) == pytest.approx(r["loads"]["total"]["concrete"], rel=0.12)
    assert q["kinds"][3]["concrete"] == pytest.approx(r["loads"]["footConcrete"])


def test_steel_and_cost_are_in_the_usual_range():
    r, q = _by_kind(HOUSE)
    steel = {k: sum(s["kg"] for s in v["steel"]) / v["concrete"] for k, v in q.items() if v["concrete"]}
    assert 30 < steel["slab"] < 110 and 80 < steel["beam"] < 250 and 90 < steel["column"] < 350 and 15 < steel["footing"] < 100
    p = r["loads"]["quantities"]["rates"]
    by_hand = sum(k["concrete"] for k in q.values()) * 1.03 * p["concrete"] + sum(k["form"] for k in q.values()) * p["form"] + sum(s["kg"] for k in q.values() for s in k["steel"]) * 1.07 * p["steel"]
    assert r["loads"]["cost"] == pytest.approx(by_hand, abs=501)


def test_a_balcony_adds_to_the_slabs():
    plain, more = (whole.design(b)["loads"]["quantities"]["kinds"] for b in (HOUSE, {**HOUSE, "balconies": [["x", 0, 0, 2, 1.2]]}))
    assert more[0]["concrete"] > plain[0]["concrete"]


@pytest.mark.parametrize("deep", (1.0, 1.5, 2.4))
def test_footing_levels_come_from_the_design(deep):
    from footing_pad import MIN_THICK
    r, q = _by_kind({**HOUSE, "footDepth": deep})
    feet = [p for p in r["parts"] if p["kind"] == "footing"]
    bed = 0.0
    for p in feet:
        L, B, thick = [float(v) for v in p["bars"][0]["text"].replace(" mm", "").replace(" thick", "").replace(", ", " × ").split(" × ")]
        assert p["thick"] == thick >= MIN_THICK
        assert p["levels"]["bottom"] == -deep  # the one depth the user gives
        assert p["levels"]["top"] == pytest.approx(thick / 1000 - deep) and p["levels"]["top"] <= 0
        assert p["levels"]["bed"] == pytest.approx(-deep - 0.1)
        bed += (L / 1000 + 0.2) * (B / 1000 + 0.2) * 0.1
    assert q["bed"]["concrete"] == pytest.approx(bed)
    assert not q["bed"]["steel"]
    assert "levels" not in next(p for p in r["parts"] if p["kind"] == "column")


def test_digging_counts_ground_shared_by_pits_once():
    column = lambda name, at: {"id": name, "at": at, "size": 300, "b": 300, "D": 300}  # noqa: E731
    foot = lambda name, x: {"kind": "footing", "id": f"{name}/f", "columns": [name], "rect": [x - 1, -1, x + 1, 1], "thick": 400, "levels": {"top": -1.1, "bottom": -1.5, "bed": -1.6}}  # noqa: E731
    plan = {"xs": [2.5], "ys": []}
    r = {"footDepth": 1.5, "columns": [column("A1", [0, 0]), column("B1", [1, 0])], "ties": []}
    lip = quantities.BED_LIP + quantities.PIT
    side = 2 + 2 * lip
    one = quantities.earth(plan, {**r, "columns": r["columns"][:1]}, [foot("A1", 0)])
    built = 4 * 0.4 + (2 + 2 * quantities.BED_LIP) ** 2 * 0.1 + 0.09 * 1.1
    assert one["dug"] == pytest.approx(side ** 2 * 1.6)
    assert one["left"] == pytest.approx(built)
    assert one["back"] == pytest.approx(side ** 2 * 1.6 - built)
    both = quantities.earth(plan, r, [foot("A1", 0), foot("B1", 2.5)])
    assert both["dug"] == pytest.approx((2.5 + side) * side * 1.6)  # one long pit
    tie = {"from": [0, 0], "to": [1, 0], "span": 2.5, "b": 300, "D": 400, "levels": {"top": 0.0, "bottom": -0.4}}
    more = quantities.earth(plan, {**r, "ties": [tie]}, [foot("A1", 0), foot("B1", 2.5)])
    assert more["dug"] == pytest.approx(both["dug"])
    assert more["left"] - both["left"] == pytest.approx(2.2 * 0.3 * 0.4)
