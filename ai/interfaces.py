"""
ai/interfaces.py — the contract every AI provider and capability agrees to.

This module never imports Tkinter, never imports an engineering module, and
never contains any AI logic itself. It only defines shapes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol


class AITask(Enum):
    """Closed set of engineering capabilities the AI subsystem supports.

    Sprint 1 implemented EXPLAIN_RESULT (Capability EC-001, "Engineering
    Explanation"). DESIGN_REVIEW (Capability EC-002, "Engineering Design
    Review") extends this: it reviews a completed, already-drawn design
    rather than explaining a single result in isolation. Do not add tasks
    here speculatively — a task is added only when its own Capability
    Specification exists and is approved (Engineering Decision Rule 6: no
    capability skips a spec).
    """

    EXPLAIN_RESULT = "explain_result"
    DESIGN_REVIEW = "design_review"


@dataclass(frozen=True)
class AIRequest:
    """A request to the AI subsystem.

    `context` must already be the OUTPUT of a capability's Context Builder
    — i.e. a small, explicit dict of already-verified fields — never a raw
    engineering result dict. See EC-001's "Inputs (Context Builder
    Contract)" section.
    """

    task: AITask
    context: dict[str, Any]
    request_id: str = ""


@dataclass(frozen=True)
class AIResponse:
    """What a provider hands back.

    `facts` and `interpretation` are kept as two separate strings — never
    merged into one blob — so the UI can render them as the two distinct
    layers required by EC-001's "Output Structure: Facts vs Interpretation".

    `sections` is the equivalent structured slot for EC-002: a dict keyed
    by section id ("overall_review", "structural_behaviour",
    "drawing_review", "code_compliance", "engineering_observations",
    "closing_summary" — see EC-002's "Engineering Review Structure").
    EC-001 responses leave it empty; EC-002 responses leave facts/
    interpretation empty. Each capability owns its own slot of this
    shared, additive shape rather than the two being merged or one being
    repurposed for the other.
    """

    success: bool
    facts: str = ""
    interpretation: str = ""
    sections: dict[str, str] = field(default_factory=dict)
    provider_name: str = ""
    latency_s: float = 0.0
    error_message: str = ""


@dataclass(frozen=True)
class ProviderHealth:
    available: bool
    detail: str = ""


class AIProvider(Protocol):
    """Structural interface every AI provider must satisfy.

    A provider transforms (AIRequest) -> (AIResponse) and nothing else. No
    provider may perform an engineering calculation, and no provider may
    raise out of generate() — failures are reported in-band via
    AIResponse(success=False, ...) so AIService's error handling is uniform
    regardless of which provider is active.
    """

    name: str

    def is_available(self) -> bool: ...

    def generate(self, request: AIRequest) -> AIResponse: ...

    def health_check(self) -> ProviderHealth: ...
