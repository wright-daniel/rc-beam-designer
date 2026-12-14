"""
schema.py — Phase D: Common Output Schema for RCDesignSuite

Every module (Beam, Slab, Column, Footing) calls standardize_result()
at the end of its design function.  The function ADDS the six standard
keys to the result dict without removing any module-specific keys, so
all existing callers keep working unchanged.

Standard keys added (Phase D target schema):
  recommended       — the top-ranked constructible reinforcement arrangement
  adequate          — list of adequate arrangements (totalArea >= required)
  nearMiss          — list of near-miss arrangements (totalArea < required,
                      with required/provided/shortfall fields)
  utilization       — dict keyed by check name → {ratio, percent, label,
                      status, classification}
  criticalityRanking — list sorted by (severity DESC, ratio DESC), most
                      critical check first
  designDriver      — {key, label, status, marginRatio} — the single check
                      with the least margin to its limit
  summary           — one-sentence human-readable verdict string

WHY ADDITIVE:
  Removing or renaming existing module-specific keys (e.g. beam's
  'momentUtilization', column's 'loadUtilization') would break the GUI,
  PDF generators, and test suites that already read those fields.  The
  standard schema is layered on top, not a replacement.

MODULE ADAPTERS:
  Each module has an adapter (_build_*_standard) that reads that module's
  native internal structure and produces the common fields.  The adapters
  live here rather than in the module files so that schema.py is the
  single place to maintain the standard shape.
"""

from __future__ import annotations

import reinforcement_optimizer as _reinforcement_optimizer

# ---------------------------------------------------------------------------
# Capacity utilization bands — same as Footing (F3) and Column (Sprint 4A)
# ---------------------------------------------------------------------------
_CAPACITY_BANDS = (
    (50.0,  "Overdesigned"),
    (70.0,  "Conservative"),
    (85.0,  "Efficient"),
    (95.0,  "Highly Utilized"),
)


def _classify_utilization(ratio: float) -> str:
    """Map a 0-to-1+ utilization ratio to a plain-English band label."""
    if ratio is None:
        return "N/A"
    pct = ratio * 100.0
    for limit, label in _CAPACITY_BANDS:
        if pct < limit:
            return label
    return "Near Limit"


# ---------------------------------------------------------------------------
# Status severity rank — higher = more severe
# ---------------------------------------------------------------------------
_STATUS_RANK = {"UNSAFE": 2, "DETAILING REQUIRED": 1, "SAFE": 0}


def _severity_sort_key(status: str, ratio: float):
    return (_STATUS_RANK.get(status, 0), ratio)


# ---------------------------------------------------------------------------
# Criticality ranking builder — module-agnostic
# ---------------------------------------------------------------------------
def _build_criticality_ranking(utilization: dict) -> list:
    """Sort utilization entries by (severity DESC, ratio DESC) and return
    as a list — most critical check first.  Works for any module once
    'utilization' is in the standard format."""
    entries = []
    for key, u in utilization.items():
        if u is None:
            continue
        ratio  = u.get("ratio")
        status = u.get("status", "SAFE")
        if ratio is None:
            continue
        entries.append({
            "label":          u.get("label", key),
            "ratio":          ratio,
            "percent":        u.get("percent", f"{ratio*100:.1f}%"),
            "status":         status,
            "classification": u.get("classification", _classify_utilization(ratio)),
        })
    entries.sort(key=lambda e: _severity_sort_key(e["status"], e["ratio"]), reverse=True)
    return entries


# ---------------------------------------------------------------------------
# Design driver builder — module-agnostic
# ---------------------------------------------------------------------------
def _build_design_driver_from_ranking(criticality_ranking: list):
    """Take the first entry from criticalityRanking as the design driver.
    Returns the standard {key, label, status, marginRatio} dict, or None
    when the ranking is empty."""
    if not criticality_ranking:
        return None
    top = criticality_ranking[0]
    ratio = top.get("ratio", 0.0)
    # marginRatio: how far past the limit (ratio-1, always >= 0 if failing)
    margin_ratio = ratio - 1.0
    return {
        "key":         top.get("label", ""),   # best available key for generic adapter
        "label":       top.get("label", ""),
        "status":      top.get("status", "SAFE"),
        "marginRatio": margin_ratio,
    }


