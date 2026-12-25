"""
service/browser.py

Entry point for the in-browser build, where the engine runs under Pyodide.
It takes and returns a JSON string so nothing Python-specific crosses into
the page. Errors come back as {"ok": false, "errors": [...]}, the same shape
the FastAPI server returns in a 422. The page makes the PDF and Excel files
itself from the design response.
"""

from __future__ import annotations

import json
import traceback

from service import beam_service, building_service, column_footing_service, slab_service, wall_service


def design(beam_json: str) -> str:
    return _reply(beam_service.design_response, beam_json)


def design_slab(slab_json: str) -> str:
    return _reply(slab_service.design_response, slab_json)


def design_column(column_json: str) -> str:
    return _reply(column_footing_service.column_response, column_json)


def design_footing(footing_json: str) -> str:
    return _reply(column_footing_service.footing_response, footing_json)


def design_wall(wall_json: str) -> str:
    return _reply(wall_service.wall_response, wall_json)


def compare_walls(wall_json: str) -> str:
    return _reply(wall_service.compare_response, wall_json)


def building_loads(building_json: str) -> str:
    return _reply(building_service.building_response, building_json)


def building_ideas(building_json: str) -> str:
    return _reply(building_service.ideas_response, building_json)


def design_building(building_json: str) -> str:
    return _reply(building_service.design_response, building_json)


def building_impact(building_json: str) -> str:
    return _reply(building_service.impact_response, building_json)


def building_soft_soil(building_json: str) -> str:
    return _reply(building_service.soft_soil_response, building_json)


def building_fixes(building_json: str) -> str:
    return _reply(building_service.fixes_response, building_json)


def building_cheaper(building_json: str) -> str:
    return _reply(building_service.cheaper_response, building_json)


def rearrange_building(building_json: str) -> str:
    return _reply(building_service.rearrange_response, building_json)


def rehouse(request_json: str) -> str:
    return _reply(building_service.rehouse_response, request_json)


def building_columns(building_json: str) -> str:
    return _reply(building_service.columns_response, building_json)


def part_advice(part_json: str) -> str:
    return _reply(building_service.advice_response, part_json)


def building_from_sketch(sketch_json: str) -> str:
    return _reply(building_service.sketch_response, sketch_json)


def describe_building(text_json: str) -> str:
    return _reply(building_service.describe_response, text_json)


def _reply(run, request: str) -> str:
    try:
        data = run(json.loads(request))
        return json.dumps({"ok": True, "data": data})
    except beam_service.InputError as exc:
        return json.dumps({"ok": False, "errors": exc.errors})
    except Exception:  # engine bug: show it instead of a silent failure
        traceback.print_exc()
        return json.dumps({"ok": False, "errors": [
            {"field": None, "message": "The design engine hit an internal error for this input."}]})
