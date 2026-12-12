#!/usr/bin/env python3
"""
verify_reference_cases.py
=========================
Gold-standard reference case runner for RCDesignSuite.

Each JSON file under reference_cases/ is a human-reviewed, IS 456-traceable
design record containing:
  - inputs
  - intermediate calculations
  - expected outputs
  - tolerances per field
  - IS 456 clause reference

This runner replays every case against the live engine, checks every
expected_output field within its stated tolerance, and exits non-zero if
anything diverges.  It is intended to run in CI after every code change.

Differs from frozen regression tests (test_schema_*.py) in that:
  - Values are intentionally human-reviewed against IS 456 or hand-calcs.
  - Intermediate values are also verified (not just final outputs).
  - Each case carries a traceability note explaining why the value is correct.
  - Failures here mean the engineering physics changed, not just the schema.

Usage:
    python3 verify_reference_cases.py            # all cases
    python3 verify_reference_cases.py beam       # one module folder
    python3 verify_reference_cases.py RC-CL-001  # one case by id
"""

import json
import math
import os
import sys

# ── Engine imports ─────────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))
from beam_design        import design_beam
from slab_design        import design_slab
from column_design      import design_column
from column_slenderness import (
    compute_additional_moment,
    classify_column_slenderness,
)
from footing_design  import design_footing
from database        import get_development_length, get_slab_coefficients

# ── Tolerance helpers ──────────────────────────────────────────────────────
DEFAULT_TOL_PCT = 0.5   # 0.5% if the JSON doesn't specify per-field


def _within(actual, expected, tol_pct):
    """Return (ok, deviation_pct)."""
    if expected == 0:
        ok = abs(actual) < 1e-9
        return ok, abs(actual)
    dev = abs(actual - expected) / abs(expected) * 100
    return dev <= tol_pct, dev


def _check_field(label, actual, expected, tol_pct, results):
    ok, dev = _within(actual, expected, tol_pct)
    results.append({
        "field":    label,
        "expected": expected,
        "actual":   actual,
        "dev_pct":  round(dev, 4),
        "tol_pct":  tol_pct,
        "passed":   ok,
    })
    return ok


# ── Engine drivers — one per module ───────────────────────────────────────
def _run_beam(case):
    inp = case["inputs"]
    call = {
        "b":         inp["b_mm"],
        "D":         inp["D_mm"],
        "cover":     inp["cover_mm"],
        "mainBarDia":inp["mainBarDia_mm"],
        "fck":       inp["fck_MPa"],
        "fy":        inp["fy_MPa"],
        "mu":        inp.get("Mu_kNm"),
    }
    if "dPrime_mm" in inp:
        call["dPrime"] = inp["dPrime_mm"]
    return design_beam(call)


def _run_devlen(case):
    inp = case["inputs"]
    return {"Ld_mm": get_development_length(inp["fck_MPa"], inp["fy_MPa"], inp["barDia_mm"])}


def _run_slab(case):
    inp = case["inputs"]
    return design_slab({
        "lx":          inp["lx_m"],
        "ly":          inp["ly_m"],
        "slabDepth":   inp["slabDepth_mm"],
        "cover":       inp["cover_mm"],
        "mainBarDia":  inp["mainBarDia_mm"],
        "distBarDia":  inp["distBarDia_mm"],
        "fck":         inp["fck_MPa"],
        "fy":          inp["fy_MPa"],
        "liveLoad":    inp["liveLoad_kNm2"],
        "floorFinish": inp["floorFinish_kNm2"],
        "supportType": inp["supportType"],
        "supportWidth":inp.get("supportWidth_mm", 230),
        "exposure":    inp.get("exposure", "moderate"),
        "fireRating":  inp.get("fireRating", 1),
    })


def _run_column(case):
    inp = case["inputs"]
    return design_column({
        "b":      inp["b_mm"],
        "d":      inp["D_mm"],
        "pu":     inp["Pu_kN"],
        "fck":    inp["fck_MPa"],
        "fy":     inp["fy_MPa"],
        "cover":  inp["cover_mm"],
        "barDia": inp["barDia_mm"],
        "tieDia": inp.get("tieDia_mm", 8),
    }, _skip_advisor=True)


def _run_slender(case):
    inp = case["inputs"]
    am = compute_additional_moment(
        pu=inp["Pu_kN"], lex=inp["lex_mm"], ley=inp["ley_mm"],
        b=inp["b_mm"], d=inp["D_mm"],
    )
    cl = classify_column_slenderness(
        lex=inp["lex_mm"], ley=inp["ley_mm"],
        b=inp["b_mm"], d=inp["D_mm"],
    )
    return {**am, **cl}