# ---------------------------------------------------------------------------
# Summary builder
# ---------------------------------------------------------------------------
def _build_summary(verdict: str, design_driver, module_name: str) -> str:
    """One-sentence human-readable summary suitable for report headers."""
    if verdict == "SAFE":
        if design_driver:
            return (
                f"{module_name} design is SAFE. "
                f"Governing check: {design_driver['label']} "
                f"({design_driver['status']}, "
                f"{abs(design_driver['marginRatio'])*100:.1f}% from limit)."
            )
        return f"{module_name} design is SAFE."
    elif verdict == "DETAILING REQUIRED":
        if design_driver:
            return (
                f"{module_name} design: DETAILING REQUIRED. "
                f"Governing check: {design_driver['label']}. "
                f"Structural capacity is adequate; address detailing before construction."
            )
        return (
            f"{module_name} design: DETAILING REQUIRED. "
            f"Structural capacity is adequate; address detailing before construction."
        )
    else:  # UNSAFE
        if design_driver:
            return (
                f"{module_name} design is UNSAFE. "
                f"Governing check: {design_driver['label']} ({design_driver['status']}). "
                f"Revise section geometry or reinforcement."
            )
        return f"{module_name} design is UNSAFE. Revise section geometry or reinforcement."


# ---------------------------------------------------------------------------
# Optimizer fields extractor — pulls recommended/adequate/nearMiss from
# wherever the module stores its optimizer result.
# ---------------------------------------------------------------------------
def _extract_optimizer_fields(result: dict, optimizer_key: str) -> tuple:
    """Return (recommended, adequate, nearMiss) from result[optimizer_key].
    Returns (None, [], []) if the optimizer result is absent or incomplete.
    """
    opt = result.get(optimizer_key) or {}
    recommended = opt.get("recommended")
    adequate    = opt.get("adequate") or opt.get("combinations") or []
    near_miss   = opt.get("nearMiss") or opt.get("inadequate") or []
    return recommended, adequate, near_miss


# ===========================================================================
# Module-specific utilization adapters
# Each adapter reads the module's native result dict and returns a
# 'utilization' dict in the standard format:
#   { check_key: { ratio, percent, label, status, classification }, ... }
# ===========================================================================

def _footing_utilization(result: dict) -> dict:
    """Footing already produces utilization in the standard format (F1C).
    Just return it directly.  If it's absent (shouldn't happen), return {}."""
    return result.get("utilization") or {}


