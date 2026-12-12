"""
ai/config.py — AISettings for Sprint 1.

Deliberately minimal per Engineering Decision Rule 3 and 4: settings
persistence, schema migration, and environment-variable layering were all
explicitly postponed (see the AI architecture document, section on
"Simplify Aggressively"). This is an in-memory dataclass with sane
defaults; nothing here reads or writes a file. That's added only when a
real need for persisted settings shows up.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AISettings:
    enabled: bool = True
    active_provider: str = "local"
    timeout_s: float = 5.0  # matches EC-001's Success Criteria response bound
