"""
test_optimizer_v2.py — Validation suite for Optimizer V2 (Phase C).

Verifies each Phase C guarantee independently:
  C1  — Combination validation (spacing bounds, constructibility)
  C2  — Deduplication (no duplicate (count, diameter) pairs in output)
  C3  — Engineering ranking (fewest bars → largest spacing → least excess)
  C4  — Near-Miss category (required / provided / shortfall fields present)
  BC  — Backward compatibility (old field names still work)
  INV — Invariants that must hold across all outputs

Exits 0 if every check passes, 1 otherwise.
"""

import sys
import math
from reinforcement_optimizer import optimize_reinforcement

PASS = True
FAIL = False

_results = []


def check(name, condition, detail=""):
    _results.append((name, condition, detail))
    status = "PASS" if condition else "FAIL"
    print(f"  {status}  {name}" + (f"\n        {detail}" if not condition else ""))
    return condition


# ---------------------------------------------------------------------------
# Helper: call with a known ast_required/max_spacing/width
# ---------------------------------------------------------------------------
def run(ast_required, max_spacing, width):
    return optimize_reinforcement(ast_required, max_spacing, width)


# ===========================================================================
# C1 — Combination validation
# ===========================================================================
print("\n[C1 — Combination Validation]")

# Every combo in adequate and nearMiss must satisfy spacing constraints
r = run(ast_required=1200.0, max_spacing=300, width=2.5)
all_combos = r["adequate"] + r["nearMiss"]
for c in all_combos:
    check(
        f"C1::spacing_in_bounds({c['count']}Y{c['diameter']})",
        50 <= c["spacing"] <= 300,
        f"spacing={c['spacing']} not in [50, 300]",
    )

# No combo with spacing < 50 mm should appear anywhere
has_too_tight = any(c["spacing"] < 50 for c in all_combos)
check("C1::no_tight_spacing_anywhere", not has_too_tight,
      "found spacing < 50 mm in output")

# No combo with spacing > max_spacing should appear
has_too_wide = any(c["spacing"] > 300 for c in all_combos)
check("C1::no_spacing_exceeds_max", not has_too_wide,
      "found spacing > max_spacing in output")

# Count always >= 2
has_single_bar = any(c["count"] < 2 for c in all_combos)
check("C1::count_always_ge_2", not has_single_bar,
      "found count < 2 in output")


# ===========================================================================
# C2 — Deduplication
# ===========================================================================
print("\n[C2 — Deduplication]")

r = run(ast_required=1500.0, max_spacing=300, width=3.0)
all_combos = r["adequate"] + r["nearMiss"]
keys = [(c["count"], c["diameter"]) for c in all_combos]
check("C2::no_duplicate_arrangements", len(keys) == len(set(keys)),
      f"duplicates found: {[k for k in keys if keys.count(k) > 1]}")

# Also check just the adequate pool
adq_keys = [(c["count"], c["diameter"]) for c in r["adequate"]]
check("C2::adequate_pool_no_duplicates", len(adq_keys) == len(set(adq_keys)),
      "duplicate (count, diameter) in adequate pool")


# ===========================================================================
# C3 — Engineering ranking
# ===========================================================================
print("\n[C3 — Engineering Ranking]")

r = run(ast_required=800.0, max_spacing=300, width=2.0)
adq = r["adequate"]

