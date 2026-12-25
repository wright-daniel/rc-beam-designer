"""The building as a whole (whole.py), the leaning of a swaying frame, and uneven sinking."""

import pytest

import building
import building_design as D
import frame
import whole

HOUSE = {"xs": [4, 4, 4], "ys": [4, 4], "floors": 3, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "zone": "IV", "soil": "medium",
         "soilKind": "gravel", "sbc": 200, "sbcSource": "report", "ties": "all"}
CLAY = [[20, "clay", None, 60, None, 18, 0.15]]


def loads(**more):
    return D.design({**HOUSE, **more})["loads"]


def one(name, **more):
    return next(x for x in loads(**more)["whole"] if x["name"] == name)


def test_an_even_house_meets_all():
    got = D.design(HOUSE)
    assert {x["state"] for x in got["loads"]["whole"]} == {"ok"}
    assert next(t for t in got["todo"] if t["name"].startswith("Shape and stability"))["done"]


def test_softness_by_hand():
    # 60 over 100 is 0.6; over the average of 100, 90 and 80 it is 0.667.
    assert whole.softness([60, 100, 90, 80])[0] == (pytest.approx(0.6), pytest.approx(60 / 90))
    assert whole.softness([60, 100])[0][1] == float("inf")


def test_a_high_ground_floor_is_weak_and_soft():
    # The same columns over 4.5 m instead of 3 m: 3 / 4.5 = 67% of the strength.
    weak = one("No weak floor", heights=[[1, 4.5]])
    assert weak["state"] == "bad" and "ground floor are 67%" in weak["text"]
    assert one("No soft floor", heights=[[1, 4.5]])["state"] == "bad"
    assert one("No weak floor", heights=[[1, 3.5]])["state"] == "look"  # 86%: met by the 2002 code, not by the 2016 one


def test_corners_and_steps():
    # The corner bay is 4 of 12 m and 4 of 8 m: 33% and 50%, so 33% both ways.
    corner = one("Even plan", off=[[0, 0]])
    assert corner["state"] == "look" and "33%" in corner["text"]
    assert one("Even plan", off=[[1, 0], [2, 0], [0, 0]])["state"] == "ok"  # a whole row away is a rectangle again
    step = one("Even upwards", off=[[0, 0, 2], [0, 1, 2], [1, 0, 2], [1, 1, 2]])
    assert step["state"] == "bad" and "3.00 times" in step["text"]


def test_an_open_yard_is_not_an_inner_corner():
    b = {"xs": [4] * 3, "ys": [4] * 3}
    bays = {(i, j) for i in range(3) for j in range(3)} - {(1, 1)}
    got = whole._corners(b, bays)
    assert got["state"] == "look" and "no inner corners" in got["text"] and "open yard" in got["text"]


def test_leaning_raises_the_sideways_forces(monkeypatch):
    b = building._settle({**HOUSE, "zone": "II", "floors": 6})
    r = building.loads({**HOUSE, "zone": "II", "floors": 6})
    raised = frame._sideways
    seen = []
    monkeypatch.setattr(frame, "_sideways", lambda *a, **k: seen.append(raised(*a, **k)) or seen[-1])
    frame.analyse(b, r)
    sway = seen[0]["sway"]
    q = sway["directions"]["x"]["stability"]
    assert q > frame.SWAY_LIMIT and sway["leans"]["x"] == pytest.approx(1 / (1 - q))
    monkeypatch.setattr(frame, "SWAY_LIMIT", 1.0)
    frame.analyse(b, r)
    key = next(iter(seen[0]["apart"]["beams"]))
    lean = sway["leans"]
    across, down = (seen[1]["apart"]["columns"][d] for d in "xy")
    at = next(iter(across))
    # Each way with 30% of the other: every part is raised by its own direction.
    assert min(lean["x"], lean["y"]) - 1e-9 <= seen[0]["apart"]["columns"]["x"][at]["x"] / across[at]["x"] <= max(lean["x"], lean["y"]) + 1e-9
    assert seen[0]["apart"]["beams"][key]["x"][0] >= seen[1]["apart"]["beams"][key]["x"][0]
    assert down and seen[1]["sway"]["leans"]["x"] == 1.0


def test_a_stiff_house_does_not_lean():
    assert set(loads(floors=2)["frame"]["sway"]["leans"].values()) == {1.0}


def test_sliding_and_falling_by_hand():
    got = loads()
    sway = got["frame"]["sway"]
    push = max(max(sum(sway["directions"][d]["push"]), sum(sway["wind"]["directions"][d]["push"])) for d in "xy")
    text = next(x for x in got["whole"] if x["name"] == "Sliding")["text"]
    assert text.startswith(f"{0.45 * sum(sway['weights']) / push:.1f} times")
    assert next(x for x in got["whole"] if x["name"] == "Falling over")["state"] == "ok"


def test_uneven_sinking_of_every_pair():
    s = loads(layers=CLAY, water=3, foot="single")["settle"]
    assert len(s["pairs"]) == 17  # beams of a 3 by 2 plan: 9 across and 8 down
    first = s["pairs"][0]
    assert (first["a"], first["b"], first["mm"]) == (s["apart"]["a"], s["apart"]["b"], s["apart"]["mm"])
    assert first["limit"] == pytest.approx(0.0015 * 1000 * first["gap"]) and first["part"] == pytest.approx(1000 * first["gap"] / first["mm"], rel=0.1)
    assert all(0 < f["later"] < f["high"] for f in s["feet"])


def test_nothing_uneven_without_layers():
    assert loads()["settle"]["pairs"] == []
