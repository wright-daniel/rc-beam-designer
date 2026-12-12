"""
ui/graphs.py -- the "Engineering Graphs" section's chart framework.

Engineering Workspace roadmap, Phases 1/2:
    GraphCard   -- one titled card holding a single chart canvas. Exactly
                   the same role CollapsibleSection/HeroBox/VerdictCard
                   already play in ui/widgets.py: a generic container with
                   no engineering knowledge of its own. Nothing in this
                   file knows what a beam, column, or "Mu" is -- it only
                   knows how to draw the chart-spec dicts
                   ui/graph_builders.py hands it (Title / Canvas / Legend,
                   nothing module-specific).
    GraphsPanel -- a scrollable-free grid of GraphCards, fed by any
                   `build_*_graphs(input_dict, result)` builder function.
                   Reused as-is for every module once ui/graph_builders.py
                   grows build_column_graphs/build_slab_graphs/
                   build_footing_graphs -- only the builder passed in at
                   construction time changes.

Like ui/drawing_panel.py, this is a thin GUI adapter: it never computes
an engineering number, only draws whatever the spec already contains.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import theme
from .theme import (
    FONT_CARD, FONT_SMALL, FONT_SMALL_ITALIC, TEXT_PRIMARY, TEXT_MUTED,
    CARD_BORDER, ACCENT, SPACE_XS, SPACE_SM, SPACE_MD,
)

#: Fallback card width used only for the very first paint, before the
#: card's real allocated width is known from a <Configure> event (see
#: GraphCard._on_configure). Two of these side by side is what the app
#: window opens to look like; every resize after that repaints at the
#: card's actual width instead of staying pinned to this number.
_CARD_WIDTH = 360

#: Below this width a chart stops being legible (bar labels/value text
#: start colliding) -- floor used by GraphCard._on_configure so a very
#: narrow window shrinks the chart as far as it usefully can rather than
#: past the point the text overlaps itself.
_MIN_CHART_WIDTH = 220


# ---------------------------------------------------------------------
# GraphCard -- one titled card, one chart canvas.
# ---------------------------------------------------------------------
class GraphCard(ttk.LabelFrame):
    """A single chart card: title / optional subtitle / chart canvas /
    optional legend. Built as a ttk.LabelFrame rather than a hand-rolled
    bordered Frame specifically so it inherits the SAME 'white card,
    light border, accent-colored title' chrome every other card in the
    app already gets from the "TLabelframe"/"TLabelframe.Label" styles
    (RCDesignApp.__init__) -- Design Summary, the input forms, Results
    itself. No new visual language is introduced here, only reuse of the
    one that already exists.

    Call render(spec) with a dict from ui/graph_builders.py every time
    new data is available. The card's canvas width tracks its own
    on-screen width (see _on_configure) so the 2-up grid GraphsPanel
    lays these out in stays legible as the window (and therefore each
    card's share of it) is resized, instead of every card staying a
    fixed pixel width regardless of the window around it.
    """

    def __init__(self, parent, width=_CARD_WIDTH):
        super().__init__(parent, text="", padding=theme.CARD_PADDING)
        self.columnconfigure(0, weight=1)
        self._width = width
        self._spec = None

        self.subtitle_label = ttk.Label(self, text="", font=FONT_SMALL_ITALIC, foreground=TEXT_MUTED)
        # gridded on demand (row 0) only when a spec supplies a subtitle

        self.canvas = tk.Canvas(self, width=width, height=1, bg=theme.CARD_BG, highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="ew")

        self.legend_frame = ttk.Frame(self)
        # gridded on demand (row 2) only when a spec supplies a legend

        self.reason_label = ttk.Label(
            self, text="", font=FONT_SMALL_ITALIC, foreground=TEXT_MUTED,
            wraplength=width, justify="left",
        )

        # Reflow at the card's real allocated width instead of the
        # width= guess passed at construction time -- GraphsPanel's
        # column weights mean that guess is rarely the card's actual
        # final width once it's laid out in a 2-up (or window-resized)
        # grid.
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event) -> None:
        # LabelFrame padding eats a bit of the reported width; back it out
        # so the canvas we draw doesn't overflow the card's own border.
        pad_l, pad_r = 2 * theme.SPACE_MD, 2 * theme.SPACE_MD
        new_width = max(event.width - pad_l - pad_r, _MIN_CHART_WIDTH)
        if abs(new_width - self._width) > 8:
            self._width = new_width
            if self._spec is not None:
                self._draw(self._spec)

    def render(self, spec: dict) -> None:
        self._spec = spec
        self.configure(text=spec.get("title", ""))
        self._draw(spec)

    def _draw(self, spec: dict) -> None:
        if spec.get("subtitle"):
            self.subtitle_label.configure(text=spec["subtitle"], wraplength=self._width)
            self.subtitle_label.grid(row=0, column=0, sticky="w", pady=(0, theme.SPACE_XS))
        else:
            self.subtitle_label.grid_remove()

        if not spec.get("available", False):
            self.canvas.grid_remove()
            self.legend_frame.grid_remove()
            self.reason_label.configure(text=spec.get("reason") or "Not available yet.", wraplength=self._width)
            self.reason_label.grid(row=1, column=0, sticky="w", pady=(theme.SPACE_SM, 0))
            return

        self.reason_label.grid_remove()
        self.canvas.grid(row=1, column=0, sticky="ew")

        chart_type = spec.get("type")
        if chart_type == "hbar":
            draw_hbar_chart(self.canvas, spec, self._width)
        elif chart_type == "beam_diagram":
            draw_beam_diagram(self.canvas, spec, self._width)
        else:
            self.canvas.delete("all")
            self.canvas.configure(width=self._width, height=40)
            self.canvas.create_text(
                8, 20, anchor="w", font=FONT_SMALL,
                text=f"Unknown chart type: {chart_type!r}",
            )

        self._render_legend(spec.get("legend"))

    def _render_legend(self, legend) -> None:
        for child in self.legend_frame.winfo_children():
            child.destroy()
        if not legend:
            self.legend_frame.grid_remove()
            return
        self.legend_frame.grid(row=2, column=0, sticky="w", pady=(theme.SPACE_XS, 0))
        for i, item in enumerate(legend):
            swatch = tk.Canvas(self.legend_frame, width=10, height=10, highlightthickness=0, bg=theme.CARD_BG)
            swatch.create_rectangle(0, 0, 10, 10, fill=item.get("color", ACCENT), outline="")
            swatch.grid(row=0, column=2 * i, sticky="w", padx=(0 if i == 0 else theme.SPACE_MD, 3))
            ttk.Label(self.legend_frame, text=item.get("label", ""), font=FONT_SMALL, foreground=TEXT_MUTED).grid(
                row=0, column=2 * i + 1, sticky="w"
            )


# ---------------------------------------------------------------------
# GraphsPanel -- a wrap grid of GraphCards, fed by a single builder fn.
# ---------------------------------------------------------------------
class GraphsPanel(ttk.Frame):
    """Owns one GraphCard per spec returned by `builder(input_dict,
    result)`, laid out two-up (matching the mockup's graph grid). Cards
    are created once (on the first set_result call) and re-rendered in
    place on every subsequent call -- same "build widgets once, repopulate
    on redesign" convention as populate_kv_card/populate_checks/etc.
    """

    def __init__(self, parent, builder, columns: int = 2, card_width: int = _CARD_WIDTH):
        super().__init__(parent)
        self._builder = builder
        self._columns = columns
        self._card_width = card_width
        self._cards: list[GraphCard] = []
        for c in range(columns):
            self.columnconfigure(c, weight=1, uniform="graphcard")

        self.status_label = ttk.Label(
            self, text="Run a design to see the engineering graphs.", font=FONT_SMALL_ITALIC,
            foreground=TEXT_MUTED,
        )
        self.status_label.grid(row=0, column=0, sticky="w")

    def set_result(self, input_dict: dict, result: dict) -> None:
        specs = self._builder(input_dict, result)

        # Grow the card pool if the builder ever returns more specs than
        # we've seen before; cards are never destroyed/recreated (avoids
        # the flicker a full teardown/rebuild would cause on every
        # redesign), just re-rendered with the new spec.
        while len(self._cards) < len(specs):
            self._cards.append(GraphCard(self, width=self._card_width))

        if specs:
            self.status_label.grid_remove()
        for i, spec in enumerate(specs):
            card = self._cards[i]
            row, col = divmod(i, self._columns)
            card.grid(row=row, column=col, sticky="new", padx=(0, SPACE_MD), pady=(0, SPACE_MD))
            card.render(spec)

        # Hide any leftover cards from a previous builder call that
        # returned more specs than this one did (not expected in
        # practice -- every build_*_graphs call returns a fixed-length
        # list -- but kept for safety/future builders).
        for j in range(len(specs), len(self._cards)):
            self._cards[j].grid_remove()


# ---------------------------------------------------------------------
# Chart renderers -- pure canvas drawing. Each takes (canvas, spec,
# width), configures the canvas's own height to fit the content, and
# returns nothing; GraphCard doesn't need the height back since it's set
# directly on the canvas widget.
# ---------------------------------------------------------------------
def draw_hbar_chart(canvas: tk.Canvas, spec: dict, width: int) -> None:
    """Horizontal bar chart -- Utilization and Optimizer Comparison both
    render through this one function; only the bar values/colors/labels
    differ (see ui/graph_builders.py). Renders:
      - one row per spec["bars"] entry: label, filled bar, value_label
      - an optional dashed reference line (spec["reference_value"]),
        e.g. the "<= 1.00" utilization limit or the required-steel-area
        line on the optimizer comparison.
    """
    canvas.delete("all")
    bars = spec.get("bars", [])

    row_h = 26
    top_pad = 8
    bottom_pad = 22 if spec.get("x_axis_label") else 8
    label_col_w = 118
    value_col_w = 108
    plot_x0 = label_col_w
    plot_x1 = max(width - value_col_w, plot_x0 + 40)
    plot_w = plot_x1 - plot_x0

    n = max(len(bars), 1)
    height = top_pad + row_h * n + bottom_pad
    canvas.configure(width=width, height=height)

    if not bars:
        canvas.create_text(8, top_pad + 10, anchor="w", font=FONT_SMALL, fill=TEXT_MUTED, text="No data.")
        return

    values = [b["value"] for b in bars if b.get("value") is not None]
    ref = spec.get("reference_value")
    axis_max = spec.get("x_max")
    if axis_max is None:
        # A single badly-out-of-range check (e.g. a development-length
        # ratio of 2.3x when everything else is ~0.5x) would otherwise set
        # the scale for the WHOLE chart and flatten every well-behaved bar
        # down to a sliver next to it. Cap the axis near the reference
        # value instead -- bars beyond the cap are drawn full-width with
        # an explicit "off-scale" arrow (see below) rather than silently
        # rescaling everything else into illegibility. The true value is
        # never hidden either way: value_label always states it in text.
        cap = ref * 1.6 if ref else None
        in_range = [v for v in values if cap is None or v <= cap]
        base = max(in_range) if in_range else (cap if cap is not None else (max(values) if values else 1.0))
        axis_max = max(base, ref or 0) * 1.15
    axis_max = axis_max or 1.0

    for i, bar in enumerate(bars):
        y0 = top_pad + i * row_h
        y1 = y0 + row_h - 8
        ymid = (y0 + y1) / 2

        canvas.create_text(
            plot_x0 - 8, ymid, anchor="e", font=FONT_SMALL, fill=TEXT_PRIMARY,
            text=bar.get("label", ""), width=label_col_w,
        )
        # Track (full-width light background) so the eye has a reference
        # for "100% of the row" even where the bar itself is short.
        canvas.create_rectangle(plot_x0, y0, plot_x1, y1, fill="#f1f5f9", outline="")

        value = bar.get("value") or 0
        off_scale = value > axis_max
        frac = max(0.0, min(value / axis_max, 1.0))
        bar_x1 = plot_x0 + plot_w * frac
        if bar_x1 > plot_x0:
            canvas.create_rectangle(plot_x0, y0, bar_x1, y1, fill=bar.get("color", ACCENT), outline="")
        if off_scale:
            # Small arrow at the clipped edge -- "this bar keeps going, the
            # true value is in the text label to the right" -- instead of
            # letting a bar silently stop at the axis edge looking like a
            # normal, in-range value.
            ay = ymid
            canvas.create_polygon(
                bar_x1 - 7, ay - 5, bar_x1, ay, bar_x1 - 7, ay + 5,
                fill="white", outline=bar.get("color", ACCENT),
            )

        canvas.create_text(
            plot_x1 + 6, ymid, anchor="w", font=FONT_SMALL, fill=TEXT_PRIMARY,
            text=bar.get("value_label", f"{value:.2f}"),
        )

    chart_bottom = top_pad + row_h * n
    if ref is not None and axis_max:
        rx = plot_x0 + plot_w * max(0.0, min(ref / axis_max, 1.0))
        canvas.create_line(rx, top_pad - 2, rx, chart_bottom + 2, dash=(3, 2), fill="#64748b")

    if spec.get("x_axis_label"):
        canvas.create_text(
            plot_x0, chart_bottom + 4, anchor="nw", font=FONT_SMALL_ITALIC, fill=TEXT_MUTED,
            text=spec["x_axis_label"],
        )


def _moment_shape_fn(support_type: str):
    """Returns f(t) for t in [0, 1] (fraction of span), normalized so the
    peak magnitude is 1.0 -- see ui/graph_builders.py's
    _build_moment_graph docstring for why this is a legitimate shape to
    draw (known support-condition shape, scaled to the already-known peak
    Mu) rather than a new analysis."""
    if support_type == "cantilever":
        return lambda t: t * t  # 0 at free end (t=0) -> 1 at fixed end (t=1)
    return lambda t: 4 * t * (1 - t)  # simply supported UDL: 0,0 at ends, 1 at midspan


def _shear_shape_fn(support_type: str):
    """Returns f(t) for t in [0, 1], normalized to [-1, 1] (simply
    supported, sign change at midspan) or [0, 1] (cantilever, single
    sign) -- see _moment_shape_fn."""
    if support_type == "cantilever":
        return lambda t: t  # 0 at free end -> 1 at fixed end
    return lambda t: 1 - 2 * t  # simply supported UDL: +1 at x=0 -> -1 at x=L


def _draw_pin_support(canvas: tk.Canvas, x: float, y: float) -> None:
    """Small triangle + ground-hatch pin-support glyph, apex touching the
    beam line at (x, y) -- the same schematic convention used in
    structural drawings and in the target mockup's beam icons."""
    s = 7
    canvas.create_polygon(x, y, x - s, y + s * 1.4, x + s, y + s * 1.4, fill="#94a3b8", outline="")
    canvas.create_line(x - s - 3, y + s * 1.4, x + s + 3, y + s * 1.4, fill="#94a3b8")


def _draw_fixed_support(canvas: tk.Canvas, x: float, y_top: float, y_bottom: float) -> None:
    """Hatched wall glyph for a cantilever's fixed end."""
    canvas.create_line(x, y_top, x, y_bottom, fill="#64748b", width=3)
    n_hatch = 5
    span = y_bottom - y_top
    for i in range(n_hatch + 1):
        hy = y_top + span * i / n_hatch
        canvas.create_line(x, hy, x + 8, hy - 6, fill="#64748b")


def draw_moment_diagram(canvas: tk.Canvas, spec: dict, width: int) -> None:
    """Bending moment diagram: filled parabola/curve (see
    _moment_shape_fn), peak labeled with the already-computed Mu, pin/
    fixed supports drawn per support_type."""
    canvas.delete("all")
    span_m = spec["span_m"]
    support_type = spec.get("support_type", "simply_supported")
    peak = spec.get("peak_value") or 0
    unit = spec.get("unit", "")

    top_pad, plot_h, bottom_pad, left_pad, right_pad = 24, 90, 30, 16, 16
    height = top_pad + plot_h + bottom_pad
    canvas.configure(width=width, height=height)

    x0, x1 = left_pad, width - right_pad
    plot_w = x1 - x0
    baseline_y = top_pad + plot_h  # moment always drawn as a single-sign hump above this line

    shape = _moment_shape_fn(support_type)
    n = 40
    line_coords = []
    peak_pt = (x0, baseline_y)
    peak_v = -1
    for i in range(n + 1):
        t = i / n
        v = shape(t)  # in [0, 1]
        cx = x0 + plot_w * t
        cy = baseline_y - v * plot_h
        line_coords.extend((cx, cy))
        if v > peak_v:
            peak_v = v
            peak_pt = (cx, cy)

    canvas.create_polygon(x0, baseline_y, *line_coords, x1, baseline_y, fill="#dbeafe", outline="")
    canvas.create_line(*line_coords, fill="#3b82f6", width=2, smooth=True)
    canvas.create_line(x0, baseline_y, x1, baseline_y, fill="#94a3b8")

    canvas.create_oval(peak_pt[0] - 3, peak_pt[1] - 3, peak_pt[0] + 3, peak_pt[1] + 3, fill="#2563eb", outline="")
    canvas.create_text(
        (x0 + x1) / 2, 4, anchor="n", font=FONT_SMALL_ITALIC, fill=TEXT_PRIMARY,
        text=spec.get("peak_label", f"{peak:.1f} {unit}"),
    )

    if support_type == "cantilever":
        # Free end at x0 (no glyph -- nothing to draw), fixed end at x1.
        _draw_fixed_support(canvas, x1, baseline_y - 10, baseline_y + 10)
    else:
        _draw_pin_support(canvas, x0, baseline_y)
        _draw_pin_support(canvas, x1, baseline_y)

    canvas.create_text(x0, height - 4, anchor="sw", font=FONT_SMALL, fill=TEXT_MUTED, text="0")
    canvas.create_text(x1, height - 4, anchor="se", font=FONT_SMALL, fill=TEXT_MUTED, text=f"{span_m:.1f} m")


def draw_shear_diagram(canvas: tk.Canvas, spec: dict, width: int) -> None:
    """Shear force diagram: straight line (see _shear_shape_fn) -- two-
    sided (sign change at midspan) for a simply-supported UDL span, or a
    single-sided ramp for a cantilever."""
    canvas.delete("all")
    span_m = spec["span_m"]
    support_type = spec.get("support_type", "simply_supported")
    peak = spec.get("peak_value") or 0

    top_pad, plot_h, bottom_pad, left_pad, right_pad = 22, 90, 26, 16, 16
    height = top_pad + plot_h + bottom_pad
    canvas.configure(width=width, height=height)

    x0, x1 = left_pad, width - right_pad
    plot_w = x1 - x0
    two_sided = support_type != "cantilever"
    baseline_y = top_pad + plot_h / 2 if two_sided else top_pad + plot_h
    half_h = plot_h / 2 - 4 if two_sided else plot_h - 6

    shape = _shear_shape_fn(support_type)
    n = 40
    line_coords = []
    for i in range(n + 1):
        t = i / n
        v = shape(t)  # in [-1, 1] or [0, 1]
        cx = x0 + plot_w * t
        cy = baseline_y - v * half_h
        line_coords.extend((cx, cy))

    canvas.create_polygon(x0, baseline_y, *line_coords, x1, baseline_y, fill="#dcfce7", outline="")
    canvas.create_line(*line_coords, fill="#16a34a", width=2)
    canvas.create_line(x0, baseline_y, x1, baseline_y, dash=(3, 2), fill="#94a3b8")

    if two_sided:
        canvas.create_text(x0 + 4, top_pad, anchor="nw", font=FONT_SMALL_ITALIC, fill="#166534",
                            text=f"+{peak:.1f} kN")
        canvas.create_text(x1 - 4, top_pad + plot_h, anchor="se", font=FONT_SMALL_ITALIC, fill="#166534",
                            text=f"\u2212{peak:.1f} kN")
    else:
        canvas.create_text((x0 + x1) / 2, 4, anchor="n", font=FONT_SMALL_ITALIC, fill="#166534",
                            text=spec.get("peak_label", f"{peak:.1f} kN"))

    canvas.create_text(x0, height - 4, anchor="sw", font=FONT_SMALL, fill=TEXT_MUTED, text="0")
    canvas.create_text(x1, height - 4, anchor="se", font=FONT_SMALL, fill=TEXT_MUTED, text=f"{span_m:.1f} m")


def draw_beam_diagram(canvas: tk.Canvas, spec: dict, width: int) -> None:
    """Dispatches to draw_moment_diagram/draw_shear_diagram by
    spec['subtype'] -- the single entry point GraphCard calls for
    type == 'beam_diagram'."""
    if spec.get("subtype") == "shear":
        draw_shear_diagram(canvas, spec, width)
    else:
        draw_moment_diagram(canvas, spec, width)
