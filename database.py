"""
database.py

NOTE ON PROVENANCE:
--------------------
The original project (server/core/database.ts) imported helper functions
(getXuMaxRatio, interpolateTauC, getCover, getFireCover, getDevelopmentLength,
getSlabCoefficients) from a "./database" module that was referenced throughout
the TypeScript source but was NOT included in the uploaded zip file (its source
file and underlying JSON data files were absent).

This module reconstructs that missing functionality using standard IS 456:2000
values so the ported calculators run correctly:
  - xu_max/d ratios:           IS 456:2000 Cl. 38.1
  - tau_c (design shear str.): IS 456:2000 Table 19
  - Nominal cover by exposure: IS 456:2000 Table 16
  - Fire rating cover:         IS 456:2000 Table 16A (simply supported slabs)
  - Development length:       IS 456:2000 Cl. 26.2.1, bond stress Table 26.2.1.1
  - Two-way slab coefficients: IS 456:2000 Annex D, Table 26 (simplified set
                                 for the support conditions used by this app)
  - Compression steel stress (fsc) vs d'/d: IS 456:2000 Table 16 (SP-16 charts)

If your original project had its own bespoke values in the missing JSON
files, swap them in here -- the function signatures match what beamDesign.py
and slabDesign.py expect.
"""

import math


# ---------------------------------------------------------------------------
# xu_max / d ratio (IS 456:2000 Cl. 38.1)
# ---------------------------------------------------------------------------
_XU_MAX_RATIOS = {
    250: 0.53,
    415: 0.48,
    500: 0.46,
    550: 0.44,
}


def get_xu_max_ratio(fy: float) -> float:
    """Return xu_max/d ratio for a given steel grade. Interpolates for
    grades not explicitly tabulated."""
    if fy in _XU_MAX_RATIOS:
        return _XU_MAX_RATIOS[fy]

    keys = sorted(_XU_MAX_RATIOS.keys())
    if fy <= keys[0]:
        return _XU_MAX_RATIOS[keys[0]]
    if fy >= keys[-1]:
        return _XU_MAX_RATIOS[keys[-1]]

    for i in range(len(keys) - 1):
        x1, x2 = keys[i], keys[i + 1]
        if x1 <= fy <= x2:
            y1, y2 = _XU_MAX_RATIOS[x1], _XU_MAX_RATIOS[x2]
            return y1 + (y2 - y1) * (fy - x1) / (x2 - x1)
    return 0.48


# ---------------------------------------------------------------------------
# Design shear strength of concrete, tau_c (IS 456:2000 Table 19)
# Rows = pt (%), Columns = fck grade
# ---------------------------------------------------------------------------
_TAU_C_PT = [0.15, 0.25, 0.50, 0.75, 1.00, 1.25, 1.50, 1.75, 2.00, 2.25, 2.50, 2.75, 3.00]

_TAU_C_TABLE = {
    15: [0.28, 0.35, 0.46, 0.54, 0.60, 0.64, 0.68, 0.71, 0.71, 0.71, 0.71, 0.71, 0.71],
    20: [0.28, 0.36, 0.48, 0.56, 0.62, 0.67, 0.72, 0.75, 0.79, 0.81, 0.82, 0.82, 0.82],
    25: [0.29, 0.36, 0.49, 0.57, 0.64, 0.70, 0.74, 0.78, 0.82, 0.85, 0.88, 0.90, 0.92],
    30: [0.29, 0.37, 0.50, 0.59, 0.66, 0.71, 0.76, 0.80, 0.84, 0.88, 0.91, 0.94, 0.96],
    35: [0.29, 0.37, 0.50, 0.59, 0.67, 0.73, 0.78, 0.82, 0.86, 0.90, 0.93, 0.96, 0.99],
    40: [0.30, 0.38, 0.51, 0.60, 0.68, 0.74, 0.79, 0.84, 0.88, 0.92, 0.95, 0.98, 1.01],
    45: [0.30, 0.38, 0.51, 0.61, 0.68, 0.74, 0.80, 0.85, 0.89, 0.93, 0.97, 1.00, 1.03],
    50: [0.30, 0.38, 0.52, 0.61, 0.69, 0.75, 0.81, 0.86, 0.90, 0.94, 0.98, 1.01, 1.04],
}


