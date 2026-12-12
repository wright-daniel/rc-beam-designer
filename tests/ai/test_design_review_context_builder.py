"""
tests/ai/test_design_review_context_builder.py

Unit tests for EC-002's Context Builder
(ai.capabilities.engineering_design_review.context_builder). Mirrors
tests/ai/test_context_builder.py's structure for EC-001, plus coverage
specific to EC-002's two-source (result + drawing) contract.
"""

import pytest

from beam_design import design_beam
from ai.capabilities.engineering_design_review.context_builder import (
    ContextBuilderError,
    build_context,
)

# A real, verified singly-reinforced result — used wherever the test only
# needs *a* valid (inputs, result) pair, not a specific verdict/shape.
BASE_INPUTS = {"b": 300, "D": 600, "cover": 40, "mainBarDia": 20,
               "fck": 25, "fy": 415, "mu": 90}
BASE_RESULT = design_beam(BASE_INPUTS)

# A real doubly-reinforced case whose compression steel needs two verified
# layers -- drawing/context_builder.py therefore omits top_bars (see its
# docstring), and drawing/metadata_builder.py raises the "Compression
# reinforcement not shown" warning. Confirmed via manual inspection: see
# module docstring below for the exact warning text this produces.
WARNING_INPUTS = {"b": 200, "D": 350, "cover": 25, "mainBarDia": 25,
                   "fck": 20, "fy": 415, "mu": 250, "vu": 150}
WARNING_RESULT = design_beam(WARNING_INPUTS)


def test_build_context_returns_only_allowed_fields():
    context = build_context(BASE_INPUTS, BASE_RESULT, "beam")

    assert set(context.keys()) == {
        "member_type", "verdict", "verdictReason", "verdictBreakdown",
        "summary", "designDriver", "criticalityRanking", "utilization",
        "recommended", "isDoubly", "section", "drawing",
    }
    assert context["member_type"] == "beam"
    assert set(context["section"].keys()) == {"b", "D", "cover"}
    assert set(context["drawing"].keys()) == {"metadata_lines", "warnings"}


def test_build_context_excludes_forbidden_fields():
    """Nothing beyond what's explicitly listed above should leak in --
    same discipline as EC-001's Context Builder (Sprint 1 test), applied
    to EC-002's larger field set."""
    context = build_context(BASE_INPUTS, BASE_RESULT, "beam")

    for forbidden in ("adequate", "nearMiss", "checks", "d", "muLim",
                      "compressionBars", "shear", "detailingSummary"):
        assert forbidden not in context


def test_build_context_rejects_unknown_member_type():
    with pytest.raises(ContextBuilderError):
        build_context(BASE_INPUTS, BASE_RESULT, "column")


@pytest.mark.parametrize("missing_field", [
    "verdict", "verdictReason", "verdictBreakdown", "summary",
    "designDriver", "criticalityRanking", "utilization", "recommended",
    "isDoubly",
])
def test_build_context_rejects_incomplete_result(missing_field):
    incomplete = dict(BASE_RESULT)
    del incomplete[missing_field]
    with pytest.raises(ContextBuilderError):
        build_context(BASE_INPUTS, incomplete, "beam")


def test_build_context_rejects_undrawable_result():
    """A result missing what drawing/context_builder.py needs (e.g.
    'asc') must fail loudly here too -- EC-002 cannot review a design it
    cannot get drawing metadata for."""
    incomplete = dict(BASE_RESULT)
    del incomplete["asc"]
    with pytest.raises(ContextBuilderError):
        build_context(BASE_INPUTS, incomplete, "beam")


def test_drawing_metadata_lines_match_the_actual_drawing_layout():
    """Regression guard against drift: the metadata lines in the EC-002
    context must be byte-for-byte the same strings the drawing itself
    renders (compute_beam_cross_section_layout's own 'metadata_line'
    shapes) -- not a re-derived or paraphrased version."""
    from drawing.context_builder import build_beam_drawing_context
    from drawing.layout import compute_beam_cross_section_layout

    context = build_context(BASE_INPUTS, BASE_RESULT, "beam")
    drawing_context = build_beam_drawing_context(BASE_INPUTS, BASE_RESULT)
    layout = compute_beam_cross_section_layout(drawing_context)
    expected = [s["text"] for s in layout["shapes"] if s["kind"] == "metadata_line"]

    assert context["drawing"]["metadata_lines"] == expected


def test_no_warnings_for_a_clean_case():
    context = build_context(BASE_INPUTS, BASE_RESULT, "beam")
    assert context["drawing"]["warnings"] == []


def test_warning_surfaces_for_unverified_compression_layout():
    context = build_context(WARNING_INPUTS, WARNING_RESULT, "beam")
    assert context["isDoubly"] is True
    assert len(context["drawing"]["warnings"]) == 1
    assert "not shown" in context["drawing"]["warnings"][0]
    # No "Top:" metadata line either -- the drawing genuinely omits the
    # compression row for this case (layerCount == 2), so the context
    # must not claim one exists.
    assert not any(line.startswith("Top:") for line in context["drawing"]["metadata_lines"])
