"""Concrete walls round a lift: the section, its stiffness and strength, and its place in a whole building."""

import math

import pytest

import building
import building_design
import core_wall
import fixes
import frame

BASE = {"xs": [4, 3.5, 4], "ys": [5, 4.5], "floors": 6, "storeyHeight": 3, "use": "home", "walls": "brick", "inner": "beams", "zone": "IV", "soil": "medium", "sbc": 200, "footDepth": 3,
        "fck": 25, "fy": 500, "ties": "auto", "sizes": {}}
CORE = {**BASE, "lifts": [[1, 0, "bottom", 0, 6, "concrete"]]}


def test_section_by_hand():
    s = core_wall.section(1.9, 1.7, 200)  # 2.3 m back wall, sides 1.9 m deep outside
    assert s["area"] == pytest.approx(2.3 * 0.2 + 2 * 1.7 * 0.2)
    assert s["v"] == pytest.approx((0.46 * 0.1 + 0.68 * 1.05) / 1.14)
    # A 2.3 x 1.9 block less the 1.9 x 1.7 well.
    assert s["iu"] == pytest.approx((1.9 * 2.3 ** 3 - 1.7 * 1.9 ** 3) / 12)
    whole, hole = (2.3 * 1.9, 0.95), (1.9 * 1.7, 1.05)
    iv = 2.3 * 1.9 ** 3 / 12 + whole[0] * (0.95 - s["v"]) ** 2 - 1.9 * 1.7 ** 3 / 12 - hole[0] * (1.05 - s["v"]) ** 2
    assert s["iv"] == pytest.approx(iv)
    assert s["centre"] == pytest.approx(0.1 - 3 * 1.8 ** 2 / (2.1 + 6 * 1.8))  # textbook shear centre of a channel


@pytest.mark.parametrize("end", ["top", "bottom", "left", "right"])
def test_walls_stand_round_the_well_with_the_door_open(end):
    well = (1.0, 2.0, 2.9, 3.7)
    p = core_wall.on_plan(well, end, 200)
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])  # noqa: E731
    assert sum(map(area, p["walls"])) == pytest.approx(p["section"]["area"])
    for w in p["walls"]:
        assert min(w[2], well[2]) - max(w[0], well[0]) < 1e-9 or min(w[3], well[3]) - max(w[1], well[1]) < 1e-9
    k = {"left": 0, "top": 1, "right": 2, "bottom": 3}
    door = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}[end]
    assert p["outer"][k[door]] == pytest.approx(well[k[door]])
    # The shear centre lies behind the back wall, away from the door.
    n = k[end] % 2
    assert (p["push"][n] - p["outer"][k[end]]) * (1 if k[end] > 1 else -1) > 0


def test_cantilever_moves_as_in_the_textbook():
    ei, ga = 2e7, 5e6
    c = core_wall.Core("a", [4.0, 3.0, 3.0], ei, ga)
    flex = frame.solve(c.stiff, [[0.0, 0.0, 10.0]])[0]
    assert flex[2] == pytest.approx(10 * 10 ** 3 / (3 * ei) + 10 * 10 / ga)
    got = c.forces(flex)
    assert got["push"] == pytest.approx([0, 0, 10], abs=1e-6)
    assert got["core"]["moment"] == pytest.approx([100, 60, 30], abs=1e-5)
    soft = core_wall.Core("a", [4.0, 3.0, 3.0], ei, ga, 1e6)
    assert frame.solve(soft.stiff, [[0.0, 0.0, 10.0]])[0][2] == pytest.approx(flex[2] + 10 * 10 * 10 / 1e6)


def test_strength_by_hand():
    """Bending along the back wall with 1000 kN and light even steel, neutral axis found by hand in a stress block."""
    s = core_wall.section(1.9, 1.7, 200)
    curve = core_wall._curves(s, "u", False, 30.0, 25, 500)
    # Only steel at the ends: at 1000 kN the squeeze stays inside the 200 mm of one side wall, 1900 long.
    end = 1000.0
    pull = 2 * end * 0.87 * 500 / 1000  # the two far ends
    # The near bars lie 100 mm in; with the axis x they are near zero strain, so leave them out.
    x = (1000 + pull) * 1000 / (0.36 * 25 * 1900)
    m = (0.36 * 25 * 1900 * x * (1150 - 0.42 * x) + pull * 1000 * 1050) / 1e6
    assert core_wall.capacity(curve, 1000, 0.0, end) == pytest.approx(m, rel=0.05)
    assert core_wall.capacity(curve, 1000, 0.004, end) > core_wall.capacity(curve, 1000, 0.0025, end)
    assert core_wall.capacity(curve, 1e6, 0.0025, end) == 0