def interpolate_tau_c(fck: float, pt: float) -> float:
    """Design shear strength of concrete (N/mm2), interpolated from
    IS 456:2000 Table 19 by percentage tension steel (pt) and concrete grade."""
    grades = sorted(_TAU_C_TABLE.keys())

    fck_clamped = min(max(fck, grades[0]), grades[-1])
    lower_grade = max([g for g in grades if g <= fck_clamped], default=grades[0])
    upper_grade = min([g for g in grades if g >= fck_clamped], default=grades[-1])

    def tau_for_grade(grade: int) -> float:
        row = _TAU_C_TABLE[grade]
        pt_clamped = min(max(pt, _TAU_C_PT[0]), _TAU_C_PT[-1])
        for i in range(len(_TAU_C_PT) - 1):
            x1, x2 = _TAU_C_PT[i], _TAU_C_PT[i + 1]
            if x1 <= pt_clamped <= x2:
                y1, y2 = row[i], row[i + 1]
                if x2 == x1:
                    return y1
                return y1 + (y2 - y1) * (pt_clamped - x1) / (x2 - x1)
        return row[-1]

    tau_lower = tau_for_grade(lower_grade)
    if lower_grade == upper_grade:
        return tau_lower
    tau_upper = tau_for_grade(upper_grade)
    return tau_lower + (tau_upper - tau_lower) * (fck_clamped - lower_grade) / (upper_grade - lower_grade)


# ---------------------------------------------------------------------------
# Maximum shear stress, tau_c,max (IS 456:2000 Table 20 / Cl. 40.2.3)
# Beyond this, the section is structurally inadequate regardless of how much
# shear reinforcement is provided -- depth/width must be increased.
# ---------------------------------------------------------------------------
_TAU_C_MAX_TABLE = {
    15: 2.5,
    20: 2.8,
    25: 3.1,
    30: 3.5,
    35: 3.7,
    40: 4.0,
    45: 4.0,
    50: 4.0,
}


def get_tau_c_max(fck: float) -> float:
    grades = sorted(_TAU_C_MAX_TABLE.keys())
    fck_clamped = min(max(fck, grades[0]), grades[-1])
    return interpolate_1d(fck_clamped, grades, [_TAU_C_MAX_TABLE[g] for g in grades])