def _run_footing(case):
    inp = case["inputs"]
    call = {
        "sbc":     inp["sbc_Nmm2"],
        "fck":     inp["fck_MPa"],
        "fy":      inp["fy_MPa"],
        "cover":   inp["cover_mm"],
        "barDia":  inp["barDia_mm"],
        "columnB": inp["columnB_mm"],
        "columnD": inp["columnD_mm"],
    }
    if "serviceLoad_kN" in inp:
        call["serviceLoad"]     = inp["serviceLoad_kN"]
        call["ultimateLoad"]    = inp["ultimateLoad_kN"]
        call["selfWeightPct"]   = inp.get("selfWeightPct", 10)
        call["serviceIncludes"] = inp.get("serviceIncludes", False)
    else:
        call["pu"] = inp["Pu_kN"]
    return design_footing(call)


# ── Router: pick driver by case id prefix / module folder ─────────────────
def _get_driver(case_id, folder):
    if folder == "beam":
        if "BM-003" in case_id or "BD" in case_id or "devlen" in case_id.lower():
            return _run_devlen
        return _run_beam
    if folder == "slab":
        return _run_slab
    if folder == "column":
        if "CL-002" in case_id:
            return _run_slender
        return _run_column
    if folder == "footing":
        return _run_footing
    raise ValueError(f"Unknown folder: {folder}")


# ── Output field mapping: JSON key → result dict path ─────────────────────
def _resolve(result, key):
    """
    Navigate a flat or nested result dict.
    Supports dotted paths: "checks.bearingPressure.status"
    Also handles the slab momentCoefficients sub-dict.
    """
    parts = key.split(".")
    node = result
    for p in parts:
        if isinstance(node, dict):
            node = node[p]
        else:
            raise KeyError(f"Cannot resolve '{p}' in {type(node)}")
    return node


# ── Per-case verifier ──────────────────────────────────────────────────────
def verify_case(json_path, filter_id=None):
    with open(json_path) as f:
        case = json.load(f)

    case_id = case["id"]
    if filter_id and filter_id not in (case_id, os.path.basename(json_path)):
        return None   # skip

    folder = os.path.basename(os.path.dirname(json_path))
    driver = _get_driver(case_id, folder)

    try:
        result = driver(case)
    except Exception as exc:
        return {
            "id":      case_id,
            "title":   case.get("title",""),
            "passed":  False,
            "results": [{"field": "ENGINE_CRASH", "error": str(exc), "passed": False}],
        }

    tolerances = case.get("tolerances", {})
    checks = []
    all_ok = True

    for out_key, expected in case.get("expected_outputs", {}).items():
        # Determine tolerance for this field
        # JSON tolerance keys use _pct suffix: "astRequired_pct" → 0.1
        tol = DEFAULT_TOL_PCT
        for tk, tv in tolerances.items():
            if tk.startswith(out_key.split("_")[0]) and tk.endswith("_pct"):
                tol = tv
                break
            if tk == out_key + "_exact":
                tol = 0.0
                break

        # Resolve value from result
        try:
            actual = _resolve(result, _map_key(out_key, case_id))
        except (KeyError, TypeError) as e:
            checks.append({
                "field": out_key, "expected": expected, "actual": "KEY_MISSING",
                "error": str(e), "passed": False,
            })
            all_ok = False
            continue

        # String / boolean fields: exact match
        if isinstance(expected, (str, bool)):
            ok = actual == expected
            checks.append({
                "field": out_key, "expected": expected,
                "actual": actual, "passed": ok,
            })
            all_ok = all_ok and ok
        else:
            ok = _check_field(out_key, actual, expected, tol, checks)
            all_ok = all_ok and ok

    return {"id": case_id, "title": case.get("title",""), "passed": all_ok, "results": checks}


