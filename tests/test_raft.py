"""The raft against sums done by hand, and how the building uses it."""

import json
import math
from pathlib import Path

import pytest

import building_design
import foundations
import raft

PLAN = json.loads((Path(__file__).parent / "data" / "wings_plan.json").read_text())


def _even(nx=4, ny=3, s=4.0, dead=700, live=200, shake=0.0, **more):
    cols = []
    for i in range(nx):
        for j in range(ny):
            f = (0.5 if i in (0, nx - 1) else 1) * (0.5 if j in (0, ny - 1) else 1)
            cols.append({"id": f"{i}{j}", "at": [i, j], "colB": 350, "colD": 350, "colBarDia": 16, "colBars": 8, "colFck": 25, "pDead": dead * f, "pLive": live * f,
                         "xDead": 0, "xLive": 0, "yDead": 0, "yLive": 0, "eqAxial": 150 * shake, "eqX": 60 * shake, "eqY": 60 * shake})
    return {"rooms": [[i, j] for i in range(nx - 1) for j in range(ny - 1)], "xs": [s * n for n in range(nx)], "ys": [s * n for n in range(ny)], "columns": cols,
            "fck": 25, "fy": 500, "cover": 50, "sbc": 100, "depth": 1.5, "water": None, "limits": [None] * 4, **more}


def _placed(i):
    return [{**c, "place": (i["xs"][c["at"][0]], i["ys"][c["at"][1]])} for c in i["columns"]]


def test_even_pressure_by_hand():
    r = raft.design(_even())
    assert r["verdict"] == "SAFE"
    long, wide = 12 + 2 * r["reach"], 8 + 2 * r["reach"]
    assert r["area"] == pytest.approx(long * wide)
    # 6 times a full column: 6 x 900 kN. Raft at 25 and earth at 18 kN/m3 above it.
    own = 25 * r["D"] / 1000 + 18 * (1.5 - r["D"] / 1000)
    assert r["soil"]["high"] == pytest.approx(5400 / (long * wide) + own)
    assert r["soil"]["low"] == pytest.approx(r["soil"]["high"])


def test_uneven_loads_press_in_a_plane():
    i = _even(2, 2, 6.0)
    for c in i["columns"]:
        c.update(pDead=500 if c["at"][0] else 300, pLive=0)
    cols = _placed(i)
    shape = raft.outline(i, 1.0)
    s = raft._section(shape)
    soil, _ = raft._cases(cols, (s["x"], s["y"]))
    got = raft._press(cols, soil, shape, s)
    # 1600 kN, 0.75 m off the middle of an 8 x 8 m slab: q = P/A (1 +- 6e/L)
    assert got["high"] == pytest.approx(1600 / 64 * (1 + 6 * 0.75 / 8))
    assert got["low"] == pytest.approx(1600 / 64 * (1 - 6 * 0.75 / 8))


def test_strip_bending_by_hand():
    i = _even()
    cols = _placed(i)
    g = raft._ground(i, cols, 0.6)
    middle = next(x for x in g["strips"] if x["way"] == 0 and cols[x["cols"][0]]["at"][1] == 1)
    # A strip 4 m wide and 13.2 m long. Half and full columns: 675 and 1350 kN with load factors.
    q = 8100 / (13.2 * 9.2) * 4
    up, total = q * 13.2, 4050
    assert total > up  # so the pressure is raised to the load
    q = total / 13.2
    at = lambda x: q * x * x / 2 - 675 * max(x - 0.6, 0) - 1350 * max(x - 4.6, 0)  # noqa: E731
    sections = raft._forces(middle, cols, g["strength"], g["section"])
    lowest = max(-at(k / 100) for k in range(60, 700)) / 4
    assert max(x["top"] for x in sections) == pytest.approx(lowest, rel=0.01)
    # The balance closes at the far end.
    assert sections[-1]["shear"] == pytest.approx(q * middle["step"] / 4, rel=0.02)


def test_bending_is_never_below_the_coefficient():
    i = _even()
    cols = _placed(i)
    g = raft._ground(i, cols, 0.6)
    for strip in g["strips"]:
        strip["sections"] = raft._forces(strip, cols, g["strength"], g["section"])
    n = raft._needs(g, cols, 0)
    assert n["least"] == pytest.approx(8100 / (13.2 * 9.2) * 16 / 10)
    assert min(n["top"], n["bottom"]) >= n["least"]


