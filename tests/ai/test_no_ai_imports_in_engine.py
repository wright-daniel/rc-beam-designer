"""
tests/ai/test_no_ai_imports_in_engine.py

Enforces Engineering Principle 3 / the Constitution's core boundary: the
engineering engine must never depend on AI. This is an AST-based import
scan, not a grep, so it can't be fooled by a comment or a string that
happens to contain the word "ai".

If this test ever fails, the fix is to remove the import from the
engineering module — never to change this test.
"""

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

ENGINEERING_MODULES = [
    "beam_design.py",
    "column_design.py",
    "slab_design.py",
    "footing_design.py",
    "schema.py",
    "database.py",
    "constants.py",
    "validation.py",
    "reinforcement_optimizer.py",
]


def _imported_top_level_names(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("filename", ENGINEERING_MODULES)
def test_engineering_module_does_not_import_ai(filename):
    path = REPO_ROOT / filename
    if not path.exists():
        pytest.skip(f"{filename} not found in repo root (layout may have moved)")

    imported = _imported_top_level_names(path)
    assert "ai" not in imported, (
        f"{filename} imports the 'ai' package. The engineering engine must "
        f"never depend on AI (Constitution, Engineering Principle 3)."
    )


def test_column_slenderness_modules_do_not_import_ai():
    """column_slenderness*.py may be split across multiple files; check all
    of them by glob rather than a fixed filename."""
    matches = list(REPO_ROOT.glob("column_slenderness*.py"))
    if not matches:
        pytest.skip("No column_slenderness*.py files found in repo root")
    for path in matches:
        imported = _imported_top_level_names(path)
        assert "ai" not in imported, (
            f"{path.name} imports the 'ai' package, which is not allowed."
        )
