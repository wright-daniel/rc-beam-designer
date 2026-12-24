"""The building's own ways of shaking, against textbook answers and against balance."""

import math
import random

import pytest

import building
import frame
import shaking
from tests.test_frame import run


def test_two_equal_floors_on_equal_springs():
    """Textbook: k/m (3 -+ sqrt 5) / 2, with 94.7% and 5.3% of the weight."""
    k, w = 50000.0, 1000.0
    full = [[0.0] * 6 for _ in range(6)]
    for way, size in ((0, k), (1, 4 * k), (2, 100 * k)):
        full[way][way], full[way][3 + way], full[3 + way][way], full[3 + way][3 + way] = 2 * size, -size, -size, size
    found = shaking.modes(full, [w, w], [[0, 0], [0, 0]], [w, w])
    along = [one for one in found if one["share"][0] > 1e-6]
    for one, part, share in zip(along, ((3 - 5 ** 0.5) / 2, (3 + 5 ** 0.5) / 2), (0.9472, 0.0528)):
        assert one["period"] == pytest.approx(2 * math.pi * math.sqrt(w / 9.81 / k / part))
        assert one["share"][0] == pytest.approx(share, abs=1e-4)
    assert along[0]["shape"][3] / along[0]["shape"][0] == pytest.approx((1 + 5 ** 0.5) / 2)


def test_eigen_of_any_symmetric_matrix():
    dice = random.Random(1)
    n = 24
    a = [[0.0] * n for _ in range(n)]
    for p in range(n):
        for q in range(p + 1):
            a[p][q] = a[q][p] = dice.uniform(-5, 5) * 10 ** dice.uniform(0, 3)
    values, vectors = shaking.eigen(a)
    assert sum(values) == pytest.approx(sum(a[k][k] for k in range(n)))
    for value, v in zip(values, vectors):
        assert sum(x * x for x in v) == pytest.approx(1)
        assert [sum(x * y for x, y in zip(row, v)) for row in a] == pytest.approx([value * x for x in v], abs=1e-4)


def test_putting_ways_of_shaking_together():
    assert shaking.alike(1, 1) == pytest.approx(1)
    assert shaking.alike(0.9, 1) == pytest.approx(0.473, abs=0.001)
    assert shaking.alike(0.9, 1) == pytest.approx(shaking.alike(1, 0.9))
    assert shaking.together([[3.0], [4.0]], [1.0, 0.05]) == pytest.approx([5.0], rel=0.01)  # far apart: root of the squares
    assert shaking.together([[3.0], [4.0]], [1.0, 1.0]) == pytest.approx([7.0])
    assert shaking.together([[3.0], [-4.0]], [1.0, 1.0]) == pytest.approx([1.0])


def test_the_spectrum():
    assert [shaking.spectrum(t, 0.55, 1.36) for t in (0, 0.05, 0.3, 1.0, 5.0)] == pytest.approx([1, 1.75, 2.5, 1.36, 0.34])


def test_when_it_is_needed():
    assert not shaking.needed("II", 12, True)
    assert shaking.needed("II", 15, True) and shaking.needed("II", 6, False) and shaking.needed("III", 6, True)
    assert not run(zone="II", floors=2)[2]["sway"]["exact"]
    assert run(zone="II", floors=2, off=[[0, 0]])[2]["sway"]["exact"]
    assert run()[2]["sway"]["exact"]


@pytest.mark.parametrize("more", [{}, {"off": [[0, 0], [2, 1, 1]], "floors": 5}, {"floors": 9, "zone": "V"}])
def test_enough_weight_and_never_below_the_static_push(more, monkeypatch):
    new = run(**more)[2]["sway"]
    monkeypatch.setattr(shaking, "needed", lambda *a: False)
    old = run(**more)[2]["sway"]
    for d in ("x", "y"):
        one = new["directions"][d]
        assert 0.9 <= sum(m["share"] for m in one["modes"]) <= 1 + 1e-9
        assert one["base"] >= old["directions"][d]["base"] * (1 - 1e-9)
        assert one["raised"] >= 1
        shears = [s["shear"] for s in one["storeys"]]
        assert shears == sorted(shears, reverse=True)


def test_each_way_of_shaking_is_in_balance(monkeypatch):
    """The weight of the floors times how fast they shake is what the frames push back with, sideways and turning."""
    seen = []
    keep = shaking.modes
    monkeypatch.setattr(shaking, "modes", lambda *a: seen.append((a, keep(*a))) or seen[-1][1])
    run(off=[[0, 0]], floors=4)
    (full, weight, centre, round_it), found = seen[0]
    for one in found:
        back = [sum(k * m for k, m in zip(row, one["shape"])) for row in full]
        for f, (w, (cx, cy), turn) in enumerate(zip(weight, centre, round_it)):
            u, v, t = one["own"][3 * f:3 * f + 3]
            fx, fy = w * u / one["soft"], w * v / one["soft"]
            want = [fx, fy, turn * t / one["soft"] - fx * cy + fy * cx]
            assert back[3 * f:3 * f + 3] == pytest.approx(want, abs=1e-6 * max(map(abs, back)))


def test_the_flexible_side_of_a_twisting_building_moves_more():
    stiff = {k: [700] for k in ("A1", "A2", "A3")}
    b, r, f = run(xs=[4, 4], ys=[4, 4], sizes=stiff)
    same = run(xs=[4, 4], ys=[4, 4])[2]
    assert f["sway"]["exact"]
    assert any(0.05 < m["turns"] < 0.95 for m in f["sway"]["directions"]["y"]["modes"])  # it sways and twists at once
    assert f["columns"]["C2"][0]["eqY"] / f["sway"]["directions"]["y"]["base"] > 0.5 * same["columns"]["C2"][0]["eqY"] / same["sway"]["directions"]["y"]["base"]


def test_concrete_lift_walls_are_shaken_too():
    b = dict(xs=[4, 4, 4], ys=[4, 4], off=[], floors=5, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=200, lifts=[[1, 0, "bottom", "left", 6, "concrete"]])
    assert not building.validate(b)
    f = frame.analyse(b, building.loads(b))
    assert f["sway"]["exact"] and f["cores"]
    assert all(0 <= f["sway"]["directions"][d]["walls"] <= 1 for d in "xy")
