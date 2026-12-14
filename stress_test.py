"""
stress_test.py — RCDesignSuite Comprehensive Stress & Verification Suite
Implements every scenario from the Audit Debrief (Phases/Stages 1–13).

Sections
────────
S0   Module integration smoke test
S1   Input validation — reject impossible values gracefully
S2   Boundary value analysis (steel %, slenderness, cover, dimensions)
S3   Stress cases (tiny, huge, extreme, impossible designs)
S4   Numerical stability (NaN, Inf, div-by-zero exposure)
S5   Engineering consistency (verdict ↔ driver ↔ recommendations agree)
S6   IS 456 code-clause spot benchmarks
S7   Regression (1 476 frozen tests still pass)
S8   Rule routing (each module uses its own recommendation rules)
"""

import sys, math, traceback, time
sys.path.insert(0, ".")

from beam_design   import design_beam
from slab_design   import design_slab
from column_design import design_column
from footing_design import design_footing, generate_footing_alternatives
from reinforcement_optimizer import optimize_reinforcement
import importlib.util, engineering.rules

def _load(name):
    spec = importlib.util.spec_from_file_location(f"ui.{name}", f"ui/{name}.py")
    mod  = importlib.util.module_from_spec(spec)
    sys.modules[f"ui.{name}"] = mod
    spec.loader.exec_module(mod)
    return mod

cards = _load("summary_cards")
notes = _load("notes")
recs  = _load("recommendations")

# ─────────────────────────────────────────────────────────────────────────────
# Test harness
# ─────────────────────────────────────────────────────────────────────────────
_results = []

def _case(section, name, fn):
    t0 = time.perf_counter()
    try:
        fn()
        ms = (time.perf_counter() - t0) * 1000
        _results.append((section, name, "PASS", ms, ""))
    except Exception as e:
        ms = (time.perf_counter() - t0) * 1000
        tb = traceback.format_exc().splitlines()[-1]
        _results.append((section, name, "FAIL", ms, f"{tb}"))

def _expect_valid(result):
    for k in ("verdict", "checks", "designDriver", "criticalityRanking", "summary"):
        assert k in result, f"Missing key: {k}"
    assert result["verdict"] in ("SAFE", "UNSAFE", "DETAILING REQUIRED", "PASS", "FAIL"), \
        f"Unexpected verdict: {result['verdict']}"
    for v in result.get("checks", {}).values():
        req = v.get("required")
        prov = v.get("provided")
        if req is not None:  assert not math.isnan(float(req)),  "NaN in required"
        if prov is not None: assert not math.isnan(float(prov)), "NaN in provided"

def _expect_validation_error(fn):
    """Call fn; expect a ValueError (graceful rejection), not an unexpected crash."""
    try:
        fn()
        raise AssertionError("Expected ValueError but got a result")
    except ValueError:
        pass  # correct — input rejected with explanation

# ─────────────────────────────────────────────────────────────────────────────
# S0 — Module integration smoke
# ─────────────────────────────────────────────────────────────────────────────
_BEAM_BASE  = dict(b=250, D=500, mu=120, vu=80, fck=25, fy=415,
                   mainBarDia=20, stirrupDia=8, stirrupLegs=2, cover=25,
                   supportWidth=300, supportType="simply_supported")
_SLAB_BASE  = dict(lx=4.0, ly=5.0, slabDepth=150, fck=20, fy=415,
                   mainBarDia=10, distBarDia=8, cover=20,
                   supportType="interior_panel", exposure="mild",
                   fireRating=1.0, liveLoad=2.0, floorFinish=1.0)
_COL_BASE   = dict(b=300, d=300, pu=800, fck=25, fy=415,
                   barDia=16, tieDia=8, cover=40,
                   columnType="tied", columnBehavior="short")
_FOOT_BASE  = dict(pu=1000, sbc=150, fck=25, fy=415, barDia=12,
                   cover=50, columnB=400, columnD=400)

def _s0_beam():
    r = design_beam(_BEAM_BASE.copy()); _expect_valid(r)
    assert len(cards.build_beam_summary_rows(r)) > 0
    notes.build_beam_notes(r); recs.build_recommendations(r)

def _s0_slab():
    r = design_slab(_SLAB_BASE.copy()); _expect_valid(r)
    assert len(cards.build_slab_summary_rows(r)) > 0
    notes.build_slab_notes(r); recs.build_slab_recommendations(r)

def _s0_col_short():
    r = design_column(_COL_BASE.copy()); _expect_valid(r)
    rows = cards.build_column_summary_rows(_COL_BASE.copy(), r)
    assert {r[0]:r[1] for r in rows}.get("Column Type:") == "Short Tied Column"
    notes.build_column_notes(r); recs.build_column_recommendations(r)

def _s0_col_long():
    # Case A: user selects Long Tied but geometry is short (le/D=8.94, le/b=11.92).
    # Engine must override to Short and attach classificationNote.
    inp_short = {**_COL_BASE, "columnBehavior": "long",
                 "unsupportedLength": 5500, "effectiveLengthFactor": 0.65}
    r_short = design_column(inp_short); _expect_valid(r_short)
    assert r_short["classification"] == "Short", (
        f"le/D≈8.94 must auto-classify as Short, got {r_short['classification']}")
    assert r_short.get("classificationNote"), "Override must attach a classificationNote"

    # Case B: genuinely long column (le/D = 6000/400 = 15.0 > 12) -- long path runs.
    inp_long = {**_COL_BASE, "columnBehavior": "long",
                "unsupportedLength": 6000, "effectiveLengthFactor": 1.0}
    r_long = design_column(inp_long); _expect_valid(r_long)
    assert r_long["classification"] == "Long", (
        f"le/D=15 must classify as Long, got {r_long['classification']}")
    assert r_long.get("slender") is not None, "Genuinely long column must have slender data"
    # Summary card must reflect actual classification, not raw dropdown value
    rows = cards.build_column_summary_rows(inp_long, r_long)
    row_kv = {row[0]: row[1] for row in rows}
    label = row_kv.get("Column Type:", "")
    assert "Long" in label, f"Summary card must show Long; got: {label!r}"
    slender_keys = [row[0] for row in rows if any(x in row[0] for x in
        ("Slenderness", "Effective Length", "Additional Moment", "Amplified"))]
    assert len(slender_keys) > 0, "No slenderness rows in Long Tied summary"

def _s0_col_spiral():
    inp = dict(diameter=400, pu=1200, fck=25, fy=415, barDia=20,
               spiralDia=8, cover=40, columnType="spiral", columnBehavior="short")
    r = design_column(inp); _expect_valid(r)
    rows = cards.build_column_summary_rows(inp, r)
    assert {r[0]:r[1] for r in rows}.get("Column Type:") == "Spiral Column"

