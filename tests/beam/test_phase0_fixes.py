"""Phase 0 beam fixes: one test group per fix, each checked against an
independent hand calculation rather than against the engine's own output."""

import math

import pytest

from beam_design import design_beam


def _beam(**kw):
    base = dict(b=300, D=500, cover=25, mainBarDia=20, fck=25, fy=415, mu=120)
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
# Fix 1: stirrup steel strength capped at 415 N/mm^2 (IS 456 Cl. 40.4)
# ---------------------------------------------------------------------------

def _hand_spacing(r, fyv):
    s = r["shear"]
    b, d = 300, r["d"]
    sv_min = s["asv"] * 0.87 * fyv / (0.4 * b)
    vus = (s["tauV"] - s["tauC"]) * b * d
    sv_calc = 0.87 * fyv * s["asv"] * d / vus
    return min(sv_calc, sv_min, s["maxSpacingClause"])


def test_fe500_stirrups_designed_with_415():
    r = design_beam(_beam(fy=500, vu=250))
    assert r["shear"]["fyv"] == 415
    assert r["shear"]["spacingRequired"] == pytest.approx(_hand_spacing(r, 415))
    # and NOT with 500, which would be ~20% wider (unsafe)
    assert r["shear"]["spacingRequired"] < _hand_spacing(r, 500)


def test_mild_steel_stirrups_use_their_own_grade():
    r = design_beam(_beam(fy=500, vu=250, stirrupFy=250))
    assert r["shear"]["fyv"] == 250
    assert r["shear"]["spacingRequired"] == pytest.approx(_hand_spacing(r, 250))


def test_fe415_unchanged():
    r = design_beam(_beam(fy=415, vu=250))
    assert r["shear"]["fyv"] == 415


# ---------------------------------------------------------------------------
# Fix 2: effective depth measured from the stirrup (IS 456 Cl. 26.4.1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("stirrup", [None, 8, 10])
def test_effective_depth_includes_stirrup(stirrup):
    kw = {} if stirrup is None else {"stirrupDia": stirrup}
    r = design_beam(_beam(**kw))
    assert r["d"] == pytest.approx(500 - 25 - (stirrup or 8) - 20 / 2)


# ---------------------------------------------------------------------------
# Fix 3: neutral axis computed from the steel actually provided
# ---------------------------------------------------------------------------

def test_neutral_axis_from_provided_steel():
    r = design_beam(_beam(mu=150))
    ps = r["providedSection"]
    xu_hand = 0.87 * 415 * ps["astProvided"] / (0.36 * 25 * 300)
    na = r["checks"]["neutralAxis"]
    assert na["provided"] == pytest.approx(xu_hand)
    assert na["required"] == pytest.approx(0.48 * ps["dProvided"])
    assert na["provided"] != na["required"]  # no longer a placeholder


def test_over_reinforced_bars_are_avoided_when_possible():
    # 230x600, Mu=200: the 2-32 option is over-reinforced. The economic
    # ranking picks 4-20 directly; either way the section must stay
    # under-reinforced.
    r = design_beam(dict(b=230, D=600, cover=25, mainBarDia=20, fck=25, fy=415, mu=200))
    assert r["tensionBars"]["notation"] != "2-32Ø"
    assert r["checks"]["neutralAxis"]["status"] == "SAFE"


def test_over_reinforced_bars_balanced_with_top_steel():
    # 200 mm wide: only 2 bars fit, and 2-32 overshoots the balanced steel.
    # Top bars are provided as compression steel to balance the extra force.
    r = design_beam(dict(b=200, D=500, cover=25, mainBarDia=20, fck=25, fy=415, mu=140))
    assert not r["isDoubly"]
    comp = r["compressionBars"]
    assert comp["fits"] and comp["totalArea"] >= r["ascForBalance"]
    ps = r["providedSection"]
    assert ps["xu"] <= ps["xuMax"] * (1 + 1e-9)
    assert r["checks"]["neutralAxis"]["status"] == "SAFE"
    assert r["checks"]["momentCapacity"]["status"] == "SAFE"


# ---------------------------------------------------------------------------
# Fix 4: moment capacity re-verified at the actual effective depth
# ---------------------------------------------------------------------------

def test_moment_capacity_singly_matches_hand_calc():
    r = design_beam(_beam(mu=150))
    ps = r["providedSection"]
    d, ast = ps["dProvided"], ps["astProvided"]
    mur = 0.87 * 415 * ast * d * (1 - ast * 415 / (300 * d * 25)) / 1e6  # IS 456 G-1.1(b)
    assert r["checks"]["momentCapacity"]["provided"] == pytest.approx(mur, rel=1e-6)
    assert r["checks"]["momentCapacity"]["status"] == "SAFE"


