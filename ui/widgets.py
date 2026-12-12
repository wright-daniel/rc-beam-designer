"""
ui/widgets.py
Reusable tkinter widget factories and grid-population helpers.
All Tkinter-touching code lives here so other ui/ modules stay
import-free of tkinter.
"""
import tkinter as tk
from tkinter import ttk
from .colors import _VERDICT_BREAKDOWN_ICONS, _BAR_FIT_COLORS
from . import theme
from .theme import (
    FONT_SECTION, FONT_CARD, FONT_BODY, FONT_BODY_BOLD, FONT_SMALL,
    FONT_SMALL_ITALIC, FONT_VERDICT, TEXT_SECONDARY, TEXT_MUTED,
    SPACE_XS, SPACE_SM, SPACE_MD, SPACE_LG, SPACE_XL,
    INPUT_LABEL_WIDTH, INPUT_ENTRY_WIDTH, INPUT_ROW_PADY,
)

# Standard padding for widgets built in this module. main.py defines its
# own module-level PAD = 8 for its own .grid()/.pack() calls, but that's a
# separate namespace ui/widgets.py never had access to (these factory
# functions were calling a bare `PAD` that was never imported, defined, or
# passed in -- a NameError on every single labeled_entry/labeled_combo/
# CollapsibleSection call). Defined here instead of importing PAD from
# main, since ui/ must stay independent of main.py (main.py imports FROM
# ui/, not the other way around). Value matches main.py's PAD so spacing
# stays visually consistent across the app.
PAD = 8


#: Long labels ("Span L (m, optional -- enables deflection check)") are
#: legitimately more than INPUT_LABEL_WIDTH characters -- ttk.Label's
#: `width` is only a MINIMUM, not a cap, so without a wraplength those
#: labels silently pushed the whole input column wider than
#: INPUT_PANEL_WIDTH. Wrapping them onto a second line instead keeps the
#: column's fixed width intact; label text stays fully readable either way.
_INPUT_LABEL_WRAPLENGTH = 165


def labeled_entry(parent, row, label, default="", width=None):
    """A single "Label | Entry" input row.

    `width` (entry width in characters) can still be overridden per call
    for the rare wide field, but every row gets the SAME label width and
    the SAME vertical padding regardless -- Master Refactoring Prompt,
    Input Panel: "Every row must have identical height. Every entry and
    combobox must have identical width. Align labels perfectly."
    """
    ttk.Label(
        parent,
        text=label,
        font=FONT_BODY,
        foreground=TEXT_SECONDARY,
        width=INPUT_LABEL_WIDTH,
        wraplength=_INPUT_LABEL_WRAPLENGTH,
        justify="left",
        anchor="w",
    ).grid(
        row=row,
        column=0,
        sticky="nw",
        padx=(6, 8),
        pady=INPUT_ROW_PADY,
    )

    var = tk.StringVar(value=str(default))

    entry = ttk.Entry(
        parent,
        textvariable=var,
        width=width if width is not None else INPUT_ENTRY_WIDTH,
        font=FONT_BODY,
    )

    entry.grid(
        row=row,
        column=1,
        sticky="nw",
        padx=(0, 6),
        pady=INPUT_ROW_PADY,
    )

    return var


def labeled_combo(parent, row, label, values, default=None, width=None):
    """A single "Label | Combobox" input row — same row-height/label-width
    discipline as labeled_entry (see its docstring)."""
    ttk.Label(
        parent,
        text=label,
        font=FONT_BODY,
        foreground=TEXT_SECONDARY,
        width=INPUT_LABEL_WIDTH,
        wraplength=_INPUT_LABEL_WRAPLENGTH,
        justify="left",
        anchor="w",
    ).grid(
        row=row,
        column=0,
        sticky="nw",
        padx=(6, 8),
        pady=INPUT_ROW_PADY,
    )

    var = tk.StringVar(
        value=str(default if default is not None else values[0])
    )

    combo = ttk.Combobox(
        parent,
        textvariable=var,
        values=[str(v) for v in values],
        width=width if width is not None else INPUT_ENTRY_WIDTH,
        state="readonly",
        font=FONT_BODY,
    )

    combo.grid(
        row=row,
        column=1,
        sticky="nw",
        padx=(0, 6),
        pady=INPUT_ROW_PADY,
    )

    return var


def parse_float(var, field_name):
    try:
        return float(var.get())
    except ValueError:
        raise ValueError(f"'{field_name}' must be a number (got: {var.get()!r})")


def parse_int(var, field_name):
    try:
        return int(float(var.get()))
    except ValueError:
        raise ValueError(f"'{field_name}' must be a whole number (got: {var.get()!r})")


