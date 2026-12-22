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

from service import beam_service


def design(beam_json: str) -> str:
    try:
        data = beam_service.design_response(json.loads(beam_json))
        return json.dumps({"ok": True, "data": data})
    except beam_service.InputError as exc:
        return json.dumps({"ok": False, "errors": exc.errors})
    except Exception:  # engine bug: show it instead of a silent failure
        traceback.print_exc()
        return json.dumps({"ok": False, "errors": [
            {"field": None, "message": "The design engine hit an internal error for this input."}]})
