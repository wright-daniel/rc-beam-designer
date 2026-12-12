"""
test_schema_validation.py — Schema v1.0 structural validation.

Tests SHAPE, REQUIRED KEYS, and DATA TYPES for every module output.
Does not assert specific engineering values — that is the job of the
per-module benchmark suites (benchmark_footing.py, etc.).

Conforms to SCHEMA_SPEC.md §§1–15.

Exit 0 if all checks pass, 1 otherwise.
"""

import sys
import math
from beam_design    import design_beam
from column_design  import design_column
from slab_design    import design_slab
from footing_design import design_footing

# ---------------------------------------------------------------------------
# Lightweight check harness
# ---------------------------------------------------------------------------
_results = []


def check(name, condition, detail=""):
    _results.append((name, condition, detail))
    status = "PASS" if condition else "FAIL"
    line = f"  {status}  {name}"
    if not condition and detail:
        line += f"\n        → {detail}"
    print(line)
    return condition


# ---------------------------------------------------------------------------
# Design inputs — one representative per module (same as test_schema_phase_d)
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
# Frozen vocabularies (SCHEMA_SPEC.md §§6, 7, 10, 11)
# ---------------------------------------------------------------------------
VALID_STATUSES = {"SAFE", "DETAILING REQUIRED", "UNSAFE"}
VALID_CLASSIFICATIONS = {"Overdesigned", "Conservative", "Efficient", "Highly Utilized", "Near Limit"}
VALID_COMPARATORS = {"≤", "≥"}
VALID_VERDICTS = {"SAFE", "DETAILING REQUIRED", "UNSAFE"}

# Severity rank for sort-order assertions
_SEVERITY = {"UNSAFE": 2, "DETAILING REQUIRED": 1, "SAFE": 0}

# ---------------------------------------------------------------------------
# Backward-compat keys that must still survive standardize_result
# (SCHEMA_SPEC.md §13)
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

# Standard keys and their required Python types (SCHEMA_SPEC.md §1.2)
STANDARD_KEYS_TYPES = {
    "summary":           str,
    "checks":            dict,
    "utilization":       dict,
    "criticalityRanking": list,
    "designDriver":      (dict, type(None)),
    "recommended":       (dict, type(None)),
    "adequate":          list,
    "nearMiss":          list,
}

# ---------------------------------------------------------------------------
# Section helpers
# ---------------------------------------------------------------------------

def assert_check_entry(module, key, entry):
    """SCHEMA_SPEC.md §2 — CheckEntry shape."""
    prefix = f"{module}::checks[{key}]"
    if not isinstance(entry, dict):
        check(f"{prefix}::is_dict", False, f"type={type(entry)}")
        return
    # Required string fields
    for field in ("name", "shortName", "unit", "comparator"):
        check(f"{prefix}::{field}_is_str",
              isinstance(entry.get(field), str) and len(entry.get(field, "")) > 0,
              f"field '{field}' missing or empty")
    # Numeric required/provided
    for field in ("required", "provided"):
        check(f"{prefix}::{field}_is_numeric",
              isinstance(entry.get(field), (int, float)),
              f"field '{field}' = {entry.get(field)!r}")
    # Status
    check(f"{prefix}::status_in_vocabulary",
          entry.get("status") in VALID_STATUSES,
          f"status={entry.get('status')!r}")
    # Comparator
    check(f"{prefix}::comparator_in_vocabulary",
          entry.get("comparator") in VALID_COMPARATORS,
          f"comparator={entry.get('comparator')!r}")
    # note: None or non-empty str
    note = entry.get("note")
    check(f"{prefix}::note_type",
          note is None or (isinstance(note, str) and len(note) > 0),
          f"note={note!r} (must be None or non-empty str)")


def assert_utilization_entry(module, key, entry):
    """SCHEMA_SPEC.md §3 — UtilizationEntry shape."""
    prefix = f"{module}::utilization[{key}]"
    if not isinstance(entry, dict):
        check(f"{prefix}::is_dict", False, f"type={type(entry)}")
        return
    # ratio
    check(f"{prefix}::ratio_is_numeric",
          isinstance(entry.get("ratio"), (int, float)),
          f"ratio={entry.get('ratio')!r}")
    # percent
    check(f"{prefix}::percent_is_str",
          isinstance(entry.get("percent"), str) and entry.get("percent", "").endswith("%"),
          f"percent={entry.get('percent')!r}")
    # label
    check(f"{prefix}::label_is_str",
          isinstance(entry.get("label"), str) and len(entry.get("label", "")) > 0,
          f"label={entry.get('label')!r}")
    # status
    check(f"{prefix}::status_in_vocabulary",
          entry.get("status") in VALID_STATUSES,
          f"status={entry.get('status')!r}")
    # classification
    check(f"{prefix}::classification_in_vocabulary",
          entry.get("classification") in VALID_CLASSIFICATIONS,
          f"classification={entry.get('classification')!r}")


