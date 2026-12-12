"""
tests/drawing/test_tk_canvas_renderer.py

Sprint 6 (UI Integration): tests for the Tkinter Canvas renderer and the
shared layout module it and svg_renderer.py both consume. Requires a
display (run under xvfb-run in headless environments).
"""

import tkinter as tk

import pytest

from beam_design import design_beam
from drawing.context_builder import build_beam_drawing_context
from drawing.layout import compute_beam_cross_section_layout
from drawing.svg_renderer import render_beam_cross_section
from drawing.tk_canvas_renderer import draw_beam_cross_section

SINGLY_INPUTS = {"b": 300, "D": 600, "cover": 25, "mainBarDia": 20,
                  "fck": 25, "fy": 415, "mu": 150, "vu": 180}
DOUBLY_INPUTS = {"b": 230, "D": 350, "cover": 25, "mainBarDia": 20,
                  "fck": 20, "fy": 415, "mu": 180}


@pytest.fixture
def tk_root():
    root = tk.Tk()
    yield root
    root.destroy()


def test_svg_renderer_reflects_v2_architecture():
    """Definition of Done: b/D/cover are not duplicated from the Results
    panel, and the drawing carries its own dimension lines instead."""
    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)
    svg = render_beam_cross_section(context)
    assert "b = 300 mm" not in svg
    assert "D = 600 mm" not in svg
    assert ">300<" in svg  # width dimension label
    assert ">600<" in svg  # depth dimension label
    assert result["recommended"]["notation"] in svg
    assert svg.count("<circle") == result["recommended"]["count"]


def test_canvas_renderer_draws_same_shape_count_as_svg(tk_root):
    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)

    svg = render_beam_cross_section(context)
    svg_shape_count = (
        svg.count("<rect") - 1  # minus the background rect (canvas has none)
        + svg.count("<circle")
        + svg.count("<line")
        + svg.count("<text")
    )

    canvas = tk.Canvas(tk_root)
    draw_beam_cross_section(canvas, context)
    canvas_item_count = len(canvas.find_all())

    assert canvas_item_count == svg_shape_count


def test_canvas_bars_sit_inside_stirrup(tk_root):
    """Same regression guard as Sprint 5's SVG test, now for the Canvas
    renderer — proving the shared layout.py fix applies to both."""
    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)
    layout = compute_beam_cross_section_layout(context)

    stirrup = next(s for s in layout["shapes"] if s["kind"] == "stirrup_outline")
    bars = [s for s in layout["shapes"] if s["kind"] == "bar"]
    assert bars
    stirrup_bottom = stirrup["y"] + stirrup["h"]
    for bar in bars:
        assert bar["cy"] + bar["r"] <= stirrup_bottom + 0.01

    canvas = tk.Canvas(tk_root)
    draw_beam_cross_section(canvas, context)  # must not raise


def test_canvas_renderer_handles_doubly_reinforced_case(tk_root):
    result = design_beam(DOUBLY_INPUTS)
    assert result["isDoubly"] is True
    assert result["compressionBars"]["fits"] is True
    assert result["compressionBars"]["layerCount"] == 1
    context = build_beam_drawing_context(DOUBLY_INPUTS, result)

    canvas = tk.Canvas(tk_root)
    draw_beam_cross_section(canvas, context)  # must not raise

    texts = [canvas.itemcget(i, "text") for i in canvas.find_all()
              if canvas.type(i) == "text"]
    # Phase 4: successfully-drawn reinforcement gets no explanatory
    # caption — only the As/As' labels and metadata strip communicate it.
    assert not any("\u26a0" in t for t in texts)
    assert any(t == "As" for t in texts)
    assert any(t == "As\u2032" for t in texts)
    # Tension row + verified compression row both drawn.
    ovals = [i for i in canvas.find_all() if canvas.type(i) == "oval"]
    top_count = result["compressionBars"]["layers"][0]["count"]
    assert len(ovals) == result["recommended"]["count"] + top_count


def test_canvas_renderer_clears_previous_drawing(tk_root):
    """Calling draw_beam_cross_section a second time must not accumulate
    shapes from the first call — the widget is reused, not recreated, by
    ui/drawing_panel.py."""
    result = design_beam(SINGLY_INPUTS)
    context = build_beam_drawing_context(SINGLY_INPUTS, result)
    canvas = tk.Canvas(tk_root)

    draw_beam_cross_section(canvas, context)
    first_count = len(canvas.find_all())
    draw_beam_cross_section(canvas, context)
    second_count = len(canvas.find_all())

    assert first_count == second_count
