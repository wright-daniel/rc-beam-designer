# RCDesignSuite — Release Notes

---

## Unreleased: 3D view and settings in sight

- The 3D view now shows on the Design step too: beside the plan on a wide screen, under it on a phone. It is still only made when it comes into sight.
- "Use and materials", "Walls" and "Ground and weather" are open from the start for Student and Engineer. Home has a button "Show every setting".
- Phones get "See it in 3D" and "Settings" above the plan.

---

## Unreleased: columns that shorten under the weight

- Columns get a little shorter under the building's weight, an inner one more than its neighbours, and that moves bending and load between them. `frame.py` now works that out floor by floor, as a building goes up, and every beam, column and footing is designed for the worse of with and without it.
- Checked beside OpenSees, which built the same 5 buildings one floor after the other (`tools/compare_opensees.py`). Typical bending agrees within 2%; single places differ by -10% to +13%.
- Shown in the whole-building checks and in the list of assumptions. Concrete and steel change by less than 1% on the buildings tried.
- Left out: the small lean of an uneven building under its own weight, and plinth beams.
- A beam whose bars only lack length to grip is tried with thinner bars before it is made bigger.

## Unreleased: Building page for home owners, students and engineers

- One picture and one panel in four steps (Design, Explore, Improve, Review) instead of one long page. Everything that was there is still there; the deeper parts open when they are wanted.
- Three views of the same design: Home, Student and Engineer (`web/src/dashboard.ts`). They change what is shown first and how it is said, never a result. Buildings saved as Guided open in Home, Professional in Engineer.
- A 2-page summary in plain words (`web/src/summaryPdf.ts`), next to the full report and the drawings.
- The 3D view is made when it is first opened, so the page starts lighter.

## Unreleased: Phase 1 step 19 (frame analysis and building report)

- `frame.py`: the forces of the whole building. Gravity floor by floor with substitute frames and the worst live-load pattern (IS 456 Cl. 22.4). Earthquake by the static method on the frames of both directions, tied by stiff floors, with design eccentricity, cracked sections and 30% from the other direction (IS 1893). Pure Python, checked against textbook frames, equilibrium and symmetry.
- Beams, columns and footings of the Building page are designed from these forces instead of coefficients and the portal estimate. Columns are designed at up to three storeys and take the most demanding result.
- Storey movement is checked against 0.004 of the height (IS 1893 Cl. 7.11.1); columns grow when it is passed. Twisting and the stability index are reported.
- The full-design pages can take moments from a frame analysis.
- One PDF report for the whole building: what is still to do, plans, frame analysis, every part with its bars, failures, and the assumptions.
- Fixed: the deflection factor (IS 456 Fig. 4) turned negative at very low steel stress, so some lightly loaded beams and slabs were wrongly called unsafe.
- Not covered: tie beams, stairs, lifts, water tanks, wind, response spectrum. Known: buildings of about 7 storeys in zone V on weak soil can have footings with no passing size; they show in red.

## Unreleased: Phase 1 step 18 (wall drawing and keyboard shortcuts)

- `sketch.py` reads rough drawings. Outline corners closer than 1 m share a column line instead of being refused; loose ends and door gaps up to about 1.5 m are closed; bays are filled when at least half of them is inside. What was closed or straightened is marked in amber. What cannot be read is marked in red, and the drawing is kept.
- One drawing for every floor, or a drawing of its own for any floor. All floors share the same column lines, so columns stand on each other down to the footings.
- The structure is shown over the drawing first, with a choice of column spacing, and is only used when accepted.
- Drawing tools: select, move (joined walls stretch), typed lengths, box selection, zoom and pan, snapping to 1 m, 0.5 m or 0.1 m and to walls already drawn.
- Keys on every page: undo, redo, save. On the building: Delete for the chosen column, beam, balcony or room, tools, floors. The list is under "?".

## Unreleased: Phase 1 step 17 (the building designs itself)

