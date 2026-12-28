"""
browser/build_engine.py

Copies the design engine's files next to the in-browser build of the
web page (web: npm run build:browser), as engine/<path>.py plus
engine/files.json listing them. The page loads Pyodide from jsDelivr and
writes these files into it.

Usage: python browser/build_engine.py web/dist-browser
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Everything service/browser.py imports, directly or not. The PDF and Excel
# exports (reportlab, openpyxl) are made in the page instead, so
# reports/beam_pdf.py is left out.
FILES = [
    "bar_detail.py", "beam_analysis.py", "basis.py", "beam_design.py", "beam_loads.py", "bearing.py", "whole.py", "borehole.py", "ground_view.py", "ground_advice.py", "settle.py", "building.py", "building_design.py", "frame.py", "layout.py", "sketch.py", "code_limits.py", "column_design_rc.py", "column_section.py", "constants.py", "core_beams.py", "core_wall.py", "cuts.py", "bar_list.py", "crack_width.py", "database.py",
    "ductile_beam.py", "earthquake.py", "flanged_beam.py", "fixes.py", "thrift.py", "impact.py", "joints.py", "soft_soil.py", "footing_edge.py", "footing_pad.py", "footing_shared.py", "foundations.py", "gravity_wall.py", "counterfort_wall.py", "input_limits.json", "limits.py", "lift.py", "load_path.py", "pile_raft.py", "piles.py", "quantities.py", "raft.py", "reinforcement_optimizer.py", "retaining_wall.py", "schema.py", "shaking.py", "slab_panel.py", "suggestions.py", "stairs.py", "stand.py", "tank.py", "tie_beams.py", "torsion.py", "validation.py", "wind.py",
    "drawing/__init__.py", "drawing/column_footing.py", "drawing/context_builder.py", "drawing/geometry_builder.py",
    "drawing/layout.py", "drawing/metadata_builder.py", "drawing/retaining_wall.py", "drawing/wall_kinds.py", "drawing/slab_section.py", "drawing/svg_renderer.py",
    "engineering/__init__.py", "engineering/rules/__init__.py", "engineering/rules/beam_rules.py",
    "engineering/rules/column_rules.py", "engineering/rules/footing_rules.py",
    "engineering/rules/slab_rules.py",
    "reports/__init__.py", "reports/beam_bbs.py", "reports/beam_calc_steps.py", "reports/beam_learn.py",
    "reports/column_report.py", "reports/footing_report.py", "reports/slab_bbs.py", "reports/slab_calc_steps.py", "reports/wall_report.py",
    "service/__init__.py", "service/beam_service.py", "service/browser.py", "service/building_service.py", "service/column_footing_service.py", "service/slab_service.py", "service/wall_service.py",
    "ui/__init__.py", "ui/notes.py", "ui/recommendations.py",
]


def build(out: Path) -> None:
    dest = out / "engine"
    if dest.exists():
        shutil.rmtree(dest)
    for name in FILES:
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    (dest / "files.json").write_text(json.dumps(FILES), encoding="utf-8")
    size = sum((ROOT / n).stat().st_size for n in FILES)
    print(f"Engine copied to {dest}: {len(FILES)} files, {size / 1e3:.0f} kB")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(Path(sys.argv[1]).resolve())
