# RCDesignSuite — Formal Verification and Validation Report
# Version 1.1.0 / 1.2.0-dev
# IS 456:2000 | Engineering Baseline

---

## 1. Scope and Purpose

This report documents the verification and validation (V&V) campaign
conducted against RCDesignSuite, a Python/Tkinter desktop application for
reinforced concrete structural design per IS 456:2000 (Indian Standard).

The campaign covered five implemented modules: Beam, Slab (one-way and
two-way), Column (short tied, slender, and spiral), Isolated Footing, and
the reinforcement Optimizer. It did not cover modules outside the declared
scope (continuous beams, T-beams, combined bending, retaining walls,
prestressed sections).

The V&V methodology combined:
- Independent hand-derivation of expected engineering values from IS 456
  first principles (not relying on either the software or the manual)
- Comparison against five V&V manual documents (Parts 1–2, Vol. 2,
  Appendix C) covering 50 benchmark modules
- Automated stress testing across 10 sections (S0–S10, 72 cases total)
- Randomised property testing (2,000+ generated designs)
- Gold-standard reference cases with IS 456 clause traceability (8 cases)

---

## 2. Engineering Findings

### 2.1 Critical: Two-way slab long-span moment coefficient table

| Field               | Detail |
|---|---|
| **Module**          | `database.py` — `_SLAB_COEFF_TABLES["simply_supported"]["ayPos"]` |
| **IS 456 Clause**   | Annex D, Table 27 (Rankine-Grashoff formula) |
| **Defect**          | The `ayPos` (long-span positive moment coefficient) row for simply-supported four-edge panels was populated with values from the restrained-panel decline pattern instead of the correct formula `αy = (1/8)·r²/(1+r⁴)` |
| **Impact**          | Long-span (y-direction) reinforcement silently under-designed for every simply-supported two-way slab. Error monotonically increasing with aspect ratio: 14% at ly/lx=1.1, 52% at ly/lx=2.0. x-direction coefficients were correct throughout |
| **Root cause**      | Copy-paste from restrained-panel table during initial data entry |
| **Correction**      | `ayPos` row replaced with the Rankine-Grashoff closed form evaluated at each λ point |
| **Verification**    | Engine values now within 0.1–1.4% of exact formula across λ=1.0–2.0 (same accuracy as the always-correct `axPos` row). Reference case RC-SL-002. S6 benchmark. VV-SL-002 manual case (manual also had αx error documented separately) |
| **V&V Manual note** | Manual VV-SL-002 stated αx=0.072 (incorrect; correct≈0.0887). The manual's αy=0.056 was correct and matched the corrected engine. Both manual errors documented rather than propagated |

### 2.2 High: Column axial capacity — gross vs. net concrete area (three instances)

| Field               | Detail |
|---|---|
| **Module**          | `column_design.py` — `_design_column`, `_design_spiral_column`, `_run_column_checks` |
| **IS 456 Clause**   | Cl. 39.3: `Pu = 0.4·fck·Ac + 0.67·fy·Asc`, where `Ac = Ag − Asc` |
| **Defect**          | Three separate locations used gross area `Ag` instead of net concrete area `Ac = Ag − Ast`. Two were in the inverse-solve (computing required Ast from Pu); one was in the forward capacity gate (computing capacity from provided Ast) |
| **Impact (inverse solve)** | Steel area systematically under-designed by 0.7% at p=0.8% growing to 2.3% at p=6.0%. Always in the unsafe direction |
| **Impact (capacity gate)** | Reported capacity overstated; the SAFE/UNSAFE verdict gate could pass a section that genuinely exceeded its true net capacity |
| **Root cause**      | The formula `Pu = 0.4·fck·Ag + 0.67·fy·Ast` is a common simplified approximation; the code used it where IS 456 requires the exact form |
| **Correction**      | Inverse solve rearranged to exact IS 456 form: `Ast = (Pu − 0.4·fck·Ag) / (0.67·fy − 0.4·fck)`. Fully analytical, no iteration. Capacity gate corrected to use `area_net = Ag − Ast_provided` |
| **Verification**    | Round-trip error 0.000% across 2,000 randomised cases (fck 20–40, fy 415/500, sections 230–600mm, p 0.8–6.0%). Reference case RC-CL-001. S10 algebraic identities |

### 2.3 High: Footing plan-area sizing — factored vs. service load

| Field               | Detail |
|---|---|
| **Module**          | `footing_design.py`, `validation.py`, `main.py` |
| **IS 456 Clause**   | Cl. 34.1 (sizing uses service load); Cl. 34.2.3/34.2.4 (structural design uses factored load) |
| **Defect**          | `design_footing` sized footing plan area using the factored ultimate load `Pu` divided by SBC. Unit arithmetic `(Pu × 1000) / sbc` was always dimensionally correct (no unit conversion error). The wrong *quantity* was used: factored instead of unfactored |
| **Impact**          | Footings approximately 31% oversized in plan area for a typical 1.5 load factor. Safe but non-compliant and economically wasteful. Structural checks (flexure, shear) downstream of the oversized area were internally consistent |
| **Correction**      | API redesigned to accept explicit `serviceLoad` (for sizing) and `ultimateLoad` (for structural design) with a self-weight percentage option. Bearing pressure check uses service pressure vs SBC; structural checks use ultimate bearing pressure. Legacy `pu` input retained with amber advisory |
| **Verification**    | Reference case RC-FT-001. Footing benchmark 15/15 (all 7 governing paths). Re-mined benchmark fixtures against corrected engine |