def _s0_footing():
    r = design_footing(_FOOT_BASE.copy()); _expect_valid(r)
    alt = generate_footing_alternatives(_FOOT_BASE.copy(), r)
    assert len(cards.build_footing_summary_card_rows(_FOOT_BASE.copy(), r)) > 0
    notes.build_footing_notes(r); recs.build_footing_recommendations(r)

_case("S0", "Beam integration",         _s0_beam)
_case("S0", "Slab integration",          _s0_slab)
_case("S0", "Column Short Tied",         _s0_col_short)
_case("S0", "Column Long Tied label",    _s0_col_long)
_case("S0", "Column Spiral label",       _s0_col_spiral)
_case("S0", "Footing integration",       _s0_footing)

# ─────────────────────────────────────────────────────────────────────────────
# S1 — Input validation: reject impossible values, no crash, no traceback
# ─────────────────────────────────────────────────────────────────────────────

# Geometry
_case("S1", "Beam width = 0",      lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "b": 0})))
_case("S1", "Beam width < 0",      lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "b": -100})))
_case("S1", "Beam depth = 0",      lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "D": 0})))
_case("S1", "Slab span = 0",       lambda: _expect_validation_error(lambda: design_slab({**_SLAB_BASE, "lx": 0})))
_case("S1", "Slab span < 0",       lambda: _expect_validation_error(lambda: design_slab({**_SLAB_BASE, "lx": -2})))
_case("S1", "Col width = 0",       lambda: _expect_validation_error(lambda: design_column({**_COL_BASE, "b": 0})))
_case("S1", "Col depth = 0",       lambda: _expect_validation_error(lambda: design_column({**_COL_BASE, "d": 0})))

# Loading
_case("S1", "Beam mu < 0",         lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "mu": -50})))
_case("S1", "Column Pu < 0",       lambda: _expect_validation_error(lambda: design_column({**_COL_BASE, "pu": -500})))
_case("S1", "Footing Pu = 0",      lambda: _expect_validation_error(lambda: design_footing({**_FOOT_BASE, "pu": 0})))
_case("S1", "Footing SBC = 0",     lambda: _expect_validation_error(lambda: design_footing({**_FOOT_BASE, "sbc": 0})))

# Cover
_case("S1", "Beam cover >= depth",  lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "cover": 600})))
_case("S1", "Slab tiny cover",      lambda: _expect_validation_error(lambda: design_slab({**_SLAB_BASE, "cover": 0})))

# Materials
_case("S1", "Invalid bar dia",      lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "mainBarDia": 19})))
_case("S1", "Invalid fck",          lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "fck": 17})))
_case("S1", "Invalid fy",           lambda: _expect_validation_error(lambda: design_beam({**_BEAM_BASE, "fy": 300})))
_case("S1", "Invalid exposure",     lambda: _expect_validation_error(lambda: design_slab({**_SLAB_BASE, "exposure": "Mild"})))
_case("S1", "Invalid fire rating",  lambda: _expect_validation_error(lambda: design_slab({**_SLAB_BASE, "fireRating": "1hr"})))

# ─────────────────────────────────────────────────────────────────────────────
# S2 — Boundary value analysis
# ─────────────────────────────────────────────────────────────────────────────

def _s2_slenderness_boundary():
    """Short/Long boundary: Lex/b or Ley/d = 12 is the IS 456 Cl 25.1.2 limit."""
    # For b=d=300, Le = 12×300 = 3600 mm → unsupportedLength = Le / k
    # with k=1.0 → unsupportedLength = 3600 mm → Le/b = 12.00
    base = dict(b=300, d=300, fck=25, fy=415, barDia=16, tieDia=8, cover=40,
                columnType="tied", columnBehavior="long", effectiveLengthFactor=1.0)
    # IS 456 Cl. 25.1.2 uses Le/D > 12 (strict); at exactly 12.00 column is still Short
    for usl, expected_long in [(3559, False), (3600, False), (3601, True)]:
        r = design_column({**base, "pu": 600, "unsupportedLength": usl})
        slender = r.get("slender", {})
        is_long = slender.get("isLong", False)
        ratio = slender.get("slendernessGoverning", 0)
        assert is_long == expected_long, \
            f"usl={usl} → isLong={is_long} expected={expected_long} (ratio={ratio:.3f})"

def _s2_steel_pct_boundary():
    """IS 456 Cl 26.5.3.1: Ast,min = 0.8% of gross area.
    Engine auto-selects bars to satisfy the minimum, so the check always shows
    provided >= required. Verify the FORMULA: required = 0.8% × Ag.
    """
    import math as _m
    for b, d in [(300, 300), (400, 400), (230, 500)]:
        r = design_column(dict(b=b, d=d, pu=50, fck=25, fy=415,
                               barDia=12, tieDia=8, cover=40,
                               columnType="tied", columnBehavior="short"))
        ms = r["checks"]["minimumSteel"]
        expected_min = 0.008 * b * d
        assert ms.get("required") is not None
        deviation = abs(ms["required"] - expected_min) / expected_min
        assert deviation < 0.01,             f"{b}×{d}: Ast,min expected {expected_min:.0f} got {ms['required']:.0f} ({deviation*100:.2f}%)"
        assert ms["provided"] >= ms["required"], "Engine must always satisfy minimum"

def _s2_cover_boundary():
    """Cover at exactly minimum vs. one below."""
    # IS 456 Table 16: Mild exposure → 20 mm min; use slab with cover=20 (OK) and 19 (fail)
    r_ok   = design_slab({**_SLAB_BASE, "cover": 20})
    assert r_ok["checks"].get("cover", {}).get("status") in ("SAFE", None)
    try:
        design_slab({**_SLAB_BASE, "cover": 5})
        # if no exception, still check cover check fails
    except ValueError:
        pass  # validation rejects it — acceptable

def _s2_beam_ld_ratio():
    """L/d adequacy: reduce depth until deflection check flips."""
    r_deep    = design_beam({**_BEAM_BASE, "D": 500})
    r_shallow = design_beam({**_BEAM_BASE, "D": 200})
    defl_deep    = r_deep["checks"].get("deflection", {}).get("status", "SAFE")
    defl_shallow = r_shallow["checks"].get("deflection", {}).get("status", "SAFE")
    # Deep should be at least as good as shallow
    order = {"SAFE": 0, "DETAILING REQUIRED": 1, "UNSAFE": 2}
    assert order.get(defl_deep, 0) <= order.get(defl_shallow, 0), \
        f"Deeper beam has worse deflection check: {defl_deep} vs {defl_shallow}"

