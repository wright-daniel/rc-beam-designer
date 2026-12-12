import threading
import time

from ai.config import AISettings
from ai.interfaces import AIRequest, AIResponse, AITask, ProviderHealth
from ai.manager import AIService
from ai.registry import ProviderRegistry


class FakeAIProvider:
    """A minimal AIProvider used only in tests — no real model, fully
    deterministic. Any real provider must behave identically from
    AIService's point of view (see tests/ai/test_provider_contract.py)."""

    name = "fake"

    def __init__(self, available=True, response=None):
        self._available = available
        self._response = response or AIResponse(
            success=True, facts="fact", interpretation="meaning",
            provider_name="fake",
        )

    def is_available(self):
        return self._available

    def health_check(self):
        return ProviderHealth(available=self._available)

    def generate(self, request):
        return self._response


class RaisingProvider:
    name = "raising"

    def is_available(self):
        return True

    def health_check(self):
        return ProviderHealth(available=True)

    def generate(self, request):
        raise RuntimeError("boom")


def _registry_with(name, provider):
    registry = ProviderRegistry()
    registry.register(name, lambda: provider)
    return registry


def _request():
    return AIRequest(task=AITask.EXPLAIN_RESULT, context={"member_type": "beam"})


def test_ask_returns_provider_response_on_success():
    provider = FakeAIProvider()
    service = AIService(
        settings=AISettings(active_provider="fake"),
        registry=_registry_with("fake", provider),
    )
    response = service.ask(_request())
    assert response.success
    assert response.facts == "fact"
    assert response.interpretation == "meaning"


def test_ask_falls_back_when_disabled():
    service = AIService(
        settings=AISettings(enabled=False, active_provider="fake"),
        registry=_registry_with("fake", FakeAIProvider()),
    )
    response = service.ask(_request())
    assert not response.success
    assert "disabled" in response.error_message.lower()


def test_ask_falls_back_when_provider_unavailable():
    provider = FakeAIProvider(available=False)
    service = AIService(
        settings=AISettings(active_provider="fake"),
        registry=_registry_with("fake", provider),
    )
    response = service.ask(_request())
    assert not response.success
    assert "unavailable" in response.error_message.lower()


def test_ask_never_raises_when_provider_raises():
    service = AIService(
        settings=AISettings(active_provider="raising"),
        registry=_registry_with("raising", RaisingProvider()),
    )
    response = service.ask(_request())  # must not raise
    assert not response.success


def test_ask_falls_back_when_provider_not_registered():
    service = AIService(
        settings=AISettings(active_provider="does-not-exist"),
        registry=ProviderRegistry(),
    )
    response = service.ask(_request())
    assert not response.success


def test_ask_async_delivers_result_without_widget():
    provider = FakeAIProvider()
    service = AIService(
        settings=AISettings(active_provider="fake"),
        registry=_registry_with("fake", provider),
    )
    done = threading.Event()
    captured = {}

    def on_done(response):
        captured["response"] = response
        done.set()

    service.ask_async(_request(), on_done=on_done)
    assert done.wait(timeout=2.0)
    assert captured["response"].success


def test_ask_async_uses_widget_after_when_given():
    provider = FakeAIProvider()
    service = AIService(
        settings=AISettings(active_provider="fake"),
        registry=_registry_with("fake", provider),
    )

    calls = []

    class FakeWidget:
        def after(self, ms, callback):
            calls.append(ms)
            callback()  # simulate the Tk main loop invoking it

    done = threading.Event()

    def on_done(response):
        done.set()

    service.ask_async(_request(), on_done=on_done, widget=FakeWidget())
    assert done.wait(timeout=2.0)
    assert calls == [0]