def make_results_tree(parent):
    columns = ("check", "required", "provided", "status")
    tree = ttk.Treeview(parent, columns=columns, show="headings", height=10)
    tree.heading("check", text="Check")
    tree.heading("required", text="Required")
    tree.heading("provided", text="Provided")
    tree.heading("status", text="Status")
    # The table renders shortName (see populate_checks), not the long
    # clause-referenced name -- the long names like "Max Stirrup Spacing
    # (lesser of 0.75d or 300mm -- Cl. 26.5.1.5)" still exist on each check
    # dict (as "name") for a future detail/report view, but the dashboard
    # table is for fast scanning, not reading. With shortName, the real
    # worst case (measured against actual Tk font metrics, not estimated)
    # is "Eff. Depth (Compression)" at 175px; +~20px ttk cell padding rounds
    # to ~200px, so 220px gives Check breathing room without resurrecting
    # the old wall-of-text column. The freed space goes to Required/
    # Provided/Status so the whole table fits without horizontal scrolling
    # in the common case (Status -- "DETAILING REQUIRED" is the longest
    # status string -- stays fixed and is never allowed to shrink, since
    # it's the column users scan first).
    tree.column("check", width=220, minwidth=160, anchor="w", stretch=True)
    tree.column("required", width=110, minwidth=90, anchor="e", stretch=False)
    tree.column("provided", width=130, minwidth=100, anchor="e", stretch=False)
    tree.column("status", width=170, minwidth=170, anchor="center", stretch=False)

    # Text color alone is easy to miss when skimming a long table -- a
    # light background tint on the whole row makes SAFE/UNSAFE/etc. visible
    # at a glance without having to read each status cell individually.
    tree.tag_configure("SAFE", foreground="#15803d", background="#f0fdf4")
    tree.tag_configure("UNSAFE", foreground="#b91c1c", background="#fef2f2")
    tree.tag_configure("DETAILING REQUIRED", foreground="#b45309", background="#fffbeb")
    tree.tag_configure("NOT EVALUATED", foreground="#6b7280", background="#f9fafb")
    return tree


def populate_checks(tree, checks):
    for row in tree.get_children():
        tree.delete(row)
    for check in checks.values():
        required = check["required"]
        provided = check["provided"]
        status = check["status"]
        # Dashboard rows show the short, scannable label; the full
        # clause-referenced description stays on check["name"] for a future
        # "Design Check Details" report view -- it's simply not rendered
        # here. Footing checks don't carry shortName yet, so this falls
        # back to the existing long name for that tab rather than erroring
        # or showing a blank cell. (Slab, Beam, and Column 2.0 all have
        # shortName on every check.)
        display_name = check.get("shortName", check["name"])
        # Sprint 2.2.2: optional "unit" (e.g. "mm") and "comparator" (e.g.
        # "\u2265") fields, read with .get() so every existing check across
        # all four modules -- none of which set these yet -- renders
        # exactly as before (empty string, i.e. no visible change).
        # Motivating case: Bar Fit's Required=25 / Provided=172 read as
        # two bare numbers with no indication of what they mean or which
        # direction is "good"; "Required >= 25 mm" / "Provided = 172 mm"
        # answers both at a glance without a separate legend.
        unit = check.get("unit", "")
        comparator = check.get("comparator", "")
        required_str = f"{comparator} {required:,.2f} {unit}".strip() if required is not None else "N/A"
        # "provided" is None for two distinct reasons depending on status:
        # no constructible bar arrangement was found (DETAILING REQUIRED),
        # or the check simply hasn't run yet because an upstream detailing
        # step is unresolved (NOT EVALUATED, e.g. deflection before tension
        # steel is finalised). Each gets its own plain-text placeholder
        # instead of one hardcoded phrase that only fit the first case.
        if provided is not None:
            provided_str = f"{provided:,.2f} {unit}".strip()
        elif status == "NOT EVALUATED":
            provided_str = "Pending detailing"
        else:
            provided_str = "Multi-layer required"
        row_id = tree.insert(
            "", "end",
            values=(display_name, required_str, provided_str, status),
            tags=(status,),
        )
        # Sub-rows (message/recommendation/note) inherit the parent's status
        # tag too, so they pick up the same background tint instead of
        # defaulting to white and breaking up the scannable row coloring.
        if check.get("message"):
            tree.insert(row_id, "end", values=(f"  -> {check['message']}", "", "", ""), tags=(status,))
        if check.get("recommendation"):
            tree.insert(row_id, "end", values=(f"  -> {check['recommendation']}", "", "", ""), tags=(status,))
        if check.get("note"):
            tree.insert(row_id, "end", values=(f"  (note) {check['note']}", "", "", ""), tags=(status,))


def _set_verdict_breakdown_text(text_widget, breakdown):
    """Sprint 2B item 1: pure rendering of result['verdictBreakdown']
    (a list of {label, status} dicts beam_design.py already computed).
    One line per category, icon+color keyed off status; this function
    makes no judgement about what passed or failed, only how to draw it.
    """
    text_widget.configure(state="normal")
    text_widget.delete("1.0", "end")
    for i, row in enumerate(breakdown):
        if i > 0:
            text_widget.insert("end", "\n")
        icon, tag = _VERDICT_BREAKDOWN_ICONS.get(row["status"], ("", "neutral"))
        text_widget.insert("end", f"{icon} {row['label']}: {row['status']}", (tag,))
    text_widget.update_idletasks()
    line_count = max(1, int(text_widget.index("end-1c").split(".")[0]))
    text_widget.configure(height=line_count)
    text_widget.configure(state="disabled")


