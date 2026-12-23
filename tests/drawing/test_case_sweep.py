"""
tests/drawing/test_case_sweep.py

Sprint 7 (Drawing T2): broad case sweep mirroring Sprint 4's approach for
EC-001 — attempt to break the Drawing capability across varied real
inputs before treating it as dependable. Purely additive.
"""

import pytest

from beam_design import design_beam
from drawing.context_builder import build_beam_drawing_context
from drawing.layout import compute_beam_cross_section_layout

REAL_CASES = {
    "min_reinforcement":  {"b": 300, "D": 600, "cover": 25, "mainBarDia": 12,
                            "fck": 25, "fy": 415, "mu": 30, "vu": 60},
    "max_congested_real":  {"b": 230, "D": 300, "cover": 25, "mainBarDia": 25,
                             "fck": 20, "fy": 415, "mu": 150, "vu": 150},
    "wide_shallow":       {"b": 800, "D": 300, "cover": 25, "mainBarDia": 16,
                            "fck": 25, "fy": 415, "mu": 120, "vu": 150},
    "narrow_deep":        {"b": 200, "D": 900, "cover": 25, "mainBarDia": 20,
                            "fck": 25, "fy": 415, "mu": 200, "vu": 150},
    "large_cover":        {"b": 300, "D": 600, "cover": 75, "mainBarDia": 20,
                            "fck": 25, "fy": 415, "mu": 150, "vu": 150},
    "small_cover":        {"b": 300, "D": 600, "cover": 15, "mainBarDia": 20,
                            "fck": 25, "fy": 415, "mu": 150, "vu": 150},
    "very_narrow":        {"b": 150, "D": 600, "cover": 25, "mainBarDia": 20,
                            "fck": 25, "fy": 415, "mu": 150, "vu": 150},
    "large_stirrup":      {"b": 300, "D": 600, "cover": 25, "mainBarDia": 20,
                            "fck": 25, "fy": 415, "mu": 150, "vu": 260},
    "big_bar_narrow":     {"b": 230, "D": 400, "cover": 25, "mainBarDia": 32,
                            "fck": 25, "fy": 415, "mu": 150, "vu": 150},
}


def _build_layout(inputs):
    result = design_beam(inputs)
    context = build_beam_drawing_context(inputs, result)
    layout = compute_beam_cross_section_layout(context)
    return result, layout


@pytest.mark.parametrize("name,inputs", REAL_CASES.items())
def test_bars_never_overlap_across_the_sweep(name, inputs):
    result, layout = _build_layout(inputs)
    bars = [s for s in layout["shapes"] if s["kind"] == "bar"]
    # Group by row (cy) first — Sprint 8 can draw two independent rows
    # (tension + verified compression) that sit at different heights and
    # must each be checked for overlap within their own row, not pooled
    # together by x-position alone.
    rows: dict[float, list] = {}
    for bar in bars:
        rows.setdefault(bar["cy"], []).append(bar)
    for cy, row_bars in rows.items():
        if len(row_bars) < 2:
            continue
        xs = sorted(b["cx"] for b in row_bars)
        r = row_bars[0]["r"]
        gaps = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
        assert all(g >= 2 * r - 0.01 for g in gaps), (
            f"{name}: bars overlap in row at cy={cy} (gaps={gaps}, need >= {2 * r})"
        )


@pytest.mark.parametrize("name,inputs", REAL_CASES.items())
def test_bar_count_always_matches_recommended(name, inputs):
    result, layout = _build_layout(inputs)
    bars = [s for s in layout["shapes"] if s["kind"] == "bar"]
    expected = result["recommended"]["count"]
    # Sprint 8: a doubly-reinforced case with a verified single-layer
    # compression arrangement also draws that row, on top of tension bars.
    if result["isDoubly"]:
        compression_bars = result.get("compressionBars") or {}
        if compression_bars.get("fits") and compression_bars.get("layerCount") == 1:
            expected += compression_bars["layers"][0]["count"]
    if result.get("sideFaceBars"):
        expected += 2 * result["sideFaceBars"]["perFace"]
    assert len(bars) == expected, name


@pytest.mark.parametrize("name,inputs", REAL_CASES.items())
def test_stirrup_never_has_non_positive_size(name, inputs):
    result, layout = _build_layout(inputs)
    stirrup = next((s for s in layout["shapes"] if s["kind"] == "stirrup_outline"), None)
    if stirrup is not None:
        assert stirrup["w"] > 0 and stirrup["h"] > 0, name


@pytest.mark.parametrize("name,inputs", REAL_CASES.items())
def test_bars_stay_within_stirrup_bounds_across_the_sweep(name, inputs):
    result, layout = _build_layout(inputs)
    stirrup = next((s for s in layout["shapes"] if s["kind"] == "stirrup_outline"), None)
    if stirrup is None:
        return
    for bar in [s for s in layout["shapes"] if s["kind"] == "bar"]:
        r = bar["r"]
        assert stirrup["x"] + r - 0.01 <= bar["cx"] <= stirrup["x"] + stirrup["w"] - r + 0.01, name
        assert stirrup["y"] + r - 0.01 <= bar["cy"] <= stirrup["y"] + stirrup["h"] - r + 0.01, name


def test_congestion_defect_found_and_fixed_synthetic_regression():
    """Regression pin for the real defect this sweep found: a synthetic
    but plausible congested case (10 bars @ 25mm in a 230mm-wide beam)
    used to draw overlapping circles. Confirmed fixed: bars are now
    clamped to non-overlapping spacing and flagged with an honest
    warning rather than silently drawn wrong."""
    context = {
        "b": 230, "D": 500, "cover": 25, "main_bar_dia": 16,
        "recommended": {"count": 10, "diameter": 25, "notation": "10-25\u00d8"},
        "shear": {"stirrupDia": 8, "notation": "test"},
        "is_doubly": False, "asc": 0, "top_bars": None,
    }
    layout = compute_beam_cross_section_layout(context)
    bars = [s for s in layout["shapes"] if s["kind"] == "bar"]
    xs = sorted(b["cx"] for b in bars)
    r = bars[0]["r"]
    gaps = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    assert all(g >= 2 * r - 0.01 for g in gaps), "Bars still overlap"

    warnings = [s for s in layout["shapes"] if s["kind"] == "warning"]
    assert warnings, "No honest warning was raised for a genuinely congested case"
    assert "congested" in warnings[0]["text"]


def test_uncongested_cases_do_not_raise_a_false_warning():
    """The fix must not become its own false positive — ordinary,
    well-fitting cases from the real sweep must never be flagged."""
    for name, inputs in REAL_CASES.items():
        _, layout = _build_layout(inputs)
        warnings = [s for s in layout["shapes"] if s["kind"] == "warning"]
        assert not warnings, f"{name}: unexpectedly flagged with a warning"
