"""
tests/drawing/test_beam_cross_section.py

Beam Drawing Module v2 — integration tests for the full
context_builder -> layout -> svg_renderer pipeline. Unit-level geometry
and metadata coverage lives in test_geometry_builder.py and
test_metadata_builder.py; these tests check the pieces actually
compose correctly end to end, using real design_beam() results.
"""

import re

import pytest

from beam_design import design_beam
from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.layout import compute_beam_cross_section_layout
from drawing.svg_renderer import render_beam_cross_section

SINGLY_INPUTS = {"b": 300, "D": 600, "cover": 25, "mainBarDia": 20,
                  "fck": 25, "fy": 415, "mu": 150, "vu": 180}
DOUBLY_INPUTS = {"b": 230, "D": 350, "cover": 25, "mainBarDia": 20,
                  "fck": 20, "fy": 415, "mu": 180}
NO_SHEAR_INPUTS = {"b": 300, "D": 600, "cover": 25, "mainBarDia": 20,
                    "fck": 25, "fy": 415, "mu": 150}


def test_missing_input_field_raises_context_error():
    with pytest.raises(DrawingContextError):
        build_beam_drawing_context({"b": 300}, design_beam(SINGLY_INPUTS))


def test_singly_reinforced_draws_only_bottom_bars():
    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)
    svg = render_beam_cross_section(context)
    assert result["recommended"]["notation"] in svg
    circle_count = len(re.findall(r"<circle", svg))
    assert circle_count == result["recommended"]["count"]


def test_no_shear_data_skips_stirrup_but_still_draws():
    result = design_beam(NO_SHEAR_INPUTS)
    context = build_beam_drawing_context(NO_SHEAR_INPUTS, result)
    layout = compute_beam_cross_section_layout(context)
    assert not any(s["kind"] == "stirrup_outline" for s in layout["shapes"])
    assert any(s["kind"] == "outline" for s in layout["shapes"])


def test_doubly_reinforced_draws_verified_compression_bars_schematically():
    """When the engine verifies a constructible single-layer compression
    arrangement, the renderer draws it — same discipline as the tension
    row (exact verified count/diameter/position), no fabricated detailing
    (no invented staggering/hooks/bends/anchorage)."""
    result = design_beam(DOUBLY_INPUTS)
    assert result["isDoubly"] is True
    assert result["compressionBars"]["fits"] is True
    assert result["compressionBars"]["layerCount"] == 1

    context = build_beam_drawing_context(DOUBLY_INPUTS, result)
    svg = render_beam_cross_section(context)

    assert result["compressionBars"]["notation"] in svg
    # Phase 4: successfully-drawn reinforcement gets no explanatory
    # caption/warning — only the metadata strip communicates it.
    assert "\u26a0" not in svg
    circle_count = len(re.findall(r"<circle", svg))
    top_count = result["compressionBars"]["layers"][0]["count"]
    assert circle_count == result["recommended"]["count"] + top_count
    # As/As' labels (Phase 3) appear whenever their row is drawn.
    assert "As" in svg
    assert "As\u2032" in svg


def test_doubly_reinforced_multilayer_compression_gets_honest_warning_not_invented_bars():
    """When the verified compression arrangement needs more than one
    layer, this capability does not attempt to lay out staggered layers
    (inventing geometry never verified) — falls back to a warning line
    (not a drawn row) instead."""
    multilayer_inputs = {"b": 200, "D": 300, "cover": 25, "mainBarDia": 32,
                          "fck": 20, "fy": 415, "mu": 250}
    result = design_beam(multilayer_inputs)
    assert result["isDoubly"] is True
    assert result["compressionBars"]["fits"] is True
    assert result["compressionBars"]["layerCount"] > 1

    context = build_beam_drawing_context(multilayer_inputs, result)
    svg = render_beam_cross_section(context)

    assert "Compression reinforcement not shown" in svg
    assert f"{result['asc']:.0f}" in svg
    circle_count = len(re.findall(r"<circle", svg))
    assert circle_count == result["recommended"]["count"]
    assert "As\u2032" not in svg, "no compression row drawn -> no As' label"


def test_doubly_reinforced_no_fit_gets_honest_warning_not_invented_bars():
    """Built as a direct context (rather than searching for real
    design_beam() inputs that reproduce it) since a doubly-reinforced
    beam where the tension row fits but the much smaller compression row
    doesn't is not a realistic combination the engine actually produces."""
    context = {
        "b": 230, "D": 350, "cover": 25, "main_bar_dia": 20,
        "recommended": {"count": 3, "diameter": 32, "notation": "3-32\u00d8"},
        "shear": None,
        "is_doubly": True, "asc": 1258.6,
        "top_bars": None,
    }
    svg = render_beam_cross_section(context)

    assert "Compression reinforcement not shown" in svg
    assert "1259" in svg
    circle_count = len(re.findall(r"<circle", svg))
    assert circle_count == context["recommended"]["count"]


def test_dimension_lines_show_actual_b_and_d_not_placeholder():
    result = design_beam(DOUBLY_INPUTS)
    context = build_beam_drawing_context(DOUBLY_INPUTS, result)
    svg = render_beam_cross_section(context)
    assert ">230<" in svg
    assert ">350<" in svg


def test_metadata_strip_never_repeats_b_d_cover():
    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)
    svg = render_beam_cross_section(context)
    for forbidden in ("b = 300", "D = 600", "cover = 25"):
        assert forbidden not in svg


def test_section_auto_scales_to_fill_the_target_drawing_region():
    """Phase 8 Definition of Done: for an ordinary beam (not tiny/huge
    enough to hit the MIN/MAX_SCALE clamp), auto-scaling must actually
    saturate the target drawing region in at least one dimension — that's
    what makes the section the dominant element, not a canvas-area ratio
    (which is muddied by the dimension lines/metadata/warnings chrome
    that necessarily surrounds the section)."""
    from drawing.geometry_builder import DRAWING_REGION_W, DRAWING_REGION_H

    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)
    layout = compute_beam_cross_section_layout(context)
    assert (
        abs(layout["bw"] - DRAWING_REGION_W) < 1 or
        abs(layout["bh"] - DRAWING_REGION_H) < 1
    ), "beam does not fill either dimension of the target drawing region"
