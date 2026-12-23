"""Column and footing requests end to end: ranges, combinations, suggestions."""

import itertools
import json

import pytest
from fastapi.testclient import TestClient

from api.main import app
from service.beam_service import InputError
from service.column_footing_service import column_response, column_xlsx, footing_response, footing_xlsx
from service import browser

COLUMN = dict(shape="rect", b=300, D=450, height=3, ends="fixed", cover=40, fck=25, fy=500, pDead=600, pLive=250, mxDead=20, mxLive=10,
              exposure="moderate")
QUAKE = dict(mode="estimate", zone="IV", soil="medium", importance=1.0, storeys=4, storeyHeight=3.2, bays=3, frameSpacing=4, floorWeight=12, beamSpan=4,
             position="inner")
FOOTING = dict(colShape="rect", colB=300, colD=450, colFck=25, colBarDia=16, colBars=8, pDead=600, pLive=250, sbc=200, depth=1.5, fck=25, fy=500,
               cover=50, exposure="moderate")


@pytest.mark.parametrize("respond, request_", [
    (column_response, {**COLUMN, "b": 230, "D": 300}),
    (column_response, {**COLUMN, "b": 230, "height": 7, "ends": "pinned"}),
    (column_response, {**COLUMN, "cover": 25}),
    (column_response, {**COLUMN, "shape": "circ", "D": 300, "pDead": 900}),
    (column_response, {**COLUMN, "ductile": True, "beamStrength": 300, "beamBarDia": 16, "earthquake": {**QUAKE, "zone": "V"}}),
    (footing_response, {**FOOTING, "L": 1500, "B": 1500, "D": 300}),
    (footing_response, {**FOOTING, "L": 1500, "B": 1500}),
    (footing_response, {**FOOTING, "D": 300}),
    (footing_response, {**FOOTING, "depth": 0.4, "pDead": 2000}),
])
def test_every_suggestion_passes_and_says_why(respond, request_):
    out = respond(request_)
    s = out["suggestions"]
    assert out["result"]["verdict"] != "SAFE" and 1 <= len(s["options"]) <= 3
    assert len({o["title"] for o in s["options"]}) == len(s["options"])
    for o in s["options"]:
        assert respond({**request_, **o["changes"]})["result"]["verdict"] == "SAFE"
        assert any(w["text"] for w in o["why"])


def test_hopeless_cases_say_what_to_do_instead():
    assert "Add more columns" in column_response({**COLUMN, "pDead": 15000})["suggestions"]["none"]
    assert "raft" in footing_response({**FOOTING, "pDead": 3000, "sbc": 60})["suggestions"]["none"]


def test_earthquake_makes_the_column_work_harder():
    calm = column_response({**COLUMN, "ductile": True})["result"]
    shaken = column_response({**COLUMN, "ductile": True, "earthquake": QUAKE})["result"]
    assert "not included" in calm["verdictReason"] and "not included" not in shaken["verdictReason"]
    assert shaken["bars"]["area"] > calm["bars"]["area"]
    eq = shaken["earthquake"]
    assert eq["mx"] == pytest.approx(eq["vb"] / 3 * 3.2 / 2)
    assert len(shaken["cases"]) == 1 + 3 * 2
    outer = column_response({**COLUMN, "ductile": True, "earthquake": {**QUAKE, "position": "outer"}})["result"]
    assert outer["earthquake"]["axial"] > 0 and outer["earthquake"]["mx"] == pytest.approx(eq["mx"] / 2)
    assert min(c["pu"] for c in outer["cases"]) < min(c["pu"] for c in shaken["cases"])


def test_footing_chooses_a_size_within_the_soil_limit():
    r = footing_response(FOOTING)["result"]
    assert r["verdict"] == "SAFE" and 0.9 * 200 < r["soil"]["high"] <= 200
    moved = footing_response({**FOOTING, "mxDead": 60})["result"]
    assert moved["L"] * moved["B"] > r["L"] * r["B"] and moved["soil"]["low"] >= 0


@pytest.mark.parametrize("respond, request_, field", [
    (column_response, {**COLUMN, "b": -300}, "b"),
    (column_response, {**COLUMN, "height": 3000}, "height"),
    (column_response, {**COLUMN, "pDead": 0, "pLive": 0}, "pDead"),
    (column_response, {**COLUMN, "earthquake": QUAKE}, "ductile"),
    (column_response, {**COLUMN, "ductile": True, "earthquake": {**QUAKE, "storeys": 50}}, "eqStoreys"),
    (footing_response, {**FOOTING, "sbc": 0}, "sbc"),
    (footing_response, {**FOOTING, "colBars": 5.5}, "colBars"),
    (footing_response, {**FOOTING, "L": 600}, "L"),
])
def test_bad_numbers_are_refused(respond, request_, field):
    with pytest.raises(InputError) as e:
        respond(request_)
    assert field in [x["field"] for x in e.value.errors]


def test_no_input_in_range_breaks_the_engine():
    for shape, D, h, ends, p, m, ductile in itertools.product(("rect", "circ"), (200, 450, 900), (1, 12), ("fixed", "free"), (1, 800, 9000), (0, 300),
                                                              (False, True)):
        out = column_response(dict(COLUMN, shape=shape, D=D, height=h, ends=ends, pDead=p, mxDead=m, myDead=m / 2, ductile=ductile,
                                   **({"earthquake": QUAKE} if ductile else {})))
        json.dumps(out, allow_nan=False)
        assert all(step["why"] for group in out["steps"] for step in group["steps"])
    for p, m, sbc, depth, eq in itertools.product((5, 800, 9000), (0, 400), (50, 200, 800), (0.3, 1.5, 5), (None, dict(axial=300, mx=200, my=100))):
        out = footing_response(dict(FOOTING, pDead=p, mxDead=m, sbc=sbc, depth=depth, **({"earthquake": eq} if eq else {})))
        json.dumps(out, allow_nan=False)
        if out["result"]["verdict"] != "SAFE":
            assert out["suggestions"]["options"] or out["suggestions"]["none"]


def test_api_bridge_and_schedules():
    client = TestClient(app)
    for name, body, call, xlsx in (("column", COLUMN, browser.design_column, column_xlsx), ("footing", FOOTING, browser.design_footing, footing_xlsx)):
        res = client.post(f"/api/{name}/design", json=body)
        assert res.status_code == 200 and res.json()["result"]["verdict"] == "SAFE"
        assert json.loads(call(json.dumps(body)))["data"]["result"]["verdict"] == "SAFE"
        assert xlsx(body)[:2] == b"PK"
        assert client.post(f"/api/{name}/bbs.xlsx", json={name: body}).status_code == 200
