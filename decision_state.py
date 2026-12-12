"""
decision_state.py
=================
Single source of truth for the column module's post-check engineering
decisions.

Every piece of output that depends on the check results -- the governing
check, design driver, severity, capacity utilization, recommendations,
and engineering notes -- is derived from a single DecisionState object
rather than from scattered fragments of the result dict.

Architecture
------------
The pipeline is:

    Inputs
      │
      ▼
    Validation
      │
      ▼
    Automatic Classification
      │
      ▼
    Design Solver  (Ast, bars, capacity)
      │
      ▼
    Design Checks  (_run_column_checks)
      │
      ▼
    DecisionState.from_checks(checks, result)   ← this module
      │
      ▼
    Summary / Driver / Recommendations / Notes / Report
    (all read DecisionState, nothing else)

Rationale
---------
Before this object existed, the governing logic was computed independently
in four places:

  1. _compute_design_driver (column_design.py)
  2. build_column_notes (ui/notes.py)
  3. build_column_recommendations (ui/recommendations.py)
  4. Various main.py narrative branches

That meant the Design Driver, the Engineering Notes, and the
Recommendations could silently disagree.  The DecisionState object
eliminates that class of bug by ensuring there is exactly one place
where "which check is governing this design?" is answered, and
everything else is read-only presentation over that answer.

Driver selection algorithm (documented here as part of the specification)
--------------------------------------------------------------------------
  Tier 0 -- UNSAFE checks           (structural failure, must fix before use)
  Tier 1 -- DETAILING REQUIRED      (code non-compliance, not structurally unsafe)
  Tier 2 -- SAFE (margin-ratio order)(closest to limit among passing checks)

  Within a tier the check with the highest normalised margin wins.
  margin_ratio = (governing_value / limiting_value) − 1  (always ≥ 0)

  This tier ordering ensures an UNSAFE loadCapacity check always outranks
  a DETAILING REQUIRED barArrangementFeasibility check, even if the raw
  margin of the detailing failure is numerically larger.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ── Severity vocabulary (matches build_column_notes) ──────────────────────
SEVERITY_INFO     = "Info"
SEVERITY_ADVISORY = "Advisory"
SEVERITY_WARNING  = "Warning"


@dataclass
class EngineNote:
    """Structured engineering note — richer than a plain string tuple."""
    clause:   str   # IS 456 clause reference, e.g. "Cl. 39.3"
    severity: str   # SEVERITY_INFO | SEVERITY_ADVISORY | SEVERITY_WARNING
    category: str   # display heading, e.g. "Optimization"
    message:  str   # human-readable observation

    def as_tuple(self):
        """Legacy (category, text) format for backwards-compat renderers."""
        return (self.category, f"[{self.severity}] {self.message}"
                if self.severity != SEVERITY_INFO else self.message)


@dataclass
class DecisionState:
    """All post-check engineering decisions for one column design.

    Constructed once from the completed checks dict by
    DecisionState.from_checks(); then consumed read-only by summary
    cards, notes, recommendations, and report generators.

    Fields
    ------
    governing_check_key   : key of the check that governs this design
    governing_check       : the check dict itself
    governing_clause      : IS 456 clause for the governing check
    governing_margin      : normalised margin ratio (see module docstring)
    severity              : "UNSAFE" | "DETAILING REQUIRED" | "SAFE"
    utilization_ratio     : demand / capacity (None if capacity unavailable)
    utilization_band      : "Conservative" | "Good" | ... | "Unsafe"
    reserve_capacity_kN   : capacity − demand in kN (negative when UNSAFE)
    notes                 : list of EngineNote
    recommendations       : list of recommendation card dicts (from ui layer)
    design_path           : e.g. "Short Tied", "Long Spiral"
    classification_note   : engine override note when user/geometry disagree
    raw_checks            : the full checks dict (read-only reference)
    """
    governing_check_key:  Optional[str]
    governing_check:      Optional[Dict[str, Any]]
    governing_clause:     str
    governing_margin:     Optional[float]
    severity:             str
    utilization_ratio:    Optional[float]
    utilization_band:     str
    reserve_capacity_kN:  Optional[float]
    notes:                List[EngineNote] = field(default_factory=list)
    recommendations:      List[Dict[str, Any]] = field(default_factory=list)
    design_path:          str = ""
    classification_note:  Optional[str] = None
    raw_checks:           Dict[str, Any] = field(default_factory=dict)

    # ── Clause lookup table ────────────────────────────────────────────────
    _GOVERNING_CLAUSES: Dict[str, str] = field(default_factory=lambda: {
        "loadCapacity":           "IS 456 Cl. 39.3",
        "minimumSteel":           "IS 456 Cl. 26.5.3.1",
        "maximumSteel":           "IS 456 Cl. 26.5.3.1",
        "minimumBarCount":        "IS 456 Cl. 26.5.3.1",
        "tieDiameter":            "IS 456 Cl. 26.5.3.2(c)",
        "tieSpacing":             "IS 456 Cl. 26.5.3.2(c)",
        "barArrangementFeasibility": "IS 456 Cl. 26.3.2",
        "spiralDiameter":         "IS 456 Cl. 26.5.3.2(b)",
        "spiralPitch":            "IS 456 Cl. 26.5.3.2(a)",
        "helixVolumeRatio":       "IS 456 Cl. 39.4.1",
    })

    _TIER: Dict[str, int] = field(default_factory=lambda: {
        "UNSAFE": 0, "DETAILING REQUIRED": 1, "SAFE": 2
    })

    @classmethod
    def from_checks(
        cls,
        checks:            Dict[str, Any],
        result:            Dict[str, Any],
        driver_directions: Dict[str, str],
        driver_labels:     Dict[str, str],
        classify_util,          # callable: ratio → band string
        design_path:       str  = "",
        classification_note: Optional[str] = None,
    ) -> "DecisionState":
        """Build a DecisionState from the completed checks dict.

        Parameters
        ----------
        checks            : the full checks dict from _run_column_checks
        result            : the full result dict (for loadUtilization)
        driver_directions : _DESIGN_DRIVER_DIRECTION map from column_design
        driver_labels     : _DESIGN_DRIVER_LABELS map from column_design
        classify_util     : _classify_capacity_utilization function
        design_path       : e.g. "Short Tied"
        classification_note : engine override note (or None)
        """
        _STATUS_TIER = {"UNSAFE": 0, "DETAILING REQUIRED": 1, "SAFE": 2}
        _CLAUSES = {
            "loadCapacity":              "IS 456 Cl. 39.3",
            "minimumSteel":              "IS 456 Cl. 26.5.3.1",
            "maximumSteel":              "IS 456 Cl. 26.5.3.1",
            "minimumBarCount":           "IS 456 Cl. 26.5.3.1",
            "tieDiameter":               "IS 456 Cl. 26.5.3.2(c)",
            "tieSpacing":                "IS 456 Cl. 26.5.3.2(c)",
            "barArrangementFeasibility": "IS 456 Cl. 26.3.2",
            "spiralDiameter":            "IS 456 Cl. 26.5.3.2(b)",
            "spiralPitch":               "IS 456 Cl. 26.5.3.2(a)",
            "helixVolumeRatio":          "IS 456 Cl. 39.4.1",
            "loadSteelRequirement":      "IS 456 Cl. 39.3",
        }

        # ── Governing check selection (tiered algorithm) ───────────────────
        best_key    = None
        best_check  = None
        best_margin = None
        best_tier   = 999

        for key, direction in driver_directions.items():
            check = checks.get(key)
            if not check:
                continue
            required = check.get("required")
            provided = check.get("provided")
            if not isinstance(required, (int, float)) or \
               not isinstance(provided, (int, float)):
                continue
            if direction == "required_exceeds":
                limiting, governing = provided, required
            else:
                limiting, governing = required, provided
            if not limiting:
                continue
            margin = (governing / limiting) - 1
            tier   = _STATUS_TIER.get(check.get("status", "SAFE"), 2)
            if best_key is None or tier < best_tier or \
               (tier == best_tier and margin > best_margin):
                best_key    = key
                best_check  = check
                best_margin = margin
                best_tier   = tier

        governing_severity = (best_check or {}).get("status", "SAFE")
        governing_clause   = _CLAUSES.get(best_key, "IS 456:2000") if best_key else "IS 456:2000"

        # ── Capacity utilization ───────────────────────────────────────────
        util_block  = result.get("loadUtilization", {})
        util_ratio  = util_block.get("ratio")
        util_band   = classify_util(util_ratio) if util_ratio is not None else "N/A"
        util_cap    = util_block.get("capacity")
        util_demand = util_block.get("demand")
        reserve     = (util_cap - util_demand) if (util_cap and util_demand) else None

        return cls(
            governing_check_key  = best_key,
            governing_check      = best_check,
            governing_clause     = governing_clause,
            governing_margin     = best_margin,
            severity             = governing_severity,
            utilization_ratio    = util_ratio,
            utilization_band     = util_band,
            reserve_capacity_kN  = reserve,
            design_path          = design_path,
            classification_note  = classification_note,
            raw_checks           = checks,
        )

    # ── Convenience properties ─────────────────────────────────────────────
    @property
    def is_safe(self) -> bool:
        return self.severity == "SAFE"

    @property
    def is_unsafe(self) -> bool:
        return self.severity == "UNSAFE"

    @property
    def is_detailing_required(self) -> bool:
        return self.severity == "DETAILING REQUIRED"

    @property
    def governing_label(self) -> str:
        """Short human-readable label for the governing check."""
        if not self.governing_check:
            return "—"
        return self.governing_check.get("shortName",
               self.governing_check.get("name", self.governing_check_key or "—"))

    def as_driver_dict(self) -> Optional[Dict[str, Any]]:
        """Return the designDriver dict shape expected by existing callers."""
        if not self.governing_check_key:
            return None
        return {
            "key":         self.governing_check_key,
            "label":       self.governing_label,
            "status":      self.severity,
            "marginRatio": self.governing_margin,
        }

    def driver_clause_table(self) -> List[Dict[str, str]]:
        """Return a list of {driver, clause} rows for every check,
        suitable for rendering a governing-clause summary table in
        PDF reports or the UI.
        """
        _CLAUSES = {
            "loadCapacity":              "IS 456 Cl. 39.3",
            "loadSteelRequirement":      "IS 456 Cl. 39.3",
            "minimumSteel":              "IS 456 Cl. 26.5.3.1",
            "maximumSteel":              "IS 456 Cl. 26.5.3.1",
            "minimumBarCount":           "IS 456 Cl. 26.5.3.1",
            "tieDiameter":               "IS 456 Cl. 26.5.3.2(c)",
            "tieSpacing":                "IS 456 Cl. 26.5.3.2(c)",
            "barArrangementFeasibility": "IS 456 Cl. 26.3.2",
            "spiralDiameter":            "IS 456 Cl. 26.5.3.2(b)",
            "spiralPitch":               "IS 456 Cl. 26.5.3.2(a)",
            "helixVolumeRatio":          "IS 456 Cl. 39.4.1",
        }
        rows = []
        for key, check in self.raw_checks.items():
            rows.append({
                "driver": check.get("shortName", key),
                "clause": _CLAUSES.get(key, "IS 456:2000"),
                "status": check.get("status", "—"),
            })
        return rows