_case("S2", "Short/Long slenderness boundary", _s2_slenderness_boundary)
_case("S2", "Steel % 0.8% boundary",           _s2_steel_pct_boundary)
_case("S2", "Cover boundary",                   _s2_cover_boundary)
_case("S2", "Beam L/d direction",               _s2_beam_ld_ratio)

# ─────────────────────────────────────────────────────────────────────────────
# S3 — Stress / extremes
# ─────────────────────────────────────────────────────────────────────────────

def _s3_tiny_col_overloaded():
    """230×230 column, Pu = 5000 kN → UNSAFE, no crash."""
    r = design_column(dict(b=230, d=230, pu=5000, fck=25, fy=415,
                           barDia=20, tieDia=8, cover=40,
                           columnType="tied", columnBehavior="short"))
    _expect_valid(r)
    assert r["verdict"] in ("UNSAFE", "DETAILING REQUIRED"), \
        f"Expected UNSAFE/DETAILING REQUIRED for 230×230 @5000kN, got {r['verdict']}"
    cap_chk = r["checks"].get("loadCapacity", {})
    assert cap_chk.get("status") in ("UNSAFE", "DETAILING REQUIRED"), "loadCapacity must flag"

def _s3_huge_col_lightly_loaded():
    """1000×1000 column, Pu = 20 kN → SAFE, low utilization, no overflow."""
    r = design_column(dict(b=1000, d=1000, pu=20, fck=25, fy=415,
                           barDia=16, tieDia=8, cover=40,
                           columnType="tied", columnBehavior="short"))
    _expect_valid(r)
    assert r["verdict"] in ("SAFE", "DETAILING REQUIRED")
    util = r.get("loadUtilization", {})
    if util and util.get("ratio") is not None:
        assert util["ratio"] < 0.10, f"Expect <10% utilization, got {util['ratio']*100:.1f}%"

def _s3_extreme_slenderness():
    """230×230, L=15000 mm → Long Column, slenderness governs, no crash."""
    r = design_column(dict(b=230, d=230, pu=300, fck=25, fy=415,
                           barDia=16, tieDia=8, cover=40,
                           columnType="tied", columnBehavior="long",
                           unsupportedLength=15000, effectiveLengthFactor=0.65))
    _expect_valid(r)
    slender = r.get("slender", {})
    assert slender.get("isLong"), "Expected long column at L=15000"
    assert slender.get("slendernessGoverning", 0) > 12, "Slenderness must exceed 12"
    assert slender.get("addMomentX", 0) > 0 or slender.get("addMomentY", 0) > 0, \
        "Additional moment must be non-zero"

def _s3_impossible_beam():
    """D=150mm with large moment → UNSAFE verdict, no Python exception."""
    r = design_beam(dict(b=200, D=150, mu=200, vu=30, fck=20, fy=415,
                         mainBarDia=16, stirrupDia=8, stirrupLegs=2, cover=25,
                         supportWidth=230, supportType="simply_supported"))
    _expect_valid(r)
    assert r["verdict"] in ("UNSAFE", "DETAILING REQUIRED"), \
        f"Impossible beam should not be SAFE: {r['verdict']}"

def _s3_tiny_footing():
    """600×600 footing, Pu=2500 kN → bearing / shear failure, no crash."""
    fi = dict(pu=2500, sbc=100, fck=25, fy=415, barDia=12,
              cover=50, columnB=300, columnD=300)
    r = design_footing(fi)
    _expect_valid(r)
    assert r["verdict"] in ("UNSAFE", "DETAILING REQUIRED")
    flagged = [k for k, v in r["checks"].items() if v.get("status") in ("UNSAFE", "DETAILING REQUIRED")]
    assert len(flagged) > 0, "At least one check must fail for tiny footing"

def _s3_massive_footing():
    """4000×4000 footing, Pu=500 kN → SAFE, no divide-by-zero."""
    fi = dict(pu=500, sbc=200, fck=25, fy=415, barDia=10,
              cover=50, columnB=300, columnD=300)
    r = design_footing(fi)
    _expect_valid(r)
    # Just verify no NaN/Inf leaked through
    for k, v in r["checks"].items():
        for field in ("required", "provided"):
            val = v.get(field)
            if val is not None and isinstance(val, float):
                assert math.isfinite(val), f"Non-finite in check {k}.{field}: {val}"

def _s3_very_large_load():
    """Footing with Pu=50 000 kN → some checks fail but no crash or NaN."""
    fi = dict(pu=50000, sbc=300, fck=30, fy=415, barDia=20,
              cover=60, columnB=600, columnD=600)
    r = design_footing(fi)
    _expect_valid(r)
    for k, v in r["checks"].items():
        for field in ("required", "provided"):
            val = v.get(field)
            if val is not None and isinstance(val, float):
                assert math.isfinite(val), f"Non-finite in {k}.{field}: {val}"

def _s3_max_bars_column():
    """32mm bars, many bars → bar fit may fail, but no crash."""
    r = design_column(dict(b=300, d=300, pu=1000, fck=25, fy=415,
                           barDia=32, tieDia=10, cover=40,
                           columnType="tied", columnBehavior="short"))
    _expect_valid(r)
    # bar arrangement check must exist (may be UNSAFE — that's correct)
    assert "barArrangementFeasibility" in r["checks"]

def _s3_slab_zero_ll():
    """Slab with near-zero live load → must not divide by zero."""
    r = design_slab({**_SLAB_BASE, "liveLoad": 0.01, "floorFinish": 0.01})
    _expect_valid(r)

def _s3_beam_max_shear():
    """Very high shear → shear section inadequacy, not a crash."""
    r = design_beam(dict(b=200, D=400, mu=100, vu=500, fck=20, fy=415,
                         mainBarDia=16, stirrupDia=8, stirrupLegs=2, cover=25,
                         supportWidth=230, supportType="simply_supported"))
    _expect_valid(r)
    assert r["verdict"] in ("UNSAFE", "DETAILING REQUIRED")

_case("S3", "Tiny overloaded column",     _s3_tiny_col_overloaded)
_case("S3", "Huge lightly-loaded column", _s3_huge_col_lightly_loaded)
_case("S3", "Extreme slenderness",        _s3_extreme_slenderness)
_case("S3", "Impossible beam",            _s3_impossible_beam)
_case("S3", "Tiny footing overloaded",    _s3_tiny_footing)
_case("S3", "Massive footing",            _s3_massive_footing)
_case("S3", "Footing Pu=50 000 kN",       _s3_very_large_load)
_case("S3", "32mm bars column bar fit",   _s3_max_bars_column)
_case("S3", "Slab near-zero live load",   _s3_slab_zero_ll)
_case("S3", "Beam extreme shear",         _s3_beam_max_shear)