def interpolate_1d(x: float, xs, ys) -> float:
    """Generic 1D linear interpolation with clamping at the ends."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            x1, x2 = xs[i], xs[i + 1]
            y1, y2 = ys[i], ys[i + 1]
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return ys[-1]


# ---------------------------------------------------------------------------
# Nominal cover by exposure condition (IS 456:2000 Table 16)
# ---------------------------------------------------------------------------
_COVER_BY_EXPOSURE = {
    "mild": 20,
    "moderate": 30,
    "severe": 45,
    "very_severe": 50,
    "extreme": 75,
}


def get_cover(exposure: str) -> float:
    return _COVER_BY_EXPOSURE.get(exposure, 20)


# ---------------------------------------------------------------------------
# Fire-resistance cover for slabs (IS 456:2000 Table 16A, simply supported)
# ---------------------------------------------------------------------------
_FIRE_COVER = {
    0.5: 15,
    1.0: 20,
    1.5: 25,
    2.0: 35,
    3.0: 45,
    4.0: 55,
}


def get_fire_cover(fire_rating: float) -> float:
    if fire_rating in _FIRE_COVER:
        return _FIRE_COVER[fire_rating]
    keys = sorted(_FIRE_COVER.keys())
    return interpolate_1d(fire_rating, keys, [_FIRE_COVER[k] for k in keys])


# ---------------------------------------------------------------------------
# Development length (IS 456:2000 Cl. 26.2.1)
# Ld = (phi * sigma_s) / (4 * tau_bd)
# tau_bd values (N/mm2) per concrete grade (IS 456:2000 Cl. 26.2.1.1),
# increased by 60% for deformed bars in tension.
# ---------------------------------------------------------------------------
_BOND_STRESS = {
    15: 1.0,
    20: 1.2,
    25: 1.4,
    30: 1.5,
    35: 1.7,
    40: 1.9,
    45: 1.9,
    50: 1.9,
}
_DEFORMED_BAR_FACTOR = 1.6


def get_development_length(fck: float, fy: float, bar_dia: float) -> float:
    grades = sorted(_BOND_STRESS.keys())
    fck_clamped = min(max(fck, grades[0]), grades[-1])
    tau_bd_base = interpolate_1d(fck_clamped, grades, [_BOND_STRESS[g] for g in grades])
    tau_bd = tau_bd_base * _DEFORMED_BAR_FACTOR
    sigma_s = 0.87 * fy
    return (bar_dia * sigma_s) / (4 * tau_bd)


# ---------------------------------------------------------------------------
# Development length reduction for bars in compression (IS 456:2000
# Cl. 26.2.3.4). The design bond stress for bars in compression is taken as
# 25% higher than for bars in tension (since end-bearing of the bar adds to
# the bond resistance), so Ld(compression) = 0.8 x Ld(tension), for the same
# bar diameter, fck and fy. This is the Phase C "Option B" refinement (the
# unreduced Ld was previously used conservatively for compression bars; this
# applies the actual code-permitted reduction instead).
# ---------------------------------------------------------------------------
LD_COMPRESSION_REDUCTION_FACTOR = 0.8


def get_development_length_compression(fck: float, fy: float, bar_dia: float) -> float:
    """Ld for bars in compression, per IS 456:2000 Cl. 26.2.3.4 (20% reduction
    on the tension Ld, since tau_bd for compression is 25% higher)."""
    return get_development_length(fck, fy, bar_dia) * LD_COMPRESSION_REDUCTION_FACTOR


# ---------------------------------------------------------------------------
# Two-way slab moment coefficients (IS 456:2000 Annex D / Table 26),
# simplified set keyed by support condition and ly/lx ratio.
# Coefficients: axNeg, axPos, ayNeg, ayPos
# ---------------------------------------------------------------------------
_LAMBDA_KEYS = [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.75, 2.0]

_SLAB_COEFF_TABLES = {
    "interior_panel": {
        "axNeg": [0.032, 0.037, 0.043, 0.047, 0.051, 0.053, 0.060, 0.065],
        "axPos": [0.024, 0.028, 0.032, 0.036, 0.039, 0.041, 0.045, 0.049],
        "ayNeg": [0.032, 0.029, 0.027, 0.024, 0.022, 0.020, 0.016, 0.014],
        "ayPos": [0.024, 0.022, 0.020, 0.018, 0.016, 0.015, 0.012, 0.011],
    },
    "edge_panel": {
        "axNeg": [0.037, 0.043, 0.048, 0.051, 0.055, 0.057, 0.064, 0.068],
        "axPos": [0.028, 0.032, 0.036, 0.039, 0.042, 0.044, 0.048, 0.052],
        "ayNeg": [0.037, 0.034, 0.031, 0.028, 0.026, 0.024, 0.019, 0.017],
        "ayPos": [0.028, 0.026, 0.023, 0.021, 0.019, 0.018, 0.014, 0.013],
    },
    "corner_panel": {
        "axNeg": [0.045, 0.049, 0.052, 0.056, 0.059, 0.062, 0.067, 0.072],
        "axPos": [0.034, 0.037, 0.040, 0.043, 0.045, 0.047, 0.051, 0.055],
        "ayNeg": [0.045, 0.041, 0.037, 0.033, 0.030, 0.028, 0.022, 0.020],
        "ayPos": [0.034, 0.031, 0.028, 0.025, 0.023, 0.021, 0.017, 0.015],
    },
    # Generic fallback for any other support type passed to a two-way slab
    "simply_supported": {
        "axNeg": [0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000],
        "axPos": [0.062, 0.074, 0.084, 0.093, 0.099, 0.104, 0.113, 0.118],
        "ayNeg": [0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000],
        # Fixed (V&V stress-test finding): previous values [0.062, 0.053,
        # 0.046, 0.037, 0.031, 0.027, 0.020, 0.014] were copy-pasted from the
        # restrained-panel decline pattern and did not match the correct
        # Rankine-Grashoff closed form for a simply-supported, four-edge,
        # corners-free-to-lift panel: ay = (1/8) * r^2 / (1 + r^4), where
        # r = ly/lx. Error vs the closed form grew from ~14% at r=1.1 to
        # ~52% at r=2.0, silently under-designing long-span reinforcement.
        "ayPos": [0.062, 0.061, 0.059, 0.055, 0.051, 0.046, 0.037, 0.029],
    },
    "continuous": {
        "axNeg": [0.045, 0.053, 0.060, 0.065, 0.070, 0.074, 0.080, 0.085],
        "axPos": [0.035, 0.040, 0.045, 0.049, 0.052, 0.055, 0.059, 0.063],
        "ayNeg": [0.045, 0.041, 0.037, 0.033, 0.030, 0.028, 0.022, 0.020],
        "ayPos": [0.035, 0.031, 0.028, 0.025, 0.023, 0.021, 0.017, 0.015],
    },
}


class SlabCoefficients:
    __slots__ = ("axNeg", "axPos", "ayNeg", "ayPos")

    def __init__(self, ax_neg, ax_pos, ay_neg, ay_pos):
        self.axNeg = ax_neg
        self.axPos = ax_pos
        self.ayNeg = ay_neg
        self.ayPos = ay_pos


def get_slab_coefficients(support_type: str, lam: float) -> SlabCoefficients:
    table = _SLAB_COEFF_TABLES.get(support_type, _SLAB_COEFF_TABLES["interior_panel"])
    lam_clamped = min(max(lam, _LAMBDA_KEYS[0]), _LAMBDA_KEYS[-1])

    ax_neg = interpolate_1d(lam_clamped, _LAMBDA_KEYS, table["axNeg"])
    ax_pos = interpolate_1d(lam_clamped, _LAMBDA_KEYS, table["axPos"])
    ay_neg = interpolate_1d(lam_clamped, _LAMBDA_KEYS, table["ayNeg"])
    ay_pos = interpolate_1d(lam_clamped, _LAMBDA_KEYS, table["ayPos"])

    return SlabCoefficients(ax_neg, ax_pos, ay_neg, ay_pos)


# ---------------------------------------------------------------------------
# Compression steel stress fsc vs d'/d (IS 456:2000 / SP-16), by steel grade
# ---------------------------------------------------------------------------
_DPRIME_D_RATIOS = [0.05, 0.10, 0.15, 0.20]

_FSC_TABLE = {
    250: [217.5, 217.5, 217.5, 217.5],
    415: [355.0, 353.0, 342.0, 329.0],
    500: [424.0, 412.0, 395.0, 370.0],
    550: [453.0, 441.0, 421.0, 395.0],
}


def get_compression_steel_stress(fy: float, d_prime_over_d: float) -> float:
    """fsc lookup table, equivalent to the original 'compression_steel_stress.json'
    interpolation in beamDesign.ts. Falls back to 0.87*fy if grade not tabulated."""
    if fy not in _FSC_TABLE:
        return 0.87 * fy
    return interpolate_1d(d_prime_over_d, _DPRIME_D_RATIOS, _FSC_TABLE[fy])


# ---------------------------------------------------------------------------
# Modification factor for compression reinforcement, Mc (IS 456:2000 Fig. 5)
# Used for doubly reinforced beams/slabs: allowable L/d = basic x Mt x Mc,
# where Mt is the tension-steel modification factor (Fig. 4, see the fs/pt
# formula already used in slab_design.py) and Mc is this compression-steel
# factor. Mc depends only on pc (100 x Asc / (b x d)), the percentage of
# compression reinforcement provided, and is independent of steel grade.
# Standard digitisation of Fig. 5 (consistent with SP-16 design aids).
# ---------------------------------------------------------------------------
_MC_PC = [0.00, 0.25, 0.50, 0.75, 1.00, 1.50, 2.00, 2.50, 3.00]
_MC_FACTOR = [1.00, 1.04, 1.08, 1.13, 1.18, 1.24, 1.30, 1.34, 1.40]


def get_modification_factor_compression(pc: float) -> float:
    """Mc, the IS 456 Fig. 5 modification factor for compression reinforcement,
    interpolated by pc (%). Clamped to the tabulated range (0 to 3%, beyond
    which Mc is taken as 1.40, the code's effective ceiling for this factor)."""
    pc_clamped = max(pc, 0.0)
    return interpolate_1d(pc_clamped, _MC_PC, _MC_FACTOR)
