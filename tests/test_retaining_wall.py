"""Retaining wall: a published worked example, hand calculations and random walls."""

import math
import random

import pytest

from retaining_wall import _cases, _kae, design_wall, validate

BASE = {"height": 3.0, "depth": 1.0, "gamma": 18, "phi": 30, "mu": 0.5, "sbc": 200, "fck": 25, "fy": 500, "cover": 50}
# 4 m wall, M20/Fe415, worked by hand at engineeringhulk.com
EXAMPLE = {**BASE, "height": 4.0, "depth": 0.4, "fck": 20, "fy": 415, "stem": 350, "base": 400, "B": 2700, "toe": 900, "key": 0}


@pytest.fixture
def example(monkeypatch):
    monkeypatch.setattr("retaining_wall.TOP", 350)  # the example has a wall of even thickness
    return design_wall(EXAMPLE)


def test_worked_example_stability(example):
    r = example["rows"][0]
    assert example["ka"] == pytest.approx(1 / 3)
    assert r["P"] == pytest.approx(58.07, abs=0.05) and r["Mo"] == pytest.approx(85.19, abs=0.1)
    assert r["W"] == pytest.approx(166.40, abs=0.05) and r["Ms"] == pytest.approx(280.27, abs=0.3)
    assert r["over"] == pytest.approx(3.29, abs=0.01) and r["slide"] == pytest.approx(1.43, abs=0.01)
    s = r["soil"][0]
    assert s["e"] == pytest.approx(0.178, abs=0.002)
    assert s["qToe"] == pytest.approx(86.0, abs=0.5) and s["qHeel"] == pytest.approx(37.2, abs=0.5)
    assert example["checks"]["sliding"]["status"] == "UNSAFE"  # as the example finds: it needs a key


def test_worked_example_strength(example):
    assert example["stemBars"]["mu"] == pytest.approx(95.9, abs=0.3)
    # Heel by hand: load 82 down, soil 37.2 rising to 63.4 up, over 1.45 m
    assert example["heelBars"]["mu"] == pytest.approx(1.5 * 1.45**2 * ((82 - 37.2) / 2 - (63.4 - 37.2) / 6), rel=0.01)
    assert example["toeBars"]["mu"] == pytest.approx(1.5 * 0.9**2 * ((69.7 - 10) / 2 + (86 - 69.7) / 3), rel=0.01)


def test_worked_example_key(monkeypatch):
    monkeypatch.setattr("retaining_wall.TOP", 350)
    r = design_wall({**EXAMPLE, "key": 400})["rows"][0]
    assert r["passive"] == pytest.approx(12.96, abs=0.01)
    assert (0.5 * 166.4 + r["passive"]) / r["P"] == pytest.approx(1.66, abs=0.01)


def test_water_and_load_behind_by_hand():
    r = design_wall({**BASE, "surcharge": 10, "water": 2.0, "stem": 300, "base": 300, "B": 3500, "toe": 800, "key": 0})["rows"][0]
    # 0 to 2 m dry (18), 2 to 4 m under water (18 + 2 - 10 = 10), water 10
    earth = 0.5 * 36 * 2 / 3 + (36 + 36 + 20) / 2 * 2 / 3
    assert r["P"] == pytest.approx(earth + 0.5 * 10 * 4 + 10 / 3 * 4)
    assert r["uplift"] == pytest.approx(0.5 * 20 * 3.5)


def test_earthquake_pressure():
    # Mononobe-Okabe, smooth upright wall, phi 30, kh 0.2, kv 0
    a = math.atan(0.2)
    p = math.radians(30)
    k = math.cos(p - a) ** 2 / (math.cos(a) ** 2 * (1 + math.sqrt(math.sin(p) * math.sin(p - a) / math.cos(a))) ** 2)
    assert _kae(30, 0.2, 0) == pytest.approx(k) and k == pytest.approx(0.473, abs=0.003)
    assert _kae(30, 0, 0) == pytest.approx(1 / 3)
    assert len(_cases({**BASE, "zone": "V"})) == 3
    assert design_wall({**BASE, "zone": "V"})["cost"] > design_wall(BASE)["cost"]


