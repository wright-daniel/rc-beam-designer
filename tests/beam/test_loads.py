"""Design from loads (IS 456 Cl. 22.5, Tables 12/13, Table 18) and the
IS 13920 multi-section checks it enables, against hand calcs."""

import pytest

from beam_loads import design_beam_from_loads, design_forces, self_weight
from reports.beam_bbs import build_beam_bbs
from reports.beam_calc_steps import build_beam_calc_steps

BASE = dict(b=300, D=500, cover=25, mainBarDia=16, fck=25, fy=500, span=6, supportWidth=300)


def run(**kw):
    return design_beam_from_loads({**BASE, **kw})


def test_self_weight_rectangular_and_flanged():
    assert self_weight(BASE) == pytest.approx(25 * 0.3 * 0.5)
    assert self_weight({**BASE, "sectionType": "T", "Df": 120}) == pytest.approx(25 * 0.3 * 0.38)


def test_simply_supported_forces():
    f = design_forces({**BASE, "supportType": "simply_supported", "loads": {"dead": 15, "live": 10}})
    w = 1.5 * (15 + 3.75 + 10)
    assert f["wu"] == pytest.approx(w)
    assert f["muSagging"] == pytest.approx(w * 36 / 8)
    assert f["vu"] == pytest.approx(w * 3)
    assert f["muHogging"] == 0


def test_self_weight_can_be_switched_off():
    f = design_forces({**BASE, "loads": {"dead": 15, "live": 10, "selfWeight": False}})
    assert f["wu"] == pytest.approx(1.5 * 25)


@pytest.mark.parametrize("pos,mid,sup,shear", [
    ("end", (1 / 12, 1 / 10), (1 / 10, 1 / 9), (0.6, 0.6)),
    ("interior", (1 / 16, 1 / 12), (1 / 12, 1 / 9), (0.55, 0.6)),
])
def test_continuous_coefficients(pos, mid, sup, shear):
    f = design_forces({**BASE, "supportType": "continuous",
                       "loads": {"dead": 15, "live": 10, "spanPosition": pos}})
    wd, wl = 1.5 * 18.75, 1.5 * 10
    assert f["muSagging"] == pytest.approx((mid[0] * wd + mid[1] * wl) * 36)
    assert f["muHogging"] == pytest.approx((sup[0] * wd + sup[1] * wl) * 36)
    assert f["vu"] == pytest.approx((shear[0] * wd + shear[1] * wl) * 6)


def test_cantilever_forces_and_design():
    r = run(span=2, supportType="cantilever", loads={"dead": 15, "live": 10})
    w = 1.5 * 28.75
    assert r["loads"]["muHogging"] == pytest.approx(w * 4 / 2)
    assert r["loads"]["vu"] == pytest.approx(w * 2)
    assert r["designSection"].startswith("support")
    assert "supportSection" not in r
    bbs = build_beam_bbs({**BASE, "span": 2, "supportType": "cantilever"}, r)
    assert bbs["rows"][0]["description"].startswith("Top main bars")


def test_simply_supported_designs_one_section():
    r = run(supportType="simply_supported", loads={"dead": 15, "live": 10})
    assert r["astTotal"] > 0 and "supportSection" not in r
    assert r["shear"]["vu"] == pytest.approx(r["loads"]["vu"])


def test_continuous_designs_support_section():
    r = run(supportType="continuous", loads={"dead": 15, "live": 10, "spanPosition": "end"})
    sup = r["supportSection"]
    assert sup["mu"] == pytest.approx(r["loads"]["muHogging"])
    assert sup["providedSection"]["muR"] >= sup["mu"]
    assert r["providedSection"]["muR"] >= r["loads"]["muSagging"]
    assert any(b["label"] == "Support section (hogging)" for b in r["verdictBreakdown"])


def test_flanged_support_section_is_rectangular():
    r = run(supportType="continuous", sectionType="T", Df=120, loads={"dead": 15, "live": 10})
    assert r["flange"]["bf"] > 300
    # Support muLim must be the rectangular (web) value.
    d = r["supportSection"]["d"]
    xu_max = 0.46 * d
    assert r["supportSection"]["muLim"] == pytest.approx(0.36 * 25 * 300 * xu_max * (d - 0.42 * xu_max) / 1e6)


