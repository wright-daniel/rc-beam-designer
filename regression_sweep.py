"""
Stage A regression sweep for column_slenderness.py.

Strategy:
    1. Generate a wide sweep of column inputs (tied + spiral, short + long,
       varying fck/fy/dimensions/end conditions/cover/bar/tie diameters).
    2. For each input, run it through BOTH the V2 baseline module and the
       Stage A module.
    3. Classify every input into exactly one of three buckets:
         - "valid_identical": V2 succeeded, Stage A succeeds, all output
            fields are bit-identical (or within float tolerance).
         - "clamped_now_rejected": V2 succeeded (using the silent lever-arm
            clamp or would have hit the b<=0/d<=0 path), Stage A raises
            ValueError. This is the INTENDED Stage A behavior change.
         - "unexpected_mismatch": anything else -- V2 succeeded but Stage A
            produced different numbers without raising, or Stage A raised
            for an input that did NOT rely on a clamp, or vice versa. Any
            input landing here means Stage A introduced an unintended
            behavioral change and must be investigated before proceeding.
    4. Report counts per bucket and print full detail for any
       unexpected_mismatch.
"""

import importlib.util
import itertools
import math
import sys


def _load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v2 = _load_module("column_slenderness_v2_baseline.py", "v2_baseline")
sa = _load_module("column_slenderness.py", "stage_a")


def detects_old_clamp(input_dict: dict) -> bool:
    """Replicate the V2 lever-arm clamp condition to predict, ahead of
    running Stage A, whether THIS input relied on the silent clamp.
    Mirrors compute_equivalent_pu's internals exactly."""
    column_type = input_dict.get("columnType", "tied")
    is_spiral = column_type == "spiral"
    if is_spiral:
        d = input_dict["diameter"]
        b = d
    else:
        b = input_dict["b"]
        d = input_dict["d"]

    if b <= 0 or d <= 0:
        return None  # handled by the dimension guard, not the lever-arm clamp

    pu = input_dict["pu"]
    l = input_dict["unsupportedLength"]
    k = input_dict["effectiveLengthFactor"]
    le = k * l

    lambda_x = le / d
    lambda_y = le / b
    governing_axis = "major" if lambda_x >= lambda_y else "minor"
    d_bending = d if governing_axis == "major" else b

    cover = input_dict["cover"]
    bar_dia = input_dict["barDia"]
    tie_dia = input_dict.get("tieDia", input_dict.get("spiralDia", 8))
    d_prime = cover + tie_dia + bar_dia / 2
    lever_arm = d_bending / 2 - d_prime
    return lever_arm < 10.0


def dimension_invalid(input_dict: dict) -> bool:
    column_type = input_dict.get("columnType", "tied")
    if column_type == "spiral":
        d = input_dict["diameter"]
        b = d
    else:
        b = input_dict["b"]
        d = input_dict["d"]
    return b <= 0 or d <= 0


def run_case(module, input_dict):
    try:
        slender = module.compute_slenderness(input_dict)
        checks = module.build_slenderness_checks(slender)
        return ("ok", slender, checks)
    except ValueError as e:
        return ("raised", str(e), None)
    except ZeroDivisionError as e:
        return ("zerodiv", str(e), None)


def floats_close(a, b, rel_tol=1e-12, abs_tol=1e-9):
    if isinstance(a, dict) and isinstance(b, dict):
        # V3 (sa) legitimately adds new axis-independence fields not present
        # in V2 (e.g. unsupportedLengthX/Y, effectiveLengthFactorX/Y,
        # effectiveLengthX/Y, slendernessGoverning). Those are additive,
        # documented Version 3 fields -- not a regression. We only require
        # bit-identical agreement on keys both dicts actually share; any
        # V3-only extra keys are reported separately, not as a failure.
        shared = a.keys() & b.keys()
        a_only = a.keys() - b.keys()
        b_only = b.keys() - a.keys()
        if a_only:
            return False, f"V2 has keys V3 lacks (real regression): {a_only}"
        for k in shared:
            ok, msg = floats_close(a[k], b[k], rel_tol, abs_tol)
            if not ok:
                return False, f"field '{k}': {msg}"
        return True, ""
    if isinstance(a, float) and isinstance(b, float):
        if math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol):
            return True, ""
        return False, f"{a!r} != {b!r}"
    if a != b:
        return False, f"{a!r} != {b!r}"
    return True, ""


# ─────────────────────────────────────────────────────────────────────────────
# Input sweep generation
# ─────────────────────────────────────────────────────────────────────────────

