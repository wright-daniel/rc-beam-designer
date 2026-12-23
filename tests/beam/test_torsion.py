"""Beams in torsion, IS 456 Cl. 41, against published and hand calculations."""

import math

import pytest

from beam_design import design_beam
from beam_loads import design_beam_from_loads
from reports.beam_bbs import build_beam_bbs
from service.beam_service import design_response
from validation import validate_beam_input

# Published example (IIT Kharagpur Version 2 CE notes, lesson 16, problem 1):
# b 400, D 700, d 650, M20, Fe415, Mu 200, Vu 100, Tu 50.
PUBLISHED = dict(b=400, D=700, cover=27.5, stirrupDia=10, mainBarDia=25, fck=20, fy=415, mu=200, vu=100, tu=50)


def test_published_example():
    r = design_beam(PUBLISHED)
    t = r["torsion"]
    assert r["d"] == 650
    assert t["ve"] == pytest.approx(300)
    assert r["shear"]["tauV"] == pytest.approx(1.154, abs=0.001)
    assert t["mt"] == pytest.approx(80.88, abs=0.01)
    assert t["me1"] == pytest.approx(280.88, abs=0.01)
    assert t["me2"] == 0
    assert r["astTotal"] == pytest.approx(1340, rel=0.005)
    assert t["stirrups"]["spacingStrength"] == pytest.approx(166.8, rel=0.01)
    assert t["stirrups"]["spacingLimit"] == pytest.approx(242, abs=1)
    assert r["shear"]["spacingAdopted"] == 160
    assert r["sideFaceBars"]["area"] >= 0.001 * 400 * 700
    assert r["verdict"] == "SAFE"


def test_twisting_larger_than_bending_needs_opposite_steel():
    r = design_beam(dict(b=400, D=750, cover=40, stirrupDia=10, mainBarDia=25, fck=25, fy=415, mu=200, vu=110, tu=140))
    mt = 140 * (1 + 750 / 400) / 1.7
    assert r["torsion"]["me2"] == pytest.approx(mt - 200)
    bars = r["topBars"]
    a, d = bars["totalArea"], 750 - 40 - 10 - bars["diameter"] / 2
    cap = 0.87 * 415 * a * d * (1 - a * 415 / (400 * d * 25)) / 1e6
    assert r["checks"]["torsionOppositeSteel"]["provided"] == pytest.approx(cap)
    assert cap >= mt - 200


def test_stirrup_formula_by_hand():
    r = design_beam(PUBLISHED)
    s = r["torsion"]["stirrups"]
    dia = r["tensionBars"]["diameter"]
    b1, d1 = 400 - 2 * 37.5 - dia, 700 - 2 * 37.5 - (dia + 12) / 2
    per_mm = (50e6 / (b1 * d1) + 100e3 / (2.5 * d1)) / (0.87 * 415)
    assert s["spacingStrength"] == pytest.approx(2 * math.pi / 4 * 100 / per_mm)


def test_small_twist_still_gets_torsion_spacing_limits():
    r = design_beam({**PUBLISHED, "mu": 150, "vu": 20, "tu": 5})
    assert r["shear"]["tauV"] < r["shear"]["tauC"]
    assert r["shear"]["spacingAdopted"] <= r["torsion"]["stirrups"]["spacingLimit"]


def test_too_much_twist_is_unsafe():
    r = design_beam(dict(b=230, D=450, cover=30, mainBarDia=16, fck=25, fy=500, mu=60, vu=80, tu=60))
    assert r["checks"]["shearSectionAdequacy"]["status"] == "UNSAFE"
    assert r["verdict"] == "UNSAFE"


def test_no_twist_changes_nothing():
    plain = {k: v for k, v in PUBLISHED.items() if k != "tu"}
    assert "torsion" not in design_beam(plain)
    assert design_beam({**plain, "tu": 0})["shear"] == design_beam(plain)["shear"]


def test_validation():
    no_vu = {k: v for k, v in PUBLISHED.items() if k != "vu"}
    assert [e.field for e in validate_beam_input(no_vu).errors] == ["vu"]
    assert not validate_beam_input({**PUBLISHED, "tu": -1}).is_valid


LOADS = dict(b=300, D=600, cover=30, mainBarDia=16, stirrupDia=10, fck=25, fy=500, span=5, supportWidth=400,
             loads=dict(dead=15, live=10, selfWeight=True, torsion=4))


@pytest.mark.parametrize("support,tu", [("simply_supported", 1.5 * 4 * 5 / 2), ("continuous", 15), ("cantilever", 30)])
def test_twist_from_loads(support, tu):
    r = design_beam_from_loads({**LOADS, "supportType": support})
    mt = tu * (1 + 600 / 300) / 1.7
    assert r["loads"]["tu"] == pytest.approx(tu)
    assert r["torsion"]["mt"] == pytest.approx(mt)
    # Near a support the span moment vanishes, so the other face takes all of Mt.
    assert r["torsion"]["me2"] == pytest.approx(mt)
    assert r["checks"]["torsionOppositeSteel"]["provided"] >= mt


@pytest.mark.parametrize("ductile", [False, True])
def test_opposite_bars_reach_the_schedule(ductile):
    inp = {**LOADS, "supportType": "simply_supported", **({"ductile": True} if ductile else {})}
    r = design_beam_from_loads(inp)
    sel = r.get("compressionBars") or r["topBars"]
    row = next(x for x in build_beam_bbs({**inp, "mu": 1}, r)["rows"] if x["description"].startswith("Top"))
    assert (row["count"], row["dia"]) == (sel["layers"][0]["count"], sel["diameter"])
    assert "orsion" in row["note"] or "ompression" in row["note"]


def test_steps_explained_and_agree():
    out = design_response({**LOADS, "supportType": "continuous"})
    steps = {s["key"]: s for sec in out["steps"] for s in sec["steps"] if s["key"]}
    assert steps["ve"]["value"] == pytest.approx(out["result"]["torsion"]["ve"])
    assert steps["me1"]["value"] == pytest.approx(out["result"]["torsion"]["me1"])
    assert all(s["why"] for sec in out["steps"] for s in sec["steps"])
    assert all(sec["intro"] for sec in out["steps"])


def test_bottom_bars_relied_on_at_the_support_are_really_there():
    """The support section's compression bars are the span bars run through."""
    for D, live in ((450, 25), (450, 35), (400, 25)):
        r = design_beam_from_loads(dict(b=400, D=D, cover=30, mainBarDia=16, stirrupDia=10, fck=25, fy=500, span=6,
                                        supportType="continuous", supportWidth=400,
                                        loads=dict(dead=15, live=live, selfWeight=True, torsion=6)))
        relied_on = r["supportSection"]["bottomBars"] or {}
        assert r["tensionBars"]["totalArea"] >= relied_on.get("totalArea", 0) - 1e-6


def test_compression_check_names_the_bars_used():
    r = design_beam_from_loads(dict(b=230, D=450, cover=30, mainBarDia=16, stirrupDia=8, fck=25, fy=500, span=5,
                                    supportWidth=230, supportType="simply_supported",
                                    loads=dict(dead=12, live=8, selfWeight=True, torsion=3)))
    check = r["checks"]["providedCompressionSteel"]
    assert r["compressionBars"]["notation"] in check["name"]
    assert check["provided"] == r["compressionBars"]["totalArea"]
