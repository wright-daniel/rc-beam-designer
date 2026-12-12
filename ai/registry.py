"""
ai/registry.py — maps a provider name (string, from AISettings) to a
provider instance.

AIService never imports a concrete provider class by name — it only ever
asks this registry for "whatever settings.active_provider names". This is
the single mechanism that lets a future provider (e.g. a real local model
backend, or a v2 cloud provider) be added without changing AIService.
"""

from __future__ import annotations

from ai.interfaces import AIProvider


class ProviderRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, "callable[[], AIProvider]"] = {}

    def register(self, name: str, factory) -> None:
        self._factories[name] = factory

    def create(self, name: str) -> AIProvider:
        if name not in self._factories:
            raise KeyError(f"No AI provider registered under name '{name}'")
        return self._factories[name]()

    def available_names(self) -> list[str]:
        return sorted(self._factories.keys())


def build_default_registry() -> ProviderRegistry:
    """The only place that names concrete provider classes."""
    from ai.providers.local_provider import LocalAIProvider
    from ai.providers.null_provider import NullAIProvider

    registry = ProviderRegistry()
    registry.register("local", LocalAIProvider)
    registry.register("null", NullAIProvider)
    return registry