def assert_criticality_entry(module, idx, entry):
    """SCHEMA_SPEC.md §4 — CriticalityEntry shape."""
    prefix = f"{module}::criticalityRanking[{idx}]"
    if not isinstance(entry, dict):
        check(f"{prefix}::is_dict", False, f"type={type(entry)}")
        return
    check(f"{prefix}::label_is_str",
          isinstance(entry.get("label"), str) and len(entry.get("label", "")) > 0)
    check(f"{prefix}::ratio_is_numeric",
          isinstance(entry.get("ratio"), (int, float)))
    check(f"{prefix}::percent_is_str",
          isinstance(entry.get("percent"), str) and entry.get("percent", "").endswith("%"))
    check(f"{prefix}::status_in_vocabulary",
          entry.get("status") in VALID_STATUSES,
          f"status={entry.get('status')!r}")
    check(f"{prefix}::classification_in_vocabulary",
          entry.get("classification") in VALID_CLASSIFICATIONS,
          f"classification={entry.get('classification')!r}")


def assert_design_driver(module, dd):
    """SCHEMA_SPEC.md §5 — DesignDriverEntry shape."""
    prefix = f"{module}::designDriver"
    if dd is None:
        # None is permitted only when no check has a numeric required/provided pair
        # In normal operation all modules return a non-None designDriver
        check(f"{prefix}::not_none", False, "designDriver is None (unexpected for well-formed input)")
        return
    if not isinstance(dd, dict):
        check(f"{prefix}::is_dict", False, f"type={type(dd)}")
        return
    # key, label
    for field in ("key", "label"):
        check(f"{prefix}::{field}_is_str",
              isinstance(dd.get(field), str) and len(dd.get(field, "")) > 0,
              f"field '{field}'={dd.get(field)!r}")
    # status
    check(f"{prefix}::status_in_vocabulary",
          dd.get("status") in VALID_STATUSES,
          f"status={dd.get('status')!r}")
    # marginRatio
    check(f"{prefix}::marginRatio_is_numeric",
          isinstance(dd.get("marginRatio"), (int, float)),
          f"marginRatio={dd.get('marginRatio')!r}")


def assert_optimizer_entry(module, pool_name, idx, entry, ast_required=None):
    """SCHEMA_SPEC.md §6 — OptimizerEntry shape (Pool A)."""
    prefix = f"{module}::{pool_name}[{idx}]"
    if not isinstance(entry, dict):
        check(f"{prefix}::is_dict", False, f"type={type(entry)}")
        return
    # count
    check(f"{prefix}::count_is_int", isinstance(entry.get("count"), int),
          f"count={entry.get('count')!r}")
    check(f"{prefix}::count_ge_2", (entry.get("count") or 0) >= 2,
          f"count={entry.get('count')}")
    # diameter
    check(f"{prefix}::diameter_is_int", isinstance(entry.get("diameter"), int),
          f"diameter={entry.get('diameter')!r}")
    # totalArea
    check(f"{prefix}::totalArea_is_numeric",
          isinstance(entry.get("totalArea"), (int, float)),
          f"totalArea={entry.get('totalArea')!r}")
    # spacing
    check(f"{prefix}::spacing_is_numeric",
          isinstance(entry.get("spacing"), (int, float)),
          f"spacing={entry.get('spacing')!r}")
    # Adequacy invariant
    if ast_required is not None and entry.get("totalArea") is not None:
        check(f"{prefix}::adequate_meets_requirement",
              entry["totalArea"] >= ast_required - 1e-6,
              f"totalArea={entry['totalArea']:.1f} < astRequired={ast_required:.1f}")


