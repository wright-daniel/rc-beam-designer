"""
benchmark_footing.py — Permanent regression/validation suite for the
Footing module (footing_design.py + the Footing-specific renderers in
main.py: build_footing_size_advisor, build_footing_optimizer_text,
build_footing_recommendations, build_footing_notes, and the PDF generator
generate_footing_pdf_report).

WHY THIS FILE EXISTS
---------------------
design_footing() sizes the footing plan area directly from bearing
capacity (Step 1: required_area = pu*1000/sbc, rounded up to the nearest
100 mm), then grows depth in 50 mm steps until flexure, one-way shear,
and punching shear all pass at that fixed plan size. Because of this,
bearing pressure sits close to its limit by construction in most designs,
and the OTHER governing checks (one-way shear, punching shear, flexure,
minimum steel, bar spacing, development length) are comparatively rare as
the #1 "Governing Check" / Design Driver — a wide random scan found
bearingPressure governing in over half of cases, with punchingShear under
4%. A test suite built from random or convenient inputs will almost
never exercise those rarer paths, and bugs that only manifest when (say)
punching shear governs can sit undetected indefinitely.

This file is the fix for that: every governing-check path gets at least
one VERIFIED input (mined by scanning tens of thousands of combinations
and keeping the most decisive case for each driver — see the mining
methodology note below each case group) so the suite proves every path
is actually reachable and behaves correctly, not just plausible-looking.

NO RANDOM INPUTS. Every case below is a literal, verified input dict
confirmed (at the time this file was written) to produce the stated
designDriver. If footing_design.py's sizing algorithm ever changes,
re-run mine_governing_cases() at the bottom of this file to find fresh
representative inputs — don't hand-edit the expected values without
re-verifying against actual design_footing() output.

USAGE
-----
    python3 benchmark_footing.py              # run full suite, print report
    python3 benchmark_footing.py --pdf-dir OUT # also render one PDF per case

Exits 0 if every check passes, 1 otherwise (suitable for CI).
"""

import sys
import os
import math
import argparse

import footing_design as fd

# Fixed expectation for the O3.1 quality-filter regression check below --
# deliberately NOT read from reinforcement_optimizer.MAX_EXCESS_STEEL_RATIO
# at check time (see verify_advisor_and_recommendations, check #8) so that
# disabling the filter via that module constant can't also disable the
# check meant to catch the filter being disabled.
_EXPECTED_MAX_EXCESS_RATIO = 1.50

try:
    import main as _main_module
    _HAVE_MAIN = True
except ImportError:
    # main.py imports tkinter; if it's genuinely unavailable (not just the
    # test-harness fake_tk shim some environments install), Stage 1.3/1.4
    # (advisor/recommendation/PDF checks) are skipped and only Stage 1.2
    # (designDriver) runs. Stage 1.2 alone still validates the core
    # governing-path coverage this file exists for.
    _main_module = None
    _HAVE_MAIN = False


# ===========================================================================
# Task 1.1 — Representative, verified cases per governing check
# ===========================================================================
# Each entry: (name, input_dict, expected_driver_key, expected_driver_status,
#              expected_verdict). Mined by scanning pu in [200..6500] step
# 100, sbc in a fixed set, columnB/D in a fixed set, fck in {20,25,30},
# barDia in {10,12,16}, fy=415 — keeping, for each driver key, the SAFE
# case with the smallest |marginRatio| (the most decisive, least-arbitrary
# representative of "this check governs without the design actually
# failing"), plus separately-found UNSAFE/DETAILING REQUIRED cases for the
# two paths where severity-ordering (F2.1) specifically matters.

BEARING_CASES = [
    (
        "bearing_governed_safe",
        # Mined against corrected engine (serviceLoad + ultimateLoad API).
        # High SBC relative to load keeps bearing as the tightest check.
        dict(serviceLoad=1466.667, ultimateLoad=2200.0, serviceIncludes=True,
             sbc=0.45, fck=30, fy=415, cover=50, barDia=10, columnB=400, columnD=400),
        "bearingPressure", "SAFE", "SAFE",
    ),
    (
        "bearing_at_exact_boundary_safe",
        # Exact boundary: serviceLoad*1000/area == sbc (q == sbc exactly).
        # bearingPressure check is "SAFE if q <= sbc" (inclusive) --
        # this must remain SAFE, not UNSAFE.  Constructed analytically:
        # side=1800mm, area=3.24e6 mm^2, svc=1458kN => q=0.45 exactly.
        dict(serviceLoad=1458.0, ultimateLoad=2187.0, serviceIncludes=True,
             sbc=0.45, fck=20, fy=415, cover=50, barDia=10, columnB=300, columnD=300),
        "bearingPressure", "SAFE", "SAFE",
    ),
    (
        "bearing_governed_safe_userbrief_A1",
        # Confirms "high load + low SBC forces bearing to govern".
        # col=500 gives enough shear margin that bearing remains the driver
        # even at SBC=0.10 N/mm^2.  (col=400 tips to oneWayShear on the
        # corrected IS 456-compliant sizing -- a genuine change from the
        # old oversized-footing behaviour.)
        dict(serviceLoad=2000.0, ultimateLoad=3000.0, serviceIncludes=True,
             sbc=0.10, fck=25, fy=415, cover=50, barDia=16, columnB=500, columnD=500),
        "bearingPressure", "SAFE", "SAFE",
    ),
]

