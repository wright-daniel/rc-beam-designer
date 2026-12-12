"""
column_slenderness.py
IS 456:2000 slenderness and long-column additional moment module.

Computes:
    effective length (Le = k × L)
    slenderness ratios (λ = Le / lateral dimension)
    short vs. long column classification (IS 456 Cl. 25.1.2)
    additional moments (IS 456 Cl. 39.7.1)
    minimum eccentricity moments (IS 456 Cl. 25.4)
    equivalent design axial load (Pu_design) for the existing column engine

This module is pure mechanics: it knows nothing about bars, ties, spirals,
optimizers, checks, or the UI. Its only output consumed by the column engine
is Pu_design -- a single kN value that the existing axial-load design path
uses as if it were the user-supplied Pu. Every downstream check, verdict,
driver, summary, and recommendation runs unchanged against Pu_design.

Architecture note (from the design document):
    "A long column is not a new type of column. It is the same tied or
     spiral column design, except the axial load is increased because
     slenderness produces additional moments."

IS 456 references:
    Cl. 25.1.2  -- short vs. long column (λ ≤ 12 for both axes → short)
    Cl. 25.4    -- minimum eccentricity
    Cl. 39.7.1  -- additional moments for slender columns
    Table 28    -- effective length factors
"""

import math

# ─────────────────────────────────────────────────────────────────────────────
# IS 456 constants
# ─────────────────────────────────────────────────────────────────────────────

SHORT_COLUMN_SLENDERNESS_LIMIT = 12   # IS 456 Cl. 25.1.2: λ ≤ 12 for both axes → short
MINIMUM_ECCENTRICITY_FLOOR = 20       # mm, IS 456 Cl. 25.4: e_min ≥ 20 mm always

# IS 456:2000 Table 28 effective-length factors.
# Key = human-readable end condition (used in validation + UI dropdown).
# Value = k such that  Le = k × L_unsupported.
# Conservative values are used where IS 456 Table 28 departs from theory
# (e.g. 0.65 rather than the theoretical 0.5 for both-ends-fixed).
IS456_END_CONDITIONS = {
    "both_fixed":            0.65,   # both ends fixed in position and direction
    "one_fixed_one_pinned":  0.80,   # one fixed, other pinned (IS 456 conservative)
    "both_pinned":           1.00,   # both pinned (fixed in position, free rotation)
    "one_fixed_one_partial": 1.20,   # one fixed, other partially restrained
    "one_fixed_one_free":    2.00,   # cantilever (one end fixed, other free)
}


# ─────────────────────────────────────────────────────────────────────────────
# Core IS 456 mechanics (pure functions -- no side-effects, no design engine)
# ─────────────────────────────────────────────────────────────────────────────

def compute_effective_length(unsupported_length, k):
    """Le = k × L  (IS 456 Cl. 25.1.3, Table 28).
    Both values in the same unit (mm recommended); returns in the same unit.
    """
    return k * unsupported_length


def classify_column_slenderness(lex, ley, b, d):
    """IS 456 Cl. 25.1.2 slenderness classification.

    λx = lex / d  (slenderness about major axis, bending in d direction)
    λy = ley / b  (slenderness about minor axis, bending in b direction)
    Column is LONG if either λ > 12.

    For a circular (spiral) column, caller passes b = d = diameter.

    Returns a dict with both ratios, the governing axis (higher λ), and
    the isLong flag.
    """
    lambda_x = lex / d   # about major axis
    lambda_y = ley / b   # about minor axis
    is_long = (lambda_x > SHORT_COLUMN_SLENDERNESS_LIMIT or
               lambda_y > SHORT_COLUMN_SLENDERNESS_LIMIT)
    governing_axis = "major" if lambda_x >= lambda_y else "minor"
    return {
        "slendernessX":     lambda_x,
        "slendernessY":     lambda_y,
        "isLong":           is_long,
        "governingAxis":    governing_axis,
        "slendernessLimit": SHORT_COLUMN_SLENDERNESS_LIMIT,
    }