def test_same_push_reaches_the_ground_and_frames_take_a_quarter():
    r = building_design._building_loads(CORE)
    x, y = (r["frame"]["sway"]["directions"][d] for d in "xy")
    for d in (x, y):
        assert 0.2 < d["walls"] < 1
    rows = r["frame"]["cores"][r["lifts"][0]["id"]]
    assert len(rows) == 6
    assert max(f["vx"] for f in rows[0]) < 1.6 * x["base"]
    # The columns take at least their quarter: storey shear from the moments at both ends.
    least = sum(2 * f[0]["eqX"] / (r["tall"][0]) for f in r["frame"]["columns"].values())
    assert least > 0.25 * x["base"]


def test_brick_stays_as_it_was():
    old, new = ({**BASE, "lifts": [[1, 0, "bottom", 0, 6, *more]]} for more in ((), ("brick",)))
    assert building.loads(old) == building.loads(new)
    assert "lifts" in {e["field"] for e in building.validate({**BASE, "lifts": [[1, 0, "bottom", 0, 6, "glass"]]})}


def test_weight_moves_from_the_beams_to_the_walls():
    brick, hard = building.loads({**BASE, "lifts": [[1, 0, "bottom", 0, 6]]}), building.loads(CORE)
    core = hard["lifts"][0]["core"]
    assert sum(core["own"]) == pytest.approx(25 * core["area"] * core["high"])
    assert core["high"] == pytest.approx(3 + 6 * 3 + 1.2)
    on_beams = lambda r: sum(x["dead"] for m in r["beams"] for x in m["levels"])  # noqa: E731
    assert on_beams(hard) < on_beams(brick)


def test_whole_building_stands_on_a_raft_and_counts_the_walls():
    d = building_design.design(CORE)
    kinds = {p["kind"]: p for p in d["parts"]}
    core = kinds["core"]
    assert d["loads"]["raft"] == "walls" and core["state"] == "ok" and core["use"] <= 1
    assert sum(p["kind"] == "footing" for p in d["parts"]) == 1
    assert any("raft" in x["text"] for x in core["bars"] if x["label"] == "Foot")
    q = next(k for k in d["loads"]["quantities"]["kinds"] if k["kind"] == "core")
    raft = kinds["footing"]["thick"] / 1000
    area = core_wall.section(*d["loads"]["lifts"][0]["well"], core["wallThick"])["area"]
    assert q["concrete"] == pytest.approx(area * (3 - raft + 18 + 1.2))
    assert sum(s["kg"] for s in q["steel"]) > 0.005 * 7850 * q["concrete"] * 0.99  # 0.25% each way at least


def test_no_raft_no_pass():
    plan = {**CORE, "xs": [4], "ys": [6], "lifts": [[0, 0, "top", 0, 6, "concrete"]], "edges": [0, 0, 0, 0]}
    d = building_design.design(plan)
    core = next(p for p in d["parts"] if p["kind"] == "core")
    assert d["loads"]["raft"] == "walls" or core["state"] == "fail"


def test_walls_that_cannot_pass_say_so_and_brick_is_offered():
    b = {**CORE, "zone": "V", "floors": 10, "fck": 20, "ys": [4.5, 4, 4.5], "xs": [4, 4, 4, 4]}
    d = building_design.design(b)
    core = next(p for p in d["parts"] if p["kind"] == "core")
    assert core["state"] == "fail" and core["wallThick"] == core_wall.THICK[-1]
    got = fixes._whole(b, {"design": d}, {}, [core])
    assert any("brick" in title for _, title, _ in got)
    assert math.isfinite(core["use"])
