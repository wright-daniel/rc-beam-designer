# RCDesignSuite — Output Schema Specification v1.0

**Status: FROZEN**
Effective from Phase C2 completion.
All four modules (Beam, Slab, Column, Footing) must conform exactly.
Any deviation is an implementation bug, not a schema question.

---

## 1. Result Object (top-level)

Every module's design function returns a single `dict` with the following
keys. The first group is **module-native** (produced by each module
independently). The second group is the **standard schema layer** added by
`schema.standardize_result()`.

### 1.1 Module-native keys (all modules)

| Key | Type | Description |
|-----|------|-------------|
| `checks` | `dict[str → CheckEntry]` | One entry per IS 456 check. Keys are camelCase identifiers (e.g. `"bearingPressure"`, `"flexure"`). |
| `verdict` | `str` | Overall design verdict. One of the **Status Vocabulary** (§6). |
| `verdictReason` | `str` | One-sentence reason for a non-SAFE verdict, or `""` if SAFE. |
| `verdictBreakdown` | `list[VerdictBreakdownEntry]` | Per-category (Capacity / Reinforcement / Detailing) verdict summary. |

### 1.2 Standard schema keys (added by `schema.standardize_result`)

| Key | Type | Null? | Description |
|-----|------|-------|-------------|
| `summary` | `str` | No | One-sentence human-readable verdict. Always contains the `verdict` string. |
| `checks` | `dict` | No | Already present (module-native); `standardize_result` does not touch it. |
| `utilization` | `dict[str → UtilizationEntry]` | No | Per-check utilization ratios and bands. |
| `criticalityRanking` | `list[CriticalityEntry]` | No | All checks sorted worst-first by `(severity DESC, ratio DESC)`. |
| `designDriver` | `DesignDriverEntry \| None` | Yes | The single governing check — the one closest to (or past) its limit. `None` only when no check has a numeric required/provided pair. |
| `recommended` | `OptimizerEntry \| None` | Yes | The top-ranked constructible reinforcement arrangement. `None` when the optimizer finds no adequate solution. |
| `adequate` | `list[OptimizerEntry]` | No | Pool A: all arrangements meeting `totalArea ≥ astRequired`, quality-filtered, ranked, capped at 10 entries. |
| `nearMiss` | `list[NearMissEntry]` | No | Pool B: arrangements where `totalArea < astRequired`, sorted by shortfall ascending, capped at 5 entries. |

---

## 2. CheckEntry

A single IS 456 compliance check. Stored under `result["checks"][<key>]`.

```python
{
    "name":       str,          # Full IS 456 citation, e.g. "Bearing Pressure (IS 456:2000 Cl. 34.1)"
    "shortName":  str,          # Brief display label, e.g. "Bearing Pressure"
    "required":   float,        # Demand or limiting value (direction set by `comparator`)
    "provided":   float,        # Capacity or actual value
    "unit":       str,          # Physical unit string, e.g. "N/mm²", "mm²", "mm", "%"
    "comparator": str,          # "≤"  (provided must be ≤ required)
                                # "≥"  (provided must be ≥ required)
    "status":     StatusVocab,  # See §6
    "note":       str | None,   # Optional remediation hint; only populated when failing
}
```

**Invariants**
- `shortName` is the canonical display label. `designDriver.label` and
  `criticalityRanking[i].label` must match `shortName` for the same check.
- `note` is `None` on passing checks; it must not be `""` (use `None`).
- `comparator` determines the pass/fail direction:
  - `"≤"` → `SAFE` when `provided ≤ required`
  - `"≥"` → `SAFE` when `provided ≥ required`

---

## 3. UtilizationEntry

One entry per check inside `result["utilization"]`.

```python
{
    "ratio":          float,             # demand / capacity, 0–1+ (>1 means exceeded)
    "percent":        str,               # formatted "XX.X%", derived from ratio × 100
    "label":          str,               # Human-readable check name (matches CheckEntry.shortName)
    "status":         StatusVocab,       # See §6
    "classification": UtilizationClass,  # See §7
}
```

**Ratio convention** (uniform across all modules):
- 0.0 = no demand at all (very conservative)
- 1.0 = exactly at limit
- > 1.0 = limit exceeded (UNSAFE or DETAILING REQUIRED)

---

## 4. CriticalityEntry

Items in the `result["criticalityRanking"]` list.

```python
{
    "label":          str,             # Same as UtilizationEntry.label for the same check
    "ratio":          float,           # Same as UtilizationEntry.ratio
    "percent":        str,             # Same as UtilizationEntry.percent
    "status":         StatusVocab,     # See §6
    "classification": UtilizationClass # See §7
}
```

