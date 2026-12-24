"""impact.py: what an earthquake asks of each part, against the design and against hand calculations."""

import copy
import math

import pytest

import building_design
import earthquake as quake
import impact
from column_design_rc import design_column
from service import building_service

BASE = {"xs": [4, 3.5, 4], "ys": [4, 4.5], "floors": 4, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "IV", "soil": "medium", "sbc": 200}
CORE = {**BASE, "zone": "V", "lifts": [[1, 0, "bottom", 0, 6, "concrete"]]}


def run(**change):
    b = {**BASE, **change}
    d = building_design.design(b)
    return d, impact.impact(b, d)


def of(got, kind):
    return [x for x in got["parts"] if x["kind"] == kind]


@pytest.mark.parametrize("change", [{}, {"zone": "II", "floors": 2}, {"zone": "V", "xs": [5, 3], "ys": [3, 5, 4], "floors": 6}, {**CORE}, {"use": "office", "floors": 7, "zone": "III", "sbc": 300}])
def test_a_part_that_passes_never_shows_more_than_its_strength(change):
    """The design and this check use the same forces in two ways, so they must agree on every storey."""
    _, got = run(**change)
    assert {x["kind"] for x in got["parts"]} >= {"beam", "column"}
    for x in got["parts"]:
        if x["state"] == "ok":
            assert max(x["steady"], x["quake"]) <= 1.005, (x["id"], x["governs"])
        assert x["overall"] >= max(x["steady"], x["quake"]) - 1e-9


def test_beams_by_hand():
    d, got = run()
    r = d["loads"]
    x = of(got, "beam")[0]
    p = next(p for p in d["parts"] if p["id"] == x["id"] and p["kind"] == "beam")
    top = next(a for a in x["actions"] if "top bars" in a["name"])
    assert top["quake"]["use"] == pytest.approx(top["quake"]["need"] / p["holds"]["hogging"])
    # The design's moment is the larger of the two, wind included.
    assert max(top["steady"]["need"], top["quake"]["need"]) <= r["frame"]["beams"][x["id"]]["hogging"] + 1
    assert top["quake"]["need"] > top["steady"]["need"] and 0 < top["quake"]["from"] <= top["quake"]["need"]
    shear = next(a for a in x["actions"] if a["unit"] == "kN")
    assert shear["steady"]["can"] > shear["quake"]["can"]  # IS 13920 leaves the concrete out


def test_a_column_storey_by_hand():
    d, got = run()
    x = next(x for x in of(got, "column") if x["storey"] == 1)
    p = next(p for p in d["parts"] if p["id"] == x["id"] and p["kind"] == "column")
    form = building_design._column_forms(BASE, d["loads"], next(c for c in d["loads"]["columns"] if c["id"] == x["id"]))[0]
    asked = building_design.request("column", {**form, "beamStrength": "", "fixed": {k: p["holds"][k] for k in ("dia", "nx", "ny")}})
    whole = design_column(asked)
    bend = x["actions"][0]
    assert bend["quake"]["use"] == pytest.approx(max(c["use"] for c in whole["cases"] if c["quake"]), rel=0.03)
    assert bend["steady"]["use"] == pytest.approx(next(c["use"] for c in whole["cases"] if not c["quake"]), rel=0.03)


def test_both_directions_and_more_shaking():
    long_, weak = run(xs=[4, 4, 4, 4], ys=[4])[1], run(zone="II")[1]
    assert {x["way"] for x in long_["parts"]} == {"x", "y"}
    strong = run(zone="V")[1]
    adds = lambda got: sum(max(x["adds"], 0) for x in of(got, "column"))  # noqa: E731
    assert adds(strong) > adds(weak)


def test_overall_use_is_not_called_earthquake_use():
    """A part that is full because of its own loads stays apart from one that the earthquake fills."""
    _, got = run(zone="II", floors=1, use="office")
    heavy = [x for x in got["parts"] if x["steady"] > x["quake"]]
    assert heavy
    for x in heavy:
        assert x["overall"] > x["quake"]
    assert "The building's own loads ask for more" in " ".join(x["why"] for x in got["parts"]) or "Another action uses more" in " ".join(x["why"] for x in heavy)


def test_columns_carry_the_push_of_the_storey():
    d, got = run()
    sway = d["loads"]["frame"]["sway"]["directions"]
    for way in "xy":
        for k in range(4):
            total = sum(x["carries"][way][k] for x in of(got, "column"))
            assert total >= 0.75 * sum(sway[way]["push"][k:])


def test_lift_walls_are_split_as_well():
    d, got = run(**CORE)
    x = of(got, "core")[0]
    p = next(p for p in d["parts"] if p["kind"] == "core")
    assert x["quake"] > x["steady"] and x["quake"] <= p["use"] + 1e-6
    assert set(x["ways"]) == {"x", "y"}


def test_what_is_not_split_says_why():
    _, got = run(**CORE)
    kinds = {x["kind"] for x in got["left"]}
    assert "slab" in kinds and "footing" in kinds  # the walls stand on a raft
    assert all(x["why"] for x in got["left"])


def test_a_pushed_building_that_twists_bends_columns_both_ways():
    eq = {"mx": 100.0, "my": 80.0, "mxWith": 45.0, "myWith": 10.0}
    assert quake.at_once(eq, "x", 0.3) == {"x": 100.0, "y": 10.0}
    assert quake.at_once(eq, "y", 0.3) == {"x": 45.0, "y": 80.0}
    assert quake.at_once({"mx": 100.0, "my": 80.0}, "x", 0.3) == {"x": 100.0, "y": pytest.approx(24)}
    d, _ = run()
    corner = d["loads"]["frame"]["columns"]["A1"][0]
    assert corner["eqYWith"] > 0.3 * corner["eqY"]


def test_one_set_of_ties_for_the_whole_column():
    """The bars and ties shown pass on every storey, not each on a storey of its own."""
    b = {**BASE, "xs": [4, 3, 5], "ys": [4], "floors": 7, "zone": "V", "sbc": 300}
    d = building_design.design(b)
    r = d["loads"]
    for c in r["columns"]:
        p = next(p for p in d["parts"] if p["kind"] == "column" and p["id"] == c["id"])
        if p["state"] != "ok":
            continue
        bars = {k: p["holds"][k] for k in ("dia", "nx", "ny", "tie")}
        for form in building_design._column_forms(b, r, c, every=True):
            got = design_column(building_design.request("column", {**form, "beamStrength": p["send"]["beamStrength"], "fixed": bars}))
            assert got["use"] <= 1.005
            assert got["ties"]["dia"] == p["holds"]["tie"]
            area = math.pi / 4 * got["ties"]["dia"] ** 2
            assert got["ties"]["spacing"] >= p["detail"]["usual"] and area > 0


def test_the_service_answers_in_turns_and_leaves_the_design_alone():
    d = building_design.design(dict(BASE))
    before = copy.deepcopy(d)
    got = building_service.impact_response({**BASE, "seconds": 5})
    assert got["done"] and got["parts"][0]["quake"] >= got["parts"][-1]["quake"]
    after = building_design.design(dict(BASE))
    assert before["parts"] == after["parts"]
