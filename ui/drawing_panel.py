"""
ui/drawing_panel.py — the beam cross-section drawing widget (Beam only,
per Sprint 5/6 scope). A thin GUI adapter: it never computes geometry
itself, only calls drawing.context_builder + drawing.tk_canvas_renderer,
exactly the way ui/ai_panel.py never generates its own text.

Unlike ai_panel.py, this needs both the original inputs and the verified
result (design_beam() doesn't echo b/D/cover back) — see
drawing/context_builder.py's docstring for why.

Sprint 9: renders automatically whenever a new verified result arrives,
instead of waiting for a manual "Show Drawing" click. The drawing is a
deterministic, instant re-serialization of already-verified data (unlike
the AI panel, which makes a real network/async call) — so unlike
ai_panel.py, there's no cost or latency reason to gate it behind a
button. It's just another engineering output; it updates when the others
do.

Sprint 10 (bug fix): the canvas was a fixed 440x620 viewport with no
Scrollbar attached, even though tk_canvas_renderer.py has always set a
correct scrollregion matching the drawing's true size. Larger or more
detailed drawings (dimension lines, metadata labels, congestion/
compression notes) were silently clipped at the bottom with no way to
reach them. Fixed by wrapping the canvas in the same Canvas/Scrollbar
convention already used for the Results panel (ui/widgets.py's
make_scrollable_results_panel) rather than inventing a second pattern —
here the canvas IS the content (the drawing surface itself), so there's
no separate inner_frame to wrap; the Scrollbars attach directly to the
same canvas draw_beam_cross_section() draws onto.

UI Modernization Sprint ("Beam Drawing Issue"): the 440x620 viewport made
the drawing the single largest element on the page despite being a
supporting illustration, referenced only occasionally. The embedded
canvas is now a small, fixed DRAWING_PREVIEW_W x DRAWING_PREVIEW_H
preview (ui/theme.py); a "🔍 Zoom" button opens the same drawing full
size in a popup window, matching how CAD preview panes behave. Nothing
about the drawing's own geometry/rendering changed — this is the same
draw_beam_cross_section() call, aimed at a bigger canvas.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Optional

from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.tk_canvas_renderer import draw_beam_cross_section
from ui.theme import (
    FONT_BODY, SPACE_SM,
    DRAWING_PREVIEW_W, DRAWING_PREVIEW_H, DRAWING_POPUP_W, DRAWING_POPUP_H,
)


class BeamDrawingPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self._inputs: Optional[dict[str, Any]] = None
        self._result: Optional[dict[str, Any]] = None
        self._popup: Optional[tk.Toplevel] = None
        self._popup_canvas: Optional[tk.Canvas] = None

        toolbar = ttk.Frame(self)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, SPACE_SM))
        toolbar.columnconfigure(0, weight=1)

        self.status_label = ttk.Label(
            toolbar, text="Run a design to see the beam drawing.", font=FONT_BODY,
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.zoom_btn = ttk.Button(
            toolbar, text="\U0001f50d Zoom", command=self._open_zoom_popup, state="disabled",
        )
        self.zoom_btn.grid(row=0, column=1, sticky="e")

        # Fixed, deliberately small embedded preview (ui/theme.py) — an
        # illustration supporting the calculations, not the page's
        # centerpiece. "🔍 Zoom" opens the same drawing full size.
        self.canvas = tk.Canvas(self, width=DRAWING_PREVIEW_W, height=DRAWING_PREVIEW_H,
                                 bg="white", highlightthickness=1, highlightbackground="gray")
        self.vscrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.hscrollbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vscrollbar.set,
                               xscrollcommand=self.hscrollbar.set)

        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.vscrollbar.grid(row=1, column=1, sticky="ns")
        self.hscrollbar.grid(row=2, column=0, sticky="ew")
        self.canvas.grid_remove()
        self.vscrollbar.grid_remove()
        self.hscrollbar.grid_remove()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Mouse wheel bound only while the pointer is over this panel, same
        # convention as make_scrollable_results_panel — otherwise scrolling
        # the drawing would hijack the wheel for the rest of the window.
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)
        self.canvas.bind("<Configure>", lambda _e: self._update_scrollbar_visibility())

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_linux(self, event):
        self.canvas.yview_scroll(-1 if event.num == 4 else 1, "units")

    def _bind_wheel(self, _event):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel_linux)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel_linux)

    def _unbind_wheel(self, _event):
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def set_result(self, inputs: dict[str, Any], result: dict[str, Any]) -> None:
        """Called by the owning tab whenever a new verified beam result is
        available. Renders immediately — see module docstring for why
        this differs from ai_panel's click-to-explain pattern."""
        self._inputs = inputs
        self._result = result
        self._render()

    def _render(self):
        if self._inputs is None or self._result is None:
            return
        try:
            context = build_beam_drawing_context(self._inputs, self._result)
        except DrawingContextError as exc:
            self.status_label.config(text=f"Drawing unavailable: {exc}")
            self.canvas.grid_remove()
            self.vscrollbar.grid_remove()
            self.hscrollbar.grid_remove()
            self.zoom_btn.config(state="disabled")
            self._close_zoom_popup()
            return

        draw_beam_cross_section(self.canvas, context)
        self.canvas.grid()
        self.status_label.config(text="")
        self.zoom_btn.config(state="normal")
        # Scrollbars only appear when content actually overflows the
        # visible viewport -- most real drawings fit comfortably at the
        # panel's normal size, and a scrollbar sitting there unused reads
        # as visual noise. winfo_width/height need the geometry manager to
        # have actually run first, hence after_idle rather than reading
        # them immediately.
        self.after_idle(self._update_scrollbar_visibility)

        # If the zoom popup is already open (engineer tweaked inputs and
        # re-ran the design without closing it), keep it in sync rather
        # than leaving it showing the previous design.
        if self._popup is not None and self._popup_canvas is not None:
            draw_beam_cross_section(self._popup_canvas, context)

    def _open_zoom_popup(self):
        if self._inputs is None or self._result is None:
            return
        try:
            context = build_beam_drawing_context(self._inputs, self._result)
        except DrawingContextError:
            return

        if self._popup is not None:
            # Already open -- just bring it to the front instead of
            # stacking a second copy.
            self._popup.lift()
            self._popup.focus_force()
            return

        popup = tk.Toplevel(self)
        popup.title("Beam Drawing")
        popup.geometry(f"{DRAWING_POPUP_W}x{DRAWING_POPUP_H}")
        popup.protocol("WM_DELETE_WINDOW", self._close_zoom_popup)

        canvas = tk.Canvas(popup, bg="white", highlightthickness=0)
        vsb = ttk.Scrollbar(popup, orient="vertical", command=canvas.yview)
        hsb = ttk.Scrollbar(popup, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        popup.columnconfigure(0, weight=1)
        popup.rowconfigure(0, weight=1)

        draw_beam_cross_section(canvas, context)

        self._popup = popup
        self._popup_canvas = canvas

    def _close_zoom_popup(self):
        if self._popup is not None:
            self._popup.destroy()
        self._popup = None
        self._popup_canvas = None

    def _update_scrollbar_visibility(self):
        region = self.canvas.cget("scrollregion")
        if not region:
            return
        _, _, content_w, content_h = (float(v) for v in region.split())
        viewport_w = self.canvas.winfo_width()
        viewport_h = self.canvas.winfo_height()

        if content_h > viewport_h + 1:
            self.vscrollbar.grid()
        else:
            self.vscrollbar.grid_remove()

        if content_w > viewport_w + 1:
            self.hscrollbar.grid()
        else:
            self.hscrollbar.grid_remove()
