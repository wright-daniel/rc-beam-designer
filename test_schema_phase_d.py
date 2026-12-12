"""
test_schema_phase_d.py — Validation suite for Phase D: Common Output Schema.

Verifies that every module (Beam, Slab, Column, Footing) now produces the
six standard keys with the correct structure, and that no existing keys were
removed (backward compatibility).

Exits 0 if every check passes, 1 otherwise.
"""

import sys
import json
from beam_design    import design_beam
from column_design  import design_column
from slab_design    import design_slab
from footing_design import design_footing

_results = []


def check(name, condition, detail=""):
    _results.append((name, condition, detail))
    status = "PASS" if condition else "FAIL"
    print(f"  {status}  {name}" + (f"\n        → {detail}" if not condition else ""))
    return condition


# ---------------------------------------------------------------------------
# Sample inputs (one representative design per module)
# ---------------------------------------------------------------------------
BEAM_INPUT = dict(
    b=230, D=500, mu=80, vu=60, fck=25, fy=415, cover=25,
    span=4.0, supportType="simply_supported",
    mainBarDia=16, stirrupDia=8, stirrupLegs=2,
)

COLUMN_INPUT = dict(
    b=400, d=400, pu=1500, mu=60, fck=25, fy=415,
    cover=40, barDia=16, tieDia=8,
)

SLAB_INPUT = dict(
    lx=4.0, ly=5.5, slabDepth=150, fck=20, fy=415, cover=20,
    supportType="simply_supported", liveLoad=3.0, floorFinish=1.0,
    exposure="mild", fireRating=1.0, mainBarDia=10, distBarDia=8,
)

FOOTING_INPUT = dict(
    pu=2000, sbc=0.45, fck=20, fy=415, cover=50,
    barDia=12, columnB=400, columnD=400,
)

# ---------------------------------------------------------------------------
# Standard keys and their expected types
# ---------------------------------------------------------------------------
STANDARD_SCHEMA = {
    "utilization":       dict,
    "criticalityRanking": list,
    "designDriver":      dict,
    "recommended":       (dict, type(None)),   # may be None if optimizer found nothing
    "adequate":          list,
    "nearMiss":          list,
    "summary":           str,
}

# ---------------------------------------------------------------------------
# Backward-compat keys that must still be present in each module
# ---------------------------------------------------------------------------
MUST_KEEP = {
    "beam":    ["checks", "verdict", "verdictBreakdown", "verdictReason",
                "tensionBars", "detailingSummary", "momentUtilization"],
    "column":  ["checks", "verdict", "verdictBreakdown", "verdictReason",
                "barArrangementOptimizer", "optimizationAdvisor", "designDriver",
                "loadUtilization"],
    "slab":    ["checks", "verdict", "verdictBreakdown", "verdictReason",
                "detailingSummary", "mainSpacing", "distSpacing"],
    "footing": ["checks", "verdict", "verdictBreakdown", "verdictReason",
                "reinforcementOptimizer", "criticalityRanking", "utilization",
                "designDriver"],
}


