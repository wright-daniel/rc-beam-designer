"""
ui/design_review_panel.py — the "Professional Review" widget
(Capability EC-002).

A thin GUI adapter, following ui/ai_panel.py's exact pattern: it never
talks to a provider directly (only ai.AIService) and never computes a
drawing or an engineering result itself.

Engineering Workspace Integration sprint: this panel now lives inside its
own collapsible "Professional Review" section (renamed from "Engineering
Design Review" -- the Results hierarchy now reads as one continuous
report: Overall Verdict -> Design Summary -> Beam Drawing -> Engineering
Interpretation -> Professional Review -> Detailed Engineering), and it no
longer has its own "Engineering Design Review" button -- expanding the
section IS the request, via run() wired to the wrapping
CollapsibleSection's on_expand (see main.py's BeamTab.__init__). run() is
safe to call repeatedly: it only issues a new AI request when the result
has changed since the last one it rendered.

Like ui/drawing_panel.py (and unlike ai_panel.py), this needs both the
original inputs and the verified result — EC-002's Context Builder builds
the same drawing context drawing_panel.py does (see
ai/capabilities/engineering_design_review/context_builder.py), which in
turn needs b/D/cover from inputs (design_beam() doesn't echo them back).

Per EC-002 Stage 3, the review renders as six labeled sections rather
than one blended paragraph — the structured counterpart of ai_panel.py's
two-section Facts/Interpretation split.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Optional

from ai import AIRequest, AITask, get_ai_service
from ai.capabilities.engineering_design_review.context_builder import (
    ContextBuilderError,
    build_context,
)
from ui.theme import FONT_CARD, FONT_BODY, SPACE_XS, SPACE_SM, SPACE_MD

# (section key, display title) — order matches EC-002's "Engineering
# Review Structure" exactly.
_SECTIONS: tuple[tuple[str, str], ...] = (
    ("overall_review", "1. Overall Review"),
    ("structural_behaviour", "2. Structural Behaviour"),
    ("drawing_review", "3. Drawing Review"),
    ("code_compliance", "4. Code Compliance"),
    ("engineering_observations", "5. Engineering Observations"),
    ("closing_summary", "6. Closing Summary"),
)


class EngineeringReviewPanel(ttk.Frame):
    """Drop this into a collapsible section in the Results panel (Beam
    only today — see EC-002's Overall Workflow, which is beam-specific
    end to end)."""

    def __init__(self, parent, member_type: str = "beam"):
        super().__init__(parent)
        self.member_type = member_type
        self._inputs: Optional[dict[str, Any]] = None
        self._result: Optional[dict[str, Any]] = None
        # See ai_panel.py's AIExplanationPanel._stale for the same pattern:
        # True whenever there's a verified result this panel hasn't yet
        # rendered a review for.
        self._stale = False

        self._texts: dict[str, tk.Text] = {}
        row = 0
        for key, title in _SECTIONS:
            ttk.Label(self, text=title, font=FONT_CARD).grid(
                row=row, column=0, sticky="w"
            )
            row += 1
            text = tk.Text(
                self, height=3, wrap="word", state="disabled", font=FONT_BODY,
                relief="flat", borderwidth=1, padx=SPACE_SM, pady=SPACE_SM,
                highlightthickness=1, highlightbackground="#e2e8f0",
            )
            text.grid(row=row, column=0, sticky="nsew", pady=(SPACE_XS, SPACE_MD))
            self._texts[key] = text
            row += 1

        self.grid_columnconfigure(0, weight=1)
        self._render_message("Run a design to see the professional review.")

    def set_result(self, inputs: dict[str, Any], result: dict[str, Any]) -> None:
        """Called by the owning tab whenever a new verified beam result is
        available. Does not trigger a review by itself -- run() does that,
        called by the wrapping CollapsibleSection on expand."""
        self._inputs = inputs
        self._result = result
        self._stale = True
        self._render_message("Expand to generate the professional review.")

    def run(self) -> None:
        """Generate (or re-reveal) the review for the current result.
        Called every time the wrapping section is expanded; a no-op if
        there's nothing new to review, so repeated expand/collapse is free
        after the first real request."""
        if self._inputs is None or self._result is None:
            self._render_message("Run a design to see the professional review.")
            return
        if not self._stale:
            return  # already showing an up-to-date review

        try:
            context = build_context(self._inputs, self._result, self.member_type)
        except ContextBuilderError as exc:
            self._render_message(f"Professional Review unavailable: {exc}")
            return

        service = get_ai_service()
        if not service.is_ready():
            self._render_message(
                "Professional Review is unavailable. See Settings \u2192 AI."
            )
            return

        self._render_message("Thinking...", pending=True)

        request = AIRequest(task=AITask.DESIGN_REVIEW, context=context)
        service.ask_async(request, on_done=self._on_ai_done, widget=self)

    def _on_ai_done(self, response):
        if response.success and response.sections:
            self._stale = False
            for key, _title in _SECTIONS:
                self._set_text(self._texts[key], response.sections.get(key, ""))
        else:
            self._render_message(
                response.error_message or "Professional Review is unavailable."
            )

    def _render_message(self, message: str, pending: bool = False):
        """Puts `message` in the first section's box and clears the rest
        — used for the initial/idle state and for error states. When
        `pending` is True the same message (e.g. "Thinking...") is shown
        in every box instead, so the whole panel visibly reflects the
        in-flight request."""
        for i, (key, _title) in enumerate(_SECTIONS):
            if pending:
                self._set_text(self._texts[key], message)
            else:
                self._set_text(self._texts[key], message if i == 0 else "")

    @staticmethod
    def _set_text(widget: tk.Text, text: str):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.config(state="disabled")
