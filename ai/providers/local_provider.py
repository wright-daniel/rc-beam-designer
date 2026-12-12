"""
ai/providers/local_provider.py

LocalAIProvider — the "local" entry in the provider registry.

Sprint 1 note (read this before assuming it's a real model): this
implementation dispatches directly to each capability's fixed reasoning
template (see ai/capabilities/*/reasoning.py) rather than calling a real
local language model backend. That's a deliberate, documented Sprint 1
decision, not an oversight — see reasoning.py's module docstring for why.

It still fully satisfies the AIProvider contract: generate() never raises,
is_available()/health_check() behave exactly as a real backend's would.
A future version of this file can load a real llama.cpp or Ollama backend
behind the same interface without AIService, the registry, or any
capability needing to change.
"""

from __future__ import annotations

import time

from ai.exceptions import AIError
from ai.interfaces import AIRequest, AIResponse, AITask, ProviderHealth

_DISPATCH = {
    AITask.EXPLAIN_RESULT: "ai.capabilities.engineering_explanation.reasoning",
    AITask.DESIGN_REVIEW: "ai.capabilities.engineering_design_review.reasoning",
}

# Tasks whose reasoning module returns a dict of named sections (EC-002)
# rather than the (facts, interpretation) tuple EC-001 returns. Both
# shapes land on the same AIResponse (see ai/interfaces.py) — this set is
# just how generate() below knows which unpacking to use.
_SECTIONED_TASKS = {AITask.DESIGN_REVIEW}


class LocalAIProvider:
    name = "local"

    def is_available(self) -> bool:
        # Always available: no external backend to be missing in Sprint 1.
        # A real-model version of this method would check the model file /
        # local server is actually reachable.
        return True

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            available=True,
            detail=(
                "Sprint 1 stand-in: deterministic template renderer, "
                "not a real local model backend."
            ),
        )

    def generate(self, request: AIRequest) -> AIResponse:
        start = time.monotonic()
        module_path = _DISPATCH.get(request.task)
        if module_path is None:
            return AIResponse(
                success=False,
                provider_name=self.name,
                latency_s=time.monotonic() - start,
                error_message=f"Unsupported task: {request.task}",
            )

        try:
            import importlib

            reasoning = importlib.import_module(module_path)
            if request.task in _SECTIONED_TASKS:
                sections = reasoning.render(request.context)
            else:
                facts, interpretation = reasoning.render(request.context)
        except AIError as exc:
            return AIResponse(
                success=False,
                provider_name=self.name,
                latency_s=time.monotonic() - start,
                error_message=str(exc),
            )
        except Exception as exc:  # never let a rendering bug escape generate()
            return AIResponse(
                success=False,
                provider_name=self.name,
                latency_s=time.monotonic() - start,
                error_message=f"Unexpected error rendering explanation: {exc}",
            )

        if request.task in _SECTIONED_TASKS:
            return AIResponse(
                success=True,
                sections=sections,
                provider_name=self.name,
                latency_s=time.monotonic() - start,
            )

        return AIResponse(
            success=True,
            facts=facts,
            interpretation=interpretation,
            provider_name=self.name,
            latency_s=time.monotonic() - start,
        )