def assert_near_miss_entry(module, idx, entry, ast_required=None):
    """SCHEMA_SPEC.md §7 — NearMissEntry shape (Pool B)."""
    prefix = f"{module}::nearMiss[{idx}]"
    if not isinstance(entry, dict):
        check(f"{prefix}::is_dict", False, f"type={type(entry)}")
        return
    # count, diameter (same as OptimizerEntry)
    check(f"{prefix}::count_is_int", isinstance(entry.get("count"), int))
    check(f"{prefix}::diameter_is_int", isinstance(entry.get("diameter"), int))
    check(f"{prefix}::totalArea_is_numeric",
          isinstance(entry.get("totalArea"), (int, float)))
    check(f"{prefix}::spacing_is_numeric",
          isinstance(entry.get("spacing"), (int, float)))
    # Extra required fields (SCHEMA_SPEC.md §7)
    for field in ("required", "provided", "shortfall"):
        check(f"{prefix}::{field}_present", field in entry,
              f"near-miss entry missing '{field}'")
        check(f"{prefix}::{field}_is_numeric",
              isinstance(entry.get(field), (int, float)),
              f"{field}={entry.get(field)!r}")
    # Arithmetic invariant: shortfall = required − provided
    req  = entry.get("required")
    prov = entry.get("provided")
    sf   = entry.get("shortfall")
    if all(isinstance(v, (int, float)) for v in (req, prov, sf)):
        check(f"{prefix}::shortfall_arithmetic",
              abs(sf - (req - prov)) < 1e-6,
              f"shortfall={sf} != required({req}) - provided({prov})")
        check(f"{prefix}::provided_lt_required",
              prov < req + 1e-6,
              f"provided={prov} should be < required={req}")
    # Pool B invariant: below astRequired
    if ast_required is not None and entry.get("totalArea") is not None:
        check(f"{prefix}::nearMiss_below_requirement",
              entry["totalArea"] < ast_required + 1e-6,
              f"totalArea={entry['totalArea']:.1f} should be < astRequired={ast_required:.1f}")


# ---------------------------------------------------------------------------
# Full per-module schema check
# ---------------------------------------------------------------------------