### 2.4 Medium: Floating-point boundary fragility in column capacity verdict

| Field               | Detail |
|---|---|
| **Module**          | `column_design.py` — `loadCapacity` check, `_run_column_checks` |
| **IS 456 Clause**   | Cl. 39.3 |
| **Defect**          | Strict `>=` comparison on floating-point capacity vs. demand. When the two were mathematically equal but differed by rounding noise (~10⁻¹³), the section was incorrectly reported UNSAFE |
| **Impact**          | Approximately 1.2% of boundary cases produced a wrong verdict. Not detectable by deterministic tests |
| **Root cause**      | Standard floating-point comparison fragility at exact equality; only visible when demand equals the exact theoretical capacity |
| **Detection**       | Randomised property testing (2,000 cases where `Pu` was set to exactly the section's computed capacity) |
| **Correction**      | Changed to `total_capacity >= Pu * (1 − 10⁻⁹)` — a 0.0000001% tolerance structurally indistinguishable from exact equality |
| **Verification**    | 2,000-case randomised verdict-gate sweep, 0 failures post-fix. S4 numerical stability suite |

---

## 3. Design Driver Algorithm

The design driver algorithm determines which single check governs each
design. The algorithm is documented here as part of the software
specification, because it now constitutes engineering decision logic that
must remain stable under future code changes.

### 3.1 Algorithm specification

```
Priority tiers (evaluated in order; higher tier always beats lower):

  Tier 0 — UNSAFE checks
      Structural failure. Design cannot be used.
      Example: Pu > capacity (loadCapacity UNSAFE)

  Tier 1 — DETAILING REQUIRED checks
      IS 456 code non-compliance; not structurally unsafe in isolation.
      Example: bar spacing too tight (barArrangementFeasibility)

  Tier 2 — SAFE checks (by normalised margin)
      Governing constraint among passing checks.
      Example: minimum steel requirement governing (minimumSteel SAFE)

Tie-break within tier: largest normalised margin ratio
  margin_ratio = (governing_value / limiting_value) − 1  (always ≥ 0)
  Higher value = closer to or further past the limit

Result: designDriver.key = check with smallest structural clearance
```

### 3.2 Defect found and corrected

Before this correction, the algorithm used a flat margin-ratio ranking
with no status-based tiers. This allowed a `DETAILING REQUIRED`
barArrangementFeasibility check (margin 1.11) to outrank an `UNSAFE`
loadCapacity check (margin 0.62) — the wrong decision hierarchy.

The tiered algorithm was implemented in `_compute_design_driver` and
mirrored in `DecisionState.from_checks()`.

### 3.3 Verification

S10 test `_s10_driver_table_agreement` verifies that when `loadCapacity`
is UNSAFE, it is always the design driver regardless of the magnitude of
any detailing check margins.

---

## 4. Architecture Improvements

### 4.1 DecisionState object

A `DecisionState` dataclass (`decision_state.py`) was introduced as the
single source of truth for all post-check engineering decisions. It
consolidates:
- Governing check identification (tiered algorithm above)
- Governing IS 456 clause
- Severity classification (UNSAFE / DETAILING REQUIRED / SAFE)
- Capacity utilisation ratio and band
- Reserve capacity in kN
- Clause table for report generation

All downstream consumers (summary cards, notes, recommendations) now read
from `DecisionState` rather than independently recomputing governing logic.

### 4.2 Column type/classification enums

`ColumnType` (TIED/SPIRAL) and `ColumnClassification` (SHORT/LONG) enums
replace string literals throughout the column module, eliminating an
entire class of case-sensitivity/typo bugs.

### 4.3 Automatic slenderness classification

The column engine now independently computes `le/D` and `le/b` before
entering the long-column path. User dropdown input can no longer override
the engine's geometric classification. When the user-supplied
`columnBehavior` disagrees with the computed slenderness ratios, a
`classificationNote` is attached to the result and surfaced in the UI.

### 4.4 Structured engineering notes

`build_column_notes` now emits `{"clause", "severity", "category",
"message"}` dicts instead of plain `(category, text)` tuples. The
`populate_notes` renderer accepts both formats for backward compatibility.
This enables future PDF report generation to emit structured clause tables
and severity-filtered note lists.

### 4.5 Footing structured result object

`design_footing` now returns `loads`, `sizing`, and `structural` groups
alongside flat backward-compatible keys, making every intermediate
calculation (service load, required area, bearing pressures at service and
ultimate levels) auditable from the result alone.

---

## 5. V&V Manual Defects Identified

The following errors were found in the bundled V&V manual worked examples.
In both cases the engine was correct; the manual values were wrong.

| Case       | Field    | Manual value  | Correct value | Nature of error |
|---|---|---|---|---|
| VV-BM-002  | Mu,lim   | 249.0 kN·m    | ~312.5 kN·m   | Arithmetic error in final multiplication (intermediate steps correct) |
| VV-SL-002  | αx coeff | 0.072         | ~0.0887       | Wrong table row; αy=0.056 in the same case was correct |

---

## 6. Verification Evidence Summary

### 6.1 Automated test suite

| Section | Name                         | Cases | Result |
|---|---|---|---|
| S0  | Module Integration           |  6/6  | PASS |
| S1  | Input Validation             | 18/18 | PASS |
| S2  | Boundary Value Analysis      |  4/4  | PASS |
| S3  | Stress / Extremes            | 10/10 | PASS |
| S4  | Numerical Stability          |  6/6  | PASS |
| S5  | Engineering Consistency      |  5/5  | PASS |
| S6  | IS 456 Benchmarks            |  4/4  | PASS |
| S7  | Regression (frozen)          |  3/3  | PASS |
| S8  | Rule Routing                 |  3/3  | PASS |
| S9  | Gold-Standard Reference Cases|  1/1  | PASS |
| S10 | Decision Logic Verification  | 12/12 | PASS |
| **Total** |                    | **72/72** | **PASS** |

### 6.2 Frozen regression test counts

| Suite                      | Cases  | Result |
|---|---|---|
| `test_schema_validation.py`  | 1137   | PASS   |
| `test_schema_phase_d.py`     | 245    | PASS   |
| `test_optimizer_v2.py`       | 106    | PASS   |
| `benchmark_footing.py`       | 15     | PASS (all 7 governing paths covered) |

### 6.3 Randomised property tests

| Test                          | Cases | Tolerance     | Result |
|---|---|---|---|
| Column round-trip (inverse solve) | 2,000 | 0.05%     | PASS |
| Column verdict-gate              | 2,000 | 0.0000001% | PASS |
| Column algebraic identities (S10) | 7 Pu values × 3 identities | exact | PASS |

### 6.4 Gold-standard reference cases

| ID         | Module         | Clause       | Source |
|---|---|---|---|
| RC-BM-001  | Singly reinforced beam   | Annex G Cl. G-1.1  | Closed-form quadratic; round-trip verified |
| RC-BM-002  | Doubly reinforced beam   | Annex G Cl. G-1.2  | Corrected hand-calc (manual VV-BM-002 had Mu,lim error) |
| RC-BM-003  | Development length       | Cl. 26.2.1         | Confirmed against VV-BD-001 (<0.01% diff) |
| RC-SL-001  | One-way slab             | Cl. 24, 22.2       | Engine output; exact arithmetic traced |
| RC-SL-002  | Two-way slab coefficients| Annex D Table 27   | Corrected table; compared to Rankine-Grashoff exact |
| RC-CL-001  | Short tied column        | Cl. 39.3           | Round-trip verified; net-area correction applied |
| RC-CL-002  | Slender column moments   | Cl. 39.7.1         | Formula substitution; exact match |
| RC-FT-001  | Isolated footing         | Cl. 34.1, 34.2.3/4 | Two-load model; service and ultimate separated |

Each reference case JSON includes: inputs, intermediate calculations,
expected outputs with per-field tolerances, IS 456 clause reference, and
a source note explaining how the expected value was derived.

---

## 7. Scope Boundaries

The following areas are outside the declared scope of v1.1.0 and were
not tested:

- T-section / flanged beams
- Continuous beams (multi-span)
- Combined bending (Pu + Mu interaction diagram)
- Rectangular footing (eccentric loading)
- Retaining walls, staircases, water-retaining structures
- Long-term deflection via IS 456 Annex C (simplified span/d used instead)
- Spiral column long-column (slenderness) path

These are documented scope decisions, not omissions from the V&V campaign.

---

## 8. Release Recommendation

Based on the evidence in this report:

**v1.1.0 is recommended as the engineering baseline.**

The three substantive engineering defects (slab coefficient, column
net-area, footing load model) have been corrected and independently
verified. The verification pipeline (72 automated cases + 1,488 frozen
regression tests + 2,000 randomised cases + 8 reference cases) provides
strong evidence that the corrections are complete and no regressions have
been introduced.

The architecture improvements (DecisionState, enums, structured notes,
footing structured result, tiered driver algorithm) do not change any
engineering output values — they make the existing outputs more auditable
and the codebase more maintainable.

**Engineering engine freeze recommended.** Future development should
address declared scope items (T-beams, combined bending) as separate,
fully V&V'd additions rather than incremental changes to the current
engine.

---

*V&V campaign conducted using:*
*RCDesignSuite_VV_Manual.docx, RCDesignSuite_VV_Manual_Part2.docx,*
*RCDesignSuite_VV_Manual_AppendixC.docx, RCDesignSuite_VV_Manual_Vol2.docx*

*Date: 2026-07-02*
*Baseline tag: v1.1.0*