# Rank 1 must have fewest bars among all adequate
if adq:
    min_bars_in_pool = min(c["count"] for c in adq)
    check("C3::top_has_fewest_bars",
          adq[0]["count"] == min_bars_in_pool,
          f"top count={adq[0]['count']} but min in pool={min_bars_in_pool}")

    # Among ties on count, rank 1 must have largest spacing
    tied_on_count = [c for c in adq if c["count"] == adq[0]["count"]]
    max_spacing_in_tie = max(c["spacing"] for c in tied_on_count)
    check("C3::top_has_largest_spacing_in_count_tie",
          adq[0]["spacing"] == max_spacing_in_tie,
          f"top spacing={adq[0]['spacing']} but max for same count={max_spacing_in_tie}")

    # Among further ties on (count, spacing), top must have least excess
    tied_on_count_spacing = [
        c for c in adq
        if c["count"] == adq[0]["count"] and c["spacing"] == adq[0]["spacing"]
    ]
    min_excess = min(c["totalArea"] - r["astRequired"] for c in tied_on_count_spacing)
    check("C3::top_has_least_excess_in_full_tie",
          abs((adq[0]["totalArea"] - r["astRequired"]) - min_excess) < 1e-6,
          f"top excess={adq[0]['totalArea'] - r['astRequired']:.1f} but min in tie={min_excess:.1f}")

# Monotonicity: the adequate list should be sorted by (count, -spacing, excess)
if len(adq) > 1:
    sort_keys = [(c["count"], -c["spacing"], c["totalArea"] - r["astRequired"]) for c in adq]
    check("C3::adequate_list_sorted",
          sort_keys == sorted(sort_keys),
          f"adequate list not in (count, -spacing, excess) order")

# Concrete example: for a small ast with many choices, 2 bars should be
# recommended if 2 bars of any diameter can meet the demand with valid spacing.
r_small = run(ast_required=400.0, max_spacing=300, width=2.0)
if r_small["adequate"]:
    min_count_available = min(c["count"] for c in r_small["adequate"])
    rec_count = r_small["recommended"]["count"]
    check("C3::recommended_uses_fewest_bars",
          rec_count == min_count_available,
          f"recommended count={rec_count} but pool has count={min_count_available}")


# ===========================================================================
# C4 — Near-Miss category
# ===========================================================================
print("\n[C4 — Near-Miss Category]")

# Force a scenario where pool A is empty: tiny width, huge ast
r_nm = run(ast_required=50000.0, max_spacing=100, width=0.3)
nm = r_nm["nearMiss"]

if nm:
    for entry in nm:
        check(f"C4::has_required({entry['count']}Y{entry['diameter']})",
              "required" in entry,
              "missing 'required' field")
        check(f"C4::has_provided({entry['count']}Y{entry['diameter']})",
              "provided" in entry,
              "missing 'provided' field")
        check(f"C4::has_shortfall({entry['count']}Y{entry['diameter']})",
              "shortfall" in entry,
              "missing 'shortfall' field")
        # shortfall arithmetic must be consistent
        check(f"C4::shortfall_arithmetic({entry['count']}Y{entry['diameter']})",
              abs(entry["shortfall"] - (entry["required"] - entry["provided"])) < 1e-6,
              f"shortfall mismatch: {entry['shortfall']} != {entry['required']} - {entry['provided']}")
        # provided must be < required in near-miss
        check(f"C4::provided_lt_required({entry['count']}Y{entry['diameter']})",
              entry["provided"] < entry["required"],
              f"nearMiss entry has provided={entry['provided']} >= required={entry['required']}")

    # near-miss pool sorted by shortfall ascending
    shortfalls = [e["shortfall"] for e in nm]
    check("C4::nearMiss_sorted_by_shortfall",
          shortfalls == sorted(shortfalls),
          f"nearMiss not sorted by shortfall: {shortfalls}")

check("C4::nearMiss_field_exists", "nearMiss" in r_nm,
      "nearMiss key missing from result dict")


# ===========================================================================
# BC — Backward compatibility
# ===========================================================================
print("\n[BC — Backward Compatibility]")

r_bc = run(ast_required=1000.0, max_spacing=250, width=2.0)

check("BC::combinations_field_exists", "combinations" in r_bc)
check("BC::inadequate_field_exists",   "inadequate"   in r_bc)
check("BC::allAdequate_field_exists",  "allAdequate"  in r_bc)
check("BC::recommended_field_exists",  "recommended"  in r_bc)
check("BC::adequate_field_exists",     "adequate"     in r_bc)
check("BC::astRequired_field_exists",  "astRequired"  in r_bc)