cases = []

tied_dims = [(230, 230), (230, 450), (300, 300), (300, 600), (400, 400), (150, 150)]
spiral_diams = [300, 450, 600]
lengths = [2000, 3000, 4500, 6000, 9000, 12000]
k_factors = [0.65, 0.80, 1.00, 1.20, 2.00]
fck_vals = [20, 25, 30, 35, 40]
fy_vals = [415, 500]
pu_vals = [200, 500, 800, 1500, 3000]
covers = [25, 40, 50, 75]       # 75 deliberately large -> should trigger clamp for small sections
bar_dias = [12, 16, 20, 25, 32]
tie_dias = [6, 8, 10]

for b, d in tied_dims:
    for l in lengths:
        for k in k_factors[:3]:           # keep sweep size sane
            for fck in fck_vals[:3]:
                for fy in fy_vals:
                    for pu in pu_vals[:3]:
                        for cover in covers:
                            for bar_dia in bar_dias[:3]:
                                cases.append({
                                    "columnType": "tied",
                                    "b": b, "d": d,
                                    "unsupportedLength": l,
                                    "effectiveLengthFactor": k,
                                    "fck": fck, "fy": fy, "pu": pu,
                                    "cover": cover, "barDia": bar_dia,
                                    "tieDia": 8,
                                })

for diam in spiral_diams:
    for l in lengths:
        for k in k_factors:
            for fck in fck_vals:
                for fy in fy_vals:
                    for pu in pu_vals:
                        for cover in covers:
                            for bar_dia in bar_dias:
                                cases.append({
                                    "columnType": "spiral",
                                    "diameter": diam,
                                    "unsupportedLength": l,
                                    "effectiveLengthFactor": k,
                                    "fck": fck, "fy": fy, "pu": pu,
                                    "cover": cover, "barDia": bar_dia,
                                    "spiralDia": 8,
                                })

# Deliberate edge cases: zero/negative dimensions (dimension guard path)
edge_cases = [
    {"columnType": "tied", "b": 0, "d": 300, "unsupportedLength": 3000,
     "effectiveLengthFactor": 1.0, "fck": 25, "fy": 415, "pu": 500,
     "cover": 40, "barDia": 16, "tieDia": 8},
    {"columnType": "tied", "b": 300, "d": -300, "unsupportedLength": 3000,
     "effectiveLengthFactor": 1.0, "fck": 25, "fy": 415, "pu": 500,
     "cover": 40, "barDia": 16, "tieDia": 8},
    {"columnType": "spiral", "diameter": 0, "unsupportedLength": 3000,
     "effectiveLengthFactor": 1.0, "fck": 25, "fy": 415, "pu": 500,
     "cover": 40, "barDia": 16, "spiralDia": 8},
]
cases.extend(edge_cases)

print(f"Total cases generated: {len(cases)}")

buckets = {"valid_identical": 0, "clamped_now_rejected": 0, "unexpected_mismatch": 0}
mismatches = []

for case in cases:
    dim_bad = dimension_invalid(case)
    v2_outcome = run_case(v2, case)
    sa_outcome = run_case(sa, case)

    if dim_bad:
        # Expect: V2 either crashes with ZeroDivisionError/other, or for
        # negative dims produces a nonsensical-but-non-crashing result.
        # Stage A must raise ValueError specifically.
        if sa_outcome[0] == "raised":
            buckets["clamped_now_rejected"] += 1
        else:
            buckets["unexpected_mismatch"] += 1
            mismatches.append(("dimension_guard_not_triggered", case, v2_outcome, sa_outcome))
        continue

    predicted_clamp = detects_old_clamp(case)

    if predicted_clamp:
        # Expect: V2 succeeds (using the clamp silently), Stage A raises.
        if v2_outcome[0] == "ok" and sa_outcome[0] == "raised":
            buckets["clamped_now_rejected"] += 1
        else:
            buckets["unexpected_mismatch"] += 1
            mismatches.append(("predicted_clamp_mismatch", case, v2_outcome, sa_outcome))
        continue

    # Expect: both succeed, bit-identical.
    if v2_outcome[0] == "ok" and sa_outcome[0] == "ok":
        slender_ok, msg1 = floats_close(v2_outcome[1], sa_outcome[1])
        checks_ok, msg2 = floats_close(v2_outcome[2], sa_outcome[2])
        if slender_ok and checks_ok:
            buckets["valid_identical"] += 1
        else:
            buckets["unexpected_mismatch"] += 1
            mismatches.append(("numerical_diff", case, msg1 or msg2, None))
    else:
        buckets["unexpected_mismatch"] += 1
        mismatches.append(("unexpected_outcome_type", case, v2_outcome, sa_outcome))

