"""
limits.py

Sensible ranges for the numbers a person types in, kept in
input_limits.json so the page and the engine use the same ones. They catch
slips (a span in mm, a minus sign); the code's own rules are checked in the
design.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LIMITS: dict[str, dict[str, list]] = json.loads((Path(__file__).resolve().parent / "input_limits.json").read_text("utf-8"))


def range_errors(member: str, values: dict[str, Any], fields: dict[str, str] | None = None) -> list[dict[str, str]]:
    """fields maps a name in `values` to its name in the limits file, when
    only some of them are to be checked."""
    limits = LIMITS[member]
    errors = []
    for name, key in (fields or {k: k for k in limits}).items():
        value = values.get(name)
        if value is None or key not in limits:
            continue
        low, high, unit = limits[key]
        if not low <= value <= high:
            errors.append({"field": key, "message": f"Must be between {low:g} and {high:g} {unit}".strip()})
    return errors
