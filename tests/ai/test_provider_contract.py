"""
tests/ai/test_provider_contract.py

Any object claiming to implement AIProvider must pass this suite. Adding a
future provider (a real local model backend, or a v2 cloud provider) means
adding one entry to PROVIDERS below — not writing new tests.
"""

import pytest

from ai.interfaces import AIRequest, AITask
from ai.providers.local_provider import LocalAIProvider
from ai.providers.null_provider import NullAIProvider

PROVIDERS = [LocalAIProvider(), NullAIProvider()]

VALID_CONTEXT = {
    "member_type": "beam",
    "summary": "Beam design is SAFE.",
    "designDriver": {"key": "Flexure", "label": "Flexure", "status": "SAFE",
                      "marginRatio": -0.1},
    "utilization": {},
    "criticalityRanking": [{"label": "Flexure", "ratio": 0.8, "percent": "80%",
                             "status": "SAFE", "classification": "Efficient"}],
    "recommended": {"notation": "4-20\u00d8"},
}


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_generate_never_raises_on_valid_request(provider):
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=VALID_CONTEXT)
    response = provider.generate(request)  # must not raise
    assert response.provider_name == provider.name


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_generate_never_raises_on_garbage_context(provider):
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context={"member_type": "unknown"})
    response = provider.generate(request)  # must not raise even on bad input
    assert response.success in (True, False)


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_is_available_returns_bool(provider):
    assert isinstance(provider.is_available(), bool)


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda p: p.name)
def test_health_check_returns_provider_health(provider):
    health = provider.health_check()
    assert isinstance(health.available, bool)


def test_local_provider_succeeds_for_supported_beam_context():
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=VALID_CONTEXT)
    response = LocalAIProvider().generate(request)
    assert response.success
    assert response.facts
    assert response.interpretation
    # Facts and interpretation must be kept separate, never merged.
    assert response.facts != response.interpretation


def test_null_provider_always_reports_failure():
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=VALID_CONTEXT)
    response = NullAIProvider().generate(request)
    assert not response.success
    assert response.error_message
