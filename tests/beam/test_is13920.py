"""IS 13920:2016 ductile detailing of beams, checked against hand calcs."""

import math

import pytest

from beam_design import design_beam
from reports.beam_bbs import build_beam_bbs

BASE = dict(b=230, D=450, cover=25, mainBarDia=16, fck=25, fy=500, mu=95, vu=80,
            span=5, supportType="continuous", supportWidth=230, ductile=True)


def run(**kw):
    return design_beam({**BASE, **kw})


def test_off_by_default():
    r = design_beam({k: v for k, v in BASE.items() if k != "ductile"})
    assert "ductile" not in r
    assert not any(k.startswith("ductile") for k in r["checks"])


def test_min_steel_ratio_and_area():
    r = run()
    d = r["providedSection"]["dProvided"]
    rho = 0.24 * math.sqrt(25) / 500  # 0.0024
    assert r["ductile"]["rhoMin"] == pytest.approx(rho)
    assert r["ductile"]["minAreaPerFace"] == pytest.approx(rho * 230 * d)


def test_hoop_spacing_hand_calc():
    r = run()
    d = r["providedSection"]["dProvided"]  # 407 for 2-20 bars
    smallest = min(l["diameter"] for sel in (r["tensionBars"], r["topBars"]) for l in sel["layers"])
    smallest = min(smallest, 16)  # the assumed main bar also counts
    end_limit = min(d / 4, 6 * smallest, 100)
    assert r["checks"]["ductileHoopSpacingEnd"]["required"] == pytest.approx(end_limit)
    assert r["ductile"]["endSpacing"] == math.floor(end_limit / 5) * 5
    # Concrete's shear is not counted (Cl. 6.3.4): Sv = 0.87 fyv Asv d / Vu
    strength = 0.87 * 415 * (2 * math.pi / 4 * 8 ** 2) * d / 80e3
    assert r["ductile"]["midSpacing"] == math.floor(min(strength, d / 2) / 10) * 10 == 180
    assert r["ductile"]["endZoneLength"] == pytest.approx(2 * d)


def test_top_bars_added_for_singly_beam():
    r = run()
    assert not r["isDoubly"]
    top = r["topBars"]
    assert top["fits"] and top["diameter"] >= 12 and sum(l["count"] for l in top["layers"]) >= 2
    assert top["totalArea"] >= r["ductile"]["minAreaPerFace"]


def test_light_beam_bottom_steel_raised_to_seismic_minimum():
    r = run(mu=15)
    prov = r["tensionBars"]["totalArea"]
    assert prov >= r["ductile"]["minAreaPerFace"]
    assert r["tensionBars"]["diameter"] >= 12
    assert r["checks"]["ductileMinSteelBottom"]["status"] == "SAFE"


def test_doubly_top_steel_meets_minimum():
    r = run(mu=180)
    assert r["isDoubly"]
    assert r["compressionBars"]["totalArea"] >= r["ductile"]["minAreaPerFace"]


@pytest.mark.parametrize("kw,key", [
    (dict(b=180, D=400, mu=40), "ductileWidth"),
    (dict(b=230, D=800, mu=200), "ductileWidthDepth"),
    (dict(D=600, span=2.4, mu=60), "ductileDepthSpan"),
])
def test_geometry_failures_make_verdict_unsafe(kw, key):
    r = run(**kw)
    assert r["checks"][key]["status"] == "UNSAFE"
    assert r["verdict"] == "UNSAFE"
    assert "IS 13920" in r["verdictReason"]
    assert {"label": "Ductile Detailing (IS 13920)", "status": "UNSAFE"} in r["verdictBreakdown"]


def test_unevaluated_items_are_flagged_not_passed():
    r = run()
    for key in ("ductileJointFaceSteel", "ductileCapacityShear"):
        assert r["checks"][key]["status"] == "NOT EVALUATED"
        assert r["checks"][key]["note"]


def test_bbs_uses_top_bars_and_ductile_hoop_count():
    r = run()
    bbs = build_beam_bbs(BASE, r)
    rows = {row["description"]: row for row in bbs["rows"]}
    assert "Top bars" in rows and "Top hanger bars" not in rows
    du = r["ductile"]
    clear = 5000 - 230
    n_end = math.floor((du["endZoneLength"] - 50) / du["endSpacing"]) + 1
    n_mid = max(math.ceil((clear - 2 * du["endZoneLength"]) / du["midSpacing"]) - 1, 0)
    assert rows["Stirrups, 2-legged"]["count"] == 2 * n_end + n_mid
