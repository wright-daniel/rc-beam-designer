"""The app beside printed examples (tools/proof.py) and OpenSees (tools/compare_opensees.py)."""

import importlib.util
import json
import pathlib

import pytest

import building
import building_design
import frame

ROOT = pathlib.Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("proof", ROOT / "tools" / "proof.py")
proof = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proof)
OPENSEES = json.loads((ROOT / "tests" / "data" / "opensees.json").read_text())["buildings"]


@pytest.mark.parametrize("row", proof.rows(), ids=lambda r: r["what"])
def test_a_printed_answer(row):
    assert row["ours"] == pytest.approx(row["theirs"], rel=row["limit"] / 100)


@pytest.mark.parametrize("row", proof.soil(), ids=lambda r: r["site"][:12] + r["what"])
def test_beside_real_soil_reports(row):
    """Not more than the soil engineer allowed, and not so little that it is of no use."""
    assert 0.5 * row["theirs"] < row["ours"] <= row["theirs"]


def test_the_page_shows_the_results_of_today():
    assert (ROOT / "web" / "src" / "proof.json").read_text(encoding="utf-8") == proof.text(), "run tools/proof.py"
    assert (ROOT / "PROOF.md").read_text(encoding="utf-8") == proof.page(), "run tools/proof.py"


@pytest.mark.parametrize("name", OPENSEES)
def test_the_earthquake_in_opensees(name):
    """What OpenSees found, kept in the file, against what the app works out now."""
    one = OPENSEES[name]
    sway = frame.analyse(one["input"], building.loads(one["input"]))["sway"]
    for mode, (_, theirs), off in zip(sway["directions"]["x"]["modes"], one["periods"], (0.015, 0.015, 0.02)):  # the third is a twist, softer in tall buildings
        assert mode["period"] == pytest.approx(theirs, rel=off)
    for d in "xy":
        assert sway["directions"][d]["base"] == pytest.approx(one["shear"][d][1], rel=0.005)
        assert sway["directions"][d]["drift"] == pytest.approx(one["drift"][d][1], rel=0.015)


@pytest.mark.parametrize("name", OPENSEES)
def test_the_bars_hold_what_opensees_finds(name):
    """The bending in the file against the strength of the beams as they are designed now."""
    now = {p["id"]: p["holds"] for p in building_design.design(OPENSEES[name]["input"])["parts"] if p["kind"] == "beam"}
    for how in ("steadyFloorByFloor", "steadyLeaning"):
        bars = OPENSEES[name][how]["bars"]
        assert bars["short"] == 0
        assert all(m <= 1.01 * now[one][what] for one, both in bars["bending"].items() for what, m in zip(("hogging", "sagging"), both))


@pytest.mark.parametrize("name", OPENSEES)
def test_the_forces_in_opensees(name):
    one = OPENSEES[name]
    for part in ("beamsQuake", "columnsQuake", "axialQuake"):
        assert one[part]["least"] > 0.97 and one[part]["most"] < 1.06
    for what in ("hogging", "sagging"):
        got = one["steadyNoShortening"][what]
        assert got["largestApp"] == pytest.approx(got["largestOpenSees"], rel=0.06)
        wings = name.startswith(("U shape", "L shape in the mildest"))  # floors that lean, and short wings held by one column
        assert got["low"] <= (0.2 if wings else 0.1) * got["count"]


def test_every_building_is_inside_the_limits():
    assert len(OPENSEES) >= 12 and all(r["fits"] for r in proof.frames()["rows"])