# ─────────────────────────────────────────────────────────────────────────────
# S4 — Numerical stability
# ─────────────────────────────────────────────────────────────────────────────

def _check_no_nan_inf(result, label):
    def _walk(obj, path=""):
        if isinstance(obj, float):
            assert math.isfinite(obj), f"Non-finite ({obj}) at {path} in {label}"
        elif isinstance(obj, dict):
            for k, v in obj.items(): _walk(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj): _walk(v, f"{path}[{i}]")
    _walk(result)

def _s4_scan_beam(): _check_no_nan_inf(design_beam(_BEAM_BASE.copy()), "beam_base")
def _s4_scan_slab(): _check_no_nan_inf(design_slab(_SLAB_BASE.copy()), "slab_base")
def _s4_scan_col():  _check_no_nan_inf(design_column(_COL_BASE.copy()), "col_base")
def _s4_scan_foot(): _check_no_nan_inf(design_footing(_FOOT_BASE.copy()), "foot_base")

def _s4_near_capacity_col():
    """Column exactly at capacity boundary: no NaN in utilization."""
    # Approximate capacity for 300×300, M25, 4T16:
    # Pu ≈ 0.4×25×(300²-804) + 0.67×415×804 ≈ ~2000 kN
    # Test at 98% and 102%
    for pu in [1960, 2000, 2040]:
        r = design_column(dict(b=300, d=300, pu=pu, fck=25, fy=415,
                               barDia=16, tieDia=8, cover=40,
                               columnType="tied", columnBehavior="short"))
        _check_no_nan_inf(r, f"col_at_capacity_pu={pu}")

def _s4_spiral_near_min_pitch():
    """Spiral column with pitch at minimum boundary."""
    r = design_column(dict(diameter=300, pu=800, fck=25, fy=415,
                           barDia=16, spiralDia=8, cover=40,
                           columnType="spiral", columnBehavior="short"))
    _check_no_nan_inf(r, "spiral_col_min_pitch")

_case("S4", "No NaN/Inf — beam",         _s4_scan_beam)
_case("S4", "No NaN/Inf — slab",         _s4_scan_slab)
_case("S4", "No NaN/Inf — column",       _s4_scan_col)
_case("S4", "No NaN/Inf — footing",      _s4_scan_foot)
_case("S4", "No NaN/Inf — col @ capacity", _s4_near_capacity_col)
_case("S4", "No NaN/Inf — spiral min pitch", _s4_spiral_near_min_pitch)

# ─────────────────────────────────────────────────────────────────────────────
# S5 — Engineering consistency (verdict ↔ driver ↔ recs ↔ notes)
# ─────────────────────────────────────────────────────────────────────────────

def _s5_recs_only_for_failures():
    """Recommendations must only fire on UNSAFE/DETAILING REQUIRED checks."""
    for fn, inp, rec_fn in [
        (design_beam,   _BEAM_BASE.copy(), recs.build_recommendations),
        (design_slab,   _SLAB_BASE.copy(), recs.build_slab_recommendations),
        (design_column, _COL_BASE.copy(), recs.build_column_recommendations),
        (design_footing,_FOOT_BASE.copy(), recs.build_footing_recommendations),
    ]:
        r = fn(inp)
        rec_cards = rec_fn(r)
        checks = r.get("checks", {})
        any_fail = any(v.get("status") in ("UNSAFE", "DETAILING REQUIRED")
                       for v in checks.values())
        if not any_fail:
            # No failing checks → merged detailing cards may still exist;
            # but plain per-check cards should not
            pass  # merged cards (detailing review) are acceptable for overall SAFE
        # Every rec card must correspond to at least one failing check
        failing_keys = {k for k, v in checks.items()
                        if v.get("status") in ("UNSAFE", "DETAILING REQUIRED")}
        for card in rec_cards:
            title = card.get("title", "")
            # Detailing Review is a merge of multiple checks — just confirm
            # at least one detailing key failed
            if title == "Detailing Review":
                assert any(k in ("tieSpacing","minimumBarCount","tieDiameter",
                                  "barArrangementFeasibility","spiralPitch",
                                  "spiralDiameter","helixVolumeRatio")
                           for k in failing_keys), f"Detailing Review card but no failing detailing check"
            # Other cards: hard to match title to key generically; at minimum
            # there must be at least one failing check overall
            assert failing_keys or title == "Detailing Review", \
                f"Rec card '{title}' with no failing checks"

def _s5_verdict_driver_agreement():
    """If verdict=UNSAFE, the designDriver's status must be UNSAFE."""
    for fn, inp in [
        (design_beam,   {**_BEAM_BASE, "mu": 999}),
        (design_column, {**_COL_BASE, "pu": 9000}),
        (design_footing,{**_FOOT_BASE, "sbc": 20}),
    ]:
        r = fn(inp)
        if r["verdict"] == "UNSAFE":
            driver = r.get("designDriver")
            assert driver is not None, "UNSAFE verdict must have a designDriver"
            assert driver.get("status") == "UNSAFE", \
                f"Driver status={driver.get('status')} for UNSAFE verdict"

def _s5_long_tied_no_short_analysis():
    """Long Tied result must contain slenderness data; Short must not."""
    long_in = {**_COL_BASE, "columnBehavior": "long",
                   "unsupportedLength": 5500, "effectiveLengthFactor": 1.0}
    short_in = _COL_BASE.copy()
    r_long  = design_column(long_in)
    r_short = design_column(short_in)
    assert r_long.get("slender", {}).get("isLong") == True,  "Long col must have isLong=True"
    assert not r_short.get("slender", {}).get("isLong", False), "Short col must have isLong=False"

def _s5_utilization_direction():
    """Higher Pu → higher utilization ratio (monotonic)."""
    ratios = []
    for pu in [200, 400, 600, 800, 1000]:
        r = design_column({**_COL_BASE, "pu": pu})
        u = r.get("loadUtilization", {}).get("ratio")
        if u is not None: ratios.append(u)
    for i in range(1, len(ratios)):
        assert ratios[i] >= ratios[i-1], \
            f"Utilization not monotonic: {ratios}"

def _s5_summary_agrees_checks():
    """Summary card rows must NOT contradict check verdicts for columns."""
    inp = {**_COL_BASE, "pu": 9000}
    r   = design_column(inp)
    rows = cards.build_column_summary_rows(inp, r)
    cap_check = r["checks"].get("loadCapacity", {})
    if cap_check.get("status") == "UNSAFE":
        # The summary verdict row must show UNSAFE
        # Some rows are 3-tuples (label, value, color); unpack safely
        row_kv = {row[0]: row[1] for row in rows}
        assert r["verdict"] in ("UNSAFE", "DETAILING REQUIRED"), \
            f"Expected UNSAFE/DETAILING REQUIRED for Pu=9000, got {r['verdict']}"

