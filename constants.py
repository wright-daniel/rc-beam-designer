"""
Constants for RC Design Suite
All hardcoded values used in design calculations
Ported from server/core/constants.ts
"""

# Concrete properties
CONCRETE_UNIT_WEIGHT = 25  # kN/m3
CONCRETE_DENSITY = 2400  # kg/m3

# Steel properties
STEEL_UNIT_WEIGHT = 78.5  # kN/m3
STEEL_DENSITY = 7850  # kg/m3

# Load factors
LOAD_FACTOR = 1.5  # Factored load = 1.5 x Service load

# Stress factors
STRESS_FACTOR_CONCRETE = 0.447  # For fcc calculation
STRESS_FACTOR_STEEL = 0.87  # For steel stress calculation

# Permissible stresses
PERMISSIBLE_STRESS_COLUMN = 0.4  # 0.4 x fck for columns

# Steel percentages
STEEL_PERCENT_MIN_SLAB = 0.12  # Minimum steel for slabs (%)
STEEL_PERCENT_MIN_BEAM = 0.85  # Minimum steel for beams (%)
STEEL_PERCENT_MIN_COLUMN = 0.8  # Minimum steel for columns (%)
STEEL_PERCENT_MAX_SLAB = 4.0  # Maximum steel for slabs (%)
STEEL_PERCENT_MAX_BEAM = 4.0  # Maximum steel for beams (%)
STEEL_PERCENT_MAX_COLUMN = 6.0  # Maximum steel for columns (%)
STEEL_PERCENT_MIN_COMPRESSION = 0.4  # Minimum compression steel (%)

# Footing steel percentages (IS 456:2000 Cl. 34.5 -- footing flexural
# reinforcement follows the same slab-type treatment as Cl. 26.5.2.1;
# same single constant as STEEL_PERCENT_MIN_SLAB, no fy-based split,
# consistent with how min steel is handled everywhere else in this codebase)
STEEL_PERCENT_MIN_FOOTING = 0.12  # Minimum steel for footings (%)
STEEL_PERCENT_MAX_FOOTING = 4.0   # Maximum steel for footings (% of b*d, slab-type)

# Spacing limits
MAIN_BAR_SPACING_MAX_SLAB = 300  # mm
DIST_BAR_SPACING_MAX_SLAB = 450  # mm
MAIN_BAR_SPACING_FACTOR_SLAB = 3  # 3 x d or 300 mm
DIST_BAR_SPACING_FACTOR_SLAB = 5  # 5 x d or 450 mm

# Column tie spacing
TIE_SPACING_FACTOR = 12  # 12 x bar diameter
TIE_SPACING_MAX = 300  # mm

# Deflection limits
DEFLECTION_LIMIT_SS_ONEWAY = 20  # L/d for simply supported one-way
DEFLECTION_LIMIT_CONT_ONEWAY = 26  # L/d for continuous one-way
DEFLECTION_LIMIT_SS_TWOWAY = 35  # L/d for simply supported two-way
DEFLECTION_LIMIT_CONT_TWOWAY = 40  # L/d for continuous two-way
DEFLECTION_LIMIT_CANTILEVER = 7  # L/d for cantilever beams (Cl. 23.2.1)

# Basic span/depth ratios for BEAMS specifically (Cl. 23.2.1), keyed by
# support type. Slabs reuse the one-way/two-way constants above; beams use
# this table directly since "support type" for a beam is simply supported /
# continuous / cantilever (no one-way/two-way distinction).
BEAM_BASIC_SPAN_DEPTH_RATIO = {
    "simply_supported": DEFLECTION_LIMIT_SS_ONEWAY,
    "continuous": DEFLECTION_LIMIT_CONT_ONEWAY,
    "cantilever": DEFLECTION_LIMIT_CANTILEVER,
}

# Shear stress factors
SHEAR_STRESS_FACTOR_SLAB_MIN = 1.0  # k factor for slabs >= 300mm
SHEAR_STRESS_FACTOR_SLAB_MAX = 1.3  # k factor for slabs <= 150mm

# Slab type threshold
SLAB_TYPE_RATIO_THRESHOLD = 2.0  # Ly/Lx >= 2.0 => one-way

# Support width
DEFAULT_SUPPORT_WIDTH = 230  # mm

# Default values for optional fields
DEFAULT_D_PRIME = 40  # mm, effective cover for compression steel

# Bar diameters
VALID_BAR_DIAMETERS = [8, 10, 12, 16, 20, 25, 32]  # mm

# Column Bar Optimizer (Sprint 3.1): how strongly each longitudinal bar
# diameter is preferred on its own merits, independent of how well it
# happens to fit a given ast_required -- reflects everyday Indian RC
# column detailing practice, not a code requirement. 16 mm and 20 mm
# dominate medium-rise column work, 12 mm is the everyday residential/
# commercial size, 25 mm steps up for heavier axial load, 32 mm is used
# but less common, 10 mm is acceptable though unusual for longitudinal
# column bars, and 8 mm is conventionally reserved for stirrups/ties
# rather than main bars (hence the low score here, not a code violation).
BAR_DIAMETER_PREFERENCE_SCORE = {
    16: 100,
    20: 95,
    12: 90,
    25: 85,
    10: 60,
    32: 50,
    8: 20,
}

# Column Bar Optimizer (Sprint 3.1): common-Indian-TMT-stock-size tiers --
# Preferred (12/16/20/25 mm dominate ordinary column work), Acceptable
# (10/32 mm are stocked but less typical for longitudinal column bars),
# Avoid-unless-necessary (8 mm is normally a stirrup size, not a main bar).
BAR_DIAMETER_MARKET_SCORE = {
    12: 100,
    16: 100,
    20: 100,
    25: 100,
    10: 60,
    32: 60,
    8: 20,
}

# Optimization Advisor (Sprint 4B): practical square-column dimensions a
# site engineer would actually specify, ascending. Used only as the trial
# pool for the advisor's section-resize search (column_design module) --
# it never feeds VALID_* validation, so a user is still free to type any
# dimension on the input form; this list only constrains what the
# advisor itself suggests back. 230 mm is the practical floor (matches
# common Indian site practice for the smallest tied column section);
# nothing below that is offered even if it would technically pass.
PREFERRED_COLUMN_DIMENSIONS = [230, 250, 300, 350, 400, 450, 500, 550, 600]  # mm

# Concrete grades
VALID_CONCRETE_GRADES = [15, 20, 25, 30, 35, 40, 45, 50]  # N/mm2

# Steel grades
VALID_STEEL_GRADES = [250, 415, 500, 550]  # N/mm2

# Fire ratings
VALID_FIRE_RATINGS = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]  # hours

# Exposure classes
VALID_EXPOSURES = ["mild", "moderate", "severe", "very_severe", "extreme"]

# Support types
VALID_SUPPORT_TYPES = [
    "simply_supported",
    "continuous",
    "cantilever",
    "interior_panel",
    "edge_panel",
    "corner_panel",
]

# Support types applicable to a BEAM's span/depth (deflection) check --
# beams don't have the slab "panel" support conditions.
VALID_BEAM_SUPPORT_TYPES = [
    "simply_supported",
    "continuous",
    "cantilever",
]

# Top (hogging) bars at a continuous support run this fraction of the clear
# span beyond each support face (simplified curtailment, SP 34 practice).
SUPPORT_BAR_EXTENSION = 0.3