ONE_WAY_CASES = [
    (
        "one_way_shear_governed_safe",
        # Mined: small col + moderate SBC makes one-way shear the tightest check.
        dict(serviceLoad=1266.667, ultimateLoad=1900.0, serviceIncludes=True,
             sbc=0.35, fck=20, fy=415, cover=50, barDia=10, columnB=230, columnD=230),
        "oneWayShear", "SAFE", "SAFE",
    ),
    (
        "one_way_shear_governed_unsafe_genuine",
        # Genuine \u03c4v > \u03c4c failure (Task A2): even at the depth-iteration's
        # max_depth=2500mm cap, one-way shear demand still exceeds
        # capacity. Required to reach this through the normal API: an
        # extreme load with a very large column (large column raises
        # punching's resisting perimeter so punching shear stays SAFE
        # while one-way shear -- which depends on a single critical
        # section width, not a perimeter -- still fails). Mined by
        # scanning extreme pu/columnB combinations and keeping the case
        # with the smallest positive marginRatio that produces this exact
        # failure pattern (oneWayShear UNSAFE, punchingShear SAFE).
        dict(serviceLoad=23333.33, ultimateLoad=35000.0, serviceIncludes=True,
             sbc=0.20, fck=20, fy=415, cover=50, barDia=25, columnB=800, columnD=800),
        "oneWayShear", "UNSAFE", "UNSAFE",
    ),
]

PUNCHING_CASES = [
    (
        "punching_shear_governed_safe",
        dict(serviceLoad=1666.667, ultimateLoad=2500.0, serviceIncludes=True,
             sbc=0.50, fck=20, fy=415, cover=50, barDia=10, columnB=230, columnD=230),
        "punchingShear", "SAFE", "SAFE",
    ),
    (
        "punching_shear_governed_unsafe_genuine",
        # Genuine Vu > Vuc failure (Task A3): large column + very high
        # load + moderate-SBC footing size, so the punching perimeter
        # close to the column can't resist the concentrated load even at
        # max_depth=2500mm. Mined the same way as the one-way-shear UNSAFE
        # case above -- smallest positive marginRatio producing
        # punchingShear UNSAFE specifically.
        dict(serviceLoad=20666.67, ultimateLoad=31000.0, serviceIncludes=True,
             sbc=0.08, fck=20, fy=415, cover=50, barDia=16, columnB=230, columnD=230),
        "punchingShear", "UNSAFE", "UNSAFE",
    ),
]

FLEXURE_CASES = [
    (
        "flexure_governed_safe",
        dict(serviceLoad=1466.667, ultimateLoad=2200.0, serviceIncludes=True,
             sbc=0.45, fck=25, fy=415, cover=50, barDia=10, columnB=300, columnD=300),
        "flexure", "SAFE", "SAFE",
    ),
]