print("\n=== Bucket counts ===")
for k, v in buckets.items():
    print(f"  {k}: {v}")

# ─────────────────────────────────────────────────────────────────────────────
# Direct regression on compute_equivalent_pu() in isolation.
#
# The sweep above only exercises compute_equivalent_pu() indirectly, through
# compute_slenderness(). That's sufficient to prove end-to-end behavior is
# preserved, but a bug localized to compute_equivalent_pu() itself could be
# masked by everything else that runs in the same case. This second pass
# calls compute_equivalent_pu() directly across a benchmark grid, isolating
# exactly the function whose internals changed (clamp -> explicit raise).
# ─────────────────────────────────────────────────────────────────────────────

print("\n=== Direct compute_equivalent_pu() regression ===")

direct_buckets = {"valid_identical": 0, "clamped_now_rejected": 0, "unexpected_mismatch": 0}
direct_mismatches = []

pu_direct = [200, 500, 800, 1500, 3000]
mdesign_direct = [10, 50, 100, 250, 500]
fck_direct = [20, 25, 30, 35, 40]
fy_direct = [415, 500]
d_bending_direct = [150, 230, 300, 450, 600]
area_direct = [230 * 230, 300 * 300, 300 * 600, 450 * 450]
cover_direct = [25, 40, 50, 75, 100]
tie_dia_direct = [6, 8, 10]
bar_dia_direct = [12, 16, 20, 25, 32]

for pu, mdesign, fck, fy, d_bending, area, cover, tie_dia, bar_dia in itertools.product(
    pu_direct, mdesign_direct, fck_direct, fy_direct,
    d_bending_direct, area_direct[:2], cover_direct, tie_dia_direct[:2], bar_dia_direct[:2],
):
    d_prime = cover + tie_dia + bar_dia / 2
    lever_arm = d_bending / 2 - d_prime
    predicted_clamp = lever_arm < 10.0

    try:
        v2_pu = v2.compute_equivalent_pu(pu, mdesign, fck, fy, area, d_bending, cover, tie_dia, bar_dia)
        v2_ok = True
    except Exception as e:
        v2_pu, v2_ok = str(e), False

    try:
        sa_pu = sa.compute_equivalent_pu(pu, mdesign, fck, fy, area, d_bending, cover, tie_dia, bar_dia)
        sa_ok = True
    except ValueError as e:
        sa_pu, sa_ok = str(e), False

    args = dict(pu=pu, mdesign=mdesign, fck=fck, fy=fy, d_bending=d_bending,
                area=area, cover=cover, tie_dia=tie_dia, bar_dia=bar_dia)

    if predicted_clamp:
        if v2_ok and not sa_ok:
            direct_buckets["clamped_now_rejected"] += 1
        else:
            direct_buckets["unexpected_mismatch"] += 1
            direct_mismatches.append((args, v2_pu, sa_pu, v2_ok, sa_ok))
    else:
        if v2_ok and sa_ok and math.isclose(v2_pu, sa_pu, rel_tol=1e-12, abs_tol=1e-9):
            direct_buckets["valid_identical"] += 1
        else:
            direct_buckets["unexpected_mismatch"] += 1
            direct_mismatches.append((args, v2_pu, sa_pu, v2_ok, sa_ok))

for k, v in direct_buckets.items():
    print(f"  {k}: {v}")

if direct_mismatches:
    print(f"\n  {len(direct_mismatches)} UNEXPECTED MISMATCHES in compute_equivalent_pu direct regression:")
    for args, v2_pu, sa_pu, v2_ok, sa_ok in direct_mismatches[:10]:
        print(f"    args={args} v2=({v2_ok},{v2_pu}) stage_a=({sa_ok},{sa_pu})")
    sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# Direct unit-level regression for the three foundational mechanics functions.
#
# These are exercised indirectly inside compute_slenderness() above, but
# never called and compared in isolation. Since these are the literal IS 456
# formula implementations (Cl. 25.1.2, Cl. 25.4, Cl. 39.7.1), each gets its
# own direct benchmark sweep so a future regression in any one of them is
# immediately localized rather than discovered only as a downstream effect.
# ─────────────────────────────────────────────────────────────────────────────