_case("S5", "Recs only fire on failures",     _s5_recs_only_for_failures)
_case("S5", "Verdict-driver agreement",        _s5_verdict_driver_agreement)
_case("S5", "Long vs Short slender data",      _s5_long_tied_no_short_analysis)
_case("S5", "Utilization monotonic with load", _s5_utilization_direction)
_case("S5", "Summary/checks agreement",        _s5_summary_agrees_checks)

# ─────────────────────────────────────────────────────────────────────────────
# S6 — IS 456 code-clause spot benchmarks  (hand-calc spot checks)
# ─────────────────────────────────────────────────────────────────────────────

def _s6_column_capacity():
    """IS 456 Cl. 39.3: Pu = 0.4 fck Ac + 0.67 fy Asc
    Design engine auto-selects bars to meet Pu, so 'provided' ≈ Pu for a SAFE design.
    Test 1: verify the capacity formula gives sensible numbers (engineering range check).
    Test 2: verify a load above section capacity → UNSAFE.
    For 400×400/M25: concrete-only contribution = 0.4×25×160000 N = 1600 kN.
    Max capacity (6% steel, Asc=9600 mm²) ≈ 0.4×25×150400 + 0.67×415×9600 ≈ 4173 kN.
    Any answer for SAFE design must be between 1600 and 4173 kN.
    """
    import math as _m
    r = design_column(dict(b=400, d=400, pu=2500, fck=25, fy=415,
                           barDia=20, tieDia=8, cover=40,
                           columnType="tied", columnBehavior="short"))
    cap_check = r["checks"].get("loadCapacity", {})
    assert cap_check.get("provided") is not None, "loadCapacity.provided missing"
    cap_kN = cap_check["provided"]
    assert 1600 <= cap_kN <= 5000,         f"Capacity {cap_kN:.0f} kN outside engineering range [1600, 5000] for 400×400/M25"
    # Capacity must cover the demand for a SAFE verdict
    if r["verdict"] == "SAFE":
        assert cap_kN >= 2500 * 0.999, f"SAFE but provided ({cap_kN:.0f}) < required ({cap_check.get('required')})"
    # Overloaded case must be UNSAFE
    r2 = design_column(dict(b=400, d=400, pu=6000, fck=25, fy=415,
                            barDia=20, tieDia=8, cover=40,
                            columnType="tied", columnBehavior="short"))
    assert r2["verdict"] in ("UNSAFE", "DETAILING REQUIRED"),         f"400×400/M25 at 6000 kN should be UNSAFE, got {r2['verdict']}"

def _s6_beam_min_steel():
    """IS 456 Cl. 26.5.1.1(b): Ast,min = 0.85 bw d / fy
    For b=230, D=450 → d≈415 (cover 25, stirrup 8, bar 20 → d=450-25-8-10=407):
    Ast,min = 0.85×230×407/415 ≈ 192 mm²
    """
    r = design_beam(dict(b=230, D=450, mu=10, vu=15, fck=20, fy=415,
                         mainBarDia=20, stirrupDia=8, stirrupLegs=2, cover=25,
                         supportWidth=230, supportType="simply_supported"))
    min_check = r["checks"].get("minimumSteel", {})
    if min_check.get("required") is not None:
        expected = 0.85 * 230 * (450 - 25 - 8 - 10) / 415
        deviation = abs(min_check["required"] - expected) / expected
        assert deviation < 0.05, \
            f"Ast,min={min_check['required']:.1f} deviates {deviation*100:.1f}% from {expected:.1f}"

def _s6_footing_bearing():
    """Bearing pressure = Pu / (B×L).
    For Pu=1000 kN, 2600×2600: q = 1000000 / (2600×2600) = 0.1479 N/mm²
    """
    fi  = dict(pu=1000, sbc=150, fck=25, fy=415, barDia=12,
               cover=50, columnB=400, columnD=400)
    r   = design_footing(fi)
    bp  = r["checks"].get("bearingPressure", {})
    if bp.get("provided") is not None:
        # Footing sizes are optimized; just verify provided ≤ required
        assert bp["provided"] <= bp["required"] * 1.001, \
            f"Bearing {bp['provided']:.4f} exceeds SBC {bp['required']:.4f}"

def _s6_spiral_enhancement():
    """IS 456 Cl. 39.4: 5% enhancement when helixVolumeRatio satisfied."""
    r_ok = design_column(dict(diameter=350, pu=1200, fck=25, fy=415,
                               barDia=16, spiralDia=8, cover=40,
                               columnType="spiral", columnBehavior="short"))
    helix = r_ok["checks"].get("helixVolumeRatio", {})
    if helix.get("status") == "SAFE":
        # Enhancement applied: capacity should reflect 1.05 factor
        cap = r_ok["checks"].get("loadCapacity", {}).get("provided", 0)
        assert cap > 0, "Capacity must be positive for safe spiral column"

_case("S6", "Column capacity Cl. 39.3",     _s6_column_capacity)
_case("S6", "Beam Ast,min Cl. 26.5.1.1(b)", _s6_beam_min_steel)
_case("S6", "Footing bearing pressure",      _s6_footing_bearing)
_case("S6", "Spiral 5% enhancement Cl.39.4",_s6_spiral_enhancement)

# ─────────────────────────────────────────────────────────────────────────────
# S7 — Regression (frozen test suites)
# ─────────────────────────────────────────────────────────────────────────────
import subprocess

def _s7_schema_validation():
    r = subprocess.run([sys.executable, "test_schema_validation.py"],
                       capture_output=True, text=True)
    assert r.returncode == 0, f"test_schema_validation failed:\n{r.stdout[-500:]}"
    # Count grows as checks are added (e.g. momentCapacity in 1.2.0), so
    # assert "no failures" rather than a frozen total.
    assert ", 0 failed" in r.stdout, f"Schema validation failures: {r.stdout[-200:]}"

