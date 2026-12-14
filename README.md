# RC Design Suite — Python Desktop Edition

> **Preliminary design tool.** Results follow simplified IS 456:2000
> procedures and must be checked and signed off by a qualified structural
> engineer before construction. See §7.

Licensed under the **GNU Affero General Public License v3.0** (see
`LICENSE`). Commercial licences are available from the copyright holder.

A standalone Python/Tkinter desktop port of the reinforced-concrete design
calculators from the **RC Design Suite** web app (originally a TypeScript/
React + Node.js project). This package gives you a single-window GUI with
tabs for **Slab**, **Beam**, **Column**, and **Footing** design per
**IS 456:2000**, plus a **Bar Combination Optimizer**.

No internet connection or external services are required — everything runs
locally.

---

## 0. Web app (new)

A browser version of the beam designer lives in `api/` (FastAPI) and
`web/` (React). See `web/README.md` to run it. The desktop app below still
works unchanged.

---

## 1. Running it directly (no build needed)

If you have Python 3.9+ installed on Windows:

```
python main.py
```

That's it — the GUI window will open.

---

## 2. Building the standalone `RCDesignSuite.exe`

On a **Windows** machine with Python installed:

1. Open this folder in a terminal (Command Prompt or PowerShell).
2. Double-click **`build_exe.bat`**, or run manually:
   ```
   pip install pyinstaller
   pyinstaller --onefile --windowed --name RCDesignSuite main.py
   ```
3. Your finished executable will appear at:
   ```
   dist\RCDesignSuite.exe
   ```
4. Copy that one file anywhere — it runs standalone, no Python install needed
   on the target machine.

> **Why didn't I just hand you a finished .exe?**
> Windows executables built by PyInstaller must be compiled *on Windows*
> (or with a Windows cross-build setup) — they can't be reliably produced
> from a Linux sandbox. The command above takes well under a minute to run
> on a normal Windows PC.

---

## 3. What's in this package

| File | Purpose |
|---|---|
| `main.py` | Tkinter GUI — entry point of the app |
| `constants.py` | IS 456:2000 constants (steel %, spacing limits, valid grades, etc.) |
| `database.py` | Lookup tables (xu_max ratios, τc, cover, development length, slab coefficients) — see note below |
| `validation.py` | Input validation for all 4 design modules |
| `slab_design.py` | One-way & two-way slab design |
| `beam_design.py` | Singly/doubly reinforced beam design |
| `column_design.py` | Column design (Short Tied, Spiral, Long Tied) — axial load only, see §5 |
| `footing_design.py` | Isolated square footing design |
| `bbs_generator.py` | Bar Bending Schedule generation helpers |
| `reinforcement_optimizer.py` | Optimal bar-combination search |
| `build_exe.bat` | One-click Windows build script |

---

## 4. Important note on `database.py`

The original uploaded project (`server/core/*.ts`) imported several lookup
functions — `getXuMaxRatio`, `interpolateTauC`, `getCover`, `getFireCover`,
`getDevelopmentLength`, `getSlabCoefficients` — from a `./database` module
that **was referenced in the code but was not present in the uploaded zip**
(neither its source file nor the underlying JSON data files were included).

To make this port actually runnable, `database.py` reconstructs that missing
functionality using **standard published IS 456:2000 values**:

- xu_max/d ratios — Cl. 38.1
- Design shear strength τc — Table 19
- Nominal cover by exposure — Table 16
- Fire cover — Table 16A
- Development length — Cl. 26.2.1 / Table 26.2.1.1
- Development length reduction for compression bars — Cl. 26.2.3.4 (20% reduction)
- Two-way slab moment coefficients — Annex D (simplified set)
- Compression steel stress fsc vs d'/d — SP-16 design aid
- Modification factor for compression reinforcement (beam/slab deflection) — Fig. 5 (standard digitisation, consistent with SP-16 design aids)

If your original app used different/bespoke numbers in its missing JSON
files, you can edit the tables at the top of `database.py` directly — the
function signatures already match what the rest of the code expects.

---

## 5. Column module status (Column 2.0)

**Scope note:** this module designs columns under **axial load only**
(`Pu`, applied concentrically). There is no `Mu` input, and no uniaxial
or biaxial bending/interaction design (no SP:16 interaction charts, no
Cl. 39.5/39.6 interaction equations). For columns subject to significant
moment from frame analysis — most edge and corner columns, and any
column with meaningful lateral or unbalanced-span loading — this
module's capacity check on its own is **not sufficient**; the member
needs a combined axial-and-bending design, which is outside this
module's current scope. This applies to all three column types below
(Short Tied, Spiral, and Long Tied).

| Sprint | Scope | Status |
|---|---|---|
| 1 | SAFE/DETAILING REQUIRED/UNSAFE verdict vocabulary, Minimum Bar Count + Tie Diameter checks | ✅ Complete |
| 1.5 | Three-category verdict breakdown (Capacity/Reinforcement/Detailing), Design Summary card, Engineering Notes | ✅ Complete |
| 2.2 | Bar Fit Review (real Cl. 26.3.2 geometric clear-spacing check), Capacity Composition, Reinforcement Efficiency, Design Driver narrative | ✅ Complete |
| 3.0 / 3.1 | Bar Arrangement Optimizer (alternative diameter/count candidates, constructability/efficiency/fit/diameter/market-weighted scoring) | ✅ Complete |
| 4A | Capacity Utilization bands, Reinforcement Efficiency bands, Constructability classification (replaces raw Bar Fit on the summary card) | ✅ Complete |
| 4B | Section Optimization Advisor (suggest smaller trial sections when significantly underutilized) | ⏳ Planned |
| — | Spiral column design (helical reinforcement, Cl. 39.4 enhancement) | ✅ Complete |
| — | Long Tied column (slenderness, effective length, additional moment per Cl. 39.7 — reported as geometric/advisory quantities; reinforcement sizing still follows the existing axial-compression model per the scope note above, not a combined axial+moment interaction design) | 🚧 In progress |