- `building_design.py`: every slab, balcony, beam, column and footing is designed in full with the code of the design pages, and again after each change. Automatic sizes that fail grow until they pass; sizes chosen by the user are only judged. Columns are checked against the strength of the beams that meet them (IS 13920 Cl. 7.2.1).
- Beams are designed as continuous. Lines without three similar spans get a raised load, so IS 456 Tables 12 and 13 cover their moments (tested against the three-moment equation).
- One colour per result on the plan, in 3D and in lists: software's size, your size, needs a closer look, does not pass, being checked. Each limit that is broken is named.
- Cheaper safe sizes (`economy` in suggestions.py) for beams, slabs, columns and footings, on the design pages and in the building. Each option is a full design.
- Ground: kind of soil, water, settlement, salts, slope, report name and notes. Without a safe bearing capacity a careful value is assumed and marked as assumed.
- Heights per floor, wall thicknesses, inner walls as a spread weight that no longer places beams (older saved buildings keep theirs), typed splits in either direction, typed balcony depths up to a limit for each place.
- Columns and beams can be taken out after a preview of what that does, within limits, and put back.
- Guided or Professional: materials, a table of every part, and copying one size to similar parts.
- 3D: show any set of floors, colour by result or load.
- Not covered: frame analysis of the whole building, stairs, lifts, water tanks, wind.

## Unreleased: Phase 1 step 16

- Building page: every edit can be kept to the open floor. Rooms over open ground become a porch (columns only); the old way, through all floors, is a choice beside each tool.
- Balconies (`balconies`): cantilever slabs hung from an outer beam, no columns, up to 2 m.
- Split one room (`splits`): a wall and a secondary beam that rests on the beams at its ends. Its end reactions go to those beams as point loads. Splitting with a whole line of columns is still there.
- Footing depth (`footDepth`): the soil and the buried column count in the footing size.
- Steps: a list of every change; tap one to go back to it or forward again.
- Draw the walls (`sketch.py`, `web/src/Sketch.tsx`): columns, beams, slabs and footings are placed from drawn walls, with the reasons.
- Suggestions (`building.ideas`): cheaper or safer layouts with the reason and one tap to apply.

## Unreleased: Phase 1 step 15 (floor-by-floor plans)

- Every floor has its own rooms. Rooms can be added inside or outside the plan,
  removed, split and joined, so L, T, U and stepped shapes work. A room always
  stands on rooms below it. "L shaped" also works in the description box.
- Sizes are typed on the plan itself. Floors are added and picked above it, and
  tapping a floor in 3D opens its plan. Undo steps back through changes.
- Beams and columns are sized from their load and an estimated earthquake, and
  can be set by hand; one that is too small for its load turns red.
- Roofs over lower floors, parapets and the outer walls at a step are counted.

## Unreleased: Phase 1 step 14 (Building page)

- New Building page: describe a building in a sentence, or drag the column lines
  and tap rooms on the plan. The loads of every slab, beam, column and footing
  are worked out again on every change (`building.py`), and shown in 3D (three.js).
- Any part opens in its own design page with sizes and loads filled in.
- The description is read by fixed rules in the engine. No AI service is called.
- First estimates only: regular grid, same plan on every floor, each beam gives
  half its load to each column. No frame analysis, stairs, tanks, lifts or wind.
- Live loads from IS 875 (Part 2):1987 Table 1, city zones from IS 1893
  (Part 1):2016 Annex E; both to be confirmed against the printed codes.

## Unreleased: Phase 1 step 13 (connected loads, saved designs, two-way earthquakes)

- **Loads follow the building** (`load_path.py`): a finished slab fills in the beam
  that carries it (IS 456 Cl. 24.5), a beam its column, a column its footing. Loads
  of a second slab or beam can be added to what is there. Column moments from beams
  are fixed-end moments, on the safe side of a frame analysis.
- **Saved designs**: each design is kept by name in the browser, survives a reload,
  and all of them can be saved to a file and opened elsewhere.
- **Earthquakes from both sides**: columns and footings take the full force one way
  with 30% of the other (IS 1893 Cl. 6.3.2.2), or one way at a time if chosen. The
  clause number and wording still need a check against the printed code.

---

## Unreleased: Phase 1 step 12 (columns, footings, layout suggestions)

- **Columns** (`column_section.py`, `column_design_rc.py`): rectangular and round,
  axial load with bending both ways (Cl. 39.6) from a strain-compatibility curve,
  minimum eccentricity, slender columns (Cl. 39.7), ties and shear, and IS 13920
  detailing: confining ties, size limits, strong column. Earthquake forces are given
  or estimated (IS 1893:2016 static method and portal method). The bars are chosen.
- **Footings** (`footing_pad.py`): one pad under one column, Cl. 34. Size, thickness
  and bars are chosen from soil pressure, bending, one-way shear, punching with
  moment, and load transfer.
