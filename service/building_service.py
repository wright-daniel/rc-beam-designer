"""
service/building_service.py

Whole-building loads, and a building described in words, as plain dicts for
the web page.
"""

from __future__ import annotations

from typing import Any

import building
import sketch
from service.beam_service import InputError, _first_per_field, clean


def building_response(request: dict[str, Any]) -> dict[str, Any]:
    errors = building.validate(request)
    if errors:
        raise InputError(_first_per_field(errors))
    return clean(building.loads(request))


def describe_response(request: dict[str, Any]) -> dict[str, Any]:
    return building.describe(str(request.get("text") or "")[:500])


def ideas_response(request: dict[str, Any]) -> list[dict[str, Any]]:
    errors = building.validate(request)
    if errors:
        raise InputError(_first_per_field(errors))
    return building.ideas(request)


def sketch_response(request: dict[str, Any]) -> dict[str, Any]:
    try:
        return sketch.structure(request["walls"], int(request["floors"]))
    except sketch.SketchError as exc:
        raise InputError([{"field": "sketch", "message": str(exc)}]) from exc
