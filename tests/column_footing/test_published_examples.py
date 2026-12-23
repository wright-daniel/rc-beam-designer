"""Column and footing results against published worked examples.

- NPTEL, IIT Kharagpur, "Concrete Structures", lessons 26 (two-way bending)
  and 29 (footings). Their column strengths are read from SP 16 charts, so
  a few percent of difference is expected.
- IITK-GSDMA EQ06, examples on IS 13920:2016 (confining ties).
- EduRev, slender column example (SP 16 charts).
"""

import math

import pytest

from column_design_rc import _confining, _demand, _section, _slenderness, design_column
from column_section import balanced_load, interaction, moment_at, pure_axial
from footing_pad import design_footing


def layers(depth, edge, per_face, dia):
    a = math.pi / 4 * dia * dia
    inner = [(edge + (depth - 2 * edge) * k / (per_face - 1), 2 * a) for k in range(1, per_face - 1)]
    return [(edge, per_face * a), *inner, (depth - edge, per_face * a)]


def strength(b, D, edge, per_face, dia, pu, fck, fy=415):
    return moment_at(interaction("rect", b, D, layers(D, edge, per_face, dia), fck, fy), pu)


@pytest.mark.parametrize("b, D, edge, dia, pu, mx, my, puz", [
    # Problem 1 prints 226.1 for Mux1, but its own chart value 0.0944 gives 236
    (400, 500, 58, 20, 2000, 0.0944 * 25 * 400 * 500 ** 2 / 1e6, 171.6, 3380.7),
    (450, 500, 56, 16, 1600, 246.4, 215.2, 3254.9),
    (500, 500, 56, 16, 1800, 250.0, 250.0, None),
])
def test_two_way_bending_strengths(b, D, edge, dia, pu, mx, my, puz):
    assert strength(b, D, edge, 4, dia, pu, 25) == pytest.approx(mx, rel=0.05)
    assert strength(D, b, edge, 4, dia, pu, 25) == pytest.approx(my, rel=0.05)
    if puz:
        assert pure_axial(b * D, 12 * math.pi / 4 * dia * dia, 25, 415) == pytest.approx(puz, rel=0.01)


def test_slender_column_example():
    rows = layers(450, 60.5, 3, 25)
    assert balanced_load("rect", 350, 450, rows, 30, 415) == pytest.approx(1038, rel=0.08)
    i = {"shape": "rect", "b": 350, "D": 450, "height": 8, "ends": "pinned", "cover": 40, "fck": 30, "fy": 415}
    s = _slenderness(i)
    s.update(ratioX=7000 / 450, ratioY=6000 / 350, slenderX=True, slenderY=True, slender=True)
    sec = _section(i, {"dia": 25, "count": 8, "area": 8 * math.pi / 4 * 625, "nx": 3, "ny": 3}, 8)
    d = _demand(i, {"name": "", "pu": 1700, "mx0": 30, "my0": 24}, s, sec)
    assert (d["minX"], d["minY"]) == (pytest.approx(52.7, abs=0.1), pytest.approx(47.04, abs=0.1))
    assert (d["addX"]["full"], d["addY"]["full"]) == (pytest.approx(92.55, rel=0.01), pytest.approx(87.43, rel=0.01))
    assert (d["mux"], d["muy"]) == (pytest.approx(118.1, rel=0.05), pytest.approx(106.5, rel=0.05))
    assert d["use"] == pytest.approx(0.937, rel=0.1)


def test_confining_ties_example():
    # 400 x 500, M25, Fe415, 8 mm ties, longest unheld side 168 mm: 56 mm by the area rule
    i = {"shape": "rect", "b": 400, "D": 500, "fck": 25, "fy": 415, "cover": 40}
    got = _confining(i, {"dia": 20, "nx": 3, "ny": 4}, 8, 3, 4, 200000, {"l": 2500})
    assert got["core"] == 134400
    assert got["byArea"] * got["h"] == pytest.approx(56 * 168, rel=0.02)
    assert got["length"] == 500


FOOTING = dict(colShape="rect", colB=400, colD=400, colFck=20, colBarDia=20, colBars=12, pDead=1500, pLive=0, sbc=250, depth=1.0, fck=20, fy=415, cover=50)


def test_square_footing_example():
    r = design_footing({**FOOTING, "L": 2600, "B": 2600, "D": 610})
    assert r["verdict"] == "SAFE"
    assert r["alongL"]["mu"] * 2.6 == pytest.approx(523.8, rel=0.005)
    assert r["alongL"]["astMoment"] * 2.6 == pytest.approx(2825.6, rel=0.05)  # their d is 536, ours 554
    assert r["punching"]["vu"] == pytest.approx(1959.3, rel=0.01)
    assert r["transfer"]["bearing"] == pytest.approx(1440)


def test_long_footing_example():
    r = design_footing({**FOOTING, "colB": 300, "colD": 500, "pDead": 3000, "sbc": 260, "depth": 1.2, "L": 5000, "B": 3000, "D": 1165})
    assert r["alongL"]["mu"] * 3 == pytest.approx(2278, rel=0.005)
    assert r["alongB"]["mu"] * 5 == pytest.approx(1367, rel=0.005)
    assert r["punching"]["tau"] == pytest.approx(0.59, abs=0.01)
    assert r["transfer"]["bearing"] == pytest.approx(1350)
    assert r["transfer"]["have"] / 314.16 + r["transfer"]["extra"] == pytest.approx(36, abs=2)
    assert r["alongB"]["band"] == pytest.approx(2 * (5 / 3) / (5 / 3 + 1))


def test_footing_with_moment_example():
    # Problem 4 (factored 170 kN.m). Its edge pressures, 288.6 and 195.6, include
    # the footing's weight, so the same total is applied here: 242.1 x area.
    r = design_footing({**FOOTING, "colB": 300, "colD": 450, "colBars": 20, "fck": 25, "colFck": 25, "pDead": 1863 / 1.5, "mxDead": 170 / 1.5, "sbc": 250,
                        "L": 2850, "B": 2700, "D": 674})
    assert r["alongL"]["edge"] == pytest.approx(288.6, rel=0.005)
    assert r["alongL"]["mu"] * 2.7 == pytest.approx(527.2, rel=0.03)


def test_simple_column_by_hand():
    """Load alone, one short column: Pu,max = 0.446 fck Ac + fs Asc at a strain of 0.002."""
    curve = interaction("rect", 300, 300, layers(300, 60, 2, 20), 25, 415)
    steel = 4 * math.pi / 4 * 400
    assert curve[-1][0] == pytest.approx((0.446 * 25 * (90000 - steel) + 327.7 * steel) / 1000, rel=0.002)
    # Balanced point in the middle of the range beats pure bending
    assert max(m for _, m in curve) > moment_at(curve, 0)
    r = design_column(dict(shape="rect", b=300, D=300, height=3, ends="fixed", cover=40, fck=25, fy=500, pDead=300, pLive=100))
    assert r["verdict"] == "SAFE" and r["bars"]["pt"] >= 0.8