- **Suggestions when no size works**: a cantilever slab now gets beams underneath or
  the longest projection that passes; panels and beams get an extra support, a
  shorter span or a smaller load. Each is designed again in full.
- Checked against the NPTEL (IIT Kharagpur) column and footing examples, an
  IITK-GSDMA IS 13920 example and a slender column example.

Choices on the safe side: the larger column end moment acts over the full height;
the soil limit is not raised for earthquakes and no footing edge may lift. Not
covered: biaxial earthquake (30% rule), beam-column joints, combined and boundary
footings, rafts, piles, settlement, sliding. The IS 13920 clauses were read from
secondary sources, and the 0.40 fck limit on column stress still needs a check
against the printed code.

---

## Unreleased: Phase 1 step 11 (load diagram, earthquake moments, suggestions)

- **Load diagram** on the beam and slab forms, redrawn as the numbers change.
- **Earthquake moments** (`earthquake.py`) for continuous IS 13920 beams: given
  from a frame analysis, or estimated for a regular building by the equivalent
  static method of IS 1893 (Part 1):2016 and the portal method. Combined as
  1.2 (DL + LL ± EL), 1.5 (DL ± EL) and 0.9 DL ± 1.5 EL. Crack width still uses
  gravity loads only. The 2025 edition of IS 1893 was withdrawn in March 2026.
- **How to make it safe** (`suggestions.py`): up to three changes that make a
  failing beam or slab pass, each designed again in full, ranked by a rough
  cost, with the reason for each. Rates are for ranking only.
- **Input ranges** (`input_limits.json`), shared by the page and the engine.
  Minus signs cannot be typed.
- The anchorage check now shows the rule that failed (Ld/3 into the support).

The estimate leaves out twisting of the building in plan and soft storeys. It
is for a first design, to be confirmed by a frame analysis.

---

## Unreleased: Phase 1 step 10 (point loads, crack width, slabs)

- **Point loads on beams** (`beam_analysis.py`): statics for simple spans and
  cantilevers. Tables 12 and 13 do not cover point loads, so continuous beams
  are analysed as five equal spans with the live load placed for the worst
  effect (Cl. 22.4.1). Top bars at supports run as far as the hogging needs.
- **Crack width** (`crack_width.py`, Annex F) for beams and slabs. The general
  0.3 mm limit decides the verdict; the tighter values Cl. 35.3.2 suggests for
  damp or severe surroundings give a warning, because Cl. 43.1 accepts the
  bar-gap rules as crack control in ordinary members.
- **Slab page** with a new engine (`slab_panel.py`): one-way, two-way
  (Tables 26 and 27) and cantilever slabs, with corner mesh, edge steel,
  shear, deflection, anchorage, schedule, section drawing and Learn mode. The
  older `slab_design.py` is used only by the desktop app. It has known gaps:
  its two-way span/depth limit ignores the steel grade, and its continuous
  slabs have no separate support moment.
- Anchorage advice now gives the real shortfall in support width.

To confirm against a printed IS 456: Table 26, case 6 (two long edges
discontinuous). The other cases were matched to published values.

---

## Unreleased: Phase 1 step 9 (torsion)

- **Torsion, IS 456 Cl. 41** (`torsion.py`): equivalent shear and moments,
  bars on the opposite face, closed-stirrup strength and spacing limits
  (Cl. 41.4.3, 26.5.1.7), side-face bars from 450 mm depth. Enter Tu with
  Mu and Vu, or an even twisting moment per metre with the loads.
- From loads, the span is designed for the largest twist everywhere, on both
  faces, because the bending is small where the twist is largest.
- **Continuous beams:** mid-span bottom bars are never less than the
  compression steel the support section relies on.
- Checked against a published worked example (IIT Kharagpur, lesson 16) in
  `tests/beam/test_torsion.py`.

---

## Unreleased: Phase 1 step 8 (compliance audit and Learn mode)

Corrections:

- **Seismic beams: stirrups now carry all the shear** (IS 13920:2016
  Cl. 6.3.4). The concrete's share used to be counted, which gave hoops too
  far apart.
- **Spans over 10 m:** the span/depth limit is multiplied by 10/span
  (Cl. 23.2.1(b)). Cantilevers over 10 m ask for a calculated deflection.
- **Depth of the bars actually chosen** is used for shear and deflection.
- **One stirrup spacing along a continuous beam:** mid-span is no wider than
  the support section needs.