**Sort order**: descending by `(severity_rank(status), ratio)`.  
`criticalityRanking[0]` is always the most critical check.  
Severity rank: `UNSAFE = 2 > DETAILING REQUIRED = 1 > SAFE = 0`.

---

## 5. DesignDriverEntry

`result["designDriver"]` — the governing check (smallest margin to failure,
after severity ordering).

```python
{
    "key":         str,          # Dict key from result["checks"], e.g. "bearingPressure"
    "label":       str,          # Same as CheckEntry.shortName for this check
    "status":      StatusVocab,  # See §6
    "marginRatio": float,        # (governing / limiting) − 1
                                 # ≥ 0: at or past the limit
                                 # < 0: still has headroom (common on SAFE designs)
}
```

**Relationship to criticalityRanking**:  
`designDriver.label` must equal `criticalityRanking[0].label` and  
`designDriver.status` must equal `criticalityRanking[0].status`.

**marginRatio sign**:
- Positive (or zero): the governing value exceeds (or is exactly at) its limit.
  `abs(marginRatio) × 100` = percentage by which limit is exceeded.
- Negative: the design has headroom.
  `abs(marginRatio) × 100` = percentage margin remaining.

---

## 6. OptimizerEntry (Pool A — adequate)

Items in `result["adequate"]` and the `result["recommended"]` object.

```python
{
    "count":     int,    # Number of bars
    "diameter":  int,    # Bar diameter in mm (standard IS sizes: 8, 10, 12, 16, 20, 25, 32)
    "totalArea": float,  # Total steel area in mm²  (= count × π/4 × diameter²)
    "spacing":   float,  # Centre-to-centre bar spacing in mm

    # Present only on recommended (adequate[0]):
    "isOptimal": bool,   # Always True on recommended entry
    "reason":    str,    # e.g. "Recommended: 4Y12"
}
```

**Pool A invariants**:
- `totalArea ≥ astRequired` for every entry.
- `recommended` is the same Python object as `adequate[0]`
  (`recommended is adequate[0]` must be True when `allAdequate` is True).
- `len(adequate) ≤ 10`.
- Sorted by `(count ASC, spacing DESC, totalArea − astRequired ASC)` —
  fewest bars first, widest spacing as tiebreaker, least excess as final tiebreaker.
- No duplicate `(count, diameter)` pairs within the pool.

---

## 7. NearMissEntry (Pool B — near-miss)

Items in `result["nearMiss"]`.

```python
{
    "count":     int,    # Number of bars
    "diameter":  int,    # Bar diameter in mm
    "totalArea": float,  # Total steel area in mm²  (same value as `provided`)
    "spacing":   float,  # Centre-to-centre bar spacing in mm

    # Required additional fields for near-miss entries:
    "required":  float,  # astRequired — the demand this arrangement cannot meet
    "provided":  float,  # totalArea — the steel area this arrangement provides
    "shortfall": float,  # required − provided  (always > 0)
}
```

**Pool B invariants**:
- `totalArea < astRequired` for every entry (`provided < required`).
- `shortfall = required − provided` exactly (to floating-point precision).
- `len(nearMiss) ≤ 5`.
- Sorted by `shortfall ASC` — closest miss first.
- No duplicate `(count, diameter)` pairs within the pool.
- No overlap between `adequate` and `nearMiss` on `(count, diameter)`.

---

## 8. VerdictBreakdownEntry

Items in `result["verdictBreakdown"]`.

```python
{
    "label":  str,          # Category name: "Capacity", "Reinforcement", or "Detailing"
    "status": StatusVocab,  # See §6 — worst status among all checks in this category
}
```

---

## 9. Summary String

`result["summary"]` is a single, non-empty English sentence suitable for a
report header. It must contain the `verdict` string verbatim.

Template by verdict:
- **SAFE**: `"{Module} design is SAFE. Governing check: {label} ({status}, {pct}% from limit)."`
- **DETAILING REQUIRED**: `"{Module} design: DETAILING REQUIRED. Governing check: {label}. Structural capacity is adequate; address detailing before construction."`
- **UNSAFE**: `"{Module} design is UNSAFE. Governing check: {label} ({status}). Revise section geometry or reinforcement."`

---

## 10. Status Vocabulary

Exactly three values are valid for any `status` field:

| Value | Meaning | Severity rank |
|-------|---------|---------------|
| `"SAFE"` | Check passes with no qualification | 0 |
| `"DETAILING REQUIRED"` | Structural capacity adequate; detailing non-conformance must be resolved | 1 |
| `"UNSAFE"` | Structural capacity insufficient; section or reinforcement must be revised | 2 |

**Rules**:
- `"UNSAFE"` is reserved for structural capacity failures only.
- Detailing non-conformances (spacing, cover, development length, tie diameter) use
  `"DETAILING REQUIRED"`, never `"UNSAFE"`.
- The string must be an exact match (case-sensitive, space included in
  `"DETAILING REQUIRED"`). No abbreviations.

---

## 11. Utilization Classification Bands

`UtilizationClass` is one of five string labels, assigned by `ratio × 100`:

| Band | Condition | Label |
|------|-----------|-------|
| 1 | `pct < 50` | `"Overdesigned"` |
| 2 | `50 ≤ pct < 70` | `"Conservative"` |
| 3 | `70 ≤ pct < 85` | `"Efficient"` |
| 4 | `85 ≤ pct < 95` | `"Highly Utilized"` |
| 5 | `pct ≥ 95` | `"Near Limit"` |

These are the same bands as `schema._CAPACITY_BANDS`. All five labels are
the complete vocabulary. No other strings are permitted in a
`classification` field.

---

## 12. Optimizer Key Mapping (module → result field)

| Module | result key holding the raw optimizer output |
|--------|---------------------------------------------|
| `footing` | `result["reinforcementOptimizer"]` |
| `column` | `result["barArrangementOptimizer"]` |
| `beam` | `result["tensionBars"]` |
| `slab` | *(no optimizer yet; `adequate = []`, `nearMiss = []`, `recommended = None`)* |

`schema.standardize_result()` reads from these module-specific keys and
writes the normalised `recommended`, `adequate`, `nearMiss` standard fields.
All downstream consumers (GUI, PDF, tests) read only the standard fields.

---

## 13. Backward-Compatibility Keys

These module-specific keys must **not** be removed. They are consumed by
the existing GUI and PDF generators. The standard schema is additive — it
layers on top, never replaces.

| Module | Required backward-compat keys |
|--------|-------------------------------|
| `beam` | `checks`, `verdict`, `verdictBreakdown`, `verdictReason`, `tensionBars`, `detailingSummary`, `momentUtilization` |
| `column` | `checks`, `verdict`, `verdictBreakdown`, `verdictReason`, `barArrangementOptimizer`, `optimizationAdvisor`, `designDriver`, `loadUtilization` |
| `slab` | `checks`, `verdict`, `verdictBreakdown`, `verdictReason`, `detailingSummary`, `mainSpacing`, `distSpacing` |
| `footing` | `checks`, `verdict`, `verdictBreakdown`, `verdictReason`, `reinforcementOptimizer`, `criticalityRanking`, `utilization`, `designDriver` |

---

## 14. Module-Specific Check Keys

These are the `checks` dict keys each module produces. They are stable and
must not be renamed without a formal schema revision.

### Footing
`bearingPressure`, `oneWayShear`, `punchingShear`, `flexure`,
`minimumSteel`, `maximumSteel`, `barSpacing`, `developmentLength`

### Column
`loadCapacity`, `minimumSteel`, `maximumSteel`, `tieSpacing`,
`steelPercentage`, `minimumBarCount`, `barArrangementFeasibility`,
`tieDiameter`

### Beam
`neutralAxis`, `shearSectionAdequacy`, `minimumSteel`, `maximumSteel`,
`developmentLengthTension`, `deflection`

### Slab
`depthAdequacy`, `shear`, `minimumSteel`, `maximumSteel`, `deflection`,
`developmentLength`, `developmentLengthSecondary`,
`mainSteelMaxSpacing`, `distSteelMaxSpacing`

---

## 15. Known Module Gaps (not defects, documented limitations)

| Module | Gap | Notes |
|--------|-----|-------|
| `column` | `nearMiss` is always `[]` | Column's bar optimizer only surfaces fitting arrangements; a near-miss pool requires tracking rejected/undersized candidates — a planned future feature, not a mapping shortcut. |
| `slab` | `recommended`, `adequate`, `nearMiss` are all empty/None | No slab optimizer exists yet. |
| `beam` | `nearMiss` is always `[]` | `select_beam_bars` and `select_beam_bars_with_layers` do not track under-area candidates. |

---

## 16. Schema Version History

| Version | Date | Change |
|---------|------|--------|
| v1.0 | 2026-06-23 | Initial frozen schema. Covers Beam, Slab, Column, Footing. |
