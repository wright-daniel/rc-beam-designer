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

─────────────────────────────────────────────────────────────────────────────
Stage B revision history
─────────────────────────────────────────────────────────────────────────────
Stage B removes the V1/Stage A assumption that a column has the same
effective length about both principal axes (Lex == Ley always). Two new
OPTIONAL input fields -- "unsupportedLengthY" and "effectiveLengthFactorY"
-- let a caller specify independent restraint conditions about the minor
(Y) axis. The existing "unsupportedLength" / "effectiveLengthFactor"
fields remain mandatory and now refer explicitly to the X (major) axis.

Backward compatibility rule: when the Y-axis fields are absent, they
fall back to the X-axis values (ly = lx, ky = kx), making Lex == Ley
exactly as in Stage A -- every caller that predates Stage B, and every
caller that only ever sets the X-axis fields, produces bit-identical
output to Stage A. New (asymmetric) behavior occurs only when the
Y-axis fields are explicitly supplied and differ from X.

The split required one signature change beyond what is visible at the
call sites: compute_minimum_eccentricity() previously took a single
unsupported length `l` and used it for both axes' eccentricity formula
(IS 456 Cl. 25.4). With independent axes, e_min_x legitimately needs lx
and e_min_y needs ly -- so the function now takes (lx, ly, b, d) rather
than (l, b, d). When lx == ly this is numerically identical to the
Stage A formula.

─────────────────────────────────────────────────────────────────────────────
Stage A revision history
─────────────────────────────────────────────────────────────────────────────
This revision is a *behavior-preserving* refactor for all valid inputs.
Two silent corrections in the V2 module have been replaced with explicit
validation that raises ValueError instead of quietly substituting a value:

    1. Lever-arm clamp (compute_equivalent_pu): previously
       `max(d_bending/2 - d_prime, 10)` silently floored impossible or
       near-zero lever arms to 10 mm. This module now raises if the
       geometric lever arm falls below MIN_NUMERICAL_LEVER_ARM (10 mm),
       which is the exact boundary the old clamp used -- so every input
       that was previously analyzed with its true geometry produces an
       identical result, and every input that was previously clamped now
       fails loudly instead of silently.

    2. Section dimension guard (compute_slenderness): b <= 0 or d <= 0
       previously fell through to classify_column_slenderness() and
       would eventually raise ZeroDivisionError (b/d in a denominator)
       or produce a meaningless negative slenderness ratio (for negative
       dimensions) before failing downstream. This module now raises a
       precise ValueError up front instead.

One silent default was deliberately left UNCHANGED and is flagged in
compute_slenderness() rather than removed: the tieDia/spiralDia fallback
to 8 mm. That default is an API-compatibility decision (older callers,
saved files, or tests may omit confinement reinforcement input), not a
numerical-safety issue, so changing it belongs to a future Stage B API
audit -- not to this behavior-preserving Stage A pass. See the inline
comment at that line for the full rationale.