New checks: cover and concrete grade for the exposure (Tables 5 and 16),
largest gap between tension bars (Table 15, also used when choosing bars),
links that hold compression bars (Cl. 26.5.3.2(c)), side-face bars over
750 mm deep (Cl. 26.5.1.3, also in the schedule and drawing), sideways
stability (Cl. 23.3), and anchorage at the point of zero moment
(Cl. 26.2.3.3(c)). Seismic designs from gravity loads say that earthquake
moments are not included, and the notes list what the design does not cover.

Verification: bending strength is checked against a separate
strain-compatibility calculation (`tests/beam/test_independent_capacity.py`).

**Learn mode:** walks through the design of the beam entered, with the
reason, formula, numbers and clause for each step, and can hide the answers
so students work them out (`reports/beam_learn.py`, `web/src/Learn.tsx`).

---

## Unreleased: Phase 1 step 7 (runs in the browser)

- **In-browser build.** `npm run build:browser` (in `web/`) builds the page
  so it runs the Python engine itself with Pyodide, with no server. The
  runtime loads from jsDelivr (pinned to Pyodide 314.0.8); the engine's .py
  files are served beside the page (`browser/build_engine.py` copies them).
  The PDF report and Excel BBS are made in the page with jsPDF 3.0.4,
  jsPDF-AutoTable 5.0.9 and SheetJS 0.18.5, from the same checks, steps,
  drawing and schedule the server uses. Inside Claude, files are saved
  through Claude's download prompt, and the form survives a page reload.
- **One service layer.** `service/beam_service.py` holds the design and
  export calls; the FastAPI app and the browser bridge (`service/browser.py`)
  both use it.

---

## Unreleased: Phase 1 step 6 (trustworthy results)

- **Anchorage at supports now follows IS 456 Cl. 26.2.3.3.** At a simple
  support: bars enter the support at least Ld/3, and Ld <= 1.3 M1/V + L0.
  Interior spans: bottom bars run through. Cantilevers: full Ld beyond the
  face. Compression bars are only checked where they are stressed at the
  support (cantilevers). Support top bars: 0.3 x clear span >= Ld. The old
  check demanded the full Ld inside the support and flagged nearly every
  beam "Detailing required" (510 of 576 sweep cases; now 0).
- **Economic bar choice.** Single-layer bars are ranked by steel provided
  over steel required plus a small charge per bar, avoiding main bars under
  12 mm. Example: 1052 mm2 in a 300 mm beam now gets 4-20 (19% over)
  instead of 2-32 (53% over).
- **Redesign at the real bar depth.** When the bars need two or three
  layers, or the top bars sit lower than assumed, the design is repeated at
  the actual d and d' (up to four times, keeping the best). All 270
  rectangular and 512 flanged sweep cases now pass flexure.

## Unreleased: Phase 1 step 5 (design from loads)

- **Design from loads** (`beam_loads.py`, input `loads: {dead, live, selfWeight, spanPosition}`):
  self-weight added (25 kN/m3, web below the slab for T/L beams), factored
  1.5 (DL + LL). Simply supported wL^2/8 and wL/2; cantilever wL^2/2 and wL;
  continuous by IS 456 Cl. 22.5 Tables 12 and 13 for end or interior spans.
- Continuous beams are designed at mid-span (sagging, T/L action) and at the
  support (hogging, rectangle of the web width); the overall verdict is the
  worse of the two.
- **IS 13920 with loads:** joint-face steel rules (bottom >= 1/2 top at the
  face, any section >= 1/4) now checked and met by raising bars; capacity-
  design shear 1.2(DL+LL)Lc/2 + 1.4(Ms+Mh)/Lc computed from the bars
  provided, and stirrups/hoops designed for it.
- BBS adds top bars over continuous supports (0.3 x clear span each side);
  cantilevers schedule and draw the main bars at the top.
- **Fix:** minimum tension steel (Cl. 26.5.1.1) is now always provided and
  checked against the bars, not the required area. Small moments (common
  in T-beams) were previously flagged UNSAFE.
- API: `mu` is optional when `loads` is given. Web page: "Design from loads"
  is the default, with a support-section card.

## Unreleased: Phase 1 step 4 (flanged T and L beams)