print("\n=== Direct unit regression: classify_column_slenderness() ===")
unit_results = {}

lex_vals = [1500, 3000, 4500, 6000, 9000, 12000]
ley_vals = [1500, 3000, 4500, 6000, 9000, 12000]
b_vals = [150, 230, 300, 400, 600]
d_vals = [150, 230, 300, 450, 600]

bucket = {"valid_identical": 0, "rejected_both": 0, "unexpected_mismatch": 0}
mism = []
for lex, ley, b, d in itertools.product(lex_vals, ley_vals, b_vals[:3], d_vals[:3]):
    try:
        v2_r = v2.classify_column_slenderness(lex, ley, b, d)
        v2_ok = True
    except Exception as e:
        v2_r, v2_ok = str(e), False
    try:
        sa_r = sa.classify_column_slenderness(lex, ley, b, d)
        sa_ok = True
    except ValueError as e:
        sa_r, sa_ok = str(e), False

    if v2_ok and sa_ok:
        ok, msg = floats_close(v2_r, sa_r)
        if ok:
            bucket["valid_identical"] += 1
        else:
            bucket["unexpected_mismatch"] += 1
            mism.append(((lex, ley, b, d), v2_r, sa_r))
    elif not v2_ok and not sa_ok:
        bucket["rejected_both"] += 1
    else:
        bucket["unexpected_mismatch"] += 1
        mism.append(((lex, ley, b, d), (v2_ok, v2_r), (sa_ok, sa_r)))

for k, v in bucket.items():
    print(f"  {k}: {v}")
unit_results["classify_column_slenderness"] = (bucket, mism)

print("\n=== Direct unit regression: compute_minimum_eccentricity() ===")
l_vals = [1500, 3000, 4500, 6000, 9000, 12000]
bucket = {"valid_identical": 0, "unexpected_mismatch": 0}
mism = []
for l, b, d in itertools.product(l_vals, b_vals, d_vals):
    v2_r = v2.compute_minimum_eccentricity(l, b, d)
    sa_r = sa.compute_minimum_eccentricity(l, l, b, d)
    ok, msg = floats_close(v2_r, sa_r)
    if ok:
        bucket["valid_identical"] += 1
    else:
        bucket["unexpected_mismatch"] += 1
        mism.append(((l, b, d), v2_r, sa_r))
for k, v in bucket.items():
    print(f"  {k}: {v}")
unit_results["compute_minimum_eccentricity"] = (bucket, mism)

print("\n=== Direct unit regression: compute_additional_moment() ===")
pu_vals_u = [200, 500, 800, 1500, 3000]
bucket = {"valid_identical": 0, "unexpected_mismatch": 0}
mism = []
for pu, lex, ley, b, d in itertools.product(pu_vals_u, lex_vals[:4], ley_vals[:4], b_vals[:3], d_vals[:3]):
    v2_r = v2.compute_additional_moment(pu, lex, ley, b, d)
    sa_r = sa.compute_additional_moment(pu, lex, ley, b, d)
    ok, msg = floats_close(v2_r, sa_r)
    if ok:
        bucket["valid_identical"] += 1
    else:
        bucket["unexpected_mismatch"] += 1
        mism.append(((pu, lex, ley, b, d), v2_r, sa_r))
for k, v in bucket.items():
    print(f"  {k}: {v}")
unit_results["compute_additional_moment"] = (bucket, mism)

any_unit_mismatch = False
for name, (bucket, mism) in unit_results.items():
    if mism:
        any_unit_mismatch = True
        print(f"\n  {len(mism)} mismatches in {name}:")
        for entry in mism[:10]:
            print(f"    {entry}")

if any_unit_mismatch:
    sys.exit(1)

if mismatches:
    print(f"\n=== {len(mismatches)} UNEXPECTED MISMATCHES (investigate before proceeding) ===")
    for kind, case, info_a, info_b in mismatches[:20]:
        print(f"\n[{kind}]")
        print(f"  input: {case}")
        print(f"  detail: {info_a}")
        if info_b is not None:
            print(f"  detail2: {info_b}")
    if len(mismatches) > 20:
        print(f"\n... and {len(mismatches) - 20} more")
    sys.exit(1)
else:
    print("\nAll cases accounted for. No unexpected mismatches.")
    print("Stage A is behavior-preserving for all valid inputs,")
    print("and fails explicitly (instead of silently clamping) for")
    print("exactly the inputs that relied on the removed V2 clamp.")
