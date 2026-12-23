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


def test_design_includes_steps_and_bbs():
    body = client.post("/api/beam/design", json=BEAM).json()
    assert body["steps"] and body["steps"][0]["title"]
    assert body["bbs"]["rows"]


def test_pdf_endpoint():
    r = client.post("/api/beam/report.pdf", json={"beam": BEAM, "meta": {"project": "Test", "member": "B 1/2"}})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert 'filename="B-1-2-calculation.pdf"' in r.headers["content-disposition"]


def test_bbs_endpoint():
    r = client.post("/api/beam/bbs.xlsx", json={"beam": BEAM})
    assert r.status_code == 200
    assert r.content[:2] == b"PK"  # xlsx is a zip


def test_bbs_endpoint_needs_span():
    beam = {k: v for k, v in BEAM.items() if k != "span"}
    r = client.post("/api/beam/bbs.xlsx", json={"beam": beam})
    assert r.status_code == 422
    assert r.json()["detail"][0]["field"] == "span"


def test_ductile_flag_passes_through():
    body = client.post("/api/beam/design", json={**BEAM, "ductile": True}).json()
    assert body["result"]["ductile"]["code"] == "IS 13920:2016"
    assert any(s["title"].startswith("Ductile detailing") for s in body["steps"])
    pdf = client.post("/api/beam/report.pdf", json={"beam": {**BEAM, "ductile": True}})
    assert pdf.status_code == 200


def test_t_beam_design_pdf_and_drawing():
    tbeam = dict(BEAM, b=300, D=600, mainBarDia=20, mu=250, span=6, sectionType="T", Df=120)
    r = client.post("/api/beam/design", json=tbeam)
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["flange"]["bf"] == pytest.approx(2020)
    assert "<polygon" in body["svg"]
    pdf = client.post("/api/beam/report.pdf", json={"beam": tbeam, "meta": {}})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_t_beam_missing_flange_thickness_is_422():
    r = client.post("/api/beam/design", json=dict(BEAM, sectionType="T"))
    assert r.status_code == 422
    assert any(e["field"] == "Df" for e in r.json()["detail"])


def test_design_from_loads():
    beam = {k: v for k, v in BEAM.items() if k not in ("mu", "vu")}
    beam.update(supportType="continuous", loads={"dead": 15, "live": 10, "spanPosition": "end"})
    r = client.post("/api/beam/design", json=beam)
    assert r.status_code == 200
    body = r.json()
    assert body["input"]["mu"] == pytest.approx(body["result"]["loads"]["muSagging"])
    assert body["result"]["supportSection"]["mu"] > 0
    assert client.post("/api/beam/report.pdf", json={"beam": beam, "meta": {}}).status_code == 200
    assert client.post("/api/beam/bbs.xlsx", json={"beam": beam, "meta": {}}).status_code == 200


def test_loads_need_span_and_forces_need_mu():
    beam = {k: v for k, v in BEAM.items() if k not in ("mu", "vu", "span")}
    r = client.post("/api/beam/design", json={**beam, "loads": {"dead": 10, "live": 5}})
    assert r.status_code == 422 and any(e["field"] == "span" for e in r.json()["detail"])
    r = client.post("/api/beam/design", json={k: v for k, v in BEAM.items() if k != "mu"})
    assert r.status_code == 422 and any(e["field"] == "mu" for e in r.json()["detail"])


def test_slab_design_and_schedule():
    slab = {"lx": 4, "ly": 5, "D": 150, "cover": 20, "barDia": 10, "distBarDia": 8, "fck": 25, "fy": 500, "floorFinish": 1.5,
            "liveLoad": 3, "longEdges": 1}
    r = client.post("/api/slab/design", json=slab)
    assert r.status_code == 200 and r.json()["result"]["kind"] == "two-way"
    x = client.post("/api/slab/bbs.xlsx", json={"slab": slab})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert client.post("/api/slab/design", json={**slab, "ly": 2}).status_code == 422


def test_earthquake_estimate_through_the_api():
    beam = dict(b=300, D=500, cover=30, mainBarDia=16, fck=25, fy=500, span=5, supportType="continuous", ductile=True,
                loads=dict(dead=12, live=8, earthquake=dict(zone="IV", storeys=3, storeyHeight=3, bays=3, frameSpacing=4,
                                                            floorWeight=12)))
    r = client.post("/api/beam/design", json=beam)
    assert r.status_code == 200 and r.json()["result"]["loads"]["earthquake"]["vb"] > 0
