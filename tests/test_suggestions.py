"""Suggestions must really work, be ranked by cost, and carry a reason."""

import pytest

from service import beam_service, slab_service
from service.beam_service import InputError

BEAM = dict(b=230, D=450, cover=30, mainBarDia=16, stirrupDia=8, fck=25, fy=500, span=5, supportType="simply_supported",
            supportWidth=230, exposure="moderate", loads=dict(dead=12, live=8))
SLAB = dict(lx=4, ly=5, D=150, cover=20, barDia=8, distBarDia=8, fck=25, fy=500, floorFinish=1.5, liveLoad=3, longEdges=1,
            shortEdges=1, supportWidth=230, exposure="mild")
QUAKE = dict(mode="estimate", zone="V", soil="medium", importance=1.0, storeys=6, storeyHeight=3, bays=3, frameSpacing=4,
             floorWeight=12)

CASES = [
    (beam_service, {**BEAM, "loads": dict(dead=60, live=40)}),
    (beam_service, {**BEAM, "loads": dict(dead=12, live=8, points=[dict(dead=20, live=10, at=2.5)])}),
    (beam_service, {**BEAM, "cover": 20, "fck": 20}),
    (beam_service, {**BEAM, "supportType": "continuous", "ductile": True, "loads": dict(dead=12, live=8, earthquake=QUAKE)}),
    (beam_service, {**BEAM, "sectionType": "T", "Df": 125, "span": 7, "loads": dict(dead=60, live=40)}),
    (slab_service, {**SLAB, "D": 90}),
    (slab_service, {**SLAB, "lx": 6, "ly": 7, "D": 120, "liveLoad": 10}),
    (slab_service, {**SLAB, "cantilever": True, "lx": 2, "D": 120}),
]


@pytest.mark.parametrize("service, request_", CASES)
def test_every_option_passes_a_full_design(service, request_):
    out = service.design_response(request_)
    s = out["suggestions"]
    assert out["result"]["verdict"] != "SAFE" and s["problems"]
    assert 1 <= len(s["options"]) <= 3
    costs = [o["cost"] for o in s["options"]]
    assert costs == sorted(costs)
    for o in s["options"]:
        assert service.design_response({**request_, **o["changes"]})["result"]["verdict"] == "SAFE"
        assert any(w["text"] for w in o["why"])


def test_safe_design_has_no_suggestions():
    assert beam_service.design_response(BEAM)["suggestions"] is None


def test_hopeless_case_says_so():
    s = beam_service.design_response({**BEAM, "span": 18, "loads": dict(dead=150, live=100)})["suggestions"]
    assert s["options"] == [] and "Shorten the span" in s["none"]


LONG_BALCONY = {**SLAB, "cantilever": True, "lx": 6, "ly": 7, "D": 220, "liveLoad": 10}


def test_long_cantilever_slab_gets_a_new_layout():
    """No thickness works at 6 m, so the layout changes."""
    s = slab_service.design_response(LONG_BALCONY)["suggestions"]
    assert "layout has to change" in s["none"] and len(s["options"]) == 3
    beams, *shorter = s["options"]
    assert "put beams under it" in beams["title"] and beams["changes"] == {} and beams["caution"]
    for o in shorter:
        assert "Shorten the projection" in o["title"] and o["cost"] is None
        assert slab_service.design_response({**LONG_BALCONY, **o["changes"]})["result"]["verdict"] == "SAFE"
        # the largest that passes: a little longer fails
        longer = {**LONG_BALCONY, **o["changes"], "lx": o["changes"]["lx"] + 0.15}
        assert slab_service.design_response(longer)["result"]["verdict"] != "SAFE"


@pytest.mark.parametrize("service, request_", [
    (slab_service, {**SLAB, "lx": 9, "ly": 10, "D": 220, "liveLoad": 10, "longEdges": 0, "shortEdges": 0}),
    (beam_service, {**BEAM, "span": 9, "loads": dict(dead=150, live=100)}),
    (beam_service, {**BEAM, "supportType": "cantilever", "span": 8, "loads": dict(dead=60, live=40)}),
])
def test_layout_changes_pass_when_no_size_does(service, request_):
    s = service.design_response(request_)["suggestions"]
    assert s["options"] and all(o["cost"] is None for o in s["options"])
    for o in s["options"]:
        c = dict(o["changes"])
        changed = {**request_, **c}
        if "live" in c:
            changed["loads"] = {**request_["loads"], "live": c.pop("live")}
        assert any(w["text"] for w in o["why"])
        got = service.design_response({k: v for k, v in changed.items() if k != "live"})
        anchored_on_site = "past the support face" in (o["caution"] or "")
        assert got["result"]["verdict"] == "SAFE" or anchored_on_site and all(
            c["status"] in ("SAFE", "NOT EVALUATED") or k.startswith("developmentLength") for k, c in got["result"]["checks"].items()), o["title"]


def test_cantilever_bars_run_past_the_support():
    s = beam_service.design_response({**BEAM, "supportType": "cantilever", "span": 2.5})["suggestions"]
    assert s["options"][0]["changes"] == {} and "past the support face" in s["options"][0]["title"]


@pytest.mark.parametrize("service, request_, field", [
    (beam_service, {**BEAM, "loads": dict(dead=-5, live=8)}, "dead"),
    (beam_service, {**BEAM, "span": 5000}, "span"),
    (beam_service, {**BEAM, "D": -450}, "D"),
    (beam_service, {**BEAM, "mainBarDia": 17}, "mainBarDia"),
    (slab_service, {**SLAB, "liveLoad": -1}, "liveLoad"),
    (slab_service, {**SLAB, "D": 5}, "D"),
])
def test_out_of_range_is_refused(service, request_, field):
    with pytest.raises(InputError) as e:
        service.design_response(request_)
    assert field in [x["field"] for x in e.value.errors]