def populate_kv_card(frame, rows):
    """Clear and repopulate a simple two-column key/value 'card' grid.

    rows is a list of (label, value) string pairs -- one finished outcome
    per row, no inline required-vs-provided arithmetic. Used for the Beam
    Design Summary card (executive view); the numbers behind each outcome
    stay in the Design Checks table and Recommendations section instead.

    A row may optionally be a 3-tuple (label, value, color) -- e.g.
    Column 2.0 Sprint 2.2's Bar Fit status ("Excellent Fit" / "Congested")
    -- in which case the value label is rendered in that foreground color
    instead of the default. Plain 2-tuples are unaffected, so existing
    callers (Beam/Slab) need no changes.
    """
    for child in frame.winfo_children():
        child.destroy()
    for i, row in enumerate(rows):
        label, value = row[0], row[1]
        color = row[2] if len(row) > 2 else None
        ttk.Label(frame, text=label, font=FONT_BODY_BOLD).grid(
            row=i, column=0, sticky="w", padx=(0, 14), pady=2
        )
        value_label = ttk.Label(frame, text=value, font=FONT_BODY, justify="left", wraplength=440)
        if color:
            value_label.configure(foreground=color)
        value_label.grid(row=i, column=1, sticky="w", pady=2)


def populate_kpi_row(frame, cards, columns=None):
    """Clear and repopulate a row (or wrapped grid) of icon+value+label
    'KPI chip' mini-cards -- UI Modernization Sprint, Hybrid Redesign
    Stage 1 (RCDesignSuite2_Workspace-Integration target mockup's Design
    Summary row: Design Moments / Required Steel / Provided Steel / ...
    chips).

    Renders over the SAME data populate_kv_card does (a list of finished-
    outcome rows), just laid out as chips instead of a stacked kv list --
    this is a presentation change only, not a new data source. See
    build_slab_summary_rows / build_beam_summary_rows / etc. (unchanged).

    cards: list of dicts, each:
        {"icon": str,            # single glyph, e.g. "\U0001F4D0"
         "label": str,           # chip caption, e.g. "Effective Depth"
         "value": str,           # headline value, e.g. "125 mm" or "--"
         "color": str (optional) # value foreground override, e.g. a
                                  # verdict/utilization color from
                                  # ui.colors -- omit for the default
                                  # neutral text color}

    columns: chips per row before wrapping to a new row. None (default,
    unchanged from before this param existed) means "one row, as many
    chips as given" -- Slab's fixed 7-field summary still renders exactly
    as it always has. Beam's summary can run to 8-12 rows depending on
    which optional checks ran (see main.py's _BEAM_KPI_ICONS), which is
    too many for one row to stay legible -- callers with a longer,
    variable-length field list pass an explicit columns=N to wrap instead
    of squeezing every chip into a shrinking single row.

    Placeholder state: pass value="--" for every card (see
    SlabTab.__init__) to reproduce the target mockup's pre-design "--"
    chips; on_design() calls this again with the real result values.
    """
    for child in frame.winfo_children():
        child.destroy()
    n_cols = columns or max(len(cards), 1)
    for c in range(n_cols):
        frame.columnconfigure(c, weight=1, uniform="kpi")
    for i, card in enumerate(cards):
        row, col = divmod(i, n_cols)
        chip = ttk.Frame(frame, style="Chip.TFrame", padding=(SPACE_MD, SPACE_MD))
        chip.grid(
            row=row, column=col, sticky="nsew",
            padx=(0 if col == 0 else SPACE_SM, 0),
            pady=(0 if row == 0 else SPACE_SM, 0),
        )

        ttk.Label(chip, text=card.get("icon", "\u2022"), style="ChipIcon.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        value_label = ttk.Label(
            chip, text=card["value"], style="ChipValue.TLabel",
            wraplength=140, justify="left",
        )
        if card.get("color"):
            value_label.configure(foreground=card["color"])
        value_label.grid(row=1, column=0, sticky="w", pady=(SPACE_SM, 0))
        ttk.Label(
            chip, text=card["label"], style="ChipLabel.TLabel",
            wraplength=118, justify="left",
        ).grid(row=2, column=0, sticky="w")


