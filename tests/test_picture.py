"""The bent shape for the moving picture of an earthquake must be the one that was calculated."""

import pytest

import building
import building_design
import frame

BASE = dict(xs=[4, 3.5, 4], ys=[4, 4.5], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=150)
CASES = {
    "house": {}, "static": {"zone": "II"}, "set back": {"floors": 5, "off": [[2, 1, 2]]}, "plinth": {"ties": "all"},
    "tall": {"floors": 8, "zone": "V"}, "lift walls": {"floors": 6, "lifts": [[1, 0, "bottom", 0, 6, "concrete"]], "footDepth": 2.8},
}


def run(more):
    b = {**BASE, **more}
    assert not building.validate(b)
    r = building.loads(b)
    return b, r, frame.analyse(b, r)["sway"]


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("d", ["x", "y"])
def test_shape_agrees_with_the_results(name, d):
    b, r, sway = run(CASES[name])
    one = sway["directions"][d]
    p = one["picture"]
    way = 0 if d == "x" else 1
    grid = [sum(b["xs"][:i]) for i in range(len(b["xs"]) + 1)], [sum(b["ys"][:j]) for j in range(len(b["ys"]) + 1)]
    assert 0.6 < p["scale"] < 1.6
    moves = {k: 0.0 for k in range(1, len(one["storeys"]) + 1)}
    for c in r["columns"]:
        x, y = grid[0][c["at"][0]], grid[1][c["at"][1]]
        for own, n, arm in (("x", 0, -y), ("y", 1, x)):
            rows = p["joints"][c["id"]][own]
            assert [k for k, *_ in rows if k] == list(range(1, len(c["storeys"]) + 1))
            for level, move, _ in rows:
                if level:  # every column goes along with its floor
                    assert move == pytest.approx(p["floors"][level - 1][n] + arm * p["floors"][level - 1][2], abs=1e-6)
                if level and own == d:
                    moves[level] = max(moves[level], abs(move) * 1000)
    # The top moves exactly as far as calculated, and the floors below nearly so.
    assert moves[len(moves)] == pytest.approx(one["storeys"][-1]["far"], rel=1e-3)
    for s in one["storeys"]:
        assert moves[s["level"]] == pytest.approx(s["far"], rel=0.35)
    # Along the push, the building goes the way it is pushed.
    assert all(f[way] - (grid[1][-1] / 2 if d == "x" else -grid[0][-1] / 2) * f[2] > 0 for f in p["floors"])


def test_far_is_not_more_than_the_storeys_together():
    _, _, sway = run(CASES["tall"])
    for one in sway["directions"].values():
        run_up = 0.0
        for s in one["storeys"]:
            run_up += s["move"]
            assert 0 < s["far"] <= run_up * 1.0001
        assert all(a["far"] < z["far"] for a, z in zip(one["storeys"], one["storeys"][1:]))


def test_joints_of_a_cantilever_column():
    line = frame.Line({("A", 1): (1000.0, 1e9, 3.0)}, [])
    move, turn = line.joints([0.01])[("A", 1)]
    assert move == pytest.approx(0.01) and turn == pytest.approx(1.5 * 0.01 / 3.0)  # clockwise when it moves forward