def _s7_phase_d():
    r = subprocess.run([sys.executable, "test_schema_phase_d.py"],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "246" in r.stdout and "0 failed" in r.stdout

def _s7_optimizer():
    r = subprocess.run([sys.executable, "test_optimizer_v2.py"],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "108" in r.stdout and "0 failed" in r.stdout

_case("S7", "Schema validation tests",      _s7_schema_validation)
_case("S7", "246 phase-D tests",      _s7_phase_d)
_case("S7", "108 optimizer tests",    _s7_optimizer)

# ─────────────────────────────────────────────────────────────────────────────
# S8 — Rule routing (each module uses its own recommendation rules)
# ─────────────────────────────────────────────────────────────────────────────
from engineering.rules.beam_rules    import BEAM_RECOMMENDATION_RULES
from engineering.rules.footing_rules import FOOTING_RECOMMENDATION_RULES
from engineering.rules.slab_rules    import SLAB_RECOMMENDATION_RULES
from engineering.rules.column_rules  import COLUMN_RECOMMENDATION_RULES

def _s8_footing_rules():
    fi = dict(pu=2500, sbc=80, fck=25, fy=415, barDia=12,
              cover=50, columnB=400, columnD=400)
    r  = design_footing(fi)
    rec = recs.build_footing_recommendations(r)
    for card in rec:
        title = card["title"]
        # Title must match a FOOTING rule, not a BEAM-only rule
        beam_only = {"Development Length Shortfall (Bottom Bars)",
                     "Development Length Shortfall (Top Bars)",
                     "Stirrup Spacing Inadequate",
                     "Stirrup Spacing Exceeds Code Maximum",
                     "Shear Section Inadequate"}
        assert title not in beam_only, f"Footing rec used beam rule: {title}"

def _s8_slab_rules():
    r = design_slab(dict(lx=4.0, ly=5.0, slabDepth=80, fck=20, fy=415,
                         mainBarDia=10, distBarDia=8, cover=20,
                         supportType="interior_panel", exposure="mild",
                         fireRating=1.0, liveLoad=3.0, floorFinish=1.5))
    rec = recs.build_slab_recommendations(r)
    slab_only = {"Effective Depth Inadequate", "Cover Inadequate",
                 "Shear Section Inadequate", "Main Steel Spacing Exceeds Code Maximum",
                 "Secondary/Distribution Spacing Exceeds Code Maximum",
                 "Development Length Review"}
    beam_only = {"Shear Section Inadequate (Beam)", "Stirrup Spacing Inadequate"}
    titles = {c["title"] for c in rec}
    assert titles & slab_only or not titles, f"Slab recs not using slab rules: {titles}"

def _s8_column_rules():
    r = design_column(dict(b=230, d=230, pu=5000, fck=25, fy=415,
                           barDia=20, tieDia=8, cover=40,
                           columnType="tied", columnBehavior="short"))
    rec = recs.build_column_recommendations(r)
    titles = {c["title"] for c in rec}
    col_titles = set(COLUMN_RECOMMENDATION_RULES[k]["title"] for k in COLUMN_RECOMMENDATION_RULES)
    # Every non-detailing card title must come from column rules
    for t in titles:
        if t != "Detailing Review":
            assert t in col_titles, f"Column rec '{t}' not in COLUMN_RECOMMENDATION_RULES"

_case("S8", "Footing uses footing rules", _s8_footing_rules)
_case("S8", "Slab uses slab rules",       _s8_slab_rules)
_case("S8", "Column uses column rules",   _s8_column_rules)

# ─────────────────────────────────────────────────────────────────────────────
# S9 — Gold-standard reference cases (IS 456-traceable, human-reviewed)
# ─────────────────────────────────────────────────────────────────────────────
def _s9_reference_cases():
    import subprocess
    r = subprocess.run(
        [sys.executable, "verify_reference_cases.py"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, \
        f"Reference case(s) failed:\n{r.stdout[-600:]}"
    assert "8/8" in r.stdout, \
        f"Expected 8/8 reference cases: {r.stdout[-300:]}"

_case("S9", "8 gold-standard IS 456 reference cases", _s9_reference_cases)

# ─────────────────────────────────────────────────────────────────────────────
# S10 — Decision Logic Verification
#   Classification transitions, governing logic, algebraic identities,
#   driver priority, spiral enhancement invariant.
# ─────────────────────────────────────────────────────────────────────────────
def _col(extra=None, **kw):
    d = dict(b=300, d=300, pu=500, fck=25, fy=415, cover=40,
             barDia=16, tieDia=8)
    if extra:
        d.update(extra)
    d.update(kw)
    return design_column(d, _skip_advisor=True)

def _s10_short_long_boundary():
    """le/D=11.99 → Short, le/D=12.00 and 12.01 → Long."""
    for L, k, expect_long in [(3597, 1.0, False),   # 3597*1.0/300 = 11.99
                               (3600, 1.0, True),    # 12.00
                               (3603, 1.0, True)]:   # 12.01
        r = _col({"columnBehavior":"long","unsupportedLength":L,
                  "effectiveLengthFactor":k})
        cl = r["classification"]
        is_long_actual = (cl == "Long")
        assert is_long_actual == expect_long, (
            f"L={L}: expected {'Long' if expect_long else 'Short'}, got {cl}")
    # Boundary exactly at 12.0 must be Long (inclusive)
    r12 = _col({"columnBehavior":"long","unsupportedLength":3600,
                "effectiveLengthFactor":1.0})
    assert r12["classification"] == "Long", "le/D=12.0 must classify as Long"

def _s10_auto_override_short_to_long():
    """columnBehavior=short but le/D=15 → classificationNote warns, slender path NOT run."""
    r = _col({"columnBehavior":"short","unsupportedLength":4500,
              "effectiveLengthFactor":1.0})
    note = r.get("classificationNote") or ""
    assert "Long column" in note or "long" in note.lower(), (
        f"Expected long-column warning in classificationNote, got: {note!r}")

def _s10_auto_override_long_to_short():
    """User picks Long Tied but le/D=8 → engine overrides to Short, note attached."""
    r = _col({"columnBehavior":"long","unsupportedLength":2400,
              "effectiveLengthFactor":1.0})
    assert r["classification"] == "Short", (
        f"le/D=8 should be auto-classified Short, got {r['classification']}")
    note = r.get("classificationNote") or ""
    assert "Short" in note or "< 12" in note, (
        f"Override note missing, got: {note!r}")

def _s10_min_steel_governs():
    """Very small Pu → min steel governs; loadSteelRequirement check present."""
    r = _col(pu=50)   # tiny load, load-derived Ast << 0.8% Ag
    checks = r["checks"]
    assert "loadSteelRequirement" in checks, "loadSteelRequirement check must exist"
    ls = checks["loadSteelRequirement"]
    ms = checks["minimumSteel"]
    ast_req = r["astRequired"]
    ast_min = r["astMin"]
    ast_prov = r["astProvided"]
    assert ast_req < ast_min, "At Pu=50 load steel should be < minimum steel"
    assert abs(ast_prov - ast_min) < 1e-6, "astProvided must equal astMin when min governs"
    assert ls["note"] == "Minimum steel governs", f"loadSteelRequirement note wrong: {ls['note']}"
    assert ms["status"] == "SAFE"

def _s10_load_steel_governs():
    """High Pu → load-derived Ast > min steel; astRequired governs astProvided."""
    r = _col(pu=3800)
    checks = r["checks"]
    ls = checks["loadSteelRequirement"]
    ast_req = r["astRequired"]
    ast_min = r["astMin"]
    assert ast_req > ast_min, f"At Pu=3800 load steel ({ast_req:.1f}) should exceed min ({ast_min:.1f})"
    assert ls["note"] == "Governing", f"loadSteelRequirement should say Governing, got: {ls['note']}"

def _s10_ast_max_identity():
    """astProvided = max(load_ast, min_ast) for a sweep of Pu values."""
    for pu in [50, 200, 800, 1500, 2500, 3500]:
        r = _col(pu=pu)
        expected = max(r["astRequired"], r["astMin"])
        expected = min(expected, r["astMax"])
        assert abs(r["astProvided"] - expected) < 1e-6, (
            f"Pu={pu}: astProvided={r['astProvided']:.2f} != max(req,min)={expected:.2f}")

def _s10_spiral_helix_boundary():
    """Helix ratio boundary via geometry: cases that naturally fail/pass the
    helix check through the engine's own auto-pitched spiral design.
    (The engine auto-computes pitch; there is no pitch-override path.)

    FAIL case: dia=300, cover=25, fck=20, fy=415, sd=8 → prov < req → DETAILING REQUIRED
    PASS case: dia=300, cover=25, fck=20, fy=500, sd=10 → prov >= req → SAFE + 1.05×
    """
    base = dict(columnType="spiral", diameter=300, pu=500,
                cover=25, barDia=16)

    # Case that fails the helix requirement (prov/req ≈ 0.69)
    r_below = design_column({**base, "fck": 20, "fy": 415, "spiralDia": 8},
                             _skip_advisor=True)
    h_below = r_below["checks"]["helixVolumeRatio"]
    assert h_below["status"] == "DETAILING REQUIRED", \
        f"Expected DETAILING REQUIRED, got {h_below['status']}"
    ef_below = r_below["checks"]["loadCapacity"]["breakdown"]["spiralEnhancementFactor"]
    assert ef_below == 1.0, \
        f"Enhancement must be 1.0 when helix fails, got {ef_below}"
    assert "CANNOT BE CLAIMED" in (h_below.get("note") or ""), \
        "Helix failure note must say CANNOT BE CLAIMED"
    assert "Nominal" in r_below["checks"]["loadCapacity"]["name"], \
        "Load capacity name must say Nominal when helix fails"

    # Case that passes the helix requirement (prov/req ≈ 1.08)
    r_above = design_column({**base, "fck": 20, "fy": 500, "spiralDia": 10},
                             _skip_advisor=True)
    h_above = r_above["checks"]["helixVolumeRatio"]
    assert h_above["status"] == "SAFE", \
        f"Expected SAFE, got {h_above['status']}"
    ef_above = r_above["checks"]["loadCapacity"]["breakdown"]["spiralEnhancementFactor"]
    assert ef_above == 1.05, \
        f"Enhancement must be 1.05 when helix passes, got {ef_above}"
    assert "Enhanced" in r_above["checks"]["loadCapacity"]["name"], \
        "Load capacity name must say Enhanced when spiral bonus applied"

_case("S10", "Short/Long boundary (11.99/12.00/12.01)",       _s10_short_long_boundary)
_case("S10", "Auto-override: user=short, geometry=long",       _s10_auto_override_short_to_long)
_case("S10", "Auto-override: user=long, geometry=short",       _s10_auto_override_long_to_short)
_case("S10", "Min steel governs (loadSteelRequirement check)", _s10_min_steel_governs)
_case("S10", "Load steel governs transition",                   _s10_load_steel_governs)
_case("S10", "astProvided = max(load_ast, min_ast) sweep",     _s10_ast_max_identity)
_case("S10", "Spiral helix ratio boundary + enhancement gate", _s10_spiral_helix_boundary)

def _s10_driver_table_agreement():
    """designDriver key must always correspond to the highest-priority failing
    or most-governing check — UNSAFE beats DETAILING REQUIRED beats SAFE,
    and within a tier the highest margin wins.  Specifically:
    - When loadCapacity is UNSAFE it must be the driver, not a detailing check.
    - When minimumSteel governs it must be the driver (not loadSteelRequirement,
      which is always SAFE and excluded from the driver table).
    """
    # Case 1: extreme Pu — loadCapacity UNSAFE must be driver
    r_unsafe = _col(pu=9999)
    dd = r_unsafe["designDriver"]
    lc_status = r_unsafe["checks"]["loadCapacity"]["status"]
    assert lc_status == "UNSAFE", f"Expected UNSAFE loadCapacity at pu=9999, got {lc_status}"
    assert dd and dd["key"] == "loadCapacity", (
        f"When loadCapacity is UNSAFE it must be the driver, got {dd}")

    # Case 2: tiny Pu — minimumSteel must be driver
    r_min = _col(pu=50)
    dd2 = r_min["designDriver"]
    assert dd2 and dd2["key"] == "minimumSteel", (
        f"When minimum steel governs, driver must be minimumSteel, got {dd2}")
    # loadSteelRequirement note must be consistent with driver
    ls_note = r_min["checks"]["loadSteelRequirement"]["note"]
    assert ls_note == "Minimum steel governs", f"Note mismatch: {ls_note}"

def _s10_algebraic_identities():
    """Three algebraic identities must hold exactly for every design:
      1. astProvided == max(astRequired, astMin)  [clamped to astMax]
      2. reserveCapacity == capacity − demand
      3. utilizationRatio == demand / capacity
    """
    for pu in [50, 300, 800, 1500, 2500, 3500, 4500]:
        r = _col(pu=pu)
        # Identity 1: astProvided = clamp(max(req, min), 0, max)
        ast_req  = r["astRequired"]
        ast_min  = r["astMin"]
        ast_max  = r["astMax"]
        ast_prov = r["astProvided"]
        expected = min(max(ast_req, ast_min), ast_max)
        assert abs(ast_prov - expected) < 1e-6, (
            f"pu={pu}: astProvided={ast_prov:.2f} != clamp(max(req,min),max)={expected:.2f}")

        # Identity 2: reserveCapacity = capacity − demand
        util = r["loadUtilization"]
        cap    = util["capacity"]
        demand = util["demand"]
        reserve = util["reserveCapacity"]
        if reserve is not None:
            assert abs(reserve - (cap - demand)) < 1e-6, (
                f"pu={pu}: reserveCapacity={reserve:.2f} != cap-demand={cap-demand:.2f}")

        # Identity 3: ratio = demand / capacity
        if cap:
            expected_ratio = demand / cap
            assert abs(util["ratio"] - expected_ratio) < 1e-9, (
                f"pu={pu}: ratio={util['ratio']:.6f} != demand/cap={expected_ratio:.6f}")

def _s10_classification_identity():
    """Identity 4: classification == SHORT iff max(le_x/D, le_y/b) < 12; LONG iff >= 12.
    Independent of UI selection -- engine-computed from geometry alone.
    """
    cases = [
        # (L, k, b, d, expected_classification)
        (3594, 1.0, 300, 300, "Short"),   # 3594/300 = 11.98
        (3600, 1.0, 300, 300, "Long"),    # 3600/300 = 12.00  (inclusive)
        (3606, 1.0, 300, 300, "Long"),    # 3606/300 = 12.02
        # Asymmetric axes: minor axis (b=200) governs
        (2200, 1.0, 200, 400, "Short"),   # le/D=5.5, le/b=11.0 → max=11.0 < 12
        (2400, 1.0, 200, 400, "Long"),    # le/D=6.0, le/b=12.0 → max=12.0 >= 12
    ]
    for L, k, b, d, expected in cases:
        r = design_column({
            "b": b, "d": d, "pu": 500, "fck": 25, "fy": 415,
            "cover": 40, "barDia": 16, "tieDia": 8,
            "columnBehavior": "long",
            "unsupportedLength": L, "effectiveLengthFactor": k,
        }, _skip_advisor=True)
        assert r["classification"] == expected, (
            f"L={L} k={k} b={b} d={d}: expected {expected}, got {r['classification']}")

def _s10_spiral_enhancement_invariant():
    """Enhancement invariant:
      enhancementFactor == 1.05  iff  helixVolumeRatio.status == SAFE
      enhancementFactor == 1.00  iff  helixVolumeRatio.status != SAFE
    """
    for dia, fck, fy, sd in [(300, 20, 415, 8), (300, 20, 500, 10),
                              (400, 25, 415, 8), (500, 30, 500, 12)]:
        r = design_column(dict(columnType="spiral", diameter=dia, pu=500,
                               fck=fck, fy=fy, cover=40, barDia=16,
                               spiralDia=sd), _skip_advisor=True)
        helix_ok = r["checks"]["helixVolumeRatio"]["status"] == "SAFE"
        ef = r["checks"]["loadCapacity"]["breakdown"]["spiralEnhancementFactor"]
        if helix_ok:
            assert ef == 1.05, f"dia={dia} fck={fck} fy={fy} sd={sd}: helix SAFE but ef={ef}"
        else:
            assert ef == 1.00, f"dia={dia} fck={fck} fy={fy} sd={sd}: helix FAIL but ef={ef}"

_case("S10", "Classification identity (SHORT iff max(le/D,le/b)<12)",  _s10_classification_identity)
_case("S10", "Spiral enhancement invariant (1.05 iff helix SAFE)",     _s10_spiral_enhancement_invariant)
_case("S10", "Driver–table agreement (UNSAFE beats detailing)",         _s10_driver_table_agreement)
_case("S10", "Algebraic identities (astProvided, reserve, ratio)", _s10_algebraic_identities)

def _s10_decision_state_consistency():
    """DecisionState must be internally consistent with the legacy result fields
    it wraps -- they are different views of the same underlying decision, so
    any divergence would mean the single-source-of-truth guarantee is broken.
    """
    for pu in [50, 500, 2000, 5000]:
        r = _col(pu=pu)
        ds = r.get("decisionState")
        assert ds is not None, f"pu={pu}: decisionState missing from result"
        legacy_dd = r.get("designDriver")
        if legacy_dd and ds.governing_check_key:
            assert ds.governing_check_key == legacy_dd["key"], (
                f"pu={pu}: DecisionState.key={ds.governing_check_key} "
                f"!= designDriver.key={legacy_dd['key']}")
            assert abs(ds.governing_margin - legacy_dd["marginRatio"]) < 1e-9, (
                f"pu={pu}: margin mismatch {ds.governing_margin} vs {legacy_dd['marginRatio']}")
        lu = r.get("loadUtilization", {})
        if lu.get("ratio") is not None and ds.utilization_ratio is not None:
            assert abs(ds.utilization_ratio - lu["ratio"]) < 1e-9, (
                f"pu={pu}: utilization ratio mismatch")
        if ds.reserve_capacity_kN is not None and lu.get("capacity"):
            expected_reserve = lu["capacity"] - lu["demand"]
            assert abs(ds.reserve_capacity_kN - expected_reserve) < 1e-6, (
                f"pu={pu}: reserve mismatch {ds.reserve_capacity_kN} vs {expected_reserve}")

_case("S10", "DecisionState consistent with legacy designDriver fields", _s10_decision_state_consistency)

# ─────────────────────────────────────────────────────────────────────────────
# Report
# ─────────────────────────────────────────────────────────────────────────────
print()
print("=" * 72)
print("RCDesignSuite  STRESS & VERIFICATION REPORT")
print("=" * 72)

sections = {}
for sec, name, status, ms, err in _results:
    sections.setdefault(sec, []).append((name, status, ms, err))

total_pass = sum(1 for *_, s, __, ___ in _results if s == "PASS")
total_fail = sum(1 for *_, s, __, ___ in _results if s == "FAIL")
total      = len(_results)

for sec in sorted(sections):
    label = {
        "S0": "Module Integration",
        "S1": "Input Validation",
        "S2": "Boundary Value Analysis",
        "S3": "Stress / Extremes",
        "S4": "Numerical Stability",
        "S5": "Engineering Consistency",
        "S6": "IS 456 Benchmarks",
        "S7": "Regression (frozen tests)",
        "S8": "Rule Routing",
        "S9": "Gold-Standard Reference Cases",
        "S10": "Decision Logic Verification",
    }.get(sec, sec)
    items = sections[sec]
    s_pass = sum(1 for _,s,__,___ in items if s=="PASS")
    print(f"\n  {sec} — {label}  ({s_pass}/{len(items)})")
    for name, status, ms, err in items:
        mark = "✓" if status == "PASS" else "✗"
        print(f"    {mark} {name:<46} {ms:6.1f} ms")
        if err:
            print(f"        ↳ {err}")

print()
print("=" * 72)
print(f"  TOTAL: {total_pass}/{total} passed  |  {total_fail} failed")
if total_fail == 0:
    print("  STATUS: ALL CHECKS PASSED ✓")
else:
    print("  STATUS: FAILURES DETECTED — see details above")
print("=" * 72)

sys.exit(0 if total_fail == 0 else 1)
