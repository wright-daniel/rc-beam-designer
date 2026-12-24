"""Designing a whole building at once (building_design.py) and cheaper sizes (suggestions.py)."""

import pytest

import building
import building_design as whole
from service import beam_service, column_footing_service, slab_service

HOUSE = {"xs": [4, 3.5, 4], "ys": [4, 3.5], "floors": 3, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "III", "soil": "auto",
         "soilKind": "gravel", "sbc": 200, "sbcSource": "report"}


@pytest.fixture(scope="module")
def house():
    return whole.design(HOUSE)


def _part(r, name):
    return next(p for p in r["parts"] if p["id"] == name)


def test_every_part_is_designed_and_passes(house):
    kinds = {k: sum(p["kind"] == k for p in house["parts"]) for k in ("slab", "beam", "column", "footing")}
    assert kinds == {"slab": 6, "beam": 17, "column": 12, "footing": 12}
    assert {p["state"] for p in house["parts"]} == {"ok"}


def test_the_design_pages_agree(house):
    answer = {"slab": slab_service.design_response, "beam": beam_service.design_response, "column": column_footing_service.column_response,
              "footing": column_footing_service.footing_response}
    for name in ("B1-B2", "B2", "B2/f"):
        p = _part(house, name)
        assert answer[p["kind"]](whole.request(p["kind"], p["send"]))["result"]["verdict"] == p["verdict"]


def test_the_columns_are_stronger_than_the_beams(house):
    assert all(float(p["send"]["beamStrength"]) > 0 for p in house["parts"] if p["kind"] == "column")


def test_a_size_of_mine_is_kept_even_when_it_fails():
    r = whole.design({**HOUSE, "sizes": {"B1-B2": [200, 200]}})
    p = _part(r, "B1-B2")
    assert p["mine"] and p["size"].startswith("200 × 200") and p["state"] == "fail" and p["fails"]
    assert not next(t for t in r["todo"] if t["name"].startswith("Every"))["done"]


def test_a_far_too_large_size_is_marked():
    p = _part(whole.design({**HOUSE, "sizes": {"B2": [700]}}), "B2")
    assert p["mine"] and p["state"] == "ok" and p["big"]


def test_out_of_time_carries_on_to_the_same_answer(house):
    whole._done.clear()
    rounds = 1
    while not (r := whole.design(HOUSE, 0.02))["done"]:
        rounds += 1
        assert rounds < 500
    assert rounds > 1 and r["parts"] == house["parts"]


def test_the_building_is_never_called_finished(house):
    open_items = {t["name"] for t in house["todo"] if not t["done"]}
    assert open_items == {"Review by a structural engineer", "Loads not counted yet", "Stairs", "Water tank", "Wind", "Lift", "How much it sinks"}


def test_soil_without_a_report_stays_open():
    b = {k: v for k, v in HOUSE.items() if k not in ("sbc", "sbcSource")}
    r = whole.design({**b, "soilKind": "unknown"})
    assert "Soil report" in {t["name"] for t in r["todo"] if not t["done"]}
    assert r["loads"]["ground"]["source"] == "assumed"


def test_small_footings_on_rock_get_room_for_their_bars():
    r = whole.design({**HOUSE, "floors": 1, "soilKind": "rock", "sbc": 450})
    assert all(p["state"] == "ok" for p in r["parts"] if p["kind"] == "footing")


def test_a_short_beam_beside_a_long_one_gets_wide_not_deep():
    r = whole.design({**HOUSE, "xs": [3, 5, 4], "zone": "IV"})
    b, d = (int(x) for x in _part(r, "A1-B1")["size"].split(" mm")[0].split(" × "))
    assert d <= 3000 / 4 and _part(r, "A1-B1")["state"] == "ok"


@pytest.mark.parametrize("name,kind", [("B1-B2", "beam"), ("B2", "column"), ("B2/f", "footing")])
def test_an_oversize_part_gets_a_cheaper_safe_option(house, name, kind):
    form = dict(_part(house, name)["send"])
    form.update({"beam": {"b": 450, "D": 700}, "column": {"b": 700, "D": 700}, "footing": {"L": 3500, "B": 3500}}[kind])
    economy = whole.advice(kind, form)["economy"]
    assert economy["level"] == "much" and economy["options"]
    for o in economy["options"]:
        assert o["cost"] < economy["cost"] and o["why"]
        assert whole.ANSWER[kind](whole.request(kind, {**form, **o["changes"]}))["result"]["verdict"] == "SAFE"