def test_bar_diameter_assumption_is_caught():
    # Design assumes 20 mm bars (d = 557) but larger bars are chosen, so d
    # drops. The design is repeated at the actual depth and must then pass.
    r = design_beam(dict(b=230, D=600, cover=25, mainBarDia=20, fck=25, fy=415, mu=260))
    assert r["isDoubly"]
    assert r["providedSection"]["dProvided"] < 600 - 25 - 8 - 10
    assert r["checks"]["momentCapacity"]["provided"] >= 260
    assert r["checks"]["momentCapacity"]["status"] == "SAFE"


def test_multilayer_depth_review_resolved_by_capacity_check():
    r = design_beam(dict(b=200, D=450, cover=25, mainBarDia=20, fck=25, fy=415, mu=225))
    assert r["tensionBars"]["layerCount"] > 1
    cap = r["checks"]["momentCapacity"]
    assert r["checks"]["effectiveDepthTension"]["status"] == cap["status"]
    assert r["checks"]["effectiveDepthTension"]["status"] != "DETAILING REQUIRED"
    assert cap["note"].endswith(f"d = {r['providedSection']['dProvided']:.0f} mm.")


# ---------------------------------------------------------------------------
# Doubly reinforced: compression steel balances the tension bars provided
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mu", [150, 180, 220, 260])
def test_doubly_reinforced_stays_under_reinforced(mu):
    r = design_beam(dict(b=230, D=450, cover=25, mainBarDia=16, fck=25, fy=500, mu=mu, vu=80))
    assert r["isDoubly"]
    ps = r["providedSection"]
    assert ps["xu"] <= ps["xuMax"] * (1 + 1e-9)
    assert r["checks"]["neutralAxis"]["status"] == "SAFE"
    assert r["checks"]["momentCapacity"]["status"] == "SAFE"
    # independent equilibrium: concrete force at xu,max plus compression
    # steel force must be at least the tension steel force
    t = 0.87 * 500 * ps["astProvided"]
    c = 0.36 * 25 * 230 * ps["xuMax"] + (r["fsc"] - r["fcc"]) * ps["ascProvided"]
    assert c >= t * (1 - 1e-6)


def test_bar_choice_is_economic():
    from reinforcement_optimizer import select_beam_bars
    r = select_beam_bars(1052, 300, 25)
    # 4-20 (19% over) beats 2-32 (53% over) and 3-25 (40% over).
    assert r["recommended"]["notation"] == "4-20Ø"
    # Main bars under 12 mm are avoided when 12 mm works.
    assert select_beam_bars(300, 230, 25)["recommended"]["diameter"] >= 12


@pytest.mark.parametrize("b,D,fck,fy", [(200, 400, 25, 500), (200, 400, 20, 415), (230, 450, 20, 415)])
def test_multi_layer_heavy_beams_are_redesigned_at_actual_depth(b, D, fck, fy):
    r = design_beam(dict(b=b, D=D, cover=25, mainBarDia=16, fck=fck, fy=fy, mu=250, vu=60, span=5,
                         supportWidth=230))
    assert r["checks"]["momentCapacity"]["status"] == "SAFE"
    assert r["checks"]["neutralAxis"]["status"] == "SAFE"
    if r.get("redesign"):
        assert r["d"] == pytest.approx(r["redesign"]["dDesign"])


def test_simple_support_anchorage_rule():
    from database import get_development_length
    r = design_beam(dict(b=230, D=450, cover=25, mainBarDia=16, fck=25, fy=500, mu=95, vu=80, span=5,
                         supportWidth=230))
    c = r["checks"]["developmentLengthTension"]
    dia = r["tensionBars"]["diameter"]
    ld = get_development_length(25, 500, dia)
    l0 = 230 / 2 - 25 + 8 * dia
    limit = 1.3 * r["providedSection"]["muR"] * 1e6 / 80e3 + l0
    assert c["required"] == pytest.approx(ld)
    assert c["provided"] == pytest.approx(limit)
    assert c["status"] == "SAFE"


def test_anchorage_without_shear_uses_full_ld():
    r = design_beam(dict(b=230, D=450, cover=25, mainBarDia=16, fck=25, fy=500, mu=95, span=5, supportWidth=230))
    c = r["checks"]["developmentLengthTension"]
    assert c["breakdown"]["method"] == "full"