def test_ductile_joint_face_rules_met():
    r = run(supportType="continuous", ductile=True, loads={"dead": 25, "live": 15, "spanPosition": "end"})
    top_face = r["supportSection"]["topBars"]["totalArea"]
    bottom = r["tensionBars"]["totalArea"]
    top_cont = (r.get("compressionBars") or r.get("topBars"))["totalArea"]
    assert bottom >= top_face / 2
    assert min(bottom, top_cont) >= top_face / 4
    assert r["checks"]["ductileJointFaceSteel"]["status"] == "SAFE"


def test_ductile_capacity_shear_hand_calc():
    r = run(supportType="continuous", ductile=True, loads={"dead": 15, "live": 10, "spanPosition": "end"})
    cap = r["loads"]["capacityShear"]
    lc = 6 - 0.3
    ms = r["providedSection"]["muR"]
    mh = r["supportSection"]["providedSection"]["muR"]
    expected = 1.2 * (18.75 + 10) * lc / 2 + 1.4 * (ms + mh) / lc
    assert cap["vu"] == pytest.approx(expected)
    assert r["loads"]["designShear"] == pytest.approx(max(expected, r["loads"]["vu"]))
    assert r["shear"]["vu"] == pytest.approx(r["loads"]["designShear"])
    assert r["checks"]["ductileCapacityShear"]["status"] == "SAFE"


def test_ductile_simply_supported_leaves_multi_section_checks_not_evaluated():
    r = run(supportType="simply_supported", ductile=True, loads={"dead": 15, "live": 10})
    assert r["checks"]["ductileCapacityShear"]["status"] == "NOT EVALUATED"
    assert "continuous" in r["checks"]["ductileJointFaceSteel"]["note"]


def test_bbs_support_bars():
    inp = {**BASE, "supportType": "continuous", "loads": {"dead": 15, "live": 10, "spanPosition": "interior"}}
    r = design_beam_from_loads(inp)
    bbs = build_beam_bbs(inp, r)
    row = next(x for x in bbs["rows"] if x["description"].startswith("Top bars at support"))
    clear = 6000 - 300
    assert row["cuttingLength"] == pytest.approx(300 + 2 * 0.3 * clear)
    assert row["count"] == r["supportSection"]["topBars"]["layers"][0]["count"] * 2


def test_calc_steps_include_loads_and_support():
    inp = {**BASE, "supportType": "continuous", "ductile": True, "loads": {"dead": 15, "live": 10}}
    r = design_beam_from_loads(inp)
    sections = build_beam_calc_steps({**inp, "mu": r["loads"]["muSagging"]}, r)
    titles = [s["title"] for s in sections]
    assert titles[0] == "Loads and design forces"
    assert "Support section (hogging moment)" in titles
    keys = {st.get("key") for s in sections for st in s["steps"]}
    assert {"wu", "muSagging", "muHogging", "vu", "capacityShear", "supportMuR"} <= keys


def test_small_moment_gets_minimum_steel():
    from beam_design import design_beam
    r = design_beam({**BASE, "mu": 10})
    ast_min = 0.85 * 300 * r["d"] / 500
    assert r["astTotal"] < ast_min
    assert r["tensionBars"]["totalArea"] >= ast_min
    assert r["checks"]["minimumSteel"]["status"] == "SAFE"
    assert r["checks"]["minimumSteel"]["provided"] == r["tensionBars"]["totalArea"]


def test_support_top_bar_anchorage():
    from database import get_development_length
    r = run(supportType="continuous", loads={"dead": 15, "live": 10})
    c = r["supportSection"]["checks"]["developmentLengthTension"]
    dia = r["supportSection"]["topBars"]["diameter"]
    assert c["required"] == pytest.approx(get_development_length(25, 500, dia))
    assert c["provided"] == pytest.approx(0.3 * (6000 - 300))
    assert c["status"] == "SAFE"


def test_typical_beams_now_come_out_safe():
    for sup in ("simply_supported", "continuous"):
        r = run(supportType=sup, loads={"dead": 15, "live": 10})
        assert r["verdict"] == "SAFE", r["verdictReason"]