def _column_utilization(result: dict) -> dict:
    """Column has loadUtilization and checks dict; build a standard
    utilization entry for each check that carries required/provided data.

    Column checks: minimumSteel, maximumSteel, loadCapacity, tieSpacing,
    steelPercentage, minimumBarCount, barArrangementFeasibility, tieDiameter.

    The loadUtilization dict (demand/capacity/ratio) maps to the loadCapacity
    check.  All other checks use a 0/1 boolean pass/fail ratio since they
    don't carry a numeric ratio natively.
    """
    checks = result.get("checks") or {}
    utilization = {}

    # loadCapacity: use the pre-computed ratio from loadUtilization
    lu = result.get("loadUtilization") or {}
    lu_ratio = lu.get("ratio")
    lc_status = (checks.get("loadCapacity") or {}).get("status", "SAFE")
    if lu_ratio is not None:
        utilization["loadCapacity"] = {
            "ratio":          lu_ratio,
            "percent":        f"{lu_ratio*100:.1f}%",
            "label":          "Load Capacity",
            "status":         lc_status,
            "classification": _classify_utilization(lu_ratio),
        }

    # All other checks: derive a synthetic ratio from required/provided when
    # available, otherwise use 0.0 (SAFE) or 1.0+ (not SAFE).
    # Labels come directly from check["shortName"] — single source of truth.
    # Ratio direction is comparator-aware:
    #   "≥" checks (lower-limit): ratio = provided / required  (1.0 = exactly at limit)
    #   "≤" checks (upper-limit): ratio = provided / required  (same — 1.0 = at limit)
    #   This is uniform: ratio < 1 means headroom, ratio >= 1 means at/past limit.
    _other_check_keys = [
        "minimumSteel",
        "maximumSteel",
        "tieSpacing",
        "steelPercentage",
        "minimumBarCount",
        "barArrangementFeasibility",
        "tieDiameter",
    ]
    # Checks whose required/provided fields encode a range (min/max limits) rather
    # than a genuine demand/capacity pair.  Use boolean fallback for these.
    _RANGE_CHECKS = {"steelPercentage"}
    for key in _other_check_keys:
        chk = checks.get(key) or {}
        status = chk.get("status", "SAFE")
        label  = chk.get("shortName") or key  # shortName is the single source of truth
        req    = chk.get("required")
        prov   = chk.get("provided")
        comp   = chk.get("comparator", "≥")
        if key in _RANGE_CHECKS:
            # Range-encoded checks cannot produce a meaningful ratio from req/prov;
            # use boolean fallback so they don't distort criticality ranking.
            ratio = 0.0 if status == "SAFE" else 1.05
        elif isinstance(req, (int, float)) and isinstance(prov, (int, float)) and req > 0:
            if comp == "≤":
                # upper-limit check: utilization = provided / required
                ratio = prov / req
            else:
                # lower-limit check (≥): utilization = required / provided (demand / capacity)
                ratio = req / prov if prov > 0 else (0.0 if status == "SAFE" else 1.05)
        else:
            # Boolean fallback: SAFE → 0.0 (plenty of reserve), anything else → 1.05
            ratio = 0.0 if status == "SAFE" else 1.05
        utilization[key] = {
            "ratio":          ratio,
            "percent":        f"{ratio*100:.1f}%",
            "label":          label,
            "status":         status,
            "classification": _classify_utilization(ratio),
        }

    return utilization


def _beam_utilization(result: dict) -> dict:
    """Beam has momentUtilization, shearUtilization, and checks dict.
    Build a standard utilization dict from both.
    """
    checks = result.get("checks") or {}
    utilization = {}

    # Moment (flexure)
    mu_data = result.get("momentUtilization") or {}
    mu_ratio = mu_data.get("ratio")
    flex_status = (checks.get("neutralAxis") or {}).get("status", "SAFE")
    if mu_ratio is not None:
        utilization["flexure"] = {
            "ratio":          mu_ratio,
            "percent":        f"{mu_ratio*100:.1f}%",
            "label":          "Flexure",
            "status":         flex_status,
            "classification": _classify_utilization(mu_ratio),
        }

    # Shear
    vu_data  = result.get("shearUtilization") or {}
    vu_ratio = vu_data.get("ratio")
    shear_status = (checks.get("shearSectionAdequacy") or {}).get("status", "SAFE")
    if vu_ratio is not None:
        utilization["shear"] = {
            "ratio":          vu_ratio,
            "percent":        f"{vu_ratio*100:.1f}%",
            "label":          "Shear",
            "status":         shear_status,
            "classification": _classify_utilization(vu_ratio),
        }

    # Remaining checks: boolean-derived ratio.
    # Labels come directly from check["shortName"] — single source of truth (Bug 4 fix).
    _beam_other_keys = [
        "minimumSteel",
        "maximumSteel",
        "developmentLengthTension",
        "deflection",
    ]
    for key in _beam_other_keys:
        chk = checks.get(key) or {}
        status = chk.get("status", "SAFE")
        label  = chk.get("shortName") or key  # shortName is the single source of truth
        req  = chk.get("required")
        prov = chk.get("provided")
        if isinstance(req, (int, float)) and isinstance(prov, (int, float)) and prov > 0:
            ratio = req / prov
        else:
            ratio = 0.0 if status == "SAFE" else 1.05
        utilization[key] = {
            "ratio":          ratio,
            "percent":        f"{ratio*100:.1f}%",
            "label":          label,
            "status":         status,
            "classification": _classify_utilization(ratio),
        }

    return utilization