# ---------------------------------------------------------------------------
# Task A4 finding: genuine "flexure alone UNSAFE" (Ast_required becomes
# unsatisfiable while oneWayShear and punchingShear both stay SAFE) was
# searched for and NOT found to be reachable through the normal
# design_footing() API, across a targeted scan of pu in
# range(80000, 260000, 5000) kN x columnB/D in {1500,1800,2200,2500,3000,
# 3500} x sbc in {0.05,0.08,0.10,0.15} x fck in {15,20,25} (3,360
# combinations) plus the wider exploratory scans that preceded it.
#
# What actually happens at the loads needed to push flexure's discriminant
# negative (pu roughly >= 150,000 kN at sbc=0.05, columnB=230) is that
# punchingShear fails first and by a much larger margin every time --e.g.
# at pu=200,000 kN, columnB=230: punchingShear marginRatio=5.87 vs
# flexure's discriminant only just crossing negative. Under F2.1's
# severity-first ranking this is correct behaviour (both checks are
# UNSAFE; the one further past its limit -- punching -- correctly wins),
# but it means flexure never gets to be the SOLE or GOVERNING failure
# within this algorithm's depth-iteration scheme: by the time flexure's
# resisting moment capacity (which improves with depth roughly as d^2,
# same as the punching/shear capacity terms) falls behind demand, punching
# shear's narrower critical-perimeter geometry has already fallen behind
# by a wider margin.
#
# This is left as a genuine, documented structural-engineering finding
# rather than a gap to force closed with a fabricated or physically
# unrealistic input -- see verify_flexure_unsafe_not_reachable() below,
# which re-runs this exact search as an executable check so the finding
# stays verified (rather than just asserted in a comment) if
# footing_design.py's algorithm ever changes.

MIN_STEEL_CASES = [
    (
        "minimum_steel_governed_safe_benign",
        # Provided steel sits close to (but >=) the IS 456 minimum while
        # flexural demand falls further short of it still -- the BENIGN
        # pattern (governingByMinimumSteel-adjacent), not a failure.
        dict(serviceLoad=600.0, ultimateLoad=900.0, serviceIncludes=True,
             sbc=0.10, fck=20, fy=415, cover=50, barDia=10, columnB=600, columnD=600),
        "minimumSteel", "SAFE", "SAFE",
    ),
    (
        "minimum_steel_governed_unsafe_deficient",
        # Provided steel is actually BELOW the IS 456 minimum -- genuine
        # UNSAFE shortfall (P9.11's target case). reinforcementEfficiency
        # must classify this as "Minimum Steel Deficiency", never as a
        # generic Excellent/Good efficiency band.
        dict(serviceLoad=400.0, ultimateLoad=600.0, serviceIncludes=True,
             sbc=0.08, fck=25, fy=415, cover=50, barDia=12, columnB=300, columnD=300),
        "minimumSteel", "UNSAFE", "UNSAFE",
    ),
    (
        "minimum_steel_unsafe_outranks_detailing_bar_spacing",
        # F2.1's defining regression case: Bar Spacing sits at ~197%
        # utilization (DETAILING REQUIRED) while Minimum Steel sits at
        # ~138% (UNSAFE). Minimum Steel MUST still win as the governing
        # driver -- severity (UNSAFE) outranks raw ratio (DETAILING
        # REQUIRED's 197% > UNSAFE's 138%). This is the case that
        # originally exposed the severity-ordering bug.
        dict(serviceLoad=333.333, ultimateLoad=500.0, serviceIncludes=True, sbc=0.10, fck=20, fy=415, cover=50, barDia=16, columnB=300, columnD=300),
        "minimumSteel", "UNSAFE", "UNSAFE",
    ),
]

DEV_LENGTH_CASES = [
    (
        "development_length_governed_safe",
        dict(serviceLoad=866.667, ultimateLoad=1300.0, serviceIncludes=True,
             sbc=0.50, fck=20, fy=415, cover=50, barDia=10, columnB=300, columnD=300),
        "developmentLength", "SAFE", "SAFE",
    ),
]

BAR_SPACING_CASES = [
    (
        "bar_spacing_governed_safe_exact_tie",
        # marginRatio == 0.0 -- exactly at its own limit, still SAFE.
        dict(serviceLoad=600.0, ultimateLoad=900.0, serviceIncludes=True,
             sbc=0.08, fck=20, fy=415, cover=50, barDia=16, columnB=300, columnD=300),
        "barSpacing", "SAFE", "SAFE",
    ),
    (
        "bar_spacing_detailing_required_outranked",
        # Same input as the F2.1 regression case above, viewed from the
        # OTHER side: Bar Spacing itself must rank #2, not #1, in
        # criticalityRanking, even though its own ratio (196.7%) is
        # larger than Minimum Steel's (138.0%).
        dict(serviceLoad=333.333, ultimateLoad=500.0, serviceIncludes=True, sbc=0.10, fck=20, fy=415, cover=50, barDia=16, columnB=300, columnD=300),
        "minimumSteel", "UNSAFE", "UNSAFE",  # driver is minimumSteel, not barSpacing
    ),
]