def validate_module(module_name, result):
    print(f"\n{'='*60}")
    print(f"  MODULE: {module_name.upper()}")
    print(f"{'='*60}")

    # ── §1.1 Module-native keys ────────────────────────────────────────────
    print(f"\n  [§1.1  Module-native keys]")

    check(f"{module_name}::verdict_present", "verdict" in result)
    check(f"{module_name}::verdict_in_vocabulary",
          result.get("verdict") in VALID_VERDICTS,
          f"verdict={result.get('verdict')!r}")

    check(f"{module_name}::verdictReason_is_str",
          isinstance(result.get("verdictReason"), str))

    check(f"{module_name}::verdictBreakdown_is_list",
          isinstance(result.get("verdictBreakdown"), list))
    for i, entry in enumerate(result.get("verdictBreakdown") or []):
        check(f"{module_name}::verdictBreakdown[{i}]::label_is_str",
              isinstance(entry.get("label"), str) and len(entry.get("label", "")) > 0)
        check(f"{module_name}::verdictBreakdown[{i}]::status_in_vocabulary",
              entry.get("status") in VALID_STATUSES,
              f"status={entry.get('status')!r}")

    # ── §1.2 Standard schema keys ──────────────────────────────────────────
    print(f"\n  [§1.2  Standard schema keys — presence & type]")

    for key, expected_type in STANDARD_KEYS_TYPES.items():
        present = key in result
        check(f"{module_name}::std_key_present[{key}]", present,
              f"'{key}' missing from result")
        if present:
            if isinstance(expected_type, tuple):
                type_ok = isinstance(result[key], expected_type)
            else:
                type_ok = isinstance(result[key], expected_type)
            check(f"{module_name}::std_key_type[{key}]", type_ok,
                  f"expected {expected_type}, got {type(result[key])}")

    # ── §2  CheckEntry shape ───────────────────────────────────────────────
    print(f"\n  [§2  checks — entry shape]")

    checks = result.get("checks") or {}
    check(f"{module_name}::checks_non_empty", len(checks) > 0)
    for key, entry in checks.items():
        assert_check_entry(module_name, key, entry)

    # ── §3  UtilizationEntry shape ─────────────────────────────────────────
    print(f"\n  [§3  utilization — entry shape]")

    utilization = result.get("utilization") or {}
    check(f"{module_name}::utilization_non_empty", len(utilization) > 0,
          "utilization dict is empty")
    for key, entry in utilization.items():
        assert_utilization_entry(module_name, key, entry)

    # ── §4  CriticalityRanking shape & sort order ──────────────────────────
    print(f"\n  [§4  criticalityRanking — shape & sort]")

    ranking = result.get("criticalityRanking") or []
    check(f"{module_name}::criticalityRanking_non_empty", len(ranking) > 0)
    for i, entry in enumerate(ranking):
        assert_criticality_entry(module_name, i, entry)
    # Sort-order: (severity DESC, ratio DESC)
    if len(ranking) > 1:
        for i in range(len(ranking) - 1):
            a, b_ = ranking[i], ranking[i + 1]
            a_key = (_SEVERITY.get(a.get("status"), 0), a.get("ratio", 0))
            b_key = (_SEVERITY.get(b_.get("status"), 0), b_.get("ratio", 0))
            check(f"{module_name}::criticalityRanking_sorted[{i}→{i+1}]",
                  a_key >= b_key,
                  f"rank {i} key={a_key} < rank {i+1} key={b_key}")

    # ── §5  DesignDriverEntry shape ────────────────────────────────────────
    print(f"\n  [§5  designDriver — shape]")

    dd = result.get("designDriver")
    assert_design_driver(module_name, dd)
    # Consistency: designDriver.label == criticalityRanking[0].label
    if dd and ranking:
        check(f"{module_name}::designDriver_label_matches_ranking",
              dd.get("label") == ranking[0].get("label"),
              f"dd.label={dd.get('label')!r} != ranking[0].label={ranking[0].get('label')!r}")
        check(f"{module_name}::designDriver_status_matches_ranking",
              dd.get("status") == ranking[0].get("status"),
              f"dd.status={dd.get('status')!r} != ranking[0].status={ranking[0].get('status')!r}")

    # ── §6  OptimizerEntry / Pool A ────────────────────────────────────────
    print(f"\n  [§6  adequate — Pool A shape & invariants]")

    adequate = result.get("adequate") or []
    check(f"{module_name}::adequate_le_10", len(adequate) <= 10,
          f"len(adequate)={len(adequate)}")
    # astRequired for invariant checks — pull from wherever the module stores it
    ast_req = None
    for opt_key in ("reinforcementOptimizer", "tensionBars"):
        opt = result.get(opt_key) or {}
        if "astRequired" in opt:
            ast_req = opt["astRequired"]
            break
    for i, entry in enumerate(adequate):
        assert_optimizer_entry(module_name, "adequate", i, entry, ast_req)
    # Recommended
    print(f"\n  [§6  recommended — shape & pool membership]")
    rec = result.get("recommended")
    if rec is not None:
        assert_optimizer_entry(module_name, "recommended", 0, rec, ast_req)
        # recommended must be adequate[0] (same object)
        if adequate:
            check(f"{module_name}::recommended_is_adequate[0]",
                  rec is adequate[0],
                  "recommended is not the same Python object as adequate[0]")
    # If adequate is non-empty, recommended must not be None
    if adequate:
        check(f"{module_name}::recommended_non_null_when_adequate_exists",
              rec is not None)
    # No duplicates in adequate pool
    if adequate:
        keys_adq = [(e.get("count"), e.get("diameter")) for e in adequate]
        check(f"{module_name}::adequate_no_duplicates",
              len(keys_adq) == len(set(keys_adq)),
              f"duplicates: {[k for k in keys_adq if keys_adq.count(k) > 1]}")

    # ── §7  NearMissEntry / Pool B ─────────────────────────────────────────
    print(f"\n  [§7  nearMiss — Pool B shape & invariants]")

    near_miss = result.get("nearMiss") or []
    check(f"{module_name}::nearMiss_le_5", len(near_miss) <= 5,
          f"len(nearMiss)={len(near_miss)}")
    for i, entry in enumerate(near_miss):
        assert_near_miss_entry(module_name, i, entry, ast_req)
    # Sorted by shortfall ASC
    if len(near_miss) > 1:
        shortfalls = [e.get("shortfall", 0) for e in near_miss]
        check(f"{module_name}::nearMiss_sorted_by_shortfall",
              shortfalls == sorted(shortfalls),
              f"shortfalls not ascending: {shortfalls}")
    # Pools disjoint
    keys_nm  = {(e.get("count"), e.get("diameter")) for e in near_miss}
    keys_adq_set = {(e.get("count"), e.get("diameter")) for e in adequate}
    overlap = keys_adq_set & keys_nm
    check(f"{module_name}::pools_disjoint", not overlap,
          f"overlap between adequate and nearMiss: {overlap}")

    # ── §9  Summary ────────────────────────────────────────────────────────
    print(f"\n  [§9  summary — content]")

    summary = result.get("summary", "")
    verdict = result.get("verdict", "")
    check(f"{module_name}::summary_non_empty", len(summary) > 0)
    check(f"{module_name}::summary_reflects_verdict",
          verdict in summary,
          f"verdict '{verdict}' not found in summary: '{summary}'")

    # ── §13  Backward-compat keys ──────────────────────────────────────────
    print(f"\n  [§13  backward-compat keys]")

    for key in MUST_KEEP.get(module_name, []):
        check(f"{module_name}::bc_key_present[{key}]",
              key in result,
              f"backward-compat key '{key}' was removed")

    # ── §3  Utilization label consistency with checks.shortName ───────────
    print(f"\n  [Cross: utilization.label vs checks.shortName]")

    for util_key, util_entry in (result.get("utilization") or {}).items():
        # A utilization key may be aliased (e.g. "flexure" maps to "Flexure");
        # verify it matches the shortName of the corresponding check if the
        # key names align directly.
        chk = checks.get(util_key)
        if chk:
            check(f"{module_name}::util_label_matches_shortName[{util_key}]",
                  util_entry.get("label") == chk.get("shortName"),
                  f"util label={util_entry.get('label')!r} != shortName={chk.get('shortName')!r}")


