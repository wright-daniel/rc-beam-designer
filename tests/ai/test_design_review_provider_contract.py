"""
tests/ai/test_design_review_provider_contract.py

Extends tests/ai/test_provider_contract.py's coverage to AITask.DESIGN_REVIEW
(EC-002) without touching that file -- same PROVIDERS list, same contract,
different task and a differently-shaped (sectioned) valid context.
"""

import pytest

from ai.interfaces import AIRequest, AITask
from ai.providers.local_provider import LocalAIProvider
from ai.providers.null_provider import NullAIProvider

PROVIDERS = [LocalAIProvider(), NullAIProvider()]

VALID_CONTEXT = {
    "member_type": "beam",
    "verdict": "SAFE",
    "verdictReason": "All strength and serviceability checks satisfied.",
    "verdictBreakdown": [{"label": "Flexural Capacity", "status": "SAFE"}],
    "summary": "Beam design is SAFE. Governing check: Flexure (SAFE, 20.0% from limit).",
    "designDriver": {"key": "Flexure", "label": "Flexure", "status": "SAFE", "marginRatio": -0.2},
    "criticalityRanking": [{"label": "Flexure", "ratio": 0.8, "percent": "80.0%",
                             "status": "SAFE", "classification": "Efficient"}],
    "utilization": {},
    "recommended": {"notation": "4-20\u00d8"},
    "isDoubly": False,
    "section": {"b": 300, "D": 600, "cover": 40},
    "drawing": {"metadata_lines": ["Bottom: 4-20\u00d8"], "warnings": []},
}


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_generate_never_raises_on_valid_request(provider):
    request = AIRequest(task=AITask.DESIGN_REVIEW, context=VALID_CONTEXT)
    response = provider.generate(request)  # must not raise
    assert response.provider_name == provider.name


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_generate_never_raises_on_garbage_context(provider):
    request = AIRequest(task=AITask.DESIGN_REVIEW, context={"member_type": "unknown"})
    response = provider.generate(request)  # must not raise even on bad input
    assert response.success in (True, False)


def test_local_provider_succeeds_and_returns_all_six_sections():
    request = AIRequest(task=AITask.DESIGN_REVIEW, context=VALID_CONTEXT)
    response = LocalAIProvider().generate(request)
    assert response.success
    assert response.provider_name == "local"
    assert set(response.sections.keys()) == {
        "overall_review", "structural_behaviour", "drawing_review",
        "code_compliance", "engineering_observations", "closing_summary",
    }
    for text in response.sections.values():
        assert text.strip()
    # This task's payload lives in `sections`, never in facts/interpretation:
    assert response.facts == ""
    assert response.interpretation == ""


def test_null_provider_always_reports_failure():
    request = AIRequest(task=AITask.DESIGN_REVIEW, context=VALID_CONTEXT)
    response = NullAIProvider().generate(request)
    assert not response.success
    assert response.error_message
    assert response.sections == {}


def test_explain_result_task_still_uses_facts_interpretation_not_sections():
    """Regression guard: adding the sectioned DESIGN_REVIEW task must not
    change EXPLAIN_RESULT's (facts, interpretation) output shape."""
    beam_context = {
        "member_type": "beam",
        "summary": "Beam design is SAFE.",
        "designDriver": {"key": "Flexure", "label": "Flexure", "status": "SAFE", "marginRatio": -0.1},
        "utilization": {},
        "criticalityRanking": [{"label": "Flexure", "ratio": 0.8, "percent": "80%",
                                 "status": "SAFE", "classification": "Efficient"}],
        "recommended": {"notation": "4-20\u00d8"},
    }
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=beam_context)
    response = LocalAIProvider().generate(request)
    assert response.success
    assert response.facts and response.interpretation
    assert response.sections == {}