def populate_recommendations(frame, cards):
    """Clear and repopulate the Recommendations section with one
    actionable card per relevant failing/detailing-flagged check (or, for
    Slab's merged development-length card, per group of checks)."""
    for child in frame.winfo_children():
        child.destroy()
    if not cards:
        ttk.Label(frame, text="No outstanding recommendations.", font=FONT_BODY, foreground=TEXT_MUTED).grid(
            row=0, column=0, sticky="w"
        )
        return
    for i, card in enumerate(cards):
        block = ttk.Frame(frame, padding=(0, 0, 0, 12))
        block.grid(row=i, column=0, sticky="w")
        r = 0
        ttk.Label(
            block, text=f"\u26a0 {card['title']}", font=FONT_CARD, foreground="#b45309"
        ).grid(row=r, column=0, sticky="w")
        r += 1
        if card.get("lines"):
            # Slab-only merged development-length card: more than one
            # headline figure (Main Steel Shortfall, Secondary Steel
            # Shortfall) instead of a single required/provided/deficit
            # triple. `lines` is a list of pre-formatted (label, value)
            # pairs; each renders with the same bold/red emphasis the
            # single-deficit cards already use for their headline number.
            for label, value in card["lines"]:
                ttk.Label(
                    block, text=f"{label} = {value}", font=FONT_BODY_BOLD, foreground="#b91c1c",
                ).grid(row=r, column=0, sticky="w")
                r += 1
        else:
            # B1 (Phase 1): every card states its Reason up front -- why this
            # was flagged, in one line -- before the supporting Required/
            # Provided/Deficit figures and the action list. Prefer the
            # check's own explanatory note/message when one exists: it's
            # already written in plain English (e.g. "Actual effective depth
            # is 22 mm less than the design assumption..."), whereas
            # mechanically restating "{deficit_label} = {deficit}" reads as a
            # repeated measurement, not a reason, for the relabeled-difference
            # cards (effective depth) where the label itself isn't the word
            # "Deficit". Genuine deficit-style shortfalls (no detail text
            # attached) fall back to stating the deficit plainly.
            if card.get("detail"):
                reason_text = f"Reason: {card['detail']}"
            elif card.get("deficit") is not None:
                reason_text = f"Reason: {card['deficit_label']} = {card['deficit']:,.2f} {card.get('unit', '')}".strip()
            else:
                reason_text = None
            if reason_text:
                ttk.Label(block, text=reason_text, font=FONT_BODY, foreground="#374151", justify="left", wraplength=440).grid(
                    row=r, column=0, sticky="w", pady=(2, 0)
                )
                r += 1
            unit = card.get("unit", "")
            if card.get("required") is not None:
                ttk.Label(block, text=f"{card['required_label']} = {card['required']:,.2f} {unit}".strip(), font=FONT_BODY).grid(
                    row=r, column=0, sticky="w"
                )
                r += 1
            if card.get("provided") is not None:
                ttk.Label(block, text=f"{card['provided_label']} = {card['provided']:,.2f} {unit}".strip(), font=FONT_BODY).grid(
                    row=r, column=0, sticky="w"
                )
                r += 1
            if card.get("deficit") is not None:
                ttk.Label(
                    block, text=f"{card['deficit_label']} = {card['deficit']:,.2f} {unit}".strip(),
                    font=FONT_BODY_BOLD, foreground="#b91c1c",
                ).grid(row=r, column=0, sticky="w")
                r += 1
        ttk.Label(block, text="Suggested Actions", font=FONT_BODY_BOLD).grid(
            row=r, column=0, sticky="w", pady=(4, 0)
        )
        r += 1
        _IMPACT_COLORS = {"High": "#b91c1c", "Medium": "#b45309", "Low": TEXT_MUTED}
        for j, action in enumerate(card["actions"], start=1):
            text, impact = action
            action_frame = ttk.Frame(block)
            action_frame.grid(row=r, column=0, sticky="w")
            ttk.Label(action_frame, text=f"{j}. {text} ", font=FONT_BODY).grid(row=0, column=0, sticky="w")
            ttk.Label(
                action_frame, text=f"({impact} Impact)", foreground=_IMPACT_COLORS.get(impact, TEXT_MUTED),
                font=FONT_SMALL_ITALIC,
            ).grid(row=0, column=1, sticky="w")
            r += 1


def populate_notes(frame, notes):
    """Clear and repopulate the Engineering Notes section. Always present
    (even when empty), same visibility convention as Recommendations.
    Notes are grouped under their category heading in the order categories
    first appear.

    Accepts two formats:
      Legacy: (category, text) tuples — used by Beam, Slab, Footing
      Structured: {"clause": str, "severity": str, "message": str,
                   "category": str} dicts — used by Column (v1.2+)
    """
    for child in frame.winfo_children():
        child.destroy()
    if not notes:
        ttk.Label(frame, text="No additional notes.", font=FONT_BODY, foreground=TEXT_MUTED).grid(
            row=0, column=0, sticky="w"
        )
        return

    # Normalise to (category, text) for rendering
    normalised = []
    for note in notes:
        if isinstance(note, dict):
            cat  = note.get("category", note.get("clause", "Note"))
            sev  = note.get("severity", "")
            msg  = note.get("message", "")
            text = f"[{sev}] {msg}" if sev else msg
            normalised.append((cat, text))
        else:
            normalised.append(note)

    grouped = {}
    order   = []
    for category, text in normalised:
        if category not in grouped:
            grouped[category] = []
            order.append(category)
        grouped[category].append(text)

    r = 0
    for category in order:
        ttk.Label(frame, text=category, font=FONT_BODY_BOLD).grid(
            row=r, column=0, sticky="w", pady=(6 if r > 0 else 0, 2)
        )
        r += 1
        for text in grouped[category]:
            ttk.Label(frame, text=f"\u2022 {text}", font=FONT_BODY, justify="left", wraplength=600).grid(
                row=r, column=0, sticky="w", pady=(0, 2)
            )
            r += 1