def compute_minimum_eccentricity(l, b, d):
    """IS 456 Cl. 25.4: e_min = max(L/500 + D/30, 20 mm).

    l = unsupported length (mm); b, d = cross-section dimensions (mm).
    Returns eccentricities (mm) for both bending axes -- the moment
    from minimum eccentricity is the caller's responsibility:
        Mmin = Pu (kN) × emin (mm) / 1000   → kN·m
    """
    emin_x = max(l / 500 + d / 30, MINIMUM_ECCENTRICITY_FLOOR)   # major axis
    emin_y = max(l / 500 + b / 30, MINIMUM_ECCENTRICITY_FLOOR)   # minor axis
    return {"eMinX": emin_x, "eMinY": emin_y}


def compute_additional_moment(pu, lex, ley, b, d):
    """IS 456 Cl. 39.7.1 additional moments for slender columns.

    Madd = Pu × D × (Le/D)² / 2000

    Derivation in consistent units (Pu in kN, Le and D in mm):
        eadd (mm)  = D × (Le/D)² / 2000
        Madd (kN·m) = Pu (kN) × eadd (mm) / 1000

    Returns eadd and Madd for both axes.
    """
    e_add_x = d * (lex / d) ** 2 / 2000    # mm, additional eccentricity (major axis)
    e_add_y = b * (ley / b) ** 2 / 2000    # mm, additional eccentricity (minor axis)
    madd_x = pu * e_add_x / 1000           # kN·m
    madd_y = pu * e_add_y / 1000           # kN·m
    return {
        "addEccX":    e_add_x,
        "addEccY":    e_add_y,
        "addMomentX": madd_x,
        "addMomentY": madd_y,
    }


def compute_equivalent_pu(pu, mdesign, fck, fy, area, d_bending, cover, tie_dia, bar_dia):
    """Convert (Pu, Mdesign) → Pu_design, the equivalent axial load that
    produces the same total steel demand when fed to the P-only column engine.

    Derivation for a symmetric doubly-reinforced section under Pu and Mdesign:

    Axial demand:
        (1)  Pu  = 0.4 fck (Ag − Asc) + 0.67 fy Asc
                 = 0.4 fck Ag + (0.67 fy − 0.4 fck) Asc

    Moment demand (symmetric section, lever arm ≈ D/2 − d'):
        (2)  Mdesign = 0.67 fy × Asc × lever_arm   [in N·mm]
             where d' = cover + tie_dia + bar_dia/2  (effective cover to centroid)
             lever_arm = d_bending/2 − d'

    From (2): Asc_moment = Mdesign × 10⁶ / (0.67 fy × lever_arm)   [mm²]

    The "equivalent Pu" that demands the same Asc from the P-only formula (1):
        Pu_moment = (0.4 fck × area + (0.67 fy − 0.4 fck) × Asc_moment) / 1000  [kN]

    Pu_design = max(Pu, Pu_moment)

    Units: Pu in kN, Mdesign in kN·m, fck/fy in N/mm², area and d_bending in mm².
    """
    d_prime    = cover + tie_dia + bar_dia / 2          # mm: effective cover to steel centroid
    lever_arm  = max(d_bending / 2 - d_prime, 10)       # mm: clamp ≥ 10 mm, never divide-by-zero

    asc_moment = mdesign * 1e6 / (0.67 * fy * lever_arm)   # mm²: steel needed for moment alone

    steel_coeff_kN = (0.67 * fy - 0.4 * fck) / 1000        # kN/mm²
    pu_moment = (0.4 * fck * area / 1000) + steel_coeff_kN * asc_moment   # kN

    return max(pu, pu_moment)


# ─────────────────────────────────────────────────────────────────────────────
# High-level pipeline entry points (called by design_column)
# ─────────────────────────────────────────────────────────────────────────────

