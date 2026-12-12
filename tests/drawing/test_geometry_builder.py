"""
tests/drawing/test_geometry_builder.py

Beam Drawing Module v2 — unit tests for the geometry-only module.
No rendering, no text, no engineering result objects: pure numbers in,
pure numbers out.
"""

from drawing.geometry_builder import (
    calculate_bar_positions, compute_beam_geometry, compute_scale,
    DRAWING_REGION_W, DRAWING_REGION_H, MIN_SCALE, MAX_SCALE,
)


def test_calculate_bar_positions_equal_spacing_three_bars():
    positions, congested = calculate_bar_positions(
        beam_width_px=200, cover_px=10, stirrup_px=4, bar_dia_px=20,
        number_of_bars=3, y=150,
    )
    assert not congested
    xs = [p[0] for p in positions]
    gaps = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    assert abs(gaps[0] - gaps[1]) < 0.01, "spacing between bars must be equal"
    assert all(p[1] == 150 for p in positions), "all bars in a row share the same y"


def test_calculate_bar_positions_single_bar_is_centered():
    positions, congested = calculate_bar_positions(
        beam_width_px=200, cover_px=10, stirrup_px=4, bar_dia_px=20,
        number_of_bars=1, y=150,
    )
    assert not congested
    assert positions[0][0] == 100  # dead center of a 200px-wide beam


def test_calculate_bar_positions_flags_congestion_without_overlapping():
    positions, congested = calculate_bar_positions(
        beam_width_px=150, cover_px=25, stirrup_px=8, bar_dia_px=25,
        number_of_bars=8, y=100,
    )
    assert congested, "8 large bars in a 150px beam must be flagged congested"
    xs = sorted(p[0] for p in positions)
    r = positions[0][2]
    gaps = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    assert all(g >= 2 * r - 0.01 for g in gaps), "congested bars must still not overlap"


def test_top_row_uses_the_same_function_as_bottom_row():
    """Spec requirement: top and bottom rows must not have independently
    drifting spacing algorithms — same function, only y/count/diameter differ."""
    bottom, _ = calculate_bar_positions(230, 20, 8, 25, 3, y=300)
    top, _ = calculate_bar_positions(230, 20, 8, 25, 3, y=20)
    bottom_xs = [p[0] for p in bottom]
    top_xs = [p[0] for p in top]
    assert bottom_xs == top_xs, "x positions must be identical when width/cover/dia/count match"


def test_compute_scale_matches_the_min_formula():
    b, D = 230, 350
    expected = min(DRAWING_REGION_W / b, DRAWING_REGION_H / D)
    assert compute_scale(b, D) == max(MIN_SCALE, min(MAX_SCALE, expected))


def test_compute_scale_clamped_for_tiny_beam():
    # A tiny beam would otherwise blow the scale past reasonable bar sizes.
    assert compute_scale(50, 50) == MAX_SCALE


def test_compute_scale_clamped_for_huge_beam():
    assert compute_scale(3000, 3000) == MIN_SCALE


def test_compute_beam_geometry_bars_inside_stirrup_not_touching_it():
    geo = compute_beam_geometry(
        b=230, D=350, cover=25, stirrup_dia=8,
        bottom_count=3, bottom_dia=32, top_count=2, top_dia=32,
    )
    stirrup = geo["stirrup_rect"]
    for cx, cy, r in geo["bottom_bars"] + geo["top_bars"]:
        assert stirrup["x"] + r <= cx <= stirrup["x"] + stirrup["w"] - r
        assert stirrup["y"] + r <= cy <= stirrup["y"] + stirrup["h"] - r


def test_compute_beam_geometry_top_bars_empty_when_no_top_count():
    geo = compute_beam_geometry(
        b=300, D=600, cover=25, stirrup_dia=8,
        bottom_count=2, bottom_dia=20, top_count=None, top_dia=None,
    )
    assert geo["top_bars"] == []
    assert geo["top_congested"] is False


def test_compute_beam_geometry_no_stirrup_when_no_shear_data():
    geo = compute_beam_geometry(
        b=300, D=600, cover=25, stirrup_dia=None,
        bottom_count=2, bottom_dia=20, top_count=None, top_dia=None,
    )
    assert geo["stirrup_rect"] is None


def test_dimension_line_text_matches_actual_span_not_a_placeholder():
    geo = compute_beam_geometry(
        b=230, D=350, cover=25, stirrup_dia=8,
        bottom_count=3, bottom_dia=32, top_count=None, top_dia=None,
    )
    assert geo["dim_h"]["text"] == "230"
    assert geo["dim_v"]["text"] == "350"
