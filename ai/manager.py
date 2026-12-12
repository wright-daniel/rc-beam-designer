"""
ai/manager.py — AIService.

AIService is the ONLY object the rest of the application talks to. It knows
about AISettings and the ProviderRegistry; it does not know about Tkinter,
and it does not know about any engineering module.

ask() is safe by construction: it never raises AIError (or any provider
exception) to its caller. Any failure is caught, logged, and converted into
a fallback AIResponse — per Engineering Decision Rule 9.

ask_async() exists because Tkinter is not thread-safe: it runs ask() on a
worker thread and delivers the result back via `widget.after(0, ...)` when a
Tk widget is supplied, so the caller's callback always runs on the main
thread. If no widget is supplied (e.g. in tests or scripts), the callback
runs directly on the worker thread.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from ai.config import AISettings
from ai.interfaces import AIRequest, AIResponse
from ai.registry import ProviderRegistry, build_default_registry

logger = logging.getLogger("rcdesignsuite.ai")


class AIService:
    def __init__(
        self,
        settings: Optional[AISettings] = None,
        registry: Optional[ProviderRegistry] = None,
    ) -> None:
        self.settings = settings or AISettings()
        self.registry = registry or build_default_registry()

    def is_ready(self) -> bool:
        if not self.settings.enabled:
            return False
        try:
            provider = self.registry.create(self.settings.active_provider)
        except KeyError:
            return False
        return provider.is_available()

    def current_provider_name(self) -> str:
        return self.settings.active_provider

    def ask(self, request: AIRequest) -> AIResponse:
        """Blocking call. Never raises. Safe to call from a worker thread
        or directly from tests/scripts."""
        if not self.settings.enabled:
            return self._fallback("AI Assist is currently disabled.")

        try:
            provider = self.registry.create(self.settings.active_provider)
        except Exception as exc:
            logger.warning("Could not create provider '%s': %s",
                            self.settings.active_provider, exc)
            return self._fallback("AI provider is not configured correctly.")

        if not provider.is_available():
            logger.info("Provider '%s' reported unavailable; falling back.",
                         provider.name)
            return self._fallback("AI Explanation is currently unavailable.")

        try:
            response = provider.generate(request)
        except Exception as exc:
            # Providers are contractually not supposed to raise, but
            # AIService must survive it anyway.
            logger.error("Provider '%s' raised unexpectedly: %s", provider.name, exc)
            return self._fallback("AI Explanation is currently unavailable.")

        if not response.success:
            logger.info("Provider '%s' returned failure: %s",
                         provider.name, response.error_message)

        return response

    def ask_async(
        self,
        request: AIRequest,
        on_done: Callable[[AIResponse], None],
        widget=None,
    ) -> None:
        """Runs ask() on a worker thread. If `widget` is given (any object
        with a Tk-style `.after(ms, callback)` method), on_done is invoked
        on the main thread via widget.after(0, ...). Otherwise on_done runs
        directly on the worker thread (fine for tests/scripts, NOT fine for
        real Tkinter code touching widgets from on_done)."""

        def _worker():
            response = self.ask(request)
            if widget is not None:
                widget.after(0, lambda: on_done(response))
            else:
                on_done(response)

        threading.Thread(target=_worker, daemon=True).start()

    @staticmethod
    def _fallback(message: str) -> AIResponse:
        return AIResponse(success=False, provider_name="null", error_message=message)


_default_service: Optional[AIService] = None


def get_ai_service() -> AIService:
    """Shared singleton accessor for GUI use. Tests should construct their
    own AIService(...) directly rather than relying on this global."""
    global _default_service
    if _default_service is None:
        _default_service = AIService()
    return _default_service
