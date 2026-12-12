"""
ui/ai_panel.py — the "Engineering Interpretation" widget (Capability EC-001).

This is a thin GUI adapter. It never talks to a provider directly — only to
ai.AIService — and it never touches an engineering module. It only ever
receives an already-computed, already-verified result dict from whichever
tab owns it (set via set_result()).

Per EC-001's Output Structure, Facts and Interpretation are rendered as two
visually separate sections, not one blended paragraph.

Engineering Workspace Integration sprint: this panel no longer has its own
"Engineering Explanation" button. Results/Drawing/Explanation/Review used
to read as four separate mini-applications, each demanding its own click
even after a section was already expanded -- "expand the section, then
find and click a second button inside it" was one interaction wearing two
steps. Now the panel is inert until its owning tab calls run() (wired to
the wrapping CollapsibleSection's on_expand -- see main.py's
BeamTab.__init__): expanding "Engineering Interpretation" IS the request.
run() is safe to call more than once (e.g. re-expanding after collapsing)
-- it only actually issues a new AI request when the result has changed
since the last one it rendered, so re-opening the section is instant.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Optional

from ai import AIRequest, AITask, get_ai_service
from ai.capabilities.engineering_explanation.context_builder import (
    ContextBuilderError,
    build_context,
)
from ui.theme import FONT_CARD, FONT_BODY, SPACE_XS, SPACE_SM, SPACE_MD


class AIExplanationPanel(ttk.Frame):
    """Drop this into any tab (Beam today; Column/Slab/Footing once their
    own capability work is done — see Sprint 1 Non-Goals).

    Styled as an ordinary Result Card (same fonts/spacing as Design
    Summary, Recommendations, etc. -- see ui/theme.py) rather than as a
    visually separate mini-application, per the UI Modernization Sprint's
    "The AI Panel ... should become another Result Card, not another
    application."
    """

    def __init__(self, parent, member_type: str = "beam"):
        super().__init__(parent)
        self.member_type = member_type
        self._result: Optional[dict[str, Any]] = None
        # True whenever there's a verified result this panel hasn't yet
        # rendered an explanation for -- set by set_result(), cleared once
        # run() successfully renders that result. Lets run() be called on
        # every section-expand (cheap, idempotent) rather than needing its
        # own "did I already do this" button state.
        self._stale = False

        ttk.Label(self, text="What the design shows", font=FONT_CARD).grid(
            row=0, column=0, sticky="w"
        )
        self.facts_text = tk.Text(
            self, height=5, wrap="word", state="disabled", font=FONT_BODY,
            relief="flat", borderwidth=1, padx=SPACE_SM, pady=SPACE_SM,
            highlightthickness=1, highlightbackground="#e2e8f0",
        )
        self.facts_text.grid(row=1, column=0, sticky="nsew", pady=(SPACE_XS, SPACE_MD))

        ttk.Label(self, text="What this means", font=FONT_CARD).grid(
            row=2, column=0, sticky="w"
        )
        self.interpretation_text = tk.Text(
            self, height=4, wrap="word", state="disabled", font=FONT_BODY,
            relief="flat", borderwidth=1, padx=SPACE_SM, pady=SPACE_SM,
            highlightthickness=1, highlightbackground="#e2e8f0",
        )
        self.interpretation_text.grid(row=3, column=0, sticky="nsew", pady=(SPACE_XS, 0))

        self.grid_columnconfigure(0, weight=1)
        self._render_unavailable("Run a design to see the engineering interpretation.")

    def set_result(self, result: dict[str, Any]) -> None:
        """Called by the owning tab whenever a new verified result is
        available. Does not trigger an explanation by itself -- run() does
        that, called by the wrapping CollapsibleSection on expand."""
        self._result = result
        self._stale = True
        self._render_unavailable("Expand to generate the engineering interpretation.")

    def run(self) -> None:
        """Generate (or re-reveal) the explanation for the current result.
        Called every time the wrapping section is expanded; a no-op if
        there's nothing new to explain, so repeated expand/collapse is
        free after the first real request."""
        if self._result is None:
            self._render_unavailable("Run a design to see the engineering interpretation.")
            return
        if not self._stale:
            return  # already showing an up-to-date explanation

        try:
            context = build_context(self._result, self.member_type)
        except ContextBuilderError as exc:
            self._render_unavailable(f"Engineering Interpretation unavailable: {exc}")
            return

        service = get_ai_service()
        if not service.is_ready():
            self._render_unavailable("Engineering Interpretation is unavailable. See Settings \u2192 AI.")
            return

        self._render_pending()

        request = AIRequest(task=AITask.EXPLAIN_RESULT, context=context)
        service.ask_async(request, on_done=self._on_ai_done, widget=self)

    def _on_ai_done(self, response):
        if response.success:
            self._stale = False
            self._set_text(self.facts_text, response.facts)
            self._set_text(self.interpretation_text, response.interpretation)
        else:
            self._render_unavailable(response.error_message)

    def _render_pending(self):
        self._set_text(self.facts_text, "Thinking...")
        self._set_text(self.interpretation_text, "")

    def _render_unavailable(self, message: str):
        self._set_text(self.facts_text, message)
        self._set_text(self.interpretation_text, "")

    @staticmethod
    def _set_text(widget: tk.Text, text: str):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.config(state="disabled")