- **T and L beams** (`flanged_beam.py`, inputs `sectionType: "T" | "L"`, `Df`,
  optional `bf`): effective flange width per IS 456 Cl. 23.1.2 (l0 = span,
  or 0.7 x span for continuous beams), capped by the width actually
  available when given. Flexure per Annex G-2.2 with the neutral axis in the
  flange or the web (yf rule for Df/d > 0.2), singly or doubly reinforced;
  provided-steel capacity re-checked the same way. Shear, minimum steel, bar
  spacing and IS 13920 limits use the web width. Deflection uses pt on bf x d
  and the Cl. 23.2.1(e) flanged reduction factor.
- Cantilevers (hogging, slab in tension) are designed as rectangles of the
  web width, with a note saying so.
- Report adds a flange section and G-2.2 working; the drawing shows the
  flange; the web page adds a shape choice, slab thickness and flange width.
- Known limit: as for rectangular beams, a few very heavily loaded
  multi-layer cases (e.g. 450 mm deep at 500 kN.m) still end UNSAFE on the
  capacity check rather than being redesigned automatically.

## Unreleased: Phase 1 step 3 (IS 13920 ductile detailing)

- **IS 13920:2016 beam detailing** (`ductile_beam.py`, input `ductile: true`):
  b >= 200 mm, b/D >= 0.3, D <= clear span/4; at least two 12 mm bars and
  0.24 sqrt(fck)/fy b d on each face, at most 2.5%; hoops >= 8 mm with
  135 deg hooks; end zones of 2d with spacing <= min(d/4, 6 x smallest bar,
  100 mm), first hoop at 50 mm, d/2 elsewhere. Joint-face steel ratios and
  capacity-design shear are reported as NOT EVALUATED (they need both end
  sections and gravity loads), never silently passed.
- BBS counts end-zone and mid-span hoops separately; report adds an
  IS 13920 section; web page adds an "earthquake-resisting frame" option.
- **Engine fixes found by a 270-case sweep:**
  - When no bar set lands between Ast,required and the balanced limit, top
    bars are now provided as compression steel to balance the bottom bars
    instead of leaving the section over-reinforced.
  - If the bars chosen are bigger than the assumed main bar (so d drops),
    the steel needed at the actual depth is rechecked and bars re-selected.
  - Moment of resistance uses IS 456 Annex G-1.1(b), consistent with the
    Ast design formula (the stress-block form disagreed by ~0.1%).
  - Remaining sweep failures (9 of 270) are heavily over-loaded doubly
    reinforced sections (Mu > 2 x Mu,lim) needing multi-layer bars; they are
    reported UNSAFE with the shortfall.

---

## Unreleased: Phase 1 step 2 (report and BBS)

- **PDF calculation report** (`reports/beam_pdf.py`, `POST /api/beam/report.pdf`):
  title block, design data, cross-section, every calculation step with its
  formula, substituted numbers and IS 456 clause, checks summary, bar
  bending schedule, recommendations and sign-off boxes.
- **Calculation steps** (`reports/beam_calc_steps.py`): structured
  step-by-step working, also returned by `/api/beam/design` for the future
  Learn mode. Tests check every displayed value against the engine.
- **Bar bending schedule** (`reports/beam_bbs.py`, `POST /api/beam/bbs.xlsx`):
  cutting lengths, counts and weights with stated assumptions; the Excel
  sheet uses live formulas for lengths, weights and totals.
- **Doubly reinforced bar selection**: compression steel is increased where
  needed to balance the tension bars actually provided, and tension bars
  prefer an under-reinforced alternative, so designs no longer come out
  over-reinforced (xu > xu,max) just because of bar rounding.
- Web page: project/beam mark/prepared-by fields, PDF and Excel download
  buttons, on-screen BBS table.

---

## Version 1.2.0-dev (Phase 0 beam fixes)

*Beam correctness release. All changes are on the safe side or replace
placeholder checks with real ones.*

1. **Stirrup strength capped at 415 N/mm² (Cl. 40.4).** Shear design used the
   main-bar fy, so Fe500 stirrup spacing was about 20% too wide. Design now
   uses `fyv = min(stirrupFy or fy, 415)`; new optional input `stirrupFy`.
2. **Effective depth includes the stirrup (Cl. 26.4.1).** Nominal cover is
   to the outermost steel, so `d = D − cover − stirrup − bar/2`. Previously
   d was overstated by the stirrup diameter. Reference cases RC-BM-001/002
   updated with independently hand-computed values.
3. **Neutral-axis check is real.** It used to compare xu,max with itself.
   It now computes xu from the steel actually provided and flags
   over-reinforced sections (xu > xu,max, Cl. 38.1).