def _slab_utilization(result: dict) -> dict:
    """Slab has no explicit utilization dict; derive from checks."""
    checks = result.get("checks") or {}
    utilization = {}

    # Labels come directly from check["shortName"] — single source of truth (Bug 4 fix).
    _slab_check_keys = [
        "depthAdequacy",
        "shear",
        "minimumSteel",
        "maximumSteel",
        "deflection",
        "developmentLength",
        "developmentLengthSecondary",
        "mainSteelMaxSpacing",
        "distSteelMaxSpacing",
    ]
    for key in _slab_check_keys:
        chk = checks.get(key) or {}
        status = chk.get("status", "SAFE")
        label  = chk.get("shortName") or key  # shortName is the single source of truth
        req  = chk.get("required")
        prov = chk.get("provided")
        if isinstance(req, (int, float)) and isinstance(prov, (int, float)) and prov > 0:
            ratio = req / prov
        else:
            ratio = 0.0 if status == "SAFE" else 1.05
        utilization[key] = {
            "ratio":          ratio,
            "percent":        f"{ratio*100:.1f}%",
            "label":          label,
            "status":         status,
            "classification": _classify_utilization(ratio),
        }

    return utilization


# ===========================================================================
# Check enrichment — Bug 1 fix
# Stamps 'unit' and 'comparator' onto every check entry that is missing them.
# These are deterministic from the check key: engineering meaning doesn't change.
# ===========================================================================

