"""
service/building_service.py

Whole-building loads, and a building described in words, as plain dicts for
the web page.
"""

from __future__ import annotations

from typing import Any

import building
import building_design
import fixes
import thrift
import impact
import soft_soil
import sketch
from service.beam_service import InputError, _first_per_field, clean


def building_response(request: dict[str, Any]) -> dict[str, Any]:
    return clean(building.loads(_checked(request)))


def _checked(request: dict[str, Any]) -> dict[str, Any]:
    errors = building.validate(request)
    if errors:
        raise InputError(_first_per_field(errors))
    return request


def design_response(request: dict[str, Any]) -> dict[str, Any]:
    """Every part designed. With "seconds", {"done": false} means: ask again to carry on."""
    seconds = request.pop("seconds", None)
    return clean(building_design.design(_checked(request), seconds))


def impact_response(request: dict[str, Any]) -> dict[str, Any]:
    """What an earthquake asks of each part, next to the building's own loads. {"done": false} means: ask again to carry on."""
    seconds = request.pop("seconds", None)
    b = _checked(request)
    done = building_design.design(b, seconds)
    return clean({"done": True, **impact.impact(b, done)} if done["done"] else done)


def soft_soil_response(request: dict[str, Any]) -> dict[str, Any]:
    """The earthquake with footings that turn and sink a little. {"done": false} means: ask again to carry on."""
    seconds = request.pop("seconds", None)
    b = _checked(request)
    done = building_design.design(b, seconds)
    return clean({"done": True, **soft_soil.look(b, done)} if done["done"] else done)


def fixes_response(request: dict[str, Any]) -> dict[str, Any]:
    """What is wrong and how to put it right. {"done": false} means: ask again to carry on."""
    seconds = request.pop("seconds", None)
    return clean(fixes.fixes(_checked(request), seconds))


def cheaper_response(request: dict[str, Any]) -> dict[str, Any]:
    """Versions that cost less, take less material or are easier to build, and still pass everything. {"done": false} means: ask again to carry on."""
    seconds, aim = request.pop("seconds", None), request.pop("aim", None) or "cost"
    return clean(thrift.cheaper(_checked(request), seconds, aim))


def rearrange_response(request: dict[str, Any]) -> dict[str, Any]:
    """The fields that set the columns out again on the same rooms, or null where that cannot be done."""
    spacing = request.pop("spacing", None) or "usual"
    return {"set": clean(fixes.rearranged(_checked(request), spacing))}


def rehouse_response(request: dict[str, Any]) -> dict[str, Any]:
    """The stairs, lifts and roof tanks of the plan "from", on the plan with the fields "to"."""
    old, to = _checked(request["from"]), request["to"]
    _checked({**old, **to, "stairs": [], "lifts": [], "tanks": []})
    return clean(fixes.rehoused(old, to, request.get("shift") or (0.0, 0.0)))


def columns_response(request: dict[str, Any]) -> list[dict[str, Any]]:
    """The numbers of columns the same rooms can stand on, each with a spacing for rearrange_response."""
    return fixes.column_choices(_checked(request))


def advice_response(request: dict[str, Any]) -> dict[str, Any]:
    return clean(building_design.advice(request["kind"], request["form"]))


def describe_response(request: dict[str, Any]) -> dict[str, Any]:
    return building.describe(str(request.get("text") or "")[:500])


def ideas_response(request: dict[str, Any]) -> list[dict[str, Any]]:
    return building.ideas(_checked(request))


def sketch_response(request: dict[str, Any]) -> dict[str, Any]:
    try:
        plans = request.get("plans") or [request["walls"]] * int(request["floors"])
        return sketch.structure(plans, request.get("spacing") or "usual")
    except sketch.SketchError as exc:
        raise InputError([{"field": "sketch", "message": str(exc), "marks": exc.marks, "storey": exc.storey}]) from exc