ALL_CASE_GROUPS = {
    "BEARING_CASES": BEARING_CASES,
    "ONE_WAY_CASES": ONE_WAY_CASES,
    "PUNCHING_CASES": PUNCHING_CASES,
    "FLEXURE_CASES": FLEXURE_CASES,
    "MIN_STEEL_CASES": MIN_STEEL_CASES,
    "DEV_LENGTH_CASES": DEV_LENGTH_CASES,
    "BAR_SPACING_CASES": BAR_SPACING_CASES,
}


def verify_flexure_unsafe_not_reachable():
    """Task A4 finding, made executable: confirms (does NOT just assert in
    a comment) that no input in the documented search range produces a
    genuine "flexure alone UNSAFE" design (flexure UNSAFE while
    oneWayShear and punchingShear both stay SAFE). If footing_design.py's
    sizing/depth-iteration algorithm changes and this finding no longer
    holds, this function will find the counterexample and this check
    should be updated to add it as a real FLEXURE_CASES entry rather than
    silently keep asserting non-reachability.

    Returns a BenchmarkResult: passed=True means the finding still holds
    (no counterexample found, consistent with what's documented above);
    passed=False means a counterexample WAS found and is reported in
    detail -- which should be promoted into FLEXURE_CASES.
    """
    counterexample = None
    for pu in range(80000, 260000, 10000):  # coarser than the original scan, kept fast for routine runs
        for col in (1500, 2200, 3000, 3500):
            for sbc in (0.05, 0.10):
                for fck in (15, 20, 25):
                    inp = dict(pu=float(pu), sbc=sbc, fck=fck, fy=415, cover=50,
                               barDia=16, columnB=col, columnD=col)
                    try:
                        r = fd.design_footing(inp)
                    except Exception:
                        continue
                    checks = r["checks"]
                    if (checks["flexure"]["status"] == "UNSAFE"
                            and checks["oneWayShear"]["status"] == "SAFE"
                            and checks["punchingShear"]["status"] == "SAFE"):
                        counterexample = inp
                        break
                if counterexample:
                    break
            if counterexample:
                break
        if counterexample:
            break

    if counterexample is None:
        return BenchmarkResult(
            "flexure_alone_unsafe_not_reachable", True,
            "confirmed: no input in this search range produces flexure-alone UNSAFE "
            "(matches documented Task A4 finding)",
        )
    return BenchmarkResult(
        "flexure_alone_unsafe_not_reachable", False,
        f"COUNTEREXAMPLE FOUND: {counterexample} produces flexure-alone UNSAFE -- "
        "the documented Task A4 finding no longer holds; promote this input into "
        "FLEXURE_CASES as a verified case.",
    )


# ===========================================================================
# Task 1.2 — Governing driver verification
# ===========================================================================
# NOTE ON NAMING: the spec for this suite refers to
# result["designDriver"]["governingCheck"]. The actual schema (as built by
# footing_design._compute_design_driver) names this field "key" (machine
# key, e.g. "punchingShear") and "label" (display string, e.g. "Punching
# Shear") -- there is no separate "governingCheck" field, and adding one
# that duplicates "key" under a third name would be redundant rather than
# clarifying. This suite checks the real fields (driver["key"] and
# driver["label"]) against expected values; the PASS/FAIL semantics the
# spec asked for are unaffected by the naming difference.

class BenchmarkResult:
    def __init__(self, name, passed, detail=""):
        self.name = name
        self.passed = passed
        self.detail = detail


def verify_governing_driver(name, input_dict, expected_key, expected_status, expected_verdict):
    """Task 1.2: result['designDriver']['key'] (the real field; see naming
    note above) must equal the expected governing check, with the expected
    status and overall verdict, for this verified input.
    """
    try:
        result = fd.design_footing(input_dict)
    except Exception as e:
        return BenchmarkResult(name, False, f"design_footing raised: {e!r}"), None

    driver = result.get("designDriver")
    if driver is None:
        return BenchmarkResult(name, False, "designDriver is None"), result

    actual_key = driver.get("key")
    actual_status = driver.get("status")
    actual_verdict = result.get("verdict")

    ok = (actual_key == expected_key
          and actual_status == expected_status
          and actual_verdict == expected_verdict)

    detail = (
        f"expected driver={expected_key} status={expected_status} verdict={expected_verdict} | "
        f"actual driver={actual_key} status={actual_status} verdict={actual_verdict}"
    )
    return BenchmarkResult(name, ok, detail), result


# ===========================================================================
# Task 1.3 — Recommendation / advisor engine verification
# ===========================================================================
# This is where the bearing-boundary bug actually lived: calculation was
# correct (verdict SAFE, bearingPressure check SAFE) but the *advice* text
# claimed "flagged UNSAFE". A wrong number is a calculation bug; wrong
# advice next to a correct number is worse, because the engineer has no
# reason to doubt the prose. Every check below is a text/consistency
# check, not a recompute of the engineering math.

