"""
reports/slab_bbs.py

Bar bending schedule for one slab panel, in the row format of
reports/beam_bbs.py, so the same table and Excel export show it.
"""

from __future__ import annotations

import math
from typing import Any

from constants import SUPPORT_BAR_EXTENSION
from reports.beam_bbs import unit_weight
from slab_panel import EDGE_COVER

EDGE_EXTENSION = 0.1  # x span, top bars at a discontinuous edge, Annex D-1.6


def build_slab_bbs(i: dict[str, Any], r: dict[str, Any], member: str = "S1") -> dict[str, Any]:
    ws = i.get("supportWidth") or 230
    lx, ly = i["lx"] * 1000, (i.get("ly") or 1.0) * 1000
    strips = {s["key"]: s for s in r["strips"]}
    rows: list[dict[str, Any]] = []

    def row(desc, shape, dims, dia, count, length, note):
        rows.append({"mark": f"{member}-{len(rows) + 1}", "description": desc, "shape": shape, "shapeDims": dims, "dia": dia,
                     "count": count, "cuttingLength": length, "note": note})

    def count(run, spacing):
        return math.floor(run / spacing) + 1

    def through(key, desc, length, run):
        s = strips[key]
        leg = 8 * s["dia"]
        straight = length + ws - 2 * EDGE_COVER
        row(desc, "L-bends both ends", f"{straight:.0f} straight + 2 x {leg} legs", s["dia"], count(run, s["spacing"]),
            straight + 2 * leg - 4 * s["dia"], f"@ {s['spacing']} c/c")

    def ties(over, run_width, length):
        """Bars that tie the top bars together."""
        s = strips.get("dist") or strips["longBottom" if over == "short" else "shortBottom"]
        area = math.pi / 4 * s["dia"] ** 2
        sp = min(math.floor(area * 1000 / r["astMin"] / 10) * 10, 450)
        n = count(run_width, sp)
        return s["dia"], n, length, sp

    if r["kind"] == "cantilever":
        s, dist = strips["top"], strips["dist"]
        behind = math.ceil(r["ld"] / 10) * 10
        straight = lx - EDGE_COVER + behind
        leg = i["D"] - 2 * i["cover"]
        row("Top main bars", "L-bend at the tip", f"{straight:.0f} straight + {leg:.0f} leg", s["dia"], count(ly, s["spacing"]),
            straight + leg - 2 * s["dia"], f"@ {s['spacing']} c/c, {behind} mm behind the support face")
        row("Distribution bars", "Straight", f"{ly - 2 * EDGE_COVER:.0f} straight", dist["dia"], count(lx, dist["spacing"]),
            ly - 2 * EDGE_COVER, f"@ {dist['spacing']} c/c, under the main bars")
    else:
        long_on, short_on = i.get("longEdges") or 0, i.get("shortEdges") or 0
        through("shortBottom", "Bottom bars, short span", lx, ly - ws)
        through("longBottom" if "longBottom" in strips else "dist", "Bottom bars, long span" if "longBottom" in strips else
                "Distribution bars, long way", ly, lx - ws)
        for key, edges, span, run, along in (("shortTop", long_on, lx, ly - ws, "short"), ("longTop", short_on, ly, lx - ws, "long")):
            if key in strips and edges:
                through = r.get("topThrough") == along
                s, piece = strips[key], 2 * (span - ws / 2 if through else SUPPORT_BAR_EXTENSION * span)
                row(f"Top bars over {'long' if along == 'short' else 'short'} edges", "Straight", f"{piece:.0f} straight", s["dia"],
                    edges * count(run, s["spacing"]), piece, f"@ {s['spacing']} c/c, {'right across this narrow slab, and as far past the beam' if through else '0.3 x span to each side'}")
                dia, n, length, sp = ties(along, piece, run + ws)
                row("Tie bars for those top bars", "Straight", f"{length:.0f} straight", dia, edges * n, length, f"@ {sp} c/c")
        for key, edges, span, run in (("shortEdgeTop", 2 - long_on, lx, ly - ws), ("longEdgeTop", 2 - short_on, ly, lx - ws)):
            if key in strips and edges:
                s = strips[key]
                straight = EDGE_EXTENSION * span + ws - EDGE_COVER
                leg = i["D"] - 2 * i["cover"]
                row(f"Top bars at free-ending {'long' if key == 'shortEdgeTop' else 'short'} edges", "L-bend at the edge",
                    f"{straight:.0f} straight + {leg:.0f} leg", s["dia"], edges * count(run, s["spacing"]),
                    straight + leg - 2 * s["dia"], f"@ {s['spacing']} c/c, 0.1 x span into the slab")
        cs = r.get("cornerSteel")
        for key in ("both", "one"):
            if cs and cs[key]:
                c, size = cs[key], cs["size"] * 1000
                row("Corner mesh, " + ("both edges end" if key == "both" else "one edge ends"), "Straight", f"{size:.0f} straight",
                    c["dia"], 4 * c["corners"] * count(size, c["spacing"]), size,
                    f"@ {c['spacing']} c/c each way, top and bottom, {c['corners']} corner(s)")

    for x in rows:
        x["totalLength"] = x["count"] * x["cuttingLength"] / 1000
        x["unitWeight"] = unit_weight(x["dia"])
        x["weight"] = x["totalLength"] * x["unitWeight"]
    by: dict[int, float] = {}
    for x in rows:
        by[x["dia"]] = by.get(x["dia"], 0.0) + x["weight"]
    total = sum(by.values())
    return {
        "member": member, "rows": rows, "totalWeight": total, "weightByDia": [{"dia": k, "weight": v} for k, v in sorted(by.items())],
        "assumptions": [
            f"Spans taken as centre to centre of supports; support width {ws:.0f} mm." if r["kind"] != "cantilever" else
            f"Width {ly / 1000:g} m" + ("." if i.get("ly") else ", as no length was given: multiply for the real length."),
            f"{EDGE_COVER} mm cover at bar ends; bend deduction 2 x dia per 90 deg bend.",
            "Top bars over a continuing edge are counted in full here; share them with the next slab when adding panels up.",
            "All bottom bars run the full span. Unit weight = dia^2 / 162.2 kg/m. Add wastage and laps.",
        ],
    }