# Canonical unit and comparator for each check key across all modules.
# "comparator" follows SCHEMA_SPEC.md §2:
#   "≤" → provided must be ≤ required  (upper-limit check)
#   "≥" → provided must be ≥ required  (lower-limit check)
_CHECK_METADATA: dict[str, dict] = {
    # ── Footing ────────────────────────────────────────────────────────────
    "bearingPressure":        {"unit": "N/mm²", "comparator": "≤"},
    "oneWayShear":            {"unit": "N/mm²", "comparator": "≤"},
    "punchingShear":          {"unit": "N/mm²", "comparator": "≤"},
    "flexure":                {"unit": "kN·m",  "comparator": "≤"},
    # ── Shared (footing + others) ──────────────────────────────────────────
    "minimumSteel":           {"unit": "mm²",   "comparator": "≥"},
    "maximumSteel":           {"unit": "mm²",   "comparator": "≤"},
    "barSpacing":             {"unit": "mm",    "comparator": "≤"},
    "developmentLength":      {"unit": "mm",    "comparator": "≥"},
    # ── Column ────────────────────────────────────────────────────────────
    "loadCapacity":           {"unit": "kN",    "comparator": "≥"},
    "tieSpacing":             {"unit": "mm",    "comparator": "≤"},
    "steelPercentage":        {"unit": "%",     "comparator": "≥"},
    "minimumBarCount":        {"unit": "bars",  "comparator": "≥"},
    "barArrangementFeasibility": {"unit": "mm", "comparator": "≥"},
    "tieDiameter":            {"unit": "mm",    "comparator": "≥"},
    # Spiral column checks -- comparator for spiralPitch is "≥" because
    # result["checks"]["spiralPitch"]["required"] stores minPitch (the
    # floor the provided pitch must clear), not the ceiling. The ceiling
    # (maxPitch) lives in "maxAllowed" and is enforced by the status
    # flag, but the single-comparator schema convention tags the primary
    # required/provided pair: provided ≥ required (≥ minimum pitch).
    "spiralPitch":            {"unit": "mm",    "comparator": "≥"},
    "spiralDiameter":         {"unit": "mm",    "comparator": "≥"},
    # helixVolumeRatio: dimensionless ratio, provided ≥ required
    "helixVolumeRatio":       {"unit": "",      "comparator": "≥"},
    # ── Long column (slenderness) ─────────────────────────────────────────────
    # All slenderness checks are always SAFE (structural consequence already
    # captured in Pu_design). Comparators reflect the direction of the
    # required/provided pair: slendernessRatio is a ceiling (≤ 12 = short);
    # the eccentricity/moment checks are floors (provided ≥ required minimum).
    "slendernessRatio":       {"unit": "",      "comparator": "≤"},
    "minimumEccentricity":    {"unit": "mm",    "comparator": "≥"},
    "additionalMoment":       {"unit": "kN·m",  "comparator": "≥"},
    "designMoment":           {"unit": "kN·m",  "comparator": "≥"},
    # ── Beam ──────────────────────────────────────────────────────────────
    "neutralAxis":            {"unit": "mm",    "comparator": "≤"},
    "momentCapacity":         {"unit": "kN·m",  "comparator": "≥"},
    "providedTensionSteel":   {"unit": "mm²",   "comparator": "≥"},
    "providedCompressionSteel": {"unit": "mm²", "comparator": "≥"},
    "shearSectionAdequacy":   {"unit": "N/mm²", "comparator": "≤"},
    "shearReinforcementSpacing": {"unit": "mm", "comparator": "≤"},
    "shearMaxSpacing":        {"unit": "mm",    "comparator": "≤"},
    "developmentLengthTension": {"unit": "mm",  "comparator": "≥"},
    "deflection":             {"unit": "L/d",   "comparator": "≤"},
    # ── Slab ──────────────────────────────────────────────────────────────
    "depthAdequacy":          {"unit": "mm",    "comparator": "≥"},
    "cover":                  {"unit": "mm",    "comparator": "≥"},
    "shear":                  {"unit": "N/mm²", "comparator": "≤"},
    "developmentLengthSecondary": {"unit": "mm", "comparator": "≥"},
    "mainSteelMaxSpacing":    {"unit": "mm",    "comparator": "≤"},
    "distSteelMaxSpacing":    {"unit": "mm",    "comparator": "≤"},
}


def _enrich_checks(checks: dict) -> None:
    """Stamp 'unit' and 'comparator' onto any check entry missing them.
    Mutates the checks dict in place.  No-op for checks already carrying both.
    """
    for key, entry in checks.items():
        if not isinstance(entry, dict):
            continue
        meta = _CHECK_METADATA.get(key, {})
        if not entry.get("unit"):
            entry["unit"] = meta.get("unit", "")
        if not entry.get("comparator"):
            entry["comparator"] = meta.get("comparator", "≤")


# ===========================================================================
# Public entry point
# ===========================================================================
_UTILIZATION_BUILDERS = {
    "footing": _footing_utilization,
    "column":  _column_utilization,
    "beam":    _beam_utilization,
    "slab":    _slab_utilization,
}

_OPTIMIZER_KEY = {
    "footing": "reinforcementOptimizer",
    "column":  "barArrangementOptimizer",
    "beam":    "tensionBars",
    "slab":    None,  # slab has no optimizer yet
}

_MODULE_DISPLAY_NAME = {
    "footing": "Footing",
    "column":  "Column",
    "beam":    "Beam",
    "slab":    "Slab",
}