4. **Moment of resistance re-verified with provided bars.** New
   `momentCapacity` check computes Mu,R at the actual effective depth (bar
   size actually chosen, multi-layer centroid when stacked). This resolves
   the old multi-layer "review manually" flag and catches the case where
   the chosen bar diameter differs from the assumed one.
5. **Bar selection avoids over-reinforcement.** For singly reinforced beams,
   if the fewest-bar option would make the section over-reinforced, the
   first optimizer alternative that stays under-reinforced is chosen.

Tests: `tests/beam/test_phase0_fixes.py` (12 tests, hand-calc based).
`pytest.ini` limits pytest to `tests/`; a GitHub Actions workflow runs the
unit tests, reference cases and stress suite.

---

## Version 1.1.0

*Engineering correctness release. Three substantive IS 456 defects corrected,
architecture strengthened for traceability, verification pipeline expanded.*

---

### Engineering Corrections

#### 1. Two-way slab long-span moment coefficient table (Critical)

**File:** `database.py` — `_SLAB_COEFF_TABLES["simply_supported"]["ayPos"]`

**Defect:** The `ayPos` (long-span positive moment coefficient) row for
simply-supported four-edge panels was populated with values from the
restrained-panel decline pattern instead of the correct Rankine-Grashoff
closed form for corners-free-to-lift panels
(`αy = (1/8)·r²/(1+r⁴)`, IS 456 Annex D).

**Impact:** Long-span (y-direction) reinforcement was silently under-designed
for every simply-supported two-way slab. Error grew monotonically with panel
aspect ratio: 14% at ly/lx = 1.1, reaching 52% at ly/lx = 2.0.
The x-direction coefficients were correct throughout.

**Fix:** `ayPos` row replaced with the Rankine-Grashoff formula evaluated at
each table λ-point. Agreement with the exact closed form is now within 0.1–1.4%
across the full λ = 1.0–2.0 range, consistent with the existing `axPos` row.

**Clause:** IS 456:2000 Annex D, Table 27.

---

#### 2. Column axial capacity — gross vs. net concrete area (High)

**File:** `column_design.py` — `_design_column`, `_design_spiral_column`,
`_run_column_checks` (load capacity verdict gate)

**Defect:** Three separate locations computed the IS 456 Cl. 39.3 capacity
formula using gross section area `Ag` instead of net concrete area
`Ac = Ag − Ast`, contrary to the literal clause definition.

- **Inverse-solve** (`_design_column`, `_design_spiral_column`): denominator
  was `0.67·fy / 1000`, which omits the concrete contribution to the steel
  area. Correct denominator per algebraic rearrangement of
  `Pu = 0.4·fck·Ag + (0.67·fy − 0.4·fck)·Ast` is
  `(0.67·fy − 0.4·fck) / 1000`. Result: steel area was systematically
  under-designed by 0.7% at p = 0.8% growing to 2.3% at p = 6.0% (always
  in the unsafe direction).

- **Capacity check gate** (`loadCapacity`): concrete contribution used
  `0.4·fck·Ag`, double-counting the area occupied by steel. Result: reported
  capacity was consistently overstated — the SAFE/UNSAFE verdict gate could
  pass a section that genuinely exceeded its true net capacity.

**Fix:** All three locations corrected to use net concrete area. The inverse
solve remains fully analytical (no iteration required; the rearranged formula
is linear in `Ast`). Round-trip consistency verified: solving for `Ast` given
`Pu`, then computing `Pu` from that `Ast` via the corrected formula, reproduces
the original `Pu` to within floating-point precision across 2,000 randomized
cases spanning fck 20–40, fy 415/500, sections 230–600 mm, p 0.8–6.0%.

**Clause:** IS 456:2000 Cl. 39.3.

---

#### 3. Footing plan-area sizing — factored vs. service load (High)

**File:** `footing_design.py`, `validation.py`, `main.py`

**Defect — precisely characterised:**

The formula `required_area_mm2 = (load × 1000) / sbc` was and remains
dimensionally correct throughout (`load` in kN × 1000 → N, divided by
`sbc` in N/mm², gives mm²). **No unit conversion error was present.**

The actual defect was that the wrong *quantity* was supplied as `load`:
the code used the factored ultimate load `Pu` (e.g. 1500 kN) where the
unfactored service load `P_service` (e.g. 1100 kN) was required.
IS 456 Cl. 34.1 is unambiguous: footing plan area is sized from the
service load; the safe bearing capacity (SBC) is itself a service-level
allowable. Using `Pu` in place of `P_service` overestimates the required
plan area by the load factor, approximately 30–31% in area for a
load factor of 1.5, or roughly 15% in each linear dimension.