def compute_slenderness(input_dict):
    """Compute all slenderness quantities from a validated column input dict.

    Works for both tied (b, d) and spiral (diameter) column types.  For spiral,
    the section is treated as equivalent square of side = diameter for the
    slenderness computation (conservative; the actual circular section has a
    larger I, but IS 456 does not provide a separate slenderness check for
    circular columns -- diameter is used as the relevant lateral dimension).

    V1 assumption: same effective length about both axes (single Le supplied
    by the user). Future versions may accept separate Lex and Ley.

    Returns a flat dict of all slenderness quantities consumed by:
        _design_*_column()  for Pu_design
        build_slenderness_checks()  for the checks dict
        build_column_summary_rows()  for the summary card
    """
    column_type = input_dict.get("columnType", "tied")
    is_spiral = column_type == "spiral"

    if is_spiral:
        d = input_dict["diameter"]   # D = b for circular
        b = d
    else:
        b = input_dict["b"]
        d = input_dict["d"]

    pu      = input_dict["pu"]             # kN
    l       = input_dict["unsupportedLength"]    # mm
    k       = input_dict["effectiveLengthFactor"]  # 0.5–2.0

    le = compute_effective_length(l, k)    # mm; same about both axes (V1)

    slend = classify_column_slenderness(le, le, b, d)

    ecc    = compute_minimum_eccentricity(l, b, d)
    moms   = compute_additional_moment(pu, le, le, b, d)

    mmin_x = pu * ecc["eMinX"] / 1000    # kN·m
    mmin_y = pu * ecc["eMinY"] / 1000    # kN·m

    # Governing axis → which Madd and emin we amplify
    if slend["governingAxis"] == "major":
        d_bending = d
        madd      = moms["addMomentX"]
        mmin      = mmin_x
    else:
        d_bending = b
        madd      = moms["addMomentY"]
        mmin      = mmin_y

    mdesign = max(madd, mmin)    # IS 456 Cl. 39.7.1: use larger of Madd and Mmin

    cover   = input_dict["cover"]
    bar_dia = input_dict["barDia"]
    tie_dia = input_dict.get("tieDia", input_dict.get("spiralDia", 8))
    area    = (math.pi / 4) * d ** 2 if is_spiral else b * d

    pu_design = compute_equivalent_pu(
        pu, mdesign, input_dict["fck"], input_dict["fy"],
        area, d_bending, cover, tie_dia, bar_dia,
    )

    return {
        # Geometry
        "unsupportedLength":    l,
        "effectiveLengthFactor": k,
        "effectiveLength":      le,
        # Slenderness
        "slendernessX":         slend["slendernessX"],
        "slendernessY":         slend["slendernessY"],
        "isLong":               slend["isLong"],
        "governingAxis":        slend["governingAxis"],
        "slendernessLimit":     SHORT_COLUMN_SLENDERNESS_LIMIT,
        # Eccentricities
        "eMinX":                ecc["eMinX"],
        "eMinY":                ecc["eMinY"],
        "eMinGoverning":        ecc["eMinX"] if slend["governingAxis"] == "major" else ecc["eMinY"],
        # Additional moments
        "addMomentX":           moms["addMomentX"],
        "addMomentY":           moms["addMomentY"],
        "addEccX":              moms["addEccX"],
        "addEccY":              moms["addEccY"],
        # Design moments
        "mMinGoverning":        mmin,
        "mAddGoverning":        madd,
        "mDesign":              mdesign,
        # Equivalent load (consumed by the column engine as if it were Pu)
        "puOriginal":           pu,
        "puDesign":             pu_design,
        "puAmplification":      pu_design / pu if pu else 1.0,
    }


