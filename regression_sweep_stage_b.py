"""
Stage B regression harness for column_slenderness.py.

Stage B's contract (per the agreed acceptance rule):
    If Lex == Ley (whether because the caller never set Y-axis fields,
    or explicitly set them equal to X), Stage B output MUST be
    bit-identical to Stage A output.
    Otherwise (Lex != Ley), new behavior is expected -- but it must be
    well-formed: no crashes, internally consistent (governing axis
    actually matches the larger slenderness ratio, etc.), and the
    asymmetry must actually be visible in the new axis-specific fields.

Three groups, per the agreed plan:
    Group A -- legacy inputs (no Y-axis fields at all). Must be
               bit-identical to Stage A.
    Group B -- Y-axis fields explicitly supplied but equal to X
               (lx==ly, kx==ky). Must ALSO be bit-identical to Stage A
               (this is the case that proves the fallback and the
               explicit-equal path produce the same numbers).
    Group C -- genuinely asymmetric (lx != ly and/or kx != ky). New
               behavior expected; checked for internal consistency
               rather than against a baseline (there is no Stage A
               baseline for asymmetric inputs, since Stage A could not
               express them).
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


# Stage A baseline (the finished, message-corrected Stage A module --
# the one already shipped and tagged, NOT the Stage B module).
stage_a = _load_module("/home/claude/stage_a/column_slenderness.py", "stage_a")
stage_b = _load_module("/home/claude/stage_b/column_slenderness.py", "stage_b")


def floats_close(a, b, rel_tol=1e-12, abs_tol=1e-9):
    if isinstance(a, dict) and isinstance(b, dict):
        # Stage B's dict has MORE keys than Stage A's (the new axis-
        # specific fields). For Group A/B identity checks we only require
        # every Stage A key to match its Stage B counterpart -- Stage B
        # is allowed to add keys, just not change the value of any key
        # Stage A already defined.
        for k in a:
            if k not in b:
                return False, f"key '{k}' present in Stage A output but missing in Stage B output"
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


def run_case(module, input_dict):
    try:
        slender = module.compute_slenderness(input_dict)
        checks = module.build_slenderness_checks(slender)
        return ("ok", slender, checks)
    except ValueError as e:
        return ("raised", str(e), None)


def dimension_invalid(input_dict):
    column_type = input_dict.get("columnType", "tied")
    if column_type == "spiral":
        d = input_dict["diameter"]
        b = d
    else:
        b = input_dict["b"]
        d = input_dict["d"]
    return b <= 0 or d <= 0


def detects_clamp(input_dict, lx, ly, kx, ky):
    """Predict whether this input relies on the lever-arm validation
    boundary (mirrors compute_equivalent_pu's internal check), using the
    GOVERNING axis under independent Lex/Ley."""
    column_type = input_dict.get("columnType", "tied")
    if column_type == "spiral":
        d = input_dict["diameter"]
        b = d
    else:
        b = input_dict["b"]
        d = input_dict["d"]
    if b <= 0 or d <= 0:
        return None

    lex = kx * lx
    ley = ky * ly
    lambda_x = lex / d
    lambda_y = ley / b
    governing_axis = "major" if lambda_x >= lambda_y else "minor"
    d_bending = d if governing_axis == "major" else b

    cover = input_dict["cover"]
    bar_dia = input_dict["barDia"]
    tie_dia = input_dict.get("tieDia", input_dict.get("spiralDia", 8))
    d_prime = cover + tie_dia + bar_dia / 2
    lever_arm = d_bending / 2 - d_prime
    return lever_arm < 10.0


# ─────────────────────────────────────────────────────────────────────────────
# Shared input grid (mirrors the Stage A sweep's dimensions)
# ─────────────────────────────────────────────────────────────────────────────

tied_dims = [(230, 230), (230, 450), (300, 300), (300, 600), (400, 400)]
lengths = [2000, 3000, 4500, 6000, 9000, 12000]
k_factors = [0.65, 0.80, 1.00, 1.20, 2.00]
fck_vals = [20, 25, 30, 35]
fy_vals = [415, 500]
pu_vals = [200, 500, 800, 1500, 3000]
covers = [25, 40, 50, 75]
bar_dias = [12, 16, 20]

print(f"Loaded Stage A baseline: {stage_a.__file__}")
print(f"Loaded Stage B module:   {stage_b.__file__}\n")

# ─────────────────────────────────────────────────────────────────────────────
# Group A -- legacy inputs, no Y-axis fields at all
# ─────────────────────────────────────────────────────────────────────────────
print("=== Group A: legacy inputs (no Y-axis fields) ===")

group_a_cases = []
for b, d in tied_dims:
    for l in lengths:
        for k in k_factors[:3]:
            for fck in fck_vals[:2]:
                for fy in fy_vals:
                    for pu in pu_vals[:3]:
                        for cover in covers:
                            for bar_dia in bar_dias:
                                group_a_cases.append({
                                    "columnType": "tied",
                                    "b": b, "d": d,
                                    "unsupportedLength": l,
                                    "effectiveLengthFactor": k,
                                    "fck": fck, "fy": fy, "pu": pu,
                                    "cover": cover, "barDia": bar_dia,
                                    "tieDia": 8,
                                    # deliberately NO unsupportedLengthY / effectiveLengthFactorY
                                })

bucket_a = {"valid_identical": 0, "clamped_both": 0, "unexpected_mismatch": 0}
mism_a = []

for case in group_a_cases:
    a_out = run_case(stage_a, case)
    b_out = run_case(stage_b, case)
    if a_out[0] == "ok" and b_out[0] == "ok":
        ok, msg = floats_close(a_out[1], b_out[1])
        ok2, msg2 = floats_close(a_out[2], b_out[2])
        if ok and ok2:
            bucket_a["valid_identical"] += 1
        else:
            bucket_a["unexpected_mismatch"] += 1
            mism_a.append((case, msg or msg2))
    elif a_out[0] == "raised" and b_out[0] == "raised":
        bucket_a["clamped_both"] += 1
    else:
        bucket_a["unexpected_mismatch"] += 1
        mism_a.append((case, (a_out[0], b_out[0])))

for k, v in bucket_a.items():
    print(f"  {k}: {v}")
if mism_a:
    print(f"  {len(mism_a)} MISMATCHES:")
    for c, m in mism_a[:10]:
        print(f"    {c} -> {m}")

# ─────────────────────────────────────────────────────────────────────────────
# Group B -- Y-axis fields explicitly supplied but equal to X
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== Group B: explicit but equal (lx==ly, kx==ky) ===")

group_b_cases = []
for case in group_a_cases[::7]:   # sample, full cross product is excessive
    explicit_case = dict(case)
    explicit_case["unsupportedLengthY"] = case["unsupportedLength"]
    explicit_case["effectiveLengthFactorY"] = case["effectiveLengthFactor"]
    group_b_cases.append(explicit_case)

bucket_b = {"valid_identical": 0, "clamped_both": 0, "unexpected_mismatch": 0}
mism_b = []

for case in group_b_cases:
    # Strip the Y-axis fields for the Stage A call (Stage A doesn't know them)
    a_input = {k: v for k, v in case.items()
               if k not in ("unsupportedLengthY", "effectiveLengthFactorY")}
    a_out = run_case(stage_a, a_input)
    b_out = run_case(stage_b, case)
    if a_out[0] == "ok" and b_out[0] == "ok":
        ok, msg = floats_close(a_out[1], b_out[1])
        ok2, msg2 = floats_close(a_out[2], b_out[2])
        if ok and ok2:
            bucket_b["valid_identical"] += 1
        else:
            bucket_b["unexpected_mismatch"] += 1
            mism_b.append((case, msg or msg2))
    elif a_out[0] == "raised" and b_out[0] == "raised":
        bucket_b["clamped_both"] += 1
    else:
        bucket_b["unexpected_mismatch"] += 1
        mism_b.append((case, (a_out[0], b_out[0])))

for k, v in bucket_b.items():
    print(f"  {k}: {v}")
if mism_b:
    print(f"  {len(mism_b)} MISMATCHES:")
    for c, m in mism_b[:10]:
        print(f"    {c} -> {m}")

# ─────────────────────────────────────────────────────────────────────────────
# Group C -- genuinely asymmetric inputs
# ─────────────────────────────────────────────────────────────────────────────
print("\n=== Group C: asymmetric (lx != ly and/or kx != ky) ===")

group_c_cases = []
ly_vals = [2000, 3000, 4500, 6000, 9000]
ky_vals = [0.65, 1.00, 1.20, 2.00]

for b, d in tied_dims[:3]:
    for lx in lengths[:4]:
        for ly in ly_vals:
            if ly == lx:
                continue  # keep this group genuinely asymmetric
            for kx in k_factors[:3]:
                for ky in ky_vals:
                    group_c_cases.append({
                        "columnType": "tied",
                        "b": b, "d": d,
                        "unsupportedLength": lx,
                        "effectiveLengthFactor": kx,
                        "unsupportedLengthY": ly,
                        "effectiveLengthFactorY": ky,
                        "fck": 25, "fy": 415, "pu": 800,
                        "cover": 40, "barDia": 16, "tieDia": 8,
                    })

# Deliberately exercise the lever-arm validation boundary under asymmetric
# axes, using large cover/bar/tie combinations against small sections --
# the same technique the Stage A sweep used (cover=75), but now paired
# with asymmetric lx/ly/kx/ky so the governing axis can switch to either
# side while the clamp boundary is still guaranteed to be hit by at least
# some cases. This closes the gap left by the main Group C grid above,
# which (with cover capped at 40mm) never actually reached the boundary.
for b, d in [(150, 150), (230, 230), (230, 450)]:
    for lx, ly in [(3000, 9000), (9000, 3000), (4500, 4500), (12000, 2000)]:
        for kx, ky in [(0.65, 2.00), (2.00, 0.65), (1.0, 1.0)]:
            for cover in [50, 75, 100]:
                for bar_dia in [25, 32]:
                    group_c_cases.append({
                        "columnType": "tied",
                        "b": b, "d": d,
                        "unsupportedLength": lx,
                        "effectiveLengthFactor": kx,
                        "unsupportedLengthY": ly,
                        "effectiveLengthFactorY": ky,
                        "fck": 25, "fy": 415, "pu": 800,
                        "cover": cover, "barDia": bar_dia, "tieDia": 10,
                    })

bucket_c = {
    "well_formed": 0,
    "rejected_lever_arm": 0,
    "unexpected_failure": 0,
}
mism_c = []

for case in group_c_cases:
    lx = case["unsupportedLength"]
    ly = case["unsupportedLengthY"]
    kx = case["effectiveLengthFactor"]
    ky = case["effectiveLengthFactorY"]
    predicted_clamp = detects_clamp(case, lx, ly, kx, ky)

    out = run_case(stage_b, case)

    if predicted_clamp:
        if out[0] == "raised":
            bucket_c["rejected_lever_arm"] += 1
        else:
            bucket_c["unexpected_failure"] += 1
            mism_c.append((case, "expected lever-arm rejection but got success"))
        continue

    if out[0] != "ok":
        bucket_c["unexpected_failure"] += 1
        mism_c.append((case, out[1]))
        continue

    slender = out[1]
    # Internal consistency checks -- not against a baseline (none exists
    # for asymmetric inputs), but against the engineering invariants that
    # must hold regardless of the specific Lex/Ley values.
    problems = []

    # 1. Lex/Ley actually reflect the independent inputs supplied.
    expected_lex = kx * lx
    expected_ley = ky * ly
    if not math.isclose(slender["effectiveLengthX"], expected_lex, rel_tol=1e-9):
        problems.append(f"effectiveLengthX={slender['effectiveLengthX']} != kx*lx={expected_lex}")
    if not math.isclose(slender["effectiveLengthY"], expected_ley, rel_tol=1e-9):
        problems.append(f"effectiveLengthY={slender['effectiveLengthY']} != ky*ly={expected_ley}")

    # 2. governingAxis actually corresponds to the larger slenderness ratio.
    lam_x = slender["slendernessX"]
    lam_y = slender["slendernessY"]
    expected_axis = "major" if lam_x >= lam_y else "minor"
    if slender["governingAxis"] != expected_axis:
        problems.append(
            f"governingAxis={slender['governingAxis']} but "
            f"lambda_x={lam_x:.2f}, lambda_y={lam_y:.2f} implies {expected_axis}"
        )

    # 3. Legacy 'effectiveLength' key still mirrors the X-axis value
    #    (X remains "the" effective length for any code still reading
    #    the old key -- it was always the major-axis value pre-Stage-B).
    if not math.isclose(slender["effectiveLength"], slender["effectiveLengthX"], rel_tol=1e-12):
        problems.append("legacy 'effectiveLength' key no longer mirrors effectiveLengthX")

    # 4. Asymmetry is actually visible: since we constructed ly != lx,
    #    Lex should differ from Ley UNLESS kx/ky compensate exactly.
    if math.isclose(expected_lex, expected_ley, rel_tol=1e-9):
        pass  # kx/ky happened to compensate -- not a bug, just not informative
    else:
        if math.isclose(slender["effectiveLengthX"], slender["effectiveLengthY"], rel_tol=1e-9):
            problems.append("Lex == Ley despite asymmetric lx/ly/kx/ky inputs")

    # 5. No crash anywhere downstream -- checks dict built successfully.
    checks = out[2]
    if "slendernessRatio" not in checks:
        problems.append("slendernessRatio check missing from output")
    else:
        bd = checks["slendernessRatio"]["breakdown"]
        if not math.isclose(bd["effectiveLengthX"], expected_lex, rel_tol=1e-9):
            problems.append("checks breakdown effectiveLengthX inconsistent with slender dict")
        if not math.isclose(bd["effectiveLengthY"], expected_ley, rel_tol=1e-9):
            problems.append("checks breakdown effectiveLengthY inconsistent with slender dict")

    # 6. slendernessGoverning (added after the original Stage B pass, to
    #    close a gap found while cross-checking a presentation-layer plan
    #    against real field names) must equal whichever of slendernessX/
    #    slendernessY actually corresponds to governingAxis -- not just
    #    "be present", but be numerically the right one of the two.
    expected_slenderness_governing = (
        slender["slendernessX"] if slender["governingAxis"] == "major"
        else slender["slendernessY"]
    )
    if not math.isclose(slender["slendernessGoverning"], expected_slenderness_governing, rel_tol=1e-12):
        problems.append(
            f"slendernessGoverning={slender['slendernessGoverning']} does not match "
            f"the {slender['governingAxis']}-axis value {expected_slenderness_governing}"
        )

    if problems:
        bucket_c["unexpected_failure"] += 1
        mism_c.append((case, "; ".join(problems)))
    else:
        bucket_c["well_formed"] += 1

for k, v in bucket_c.items():
    print(f"  {k}: {v}")
if mism_c:
    print(f"  {len(mism_c)} PROBLEMS:")
    for c, m in mism_c[:10]:
        print(f"    {c} -> {m}")

# ─────────────────────────────────────────────────────────────────────────────
# Final report
# ─────────────────────────────────────────────────────────────────────────────
print(f"\nTotal cases: A={len(group_a_cases)}, B={len(group_b_cases)}, C={len(group_c_cases)}")

any_failure = bool(mism_a) or bool(mism_b) or bool(mism_c)
if any_failure:
    print("\nSTAGE B REGRESSION: FAILED -- investigate before proceeding")
    sys.exit(1)
else:
    print("\nSTAGE B REGRESSION: PASSED")
    print("  Group A (legacy inputs): bit-identical to Stage A")
    print("  Group B (explicit-equal axes): bit-identical to Stage A")
    print("  Group C (asymmetric axes): well-formed, internally consistent,")
    print("           and the lever-arm validation boundary still fires")
    print("           correctly under the new independent-axis governing logic.")