def make_scrollable_results_panel(parent, title, column=1):
    """Builds a 'Results' LabelFrame whose CONTENT scrolls vertically (and
    horizontally, when needed) -- e.g. the Beam tab now stacks flexural
    summary + bar detailing + shear + development length +
    deflection/serviceability + the checks table, which routinely overflows
    a fixed-height window, and the checks table itself can be wider than
    the panel on narrower windows.

    Structure (per the Canvas/Scrollbar/inner-frame pattern):

        LabelFrame "Results"
         ├── Canvas
         │    └── inner ttk.Frame   <-- callers grid their widgets into THIS
         ├── Scrollbar (right, vertical)
         └── Scrollbar (bottom, horizontal)

    Returns (label_frame, inner_frame). Callers grid their summary label,
    verdict label, checks tree, etc. into `inner_frame` exactly as they
    already do into the old `results` frame -- no change to the widgets
    themselves, only to what contains them.

    Width handling: content narrower than the visible canvas is stretched
    to fill it (so wraplength-based labels reflow nicely and there's no
    dead space on the right). Content WIDER than the canvas -- e.g. the
    checks table on a narrower window -- keeps its natural width instead
    of being force-clipped, and the horizontal scrollbar appears so
    nothing is cropped or hidden.

    The mouse wheel is bound only while the pointer is over this panel (via
    Enter/Leave), so scrolling one tab's results doesn't hijack the wheel
    for widgets in other tabs or other parts of the window.
    """
    label_frame = ttk.LabelFrame(parent, text=title, padding=PAD)
    label_frame.grid(row=0, column=column, sticky="nsew", padx=PAD, pady=PAD)
    label_frame.columnconfigure(0, weight=1)
    label_frame.rowconfigure(0, weight=1)

    canvas = tk.Canvas(label_frame, highlightthickness=0)
    vscrollbar = ttk.Scrollbar(label_frame, orient="vertical", command=canvas.yview)
    hscrollbar = ttk.Scrollbar(label_frame, orient="horizontal", command=canvas.xview)

    inner_frame = ttk.Frame(canvas)
    inner_frame.columnconfigure(0, weight=1)

    inner_window = canvas.create_window((0, 0), window=inner_frame, anchor="nw")

    def _on_inner_configure(_event):
        # Recompute the scrollable region whenever the inner content's
        # actual size changes (new rows added/removed, text reflowed,
        # a collapsible section opened/closed, etc).
        canvas.configure(scrollregion=canvas.bbox("all"))

    def _on_canvas_configure(event):
        # Only stretch the inner frame up to the canvas width when content
        # is narrower than the canvas (avoids dead space on the right for
        # the summary text / verdict label). If content is wider than the
        # canvas -- e.g. the checks table on a narrower window -- leave it
        # at its natural width so nothing gets clipped; the horizontal
        # scrollbar (kept in sync via xscrollcommand) handles the rest.
        natural_width = inner_frame.winfo_reqwidth()
        canvas.itemconfigure(inner_window, width=max(event.width, natural_width))

    inner_frame.bind("<Configure>", _on_inner_configure)
    canvas.bind("<Configure>", _on_canvas_configure)

    canvas.configure(yscrollcommand=vscrollbar.set, xscrollcommand=hscrollbar.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    vscrollbar.grid(row=0, column=1, sticky="ns")
    hscrollbar.grid(row=1, column=0, sticky="ew")

    def _on_mousewheel(event):
        # Windows/macOS deliver delta in multiples of 120; Tk's <MouseWheel>
        # binding already normalises this across platforms reasonably well.
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_linux(event):
        # X11/Linux Tk doesn't send <MouseWheel> -- it sends Button-4 (up)
        # and Button-5 (down) instead.
        canvas.yview_scroll(-1 if event.num == 4 else 1, "units")

    def _bind_wheel(_event):
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", _on_mousewheel_linux)
        canvas.bind_all("<Button-5>", _on_mousewheel_linux)

    def _unbind_wheel(_event):
        canvas.unbind_all("<MouseWheel>")
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")

    canvas.bind("<Enter>", _bind_wheel)
    canvas.bind("<Leave>", _unbind_wheel)

    return label_frame, inner_frame


def make_report_shell(parent, title, column=1):
    """Builds the 'continuous engineering report' shell (Engineering
    Workspace Refactor -- Presentation Layer): a fixed-height Executive
    Dashboard row, a fixed anchor Navigation row directly below it, and
    a vertically (and horizontally, when needed) scrollable report body
    beneath both.

        LabelFrame `title`
         row 0: dashboard_frame  (fixed -- caller grids KPI chips here)
         row 1: nav_frame        (fixed -- ReportNavBar grids here)
         row 2: Canvas (+scrollbars) -> inner_frame (scrollable report body)

    The dashboard and nav bar never scroll away -- "Is this beam safe?"
    and the section index stay visible no matter how far the engineer
    has scrolled into the report. Everything below the nav bar is one
    continuous page (Level 3): every section exists simultaneously,
    nothing is hidden behind a tab. Same Canvas/Scrollbar/mousewheel
    plumbing as make_scrollable_results_panel, just with a non-scrolling
    header inserted above it -- see that function's docstring for the
    scrolling mechanics themselves.

    Returns (label_frame, dashboard_frame, nav_frame, canvas, inner_frame).
    """
    label_frame = ttk.LabelFrame(parent, text=title, padding=PAD)
    label_frame.grid(row=0, column=column, sticky="nsew", padx=PAD, pady=PAD)
    label_frame.columnconfigure(0, weight=1)
    label_frame.rowconfigure(2, weight=1)

    dashboard_frame = ttk.Frame(label_frame)
    dashboard_frame.grid(row=0, column=0, sticky="ew", pady=(0, SPACE_SM))
    dashboard_frame.columnconfigure(0, weight=1)

    nav_frame = ttk.Frame(label_frame)
    nav_frame.grid(row=1, column=0, sticky="ew", pady=(0, SPACE_SM))

    ttk.Separator(label_frame, orient="horizontal").grid(row=1, column=0, sticky="sew")

    body_container = ttk.Frame(label_frame)
    body_container.grid(row=2, column=0, sticky="nsew")
    body_container.columnconfigure(0, weight=1)
    body_container.rowconfigure(0, weight=1)

    canvas = tk.Canvas(body_container, highlightthickness=0)
    vscrollbar = ttk.Scrollbar(body_container, orient="vertical", command=canvas.yview)
    hscrollbar = ttk.Scrollbar(body_container, orient="horizontal", command=canvas.xview)

    inner_frame = ttk.Frame(canvas)
    inner_frame.columnconfigure(0, weight=1)

    inner_window = canvas.create_window((0, 0), window=inner_frame, anchor="nw")

    def _on_inner_configure(_event):
        canvas.configure(scrollregion=canvas.bbox("all"))

    def _on_canvas_configure(event):
        natural_width = inner_frame.winfo_reqwidth()
        canvas.itemconfigure(inner_window, width=max(event.width, natural_width))

    inner_frame.bind("<Configure>", _on_inner_configure)
    canvas.bind("<Configure>", _on_canvas_configure)

    canvas.configure(yscrollcommand=vscrollbar.set, xscrollcommand=hscrollbar.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    vscrollbar.grid(row=0, column=1, sticky="ns")
    hscrollbar.grid(row=1, column=0, sticky="ew")

    def _on_mousewheel(event):
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_linux(event):
        canvas.yview_scroll(-1 if event.num == 4 else 1, "units")

    def _bind_wheel(_event):
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", _on_mousewheel_linux)
        canvas.bind_all("<Button-5>", _on_mousewheel_linux)

    def _unbind_wheel(_event):
        canvas.unbind_all("<MouseWheel>")
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")

    canvas.bind("<Enter>", _bind_wheel)
    canvas.bind("<Leave>", _unbind_wheel)

    return label_frame, dashboard_frame, nav_frame, canvas, inner_frame


class ReportNavBar(ttk.Frame):
    """Anchor-navigation bar for the continuous engineering report built
    by make_report_shell.

    This is explicitly NOT a tab control (Engineering Workspace Refactor
    brief, Level 2): clicking an item smoothly scrolls the shared Canvas
    to that section's frame. Nothing is hidden, replaced, or destroyed --
    every section keeps existing, only the scroll position changes. The
    active item highlights based on where the engineer has actually
    scrolled to, tracked by lightweight polling (robust to mouse wheel,
    scrollbar drag, and programmatic scroll_to() alike, without needing
    to hook every one of those input paths individually).
    """

    _STYLE_INIT = False

    def __init__(self, parent, canvas, inner_frame, items):
        """items: list of (key, label) tuples, in display order."""
        super().__init__(parent)
        self._canvas = canvas
        self._inner = inner_frame
        self._targets = {}
        self._buttons = {}
        self._active_key = None
        self._scroll_job = None
        self._poll_job = None

        self._ensure_styles()

        for i, (key, label) in enumerate(items):
            btn = ttk.Button(
                self, text=label, style="Nav.TButton",
                command=lambda k=key: self.scroll_to(k),
            )
            btn.grid(row=0, column=i, sticky="w", padx=(0 if i == 0 else 2, 0), pady=(2, 2))
            self._buttons[key] = btn

    @classmethod
    def _ensure_styles(cls):
        if cls._STYLE_INIT:
            return
        style = ttk.Style()
        style.configure("Nav.TButton", font=FONT_BODY_BOLD, padding=(10, 6))
        style.configure(
            "NavActive.TButton", font=FONT_BODY_BOLD, padding=(10, 6),
            foreground=theme.ACCENT_DARK,
        )
        cls._STYLE_INIT = True

    def register(self, key, widget):
        """Associate a nav key with the section frame it should scroll to.
        `widget` must be gridded directly into the report's inner_frame
        (the make_report_shell scroll body) so its winfo_y() is relative
        to that same coordinate space."""
        self._targets[key] = widget

    def start_tracking(self):
        """Call once, after every section has been registered (typically
        at the end of __init__). Begins the active-item polling loop."""
        if self._poll_job is None:
            self._poll_active()

    def _poll_active(self):
        self._update_active()
        self._poll_job = self.after(150, self._poll_active)

    def _update_active(self):
        if not self._targets:
            return
        try:
            top_frac = self._canvas.yview()[0]
            total_h = max(self._inner.winfo_height(), 1)
        except tk.TclError:
            return
        top_y = top_frac * total_h
        best_key, best_top = next(iter(self._targets)), -1
        for key, widget in self._targets.items():
            try:
                section_top = widget.winfo_y()
            except tk.TclError:
                continue
            if section_top <= top_y + 24 and section_top > best_top:
                best_top = section_top
                best_key = key
        if best_key != self._active_key:
            prev_btn = self._buttons.get(self._active_key)
            if prev_btn is not None:
                prev_btn.configure(style="Nav.TButton")
            new_btn = self._buttons.get(best_key)
            if new_btn is not None:
                new_btn.configure(style="NavActive.TButton")
            self._active_key = best_key

    def scroll_to(self, key):
        widget = self._targets.get(key)
        if widget is None:
            return
        self._inner.update_idletasks()
        total_h = max(self._inner.winfo_height(), 1)
        target_y = max(widget.winfo_y() - 8, 0)
        target_frac = min(max(target_y / total_h, 0.0), 1.0)
        self._animate_scroll(target_frac)

    def _animate_scroll(self, target_frac, steps=14):
        if self._scroll_job is not None:
            try:
                self.after_cancel(self._scroll_job)
            except tk.TclError:
                pass
            self._scroll_job = None
        start_frac = self._canvas.yview()[0]
        deltas = [start_frac + (target_frac - start_frac) * (i / steps) for i in range(1, steps + 1)]

        def _step(i=0):
            if i >= len(deltas):
                self._scroll_job = None
                return
            try:
                self._canvas.yview_moveto(deltas[i])
            except tk.TclError:
                self._scroll_job = None
                return
            self._scroll_job = self.after(12, lambda: _step(i + 1))

        _step()

    def destroy(self):
        for job in (self._poll_job, self._scroll_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        super().destroy()


def make_optimizer_tree(parent):
    """Bar-combination comparison Treeview -- identical column layout to
    the standalone Bar Optimizer tab's tree, factored out so the Beam
    report's embedded Optimizer section can build the exact same table
    without hand-rolling the column/tag setup a second time."""
    columns = ("count_dia", "total_area", "spacing", "note")
    tree = ttk.Treeview(parent, columns=columns, show="headings", height=6)
    tree.heading("count_dia", text="Bars")
    tree.heading("total_area", text="Total Area (mm2)")
    tree.heading("spacing", text="Spacing (mm c/c)")
    tree.heading("note", text="Note")
    tree.column("count_dia", width=80, anchor="center")
    tree.column("total_area", width=120, anchor="e")
    tree.column("spacing", width=120, anchor="e")
    tree.column("note", width=220, anchor="w")
    tree.tag_configure("OPTIMAL", foreground="#15803d", font=FONT_BODY_BOLD)
    tree.tag_configure("NEAR_MISS", foreground="#b45309")
    return tree


def populate_optimizer_tree(tree, ast_required, opt_result):
    """Clear and repopulate a make_optimizer_tree() Treeview from
    optimize_reinforcement()'s output. Same Pool A (adequate, always
    code-compliant) / Pool B (inadequate near-miss) rendering rules as
    the standalone Bar Optimizer tab -- factored out here so that tab
    and the Beam report's embedded Optimizer section share one rendering
    path instead of two copies of the same loop.

    Returns True if any row (adequate or near-miss) was rendered.
    """
    for row in tree.get_children():
        tree.delete(row)
    adequate = opt_result.get("combinations", opt_result.get("adequate", []))
    inadequate = opt_result.get("inadequate", [])
    for combo in adequate:
        tags = ("OPTIMAL",) if combo["isOptimal"] else ()
        tree.insert(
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
        tree.insert(
            "", "end",
            values=(
                f"{combo['count']}-Y{combo['diameter']}",
                f"{combo['totalArea']:.1f}",
                f"{combo['spacing']:.0f}",
                f"Near Miss \u2013 short by {shortfall:.0f} mm\u00b2",
            ),
            tags=("NEAR_MISS",),
        )
    return bool(adequate or inadequate)


class CollapsibleSection(ttk.Frame):
    """A '[+]/[-] Section Title' header that expands/collapses a body frame.

    Used to move long, rarely-needed engineering breakdowns (e.g. the full
    development-length or deflection calculation trail) out from between
    the summary and the checks table and down into an opt-in area below the
    table -- so the table itself stays visible without scrolling past a
    wall of text first. The body starts collapsed; callers grid their
    content into `self.body` and call `self.set_text(...)` (for plain
    multi-line breakdowns) or grid arbitrary widgets directly.

    Engineering Workspace Integration sprint: `on_expand`, if given, fires
    every time the section transitions collapsed -> expanded. This is how
    AIExplanationPanel/EngineeringReviewPanel now get triggered — expanding
    "Engineering Interpretation" or "Professional Review" IS the action;
    there's no separate "Engineering Explanation" button living inside an
    already-expanded section asking to be clicked a second time. Callers
    whose content is expensive to regenerate (an AI request) should make
    their own `on_expand` handler a no-op when it's already showing
    up-to-date content — CollapsibleSection itself doesn't try to guess
    that; it just reports "the section became visible."
    """

    def __init__(self, parent, title, start_expanded=False, on_expand=None):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self._expanded = tk.BooleanVar(value=start_expanded)
        self._title = title
        self._on_expand = on_expand

        # Plain ttk.Button rather than the "Toolbutton" style: Toolbutton's
        # availability/appearance varies across ttk themes (vista vs clam
        # vs default), and a plain button is guaranteed to render correctly
        # everywhere this app's theme fallback chain might land.
        self.toggle_btn = ttk.Button(
            self, command=self._toggle,
            text=self._button_text(),
        )
        self.toggle_btn.grid(row=0, column=0, sticky="w", pady=(6, 0))

        self.body = ttk.Frame(self, padding=(18, 4, 0, 4))
        self.body.columnconfigure(0, weight=1)

        self._body_label_var = tk.StringVar(value="")
        self._body_label = ttk.Label(
            # FONT_MONO: every existing caller of set_text() feeds a
            # manually space-padded calculation breakdown (e.g. "Support
            # Width   = 230 mm" / "Cover           = 25 mm") whose columns
            # only actually line up in a fixed-width font -- the previous
            # unset (proportional) font silently broke that alignment.
            self.body, textvariable=self._body_label_var, font=theme.FONT_MONO,
            justify="left", wraplength=640,
        )
        self._body_label.grid(row=0, column=0, sticky="w")

        if start_expanded:
            self.body.grid(row=1, column=0, sticky="w")
            if self._on_expand is not None:
                # after_idle: the callback may reference sibling widgets
                # the caller creates later in the same __init__ (e.g. the
                # AI panel gridded into self.body right after this call
                # returns) -- deferring lets that construction finish first.
                self.after_idle(self._on_expand)

    def _button_text(self):
        return f"{'[-]' if self._expanded.get() else '[+]'} {self._title}"

    def _toggle(self):
        self._expanded.set(not self._expanded.get())
        self.toggle_btn.configure(text=self._button_text())
        if self._expanded.get():
            self.body.grid(row=1, column=0, sticky="w")
            if self._on_expand is not None:
                self._on_expand()
        else:
            self.body.grid_remove()

    def set_text(self, text, color=None):
        """Convenience for the common case: the section body is just a
        block of plain text (e.g. a formatted calculation breakdown).

        color, if given, sets the body label's foreground (e.g. Bar Fit
        Review's status line colored via _BAR_FIT_COLORS) -- omit to use
        the default text color, same as before this parameter existed.
        """
        self._body_label_var.set(text)
        self._body_label.configure(foreground=color if color else "")


def make_section_header(parent, text, row, column=0, pady=(SPACE_MD, SPACE_XS)):
    """Standardized top-level Results-panel heading -- the "Recommendations"
    / "Engineering Notes" / "Detailing Review" style label that sits above
    a card, table, or group of CollapsibleSections but isn't itself
    collapsible.

    Master Refactoring Prompt, Component Reuse: "create_section_header()".
    Before this existed, every tab hand-rolled its own
    `ttk.Label(text=..., font=("Segoe UI", N, "bold"))` for this role, with
    N varying (7/8/9/10) tab to tab for the identical role -- this is the
    one place that heading is built now, always at FONT_SECTION.
    """
    label = ttk.Label(parent, text=text, font=FONT_SECTION)
    label.grid(row=row, column=column, sticky="w", pady=pady)
    return label


def make_hero_box(
    parent, row=0, column=0,
    icon="\U0001F4CB",
    title="Enter inputs and click Design.",
    subtitle="Results and design checks will appear here.",
):
    """The light-blue rounded placeholder box shown before a design has
    been run — target mockup's Results-panel prompt ("Enter inputs and
    click Design Slab." / "Results and design checks will appear here.").

    Purely a pre-design empty state: callers grid_remove() the returned
    frame once on_design() has a real verdict to show (the existing plain
    verdict_label from make_verdict_card takes over at that point -- a
    colored SAFE/UNSAFE headline inside a permanently blue-tinted box
    isn't in any reference mockup, so this box is deliberately scoped to
    the "nothing designed yet" state only).
    """
    box = ttk.Frame(parent, style="Hero.TFrame", padding=(SPACE_XL, SPACE_LG))
    box.grid(row=row, column=column, sticky="ew", pady=(0, SPACE_MD))
    box.columnconfigure(1, weight=1)
    ttk.Label(box, text=icon, style="HeroTitle.TLabel", font=(theme.FONT_FAMILY, 22)).grid(
        row=0, column=0, rowspan=2, sticky="nw", padx=(0, SPACE_MD)
    )
    ttk.Label(box, text=title, style="HeroTitle.TLabel").grid(row=0, column=1, sticky="w")
    ttk.Label(box, text=subtitle, style="Hero.TLabel").grid(row=1, column=1, sticky="w")
    return box


def make_verdict_card(parent, row=0, column=0, prompt="Enter inputs and click Design."):
    """Standardized "Overall Verdict" headline: verdict word (large,
    colored by status once a design has run) + one-line reason
    underneath, gridded at `row`/`row + 1`.

    Master Refactoring Prompt, Component Reuse: "create_verdict_card()".
    Returns (verdict_var, verdict_label, verdict_reason_var) -- callers
    still do their own
        verdict_label.configure(foreground=verdict_label_color(result["verdict"]))
    in on_design() exactly as before (verdict coloring is data-dependent
    and stays in ui/colors.py, unchanged); only the font/spacing/creation
    boilerplate is centralized here.

    Before this existed, the identical role was hand-built on every tab
    with a different font size each time -- 7pt on Beam, 15pt on Slab,
    13pt on Column, 12pt on Footing. All four now share FONT_VERDICT.
    """
    verdict_var = tk.StringVar(value=prompt)
    verdict_label = ttk.Label(parent, textvariable=verdict_var, font=FONT_VERDICT)
    verdict_label.grid(row=row, column=column, sticky="w", pady=(SPACE_SM, SPACE_XS))

    verdict_reason_var = tk.StringVar(value="")
    verdict_reason_label = ttk.Label(
        parent, textvariable=verdict_reason_var, font=FONT_BODY,
        foreground=TEXT_SECONDARY, justify="left", wraplength=680,
    )
    verdict_reason_label.grid(row=row + 1, column=column, sticky="w", pady=(0, SPACE_MD))

    # Hybrid Redesign Stage 1: callers that also use make_hero_box() for
    # the pre-design placeholder (see SlabTab) grid_remove() both labels
    # below until on_design() has a real verdict, then grid() them back --
    # returning the reason label (not just its StringVar, as before) is
    # what makes that toggle possible. Existing callers that ignore the
    # 4th return value are unaffected.
    return verdict_var, verdict_label, verdict_reason_var, verdict_reason_label