"""
tests/ai/test_failing_design_explanation.py

Sprint 3 (Failure Case): stress-tests EC-001 against genuine UNSAFE
results. Purely additive — no existing test file was modified.

Two real findings came out of this sprint, and both are pinned here as
regression tests so they can't silently reappear:

  1. schema.py's frozen UNSAFE summary boilerplate ("Revise section
     geometry or reinforcement.") is a recommendation to change the
     design — it must never appear in EC-001's output.
  2. Classification-derived margin language ("comfortable margin") is
     incoherent when paired with an UNSAFE status — EC-001 must not use
     it there.
"""

from beam_design import design_beam
from column_design import design_column
from ai.capabilities.engineering_explanation.context_builder import build_context
from ai.capabilities.engineering_explanation.reasoning import render
from ai.interfaces import AIRequest, AITask
from ai.providers.local_provider import LocalAIProvider

FORBIDDEN_PHRASES = ["revise", "increase", "reduce spacing", "add reinforcement"]


def _genuinely_unsafe_column_result():
    # Deliberately overloaded: small section, large factored load.
    return design_column({
        "b": 230, "d": 230, "pu": 5000, "fck": 20, "fy": 415,
        "cover": 40, "barDia": 12, "tieDia": 8,
    })


def _genuinely_unsafe_beam_result():
    return design_beam({
        "b": 150, "D": 250, "cover": 25, "mainBarDia": 12,
        "fck": 20, "fy": 415, "mu": 220,
    })


def test_engine_actually_produces_unsafe_verdicts_for_these_inputs():
    """Guard against the test fixtures themselves silently becoming SAFE
    if the engine ever changes — these tests are only meaningful against
    a genuinely failing result."""
    assert _genuinely_unsafe_column_result()["verdict"] == "UNSAFE"
    assert _genuinely_unsafe_beam_result()["verdict"] == "UNSAFE"


def test_unsafe_column_explanation_contains_no_remediation_language():
    context = build_context(_genuinely_unsafe_column_result(), "column")
    facts, interpretation = render(context)
    combined = (facts + " " + interpretation).lower()
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in combined, f"Found forbidden phrase: '{phrase}'"


def test_unsafe_beam_explanation_contains_no_remediation_language():
    context = build_context(_genuinely_unsafe_beam_result(), "beam")
    facts, interpretation = render(context)
    combined = (facts + " " + interpretation).lower()
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in combined, f"Found forbidden phrase: '{phrase}'"


def test_unsafe_interpretation_does_not_claim_a_comfortable_margin():
    """Regression test for the coherence finding: an UNSAFE result must
    never be described with reassuring margin language."""
    context = build_context(_genuinely_unsafe_beam_result(), "beam")
    _, interpretation = render(context)
    assert "comfortable margin" not in interpretation.lower()
    assert "efficient" not in interpretation.lower()


def test_unsafe_explanation_still_names_the_governing_and_critical_check():
    """EC-001's Acceptance Test, applied to a failing case: the explanation
    must still let a reader identify what governed and what was most
    critical, even without remediation language."""
    result = _genuinely_unsafe_column_result()
    context = build_context(result, "column")
    facts, interpretation = render(context)
    driver_label = result["designDriver"]["label"]
    assert driver_label in facts
    assert driver_label in interpretation


def test_unsafe_result_through_full_pipeline_end_to_end():
    result = _genuinely_unsafe_beam_result()
    context = build_context(result, "beam")
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=context)
    response = LocalAIProvider().generate(request)

    assert response.success
    assert response.facts and response.interpretation
    combined = (response.facts + " " + response.interpretation).lower()
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in combined