def standardize_result(result: dict, module: str) -> dict:
    """Add the six Phase-D standard keys to result IN PLACE and return result.

    Parameters
    ----------
    result : dict
        The raw result dict from a module's design function.
    module : str
        One of "footing", "column", "beam", "slab".

    Returns
    -------
    The same dict, mutated to include:
      utilization, criticalityRanking, designDriver (if not already present),
      recommended, adequate, nearMiss, summary.

    All existing keys are preserved unchanged.
    """
    module = module.lower()

    # ── 0. Enrich checks with unit/comparator metadata (Bug 1 fix) ───────────
    _enrich_checks(result.get("checks") or {})

    # ── 1. utilization ───────────────────────────────────────────────────────
    builder = _UTILIZATION_BUILDERS.get(module)
    if builder and "utilization" not in result:
        result["utilization"] = builder(result)
    elif builder and module != "footing":
        # footing already owns its utilization; others should always go through
        # the builder even if a partial dict exists.
        result["utilization"] = builder(result)

    # ── 2. criticalityRanking ─────────────────────────────────────────────────
    if "criticalityRanking" not in result:
        result["criticalityRanking"] = _build_criticality_ranking(
            result.get("utilization") or {}
        )

    # ── 3. designDriver ──────────────────────────────────────────────────────
    # Footing and Column already compute designDriver natively (and more
    # accurately than the generic ranking-based fallback here).  Only fill in
    # for modules that don't already have it.
    if "designDriver" not in result:
        result["designDriver"] = _build_design_driver_from_ranking(
            result.get("criticalityRanking") or []
        )

    # ── 4. recommended / adequate / nearMiss ─────────────────────────────────
    opt_key = _OPTIMIZER_KEY.get(module)
    recommended, adequate, near_miss = _extract_optimizer_fields(result, opt_key)

    # Column's barArrangementOptimizer has recommended + a ranked
    # alternatives list, where alternatives[0] IS recommended (confirmed:
    # the same dict, not a separate entry) -- so the real Pool-A-equivalent
    # is the alternatives list itself, not a single-item list discarding
    # the other 9 ranked candidates. Column has no near-miss/inadequate
    # concept (its search only ever returns fitting bar arrangements), so
    # nearMiss stays empty here, not because the field doesn't matter but
    # because there is nothing to put in it without changing Column's own
    # search to track rejected/undersized candidates -- a real feature
    # gap, not a mapping shortcut, see schema.py module docstring.
    if module == "column":
        bar_opt = result.get("barArrangementOptimizer") or {}
        raw_rec  = bar_opt.get("recommended")
        raw_alts = bar_opt.get("alternatives") or (
            [raw_rec] if raw_rec else []
        )

        def _remap_column_entry(entry):
            """Map column optimizer native keys → schema OptimizerEntry shape."""
            if entry is None:
                return None
            fit = entry.get("fit") or {}
            num_bars    = entry.get("numBars")
            bar_dia     = entry.get("barDiameter")
            ast_prov    = entry.get("astProvided")
            # spacing: centre-to-centre = clear spacing + bar diameter
            clear_sp    = fit.get("availableClearSpacing")
            spacing     = (clear_sp + bar_dia) if (
                isinstance(clear_sp, (int, float)) and isinstance(bar_dia, (int, float))
            ) else None
            mapped = {
                "count":     int(num_bars) if num_bars is not None else None,
                "diameter":  int(bar_dia)  if bar_dia  is not None else None,
                "totalArea": float(ast_prov) if ast_prov is not None else None,
                "spacing":   float(spacing)  if spacing  is not None else None,
            }
            # Preserve any extra fields (isOptimal, reason, score, etc.)
            for k, v in entry.items():
                if k not in ("numBars", "barDiameter", "astProvided", "fit"):
                    mapped[k] = v
            return mapped

        recommended = _remap_column_entry(raw_rec)
        adequate    = [_remap_column_entry(a) for a in raw_alts]
        # recommended must be the same object as adequate[0] per schema spec
        if adequate and raw_rec is raw_alts[0]:
            recommended = adequate[0]
        near_miss   = []

    # Beam's tensionBars has a recommended arrangement (the top-level
    # notation/diameter/totalArea fields) plus a flat, unranked
    # "alternatives" list with no adequacy/quality filtering -- confirmed
    # during the Phase C audit that this list already contains the same
    # class of oversized-candidate problem Footing's O3.1 quality filter
    # exists to solve (e.g. a real run surfaced a 2-32\u00d8 alternative at
    # +1084mm\u00b2/+173% excess). Two fixes vs. the original mapping here:
    #   1. `recommended` is reshaped into the SAME flat shape as
    #      `alternatives` entries ({count, diameter, totalArea, ...})
    #      instead of nesting the entire tensionBars dict (which has
    #      "layers"/"alternatives" inside it) as adequate[0] -- the
    #      original mapping produced a list where item 0 had a
    #      completely different key set than items 1+, which would break
    #      any generic renderer iterating this list uniformly.
    #   2. Alternatives exceeding Footing's O3.1 excess-steel ceiling
    #      (MAX_EXCESS_STEEL_RATIO) are filtered out before being
    #      included, with the same "don't filter to empty" fallback O3.1
    #      uses, so beam's adequate list doesn't surface the same
    #      unrealistic candidates the audit found.
    elif module == "beam":
        tb = result.get("tensionBars") or {}
        ast_req = tb.get("astRequired")
        if tb.get("fits"):
            layers = tb.get("layers") or []
            layer0 = layers[0] if layers else {}
            rec_count    = layer0.get("count")
            rec_diameter = tb.get("diameter")
            # Compute minimum clear spacing the same way select_beam_bars() does:
            #   min_clear = max(diameter, 25, agg_size+5)  [agg_size default=20 → 25]
            # Then c/c = clear + diameter.
            # This matches the value stored in the raw candidates list before
            # select_beam_bars_with_layers strips it from the recommended entry.
            rec_spacing = None
            if isinstance(rec_diameter, (int, float)):
                min_clear = max(rec_diameter, 25)  # agg_size=20 → agg_size+5=25, so max is already covered
                rec_spacing = float(min_clear + rec_diameter)  # centre-to-centre
            recommended = {
                "count":     rec_count,
                "diameter":  rec_diameter,
                "totalArea": tb.get("totalArea"),
                "spacing":   rec_spacing,
                "notation":  tb.get("notation"),
            }
        else:
            recommended = None

        def _enrich_beam_alt(alt):
            """Ensure beam alternative has the schema-required 'spacing' field (c/c)."""
            if alt is None:
                return alt
            cs = alt.get("clearSpacing")
            dia = alt.get("diameter")
            if "spacing" not in alt:
                if isinstance(cs, (int, float)) and isinstance(dia, (int, float)):
                    alt = dict(alt, spacing=cs + dia)  # centre-to-centre
            return alt

        raw_alternatives = [_enrich_beam_alt(a) for a in (tb.get("alternatives") or [])]
        if recommended is not None:
            all_candidates = [recommended] + raw_alternatives
        else:
            all_candidates = raw_alternatives
        if ast_req:
            filtered = [c for c in all_candidates
                        if c.get("totalArea") and (c["totalArea"] / ast_req) <= _reinforcement_optimizer.MAX_EXCESS_STEEL_RATIO]
            adequate = filtered if filtered else all_candidates
        else:
            adequate = all_candidates
        near_miss = []

    result.setdefault("recommended", recommended)
    result.setdefault("adequate",    adequate)
    result.setdefault("nearMiss",    near_miss)

    # ── 5. summary ───────────────────────────────────────────────────────────
    if "summary" not in result:
        result["summary"] = _build_summary(
            verdict=result.get("verdict", "SAFE"),
            design_driver=result.get("designDriver"),
            module_name=_MODULE_DISPLAY_NAME.get(module, module.title()),
        )

    return result