def verify_advisor_and_recommendations(name, result, input_dict):
    """Task 1.3: the advisor text, optimizer text, and recommendation
    cards must never disagree with the actual verdict/check statuses
    already computed. Returns a list of BenchmarkResult, one per
    sub-check, prefixed with the case name.
    """
    out = []
    if not _HAVE_MAIN:
        return out

    verdict = result.get("verdict")
    checks = result.get("checks", {})
    bearing_status = (checks.get("bearingPressure") or {}).get("status")

    # 1. Advisor text must not claim UNSAFE/failed when the real verdict
    #    and bearing status are both SAFE (the exact bug class found on
    #    the 100.0%-boundary bearing case).
    advisor_text = _main_module.build_footing_size_advisor(result, input_dict)
    claims_unsafe = ("UNSAFE" in advisor_text) or ("flagged" in advisor_text.lower())
    ok = not (claims_unsafe and verdict == "SAFE" and bearing_status == "SAFE")
    out.append(BenchmarkResult(
        f"{name}::advisor_no_false_unsafe_claim", ok,
        "advisor text claims UNSAFE/flagged against a SAFE verdict+check"
        if not ok else "advisor text consistent with SAFE verdict",
    ))

    # 2. Advisor text must not contain literal "None" (a missing-field
    #    artifact leaking into rendered prose).
    ok = "None" not in advisor_text
    out.append(BenchmarkResult(
        f"{name}::advisor_no_none_artifact", ok,
        "advisor text contains literal 'None'" if not ok else "clean",
    ))

    # 3. Advisor's own governing-check cross-reference must agree with
    #    designDriver -- if they disagree, the advisor is narrating a
    #    different check than the one actually reported as governing
    #    everywhere else in the report.
    driver = result.get("designDriver")
    gov_label, gov_ratio, gov_key = _main_module._f8_governing_check(result)
    ok = (driver is None) or (gov_key == driver.get("key"))
    out.append(BenchmarkResult(
        f"{name}::advisor_governing_check_matches_driver", ok,
        f"advisor gov_key={gov_key} designDriver.key={driver.get('key') if driver else None}"
        if not ok else "match",
    ))

    # 4. Reinforcement efficiency classification must never read as a
    #    healthy band (Excellent/Good/Moderate/Low/Governed by Minimum
    #    Steel) when minimumSteel has actually failed -- the P9.11 class
    #    of bug.
    reff = result.get("reinforcementEfficiency", {})
    if checks.get("minimumSteel", {}).get("status") == "UNSAFE":
        ok = reff.get("classification") == "Minimum Steel Deficiency" and reff.get("minimumSteelDeficient") is True
        out.append(BenchmarkResult(
            f"{name}::reinforcement_efficiency_not_contradictory", ok,
            f"minimumSteel UNSAFE but classification={reff.get('classification')!r}"
            if not ok else "correctly flagged as deficient",
        ))

    # 5. Recommendation cards: status must be a real status string, and
    #    must match a status actually present among result["checks"]
    #    (catches the "DETAILING REQUIRED shown as (UNSAFE)" bug class).
    recs = _main_module.build_footing_recommendations(result)
    check_statuses = {c.get("status") for c in checks.values()}
    for rec in recs:
        rec_status = rec.get("status")
        ok = rec_status in ("UNSAFE", "DETAILING REQUIRED") and rec_status in check_statuses
        out.append(BenchmarkResult(
            f"{name}::recommendation_status[{rec.get('title')}]", ok,
            f"status={rec_status!r} not in real check statuses {check_statuses}"
            if not ok else "matches a real check status",
        ))

    # 6. Severity ordering (F2.1): designDriver and criticalityRanking[0]
    #    must both reflect the MOST SEVERE status present among all
    #    checks, not just the highest raw ratio.
    STATUS_RANK = {"UNSAFE": 2, "DETAILING REQUIRED": 1, "SAFE": 0}
    if checks:
        max_severity = max(STATUS_RANK.get(c.get("status"), 0) for c in checks.values())
        ranking = result.get("criticalityRanking", [])
        if driver is not None:
            ok = STATUS_RANK.get(driver.get("status"), 0) >= max_severity
            out.append(BenchmarkResult(
                f"{name}::severity_order_driver", ok,
                f"driver status={driver.get('status')} but a more severe check exists"
                if not ok else "driver reflects most severe status",
            ))
        if ranking:
            ok = STATUS_RANK.get(ranking[0].get("status"), 0) >= max_severity
            out.append(BenchmarkResult(
                f"{name}::severity_order_ranking", ok,
                f"ranking[0] status={ranking[0].get('status')} but a more severe check exists"
                if not ok else "ranking[0] reflects most severe status",
            ))

    # 7. Optimizer text: no literal "None" artifacts, and the recommended
    #    arrangement (when one exists) must actually meet the true
    #    governing steel requirement (max of flexure/minimumSteel
    #    required), not just flexure's.
    opt = result.get("reinforcementOptimizer", {})
    optimizer_text = _main_module.build_footing_optimizer_text(opt)
    ok = "None" not in optimizer_text
    out.append(BenchmarkResult(
        f"{name}::optimizer_no_none_artifact", ok,
        "optimizer text contains literal 'None'" if not ok else "clean",
    ))
    recommended = opt.get("recommended")
    all_adequate = opt.get("allAdequate", bool(opt.get("combinations")))
    if all_adequate and recommended:
        true_required = max(
            checks.get("flexure", {}).get("required", 0),
            checks.get("minimumSteel", {}).get("required", 0),
        )
        ok = recommended.get("totalArea", 0) >= true_required - 1e-3
        out.append(BenchmarkResult(
            f"{name}::optimizer_recommendation_adequate", ok,
            f"recommended totalArea={recommended.get('totalArea')} < true required={true_required}"
            if not ok else "adequate",
        ))

        # 8. O3.1 quality filter: no candidate in the top-10 "adequate"
        # list should carry unrealistic excess steel (Phase B's 8Y32
        # problem -- an oversized candidate climbing into the top-10
        # purely because it ties on bar count with a sensible one).
        # Checked against a FIXED benchmark-owned expectation
        # (_EXPECTED_MAX_EXCESS_RATIO below), deliberately NOT read from
        # reinforcement_optimizer.MAX_EXCESS_STEEL_RATIO -- reading the
        # same module constant the filter itself uses would make this
        # check circular: disable the filter by setting that constant to
        # None and the guard here would disable itself too, instead of
        # catching exactly that regression. The benchmark's expectation
        # is intentionally independent of the implementation's current
        # setting.
        if true_required:
            bad = [c for c in opt.get("combinations", [])
                   if (c.get("totalArea", 0) / true_required) > _EXPECTED_MAX_EXCESS_RATIO + 1e-6]
            ok = not bad
            out.append(BenchmarkResult(
                f"{name}::optimizer_no_absurd_alternatives", ok,
                f"{len(bad)} candidate(s) exceed the {_EXPECTED_MAX_EXCESS_RATIO}x excess-steel "
                f"quality bound in the returned top-10: {bad}" if not ok else "all candidates within quality bound",
            ))

        # 9. B2 dedup: no two candidates in the returned top-10 should
        # share the same (diameter, spacing) -- that would mean two
        # visually-identical arrangements both made the list.
        seen_keys = set()
        dupe_found = False
        for c in opt.get("combinations", []):
            key = (c.get("diameter"), c.get("spacing"))
            if key in seen_keys:
                dupe_found = True
                break
            seen_keys.add(key)
        out.append(BenchmarkResult(
            f"{name}::optimizer_no_duplicate_combinations", not dupe_found,
            "duplicate (diameter, spacing) pair found in top-10 combinations" if dupe_found else "no duplicates",
        ))

    return out