def _map_key(json_key, case_id):
    """Map reference case output key names to actual result dict keys."""
    _MAP = {
        # beam flexure — engine returns 'ast1' for singly-reinforced required steel
        "ast1_mm2":                  "ast1",
        "astTotal_mm2":              "astTotal",
        "asc_mm2":                   "asc",
        "isDoubly":                  "isDoubly",
        # dev length (bare key matches after suffix strip anyway, but explicit is clearer)
        "Ld_mm":                     "Ld_mm",
        # slab
        "astRequired_mm2_per_m":     "astRequired",
        "mainSpacingAdopted_mm":     "mainSpacingAdopted",
        "astProvided_mm2_per_m":     "astProvided",
        "distAstProvided_mm2_per_m": "distAstProvided",
        "momentCoeff_axPos":         "_axPos",
        "momentCoeff_ayPos":         "_ayPos",
        # column — engine key is 'astRequired', fallback strips _mm2 correctly,
        #          but load capacity uses dotted paths
        "loadCapacity_status":       "checks.loadCapacity.status",
        "loadCapacity_provided_kN":  "checks.loadCapacity.provided",
        # slender column
        "addMomentX_kNm":            "addMomentX",
        "addMomentY_kNm":            "addMomentY",
        "isLong":                    "isLong",
        "governingAxis":             "governingAxis",
        # footing
        "length_mm":                 "length",
        "width_mm":                  "width",
        "depth_mm":                  "depth",
        "bearingPressure_status":    "checks.bearingPressure.status",
    }
    mapped = _MAP.get(json_key)
    if mapped:
        return mapped
    # Generic fallback: strip unit suffixes and try bare key
    bare = (json_key
            .replace("_mm2_per_m", "")
            .replace("_mm2",       "")
            .replace("_mm",        "")
            .replace("_kNm",       "")
            .replace("_kN",        "")
            .replace("_m2",        "")
            .replace("_Nmm2",      ""))
    return bare


def _resolve(result, key):
    """Navigate dotted path or special keys through result dict."""
    # Special case: slab moment coefficient fields need a sub-call
    if key == "_axPos":
        return result["momentCoefficients"]["axPos"]
    if key == "_ayPos":
        return result["momentCoefficients"]["ayPos"]

    parts = key.split(".")
    node = result
    for p in parts:
        node = node[p]
    return node


# ── Discovery and runner ───────────────────────────────────────────────────
def discover_cases(base="reference_cases", filter_arg=None):
    paths = []
    for folder in sorted(os.listdir(base)):
        folder_path = os.path.join(base, folder)
        if not os.path.isdir(folder_path):
            continue
        # module folder filter: "beam", "slab", etc.
        if filter_arg and filter_arg in ("beam","slab","column","footing") \
                and folder != filter_arg:
            continue
        for fname in sorted(os.listdir(folder_path)):
            if fname.endswith(".json"):
                paths.append(os.path.join(folder_path, fname))
    return paths


def run_all(base="reference_cases", filter_arg=None):
    paths  = discover_cases(base, filter_arg)
    passed = 0
    failed = 0
    skipped = 0

    print(f"\n{'='*70}")
    print(f"  RCDesignSuite — Gold-Standard Reference Case Verification")
    print(f"{'='*70}\n")

    for path in paths:
        # case-id filter
        id_filter = filter_arg if (filter_arg and filter_arg not in
                                   ("beam","slab","column","footing")) else None
        outcome = verify_case(path, id_filter)
        if outcome is None:
            skipped += 1
            continue

        status = "PASS" if outcome["passed"] else "FAIL"
        print(f"  [{status:4s}]  {outcome['id']:12s}  {outcome['title']}")

        if not outcome["passed"]:
            failed += 1
            for r in outcome["results"]:
                if not r["passed"]:
                    exp = r.get("expected","?")
                    act = r.get("actual","?")
                    dev = r.get("dev_pct","")
                    err = r.get("error","")
                    dev_str = f"  ({dev:.3f}% vs tol {r.get('tol_pct',DEFAULT_TOL_PCT):.3f}%)" if dev != "" else ""
                    err_str = f"  [{err}]" if err else ""
                    print(f"            ✗  {r['field']}: expected={exp}  actual={act}{dev_str}{err_str}")
        else:
            passed += 1

    total = passed + failed
    print(f"\n{'='*70}")
    print(f"  TOTAL: {passed}/{total} passed", end="")
    if skipped:
        print(f"  ({skipped} skipped)", end="")
    print()
    if failed == 0:
        print("  STATUS: ALL REFERENCE CASES VERIFIED ✓")
    else:
        print(f"  STATUS: {failed} REFERENCE CASE(S) FAILED ✗")
    print(f"{'='*70}\n")
    return failed == 0


if __name__ == "__main__":
    filter_arg = sys.argv[1] if len(sys.argv) > 1 else None
    ok = run_all(filter_arg=filter_arg)
    sys.exit(0 if ok else 1)