def test_punching_all_round_by_hand():
    c = {"colB": 400, "colD": 400}
    zones = raft._zone(c, [5000, 5000, 5000, 5000], 500)
    whole = next(z for z in zones if z["sides"] == 4)
    assert whole["length"] == 4 * 900 and whole["area"] == 900 * 900
    assert whole["gx"] == whole["gy"] == 0
    # J of the four faces: d a3 / 6 + a d3 / 6 + d a3 / 2 (ACI form, as in footing_pad.py)
    assert whole["jx"] == pytest.approx(500 * 900 ** 3 / 6 + 900 * 500 ** 3 / 6 + 500 * 900 ** 3 / 2)
    corner = next(z for z in raft._zone(c, [500, 5000, 500, 5000], 500) if z["sides"] == 2 and z["length"] == 2 * (500 + 450))
    assert corner["area"] == 950 ** 2


def test_an_edge_column_has_no_side_past_the_slab():
    zones = raft._zone({"colB": 400, "colD": 400}, [300, 5000, 5000, 5000], 500)
    assert all(z["sides"] < 4 for z in zones)


def test_outline_follows_an_l_shape_and_stops_at_the_line():
    i = {"rooms": [[0, 0], [1, 0], [0, 1]], "xs": [0, 4, 8], "ys": [0, 4, 8], "limits": [-0.2, None, None, None]}
    shape = raft.outline(i, 1.0)
    # 8.2+1 x 6, and below it 4.2+1 x 4
    assert raft._section(shape)["area"] == pytest.approx(9.2 * 6 + 5.2 * 4)
    assert raft.around(shape) == pytest.approx(2 * (9.2 + 10))
    assert min(r[0] for r in shape) == -0.2


def test_water_can_lift_a_light_building():
    r = raft.design(_even(dead=20, live=10, sbc=200, depth=3.0, water=0.0))
    assert r["checks"]["water"]["required"] == pytest.approx(1.2 * 9.81 * 3 * r["area"])
    assert "water" not in raft.design(_even())["checks"]


def test_weak_soil_is_reported():
    r = raft.design(_even(sbc=50))
    assert r["verdict"] == "UNSAFE" and r["checks"]["soilPressure"]["status"] == "UNSAFE"


def test_columns_far_apart_need_a_thicker_raft():
    near, far = raft.design(_even(s=3.5)), raft.design(_even(s=6.0, dead=1200))
    assert near["verdict"] == far["verdict"] == "SAFE"
    assert far["D"] > near["D"]
    assert far["stiff"][0] == 6.0 <= far["stiff"][1]


def test_earthquake_makes_it_no_cheaper():
    assert raft.design(_even(shake=1.0))["cost"] >= raft.design(_even())["cost"]


def test_one_line_of_columns_is_no_raft():
    i = _even()
    i["columns"] = [c for c in i["columns"] if c["at"][1] == 0]
    assert raft.design(i) is None


def test_the_building_takes_a_raft_when_asked():
    d = building_design.design({**PLAN, "sbc": 150, "foot": "raft"})
    feet = [p for p in d["parts"] if p["kind"] == "footing"]
    assert len(feet) == 1 and d["loads"]["raft"] == "asked"
    one = feet[0]
    assert set(one["columns"]) == {c["id"] for c in d["loads"]["columns"]}
    assert one["state"] == "ok" and not d["loads"]["clashes"]
    assert not [t for t in d["loads"]["ties"] if t["kind"] in ("tie", "strap") and not t["hand"]]
    # Its concrete and pit are counted.
    kinds = {k["kind"]: k for k in d["loads"]["quantities"]["kinds"]}
    assert kinds["footing"]["concrete"] == pytest.approx(one["area"] * one["thick"] / 1000)
    assert kinds["bed"]["concrete"] > one["area"] * foundations.BED
    assert d["loads"]["quantities"]["earth"]["dug"] > one["area"] * 1.5
    # The columns' loads all reach it.
    assert one["send"]["pDead"] == pytest.approx(sum(building_design._footing_form(d["loads"], c)["pDead"] for c in d["loads"]["columns"]))


def test_the_app_chooses_a_raft_only_when_the_others_fail():
    good = building_design.design({**PLAN, "sbc": 225, "foot": "auto"})
    assert good["loads"]["raft"] is None
    weak = building_design.design({"xs": [4, 4, 4], "ys": [4, 4], "floors": 6, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "II", "soil": "medium", "sbc": 120, "footDepth": 2, "foot": "auto"})
    assert weak["loads"]["raft"] == "needed"
    assert all(p["state"] == "ok" for p in weak["parts"] if p["kind"] == "footing")
    assert any(t["name"] == "Raft foundation" and not t["done"] for t in weak["todo"])
    assert math.isfinite(weak["loads"]["cost"])
