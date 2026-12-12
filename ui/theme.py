"""
ui/theme.py — RCDesignSuite's single design language.

Central typography, spacing, and dimension tokens for every ui/ module and
every tab in main.py. This is the direct implementation of the UI
Modernization Sprint's Master Refactoring Prompt: "Eliminate all
hard-coded fonts, padding, spacing, and colours by introducing a
centralized UI theme" / "No widget is allowed to hardcode fonts."

Before this module existed, the app had accumulated roughly a dozen ad
hoc (family, size, weight) tuples scattered across main.py and ui/*.py
(Segoe UI at 7, 8, 9, 10, 12, 13, 15, and 20pt, in bold/italic/plain
variants, plus a few bare `ttk.Label(...)` calls that fell back to the Tk
platform default). Windows 11's own type system uses about five sizes
(Page Title / Section / Card title / Body / Caption) — this module
mirrors that discipline: every font used anywhere in the app is one of
the names below, nothing else.

Nothing here has a tkinter import -- ui/colors.py already established
that presentation *data* modules stay Tk-free, and font tuples are just
data (a plain 3-tuple ttk/tk widgets accept directly), so this module
follows the same rule.
"""

FONT_FAMILY = "Segoe UI"
FONT_FAMILY_MONO = "Consolas"

# ---------------------------------------------------------------------
# Typography — five sizes, matching the Master Refactoring Prompt's
# "approximately five font styles only" (Page Title / Section Header /
# Card Header / Body Text / Caption), plus one deliberate exception
# (FONT_VERDICT) and one utility (FONT_MONO) — see their docstrings.
# ---------------------------------------------------------------------

#: The application header ("RC Design Suite"). Used exactly once.
FONT_PAGE_TITLE = (FONT_FAMILY, 20, "bold")

#: Top-level section headers inside a Results panel — "Detailing Review"/
#: "Advanced Detailing", "Engineering Review", collapsible section
#: buttons ("[+] Recommendations"). One step below Page Title.
FONT_SECTION = (FONT_FAMILY, 12, "bold")

#: Card / sub-section titles — LabelFrame headings ("Design Summary",
#: "Design Checks"), kv-card row labels, recommendation card titles.
FONT_CARD = (FONT_FAMILY, 10, "bold")

#: Ordinary body text: input labels, entries, combobox values, plain
#: result sentences, table cells.
FONT_BODY = (FONT_FAMILY, 9)

#: Emphasized body text -- same size as FONT_BODY, bold weight. For
#: inline emphasis (e.g. "Suggested Actions" sub-heading) that doesn't
#: warrant a full card-title size step.
FONT_BODY_BOLD = (FONT_FAMILY, 9, "bold")

#: Captions, footnotes, per-action impact tags, scope disclaimers.
FONT_SMALL = (FONT_FAMILY, 8)
FONT_SMALL_ITALIC = (FONT_FAMILY, 8, "italic")

#: Fixed-width calculation breakdowns (Development Length Breakdown,
#: Deflection Breakdown) — the one place tabular alignment matters more
#: than matching the surrounding proportional-font body text.
FONT_MONO = (FONT_FAMILY_MONO, 9)

#: The verdict headline (SAFE / UNSAFE / DETAILING REQUIRED) is the
#: single most important word on the page, so it earns a size between
#: Page Title and Section rather than collapsing onto FONT_SECTION —
#: but every tab now shares this ONE value. (Previously: 7pt on Beam,
#: 15pt on Slab, 13pt on Column, 12pt on Footing — four different
#: sizes for the exact same role.)
FONT_VERDICT = (FONT_FAMILY, 16, "bold")


# ---------------------------------------------------------------------
# Spacing — one scale, used for every pady/padx in ui/ and main.py.
# ---------------------------------------------------------------------
SPACE_XS = 2
SPACE_SM = 4
SPACE_MD = 8
SPACE_LG = 12
SPACE_XL = 16

#: Standard LabelFrame/card padding.
CARD_PADDING = (SPACE_MD, SPACE_SM)

#: Standard vertical gap between major stacked result sections.
SECTION_GAP = (0, SPACE_LG)


# ---------------------------------------------------------------------
# Neutral text colors (referenced as bare hex strings ~10 times each
# across ui/widgets.py before this module existed). Not a full color
# system rename -- ui/colors.py already owns the semantic verdict/
# utilization palette -- just the handful of neutral grays used purely
# for text hierarchy (secondary label text, muted/disabled captions).
# ---------------------------------------------------------------------
TEXT_PRIMARY = "#1e293b"
TEXT_SECONDARY = "#475569"
TEXT_MUTED = "#6b7280"


# ---------------------------------------------------------------------
# Accent palette (UI Modernization Sprint — Hybrid Redesign, Stage 1).
#
# A single blue "chrome" accent, applied consistently to the primary
# action button, card/section title text, active-tab highlight, table
# headers, and KPI chip icons — the visual language of the Workspace
# Integration target mockup (RCDesignSuite2_Workspace-Integration).
#
# Deliberately kept separate from ui/colors.py, which owns the SEMANTIC
# verdict/utilization palette (SAFE=green / DETAILING REQUIRED=amber /
# UNSAFE=red, the 4-band utilization gradient, bar-fit colors). Nothing
# in this block is ever used to encode a pass/fail engineering result —
# it is pure branding/chrome, same rule ui/colors.py's own docstring
# already establishes for that module ("no tkinter dependency" / colors
# are data, not decoration mixed with meaning).
# ---------------------------------------------------------------------
ACCENT = "#3b82f6"
ACCENT_DARK = "#2563eb"
ACCENT_SOFT = "#eff6ff"    # light tint: active tab, hero/placeholder box
PAGE_BG = "#f8f9fa"        # reserved: tint for surfaces nested one level
                           # inside a white card (see widgets.populate_kpi_row)
                           # -- NOT the app's overall window background.
                           # See Stage 1 notes in RCDesignApp.__init__ for
                           # why a uniform white background was chosen over
                           # a two-tone grey-page/white-card scheme.
CARD_BG = "#ffffff"
CARD_BORDER = "#e2e8f0"


# ---------------------------------------------------------------------
# Input panel (Master Refactoring Prompt: "Input Panel")
#   "Reduce width to a fixed 300-330 px."
#   "Every row must have identical height."
#   "Every entry and combobox must have identical width."
# ---------------------------------------------------------------------
INPUT_PANEL_WIDTH = 320   # px — fixed, not proportional to window width
INPUT_LABEL_WIDTH = 22    # characters (~155px at FONT_BODY)
INPUT_ENTRY_WIDTH = 10    # characters (~75px at FONT_BODY)
INPUT_ROW_PADY = (5, 5)   # identical vertical padding on every input row


# ---------------------------------------------------------------------
# Drawing preview (Master Refactoring Prompt: "Beam Drawing")
#   "Reduce default size substantially. Use an embedded preview. Allow
#   expansion to a larger view when required."
# ---------------------------------------------------------------------
DRAWING_PREVIEW_W = 350
DRAWING_PREVIEW_H = 250
DRAWING_POPUP_W = 820
DRAWING_POPUP_H = 640
