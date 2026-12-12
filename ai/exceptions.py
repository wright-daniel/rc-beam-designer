"""ai/exceptions.py — AI-subsystem exception hierarchy.

These are raised inside providers and caught inside AIService. They must
never propagate past AIService.ask()/ask_async() into calling code (GUI or
otherwise) — see Engineering Decision Rule 9.
"""


class AIError(Exception):
    """Base class for every AI-subsystem error."""


class AIProviderUnavailableError(AIError):
    """The configured provider cannot currently service a request."""


class AITaskUnsupportedError(AIError):
    """The provider (or the member type in context) has no implementation
    for the requested AITask yet."""


class AIConfigError(AIError):
    """AISettings is missing or invalid in a way that prevents operation."""
