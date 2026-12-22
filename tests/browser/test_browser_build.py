"""The in-browser build: the engine files it ships are enough to run, and the
JSON bridge the page calls returns results and errors in the API's shape."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "browser"))

import build_engine  # noqa: E402

from service import browser  # noqa: E402

BEAM = {"b": 300, "D": 500, "cover": 25, "mainBarDia": 16, "fck": 25, "fy": 500, "span": 6,
        "supportType": "continuous", "supportWidth": 300, "ductile": True,
        "loads": {"dead": 15, "live": 10, "spanPosition": "end"}}


def test_shipped_files_are_enough_to_design(tmp_path):
    build_engine.build(tmp_path)
    engine = tmp_path / "engine"
    assert json.loads((engine / "files.json").read_text()) == build_engine.FILES
    script = (
        "import json, sys; sys.path.insert(0, sys.argv[1]);"
        "from service import browser;"
        "r = json.loads(browser.design(sys.argv[2]));"
        "assert r['ok'], r; print(r['data']['result']['verdict'])"
    )
    # -I: only the copied files are importable, not the repository
    out = subprocess.run([sys.executable, "-I", "-c", script, str(engine), json.dumps(BEAM)],
                         capture_output=True, text=True, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "SAFE"


def test_bridge_returns_design():
    reply = json.loads(browser.design(json.dumps(BEAM)))
    assert reply["ok"]
    assert reply["data"]["result"]["verdict"] == "SAFE"
    assert reply["data"]["bbs"]["rows"]
    assert reply["data"]["svg"].startswith("<svg")


def test_bridge_returns_field_errors():
    reply = json.loads(browser.design(json.dumps({**BEAM, "span": None})))
    assert reply == {"ok": False, "errors": [{"field": "span", "message": "Enter the span to design from loads."}]}