**Traced arithmetic (example: P_column = 1000 kN, SW 10%, SBC = 0.15 N/mm²):**

```
service_load = 1000 × 1.10 = 1100 kN

Correct:   A = (1100 × 1000) / 0.15 = 7,333,333 mm²  →  2800 mm × 2800 mm
Old code:  A = (1500 × 1000) / 0.15 = 10,000,000 mm² →  3200 mm × 3200 mm  (+30.6% area)
```

The 85 mm absurdity that would result from omitting the `× 1000` never
existed in the codebase and is not part of this correction.

**Fix:** The API was redesigned to accept separate service and ultimate loads
explicitly (Stage 1/2 interface):

```python
design_footing(
    serviceLoad=1000,      # kN  — column service load (for sizing, IS 456 Cl. 34.1)
    ultimateLoad=1500,     # kN  — factored load (for flexure, shear, punching)
    selfWeightPct=10,      # %   — footing + soil self-weight allowance (Mode A)
    serviceIncludes=False, # bool — if True, serviceLoad already includes self-weight (Mode B)
    sbc=0.15, fck=25, ...
)
```

Bearing pressure check (Check 1) now compares the *service* bearing pressure
against SBC. Flexure, one-way shear, and punching shear checks continue to
use the *ultimate* bearing pressure. Both values are now explicit in the
structured result object.

**Backward compatibility:** The legacy single-field `pu` input is retained.
When used, service load is estimated as `Pu / 1.5` and an amber advisory is
attached to the result. Existing call sites continue to work without
modification.

**Result object:** Structured `loads` / `sizing` / `structural` groups added
alongside flat keys, enabling GUI, report, and V&V tooling to inspect
intermediate calculation states rather than only final outputs.

**Clause:** IS 456:2000 Cl. 34.1 (sizing), Cl. 34.2.3 (flexure),
Cl. 34.2.4 (shear).

---

### Numerical Robustness

#### 4. Floating-point boundary fragility in column capacity verdict

**File:** `column_design.py` — `loadCapacity` check

**Defect:** The SAFE/UNSAFE verdict used a strict `>=` floating-point
comparison. When demand and capacity were mathematically equal but differed by
rounding noise (~10⁻¹³), the section was incorrectly reported as UNSAFE.
Observed in approximately 1.2% of cases where `Pu` was set to exactly the
section's theoretical capacity.

**Fix:** Comparison changed to `total_capacity >= Pu * (1 − 10⁻⁹)`, a
tolerance of 0.0000001% — structurally indistinguishable from exact equality
but robust to floating-point rounding noise. Found by randomized property
testing; not detectable by deterministic benchmark cases alone.

---

### Verification Pipeline

#### 5. Gold-standard reference case library added

**Files:** `reference_cases/`, `verify_reference_cases.py`

Eight IS 456-traceable reference design cases added across all five implemented
modules (Beam, Slab, Column, Footing, Slender Column). Each case records:

- Inputs
- Intermediate calculation values (d, xu_max, Mu_lim, bearing pressures, etc.)
- Expected outputs with per-field tolerances
- IS 456 clause reference
- Source note explaining how the expected value was derived

The runner (`verify_reference_cases.py`) verifies every field against the live
engine and exits non-zero on any divergence. Added as S9 in the stress suite.

Cases: RC-BM-001, RC-BM-002, RC-BM-003, RC-SL-001, RC-SL-002, RC-CL-001,
RC-CL-002, RC-FT-001.

#### 6. Footing benchmark suite re-mined

**File:** `benchmark_footing.py`

All 14 fixture inputs migrated from the legacy `pu` API to the new two-load
API (`serviceLoad + ultimateLoad + serviceIncludes=True`). `mine_governing_cases`
updated to use the same API. All representative cases re-mined against the
corrected engine. Governing path coverage verified: all 7 paths (bearingPressure,
oneWayShear, punchingShear, flexure, minimumSteel, developmentLength,
barSpacing) confirmed with at least one SAFE and one UNSAFE or DETAILING
REQUIRED case each.

---

### Documentation Corrections (V&V Manual)

The following errors were identified in the bundled V&V manual worked examples
during the verification campaign. The engine behaviour was correct in both
cases; the manual values were wrong.