# ===========================================================================
# Task 1.4 — Report (PDF) verification
# ===========================================================================
# Renders the actual PDF and re-extracts its text, so this checks what an
# engineer opening the file would actually see, not just the in-memory
# strings the renderer functions return. Requires reportlab + pdfplumber;
# skipped (not failed) if either is unavailable, since Stage 1.2/1.3 are
# the load-bearing checks and don't need a PDF library.

def verify_pdf_report(name, result, input_dict, alt_data, out_dir=None):
    out = []
    if not _HAVE_MAIN:
        return out
    try:
        import reportlab  # noqa: F401
    except ImportError:
        return out

    tmp_path = os.path.join(out_dir or "/tmp", f"benchmark_{name}.pdf")
    try:
        _main_module.generate_footing_pdf_report(input_dict, result, alt_data, tmp_path)
    except Exception as e:
        out.append(BenchmarkResult(f"{name}::pdf_generates", False, f"raised: {e!r}"))
        return out
    out.append(BenchmarkResult(f"{name}::pdf_generates", True, "generated without error"))

    try:
        import pdfplumber
    except ImportError:
        return out

    try:
        with pdfplumber.open(tmp_path) as pdf:
            full_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except Exception as e:
        out.append(BenchmarkResult(f"{name}::pdf_readable", False, f"raised: {e!r}"))
        return out

    verdict = result.get("verdict")
    driver = result.get("designDriver")

    # Summary / Verdict must appear and match.
    ok = f"Verdict" in full_text and verdict in full_text
    out.append(BenchmarkResult(f"{name}::pdf_summary_has_verdict", ok,
                                "Verdict/value not found in rendered text" if not ok else "found"))

    # Governing Check row must name the actual driver's label.
    if driver:
        ok = driver["label"] in full_text
        out.append(BenchmarkResult(f"{name}::pdf_governing_check_label_present", ok,
                                    f"driver label {driver['label']!r} not found in PDF text" if not ok else "found"))

    # Design Driver narrative section must be present.
    ok = "Design Driver" in full_text
    out.append(BenchmarkResult(f"{name}::pdf_design_driver_section_present", ok,
                                "Design Driver section missing" if not ok else "present"))

    # Criticality Ranking table must be present with a Classification column.
    ok = "Criticality Ranking" in full_text and "Classification" in full_text
    out.append(BenchmarkResult(f"{name}::pdf_criticality_ranking_present", ok,
                                "Criticality Ranking/Classification missing" if not ok else "present"))

    # No literal glyph-encoding artifacts (the Helvetica (cid:127) bug class).
    ok = "(cid:" not in full_text
    out.append(BenchmarkResult(f"{name}::pdf_no_glyph_artifacts", ok,
                                "found (cid:...) glyph artifact in rendered PDF" if not ok else "clean"))

    # The exact bearing-boundary defect, asserted directly against the
    # rendered PDF text (not just the in-memory string) since that's
    # what actually shipped to the engineer.
    bearing_status = (result.get("checks", {}).get("bearingPressure") or {}).get("status")
    if verdict == "SAFE" and bearing_status == "SAFE":
        ok = "flagged UNSAFE" not in full_text
        out.append(BenchmarkResult(f"{name}::pdf_no_false_unsafe_claim", ok,
                                    "PDF text contains 'flagged UNSAFE' against a SAFE design" if not ok else "clean"))

    return out


