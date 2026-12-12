"""
ai/providers/null_provider.py

NullAIProvider — the always-available, zero-dependency fallback.

AIService falls back to this whenever the configured provider is disabled,
unavailable, or fails. It never raises, never performs any computation, and
always reports itself as "available" (in the sense that it can always be
asked, even though its answer is "AI Explanation is unavailable").
"""

from __future__ import annotations

import time

from ai.interfaces import AIRequest, AIResponse, ProviderHealth


class NullAIProvider:
    name = "null"

    def is_available(self) -> bool:
        return True

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            available=True,
            detail="Null fallback provider — always available, produces no content.",
        )

    def generate(self, request: AIRequest) -> AIResponse:
        return AIResponse(
            success=False,
            provider_name=self.name,
            latency_s=0.0,
            error_message="AI Explanation is unavailable. See Settings \u2192 AI.",
        )