compute_minimum_eccentricity()'s `max(..., MINIMUM_ECCENTRICITY_FLOOR)`
is also unchanged, because it is not a numerical-stability clamp at all --
it is the literal text of IS 456 Cl. 25.4 ("e_min shall in no case be
less than 20 mm"). It stays exactly as it was and always should be.
"""

import math
from dataclasses import dataclass
from typing import Literal

# ─────────────────────────────────────────────────────────────────────────────
# IS 456 constants
# ─────────────────────────────────────────────────────────────────────────────

SHORT_COLUMN_SLENDERNESS_LIMIT: float = 12.0
"""IS 456 Cl. 25.1.2: a column is short if λ ≤ 12 about both axes."""

MINIMUM_ECCENTRICITY_FLOOR: float = 20.0
"""IS 456 Cl. 25.4: e_min shall in no case be less than 20 mm. This is a
code rule, not a numerical-safety clamp -- it must never be changed or
removed independently of a deliberate IS 456 Cl. 25.4 review."""

MIN_PHYSICAL_LEVER_ARM: float = 0.0
"""Absolute mechanics floor: a lever arm cannot be negative or zero in a
real section. Below this, the geometry is not merely unvalidated -- it is
physically impossible (steel centroid coincides with or crosses the
section centroid)."""

MIN_NUMERICAL_LEVER_ARM: float = 10.0
"""Validated operating range for compute_equivalent_pu()'s moment-to-Asc
conversion (IS 456 Cl. 39.7.1 / SP-16 equivalent-Pu derivation). This is a
*validation* threshold, not a law of mechanics: it is the boundary the
legacy implementation used to clamp instead of reject. Inputs producing a
lever arm below this value were never analyzed with their true geometry
in the V2 module, so Stage A treats them as out of the validated domain
and raises rather than silently substituting a value. Revisiting this
threshold (e.g. lowering it toward MIN_PHYSICAL_LEVER_ARM) is a Stage B+
engineering decision requiring its own benchmark and regression sweep --
not a Stage A cleanup."""

# Cl. 39.7.1 additional-moment derivation constant:
#   eadd (mm) = D × (Le/D)² / 2000
ADDITIONAL_MOMENT_DIVISOR: float = 2000.0

# Cl. 25.4 minimum-eccentricity derivation constants:
#   emin = max(L/500 + D/30, MINIMUM_ECCENTRICITY_FLOOR)
MIN_ECCENTRICITY_LENGTH_DIVISOR: float = 500.0
MIN_ECCENTRICITY_DIMENSION_DIVISOR: float = 30.0

# Stress-block factors used in the equivalent-Pu derivation
# (IS 456 limit-state design, working stress equivalents at ultimate):
CONCRETE_STRESS_FACTOR: float = 0.4     # 0.4 fck term on net concrete area
STEEL_STRESS_FACTOR: float = 0.67       # 0.67 fy term on compression steel

# Unit-conversion constants used throughout the equivalent-Pu derivation
MM2_TO_M2_MOMENT_SCALE: float = 1e6     # kN·m -> N·mm numerator scale for Asc solve
N_PER_KN: float = 1000.0                # N -> kN

# IS 456:2000 Table 28 effective-length factors.
# Key = human-readable end condition (used in validation + UI dropdown).
# Value = k such that  Le = k × L_unsupported.
# Conservative values are used where IS 456 Table 28 departs from theory
# (e.g. 0.65 rather than the theoretical 0.5 for both-ends-fixed).
IS456_END_CONDITIONS: dict[str, float] = {
    "both_fixed":            0.65,   # both ends fixed in position and direction
    "one_fixed_one_pinned":  0.80,   # one fixed, other pinned (IS 456 conservative)
    "both_pinned":           1.00,   # both pinned (fixed in position, free rotation)
    "one_fixed_one_partial": 1.20,   # one fixed, other partially restrained
    "one_fixed_one_free":    2.00,   # cantilever (one end fixed, other free)
}


# ─────────────────────────────────────────────────────────────────────────────
# Structured result types
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SlendernessResult:
    """Result of classify_column_slenderness(). IS 456 Cl. 25.1.2."""
    slenderness_x: float
    slenderness_y: float
    is_long: bool
    governing_axis: Literal["major", "minor"]
    slenderness_limit: float = SHORT_COLUMN_SLENDERNESS_LIMIT

    def as_dict(self) -> dict:
        """Public API boundary: legacy dict shape, unchanged keys/values."""
        return {
            "slendernessX": self.slenderness_x,
            "slendernessY": self.slenderness_y,
            "isLong": self.is_long,
            "governingAxis": self.governing_axis,
            "slendernessLimit": self.slenderness_limit,
        }


@dataclass
class MinimumEccentricityResult:
    """Result of compute_minimum_eccentricity(). IS 456 Cl. 25.4."""
    e_min_x: float
    e_min_y: float

    def as_dict(self) -> dict:
        return {"eMinX": self.e_min_x, "eMinY": self.e_min_y}


@dataclass
class AdditionalMomentResult:
    """Result of compute_additional_moment(). IS 456 Cl. 39.7.1."""
    add_ecc_x: float
    add_ecc_y: float
    add_moment_x: float
    add_moment_y: float

    def as_dict(self) -> dict:
        return {
            "addEccX": self.add_ecc_x,
            "addEccY": self.add_ecc_y,
            "addMomentX": self.add_moment_x,
            "addMomentY": self.add_moment_y,
        }


# ─────────────────────────────────────────────────────────────────────────────
# Core IS 456 mechanics (pure functions -- no side-effects, no design engine)
# ─────────────────────────────────────────────────────────────────────────────

def compute_effective_length(unsupported_length: float, k: float) -> float:
    """Le = k × L  (IS 456 Cl. 25.1.3, Table 28).
    Both values in the same unit (mm recommended); returns in the same unit.
    """
    return k * unsupported_length


def compute_effective_lengths(lx: float, ly: float, kx: float, ky: float) -> dict:
    """Stage B: independent effective lengths about both principal axes.

    Lex = kx × Lx  (major axis, IS 456 Cl. 25.1.3 / Table 28)
    Ley = ky × Ly  (minor axis, same clause)

    This is a thin wrapper around compute_effective_length() applied
    twice -- introduced so callers have a single entry point for "give me
    both effective lengths" without duplicating the kx*Lx / ky*Ly pattern
    at every call site. When lx == ly and kx == ky, this is numerically
    identical to calling compute_effective_length(l, k) once and using
    the result for both axes (the Stage A / V1 behavior).
    """
    return {
        "lex": compute_effective_length(lx, kx),
        "ley": compute_effective_length(ly, ky),
    }


def classify_column_slenderness(lex: float, ley: float, b: float, d: float) -> dict:
    """IS 456 Cl. 25.1.2 slenderness classification.

    λx = lex / d  (slenderness about major axis, bending in d direction)
    λy = ley / b  (slenderness about minor axis, bending in b direction)
    Column is LONG if either λ > 12.

    For a circular (spiral) column, caller passes b = d = diameter.

    Raises:
        ValueError: if b or d is not strictly positive. (Previously this
            condition fell through to a ZeroDivisionError or a meaningless
            negative ratio further down the pipeline; Stage A makes the
            existing implicit requirement -- b, d > 0 -- an explicit,
            precise failure at the point of use.)

    Returns a dict with both ratios, the governing axis (higher λ), and
    the isLong flag.
    """
    if b <= 0 or d <= 0:
        raise ValueError(
            "Cross-section dimensions (b, d) must be positive (mm)."
        )

    lambda_x = lex / d   # about major axis
    lambda_y = ley / b   # about minor axis
    is_long = (lambda_x > SHORT_COLUMN_SLENDERNESS_LIMIT or
               lambda_y > SHORT_COLUMN_SLENDERNESS_LIMIT)
    governing_axis = "major" if lambda_x >= lambda_y else "minor"

    return SlendernessResult(
        slenderness_x=lambda_x,
        slenderness_y=lambda_y,
        is_long=is_long,
        governing_axis=governing_axis,
    ).as_dict()


def compute_minimum_eccentricity(lx: float, ly: float, b: float, d: float) -> dict:
    """IS 456 Cl. 25.4: e_min = max(L/500 + D/30, 20 mm), applied per axis.

    lx = unsupported length about the major (X) axis (mm)
    ly = unsupported length about the minor (Y) axis (mm)
    b, d = cross-section dimensions (mm)

    Returns eccentricities (mm) for both bending axes -- the moment
    from minimum eccentricity is the caller's responsibility:
        Mmin = Pu (kN) × emin (mm) / 1000   → kN·m

    Stage B note: e_min_x and e_min_y now take independent unsupported
    lengths (lx, ly) rather than a single shared l. When lx == ly this is
    numerically identical to the single-length Stage A formula -- the
    split only matters when the two axes have different unsupported
    lengths or restraint conditions.

    Note: the `max(..., MINIMUM_ECCENTRICITY_FLOOR)` below is the literal
    text of Cl. 25.4 ("e_min shall in no case be less than 20 mm"). Unlike
    the lever-arm clamp removed in Stage A, this is a code requirement,
    not a numerical-safety substitution, and is left unchanged.
    """
    e_min_x = max(
        lx / MIN_ECCENTRICITY_LENGTH_DIVISOR + d / MIN_ECCENTRICITY_DIMENSION_DIVISOR,
        MINIMUM_ECCENTRICITY_FLOOR,
    )   # major axis
    e_min_y = max(
        ly / MIN_ECCENTRICITY_LENGTH_DIVISOR + b / MIN_ECCENTRICITY_DIMENSION_DIVISOR,
        MINIMUM_ECCENTRICITY_FLOOR,
    )   # minor axis

    return MinimumEccentricityResult(e_min_x=e_min_x, e_min_y=e_min_y).as_dict()


def compute_additional_moment(pu: float, lex: float, ley: float, b: float, d: float) -> dict:
    """IS 456 Cl. 39.7.1 additional moments for slender columns.

    Madd = Pu × D × (Le/D)² / 2000

    Derivation in consistent units (Pu in kN, Le and D in mm):
        eadd (mm)  = D × (Le/D)² / 2000
        Madd (kN·m) = Pu (kN) × eadd (mm) / 1000

    Returns eadd and Madd for both axes.
    """
    e_add_x = d * (lex / d) ** 2 / ADDITIONAL_MOMENT_DIVISOR    # mm (major axis)
    e_add_y = b * (ley / b) ** 2 / ADDITIONAL_MOMENT_DIVISOR    # mm (minor axis)
    madd_x = pu * e_add_x / N_PER_KN           # kN·m
    madd_y = pu * e_add_y / N_PER_KN           # kN·m

    return AdditionalMomentResult(
        add_ecc_x=e_add_x,
        add_ecc_y=e_add_y,
        add_moment_x=madd_x,
        add_moment_y=madd_y,
    ).as_dict()


def compute_equivalent_pu(
    pu: float,
    mdesign: float,
    fck: float,
    fy: float,
    area: float,
    d_bending: float,
    cover: float,
    tie_dia: float,
    bar_dia: float,
) -> float:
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

    Raises:
        ValueError: if the geometric lever arm (d_bending/2 - d_prime) is
            below MIN_NUMERICAL_LEVER_ARM (10 mm). The legacy V2 module
            silently substituted 10 mm in this situation via
            `max(d_bending/2 - d_prime, 10)`, which meant any caller
            passing impossible or near-zero-cover detailing got a
            misleadingly "successful" result computed against fabricated
            geometry. Stage A treats that substitution boundary as the
            edge of the validated domain: anything that previously
            triggered the clamp now fails explicitly instead. Geometries
            with lever_arm >= 10 mm are completely unaffected and produce
            numerically identical results to the V2 module.
    """
    d_prime = cover + tie_dia + bar_dia / 2          # mm: effective cover to steel centroid
    lever_arm = d_bending / 2 - d_prime              # mm: true geometric lever arm

    if lever_arm < MIN_NUMERICAL_LEVER_ARM:
        raise ValueError(
            f"Cover, tie diameter, and bar diameter are too large for this "
            f"section depth (effective lever arm = {lever_arm:.1f} mm, "
            f"minimum required is {MIN_NUMERICAL_LEVER_ARM:.0f} mm). "
            "Increase the section size, or reduce cover, bar diameter, "
            "or tie diameter."
        )

    asc_moment = mdesign * MM2_TO_M2_MOMENT_SCALE / (STEEL_STRESS_FACTOR * fy * lever_arm)   # mm²

    steel_coeff_kN = (STEEL_STRESS_FACTOR * fy - CONCRETE_STRESS_FACTOR * fck) / N_PER_KN     # kN/mm²
    pu_moment = (CONCRETE_STRESS_FACTOR * fck * area / N_PER_KN) + steel_coeff_kN * asc_moment  # kN

    return max(pu, pu_moment)


# ─────────────────────────────────────────────────────────────────────────────
# High-level pipeline entry points (called by design_column)
# ─────────────────────────────────────────────────────────────────────────────

def compute_slenderness(input_dict: dict) -> dict:
    """Compute all slenderness quantities from a validated column input dict.

    Works for both tied (b, d) and spiral (diameter) column types.  For spiral,
    the section is treated as equivalent square of side = diameter for the
    slenderness computation (conservative; the actual circular section has a
    larger I, but IS 456 does not provide a separate slenderness check for
    circular columns -- diameter is used as the relevant lateral dimension).

    Stage B: independent effective lengths about each principal axis.
    "unsupportedLength" / "effectiveLengthFactor" (X axis / major axis)
    remain the only REQUIRED long-column fields, exactly as in Stage A.
    Two new OPTIONAL fields, "unsupportedLengthY" / "effectiveLengthFactorY",
    let a caller specify different restraint conditions about the minor (Y)
    axis. When either is absent, it falls back to the corresponding X-axis
    value -- so every existing caller that only ever set the X-axis fields
    computes Lex == Ley exactly as before, and produces bit-identical
    output to Stage A. Only when the Y-axis fields are explicitly supplied
    and differ from X does new (asymmetric) behavior occur.

    Raises:
        ValueError: if cross-section dimensions are non-positive (see
            classify_column_slenderness), or if the resulting detailing
            geometry produces a lever arm below the validated minimum (see
            compute_equivalent_pu).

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

    pu = input_dict["pu"]                          # kN

    # Stage B: X-axis fields remain mandatory (unchanged names/semantics
    # from Stage A). Y-axis fields are optional and fall back to the
    # X-axis value when absent -- this is the single point where backward
    # compatibility with every pre-Stage-B caller is guaranteed.
    lx = input_dict["unsupportedLength"]                              # mm
    kx = input_dict["effectiveLengthFactor"]                          # 0.5-2.0
    ly = input_dict.get("unsupportedLengthY", lx)                     # mm
    ky = input_dict.get("effectiveLengthFactorY", kx)                 # 0.5-2.0

    effective = compute_effective_lengths(lx, ly, kx, ky)
    lex = effective["lex"]
    ley = effective["ley"]

    slend = classify_column_slenderness(lex, ley, b, d)

    ecc = compute_minimum_eccentricity(lx, ly, b, d)
    moms = compute_additional_moment(pu, lex, ley, b, d)

    mmin_x = pu * ecc["eMinX"] / N_PER_KN    # kN·m
    mmin_y = pu * ecc["eMinY"] / N_PER_KN    # kN·m

    # Governing axis -> which Madd and emin we amplify
    if slend["governingAxis"] == "major":
        d_bending = d
        madd = moms["addMomentX"]
        mmin = mmin_x
    else:
        d_bending = b
        madd = moms["addMomentY"]
        mmin = mmin_y

    mdesign = max(madd, mmin)    # IS 456 Cl. 39.7.1: use larger of Madd and Mmin

    cover = input_dict["cover"]
    bar_dia = input_dict["barDia"]

    # Compatibility default. Older callers (saved files, earlier GUI
    # versions, existing tests) may omit tieDia/spiralDia entirely, in
    # which case an 8 mm confinement bar is assumed. This is an API
    # compatibility decision, not a numerical-safety clamp, and remains
    # deliberately unchanged through Stage A and Stage B -- see the
    # module docstring.
    tie_dia = input_dict.get("tieDia", input_dict.get("spiralDia", 8))

    area = (math.pi / 4) * d ** 2 if is_spiral else b * d

    pu_design = compute_equivalent_pu(
        pu, mdesign, input_dict["fck"], input_dict["fy"],
        area, d_bending, cover, tie_dia, bar_dia,
    )

    return {
        # Geometry -- legacy X-axis keys unchanged from Stage A
        "unsupportedLength": lx,
        "effectiveLengthFactor": kx,
        "effectiveLength": lex,
        # Geometry -- Stage B axis-specific keys (new)
        "unsupportedLengthX": lx,
        "unsupportedLengthY": ly,
        "effectiveLengthFactorX": kx,
        "effectiveLengthFactorY": ky,
        "effectiveLengthX": lex,
        "effectiveLengthY": ley,
        # Slenderness
        "slendernessX": slend["slendernessX"],
        "slendernessY": slend["slendernessY"],
        "slendernessGoverning": (
            slend["slendernessX"] if slend["governingAxis"] == "major"
            else slend["slendernessY"]
        ),
        "isLong": slend["isLong"],
        "governingAxis": slend["governingAxis"],
        "slendernessLimit": SHORT_COLUMN_SLENDERNESS_LIMIT,
        # Eccentricities
        "eMinX": ecc["eMinX"],
        "eMinY": ecc["eMinY"],
        "eMinGoverning": ecc["eMinX"] if slend["governingAxis"] == "major" else ecc["eMinY"],
        # Additional moments
        "addMomentX": moms["addMomentX"],
        "addMomentY": moms["addMomentY"],
        "addEccX": moms["addEccX"],
        "addEccY": moms["addEccY"],
        # Design moments
        "mMinGoverning": mmin,
        "mAddGoverning": madd,
        "mDesign": mdesign,
        # Equivalent load (consumed by the column engine as if it were Pu)
        "puOriginal": pu,
        "puDesign": pu_design,
        "puAmplification": pu_design / pu if pu else 1.0,
    }


def build_slenderness_checks(slender: dict) -> dict:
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
            "effectiveLengthX": slender["effectiveLengthX"],
            "effectiveLengthY": slender["effectiveLengthY"],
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
