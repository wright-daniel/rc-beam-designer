"""
ui/__init__.py

Presentation-layer package for RCDesignSuite.

Sub-modules:
    colors          Color constants and verdict/utilization helpers
    formatting      Design-driver narrative builders and PDF text sanitisers
    summary_cards   Executive summary card row builders (one per element)
    notes           Plain-text engineering note builders (one per element)
    recommendations Actionable recommendation card builders (one per element)
    tables          Advisory text builders (optimizer, size advisor, alternatives)
    report          PDF report generation (generate_footing_pdf_report)
    widgets         Tkinter widget factories and grid-population helpers

main.py imports from each submodule directly:
    from ui.colors         import verdict_label_color
    from ui.summary_cards  import build_beam_summary_rows
    ...

No eager re-exports here — keeping __init__.py light avoids the circular
import that arises when submodules import siblings (from .colors import ...)
while __init__.py simultaneously tries to import those same submodules.
"""