### Future major upgrade — Interaction Design (Pu–Mu)

Not yet started; tracked here as a distinct future phase rather than folded
into Long Tied above. This is a substantially larger change than anything
in the table above — new `Mu` input, new validation, new reinforcement
sizing model, new benchmarks — affecting Short Tied, Spiral, and Long Tied
alike, not just one column type:

- Uniaxial short columns under combined axial load + bending (Cl. 39.5/39.6
  interaction equations or SP:16 design-aid charts).
- Long columns under combined axial load + bending, using the additional
  moments already computed by the Long Tied feature above as real design
  input rather than advisory output.
- Biaxial bending extension (Cl. 39.6, load contour method).

Until this phase lands, **no column type in this module checks bending** —
see the scope note above.

**Sprint 4A** adds three classification layers on top of numbers the
module already computed — no new design calculations:

- **Capacity Utilization** — 5-band classification (`<50%` Overdesigned,
  `50–70%` Conservative, `70–85%` Efficient, `85–95%` Highly Utilized,
  `>95%` Near Limit) plus Reserve Capacity / Capacity Deficit in kN,
  shown on the Design Summary card and the Capacity Review panel.
- **Reinforcement Efficiency** — 4-band classification (`<60%` Low,
  `60–75%` Moderate, `75–90%` Good, `>90%` Excellent) on the existing
  Ast,required/Ast,provided ratio, shown on the Reinforcement Review
  panel.
- **Constructability** — replaces the raw geometric Bar Fit status on
  the Design Summary card ("Excellent Fit" for nearly every practical
  column carries little signal on its own) with a composite rating
  (Excellent/Good/Congested) that also weighs bar count and symmetry,
  reusing the same scoring functions the Bar Arrangement Optimizer
  already applies to its candidates. The underlying Cl. 26.3.2
  pass/fail geometric check is unchanged and still drives the
  `barArrangementFeasibility` verdict check; the full clear-spacing
  breakdown remains in the Bar Fit Review collapsible alongside the new
  Constructability score.

## 6. Beam module audit status

| Phase | Scope | Status |
|---|---|---|
| A | Flexure (singly/doubly reinforced) | ✅ Complete |
| B | Reinforcement detailing (bar selection, multi-layer) | ✅ Complete |
| — | Shear design (stirrups) | ✅ Complete (optional, runs if Vu supplied) |
| C | Development length (Ld), tension + compression bars | ✅ Complete (breakdown shown in GUI, skipped when detailing unresolved, compression Ld reduction per Cl. 26.2.3.4) |
| D | Deflection / serviceability (L/d, Mt, Mc) | ✅ Complete (optional, runs if span supplied; UNSAFE affects overall verdict; depth recommendation engine included) |

Span and support type are optional beam inputs — if omitted, the deflection
check is skipped entirely and the rest of the design proceeds exactly as
before (same convention as the optional shear force Vu).

---

## 7. Disclaimer

This tool implements simplified IS 456:2000 design procedures for
educational/preliminary design use. Always have final designs checked and
signed off by a licensed structural engineer before construction.

In particular, see the **Scope note** under §5 (Column module status):
the column module designs for axial load only and does not perform
combined axial-and-bending (interaction) design. This is a material
limitation, not a rounding simplification — verify separately whether
each column also needs to be checked for moment.

## Phase 9 — Professional Engineering Output

### P9.1 — Footing Design Summary Card
`build_footing_summary_card_rows(input_dict, result)` — extracted from the
inline block in `on_design` into a named function. The summary card now shows:

    Footing Size          2400 × 2400 × 450 mm
    Concrete              M25
    Steel                 Fe415
    Reinforcement         ⌀12 @ 200 mm c/c (EW)
    Bearing Utilization   92.6%  (Highly Utilized)
    Flexure Utilization   97.5%  (Near Limit)
    Shear Utilization     79.7%  (Efficient, One-Way)
    Steel Efficiency      97.5%  (Excellent)
    Verdict               SAFE
    Governing Check       Flexure

### P9.2 — Criticality Ranking Governing Check Callout
The rank-1 entry in the Criticality Ranking table now shows `← Governing`
so engineers immediately see the controlling check without scanning the table.

### P9.3 — Engineering Notes
`build_footing_notes()` already produces Optimization / Capacity /
Reinforcement / Detailing notes. Phase 9 documents the three constructability
and spacing categories that appear on passing designs.

### P9.4 — Recommendations Engine
`build_footing_recommendations()` fires actionable cards for every UNSAFE /
DETAILING REQUIRED check. All four failure modes are connected:
- Bearing Pressure → increase plan size
- Punching Shear   → increase depth
- Flexure          → increase depth or reinforcement
- Development Length → increase projection or add hook

### P9.5 — PDF Report Export
`generate_footing_pdf_report(input_dict, result, alt_data, filepath)` writes a
complete A4 engineer-facing PDF containing:
1. Input Data
2. Design Summary (P9.1 card)
3. Design Checks (all 8 IS 456 checks)
4. Criticality Ranking (P9.2)
5. Engineering Notes (P9.3)
6. Recommendations (P9.4)
7. Alternative Configurations
8. Disclaimer

The **Export PDF Report** button appears at the bottom of the Footing tab,
enabled after a successful design run. Requires `reportlab` (pure-Python,
bundles cleanly with `pyinstaller --onefile`).

    pip install reportlab