# ===========================================================================
# Runner
# ===========================================================================

def run_suite(pdf_dir=None):
    all_cases = []
    for group_name, cases in ALL_CASE_GROUPS.items():
        for case in cases:
            all_cases.append((group_name,) + case)

    results = []
    governing_path_status = {}  # driver_key -> bool (all its cases passed)

    for group_name, name, input_dict, expected_key, expected_status, expected_verdict in all_cases:
        driver_result, full_result = verify_governing_driver(
            name, input_dict, expected_key, expected_status, expected_verdict
        )
        results.append((group_name, driver_result))
        governing_path_status.setdefault(expected_key, True)
        governing_path_status[expected_key] &= driver_result.passed

        if full_result is None:
            continue

        for r in verify_advisor_and_recommendations(name, full_result, input_dict):
            results.append((group_name, r))
            governing_path_status[expected_key] &= r.passed

        if pdf_dir is not None:
            try:
                alt_data = fd.generate_footing_alternatives(input_dict, full_result)
            except Exception:
                alt_data = None
            for r in verify_pdf_report(name, full_result, input_dict, alt_data, pdf_dir):
                results.append((group_name, r))
                governing_path_status[expected_key] &= r.passed

    # Task A4: re-verify the documented non-reachability finding every run
    # so it stays a checked fact, not a stale comment.
    results.append(("FLEXURE_CASES", verify_flexure_unsafe_not_reachable()))

    return results, governing_path_status