| Case       | Field    | Manual value | Correct value | Error    |
|------------|----------|-------------|---------------|----------|
| VV-BM-002  | Mu,lim   | 249.0 kN·m  | ~312.5 kN·m   | Arithmetic error in final multiplication |
| VV-SL-002  | αx coeff | 0.072       | ~0.0887       | Incorrect table row; αy=0.056 in the same case was correct |

---

### Verification Summary

| Suite | Result |
|---|---|
| S0 Module Integration | 6/6 |
| S1 Input Validation | 18/18 |
| S2 Boundary Value Analysis | 4/4 |
| S3 Stress / Extremes | 10/10 |
| S4 Numerical Stability | 6/6 |
| S5 Engineering Consistency | 5/5 |
| S6 IS 456 Benchmarks | 4/4 |
| S7 Regression (1,128 + 245 + 106 frozen tests) | 3/3 |
| S8 Rule Routing | 3/3 |
| S9 Gold-Standard Reference Cases | 1/1 |
| **Total** | **60/60** |

Randomized property testing: 2,000 column round-trip cases (fck 20–40,
fy 415/500, sections 230–600 mm, p 0.8–6.0%). 2,000 verdict-gate cases.
All passed.

---

### Engineering Change Log (by impact)

| Version | Engineering Change | IS 456 Clause | Verification Evidence |
|---|---|---|---|
| 1.1.0 | Corrected simply-supported two-way slab `ayPos` coefficients — were copy-pasted from restrained-panel table, error grew to 52% at ly/lx=2.0 | Annex D, Table 27 | RC-SL-002; stress suite S6; manual VV-SL-002 (manual αx also corrected in notes) |
| 1.1.0 | Corrected column axial capacity to use net concrete area `Ac = Ag−Ast` per Cl. 39.3 — gross-area bias 0.7–2.3% unsafe; affected inverse-solve, spiral path, and SAFE/UNSAFE verdict gate | Cl. 39.3 | RC-CL-001; 2,000-case randomized round-trip; 2,000-case verdict-gate sweep |
| 1.1.0 | Corrected footing plan-area sizing to use unfactored service load — code used factored `Pu`, oversizing plan area ~31% | Cl. 34.1 | RC-FT-001; benchmark_footing 15/15; manual VV-FT-001 |
| 1.1.0 | Fixed floating-point boundary fragility in column capacity verdict gate — strict `>=` comparison failed ~1.2% of exact-boundary cases | Cl. 39.3 | 2,000-case randomized verdict-gate sweep |

---

### Audit Consistency Note — Footing Defect

Two different characterisations of the footing defect appeared during the
verification campaign: one described it as a **unit conversion error**
(load in kN treated as N, producing an absurdly small footing), and another
described it as **using factored load instead of service load** (~31% oversize).

The code was examined line-by-line to resolve this before freezing the baseline.
The unit conversion `load (kN) × 1000 → N, divided by sbc (N/mm²)` was correct
throughout — no absurd-footing defect existed. The sole defect was the
wrong load *quantity*: `Pu` (factored) used where `P_service` (unfactored)
was required. The traced arithmetic above documents this precisely.
The release notes reflect the defect that was actually present in the code.

---

### Files Changed

| File | Change |
|---|---|
| `database.py` | Corrected `simply_supported` `ayPos` slab coefficient table |
| `column_design.py` | Corrected Cl. 39.3 net-area formula (3 locations); float verdict fix |
| `footing_design.py` | New two-load API; structured result object; backward-compat legacy path |
| `validation.py` | New footing validation supporting `serviceLoad`/`ultimateLoad`/`selfWeightPct` |
| `main.py` | Footing tab: two load fields, self-weight %, Mode B checkbox, estimate toggle |
| `benchmark_footing.py` | Fixture migration to new API; mine function updated; all cases re-mined |
| `stress_test.py` | S7 count updated (1122→1128); S9 added |
| `verify_reference_cases.py` | New: gold-standard reference case runner |
| `reference_cases/` | New: 8 IS 456-traceable reference design JSON files |
| `regression_sweep.py` | Fixed stale 3-arg `compute_minimum_eccentricity` call; corrected additive-key comparator |

---

*V&V campaign conducted using RCDesignSuite_VV_Manual.docx,*
*RCDesignSuite_VV_Manual_Part2.docx, RCDesignSuite_VV_Manual_AppendixC.docx,*
*and RCDesignSuite_VV_Manual_Vol2.docx.*