# ---------------------------------------------------------------------------
# Run all modules
# ---------------------------------------------------------------------------
print("\nBuilding module results...")
beam_result    = design_beam(BEAM_INPUT)
column_result  = design_column(COLUMN_INPUT)
slab_result    = design_slab(SLAB_INPUT)
footing_result = design_footing(FOOTING_INPUT)

validate_module("beam",    beam_result)
validate_module("column",  column_result)
validate_module("slab",    slab_result)
validate_module("footing", footing_result)


# ---------------------------------------------------------------------------
# Cross-module consistency (SCHEMA_SPEC.md §§4, 5, 10)
# ---------------------------------------------------------------------------
print(f"\n{'='*60}")
print("  CROSS-MODULE CONSISTENCY")
print(f"{'='*60}")

modules = {
    "beam":    beam_result,
    "column":  column_result,
    "slab":    slab_result,
    "footing": footing_result,
}

for name, result in modules.items():
    ranking = result.get("criticalityRanking") or []
    checks_d = result.get("checks") or {}

    # criticalityRanking[0].status must be >= worst check status
    all_statuses = [
        c.get("status", "SAFE") if isinstance(c, dict) else "SAFE"
        for c in checks_d.values()
    ]
    worst = max(all_statuses, key=lambda s: _SEVERITY.get(s, 0), default="SAFE")
    if ranking:
        check(f"CROSS::{name}::ranking_top_dominates_worst_check",
              _SEVERITY.get(ranking[0]["status"], 0) >= _SEVERITY.get(worst, 0),
              f"ranking[0].status={ranking[0]['status']} < worst_check={worst}")

    # verdict must be the worst check's status
    verdict = result.get("verdict", "")
    check(f"CROSS::{name}::verdict_matches_worst_check",
          verdict == worst,
          f"verdict={verdict!r} but worst check status={worst!r}")

    # All utilization entries: classification band correct
    for key, u in (result.get("utilization") or {}).items():
        ratio = u.get("ratio")
        cls   = u.get("classification")
        if isinstance(ratio, (int, float)) and cls:
            pct = ratio * 100
            if pct < 50:
                expected_cls = "Overdesigned"
            elif pct < 70:
                expected_cls = "Conservative"
            elif pct < 85:
                expected_cls = "Efficient"
            elif pct < 95:
                expected_cls = "Highly Utilized"
            else:
                expected_cls = "Near Limit"
            check(f"CROSS::{name}::utilization_band_correct[{key}]",
                  cls == expected_cls,
                  f"ratio={ratio:.3f} (pct={pct:.1f}%) → expected '{expected_cls}', got '{cls}'")


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
print(f"\n{'='*70}")
passed = sum(1 for _, ok, _ in _results if ok)
failed = sum(1 for _, ok, _ in _results if not ok)
total  = len(_results)
print(f"SCHEMA v1.0 VALIDATION: {passed}/{total} passed, {failed} failed")
if failed:
    print("\nFailed checks:")
    for name, ok, detail in _results:
        if not ok:
            print(f"  FAIL  {name}")
            if detail:
                print(f"        → {detail}")
else:
    print("STATUS = VERIFIED  ✓  Schema v1.0 frozen.")
print(f"{'='*70}")
sys.exit(0 if failed == 0 else 1)