def build_slenderness_checks(slender):
    """Build the four IS 456 slenderness checks from the slender dict.

    Status convention: all four checks report SAFE regardless of whether
    the column is short or long, because the structural consequence of
    slenderness (additional moment → Pu_design) has already been captured
    in the equivalent design load before the column engine ran. These checks
    are informational -- they let the engineer see exactly how slenderness
    was handled, and supply values to the summary card and design notes.

    The structural adequacy of the amplified design is judged by the
    existing loadCapacity, minimumSteel, and maximumSteel checks, which
    now run against Pu_design rather than the user-supplied Pu. If the
    section is too small even with maximum steel to handle Pu_design, the
    loadCapacity check fires UNSAFE -- correctly identifying a section-size
    problem caused by slenderness, without needing a separate slenderness-
    specific UNSAFE check.
    """
    is_long = slender["isLong"]

    # 1. Slenderness Ratio (IS 456 Cl. 25.1.2)
    lambda_gov = max(slender["slendernessX"], slender["slendernessY"])
    checks = {}
    checks["slendernessRatio"] = {
        "name": "Slenderness Ratio (IS 456 Cl. 25.1.2, short if Le/D and Le/b ≤ 12)",
        "shortName": "Slenderness Ratio",
        "required": slender["slendernessLimit"],     # 12 -- the short-column threshold
        "provided": lambda_gov,                      # governing (worst) λ
        "status": "SAFE",                            # always SAFE: amplification already applied
        "unit": "",
        "comparator": "≤",
        "note": (
            f"λ = {lambda_gov:.1f} > 12 -- column classified as LONG. "
            f"Additional moment Madd = {slender['mAddGoverning']:.1f} kN·m applied "
            f"(IS 456 Cl. 39.7.1). Design load amplified from "
            f"{slender['puOriginal']:.0f} kN → {slender['puDesign']:.0f} kN."
        ) if is_long else (
            f"λ = {lambda_gov:.1f} ≤ 12 -- column is SHORT. "
            "No additional moments required (IS 456 Cl. 25.1.2)."
        ),
        "breakdown": {
            "majorAxis": slender["slendernessX"],
            "minorAxis": slender["slendernessY"],
            "governingAxis": slender["governingAxis"],
            "effectiveLength": slender["effectiveLength"],
        },
    }

    # 2. Minimum Eccentricity (IS 456 Cl. 25.4)
    emin = slender["eMinGoverning"]
    mmin = slender["mMinGoverning"]
    checks["minimumEccentricity"] = {
        "name": "Minimum Eccentricity (IS 456 Cl. 25.4, max(L/500 + D/30, 20 mm))",
        "shortName": "Min. Eccentricity",
        "required": MINIMUM_ECCENTRICITY_FLOOR,  # 20 mm code floor
        "provided": emin,                         # computed emin (≥ 20 by formula)
        "status": "SAFE",
        "unit": "mm",
        "comparator": "≥",
        "moment": round(mmin, 2),                # Mmin = Pu × emin / 1000  (kN·m)
    }

    # 3. Additional Moment (IS 456 Cl. 39.7.1)
    madd = slender["mAddGoverning"]
    checks["additionalMoment"] = {
        "name": "Additional Moment (IS 456 Cl. 39.7.1, Madd = Pu × D × (Le/D)² / 2000)",
        "shortName": "Additional Moment",
        "required": 0,      # informational: there is no pass/fail threshold for Madd itself
        "provided": madd,
        "status": "SAFE",
        "unit": "kN·m",
        "note": (
            f"Madd = {madd:.2f} kN·m about {slender['governingAxis']} axis "
            f"(Le = {slender['effectiveLength']:.0f} mm, "
            f"eadd = {slender['addEccX' if slender['governingAxis'] == 'major' else 'addEccY']:.1f} mm)."
        ) if is_long else "Not applicable (short column).",
    }

    # 4. Design Moment (max of additional and minimum-eccentricity moments)
    mdesign = slender["mDesign"]
    checks["designMoment"] = {
        "name": "Design Moment (IS 456 Cl. 39.7.1, max(Madd, Mmin))",
        "shortName": "Design Moment",
        "required": mmin,     # minimum: Mmin (from eccentricity)
        "provided": mdesign,  # governing: max(Madd, Mmin)
        "status": "SAFE",
        "unit": "kN·m",
        "comparator": "≥",
        "note": (
            f"Design moment = {mdesign:.2f} kN·m "
            f"(governs because {'Madd' if madd >= mmin else 'Mmin'} controls). "
            f"Equivalent design load Pu_design = {slender['puDesign']:.0f} kN "
            f"(amplification factor {slender['puAmplification']:.2f}×)."
        ),
    }

    return checks