def run_all(module_name, result):
    print(f"\n[{module_name.upper()} — Standard Schema]")

    # 1. Every standard key exists
    for key, expected_type in STANDARD_SCHEMA.items():
        present = key in result
        check(f"{module_name}::key_exists[{key}]", present,
              f"'{key}' missing from result")
        if present and result[key] is not None:
            if isinstance(expected_type, tuple):
                type_ok = isinstance(result[key], expected_type)
            else:
                type_ok = isinstance(result[key], expected_type)
            check(f"{module_name}::key_type[{key}]", type_ok,
                  f"expected {expected_type}, got {type(result[key])}")

    # 2. utilization — must have at least one entry with ratio, status, label
    util = result.get("utilization") or {}
    check(f"{module_name}::utilization_non_empty", len(util) > 0,
          "utilization dict is empty")
    for k, u in util.items():
        check(f"{module_name}::utilization_has_ratio[{k}]",
              isinstance(u.get("ratio"), (int, float)),
              f"ratio missing or non-numeric in utilization[{k}]")
        check(f"{module_name}::utilization_has_status[{k}]",
              u.get("status") in ("SAFE", "UNSAFE", "DETAILING REQUIRED"),
              f"invalid status in utilization[{k}]: {u.get('status')}")
        check(f"{module_name}::utilization_has_label[{k}]",
              isinstance(u.get("label"), str) and len(u.get("label", "")) > 0,
              f"label missing in utilization[{k}]")

    # 3. criticalityRanking — must be non-empty and sorted most-critical first
    ranking = result.get("criticalityRanking") or []
    check(f"{module_name}::criticalityRanking_non_empty", len(ranking) > 0,
          "criticalityRanking is empty")
    if len(ranking) > 1:
        status_rank = {"UNSAFE": 2, "DETAILING REQUIRED": 1, "SAFE": 0}
        for i in range(len(ranking) - 1):
            a = ranking[i]
            b = ranking[i + 1]
            a_key = (status_rank.get(a["status"], 0), a.get("ratio", 0))
            b_key = (status_rank.get(b["status"], 0), b.get("ratio", 0))
            check(f"{module_name}::criticalityRanking_sorted[{i}→{i+1}]",
                  a_key >= b_key,
                  f"rank {i} (sev={a['status']},r={a.get('ratio',0):.2f}) "
                  f"< rank {i+1} (sev={b['status']},r={b.get('ratio',0):.2f})")

    # 4. designDriver — must have key, label, status, marginRatio
    dd = result.get("designDriver") or {}
    for field in ("label", "status", "marginRatio"):
        check(f"{module_name}::designDriver_has_{field}",
              field in dd,
              f"designDriver missing '{field}'")
    if "status" in dd:
        check(f"{module_name}::designDriver_status_valid",
              dd["status"] in ("SAFE", "UNSAFE", "DETAILING REQUIRED"),
              f"invalid designDriver status: {dd.get('status')}")

    # 5. summary — must be a non-empty string and must reflect verdict
    summary = result.get("summary", "")
    verdict = result.get("verdict", "")
    check(f"{module_name}::summary_non_empty", len(summary) > 0)
    check(f"{module_name}::summary_reflects_verdict",
          verdict in summary,
          f"verdict '{verdict}' not mentioned in summary: '{summary}'")

    # 6. Backward compatibility — existing keys still present
    for key in MUST_KEEP.get(module_name, []):
        check(f"{module_name}::bc_key_preserved[{key}]",
              key in result,
              f"backward-compat key '{key}' was removed")


# ---------------------------------------------------------------------------
# Run all modules
# ---------------------------------------------------------------------------
beam_result    = design_beam(BEAM_INPUT)
column_result  = design_column(COLUMN_INPUT)
slab_result    = design_slab(SLAB_INPUT)
footing_result = design_footing(FOOTING_INPUT)

run_all("beam",    beam_result)
run_all("column",  column_result)
run_all("slab",    slab_result)
run_all("footing", footing_result)


# ---------------------------------------------------------------------------
# Cross-module consistency: the same key should work the same way
# ---------------------------------------------------------------------------
print("\n[CROSS-MODULE — Schema Consistency]")

modules = {
    "beam":    beam_result,
    "column":  column_result,
    "slab":    slab_result,
    "footing": footing_result,
}

for name, result in modules.items():
    # criticalityRanking[0].status must agree with the worst check status
    ranking = result.get("criticalityRanking") or []
    checks  = result.get("checks") or {}
    all_statuses = [
        c.get("status", "SAFE") if isinstance(c, dict) else "SAFE"
        for c in checks.values()
    ]
    status_rank = {"UNSAFE": 2, "DETAILING REQUIRED": 1, "SAFE": 0}
    worst_status = max(all_statuses, key=lambda s: status_rank.get(s, 0), default="SAFE")
    if ranking:
        check(f"CROSS::{name}::ranking_top_matches_worst_check",
              status_rank.get(ranking[0]["status"], 0) >= status_rank.get(worst_status, 0),
              f"ranking[0].status={ranking[0]['status']} but worst check={worst_status}")

    # designDriver.status must match or be dominated by criticalityRanking[0].status
    dd = result.get("designDriver") or {}
    if ranking and dd:
        check(f"CROSS::{name}::designDriver_status_matches_ranking_top",
              dd.get("status") == ranking[0].get("status"),
              f"designDriver.status={dd.get('status')} != ranking[0].status={ranking[0].get('status')}")


# ---------------------------------------------------------------------------
# Run the footing benchmark to confirm Phase D didn't break footing
# ---------------------------------------------------------------------------
print("\n[REGRESSION — Footing Benchmark after Phase D wiring]")
try:
    import benchmark_footing as bf
    results, gps = bf.run_suite()
    total_fail = sum(not r.passed for _, r in results)
    check("REGRESSION::footing_benchmark_clean", total_fail == 0,
          f"{total_fail} footing benchmark check(s) failed")
except Exception as e:
    check("REGRESSION::footing_benchmark_importable", False, str(e))


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
print("\n" + "=" * 70)
passed = sum(1 for _, ok, _ in _results if ok)
failed = sum(1 for _, ok, _ in _results if not ok)
print(f"PHASE D SCHEMA VALIDATION: {passed} passed, {failed} failed")
if failed == 0:
    print("STATUS = VERIFIED")
print("=" * 70)
sys.exit(0 if failed == 0 else 1)