def test_failing_sizes_are_unsafe():
    r = design_wall({**BASE, "height": 5, "stem": 200, "base": 300, "B": 1500, "toe": 300, "key": 0})
    bad = {k for k, c in r["checks"].items() if c["status"] == "UNSAFE"}
    assert r["verdict"] == "UNSAFE" and {"overturning", "sliding", "bendingStem"} <= bad


def test_validation():
    assert {e["field"] for e in validate({**BASE, "water": 9, "base": 1200, "zone": "I", "fck": 27})} == {"water", "base", "zone", "fck"}
    assert validate({**BASE, "height": -3})[0]["field"] == "height"
    assert not validate(BASE)


def test_random_walls_chosen_by_the_app_pass():
    rnd = random.Random(7)
    fails = []
    for _ in range(40):
        i = {**BASE, "height": rnd.choice([1.5, 2, 3, 4, 5, 6]), "depth": rnd.choice([0.8, 1, 1.5]), "phi": rnd.choice([26, 30, 34]), "sbc": rnd.choice([150, 200, 300]),
             "mu": rnd.choice([0.4, 0.5]), "surcharge": rnd.choice([0, 5, 10]), "zone": rnd.choice([None, None, "III"])}
        r = design_wall(i)
        assert r["B"] == r["toe"] + r["stem"] + r["heel"] and r["base"] <= i["depth"] * 1000
        if r["verdict"] != "SAFE":
            fails.append((i["height"], i["depth"], i["phi"], i["sbc"], i["zone"]))
    assert all(h >= 4 for h, *_ in fails), fails


# ---------------------------------------------------------------- the page and the server

def _failing_wall():
    return {**BASE, "stem": 200, "base": 300, "B": 1500, "toe": 300, "key": 0}


def test_suggestions_pass_and_say_why():
    from service.wall_service import run_wall, wall_response

    r = wall_response(_failing_wall())
    options = r["suggestions"]["options"]
    assert r["result"]["verdict"] == "UNSAFE" and options
    for o in options:
        assert run_wall({**_failing_wall(), **o["changes"]})[1]["verdict"] == "SAFE"
        assert o["title"] and any(w["text"] for w in o["why"])


def test_draining_is_suggested_when_water_is_the_trouble():
    from service.wall_service import wall_response

    dry = wall_response({**BASE, "height": 4, "sbc": 150})["result"]
    sizes = {k: dry[k] for k in ("stem", "base", "B", "toe", "key")}
    r = wall_response({**BASE, "height": 4, "sbc": 150, **sizes, "water": 3})
    assert r["result"]["verdict"] == "UNSAFE"
    assert any(o["changes"].get("water") == 0 for o in r["suggestions"]["options"])


def test_cheaper_wall_is_offered():
    from service.wall_service import wall_response

    e = wall_response({**BASE, "stem": 500, "base": 600, "B": 4000, "toe": 800})["economy"]
    assert e["options"] and e["options"][0]["cost"] < e["cost"]


def test_server_and_browser_give_the_same(tmp_path):
    import json

    from fastapi.testclient import TestClient

    from api.main import app
    from service import browser

    client = TestClient(app)
    a = client.post("/api/wall/design", json=BASE)
    b = json.loads(browser.design_wall(json.dumps(BASE)))
    assert a.status_code == 200 and (b.get("data") or b)["result"]["B"] == a.json()["result"]["B"]
    assert a.json()["svg"].startswith("<svg") and len(a.json()["steps"]) >= 5
    bad = client.post("/api/wall/design", json={**BASE, "height": 40})
    assert bad.status_code == 422
    x = client.post("/api/wall/bbs.xlsx", json={"wall": {**BASE, "length": 12}, "meta": {"member": "W3"}})
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_schedule_agrees_with_the_steel_used_for_the_cost():
    from reports.wall_report import build_wall_bbs

    for extra in ({}, {"height": 5}, {"zone": "IV"}):
        i = {**BASE, **extra, "length": 50}
        r = design_wall(i)
        assert build_wall_bbs(i, r)["totalWeight"] / 50 == pytest.approx(r["steel"], rel=0.12)


def test_ground_resists_less_in_an_earthquake():
    rest, up, down = _cases({**BASE, "zone": "V"})
    assert rest["kp"] == pytest.approx(3.0) and max(up["kp"], down["kp"]) < 3.0 and min(up["k"], down["k"]) > 1 / 3
