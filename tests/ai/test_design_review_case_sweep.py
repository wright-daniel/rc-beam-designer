"""
tests/ai/test_design_review_case_sweep.py

A broad sweep of real design_beam() results for EC-002, mirroring
tests/ai/test_case_sweep.py's approach for EC-001: attempt to break the
Engineering Design Review capability across varied real inputs (singly
and doubly reinforced, SAFE/UNSAFE/DETAILING REQUIRED, congested and
clean) before treating it as dependable.

Also the home for EC-002's own "Stage 7 — Validation" sweep: run real
cases through the AI and confirm no hallucinations, no recommendations,
no contradiction with the drawing, no contradiction with the engineering
results.
"""

import pytest

from beam_design import design_beam
from ai.capabilities.engineering_design_review.context_builder import build_context
from ai.capabilities.engineering_design_review.reasoning import render

FORBIDDEN_PHRASES = [
    "revise", "increase", "reduce spacing", "add reinforcement",
    "recommend", "redesign", "you should",
]

# Real design_beam() inputs chosen to vary verdict, singly/doubly, and
# drawing warnings -- verdicts/shapes confirmed by direct inspection, not
# assumed (see class docstrings on why each was picked).
CASES = {
    # UNSAFE, singly reinforced.
    "unsafe_min_reinforcement": {"b": 300, "D": 600, "cover": 25, "mainBarDia": 12,
                                  "fck": 25, "fy": 415, "mu": 30, "vu": 60},
    # DETAILING REQUIRED, singly reinforced, no drawing warnings.
    "detailing_wide_shallow": {"b": 800, "D": 300, "cover": 25, "mainBarDia": 16,
                                "fck": 25, "fy": 415, "mu": 120, "vu": 150},
    # DETAILING REQUIRED, doubly reinforced, single verified compression
    # layer (no drawing warning).
    "detailing_doubly_clean": {"b": 230, "D": 300, "cover": 25, "mainBarDia": 25,
                                "fck": 20, "fy": 415, "mu": 150, "vu": 150},
    # DETAILING REQUIRED, doubly reinforced, compression steel needs two
    # layers -> drawing omits it and raises a "not shown" warning.
    "detailing_doubly_unverified_compression": {
        # vu 100 (was 150): since the design is repeated at the real bar
        # depths, d is lower and 150 kN would fail shear outright.
        "b": 200, "D": 350, "cover": 25, "mainBarDia": 25,
        "fck": 20, "fy": 415, "mu": 250, "vu": 100,
    },
    # DETAILING REQUIRED, singly reinforced, narrow/deep proportions.
    "detailing_narrow_deep": {"b": 200, "D": 900, "cover": 25, "mainBarDia": 20,
                               "fck": 25, "fy": 415, "mu": 200, "vu": 150},
}


def _run(inputs):
    result = design_beam(inputs)
    context = build_context(inputs, result, "beam")
    sections = render(context)
    return result, context, sections


@pytest.mark.parametrize("name,inputs", CASES.items())
def test_sweep_contains_no_remediation_language(name, inputs):
    _, _, sections = _run(inputs)
    combined = " ".join(sections.values()).lower()
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in combined, f"'{phrase}' found for case '{name}'"


@pytest.mark.parametrize("name,inputs", CASES.items())
def test_sweep_every_case_has_all_six_nonempty_sections(name, inputs):
    _, _, sections = _run(inputs)
    assert set(sections.keys()) == {
        "overall_review", "structural_behaviour", "drawing_review",
        "code_compliance", "engineering_observations", "closing_summary",
    }
    for key, text in sections.items():
        assert text.strip(), f"{name}: section '{key}' is empty"


@pytest.mark.parametrize("name,inputs", CASES.items())
def test_sweep_overall_verdict_matches_engine_verdict(name, inputs):
    """No hallucinated verdict: the word stated in Overall Review must be
    the engine's own result['verdict'], not a paraphrase of it."""
    result, _, sections = _run(inputs)
    assert result["verdict"] in sections["overall_review"]
    assert result["verdict"] in sections["closing_summary"]


@pytest.mark.parametrize("name,inputs", CASES.items())
def test_sweep_code_compliance_never_invents_a_category(name, inputs):
    """Every category mentioned in Code Compliance must trace back to a
    real verdictBreakdown entry -- no category the engine never ran."""
    result, _, sections = _run(inputs)
    known_labels = {entry["label"] for entry in result["verdictBreakdown"]}
    for entry in result["verdictBreakdown"]:
        assert f"{entry['label']}: {entry['status']}" in sections["code_compliance"]
    # And nothing outside that set claims a status:
    for label in ("Serviceability", "Detailing (Effective Depth)"):
        if label not in known_labels:
            assert f"{label}:" not in sections["code_compliance"]


@pytest.mark.parametrize("name,inputs", CASES.items())
def test_sweep_drawing_review_never_contradicts_the_drawing(name, inputs):
    """Every metadata line and warning the drawing actually renders must
    appear verbatim in Drawing Review; nothing else about bar layout may
    be asserted there."""
    _, context, sections = _run(inputs)
    for line in context["drawing"]["metadata_lines"]:
        assert line in sections["drawing_review"], f"{name}: missing '{line}'"
    for warning in context["drawing"]["warnings"]:
        cleaned = warning.lstrip("\u26a0").strip()
        assert cleaned in sections["drawing_review"], f"{name}: missing warning"


@pytest.mark.parametrize("name,inputs", CASES.items())
def test_sweep_structural_behaviour_matches_is_doubly(name, inputs):
    result, _, sections = _run(inputs)
    text = sections["structural_behaviour"].lower()
    if result["isDoubly"]:
        assert "doubly reinforced" in text
    else:
        assert "singly reinforced" in text


def test_sweep_unverified_compression_case_flags_its_own_warning():
    """Regression pin for the one case in this sweep with a real drawing
    warning -- confirms the warning path is actually exercised, not just
    the no-warning path."""
    _, context, sections = _run(CASES["detailing_doubly_unverified_compression"])
    assert context["drawing"]["warnings"], "fixture no longer produces a warning"
    assert "not shown" in sections["drawing_review"].lower()


def test_sweep_engineering_files_untouched_by_this_capability():
    """Sanity check for EC-002's own Stage 8 regression requirement: this
    capability's context builder/reasoning must produce identical
    design_beam() results to calling it directly -- i.e. it never mutates
    the result dict it's given."""
    import copy

    inputs = CASES["detailing_doubly_unverified_compression"]
    result = design_beam(inputs)
    before = copy.deepcopy(result)
    build_context(inputs, result, "beam")
    assert result == before