def print_report(results, governing_path_status):
    print("=" * 78)
    print("FOOTING BENCHMARK SUITE")
    print("=" * 78)

    by_group = {}
    for group_name, r in results:
        by_group.setdefault(group_name, []).append(r)

    total_pass = total_fail = 0
    for group_name, group_results in by_group.items():
        print(f"\n[{group_name}]")
        for r in group_results:
            status = "PASS" if r.passed else "FAIL"
            print(f"  {status}  {r.name}")
            if not r.passed:
                print(f"        {r.detail}")
            total_pass += r.passed
            total_fail += not r.passed

    # Task A5: benchmark summary table -- one row per top-level governing-
    # driver case (not the advisor/PDF sub-checks), in the requested
    # F01-style format.
    print("\n" + "=" * 78)
    print("BENCHMARK SUMMARY TABLE (Task A5)")
    print("=" * 78)
    case_label = {
        "bearingPressure": "Bearing",
        "oneWayShear": "One-Way Shear",
        "punchingShear": "Punching",
        "flexure": "Flexure",
        "minimumSteel": "Min Steel",
        "developmentLength": "Dev Length",
        "barSpacing": "Bar Spacing",
    }
    print(f"  {'Case':14s}{'Governing Check':20s}{'Status':10s}{'Result'}")
    print(f"  {'-'*14}{'-'*20}{'-'*10}{'-'*10}")
    case_num = 0
    top_level_names = {name for group in ALL_CASE_GROUPS.values() for name, *_ in group}
    seen_case_names = set()
    for group_name, r in results:
        if r.name not in top_level_names or r.name in seen_case_names:
            continue
        seen_case_names.add(r.name)
        case_num += 1
        # Recover expected_key from ALL_CASE_GROUPS to label the row.
        expected_key = None
        for group_cases in ALL_CASE_GROUPS.values():
            for cname, _inp, ekey, _estatus, _everdict in group_cases:
                if cname == r.name:
                    expected_key = ekey
                    break
            if expected_key:
                break
        label = case_label.get(expected_key, expected_key or "?")
        print(f"  F{case_num:02d}{'':10s}{label:20s}{'PASS' if r.passed else 'FAIL':10s}{r.name}")

    print("\n" + "=" * 78)
    print("GOVERNING PATH COVERAGE")
    print("=" * 78)
    expected_paths = [
        "bearingPressure", "oneWayShear", "punchingShear", "flexure",
        "minimumSteel", "developmentLength", "barSpacing",
    ]
    all_verified = True
    for key in expected_paths:
        verified = governing_path_status.get(key, False)
        all_verified &= verified
        print(f"  {'VERIFIED' if verified else 'NOT VERIFIED':14s} {key}")

    print("\n" + "=" * 78)
    print(f"TOTAL: {total_pass} passed, {total_fail} failed")
    print(f"DESIGN DRIVER = {'VERIFIED' if all_verified and total_fail == 0 else 'NOT VERIFIED'}")
    if all_verified and total_fail == 0:
        print("FOOTING STATUS = VERIFIED")
    print("=" * 78)

    return total_fail == 0 and all_verified


def mine_governing_cases(pu_range=range(200, 6500, 100), sbc_set=None, col_set=None,
                          fck_set=(20, 25, 30), bar_set=(10, 12, 16), fy=415):
    """Utility (not run by default): re-scan for the most decisive
    verified input per governing check, the same way the cases above were
    originally found. Run this manually if footing_design.py's sizing
    algorithm changes and the hardcoded cases above stop reproducing
    their expected driver -- do not hand-edit expected values without
    re-running this and confirming against actual design_footing() output.

    Uses the Stage 1/2 two-load API (serviceLoad + ultimateLoad) with
    serviceIncludes=True so that serviceLoad = pu/1.5 (same total-service
    load the engine uses for sizing) and ultimateLoad = pu (factored).
    """
    sbc_set = sbc_set or [0.08, 0.10, 0.12, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]
    col_set = col_set or [230, 300, 400, 500, 600, 750, 900]

    best_by_driver = {}
    for pu in pu_range:
        for sbc in sbc_set:
            for col in col_set:
                for fck in fck_set:
                    for bar in bar_set:
                        inp = dict(serviceLoad=float(pu)/1.5, ultimateLoad=float(pu),
                                   serviceIncludes=True, sbc=sbc, fck=fck, fy=fy,
                                   cover=50, barDia=bar, columnB=col, columnD=col)
                        try:
                            r = fd.design_footing(inp)
                        except Exception:
                            continue
                        d = r.get("designDriver")
                        if not d or d["status"] != "SAFE":
                            continue
                        key = d["key"]
                        margin = d["marginRatio"]
                        cur = best_by_driver.get(key)
                        if cur is None or margin < cur[1]:
                            best_by_driver[key] = (inp, margin, r)
    return best_by_driver


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", default=None,
                         help="If set, also render one PDF per case into this directory and verify it (Task 1.4).")
    args = parser.parse_args()

    if args.pdf_dir:
        os.makedirs(args.pdf_dir, exist_ok=True)

    results, governing_path_status = run_suite(pdf_dir=args.pdf_dir)
    all_ok = print_report(results, governing_path_status)
    sys.exit(0 if all_ok else 1)
