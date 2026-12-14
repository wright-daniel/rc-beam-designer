"""Web API tests: the API must return exactly what the engine computes."""

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402
from beam_design import design_beam  # noqa: E402

client = TestClient(app)

BEAM = dict(b=230, D=450, cover=25, mainBarDia=16, fck=25, fy=500, mu=95,
            vu=80, span=5, supportType="simply_supported", supportWidth=230)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_design_matches_engine():
    r = client.post("/api/beam/design", json=BEAM)
    assert r.status_code == 200
    body = r.json()
    engine = design_beam(dict(BEAM))
    res = body["result"]
    assert res["verdict"] == engine["verdict"]
    assert res["astTotal"] == pytest.approx(engine["astTotal"])
    assert res["tensionBars"]["notation"] == engine["tensionBars"]["notation"]
    assert res["shear"]["spacingAdopted"] == engine["shear"]["spacingAdopted"]
    assert set(res["checks"]) == set(engine["checks"])
    assert body["svg"].startswith("<svg")
    assert isinstance(body["notes"], list)
    assert isinstance(body["recommendations"], list)


def test_optional_inputs_can_be_omitted():
    minimal = {k: BEAM[k] for k in ("b", "D", "cover", "mainBarDia", "fck", "fy", "mu")}
    r = client.post("/api/beam/design", json=minimal)
    assert r.status_code == 200
    checks = r.json()["result"]["checks"]
    assert "deflection" not in checks
    assert "shearSectionAdequacy" not in checks


def test_engine_validation_errors_are_reported_by_field():
    r = client.post("/api/beam/design", json={**BEAM, "fck": 22})
    assert r.status_code == 422
    fields = [e["field"] for e in r.json()["detail"]]
    assert "fck" in fields


def test_schema_errors_are_rejected():
    r = client.post("/api/beam/design", json={**BEAM, "b": -10})
    assert r.status_code == 422


def test_doubly_reinforced_beam():
    r = client.post("/api/beam/design", json={**BEAM, "mu": 180})
    assert r.status_code == 200
    assert r.json()["result"]["isDoubly"] is True
