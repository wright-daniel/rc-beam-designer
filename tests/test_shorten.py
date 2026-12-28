"""Columns that get shorter under the weight (frame._shorten), by hand, by equilibrium and against OpenSees."""

import json
import pathlib

import pytest

import building
import building_design
import frame

BASE = dict(xs=[4, 4, 4], ys=[4, 4], off=[], floors=4, storeyHeight=3, use="home", walls="brick", zone="III", soil="medium", sbc=200)
OPENSEES = json.loads((pathlib.Path(__file__).parent / "data" / "opensees.json").read_text())["buildings"]


def columns_alone(floors, load, late=0.0, live=0.0):
    """One column on its own. late: what comes when the frame stands."""
    at = (0, 0)
    storeys = [{"dead": load * (floors - k), "live": live * (floors - k)} for k in range(floors)]
    gravity = {at: [{"dead": 0.0, "live": 0.0} for _ in range(floors)]}
    return frame._shorten({"use": "home"}, {at: {"storeys": storeys}}, {at: floors}, [3.0] * floors, {at: (0.3, 0.3)}, 25e6, [], gravity), at


def test_one_column_by_hand():
    """E A / h = 25e6 x 0.09 / 3 = 750 000 kN/m. Floor k feels the floors from k up, over k storeys: 100 kN x (5 - k) x k / 750 000."""
    got, at = columns_alone(4, 100.0, live=10.0)
    for k in range(1, 5):
        assert got["dead"][(at, k)] == pytest.approx(100 * (5 - k) * k / 750000)
    # People come last, on all floors at once: the top sinks by all storeys, 10 x (4 + 3 + 2 + 1).
    assert got["live"][(at, 4)] == pytest.approx(100 / 750000)


def test_an_end_that_sinks_by_hand():
    """A beam held firmly: 6 E I d / L² at both ends, hogging where it stays and sagging where it sinks."""
    turns, rows = frame.floor_line([1e12, 1e12], [{"L": 5.0, "ei": 40000.0, "from": 0, "to": 1}], [(("sink", [0.0, 0.001]), 0.0, [])])[0]
    assert rows[0] == (pytest.approx(9.6, rel=1e-6), pytest.approx(-9.6, rel=1e-6)) and max(map(abs, turns)) < 1e-9


def test_all_supports_sinking_alike_does_nothing():
    _, rows = frame.floor_line([2e4] * 3, [{"L": 5.0, "ei": 4e4, "from": k, "to": k + 1} for k in (0, 1)], [(("sink", [0.002] * 3), 0.0, [])])[0]
    assert all(abs(v) < 1e-9 for row in rows for v in row)


def test_the_weight_only_moves_between_columns():
    r = building.loads(BASE)
    f = frame.analyse(BASE, r)
    for what in ("dead", "live"):
        moved = {name: rows[0]["moved"][what] for name, rows in f["columns"].items()}
        assert sum(moved.values()) == pytest.approx(0, abs=1e-6)
    # An inner column carries more, so it shortens more and hands load to its neighbours.
    assert f["columns"]["B2"][0]["moved"]["dead"] < 0 < f["columns"]["A1"][0]["moved"]["dead"]
    assert 0 < f["shorten"]["apart"] < f["shorten"]["most"] < 5


def test_never_designed_for_less(monkeypatch):
    r = building.loads(BASE)
    with_it = frame.analyse(BASE, r)
    real = frame._shorten
    monkeypatch.setattr(frame, "_shorten", lambda *a: {k: dict.fromkeys(v, 0.0) for k, v in real(*a).items()})
    without = frame.analyse(BASE, r)
    for name, one in without["beams"].items():
        assert all(with_it["beams"][name][k] >= v - 1e-9 for k, v in one.items() if k != "me")
    for name, rows in without["columns"].items():
        for a, z in zip(rows, with_it["columns"][name]):
            assert all(z[k] >= a[k] - 1e-9 for k in ("dead", "live", "xDead", "xLive", "yDead", "yLive"))
    assert any(with_it["beams"][name]["sagging"] > one["sagging"] for name, one in without["beams"].items())


def test_a_column_left_out():
    b = {**BASE, "goneColumns": [[1, 1, 1]]}
    assert not building.validate(b)
    assert frame.analyse(b, building.loads(b))["shorten"]["most"] > 0


def test_a_slanted_beam_between_unlike_columns(monkeypatch):
    """Its ends sink with the columns, which adds 6 E I d / L² where it stays up."""
    from tests.test_slants import BASE as PLAN, CUT

    b = {**PLAN, "slants": CUT}
    r = building.loads(b)
    name = next(m["id"] for m in r["beams"] if m.get("slant"))
    with_it = frame.analyse(b, r, apart=True)["apart"]["beams"][name]
    real = frame._shorten
    monkeypatch.setattr(frame, "_shorten", lambda *a: {k: dict.fromkeys(v, 0.0) for k, v in real(*a).items()})
    without = frame.analyse(b, r, apart=True)["apart"]["beams"][name]
    assert all(with_it[k]["steady"]["hogging"][0] > one["steady"]["hogging"][0] for k, one in without.items())


@pytest.mark.parametrize("name", OPENSEES)
def test_floor_by_floor_in_opensees(name):
    """OpenSees built the same buildings one floor after the other."""
    held, free = OPENSEES[name]["steadyFloorByFloor"], OPENSEES[name]["steadyLeaning"]
    for what in ("hogging", "sagging"):
        assert 0.97 < held[what]["middle"] < 1.03
        assert held[what]["largestApp"] == pytest.approx(held[what]["largestOpenSees"], rel=0.05)
        # The roof of a wing one room wide is held more by its column than IS 456 Cl. 22.4.2 has it; the bars there hold it (test_proof.py).
        assert held[what + "Design"]["least"] > (0.85 if name.startswith("U shape") else 0.93)  # what the parts are designed for
        assert free[what + "Design"]["least"] > (0.83 if name.startswith("U shape") else 0.85)  # floors that may also lean, which the app leaves out


def test_it_is_said_in_the_results():
    r = building_design.design(BASE)["loads"]
    row = next(x for x in r["whole"] if x["name"] == "Columns that get shorter")
    assert row["state"] == "ok" and "mm shorter" in row["text"]
