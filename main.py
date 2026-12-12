"""
RCDesignSuite — application entry point.

Responsibilities:
  - Construct Tab widgets and wire up the notebook.
  - Connect button events to design-engine calls.
  - Display results via the ui/ presentation layer.

All presentation helpers live under ui/.
All engineering calculation modules are imported directly (column_design, etc.).
"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import datetime
import os
import csv
import math

from constants import (
    PREFERRED_COLUMN_DIMENSIONS, VALID_BAR_DIAMETERS, VALID_CONCRETE_GRADES,
    VALID_STEEL_GRADES, VALID_FIRE_RATINGS, VALID_EXPOSURES,
    VALID_SUPPORT_TYPES, VALID_BEAM_SUPPORT_TYPES,
)
from slab_design   import design_slab
from beam_design   import design_beam
from column_design import design_column
from footing_design import design_footing, generate_footing_alternatives
from bbs_generator  import generate_beam_bbs, generate_slab_bbs
from reinforcement_optimizer import optimize_reinforcement
from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.svg_renderer import render_beam_cross_section

from ui.colors         import _BAR_FIT_COLORS, _utilization_color, verdict_label_color
from ui.formatting     import _footing_design_driver_text, _pdf_try_import
from ui.summary_cards  import (build_beam_summary_rows, build_slab_summary_rows,
                                build_column_summary_rows, build_footing_summary_card_rows)
from ui.notes          import build_beam_notes, build_slab_notes, build_column_notes, build_footing_notes
from ui.recommendations import (build_recommendations, build_slab_recommendations,
                                 build_column_recommendations, build_footing_recommendations)
from ui.tables         import (build_optimization_advisor_text, build_footing_optimizer_text,
                                build_footing_size_advisor, build_footing_alternatives_text,
                                _f8_governing_check)
from ui.report         import generate_footing_pdf_report, generate_beam_pdf_report
from ui.widgets        import (labeled_entry, labeled_combo, parse_float, parse_int,
                                make_results_tree, populate_checks, _set_verdict_breakdown_text,
                                populate_kv_card, populate_kpi_row, populate_recommendations, populate_notes,
                                make_scrollable_results_panel, CollapsibleSection,
                                make_report_shell, ReportNavBar, make_optimizer_tree, populate_optimizer_tree)
from ui.drawing_panel  import BeamDrawingPanel
from ui.ai_panel       import AIExplanationPanel
from ui.design_review_panel import EngineeringReviewPanel
from ui.graphs         import GraphsPanel
from ui.graph_builders import build_beam_graphs
from ui.widgets        import make_section_header, make_verdict_card, make_hero_box
from ui import theme

APP_TITLE = "RCDesignSuite"
PAD = 4


# ---------------------------------------------------------------------
# UI Modernization Sprint -- Hybrid Redesign Stage 1: Design Summary KPI
# chips.
#
# populate_kpi_row() (ui/widgets.py) renders the SAME data
# populate_kv_card() always has -- build_slab_summary_rows(result) /
# build_beam_summary_rows(result) / etc. are untouched, still the single
# documented source of what belongs on the executive summary. This
# helper only reshapes that (label, value) list into the chip dict shape,
# pairing each row with an icon by POSITION.
#
# Icon lists are matched by position to each builder's DOCUMENTED fixed
# field order/count (e.g. build_slab_summary_rows' docstring: "exactly
# the seven fields called for in the Slab 2.0 S2 spec, deliberately no
# more"). If a builder's field order or count ever changes, its icon
# list below must change with it -- there is no name-based matching to
# fall back on.
# ---------------------------------------------------------------------
def _kpi_cards_from_kv_rows(icons, rows):
    cards = []
    for icon, row in zip(icons, rows):
        label, value = row[0], row[1]
        color = row[2] if len(row) > 2 else None
        card = {"icon": icon, "label": label.rstrip(":"), "value": value}
        if color:
            card["color"] = color
        cards.append(card)
    return cards


# Beam Results dashboard refactor: build_beam_summary_rows' row COUNT
# varies (6-12 rows depending on whether momentUtilization/
# shearUtilization ran, see its docstring) -- unlike Slab's fixed 7
# fields, so the position-based zip _kpi_cards_from_kv_rows relies on
# would silently pair the wrong icon with the wrong row whenever a row
# is added or dropped (e.g. no Vu supplied -> the 3 Shear rows are
# simply absent, shifting every icon after them out of place under
# position matching). Matched by label text instead -- robust to which
# subset of rows a given result actually returned, at the cost of this
# dict needing a new entry if build_beam_summary_rows ever adds a
# genuinely new label (not just a new instance of an existing one).
_BEAM_KPI_ICONS = {
    "Section Type": "\U0001F4D0",             # 📐 set-square
    "Bottom Reinforcement": "\U00002B07",      # ⬇ down arrow
    "Top Reinforcement": "\U00002B06",         # ⬆ up arrow
    "Shear Reinforcement": "\U0001F517",       # 🔗 link (stirrups)
    "Effective Depth": "\U0001F4CF",           # 📏 ruler
    "Effective Depth Review": "\U0001F50D",    # 🔍 magnifier
    "Moment Demand": "\U0001F3AF",             # 🎯 target
    "Moment Capacity": "\U0001F4AA",           # 💪 capacity
    "Moment Utilization": "\U0001F4CA",        # 📊 bar chart
    "Shear Demand (\u03c4v)": "\U00002194",    # ↔ shear arrows
    "Shear Capacity (\u03c4c,max)": "\U0001F6E1",  # 🛡 capacity
    "Shear Utilization": "\U0001F4C8",         # 📈 trend
}
_BEAM_KPI_DEFAULT_ICON = "\u2022"


def _kpi_cards_from_kv_rows_by_label(icon_map, rows, default_icon=_BEAM_KPI_DEFAULT_ICON):
    cards = []
    for row in rows:
        label, value = row[0], row[1]
        color = row[2] if len(row) > 2 else None
        stripped = label.rstrip(":")
        card = {"icon": icon_map.get(stripped, default_icon), "label": stripped, "value": value}
        if color:
            card["color"] = color
        cards.append(card)
    return cards


# Engineering Workspace Refactor -- Level 1, Executive Dashboard: "Is
# this beam safe?", nothing more. Every value below is read directly off
# fields beam_design.py already computed (momentUtilization/
# shearUtilization/astTotal/tensionBars/checks) -- no new calculations.
#
# The refactor brief's own Executive Dashboard example lists "Maximum
# Deflection" as a card; this engine implements the IS 456 Cl. 23.2.1
# span/depth (L/d) serviceability check, not an explicit deflection-in-
# millimetre calculation, so there is no such value to show without
# inventing one. "Span/Depth Ratio (L/d)" -- the actual field the
# deflection check already produces -- takes that card's place instead.
def _beam_dashboard_cards(input_dict, result):
    verdict = result.get("verdict", "N/A")

    mu_util = result.get("momentUtilization") or {}
    shear_util = result.get("shearUtilization") or {}
    ratios = [u["ratio"] for u in (mu_util, shear_util) if u.get("ratio") is not None]
    max_util = max(ratios) if ratios else None

    moment_demand = mu_util.get("demand")
    if moment_demand is None:
        moment_demand = input_dict.get("mu")

    tension_bars = result.get("tensionBars") or {}
    provided_area = tension_bars.get("totalArea")

    deflection_check = (result.get("checks") or {}).get("deflection")
    if deflection_check and deflection_check.get("provided") is not None:
        span_depth_value = f"{deflection_check['provided']:.1f}"
        span_depth_color = None if deflection_check["status"] == "SAFE" else "#b91c1c"
    else:
        span_depth_value = "N/A"
        span_depth_color = None

    return [
        {"icon": "\u2705", "label": "Overall Verdict", "value": verdict,
         "color": verdict_label_color(verdict)},
        {"icon": "\U0001F4CA", "label": "Maximum Utilization",
         "value": f"{max_util * 100:.0f}%" if max_util is not None else "N/A",
         "color": _utilization_color(max_util)},
        {"icon": "\U0001F3AF", "label": "Factored Moment",
         "value": f"{moment_demand:.1f} kNm" if moment_demand is not None else "N/A"},
        {"icon": "\U00002194", "label": "Factored Shear",
         "value": f"{shear_util['demand']:.1f} kN" if shear_util.get("demand") is not None else "Not Supplied"},
        {"icon": "\U0001F529", "label": "Required Steel",
         "value": f"{result.get('astTotal', 0):.0f} mm\u00b2"},
        {"icon": "\U0001F527", "label": "Provided Steel",
         "value": f"{provided_area:.0f} mm\u00b2" if provided_area is not None else "N/A"},
        {"icon": "\U0001F4CF", "label": "Span/Depth Ratio (L/d)",
         "value": span_depth_value, "color": span_depth_color},
    ]


# Slab: Slab Type / Effective Depth / Effective Span / Factored Load /
# Main Reinforcement / Secondary Reinforcement / Reinforcement Quantity
_SLAB_KPI_ICONS = ["\U0001F9F1", "\U0001F4CF", "\U00002194", "\U00002B07", "\U0001F529", "\U0001F529", "\U00002696"]
_SLAB_KPI_PLACEHOLDER_LABELS = [
    "Slab Type:", "Effective Depth:", "Effective Span:", "Factored Load:",
    "Main Reinforcement:", "Secondary Reinforcement:", "Reinforcement Quantity:",
]

class SlabTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=PAD)
        # UI Modernization Sprint: fixed-width input column, same as Beam
        # -- see BeamTab.__init__ for the full rationale. Results gets all
        # remaining space regardless of window width.
        self.columnconfigure(0, weight=0, minsize=theme.INPUT_PANEL_WIDTH)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        form = ttk.LabelFrame(self, text="Slab Inputs", padding=PAD)
        form.grid(row=0, column=0, sticky="nsew", padx=PAD, pady=PAD)

        self.lx = labeled_entry(form, 0, "Clear span Lx (m)", 3.0)
        self.ly = labeled_entry(form, 1, "Clear span Ly (m)", 4.5)
        self.depth = labeled_entry(form, 2, "Slab overall depth D (mm)", 150)
        self.cover = labeled_entry(form, 3, "Nominal cover (mm)", 20)
        self.main_dia = labeled_combo(form, 4, "Main bar dia (mm)", VALID_BAR_DIAMETERS, 10)
        self.dist_dia = labeled_combo(form, 5, "Distribution bar dia (mm)", VALID_BAR_DIAMETERS, 8)
        self.fck = labeled_combo(form, 6, "Concrete grade fck", VALID_CONCRETE_GRADES, 25)
        self.fy = labeled_combo(form, 7, "Steel grade fy", VALID_STEEL_GRADES, 415)
        self.live_load = labeled_entry(form, 8, "Live load (kN/m2)", 3.0)
        self.floor_finish = labeled_entry(form, 9, "Floor finish (kN/m2)", 1.0)
        self.exposure = labeled_combo(form, 10, "Exposure", VALID_EXPOSURES, "mild", width=14)
        self.support_type = labeled_combo(form, 11, "Support type", VALID_SUPPORT_TYPES, "simply_supported", width=14)
        self.fire_rating = labeled_combo(form, 12, "Fire rating (hrs)", VALID_FIRE_RATINGS, 1.0)
        self.support_width = labeled_entry(form, 13, "Support width (mm)", 230)

        # UI Modernization Sprint -- Hybrid Redesign Stage 1: was a raw
        # tk.Button with hardcoded colors because ttk.Button styling did
        # nothing under the 'vista' theme (see RCDesignApp.__init__). Now
        # that 'clam' is the active theme, the shared Accent.TButton style
        # renders correctly, so every tab can use the same ttk.Button
        # definition instead of a hand-rolled copy with its own hex values.
        design_btn = ttk.Button(
            form, text="Design Slab", command=self.on_design, style="Accent.TButton",
        )
        design_btn.grid(row=14, column=0, columnspan=2, pady=(10, 0), sticky="ew")

        results, results_inner = make_scrollable_results_panel(self, "Results")
        results_inner.columnconfigure(0, weight=1)

        # --- 0. HERO PLACEHOLDER (pre-design empty state) -------------------
        # UI Modernization Sprint -- Hybrid Redesign Stage 1: the light-blue
        # boxed prompt from the target mockup. Shown until the first
        # successful on_design() call, then swapped for the plain verdict
        # headline below (see make_hero_box docstring for why the swap,
        # not a permanent box).
        self.hero_box = make_hero_box(
            results_inner, row=0, title="Enter inputs and click Design Slab."
        )

        # --- 1. OVERALL VERDICT (always expanded) --------------------------
        # Same convention as Beam: verdict word first, one-sentence reason
        # underneath (result["verdictReason"] from
        # slab_design._compute_slab_verdict). Hidden until on_design() runs
        # -- the hero box above covers this role in the empty state.
        self.verdict_var, self.verdict_label, self.verdict_reason_var, self.verdict_reason_label = make_verdict_card(
            results_inner, row=0, prompt="Enter inputs and click Design Slab."
        )
        self.verdict_label.grid_remove()
        self.verdict_reason_label.grid_remove()

        # --- S3. VERDICT BREAKDOWN ----------------------------------------------
        # Per-category breakdown (Strength/Serviceability/Spacing/Development
        # Length), each SAFE/DETAILING REQUIRED/UNSAFE, immediately under the
        # one-line reason -- pure rendering of result["verdictBreakdown"]
        # (slab_design._build_slab_verdict_breakdown), same renderer Beam uses.
        self.verdict_breakdown_text = tk.Text(
            results_inner, height=2, wrap="none", relief="flat", font=theme.FONT_SMALL,
            padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )
        self.verdict_breakdown_text.grid(row=2, column=0, sticky="w", pady=(0, theme.SPACE_LG))
        self.verdict_breakdown_text.tag_configure("safe", foreground="#15803d")
        self.verdict_breakdown_text.tag_configure("detailing", foreground="#b45309")
        self.verdict_breakdown_text.tag_configure("unsafe", foreground="#b91c1c")
        self.verdict_breakdown_text.tag_configure("neutral", foreground="#6b7280")
        self.verdict_breakdown_text.configure(state="disabled")

        # --- S2. EXECUTIVE SUMMARY (always expanded) ------------------------
        # Final outcomes only (see build_slab_summary_rows) -- required-vs-
        # provided detail lives in the table and Recommendations below.
        # Hybrid Redesign Stage 1: rendered as a KPI chip row (target
        # mockup's Design Summary), not the plain kv list -- same 7-field
        # data, see _SLAB_KPI_ICONS above.
        summary_frame = ttk.LabelFrame(results_inner, text="Design Summary", padding=theme.CARD_PADDING)
        summary_frame.grid(row=3, column=0, sticky="ew", pady=theme.SECTION_GAP)
        self.summary_card = ttk.Frame(summary_frame)
        self.summary_card.grid(row=0, column=0, sticky="ew")
        summary_frame.columnconfigure(0, weight=1)
        populate_kpi_row(
            self.summary_card,
            _kpi_cards_from_kv_rows(_SLAB_KPI_ICONS, [(label, "--") for label in _SLAB_KPI_PLACEHOLDER_LABELS]),
        )

        # --- 3. DESIGN CHECKS (always expanded) -----------------------------
        self.checks_section = CollapsibleSection(results_inner, "Design Checks", start_expanded=True)
        self.checks_section.grid(row=4, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.tree = make_results_tree(self.checks_section.body)
        self.tree.grid(row=1, column=0, sticky="nsew")

        # --- S4. RECOMMENDATIONS (collapsible, collapsed by default) -------
        self.recommendations_section = CollapsibleSection(results_inner, "Recommendations")
        self.recommendations_section.grid(row=5, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.recommendations_frame = ttk.Frame(self.recommendations_section.body)
        self.recommendations_frame.grid(row=1, column=0, sticky="w")

        # --- S5. ENGINEERING NOTES (collapsible, collapsed by default) -----
        # Plain observations on an otherwise-passing design (e.g. a generous
        # depth margin) -- distinct from Recommendations, which only ever
        # fires on a failing/flagged check.
        self.notes_section = CollapsibleSection(results_inner, "Engineering Notes")
        self.notes_section.grid(row=6, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.notes_frame = ttk.Frame(self.notes_section.body)
        self.notes_frame.grid(row=1, column=0, sticky="w")

        # --- S6. ADVANCED DETAILING (collapsible, collapsed by default) ----
        # Kept to the two sections the Slab 2.0 spec calls for (Development
        # Length, Deflection) -- deliberately not adding more collapsibles
        # beyond that. Grouped under one outer collapsible, same convention
        # as Beam's "Advanced Detailing".
        self.advanced_detailing_section = CollapsibleSection(results_inner, "Advanced Detailing")
        self.advanced_detailing_section.grid(row=7, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.dev_length_section = CollapsibleSection(
            self.advanced_detailing_section.body, "Development Length Review"
        )
        self.dev_length_section.grid(row=0, column=0, sticky="w")
        self.deflection_section = CollapsibleSection(
            self.advanced_detailing_section.body, "Deflection Review"
        )
        self.deflection_section.grid(row=1, column=0, sticky="w")

    def on_design(self):
        try:
            input_dict = {
                "lx": parse_float(self.lx, "Clear span Lx"),
                "ly": parse_float(self.ly, "Clear span Ly"),
                "slabDepth": parse_float(self.depth, "Slab depth"),
                "cover": parse_float(self.cover, "Cover"),
                "mainBarDia": parse_int(self.main_dia, "Main bar dia"),
                "distBarDia": parse_int(self.dist_dia, "Distribution bar dia"),
                "fck": parse_int(self.fck, "fck"),
                "fy": parse_int(self.fy, "fy"),
                "liveLoad": parse_float(self.live_load, "Live load"),
                "floorFinish": parse_float(self.floor_finish, "Floor finish"),
                "exposure": self.exposure.get(),
                "supportType": self.support_type.get(),
                "fireRating": parse_float(self.fire_rating, "Fire rating"),
                "supportWidth": parse_float(self.support_width, "Support width"),
            }
            result = design_slab(input_dict)
        except ValueError as exc:
            messagebox.showerror("Input / Validation Error", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Calculation Error", f"Unexpected error: {exc}")
            return

        checks = result["checks"]

        self.hero_box.grid_remove()
        self.verdict_label.grid()
        self.verdict_reason_label.grid()

        populate_kpi_row(
            self.summary_card,
            _kpi_cards_from_kv_rows(_SLAB_KPI_ICONS, build_slab_summary_rows(result)),
        )

        self.verdict_var.set(f"Overall Verdict: {result['verdict']}")
        self.verdict_reason_var.set(result.get("verdictReason", ""))
        self.verdict_label.configure(foreground=verdict_label_color(result["verdict"]))
        _set_verdict_breakdown_text(self.verdict_breakdown_text, result.get("verdictBreakdown", []))

        populate_checks(self.tree, checks)
        populate_recommendations(self.recommendations_frame, build_slab_recommendations(result))
        populate_notes(self.notes_frame, build_slab_notes(result))

        # Development Length Review -- both main and secondary/distribution
        # steel always get a development-length check (unlike Beam, where
        # the compression-bar check only appears for doubly reinforced
        # sections), so this section always has content to show.
        #
        # Support Width / Cover / Straight Length come from the support
        # geometry (slab_design._run_slab_checks computes a single
        # support_width/cover/straight_length and reuses them for both the
        # main and secondary development-length checks) -- not from either
        # reinforcement layer, so they're identical in both breakdowns by
        # construction. Shown once under "Common Geometry" instead of
        # repeated verbatim under Main Steel and again under Secondary
        # Steel; only the layer-specific figures (Required/Available Ld,
        # Shortfall, Bar Diameter, Bend Allowance, Status) appear per
        # section. Same "conclusion first" ordering as before -- Required/
        # Available/Shortfall/Status -- no information dropped, only the
        # duplicated geometry lines removed.
        dl = checks["developmentLength"]
        dls = checks["developmentLengthSecondary"]
        bd = dl["breakdown"]
        bds = dls["breakdown"]
        divider = "-" * 32

        # Shortfall = how far short of Required Ld the available anchorage
        # is; clamped at 0 rather than shown as a negative "surplus" number
        # when the check already passes with margin (matches the
        # Recommendations cards, which only ever show a positive deficit).
        main_shortfall = max(dl["required"] - dl["provided"], 0)
        sec_shortfall = max(dls["required"] - dls["provided"], 0)

        dev_length_text = (
            "Common Geometry\n"
            f"  Support Width   = {bd['supportWidth']:.0f} mm\n"
            f"  Cover           = {bd['cover']:.0f} mm\n"
            f"  Straight Length = {bd['straightLength']:.0f} mm\n"
            f"\n{divider}\n\n"
            "Main Steel\n"
            f"  Required Ld     = {dl['required']:.0f} mm\n"
            f"  Available Ld    = {dl['provided']:.0f} mm\n"
            f"  Shortfall       = {main_shortfall:.0f} mm\n"
            f"  Bar Diameter    = {bd['barDia']:.0f} mm\n"
            f"  Bend Allowance  = {bd['bendAnchorageValue']:.0f} mm\n"
            f"  Status          = {dl['status']}\n"
            f"\n{divider}\n\n"
            "Secondary Steel\n"
            f"  Required Ld     = {dls['required']:.0f} mm\n"
            f"  Available Ld    = {dls['provided']:.0f} mm\n"
            f"  Shortfall       = {sec_shortfall:.0f} mm\n"
            f"  Bar Diameter    = {bds['barDia']:.0f} mm\n"
            f"  Bend Allowance  = {bds['bendAnchorageValue']:.0f} mm\n"
            f"  Status          = {dls['status']}\n"
        )
        self.dev_length_section.set_text(dev_length_text.rstrip("\n"))
        self.dev_length_section.grid()

        # Deflection Review -- the slab deflection check always runs (no
        # optional span input the way Beam's does), so this section also
        # always has content.
        defl = checks["deflection"]
        deflection_text = (
            f"Span                = {result['effectiveSpan']:.3f} m\n"
            f"Support             = {self.support_type.get()}\n"
            f"Actual L/d          = {defl['provided']:.2f}\n"
            f"Allowable L/d       = {defl['required']:.2f}\n"
            f"Status              = {defl['status']}\n"
        )
        if defl.get("recommendation"):
            deflection_text += f"-> {defl['recommendation']}\n"
        self.deflection_section.set_text(deflection_text.rstrip("\n"))
        self.deflection_section.grid()


class BeamTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=PAD)
        # UI Modernization Sprint ("Layout Inconsistency" / "Input Form
        # Problems"): the input column used to take a proportional 35% of
        # the window regardless of its actual content (14 fields), and
        # Results/Drawing/Review lived in three separate stacked panels
        # each fighting for vertical space. Now: one FIXED-width input
        # column (ui/theme.py INPUT_PANEL_WIDTH, 300-330px per spec) that
        # never grows just because the window does, and ONE scrollable
        # Results column that gets everything else -- weight=0/minsize on
        # column 0 pins its width; weight=1 on column 1 gives Results all
        # remaining space, "expands infinitely" per the spec.
        self.columnconfigure(0, weight=0, minsize=theme.INPUT_PANEL_WIDTH)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        form = ttk.LabelFrame(self, text="Beam Inputs", padding=PAD)
        form.grid(row=0, column=0, sticky="nsew", padx=PAD, pady=PAD)

        self.b = labeled_entry(form, 0, "Width b (mm)", 300)
        self.D = labeled_entry(form, 1, "Overall depth D (mm)", 500)
        self.cover = labeled_entry(form, 2, "Nominal cover (mm)", 25)
        self.main_dia = labeled_combo(form, 3, "Main bar dia (mm)", VALID_BAR_DIAMETERS, 16)
        self.fck = labeled_combo(form, 4, "Concrete grade fck", VALID_CONCRETE_GRADES, 25)
        self.fy = labeled_combo(form, 5, "Steel grade fy", VALID_STEEL_GRADES, 415)
        self.mu = labeled_entry(form, 6, "Factored moment Mu (kNm)", 80)
        self.d_prime = labeled_entry(form, 7, "Compression steel cover d' (mm, optional)", 40)
        self.vu = labeled_entry(form, 8, "Factored shear Vu (kN, optional)", "")
        self.stirrup_dia = labeled_combo(form, 9, "Stirrup bar dia (mm)", VALID_BAR_DIAMETERS, 8)
        self.stirrup_legs = labeled_combo(form, 10, "Stirrup legs", [2, 4, 6], 2)
        self.support_width = labeled_entry(form, 11, "Support width (mm)", 230)
        self.span = labeled_entry(form, 12, "Span L (m, optional -- enables deflection check)", "")
        self.support_type = labeled_combo(form, 13, "Support type (for deflection)", VALID_BEAM_SUPPORT_TYPES, "simply_supported", width=14)

        design_btn = tk.Button(
            form,
            text="Design Beam",
            command=self.on_design,
            bg="#43568A",
            fg="white",
            activebackground="#374872",
            activeforeground="white",
            font=theme.FONT_CARD,
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
        )
        design_btn.grid(row=14, column=0, columnspan=2, pady=(10, 0), sticky="ew")

        # --- Results: one continuous engineering report -----------------
        # Engineering Workspace Refactor (Presentation Layer): the beam
        # report now follows the brief's three-level information
        # hierarchy instead of a flat scroll of equally-weighted cards --
        #
        #   Level 1 -- Executive Dashboard (dashboard_frame, fixed):
        #     "Is this beam safe?" and nothing more -- verdict + 7 KPI
        #     chips, never scrolls away.
        #   Level 2 -- Navigation (nav_frame, fixed): an ANCHOR bar, not
        #     a tab control -- every section below still exists
        #     simultaneously; clicking a nav item only moves the scroll
        #     position (see ReportNavBar).
        #   Level 3 -- the report itself (results_inner, scrollable):
        #     Summary -> Checks -> Graphs -> Detailing -> Drawing ->
        #     Optimizer -> Recommendations -> Notes -> Export, in that
        #     order, each section its own permanently-visible card. Every
        #     widget/builder below is the same one the previous layout
        #     used (build_beam_summary_rows, make_results_tree,
        #     GraphsPanel/build_beam_graphs, BeamDrawingPanel,
        #     build_recommendations, build_beam_notes) -- only the
        #     arrangement changed, per the refactor brief's "reorganize
        #     presentation only, never engineering" rule.
        results, dashboard, nav_frame, canvas, results_inner = make_report_shell(self, "Results", column=1)

        # === Level 1 -- Executive Dashboard =================================
        self.verdict_var, self.verdict_label, self.verdict_reason_var, self.verdict_reason_label = make_verdict_card(
            dashboard, row=0, prompt="Enter inputs and click Design Beam."
        )
        self.verdict_breakdown_text = tk.Text(
            dashboard, height=2, wrap="none", relief="flat", font=theme.FONT_SMALL,
            padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )
        self.verdict_breakdown_text.grid(row=1, column=0, sticky="w", pady=(0, theme.SPACE_XS))
        self.verdict_breakdown_text.tag_configure("safe", foreground="#15803d")
        self.verdict_breakdown_text.tag_configure("detailing", foreground="#b45309")
        self.verdict_breakdown_text.tag_configure("unsafe", foreground="#b91c1c")
        self.verdict_breakdown_text.tag_configure("neutral", foreground="#6b7280")
        self.verdict_breakdown_text.configure(state="disabled")

        self.dashboard_kpi_frame = ttk.Frame(dashboard)
        self.dashboard_kpi_frame.grid(row=2, column=0, sticky="ew", pady=(theme.SPACE_XS, 0))
        dashboard.columnconfigure(0, weight=1)

        # === Level 2 -- Navigation ===========================================
        self.nav = ReportNavBar(nav_frame, canvas, results_inner, items=[
            ("summary", "SUMMARY"),
            ("checks", "CHECKS"),
            ("graphs", "GRAPHS"),
            ("detailing", "DETAILING"),
            ("drawing", "DRAWING"),
            ("optimizer", "OPTIMIZER"),
            ("recommendations", "RECOMMENDATIONS"),
            ("notes", "NOTES"),
            ("export", "EXPORT"),
        ])
        self.nav.grid(row=0, column=0, sticky="w")

        # === Level 3 -- Continuous Engineering Report =======================
        r = 0

        # --- Summary ---------------------------------------------------
        # Final reinforcement outcomes only (see build_beam_summary_rows)
        # -- same data the old "Design Summary" card showed, same
        # chip-row rendering (_BEAM_KPI_ICONS /
        # _kpi_cards_from_kv_rows_by_label), just the first stop on the
        # anchor bar instead of a fixed-position card.
        summary_frame = ttk.LabelFrame(results_inner, text="Summary", padding=theme.CARD_PADDING)
        summary_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        summary_frame.columnconfigure(0, weight=1)
        self.summary_card = ttk.Frame(summary_frame)
        self.summary_card.grid(row=0, column=0, sticky="ew")
        self.nav.register("summary", summary_frame)
        r += 1

        # --- Checks ------------------------------------------------------
        # The full IS 456 checks table -- previously buried inside the
        # collapsed "Detailed Engineering" section; the refactor brief's
        # Section 2 wants it presented plainly as its own report section,
        # not hidden behind an extra click. Same make_results_tree /
        # populate_checks as before, no checks added or removed.
        checks_frame = ttk.LabelFrame(results_inner, text="Checks", padding=theme.CARD_PADDING)
        checks_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        checks_frame.columnconfigure(0, weight=1)
        self.tree = make_results_tree(checks_frame)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.nav.register("checks", checks_frame)
        r += 1

        # --- Graphs ------------------------------------------------------
        graphs_frame = ttk.LabelFrame(results_inner, text="Graphs", padding=theme.CARD_PADDING)
        graphs_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        graphs_frame.columnconfigure(0, weight=1)
        self.graphs_panel = GraphsPanel(graphs_frame, builder=build_beam_graphs)
        self.graphs_panel.grid(row=0, column=0, sticky="nsew")
        self.nav.register("graphs", graphs_frame)
        r += 1

        # --- Detailing -----------------------------------------------------
        # Development length and deflection (span/depth) breakdowns --
        # same CollapsibleSection bodies as before, now grouped under
        # their own top-level "Detailing" section (refactor brief,
        # Section 5) instead of buried two levels deep inside "Detailed
        # Engineering". start_expanded=True: no reason to hide them
        # behind an extra click now that they have a section of their
        # own; grid()/grid_remove() below still hides either breakdown
        # entirely when it doesn't apply to this design (e.g. no span
        # supplied).
        detailing_frame = ttk.LabelFrame(results_inner, text="Detailing", padding=theme.CARD_PADDING)
        detailing_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        detailing_frame.columnconfigure(0, weight=1)
        self.dev_length_section = CollapsibleSection(
            detailing_frame, "Development Length Breakdown", start_expanded=True)
        self.dev_length_section.grid(row=0, column=0, sticky="w", pady=(0, theme.SPACE_SM))
        self.deflection_section = CollapsibleSection(
            detailing_frame, "Deflection (Span/Depth) Breakdown", start_expanded=True)
        self.deflection_section.grid(row=1, column=0, sticky="w")
        self.nav.register("detailing", detailing_frame)
        r += 1

        # --- Drawing -------------------------------------------------------
        # "What reinforcement did the engine actually adopt?" Same
        # compact embedded preview with a Zoom popup as before (see
        # ui/drawing_panel.py) -- reused, not rebuilt.
        drawing_frame = ttk.LabelFrame(results_inner, text="Drawing", padding=theme.CARD_PADDING)
        drawing_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        drawing_frame.columnconfigure(0, weight=1)
        self.drawing_panel = BeamDrawingPanel(drawing_frame)
        self.drawing_panel.grid(row=0, column=0, sticky="nsew")
        self.nav.register("drawing", drawing_frame)
        r += 1

        # --- Optimizer -------------------------------------------------
        # "Compare reinforcement alternatives" (refactor brief, Section
        # 6) -- reuses the exact same optimize_reinforcement() engine
        # call and make_optimizer_tree/populate_optimizer_tree rendering
        # as the standalone Bar Optimizer tab, run automatically against
        # this design's own Ast,required instead of asking the engineer
        # to re-enter it in a second tab.
        optimizer_frame = ttk.LabelFrame(results_inner, text="Optimizer", padding=theme.CARD_PADDING)
        optimizer_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        optimizer_frame.columnconfigure(0, weight=1)
        self.optimizer_status = ttk.Label(
            optimizer_frame, text="Run a design to compare bar arrangements.",
            font=theme.FONT_BODY, foreground="#6b7280", wraplength=560, justify="left",
        )
        self.optimizer_status.grid(row=0, column=0, sticky="w", pady=(0, theme.SPACE_SM))
        self.optimizer_tree = make_optimizer_tree(optimizer_frame)
        self.optimizer_tree.grid(row=1, column=0, sticky="nsew")
        self.nav.register("optimizer", optimizer_frame)
        r += 1

        # --- Recommendations ---------------------------------------------
        recommendations_frame_outer = ttk.LabelFrame(results_inner, text="Recommendations", padding=theme.CARD_PADDING)
        recommendations_frame_outer.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        recommendations_frame_outer.columnconfigure(0, weight=1)
        self.recommendations_frame = ttk.Frame(recommendations_frame_outer)
        self.recommendations_frame.grid(row=0, column=0, sticky="w")
        self.nav.register("recommendations", recommendations_frame_outer)
        r += 1

        # --- Notes -----------------------------------------------------
        notes_frame_outer = ttk.LabelFrame(results_inner, text="Notes", padding=theme.CARD_PADDING)
        notes_frame_outer.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        notes_frame_outer.columnconfigure(0, weight=1)
        self.notes_frame = ttk.Frame(notes_frame_outer)
        self.notes_frame.grid(row=0, column=0, sticky="w")
        self.nav.register("notes", notes_frame_outer)
        r += 1

        # --- Engineering Interpretation / Professional Review -----------
        # Not part of the refactor brief's nine-item nav list (Summary /
        # Checks / Graphs / Detailing / Drawing / Optimizer /
        # Recommendations / Notes / Export), but every existing
        # capability has to survive the refactor -- so both stay in the
        # continuous report, right after Notes, reachable by scrolling
        # like any other section; they just don't get their own nav
        # button. Left collapsed (on_expand=...run) so re-running these
        # AI narratives is still something the engineer opts into, not
        # something that fires on every design the way the always-on
        # sections above do.
        self.explanation_section = CollapsibleSection(
            results_inner, "Engineering Interpretation",
            on_expand=lambda: self.ai_panel.run(),
        )
        self.explanation_section.grid(row=r, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.ai_panel = AIExplanationPanel(self.explanation_section.body, member_type="beam")
        self.ai_panel.grid(row=0, column=0, sticky="w")
        r += 1

        self.review_section = CollapsibleSection(
            results_inner, "Professional Review",
            on_expand=lambda: self.review_panel.run(),
        )
        self.review_section.grid(row=r, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.review_panel = EngineeringReviewPanel(self.review_section.body, member_type="beam")
        self.review_panel.grid(row=0, column=0, sticky="w")
        r += 1

        # --- Export ----------------------------------------------------
        # "Collect every output function into one location" (refactor
        # brief, Section 9). PDF Report / Drawing Export / Bar Bending
        # Schedule, all built from the same already-computed `result` --
        # see on_export_pdf/on_export_drawing/on_export_bbs below.
        export_frame = ttk.LabelFrame(results_inner, text="Export", padding=theme.CARD_PADDING)
        export_frame.grid(row=r, column=0, sticky="ew", pady=theme.SECTION_GAP)
        export_frame.columnconfigure(0, weight=1)
        export_row = ttk.Frame(export_frame)
        export_row.grid(row=0, column=0, sticky="w")
        self.export_pdf_btn = ttk.Button(
            export_row, text="\U0001F4C4 Export PDF Report", command=self.on_export_pdf, state="disabled")
        self.export_pdf_btn.grid(row=0, column=0, padx=(0, theme.SPACE_SM))
        self.export_drawing_btn = ttk.Button(
            export_row, text="\U0001F4D0 Export Drawing (SVG)", command=self.on_export_drawing, state="disabled")
        self.export_drawing_btn.grid(row=0, column=1, padx=(0, theme.SPACE_SM))
        self.export_bbs_btn = ttk.Button(
            export_row, text="\U0001F4CB Export Bar Schedule (CSV)", command=self.on_export_bbs, state="disabled")
        self.export_bbs_btn.grid(row=0, column=2)
        self.export_status = ttk.Label(export_frame, text="", font=theme.FONT_SMALL, foreground="#6b7280")
        self.export_status.grid(row=1, column=0, sticky="w", pady=(theme.SPACE_SM, 0))
        self.nav.register("export", export_frame)

        self.nav.start_tracking()

        self._input_dict = None
        self._result = None

    def on_design(self):
        try:
            d_prime_text = self.d_prime.get().strip()
            vu_text = self.vu.get().strip()
            span_text = self.span.get().strip()
            input_dict = {
                "b": parse_float(self.b, "Width b"),
                "D": parse_float(self.D, "Overall depth D"),
                "cover": parse_float(self.cover, "Cover"),
                "mainBarDia": parse_int(self.main_dia, "Main bar dia"),
                "fck": parse_int(self.fck, "fck"),
                "fy": parse_int(self.fy, "fy"),
                "mu": parse_float(self.mu, "Mu"),
                "dPrime": float(d_prime_text) if d_prime_text else None,
                "vu": float(vu_text) if vu_text else None,
                "stirrupDia": parse_int(self.stirrup_dia, "Stirrup dia"),
                "stirrupLegs": parse_int(self.stirrup_legs, "Stirrup legs"),
                "supportWidth": parse_float(self.support_width, "Support width"),
                "span": float(span_text) if span_text else None,
                "supportType": self.support_type.get() if span_text else None,
            }
            result = design_beam(input_dict)
        except ValueError as exc:
            messagebox.showerror("Input / Validation Error", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Calculation Error", f"Unexpected error: {exc}")
            return

        self._input_dict = input_dict
        self._result = result
        ds = result["detailingSummary"]

        # === Level 1 -- Executive Dashboard =================================
        self.verdict_var.set(f"Overall Verdict: {result['verdict']}")
        self.verdict_reason_var.set(result.get("verdictReason", ""))
        self.verdict_label.configure(foreground=verdict_label_color(result["verdict"]))
        _set_verdict_breakdown_text(self.verdict_breakdown_text, result.get("verdictBreakdown", []))
        populate_kpi_row(self.dashboard_kpi_frame, _beam_dashboard_cards(input_dict, result), columns=7)

        # === Summary =========================================================
        populate_kpi_row(
            self.summary_card,
            _kpi_cards_from_kv_rows_by_label(_BEAM_KPI_ICONS, build_beam_summary_rows(result)),
            columns=6,
        )

        # === Checks ==========================================================
        populate_checks(self.tree, result["checks"])

        # === Graphs / Drawing ================================================
        self.graphs_panel.set_result(input_dict, result)
        self.drawing_panel.set_result(input_dict, result)

        # === Optimizer =======================================================
        # Same optimize_reinforcement() call, same max_spacing default
        # (200 mm c/c), and same rendering path (populate_optimizer_tree)
        # as the standalone Bar Optimizer tab -- run here automatically
        # against this beam's own Ast,required rather than asking the
        # engineer to retype it elsewhere.
        try:
            max_spacing = 200.0
            width_m = input_dict["b"] / 1000.0
            opt_result = optimize_reinforcement(result["astTotal"], max_spacing, width_m)
            has_rows = populate_optimizer_tree(self.optimizer_tree, result["astTotal"], opt_result)
            self.optimizer_status.configure(
                text=(
                    f"Alternatives for Ast,required = {result['astTotal']:.0f} mm\u00b2 "
                    f"(max spacing {max_spacing:.0f} mm c/c -- same constraint the standalone "
                    "Bar Optimizer tab defaults to)."
                ) if has_rows else "No bar combination satisfies the given constraints."
            )
        except Exception:
            populate_optimizer_tree(self.optimizer_tree, result.get("astTotal", 0), {"combinations": [], "inadequate": []})
            self.optimizer_status.configure(text="Optimizer unavailable for this design.")

        # === Recommendations / Notes ========================================
        populate_recommendations(self.recommendations_frame, build_recommendations(result))
        populate_notes(self.notes_frame, build_beam_notes(result))

        # === Engineering Interpretation / Professional Review ===============
        self.ai_panel.set_result(result)
        self.review_panel.set_result(input_dict, result)
        # If the engineer already had either section open from a previous
        # design and just re-ran with new inputs, on_expand won't fire
        # again (no collapsed->expanded transition happens) -- refresh
        # explicitly so an already-open section doesn't silently go stale.
        if self.explanation_section._expanded.get():
            self.ai_panel.run()
        if self.review_section._expanded.get():
            self.review_panel.run()

        # === Detailing =======================================================
        dev_length_text = ""
        if ds.get("developmentLength"):
            dl = ds["developmentLength"]
            dev_length_text += "Bottom bars\n"
            if dl["status"] == "DETAILING REQUIRED" and "supportWidth" not in dl:
                dev_length_text += "  Not yet evaluated -- bottom steel detailing unresolved.\n"
            else:
                dev_length_text += (
                    f"  Required Ld  = {dl['requiredLd']:.0f} mm\n"
                    f"  Available Ld = {dl['totalAvailable']:.0f} mm\n"
                    f"  Status       = {dl['status']}\n"
                    "\n  Breakdown:\n"
                    f"    \u2022 Support Width   = {dl['supportWidth']:.0f} mm\n"
                    f"    \u2022 Cover           = {dl['cover']:.0f} mm\n"
                    f"    \u2022 Straight Length = {dl['straightLength']:.0f} mm\n"
                    f"    \u2022 Bar Diameter    = {dl['barDia']:.0f} mm\n"
                    f"    \u2022 Bend Allowance  = {dl['bendAnchorageValue']:.0f} mm\n"
                )
            if ds.get("developmentLengthCompression"):
                dlc = ds["developmentLengthCompression"]
                dev_length_text += "\nTop/compression bars\n"
                if dlc["status"] == "DETAILING REQUIRED" and "supportWidth" not in dlc:
                    dev_length_text += "  Not yet evaluated -- top steel detailing unresolved.\n"
                else:
                    dev_length_text += (
                        f"  Required Ld  = {dlc['requiredLd']:.0f} mm\n"
                        f"  Available Ld = {dlc['totalAvailable']:.0f} mm\n"
                        f"  Status       = {dlc['status']}\n"
                        "\n  Breakdown:\n"
                        f"    \u2022 Support Width   = {dlc['supportWidth']:.0f} mm\n"
                        f"    \u2022 Cover           = {dlc['cover']:.0f} mm\n"
                        f"    \u2022 Straight Length = {dlc['straightLength']:.0f} mm\n"
                        f"    \u2022 Bar Diameter    = {dlc['barDia']:.0f} mm\n"
                        f"    \u2022 Reduction       = {dlc.get('reductionFactor', 'n/a')}\n"
                    )
        if dev_length_text:
            self.dev_length_section.set_text(dev_length_text.rstrip("\n"))
            self.dev_length_section.grid()
        else:
            self.dev_length_section.grid_remove()

        deflection_text = ""
        if ds.get("serviceability"):
            sv = ds["serviceability"]
            if sv["status"] == "NOT EVALUATED":
                deflection_text += "Not yet evaluated -- bottom steel detailing unresolved.\n"
            else:
                deflection_text += (
                    f"Span                = {sv['span']:.2f} m\n"
                    f"Support             = {sv['supportType']}\n"
                    f"Actual L/d          = {sv['actualLd']:.2f}\n"
                    f"Basic limit         = {sv['basicLimit']}\n"
                    f"Mod. factor (Mt)    = {sv['modificationFactorTension']:.3f}\n"
                    f"Mod. factor (Mc)    = {sv['modificationFactorCompression']:.3f}\n"
                    f"Allowable L/d       = {sv['allowableLd']:.2f}\n"
                    f"Status              = {sv['status']}\n"
                )
                if sv.get("recommendation"):
                    deflection_text += f"-> {sv['recommendation']}\n"
        if deflection_text:
            self.deflection_section.set_text(deflection_text.rstrip("\n"))
            self.deflection_section.grid()
        else:
            self.deflection_section.grid_remove()

        # === Export ==========================================================
        for btn in (self.export_pdf_btn, self.export_drawing_btn, self.export_bbs_btn):
            btn.configure(state="normal")
        self.export_status.configure(text="")

    def on_export_pdf(self):
        if self._result is None:
            return
        if not _pdf_try_import():
            messagebox.showerror(
                "PDF Export",
                "PDF export requires the 'reportlab' package (pip install reportlab).",
            )
            return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".pdf", filetypes=[("PDF files", "*.pdf")],
            initialfile="beam_design_report.pdf",
        )
        if not filepath:
            return
        try:
            generate_beam_pdf_report(self._input_dict, self._result, filepath)
        except Exception as exc:
            messagebox.showerror("PDF Export", f"Could not write PDF report: {exc}")
            return
        self.export_status.configure(text=f"PDF report saved to {filepath}")

    def on_export_drawing(self):
        if self._input_dict is None or self._result is None:
            return
        try:
            context = build_beam_drawing_context(self._input_dict, self._result)
            svg_text = render_beam_cross_section(context)
        except DrawingContextError as exc:
            messagebox.showerror("Drawing Export", f"Drawing unavailable: {exc}")
            return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".svg", filetypes=[("SVG files", "*.svg")],
            initialfile="beam_reinforcement_drawing.svg",
        )
        if not filepath:
            return
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(svg_text)
        except OSError as exc:
            messagebox.showerror("Drawing Export", f"Could not write SVG file: {exc}")
            return
        self.export_status.configure(text=f"Drawing saved to {filepath}")

    def on_export_bbs(self):
        # A lightweight reinforcement schedule, not a fabrication-grade
        # Bar Bending Schedule with bend-shape codes: bar cutting length
        # requires geometry (hook/bend allowances at each stirrup corner)
        # that beam_design.py doesn't compute anywhere today, and
        # inventing one here would be exactly the kind of new engineering
        # assumption the refactor brief rules out. Tension/compression
        # bar length is approximated as the clear span (already a user
        # input) when supplied, clearly flagged for verification; stirrup
        # count comes from the span and the already-computed adopted
        # spacing, with cutting length left for the drawing.
        if self._input_dict is None or self._result is None:
            return
        tension_bars = self._result.get("tensionBars") or {}
        if not tension_bars.get("fits"):
            messagebox.showinfo(
                "Bar Bending Schedule",
                "Tension bar arrangement not resolved -- cannot generate a bar schedule yet.",
            )
            return

        span = self._input_dict.get("span")
        if span is not None:
            bar_length_mm = span * 1000.0
            length_str = f"{bar_length_mm:.0f}"
            length_note = "\u2248 clear span; verify actual cutting length (incl. anchorage) before fabrication"
        else:
            bar_length_mm = None
            length_str = "N/A -- span not supplied"
            length_note = ""

        rows = [["Mark", "Description", "Diameter (mm)", "Count", "Length (mm)", "Notes"]]
        rows.append([
            "B1", "Tension (bottom) reinforcement", tension_bars.get("diameter", ""),
            tension_bars.get("count", ""), length_str, length_note,
        ])
        if self._result.get("isDoubly"):
            compression_bars = self._result.get("compressionBars") or {}
            if compression_bars.get("fits"):
                rows.append([
                    "B2", "Compression (top) reinforcement", compression_bars.get("diameter", ""),
                    compression_bars.get("count", ""), length_str, length_note,
                ])

        shear = self._result.get("shear") or {}
        spacing = shear.get("spacingAdopted")
        stirrup_dia = shear.get("stirrupDia", self._input_dict.get("stirrupDia"))
        if spacing:
            count = math.ceil((span * 1000.0) / spacing) if span is not None else None
            rows.append([
                "B3", "Stirrups", stirrup_dia,
                count if count is not None else "N/A -- span not supplied",
                "See drawing (perimeter not computed here)",
                f"@ {spacing:.0f} mm c/c, {shear.get('legs', '')}-legged".strip(),
            ])

        filepath = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV files", "*.csv")],
            initialfile="beam_bar_schedule.csv",
        )
        if not filepath:
            return
        try:
            with open(filepath, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerows(rows)
        except OSError as exc:
            messagebox.showerror("Bar Schedule Export", f"Could not write CSV file: {exc}")
            return
        self.export_status.configure(text=f"Bar schedule saved to {filepath}")


class ColumnTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=PAD)
        # UI Modernization Sprint: fixed-width input column, same as Beam.
        self.columnconfigure(0, weight=0, minsize=theme.INPUT_PANEL_WIDTH)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        self.form = ttk.LabelFrame(self, text="Column Inputs (short tied column)", padding=PAD)
        self.form.grid(row=0, column=0, sticky="nsew", padx=PAD, pady=PAD)
        form = self.form   # local alias used throughout __init__
        form.columnconfigure(1, weight=1)

        # ── Row 0: Column Type selector ─────────────────────────────────
        ttk.Label(form, text="Column type:").grid(
            row=0, column=0, sticky="e", padx=(0, 4), pady=2
        )
        self.column_type_var = tk.StringVar(value="Short Tied")
        self.column_type_combo = ttk.Combobox(
            form, textvariable=self.column_type_var,
            values=["Short Tied", "Long Tied", "Spiral"], state="readonly", width=12,
        )
        self.column_type_combo.grid(row=0, column=1, sticky="ew", pady=2)
        self.column_type_combo.bind("<<ComboboxSelected>>", self._on_column_type_change)

        # ── Rows 1–2: section dimensions (type-specific, toggled) ───────
        # Tied: b (row 1) + d (row 2). Spiral: diameter (row 1 only, d
        # row removed so grid collapses the gap automatically).
        # Both label AND widget must be stored so grid_remove() can hide
        # the label too -- labeled_entry/labeled_combo only return the
        # input widget and lose the label reference.
        self._b_label = ttk.Label(form, text="Width b (mm)")
        self._b_label.grid(row=1, column=0, sticky="e", padx=(0, 4), pady=2)
        self.b = ttk.Entry(form, width=12)
        self.b.insert(0, "300")
        self.b.grid(row=1, column=1, sticky="ew", pady=2)

        self._d_label = ttk.Label(form, text="Depth d (mm)")
        self._d_label.grid(row=2, column=0, sticky="e", padx=(0, 4), pady=2)
        self.d = ttk.Entry(form, width=12)
        self.d.insert(0, "300")
        self.d.grid(row=2, column=1, sticky="ew", pady=2)

        # Spiral diameter (same row as b -- only one of the pair is visible
        # at any time). Initially hidden.
        self._diameter_label = ttk.Label(form, text="Diameter (mm)")
        self._diameter_label.grid(row=1, column=0, sticky="e", padx=(0, 4), pady=2)
        self.diameter = ttk.Entry(form, width=12)
        self.diameter.insert(0, "450")
        self.diameter.grid(row=1, column=1, sticky="ew", pady=2)
        self._diameter_label.grid_remove()
        self.diameter.grid_remove()

        # ── Rows 3–8: common inputs ─────────────────────────────────────
        self.pu      = labeled_entry(form, 3, "Axial load Pu (kN)", 1000)
        self.fck     = labeled_combo(form, 4, "Concrete grade fck", VALID_CONCRETE_GRADES, 25)
        self.fy      = labeled_combo(form, 5, "Steel grade fy",      VALID_STEEL_GRADES,   415)
        self.cover   = labeled_entry(form, 6, "Nominal cover (mm)",  40)
        self.bar_dia = labeled_combo(form, 7, "Longitudinal bar dia (mm)", VALID_BAR_DIAMETERS, 16)

        # ── Row 8: transverse reinforcement (type-specific, toggled) ────
        self._tie_dia_label = ttk.Label(form, text="Tie bar dia (mm)")
        self._tie_dia_label.grid(row=8, column=0, sticky="e", padx=(0, 4), pady=2)
        self.tie_dia = ttk.Combobox(form, values=VALID_BAR_DIAMETERS, state="readonly", width=10)
        self.tie_dia.set(8)
        self.tie_dia.grid(row=8, column=1, sticky="ew", pady=2)

        # Spiral dia (same row as tie_dia -- only one visible at a time).
        self._spiral_dia_label = ttk.Label(form, text="Spiral dia (mm)")
        self._spiral_dia_label.grid(row=8, column=0, sticky="e", padx=(0, 4), pady=2)
        self.spiral_dia = ttk.Combobox(form, values=VALID_BAR_DIAMETERS, state="readonly", width=10)
        self.spiral_dia.set(8)
        self.spiral_dia.grid(row=8, column=1, sticky="ew", pady=2)
        self._spiral_dia_label.grid_remove()
        self.spiral_dia.grid_remove()

        # ── Rows 9-13: Long Column inputs (Long Tied only, toggled) ─────
        # Sprint 0: these were previously missing entirely -- the Long
        # Tied dropdown selection built an input_dict with no
        # unsupportedLength/effectiveLengthFactor/columnBehavior, so
        # design_column() never ran the long-column path and
        # compute_slenderness() was unreachable from the UI regardless
        # of column_slenderness.py's own correctness. This section and
        # the corresponding on_design() changes are what actually wire
        # the long-column engine (Stage A/B) into the running app.
        #
        # Row 9: section header, visible only for Long Tied.
        self._long_column_header = ttk.Label(
            form, text="Long Column", font=theme.FONT_BODY_BOLD
        )
        self._long_column_header.grid(row=9, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._long_column_header.grid_remove()

        # Row 10: Unsupported Length X (mandatory whenever Long Tied is
        # selected). Label text says "X" only once Independent Y Axis is
        # turned on -- see _on_independent_axis_toggle -- so a user who
        # never touches the checkbox just sees the plain, non-axis-
        # qualified label, matching the "don't show axis complexity until
        # asked for it" rule from the agreed Stage B UI plan.
        self._unsupported_length_label = ttk.Label(form, text="Unsupported length L (mm)")
        self._unsupported_length_label.grid(row=10, column=0, sticky="e", padx=(0, 4), pady=2)
        self.unsupported_length = ttk.Entry(form, width=12)
        self.unsupported_length.insert(0, "3000")
        self.unsupported_length.grid(row=10, column=1, sticky="ew", pady=2)
        self._unsupported_length_label.grid_remove()
        self.unsupported_length.grid_remove()

        # Row 11: Effective Length Factor kx (mandatory whenever Long
        # Tied is selected). IS 456:2000 Table 28 typical values are
        # shown directly in the combo so the engineer doesn't need to
        # leave the form to look them up (same values validate_long_
        # column_inputs already cites back in its error message).
        self._effective_length_factor_label = ttk.Label(form, text="Effective length factor k")
        self._effective_length_factor_label.grid(row=11, column=0, sticky="e", padx=(0, 4), pady=2)
        self.effective_length_factor = ttk.Combobox(
            form, values=[0.65, 0.80, 1.00, 1.20, 2.00], width=10,
        )
        self.effective_length_factor.set(1.00)
        self.effective_length_factor.grid(row=11, column=1, sticky="ew", pady=2)
        self._effective_length_factor_label.grid_remove()
        self.effective_length_factor.grid_remove()

        # Row 12: "Independent Y Axis" checkbox. Off by default -- when
        # off, Ly/ky fall back to Lx/kx (handled in on_design(), mirroring
        # column_slenderness.compute_slenderness()'s own fallback), so an
        # engineer who never needs asymmetric restraint never sees the
        # extra fields at all.
        self.independent_y_axis_var = tk.BooleanVar(value=False)
        self._independent_y_axis_check = ttk.Checkbutton(
            form, text="Independent Y axis (different restraint about the minor axis)",
            variable=self.independent_y_axis_var, command=self._on_independent_axis_toggle,
        )
        self._independent_y_axis_check.grid(row=12, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._independent_y_axis_check.grid_remove()

        # Rows 13-14: Y-axis fields, shown only when the checkbox above is
        # both visible (Long Tied selected) AND checked.
        self._unsupported_length_y_label = ttk.Label(form, text="Unsupported length Ly (mm)")
        self._unsupported_length_y_label.grid(row=13, column=0, sticky="e", padx=(0, 4), pady=2)
        self.unsupported_length_y = ttk.Entry(form, width=12)
        self.unsupported_length_y.insert(0, "3000")
        self.unsupported_length_y.grid(row=13, column=1, sticky="ew", pady=2)
        self._unsupported_length_y_label.grid_remove()
        self.unsupported_length_y.grid_remove()

        self._effective_length_factor_y_label = ttk.Label(form, text="Effective length factor ky")
        self._effective_length_factor_y_label.grid(row=14, column=0, sticky="e", padx=(0, 4), pady=2)
        self.effective_length_factor_y = ttk.Combobox(
            form, values=[0.65, 0.80, 1.00, 1.20, 2.00], width=10,
        )
        self.effective_length_factor_y.set(1.00)
        self.effective_length_factor_y.grid(row=14, column=1, sticky="ew", pady=2)
        self._effective_length_factor_y_label.grid_remove()
        self.effective_length_factor_y.grid_remove()

        # ── Row 15: Design button ─────────────────────────────────────────
        #ttk.Button(form, text="Design Column", command=self.on_design).grid(
        #    row=15, column=0, columnspan=2, pady=(10, 0), sticky="ew"
        #)

        # ── Row 15: Design button ─────────────────────────────────────────
        design_btn = tk.Button(   form,
    text="Design Column",
    command=self.on_design,
    bg="#43568A",
    fg="white",
    activebackground="#374872",
    activeforeground="white",
    font=theme.FONT_CARD,
    relief="flat",
    bd=0,
    padx=16,
    pady=8,
    cursor="hand2",
    )

        design_btn.grid(
    row=15,
    column=0,
    columnspan=2,
    pady=(10, 0),
    sticky="ew",
    )

        # Scope note (see README §5): this module designs for axial load
        # only -- no Mu input, no interaction/bending design -- for any
        # of the three column types above. Placed here, inside the form,
        # so it's visible regardless of which column type is selected and
        # doesn't depend on a design having been run yet (unlike the
        # generic app-wide footer, which doesn't mention this module-
        # specific limitation at all).
        ttk.Label(
            form,
            text="Axial load (Pu) design only -- no bending/moment (Mu) "
                 "interaction check. See README \u00a75 for scope.",
            font=theme.FONT_SMALL, foreground="#8a4b00",
            wraplength=300, justify="left",
        ).grid(row=16, column=0, columnspan=2, sticky="w", pady=(8, 0))

        results, results_inner = make_scrollable_results_panel(self, "Results")

        # --- 1. OVERALL VERDICT (always expanded) --------------------------
        # Same convention as Beam/Slab: verdict word first, one-sentence
        # reason underneath (result["verdictReason"]).
        self.verdict_var, self.verdict_label, self.verdict_reason_var, self.verdict_reason_label = make_verdict_card(
            results_inner, row=0, prompt="Enter inputs and click Design Column."
        )

        # --- 2. VERDICT BREAKDOWN ---------------------------------------
        # Per-category breakdown (Strength/Detailing), each SAFE/DETAILING
        # REQUIRED/UNSAFE, immediately under the one-line reason -- pure
        # rendering of result["verdictBreakdown"] (column_design.
        # _build_verdict_breakdown), same renderer Beam/Slab use.
        self.verdict_breakdown_text = tk.Text(
            results_inner, height=2, wrap="none", relief="flat", font=theme.FONT_SMALL,
            padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )
        self.verdict_breakdown_text.grid(row=2, column=0, sticky="w", pady=(0, theme.SPACE_LG))
        self.verdict_breakdown_text.tag_configure("safe", foreground="#15803d")
        self.verdict_breakdown_text.tag_configure("detailing", foreground="#b45309")
        self.verdict_breakdown_text.tag_configure("unsafe", foreground="#b91c1c")
        self.verdict_breakdown_text.tag_configure("neutral", foreground="#6b7280")
        self.verdict_breakdown_text.configure(state="disabled")

        # --- 3. EXECUTIVE SUMMARY (always expanded) -------------------------
        # Final outcomes only (see build_column_summary_rows) -- required-
        # vs-provided detail lives in the table below.
        summary_frame = ttk.LabelFrame(results_inner, text="Design Summary", padding=theme.CARD_PADDING)
        summary_frame.grid(row=3, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.summary_card = ttk.Frame(summary_frame)
        self.summary_card.grid(row=0, column=0, sticky="w")

        # --- 4. DESIGN CHECKS (always expanded) -----------------------------
        self.checks_section = CollapsibleSection(results_inner, "Design Checks", start_expanded=True)
        self.checks_section.grid(row=4, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.tree = make_results_tree(self.checks_section.body)
        self.tree.grid(row=1, column=0, sticky="nsew")

        # --- 5. RECOMMENDATIONS (collapsible, collapsed by default) --------
        # Column 2.0 Sprint 2: actionable follow-ups for any UNSAFE/
        # DETAILING REQUIRED check (see build_column_recommendations) --
        # only shown when there's something to act on. Same convention and
        # renderer as Beam/Slab (populate_recommendations).
        self.recommendations_section = CollapsibleSection(results_inner, "Recommendations")
        self.recommendations_section.grid(row=5, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.recommendations_frame = ttk.Frame(self.recommendations_section.body)
        self.recommendations_frame.grid(row=1, column=0, sticky="w")

        # --- 6. ENGINEERING NOTES (collapsible, collapsed by default) ------
        # Sprint 1.5: plain observations on an otherwise-passing design
        # (utilization band, reinforcement margin, detailing compliance)
        # -- distinct from Recommendations (Sprint 2), which only ever
        # fires on a failing/flagged check.
        self.notes_section = CollapsibleSection(results_inner, "Engineering Notes")
        self.notes_section.grid(row=6, column=0, sticky="w", pady=theme.SECTION_GAP)
        self.notes_frame = ttk.Frame(self.notes_section.body)
        self.notes_frame.grid(row=1, column=0, sticky="w")

        # --- 7. ADVANCED DETAILING ("Engineering Review") -------------------
        # Column equivalent of Beam/Slab's "Advanced Detailing": opt-in
        # transparency into how the headline numbers above were actually
        # derived. Each sub-section collapsed by default except
        # Optimization Advisor, which is the one section meant to be read
        # every time (see its own comment below). Named "Engineering
        # Review" (not "Advanced Detailing") since it groups Capacity
        # Review and Reinforcement Review -- neither is a detailing check.
        make_section_header(results_inner, "Engineering Review", row=7, pady=theme.SECTION_GAP)
        self.capacity_review_section = CollapsibleSection(results_inner, "Capacity Review")
        self.capacity_review_section.grid(row=8, column=0, sticky="w")

        self.reinforcement_review_section = CollapsibleSection(results_inner, "Reinforcement Review")
        self.reinforcement_review_section.grid(row=9, column=0, sticky="w")

        # Bar Fit Review (Sprint 2.2): geometric clear-spacing breakdown
        # behind the Bar Fit row on the Design Summary card and the
        # upgraded barArrangementFeasibility check -- same opt-in,
        # collapsed-by-default convention as Capacity/Reinforcement Review.
        self.bar_fit_review_section = CollapsibleSection(results_inner, "Bar Fit Review")
        self.bar_fit_review_section.grid(row=10, column=0, sticky="w")

        # Bar Arrangement Optimizer (Sprint 3.0): ranked diameter/count
        # alternatives for ast_required, computed independently of the
        # single as-designed arrangement above -- see
        # column_design.select_column_bars. Same opt-in, collapsed-by-
        # default convention as the other three Engineering Review
        # sections.
        self.bar_optimizer_section = CollapsibleSection(results_inner, "Bar Arrangement Optimizer")
        self.bar_optimizer_section.grid(row=11, column=0, sticky="w")

        # Optimization Advisor (Sprint 4B): dispatches off designDriver to
        # answer "what should I change" rather than just "what is the
        # current state" -- see column_design.build_optimization_advisor.
        # Started EXPANDED (unlike the other four sections): this is the
        # one section meant to be read every time, not opened on demand,
        # since it's the answer to the question the engineer is most
        # likely to actually be asking ("can/should I change this
        # design?"), not a backing-detail breakdown like the others.
        self.optimization_advisor_section = CollapsibleSection(
            results_inner, "Optimization Advisor", start_expanded=True
        )
        self.optimization_advisor_section.grid(row=12, column=0, sticky="w")

    def _on_column_type_change(self, event=None):
        """Toggle form fields and label when the user switches column type."""
        selected = self.column_type_var.get()
        is_spiral = selected == "Spiral"
        is_long_tied = selected == "Long Tied"

        # Section dimensions: b+d for tied/long tied, diameter only for spiral
        if is_spiral:
            self._b_label.grid_remove();      self.b.grid_remove()
            self._d_label.grid_remove();      self.d.grid_remove()
            self._diameter_label.grid();      self.diameter.grid()
        else:
            self._b_label.grid();             self.b.grid()
            self._d_label.grid();             self.d.grid()
            self._diameter_label.grid_remove(); self.diameter.grid_remove()

        # Transverse reinforcement: tie dia for tied/long tied, spiral dia for spiral
        if is_spiral:
            self._tie_dia_label.grid_remove(); self.tie_dia.grid_remove()
            self._spiral_dia_label.grid();     self.spiral_dia.grid()
        else:
            self._tie_dia_label.grid();        self.tie_dia.grid()
            self._spiral_dia_label.grid_remove(); self.spiral_dia.grid_remove()

        # Long Column inputs (Sprint 0): unsupported length / k-factor and
        # the Independent Y Axis checkbox only appear for Long Tied. The
        # Y-axis fields themselves stay hidden unless BOTH Long Tied is
        # selected AND the checkbox is on -- _on_independent_axis_toggle
        # owns that second condition, so this handler only needs to show
        # or hide the checkbox itself (and clear it when leaving Long
        # Tied, so switching away and back doesn't silently leave stale
        # Y-axis values armed).
        if is_long_tied:
            self._long_column_header.grid()
            self._unsupported_length_label.grid()
            self.unsupported_length.grid()
            self._effective_length_factor_label.grid()
            self.effective_length_factor.grid()
            self._independent_y_axis_check.grid()
        else:
            self._long_column_header.grid_remove()
            self._unsupported_length_label.grid_remove()
            self.unsupported_length.grid_remove()
            self._effective_length_factor_label.grid_remove()
            self.effective_length_factor.grid_remove()
            self._independent_y_axis_check.grid_remove()
            self.independent_y_axis_var.set(False)
            self._unsupported_length_y_label.grid_remove()
            self.unsupported_length_y.grid_remove()
            self._effective_length_factor_y_label.grid_remove()
            self.effective_length_factor_y.grid_remove()
            # Plain (non-axis-qualified) label whenever Y axis isn't in
            # play -- restored here in case the user had independent axis
            # on, switched to e.g. Spiral, then back to Long Tied.
            self._unsupported_length_label.configure(text="Unsupported length L (mm)")
            self._effective_length_factor_label.configure(text="Effective length factor k")

        # Update form header to reflect current type
        if is_spiral:
            header_text = "Column Inputs (spiral column)"
        elif is_long_tied:
            header_text = "Column Inputs (long tied column)"
        else:
            header_text = "Column Inputs (short tied column)"
        self.form.configure(text=header_text)

    def _on_independent_axis_toggle(self):
        """Show/hide the Y-axis fields when the Independent Y Axis checkbox
        is toggled. Only meaningful while Long Tied is selected -- the
        checkbox itself is hidden otherwise, so this can't fire in that
        state, but it's still guarded defensively rather than assumed.

        When turned on, the X-axis field labels switch from the plain
        "L" / "k" wording to explicit "Lx" / "kx" so it's clear which
        axis they now refer to (mirrors the agreed Stage B UI plan: most
        engineers never see axis-qualified labels at all).
        """
        on = self.independent_y_axis_var.get()
        if on:
            self._unsupported_length_label.configure(text="Unsupported length Lx (mm)")
            self._effective_length_factor_label.configure(text="Effective length factor kx")
            self._unsupported_length_y_label.grid()
            self.unsupported_length_y.grid()
            self._effective_length_factor_y_label.grid()
            self.effective_length_factor_y.grid()
        else:
            self._unsupported_length_label.configure(text="Unsupported length L (mm)")
            self._effective_length_factor_label.configure(text="Effective length factor k")
            self._unsupported_length_y_label.grid_remove()
            self.unsupported_length_y.grid_remove()
            self._effective_length_factor_y_label.grid_remove()
            self.effective_length_factor_y.grid_remove()

    def on_design(self):
        selected = self.column_type_var.get()
        is_spiral = selected == "Spiral"
        is_long_tied = selected == "Long Tied"
        try:
            if is_spiral:
                input_dict = {
                    "columnType": "spiral",
                    "diameter": parse_float(self.diameter, "Diameter"),
                    "pu":        parse_float(self.pu,       "Pu"),
                    "fck":       parse_int  (self.fck,      "fck"),
                    "fy":        parse_int  (self.fy,       "fy"),
                    "cover":     parse_float(self.cover,    "Cover"),
                    "barDia":    parse_int  (self.bar_dia,  "Bar dia"),
                    "spiralDia": parse_int  (self.spiral_dia, "Spiral dia"),
                }
            elif is_long_tied:
                # Sprint 0: previously this branch sent columnType=
                # "long_tied" (a value design_column() never checks for)
                # and never set columnBehavior or any of the long-column
                # fields at all -- so selecting "Long Tied" silently ran
                # an ordinary short-column design. Fixed by sending
                # columnType="tied" (the value design_column() actually
                # dispatches on for the non-spiral path) together with
                # columnBehavior="long" (the flag design_column() checks
                # before calling compute_slenderness()), plus the
                # unsupported length / effective length factor fields
                # compute_slenderness() requires.
                #
                # Y-axis fields are only included when the Independent Y
                # Axis checkbox is on. When it's off, they're simply
                # omitted -- compute_slenderness() already falls back to
                # the X-axis values in that case (Ly=Lx, ky=kx), so there
                # is no need to duplicate that fallback logic here.
                input_dict = {
                    "columnType": "tied",
                    "columnBehavior": "long",
                    "b":      parse_float(self.b,       "Width b"),
                    "d":      parse_float(self.d,       "Depth d"),
                    "pu":     parse_float(self.pu,      "Pu"),
                    "fck":    parse_int  (self.fck,     "fck"),
                    "fy":     parse_int  (self.fy,      "fy"),
                    "cover":  parse_float(self.cover,   "Cover"),
                    "barDia": parse_int  (self.bar_dia, "Bar dia"),
                    "tieDia": parse_int  (self.tie_dia, "Tie dia"),
                    "unsupportedLength":     parse_float(self.unsupported_length,
                                                          "Unsupported length"),
                    "effectiveLengthFactor": parse_float(self.effective_length_factor,
                                                          "Effective length factor"),
                }
                if self.independent_y_axis_var.get():
                    input_dict["unsupportedLengthY"] = parse_float(
                        self.unsupported_length_y, "Unsupported length (Y axis)")
                    input_dict["effectiveLengthFactorY"] = parse_float(
                        self.effective_length_factor_y, "Effective length factor (Y axis)")
            else:
                input_dict = {
                    "b":      parse_float(self.b,       "Width b"),
                    "d":      parse_float(self.d,       "Depth d"),
                    "pu":     parse_float(self.pu,      "Pu"),
                    "fck":    parse_int  (self.fck,     "fck"),
                    "fy":     parse_int  (self.fy,      "fy"),
                    "cover":  parse_float(self.cover,   "Cover"),
                    "barDia": parse_int  (self.bar_dia, "Bar dia"),
                    "tieDia": parse_int  (self.tie_dia, "Tie dia"),
                }
            result = design_column(input_dict)
        except ValueError as exc:
            messagebox.showerror("Input / Validation Error", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Calculation Error", f"Unexpected error: {exc}")
            return

        populate_kv_card(self.summary_card, build_column_summary_rows(input_dict, result))

        self.verdict_var.set(f"Overall Verdict: {result['verdict']}")
        self.verdict_reason_var.set(result.get("verdictReason", ""))
        self.verdict_label.configure(foreground=verdict_label_color(result["verdict"]))
        _set_verdict_breakdown_text(self.verdict_breakdown_text, result.get("verdictBreakdown", []))

        populate_checks(self.tree, result["checks"])
        populate_recommendations(self.recommendations_frame, build_column_recommendations(result))
        populate_notes(self.notes_frame, build_column_notes(result))

        # Capacity Review: concrete + steel contributions that sum to the
        # loadCapacity check's "provided" figure -- read straight off the
        # check's breakdown (column_design._run_column_checks) rather than
        # recomputed here, so this can never drift from the actual numbers
        # the check used. Sprint 2.2 adds the Capacity Composition
        # percentage split (each contribution / total capacity) alongside
        # the raw kN figures -- the same numbers, just easier to read at a
        # glance than two standalone kN values.
        lc = result["checks"]["loadCapacity"]
        bd = lc.get("breakdown", {})
        concrete_contribution = bd.get("concreteContribution", 0)
        steel_contribution = bd.get("steelContribution", 0)
        total_capacity = lc["provided"]
        concrete_pct = (concrete_contribution / total_capacity * 100) if total_capacity else 0
        steel_pct = (steel_contribution / total_capacity * 100) if total_capacity else 0
        util = result.get("loadUtilization", {})
        # Sprint 4A: Classification (5-band) and Reserve Capacity in kN
        # alongside the existing percentage -- column_design already
        # computes both (_classify_capacity_utilization, reserveCapacity),
        # this is pure narration. Reserve Capacity is shown as a deficit
        # when negative (demand exceeds capacity), matching the same
        # UNSAFE condition the loadCapacity check itself flags.
        reserve = util.get("reserveCapacity")
        if reserve is None:
            reserve_line = ""
        elif reserve >= 0:
            reserve_line = f"Reserve Capacity        = {reserve:.0f} kN\n"
        else:
            reserve_line = f"Capacity Deficit         = {-reserve:.0f} kN\n"
        util_ratio_text = f"{util['ratio'] * 100:.1f}%" if util.get("ratio") is not None else "N/A"
        capacity_text = (
            f"Factored Load (Pu)       = {lc['required']:.0f} kN\n\n"
            f"Concrete Contribution    = {concrete_contribution:.0f} kN\n"
            f"  (0.4 \u00d7 fck \u00d7 Ag, permissible stress = {bd.get('permissibleConcreteStress', 0):.1f} N/mm\u00b2)\n"
            f"Steel Contribution       = {steel_contribution:.0f} kN\n"
            f"  (0.67 \u00d7 fy \u00d7 Ast,provided)\n"
        )
        enhancement = bd.get("spiralEnhancementFactor", 1.0)
        if enhancement and enhancement > 1.0:
            capacity_text += (
                f"\nSpiral Enhancement (IS 456 Cl. 39.4) = \u00d7{enhancement:.2f}\n"
                f"  (helix volume ratio satisfies Cl. 39.4.1)\n"
            )
        capacity_text += (
            f"\nTotal Capacity           = {total_capacity:.0f} kN\n"
            f"Status                   = {lc['status']}\n\n"
            f"Capacity Composition\n"
            f"  Concrete : {concrete_pct:.1f}%\n"
            f"  Steel    : {steel_pct:.1f}%\n\n"
            f"Capacity Utilization     = {util_ratio_text}\n"
            f"Classification           = {util.get('classification', 'N/A')}\n"
            f"{reserve_line}"
        )
        self.capacity_review_section.set_text(capacity_text.rstrip("\n"))

        # Reinforcement Review: full Ast picture, including
        # barsRequiredForDemand -- the bar count the TRUE structural
        # demand calls for (astRequired), separate from numBars (sized
        # off the capped astProvided). When the column is UNSAFE on
        # capacity/steel, these two counts diverge sharply and that gap
        # is itself the clearest explanation of why.
        reinforcement_text = (
            f"Ast Required   = {result['astRequired']:.0f} mm\u00b2\n"
            f"Ast Minimum    = {result['astMin']:.0f} mm\u00b2\n"
            f"Ast Maximum    = {result['astMax']:.0f} mm\u00b2\n"
            f"Ast Provided   = {result['astProvided']:.0f} mm\u00b2\n\n"
            f"Bars Provided  = {result['numBars']}-{result['barArrangement']['diameter']:.0f}mm\n"
        )
        if result["barsRequiredForDemand"] > result["numBars"]:
            shortfall = result["astRequired"] - result["astProvided"]
            reinforcement_text += (
                f"Bars Required for True Demand = {result['barsRequiredForDemand']}-"
                f"{result['barArrangement']['diameter']:.0f}mm\n"
                f"Shortfall (Ast)                = {shortfall:.0f} mm\u00b2\n"
            )
        reinforcement_status = next(
            (row["status"] for row in result.get("verdictBreakdown", []) if row["label"] == "Reinforcement"),
            "N/A",
        )
        # Reinforcement Efficiency (Sprint 2.2, banded Sprint 4A): Ast
        # Required / Ast Provided as a percentage, the plain-English
        # reason Provided exceeds Required when it's the code minimum
        # doing the sizing rather than the load, and now a 4-band
        # classification (Low/Moderate/Good/Excellent) -- all read
        # straight off result["reinforcementEfficiency"]
        # (column_design._classify_reinforcement_efficiency) rather than
        # recomputed here, so this can never drift from the engineering
        # layer's numbers.
        reff = result.get("reinforcementEfficiency", {})
        efficiency = reff.get("ratio", 0)
        governing_note = (
            "\nGoverning by minimum steel requirement"
            if reff.get("governingByMinimumSteel") else ""
        )
        reinforcement_text += (
            f"\nSteel Percentage = {result['steelPercent']:.2f}%\n"
            f"Status           = {reinforcement_status}\n\n"
            f"Reinforcement Efficiency\n"
            f"  Required       = {result['astRequired']:.0f} mm\u00b2\n"
            f"  Provided       = {result['astProvided']:.0f} mm\u00b2\n"
            f"  Efficiency     = {efficiency:.0f}%\n"
            f"  Classification = {reff.get('classification', 'N/A')}"
            f"{governing_note}\n"
        )
        self.reinforcement_review_section.set_text(reinforcement_text.rstrip("\n"))

        # Bar Fit Review (Sprint 2.2): the geometric clear-spacing check
        # behind both the Design Summary card's Bar Fit row and the
        # upgraded barArrangementFeasibility check -- read straight off
        # result["barFit"] (column_design._compute_bar_fit), no
        # recalculation here.
        bf = result.get("barFit", {})
        perimeter_note = (
            "(measured through bar centres, inside cover + spiral)"
            if input_dict.get("columnType") == "spiral"
            else "(measured through bar centres, inside cover + ties)"
        )
        bar_fit_text = (
            f"Bars Provided            = {bf.get('numBars', 0)}-{bf.get('barDiameter', 0):.0f} mm\n\n"
            f"Available perimeter      = {bf.get('perimeter', 0):.0f} mm\n"
            f"  {perimeter_note}\n"
            f"Minimum clear spacing    = {bf.get('minClearSpacing', 0):.0f} mm\n"
            f"  (IS 456 Cl. 26.3.2: max(bar dia, 25 mm, aggregate size + 5 mm))\n"
            f"Available clear spacing  = {bf.get('availableClearSpacing', 0):.0f} mm\n\n"
            f"Status = {bf.get('status', 'N/A')}\n\n"
            f"Constructability = {bf.get('constructabilityRating', 'N/A')}"
            f" (score {bf.get('constructabilityScore', 0):.0f}/100)\n"
            f"  (bar count + symmetry + clear-spacing congestion --\n"
            f"   see Design Summary card)"
        )
        bar_fit_check = result.get("checks", {}).get("barArrangementFeasibility", {})
        if bar_fit_check.get("note"):
            bar_fit_text += f"\n\n{bar_fit_check['note']}"
        self.bar_fit_review_section.set_text(
            bar_fit_text, color=_BAR_FIT_COLORS.get(bf.get("status"))
        )

        # Bar Arrangement Optimizer (Sprint 3.0): read straight off
        # result["barArrangementOptimizer"] (column_design.select_column_bars)
        # -- no ranking/scoring logic here, pure rendering of the already-
        # ranked candidate list.
        optimizer = result.get("barArrangementOptimizer", {})
        recommended = optimizer.get("recommended")
        alternatives = optimizer.get("alternatives", [])
        if recommended:
            optimizer_text = (
                f"\u2713 Recommended: {recommended['numBars']}-{recommended['barDiameter']:.0f} mm\n"
                f"  Ast Provided = {recommended['astProvided']:.0f} mm\u00b2  "
                f"(Steel Efficiency = {recommended['steelEfficiency'] * 100:.1f}%)\n"
                f"  Bar Fit = {recommended['fit']['status']}\n\n"
                "Alternatives:\n"
            )
            # Skip the recommended candidate to avoid the duplicate entry
            # (the backend puts recommended as alternatives[0] too, so
            # printing both gives "#1 4-12 mm (recommended)" right under
            # "✓ Recommended: 4-12 mm"). Number alternatives starting at 1.
            non_recommended = [c for c in alternatives if c is not recommended]
            for i, cand in enumerate(non_recommended, start=1):
                optimizer_text += (
                    f"\n#{i}  {cand['numBars']}-{cand['barDiameter']:.0f} mm\n"
                    f"     Steel Efficiency = {cand['steelEfficiency'] * 100:.1f}%\n"
                    f"     Bar Fit = {cand['fit']['status']}\n"
                    f"     Score = {cand['score']:.0f}/100\n"
                )
            if not non_recommended:
                optimizer_text += "\n(No other alternatives available for this section.)\n"
        else:
            optimizer_text = "No candidates could be generated for this section."
        self.bar_optimizer_section.set_text(optimizer_text.rstrip("\n"))

        # Optimization Advisor (Sprint 4B): read straight off
        # result["optimizationAdvisor"] (column_design.build_optimization_advisor)
        # via build_optimization_advisor_text -- no branch dispatch or
        # trial-section logic here, pure text formatting of an already-
        # computed dict. The returned color (None for the load_capacity/
        # balanced branches, since those don't centre on one verdict)
        # falls back to the default label color.
        advisor_text, advisor_verdict = build_optimization_advisor_text(
            result.get("optimizationAdvisor", {"branch": "balanced"})
        )
        self.optimization_advisor_section.set_text(
            advisor_text,
            color=verdict_label_color(advisor_verdict) if advisor_verdict else None,
        )


class FootingTab(ttk.Frame):
    """Footing Design tab.

    Foundation Sprint additions on top of the original plain-table UI:

      F1A  8-check framework  (Capacity / Reinforcement / Detailing)
      F1B  Three-category verdict breakdown card  (SAFE / DETAILING REQUIRED / UNSAFE)
      F1C  Utilization percentages + Criticality Ranking table
      F0   Criticality ranking bug fix (developmentLength utilization direction)
      F2   Design Driver row on the Design Summary card
      F3   Capacity Classification on every Criticality Ranking row
      F4   Reinforcement Efficiency row on the Design Summary card
      F5   Engineering Notes panel
      F6   Recommendations Engine
      F7A  Reinforcement Optimizer (existing engine, wired into Footing)

    Phase 9 additions:
      P9.1 Footing Design Summary Card  (build_footing_summary_card_rows)
      P9.2 Criticality Ranking — governing check callout already in F1C
      P9.3 Engineering Notes — constructability, spacing notes (build_footing_notes)
      P9.4 Recommendations — bearing/punching/flexure/devlength (build_footing_recommendations)
      P9.5 PDF Report Export — full engineer-facing printable report

    Layout (top → bottom in the scrollable results panel):
      Row 0  Design Summary card        (P9.1 — size, material, 3 utilizations, verdict, governing check)
      Row 1  Overall Verdict label
      Row 2  Verdict reason
      Row 3  Verdict Breakdown text     (Capacity / Reinforcement / Detailing)
      Row 4  Criticality Ranking table  (P9.2 — checks ranked by utilization)
      Row 5  Design Checks table        (all 8 checks, full Required/Provided/Status)
      Row 6  Recommendations label
      Row 7  Recommendations            (P9.4 — actionable cards for flagged checks)
      Row 8  Engineering Notes label
      Row 9  Engineering Notes          (P9.3 — plain observations)
      Row 10 Reinforcement Optimizer    (F7A — collapsed by default)
      Row 11 Size Advisor               (F8.1+F8.2 — classification + advisory)
      Row 12 Alternative Configurations (F8.4+F8.5 — verified alternatives + ranking)
      Row 13 PDF Export button          (P9.5 — generate full PDF report)
    """

    def __init__(self, parent):
        super().__init__(parent, padding=PAD)
        # UI Modernization Sprint: fixed-width input column, same as Beam.
        self.columnconfigure(0, weight=0, minsize=theme.INPUT_PANEL_WIDTH)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # ── Input form ────────────────────────────────────────────────────
        form = ttk.LabelFrame(self, text="Footing Inputs (isolated square footing)", padding=PAD)
        form.grid(row=0, column=0, sticky="nsew", padx=PAD, pady=PAD)

        self.sbc      = labeled_entry(form, 1, "Safe bearing capacity (N/mm²)", 0.15)
        self.fck      = labeled_combo(form, 2, "Concrete grade fck", VALID_CONCRETE_GRADES, 25)
        self.fy       = labeled_combo(form, 3, "Steel grade fy", VALID_STEEL_GRADES, 415)
        self.cover    = labeled_entry(form, 4, "Nominal cover (mm)", 50)
        self.bar_dia  = labeled_combo(form, 5, "Bar dia (mm)", VALID_BAR_DIAMETERS, 12)
        self.column_b = labeled_entry(form, 6, "Column width (mm)", 300)
        self.column_d = labeled_entry(form, 7, "Column depth (mm)", 300)

        # ── Loading section (IS 456-compliant two-load model) ─────────────
        load_frame = ttk.LabelFrame(form, text="Loading", padding=(6, 4))
        load_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        load_frame.columnconfigure(1, weight=1)

        ttk.Label(load_frame, text="Service load (kN)").grid(
            row=0, column=0, sticky="w", padx=(0, 8))
        self.service_load = ttk.Entry(load_frame, width=12)
        self.service_load.insert(0, "533")
        self.service_load.grid(row=0, column=1, sticky="ew")

        ttk.Label(load_frame, text="Ultimate load (kN)").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=(4, 0))
        self.ultimate_load = ttk.Entry(load_frame, width=12)
        self.ultimate_load.insert(0, "800")
        self.ultimate_load.grid(row=1, column=1, sticky="ew", pady=(4, 0))

        # Self-weight row (Mode A)
        sw_row = ttk.Frame(load_frame)
        sw_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        ttk.Label(sw_row, text="Self-weight allowance (%)").pack(side="left")
        self.self_weight_pct = ttk.Entry(sw_row, width=6)
        self.self_weight_pct.insert(0, "10")
        self.self_weight_pct.pack(side="left", padx=(6, 0))
        ttk.Label(sw_row, text="  of service column load",
                  foreground="#64748b", font=theme.FONT_SMALL).pack(side="left")

        # Mode B checkbox
        self._service_includes_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            load_frame,
            text="Service load already includes footing/soil self-weight",
            variable=self._service_includes_var,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # Estimate toggle: auto-fill service from ultimate ÷ 1.5
        self._estimate_service_var = tk.BooleanVar(value=False)
        est_cb = ttk.Checkbutton(
            load_frame,
            text="Estimate service load from ultimate (÷ 1.5)  ⚠ advisory only",
            variable=self._estimate_service_var,
            command=self._on_estimate_toggle,
        )
        est_cb.grid(row=4, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self._service_load_advisory = ttk.Label(
            load_frame,
            text="ⓘ  Footing will be sized from estimated service load (Pu ÷ 1.5). "
                 "For IS 456-compliant results, enter service load directly.",
            foreground="#b45309", font=theme.FONT_SMALL, wraplength=280,
        )
        # shown/hidden by toggle

        #ttk.Button(form, text="Design Footing", command=self.on_design).grid(
        #    row=8, column=0, columnspan=2, pady=(10, 0), sticky="ew"
        #)

        design_btn = tk.Button(
     form,
     text="Design Footing",
     command=self.on_design,
     bg="#43568A",
     fg="white",
     activebackground="#374872",
     activeforeground="white",
     font=theme.FONT_CARD,
     relief="flat",
     bd=0,
     padx=16,
     pady=8,
     cursor="hand2",
    )

        design_btn.grid(
     row=8,
     column=0,
     columnspan=2,
     pady=(10, 0),
     sticky="ew",
    )

        # ── Scrollable results panel ──────────────────────────────────────
        results, ri = make_scrollable_results_panel(self, "Results")
        ri.columnconfigure(0, weight=1)

        # Row 0 — Design Dimensions summary card
        summary_frame = ttk.LabelFrame(ri, text="Design Summary", padding=PAD)
        summary_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        summary_frame.columnconfigure(1, weight=1)
        self._summary_frame = summary_frame

        # Row 1 — Overall verdict
        self.verdict_var   = tk.StringVar(value="")
        self.verdict_label = ttk.Label(ri, textvariable=self.verdict_var,
                                       font=theme.FONT_VERDICT)
        self.verdict_label.grid(row=1, column=0, sticky="w", pady=(4, 2))

        self.verdict_reason_var = tk.StringVar(value="")
        ttk.Label(ri, textvariable=self.verdict_reason_var,
                  font=theme.FONT_BODY, foreground=theme.TEXT_SECONDARY,
                  wraplength=660).grid(row=2, column=0, sticky="w", pady=(0, 6))

        # Row 3 — Verdict breakdown (Capacity / Reinforcement / Detailing)
        bd_frame = ttk.LabelFrame(ri, text="Verdict Breakdown", padding=PAD)
        bd_frame.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        self.verdict_breakdown_text = tk.Text(
            bd_frame, height=3, state="disabled",
            font=theme.FONT_SMALL, relief="flat", borderwidth=0,
            background="white",
        )
        self.verdict_breakdown_text.tag_configure("safe",     foreground="#15803d")
        self.verdict_breakdown_text.tag_configure("detailing",foreground="#b45309")
        self.verdict_breakdown_text.tag_configure("unsafe",   foreground="#b91c1c")
        self.verdict_breakdown_text.tag_configure("neutral",  foreground="#6b7280")
        self.verdict_breakdown_text.pack(fill="x")

        # Row 4 — Criticality Ranking table
        rank_frame = ttk.LabelFrame(ri, text="Criticality Ranking (highest utilization first)", padding=PAD)
        rank_frame.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        rank_frame.columnconfigure(0, weight=1)
        rank_cols = ("rank_check", "rank_util", "rank_status")
        self.rank_tree = ttk.Treeview(rank_frame, columns=rank_cols,
                                       show="headings", height=8)
        self.rank_tree.heading("rank_check",  text="Check")
        self.rank_tree.heading("rank_util",   text="Utilization")
        self.rank_tree.heading("rank_status", text="Status")
        self.rank_tree.column("rank_check",  width=240, anchor="w", stretch=True)
        self.rank_tree.column("rank_util",   width=110, anchor="e", stretch=False)
        self.rank_tree.column("rank_status", width=170, anchor="center",
                               minwidth=170, stretch=False)
        self.rank_tree.tag_configure("SAFE",             foreground="#15803d", background="#f0fdf4")
        self.rank_tree.tag_configure("UNSAFE",           foreground="#b91c1c", background="#fef2f2")
        self.rank_tree.tag_configure("DETAILING REQUIRED", foreground="#b45309", background="#fffbeb")
        self.rank_tree.grid(row=0, column=0, sticky="nsew")

        # Row 5 — Full Design Checks table
        checks_frame = ttk.LabelFrame(ri, text="Design Checks (IS 456:2000)", padding=PAD)
        checks_frame.grid(row=5, column=0, sticky="nsew", pady=(0, 6))
        checks_frame.columnconfigure(0, weight=1)
        self.tree = make_results_tree(checks_frame)
        self.tree.grid(row=0, column=0, sticky="nsew")

        # Row 6 — Recommendations (F6): actionable cards for any UNSAFE /
        # DETAILING REQUIRED check, same convention and renderer as
        # Beam/Slab/Column (build_footing_recommendations / populate_
        # recommendations). Always visible (shows "No outstanding
        # recommendations." when nothing is flagged). Placed before
        # Engineering Notes, same row order as every other tab.
        ttk.Label(ri, text="Recommendations", font=theme.FONT_SECTION).grid(
            row=6, column=0, sticky="w", pady=theme.SECTION_GAP
        )
        self.recommendations_frame = ttk.Frame(ri)
        self.recommendations_frame.grid(row=7, column=0, sticky="w", pady=(0, 10))

        # Row 8 — Engineering Notes (F5): plain observations on an
        # otherwise-passing design, same convention as Beam/Slab/Column
        # (build_footing_notes / populate_notes). Always visible.
        ttk.Label(ri, text="Engineering Notes", font=theme.FONT_SECTION).grid(
            row=8, column=0, sticky="w", pady=theme.SECTION_GAP
        )
        self.notes_frame = ttk.Frame(ri)
        self.notes_frame.grid(row=9, column=0, sticky="w")

        # Row 10 — Reinforcement Optimizer (F7A): ranked bar diameter/
        # spacing alternatives against this footing's governing Ast, read
        # straight off result["reinforcementOptimizer"] (footing_design.py,
        # which calls the existing reinforcement_optimizer.optimize_
        # reinforcement() unmodified -- see footing_design.py module
        # docstring). Collapsed by default, same convention as Column's
        # Bar Arrangement Optimizer section: useful detail, not something
        # that needs to compete with the verdict/checks for attention.
        self.optimizer_section = CollapsibleSection(ri, "Reinforcement Optimizer")
        self.optimizer_section.grid(row=10, column=0, sticky="w")

        # Row 11 — Footing Size Advisor (F8.1+F8.2): classification banner
        # (Overdesigned / Conservative / Efficient / Highly Utilized / Near Limit)
        # plus advisory messages derived from bearing utilization and steel
        # efficiency.  Advisory only -- no redesign.  Rendered with
        # populate_notes() since it produces the same (text, tag) list.
        self.size_advisor_section = CollapsibleSection(ri, "Footing Size Advisor")
        self.size_advisor_section.grid(row=11, column=0, sticky="w")

        # Row 12 — Alternative Configurations (F8.4+F8.5): sweep of verified
        # footing sizes ±400 mm around the current design, ranked by economy
        # (concrete volume), balance (utilization harmonic mean), and
        # performance (bearing utilization).  All entries are fully verified
        # by the same depth-iteration engine as the main design.
        self.alternatives_section = CollapsibleSection(ri, "Alternative Configurations (F8)")
        self.alternatives_section.grid(row=12, column=0, sticky="w")

        # Row 13 — PDF Report Export (P9.5): generates a complete engineer-
        # facing PDF report (Input Data / Design Summary / Checks / Criticality
        # Ranking / Notes / Recommendations / Alternatives).  Button is
        # disabled until a design has been run (self._last_result guards this).
        # Placed at the bottom so it doesn't compete for attention with the
        # structural results above; the report is the deliverable, not the UI.
        pdf_frame = ttk.Frame(ri)
        pdf_frame.grid(row=13, column=0, sticky="ew", pady=(10, 4))
        self._pdf_btn = ttk.Button(
            pdf_frame, text="Export PDF Report (P9.5)",
            command=self.on_export_pdf, state="disabled",
        )
        self._pdf_btn.pack(side="left")
        ttk.Label(
            pdf_frame,
            text="  Export a complete engineer-facing design report as PDF.",
            foreground="#64748b", font=theme.FONT_SMALL,
        ).pack(side="left")

        # Store last successful design for PDF export
        self._last_input_dict = None
        self._last_result     = None
        self._last_alt_data   = None

    # ── Estimate toggle helper ─────────────────────────────────────────────
    def _on_estimate_toggle(self):
        if self._estimate_service_var.get():
            # Lock service field, show advisory, auto-populate from ultimate
            self.service_load.config(state="disabled")
            self._service_load_advisory.grid(
                row=5, column=0, columnspan=2, sticky="w", pady=(2, 0))
            self._sync_estimated_service()
        else:
            self.service_load.config(state="normal")
            self._service_load_advisory.grid_forget()

    def _sync_estimated_service(self):
        """Fill service field with ultimate ÷ 1.5 when estimate mode is on."""
        if not self._estimate_service_var.get():
            return
        try:
            ult = float(self.ultimate_load.get())
            self.service_load.config(state="normal")
            self.service_load.delete(0, "end")
            self.service_load.insert(0, f"{ult / 1.5:.1f}")
            self.service_load.config(state="disabled")
        except ValueError:
            pass

    # ── Event handler ─────────────────────────────────────────────────────
    def on_design(self):
        try:
            service_load = parse_float(self.service_load,   "Service load")
            ultimate_load = parse_float(self.ultimate_load, "Ultimate load")
            input_dict = {
                "serviceLoad":     service_load,
                "ultimateLoad":    ultimate_load,
                "selfWeightPct":   parse_float(self.self_weight_pct, "Self-weight %"),
                "serviceIncludes": self._service_includes_var.get(),
                "sbc":     parse_float(self.sbc,      "SBC"),
                "fck":     parse_int  (self.fck,      "fck"),
                "fy":      parse_int  (self.fy,       "fy"),
                "cover":   parse_float(self.cover,    "Cover"),
                "barDia":  parse_int  (self.bar_dia,  "Bar dia"),
                "columnB": parse_float(self.column_b, "Column width"),
                "columnD": parse_float(self.column_d, "Column depth"),
            }
            result = design_footing(input_dict)
        except ValueError as exc:
            messagebox.showerror("Input / Validation Error", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Calculation Error", f"Unexpected error: {exc}")
            return

        # Surface amber advisory if legacy or estimate mode was used
        advisory = result.get("loads", {}).get("advisory")
        if advisory:
            pass  # Advisory is rendered in the Design Summary card below

        # ── Design Summary card ───────────────────────────────────────────
        bar_dia   = input_dict["barDia"]
        spacing   = result.get("spacing", 0)
        ast_req   = result["astRequired"]
        ast_prov  = result["astProvided"]
        efficiency = (ast_req / ast_prov * 100) if ast_prov else 0.0

        # F3: Bearing Pressure classification -- same 5-band scale as
        # Column's Capacity Utilization row (Overdesigned/Conservative/
        # Efficient/Highly Utilized/Near Limit), color-keyed the same way.
        bearing_util = result.get("utilization", {}).get("bearingPressure", {})
        bearing_ratio = bearing_util.get("ratio")
        bearing_text = f"{result['bearingPressure']:.4f} N/mm²"
        if bearing_ratio is not None:
            bearing_text = f"{bearing_text} ({bearing_util['classification']})"
        bearing_color = _utilization_color(bearing_ratio)

        # F4: Reinforcement Efficiency classification -- Low/Moderate/
        # Good/Excellent, "Governed by Minimum Steel" when the flexure
        # check's provided steel clamps to exactly the code minimum, or
        # (P9.11) "Minimum Steel Deficiency" when the minimumSteel check
        # has actually failed -- avoids showing an Excellent/Good band
        # next to an UNSAFE verdict driven by that same check.
        reinf = result.get("reinforcementEfficiency", {})
        if reinf.get("minimumSteelDeficient"):
            reinf_text = f"{efficiency:.1f}% (Minimum Steel Deficiency)"
        elif reinf.get("governingByMinimumSteel"):
            reinf_text = f"{efficiency:.1f}% (Governed by Minimum Steel)"
        else:
            reinf_text = f"{efficiency:.1f}% ({reinf.get('classification', 'N/A')})"

        # F2: Design Driver -- which single check is governing this
        # footing's design, narrated check-specifically (see
        # _footing_design_driver_text). Depends on F0's fix.
        driver_text = _footing_design_driver_text(result)

        # P9.1: use the extracted summary card builder so the PDF report
        # (P9.5) can call the same function and produce an identical layout.
        summary_rows = build_footing_summary_card_rows(input_dict, result)
        populate_kv_card(self._summary_frame, summary_rows)

        # ── Overall verdict ───────────────────────────────────────────────
        verdict = result["verdict"]
        self.verdict_var.set(f"Overall Verdict: {verdict}")
        self.verdict_label.configure(foreground=verdict_label_color(verdict))
        self.verdict_reason_var.set(result.get("verdictReason", ""))

        # ── Verdict breakdown ─────────────────────────────────────────────
        _set_verdict_breakdown_text(
            self.verdict_breakdown_text,
            result.get("verdictBreakdown", []),
        )

        # ── Criticality Ranking table (P9.2) ─────────────────────────────
        # Governing check (rank 1) gets an "← Governing" callout so
        # engineers immediately see what controls the design.
        for row in self.rank_tree.get_children():
            self.rank_tree.delete(row)
        for i, entry in enumerate(result.get("criticalityRanking", []), start=1):
            status = entry["status"]
            label = entry["label"]
            if i == 1:
                label = f"{label}  ← Governing"
            self.rank_tree.insert(
                "", "end",
                values=(
                    f"{i}. {label}",
                    entry["percent"],
                    status,
                ),
                tags=(status,),
            )

        # ── Full Design Checks table ──────────────────────────────────────
        populate_checks(self.tree, result["checks"])

        # ── Recommendations (F6) ────────────────────────────────────────────
        populate_recommendations(self.recommendations_frame, build_footing_recommendations(result))

        # ── Engineering Notes (F5) ──────────────────────────────────────────
        populate_notes(self.notes_frame, build_footing_notes(result))

        # ── Reinforcement Optimizer (F7A) ───────────────────────────────────
        # Pure rendering of result["reinforcementOptimizer"] -- see
        # footing_design.py (the search itself runs there, against the
        # existing optimize_reinforcement() engine) and
        # build_footing_optimizer_text (the formatting, here in main.py).
        self.optimizer_section.set_text(
            build_footing_optimizer_text(result.get("reinforcementOptimizer", {}))
        )

        # ── Footing Size Advisor (F8.1 + F8.2) ─────────────────────────────
        # Classification (Overdesigned / Conservative / Efficient / …) and
        # advisory messages derived from bearing utilization + steel
        # efficiency.  Formatted as plain text and displayed via set_text()
        # so it integrates naturally with the CollapsibleSection pattern.
        size_advisor_text = build_footing_size_advisor(result, input_dict)
        self.size_advisor_section.set_text(size_advisor_text if size_advisor_text else "No advisory data available.")

        # ── Alternative Configurations (F8.4 + F8.5) ────────────────────────
        # Sweep ±400 mm around the current plan size, run the full structural
        # check engine at each candidate, and rank by Economy / Balance /
        # Performance.  Computationally heavier than the rest of the tab
        # (up to 9 full design runs), so it runs after all other sections
        # have been populated.  Result is formatted by
        # build_footing_alternatives_text and displayed in a collapsed section
        # so it doesn't displace the summary or checks table.
        alt_data = generate_footing_alternatives(input_dict, result)
        self.alternatives_section.set_text(
            build_footing_alternatives_text(alt_data)
        )

        # ── P9.5: save state for PDF export and enable the button ────────────
        self._last_input_dict = input_dict
        self._last_result     = result
        self._last_alt_data   = alt_data
        self._pdf_btn.configure(state="normal")

    def on_export_pdf(self):
        """P9.5: prompt for save location and write the PDF report."""
        if not self._last_result:
            messagebox.showinfo("No Design", "Run a footing design first.")
            return

        if not _pdf_try_import():
            messagebox.showerror(
                "reportlab not found",
                "The reportlab library is required for PDF export.\n"
                "Install it with:  pip install reportlab",
            )
            return

        filepath = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
            title="Save Footing Design Report",
            initialfile="footing_design_report.pdf",
        )
        if not filepath:
            return  # user cancelled

        try:
            generate_footing_pdf_report(
                self._last_input_dict,
                self._last_result,
                self._last_alt_data,
                filepath,
            )
            messagebox.showinfo(
                "Report Exported",
                f"PDF report saved to:\n{filepath}",
            )
        except Exception as exc:
            messagebox.showerror("Export Error", f"Could not write PDF:\n{exc}")


class OptimizerTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=PAD)
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

        form = ttk.LabelFrame(self, text="Reinforcement Optimizer", padding=PAD)
        form.grid(row=0, column=0, sticky="nsew", padx=PAD, pady=PAD)

        self.ast_req = labeled_entry(form, 0, "Required steel area Ast (mm2)", 1500)
        self.max_spacing = labeled_entry(form, 1, "Max bar spacing (mm)", 200)
        self.width = labeled_entry(form, 2, "Member width (m)", 0.3)

        #ttk.Button(form, text="Find Best Bar Combinations", command=self.on_optimize).grid(
        #    row=3, column=0, columnspan=2, pady=(10, 0), sticky="ew"
        #)

        optimize_btn = tk.Button(
        form,
        text="Find Best Bar Combinations",
        command=self.on_optimize,
        bg="#43568A",
        fg="white",
        activebackground="#374872",
        activeforeground="white",
        font=theme.FONT_CARD,
        relief="flat",
        bd=0,
        padx=16,
        pady=8,
        cursor="hand2",
        )

        optimize_btn.grid(
        row=3,
        column=0,
        columnspan=2,
        pady=(10, 0),
        sticky="ew",
        )

        results = ttk.LabelFrame(self, text="Top Combinations", padding=PAD)
        results.grid(row=0, column=1, sticky="nsew", padx=PAD, pady=PAD)
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1)

        columns = ("count_dia", "total_area", "spacing", "note")
        self.tree = ttk.Treeview(results, columns=columns, show="headings", height=12)
        self.tree.heading("count_dia", text="Bars")
        self.tree.heading("total_area", text="Total Area (mm2)")
        self.tree.heading("spacing", text="Spacing (mm c/c)")
        self.tree.heading("note", text="Note")
        self.tree.column("count_dia", width=80, anchor="center")
        self.tree.column("total_area", width=120, anchor="e")
        self.tree.column("spacing", width=120, anchor="e")
        self.tree.column("note", width=160, anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.tag_configure("OPTIMAL", foreground="#15803d", font=theme.FONT_BODY_BOLD)
        # F7B: near-miss (Pool B / inadequate) rows get their own tag --
        # amber, not green, and never bold like OPTIMAL -- so a candidate
        # that's short of the required area can never read, at a glance,
        # like the recommendation.
        self.tree.tag_configure("NEAR_MISS", foreground="#b45309")

    def on_optimize(self):
        try:
            ast_required = parse_float(self.ast_req, "Ast required")
            max_spacing = parse_float(self.max_spacing, "Max spacing")
            width = parse_float(self.width, "Width")
            result = optimize_reinforcement(ast_required, max_spacing, width)
        except ValueError as exc:
            messagebox.showerror("Input Error", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Calculation Error", f"Unexpected error: {exc}")
            return

        for row in self.tree.get_children():
            self.tree.delete(row)

        adequate = result.get("combinations", result.get("adequate", []))
        inadequate = result.get("inadequate", [])

        if not adequate and not inadequate:
            messagebox.showinfo("No Results", "No bar combination satisfies the given constraints.")
            return

        # F7B: Pool A (adequate, can include the recommended/OPTIMAL row)
        # always renders first; Pool B (inadequate near-misses) renders
        # after, tagged NEAR_MISS and labeled with its shortfall so it's
        # never mistaken for an alternative recommendation -- same
        # adequate/inadequate split and "recommended is always
        # code-compliant" guarantee as Footing's reinforcementOptimizer
        # integration.
        for combo in adequate:
            tags = ("OPTIMAL",) if combo["isOptimal"] else ()
            self.tree.insert(
                "", "end",
                values=(
                    f"{combo['count']}-Y{combo['diameter']}",
                    f"{combo['totalArea']:.1f}",
                    f"{combo['spacing']:.0f}",
                    combo.get("reason", ""),
                ),
                tags=tags,
            )
        for combo in inadequate[:3]:
            shortfall = combo.get("shortfall", ast_required - combo["totalArea"])
            self.tree.insert(
                "", "end",
                values=(
                    f"{combo['count']}-Y{combo['diameter']}",
                    f"{combo['totalArea']:.1f}",
                    f"{combo['spacing']:.0f}",
                    f"Near Miss \u2013 short by {shortfall:.0f} mm\u00b2",
                ),
                tags=("NEAR_MISS",),
            )
        if not adequate:
            messagebox.showinfo(
                "No Adequate Combination",
                "No bar combination within the search space reaches the required area "
                "while respecting the spacing limit. The closest options are shown above, "
                "marked Near Miss -- none of them are code-compliant as shown.",
            )


class RCDesignApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title(APP_TITLE)
        self.geometry("1380x760")
        self.minsize(1100, 620)

        style = ttk.Style(self)
        # UI Modernization Sprint -- Hybrid Redesign, Stage 1.
        #
        # 'vista' (Windows' native ttk theme) draws Button/Labelframe/
        # Notebook.Tab/Treeview.Heading chrome through UxTheme and SILENTLY
        # IGNORES most ttk.Style background/foreground/bordercolor
        # overrides on those elements -- this is the exact reason
        # SlabTab's "Design Slab" button was already a raw tk.Button with
        # hardcoded bg="#43568a" instead of a ttk.Button style (a ttk
        # Accent.TButton style would render as a plain native grey button
        # under 'vista', accent color and all). Reaching the target
        # mockup's blue accent / white bordered cards / highlighted tab
        # requires a theme that actually honours style.configure() calls,
        # so 'clam' -- a full Tcl-drawn theme -- is now tried FIRST. This
        # is a deliberate, visible trade-off: every widget in the app
        # (comboboxes, scrollbars, checkbuttons, not just the styled
        # elements below) switches from Windows-native chrome to clam's
        # flatter rendering. 'vista' remains in the fallback chain for
        # completeness, not as the preferred choice.
        for candidate in ("clam", "vista", "default"):
            try:
                style.theme_use(candidate)
                break
            except tk.TclError:
                continue

        # --- One design language, set once, inherited everywhere --------
        # ui/theme.py is the single source of truth for every font AND
        # (as of this sprint) every chrome color used in the app. Widgets
        # that do NOT pass an explicit font=/style= inherit these defaults
        # instead of whatever the Tk platform default happened to be.
        # Widgets that DO need a different size/role (verdict headline,
        # card titles, section headers, KPI chips) still set font=/style=
        # explicitly, always sourced from ui/theme.py.
        #
        # Background is uniform white (theme.CARD_BG) everywhere, rather
        # than a two-tone grey-page/white-card scheme like the target
        # mockup's #F8F9FA-behind-white-cards look. A two-tone scheme in
        # ttk requires every single Label/Frame placed *inside* a card to
        # opt into a "this widget's parent is a white card" style one at a
        # time (labeled_entry, populate_kv_card, populate_recommendations,
        # populate_notes, CollapsibleSection, ... dozens of call sites
        # across ui/widgets.py, all five tabs) -- done partially, it
        # produces visible grey boxes behind labels that were missed. A
        # single background color sidesteps that risk entirely; card
        # boundaries are instead delineated by TLabelframe's 1px border
        # below. theme.PAGE_BG is kept as a token for small nested
        # surfaces (KPI chips) that intentionally want to read as "sitting
        # inside" a white card -- see widgets.populate_kpi_row.
        self.configure(background=theme.CARD_BG)
        style.configure(".", background=theme.CARD_BG, font=theme.FONT_BODY)
        style.configure("TFrame", background=theme.CARD_BG)
        style.configure("TLabel", background=theme.CARD_BG, font=theme.FONT_BODY)
        style.configure("TEntry", font=theme.FONT_BODY)
        style.configure("TCombobox", font=theme.FONT_BODY)
        style.configure("TCheckbutton", background=theme.CARD_BG, font=theme.FONT_BODY)
        style.configure(
            "Treeview", font=theme.FONT_BODY, rowheight=24,
            background=theme.CARD_BG, fieldbackground=theme.CARD_BG,
        )
        style.configure(
            "Treeview.Heading", font=theme.FONT_BODY_BOLD,
            background=theme.ACCENT, foreground="white",
        )
        style.map("Treeview.Heading", background=[("active", theme.ACCENT_DARK)])

        # Card container: every ttk.LabelFrame in the app (each tab's
        # input form, the scrollable Results panel, the Design Summary
        # sub-frame) becomes a white card with a light border and an
        # accent-colored title -- the visual role the target mockup's
        # white panels play, without introducing a new widget type or
        # touching any tab's layout code.
        style.configure(
            "TLabelframe",
            background=theme.CARD_BG,
            bordercolor=theme.CARD_BORDER,
            borderwidth=1,
            relief="solid",
        )
        style.configure(
            "TLabelframe.Label",
            background=theme.CARD_BG,
            foreground=theme.ACCENT_DARK,
            font=theme.FONT_CARD,
        )

        # Modern notebook tabs -- icon+text (see notebook.add(..., text=)
        # below), accent-tinted background and text when selected, in
        # place of the OS-default grey selected-tab look.
        style.configure("TNotebook", background=theme.CARD_BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            font=theme.FONT_CARD,
            padding=(18, 10),
            background=theme.CARD_BG,
            foreground=theme.TEXT_SECONDARY,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", theme.ACCENT_SOFT)],
            foreground=[("selected", theme.ACCENT_DARK)],
        )

        style.configure(
            "TButton",
            font=theme.FONT_CARD,
            padding=(12, 6)
        )

        # Primary action button ("Design Slab" / "Design Beam" / etc.).
        # Kept as a *style*, not a hardcoded tk.Button like SlabTab's
        # current one -- now that 'clam' is the active theme, ttk.Button
        # honours these colors, so every tab can share one definition
        # instead of five hand-rolled copies with drifting hex values.
        style.configure(
            "Accent.TButton",
            background=theme.ACCENT,
            foreground="white",
            font=theme.FONT_CARD,
            padding=(12, 8),
            borderwidth=0,
            focusthickness=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", theme.ACCENT_DARK), ("pressed", theme.ACCENT_DARK)],
            foreground=[("disabled", "#cbd5e1")],
        )

        # KPI chip mini-cards (Design Summary row) -- a light-tinted
        # surface nested inside the white Design Summary card, so it
        # reads as a distinct "chip" rather than disappearing into the
        # card behind it. See widgets.populate_kpi_row.
        style.configure(
            "Chip.TFrame",
            background=theme.PAGE_BG,
            bordercolor=theme.CARD_BORDER,
            borderwidth=1,
            relief="solid",
        )
        style.configure(
            "ChipIcon.TLabel", background=theme.PAGE_BG,
            foreground=theme.ACCENT, font=(theme.FONT_FAMILY, 14),
        )
        style.configure(
            "ChipValue.TLabel", background=theme.PAGE_BG, font=theme.FONT_CARD,
        )
        style.configure(
            "ChipLabel.TLabel", background=theme.PAGE_BG,
            font=theme.FONT_SMALL, foreground=theme.TEXT_MUTED,
        )

        # Hero placeholder box (verdict card before a design has run) --
        # the light-blue rounded prompt box in the target mockup.
        style.configure(
            "Hero.TFrame",
            background=theme.ACCENT_SOFT,
            bordercolor="#bfdbfe",
            borderwidth=1,
            relief="solid",
        )
        style.configure(
            "Hero.TLabel", background=theme.ACCENT_SOFT, font=theme.FONT_BODY,
            foreground=theme.TEXT_SECONDARY,
        )
        style.configure(
            "HeroTitle.TLabel", background=theme.ACCENT_SOFT, font=theme.FONT_CARD,
            foreground=theme.TEXT_PRIMARY,
        )

        # ------------------------------------------------------------------
        # Header
        # ------------------------------------------------------------------
        header = ttk.Frame(self, padding=(16, 12, 16, 8))
        header.pack(fill="x")

        title = ttk.Frame(header)
        title.pack(side="left")

        ttk.Label(
            title,
            text="RC Design Suite",
            font=theme.FONT_PAGE_TITLE,
        ).pack(anchor="w")

        ttk.Label(
            title,
            text="Reinforced Concrete Design • IS 456:2000",
            font=theme.FONT_BODY,
            foreground=theme.TEXT_MUTED,
        ).pack(anchor="w")

        # ------------------------------------------------------------------
        # Main notebook
        # ------------------------------------------------------------------
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=PAD, pady=PAD)

        notebook.add(SlabTab(notebook), text="🧱 Slab")
        notebook.add(BeamTab(notebook), text="🏗 Beam")
        notebook.add(ColumnTab(notebook), text="🏛 Column")
        notebook.add(FootingTab(notebook), text="📐 Footing")
        notebook.add(OptimizerTab(notebook), text="📊 Optimizer")
        # ------------------------------------------------------------------
        # Footer
        # ------------------------------------------------------------------
        footer = ttk.Frame(self, padding=(12, 4))
        footer.pack(fill="x")
        ttk.Separator(footer, orient="horizontal").pack(fill="x", pady=(0, 4))
        ttk.Label(
        footer,
        text="IS 456:2000 • Educational / Engineering Assistance • Verify all results before construction",
        font=theme.FONT_SMALL,
        foreground="#7a7a7a",
        ).pack(anchor="center")


def main():
    app = RCDesignApp()
    app.mainloop()


if __name__ == "__main__":
    main()