# combinations and adequate must be the same list
check("BC::combinations_equals_adequate",
      r_bc["combinations"] == r_bc["adequate"],
      "combinations and adequate diverged")

# inadequate and nearMiss must be the same list
check("BC::inadequate_equals_nearMiss",
      r_bc["inadequate"] == r_bc["nearMiss"],
      "inadequate and nearMiss diverged")


# ===========================================================================
# INV — Invariants
# ===========================================================================
print("\n[INV — Invariants]")

for label, args in [
    ("typical",   (1200.0, 300, 2.5)),
    ("small_ast", (300.0,  300, 1.5)),
    ("large_ast", (3000.0, 200, 4.0)),
    ("tight_max", (800.0,  80,  1.0)),
]:
    ast_req, max_sp, w = args
    r_inv = run(ast_req, max_sp, w)
    adq_inv = r_inv["adequate"]
    nm_inv  = r_inv["nearMiss"]
    rec_inv = r_inv["recommended"]

    # INV1: recommended is always in adequate (never from nearMiss)
    if r_inv["allAdequate"] and adq_inv:
        check(f"INV::recommended_in_adequate[{label}]",
              any(c is rec_inv for c in adq_inv),
              "recommended object not the same object as adequate[0]")

    # INV2: every adequate entry has totalArea >= ast_required
    for c in adq_inv:
        ok = c["totalArea"] >= ast_req - 1e-6
        check(f"INV::adequate_meets_requirement[{label},{c['count']}Y{c['diameter']}]",
              ok, f"totalArea={c['totalArea']:.1f} < ast_required={ast_req}")

    # INV3: every nearMiss entry has totalArea < ast_required
    for c in nm_inv:
        ok = c["totalArea"] < ast_req + 1e-6
        check(f"INV::nearMiss_below_requirement[{label},{c['count']}Y{c['diameter']}]",
              ok, f"totalArea={c['totalArea']:.1f} >= ast_required={ast_req}")

    # INV4: no overlap between adequate and nearMiss on (count, diameter)
    adq_keys = {(c["count"], c["diameter"]) for c in adq_inv}
    nm_keys  = {(c["count"], c["diameter"]) for c in nm_inv}
    overlap  = adq_keys & nm_keys
    check(f"INV::pools_disjoint[{label}]", not overlap,
          f"overlap in pools: {overlap}")

    # INV5: at most 10 adequate, 5 nearMiss
    check(f"INV::adequate_le_10[{label}]", len(adq_inv) <= 10)
    check(f"INV::nearMiss_le_5[{label}]",  len(nm_inv)  <= 5)


# ===========================================================================
# Run the existing footing benchmark to ensure V2 doesn't break it
# ===========================================================================
print("\n[REGRESSION — Footing Benchmark (core driver checks)]")
try:
    import benchmark_footing as bf
    results, gps = bf.run_suite()
    total_fail = sum(not r.passed for _, r in results)
    check("REGRESSION::footing_benchmark_still_passes", total_fail == 0,
          f"{total_fail} benchmark check(s) failed after optimizer upgrade")
    all_verified = all(gps.get(k, False) for k in [
        "bearingPressure", "oneWayShear", "punchingShear", "flexure",
        "minimumSteel", "developmentLength", "barSpacing",
    ])
    check("REGRESSION::all_governing_paths_still_verified", all_verified,
          "one or more governing paths lost verification")
except Exception as e:
    check("REGRESSION::footing_benchmark_importable", False, str(e))


# ===========================================================================
# Report
# ===========================================================================
print("\n" + "=" * 70)
passed = sum(1 for _, ok, _ in _results if ok)
failed = sum(1 for _, ok, _ in _results if not ok)
print(f"OPTIMIZER V2 VALIDATION: {passed} passed, {failed} failed")
if failed == 0:
    print("STATUS = VERIFIED")
print("=" * 70)
sys.exit(0 if failed == 0 else 1)
