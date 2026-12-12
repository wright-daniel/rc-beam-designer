"""
ui/colors.py
Color constants and verdict/utilization helpers.
No tkinter dependency.
"""


_VERDICT_BREAKDOWN_ICONS = {
    "SAFE": ("\u2713", "safe"),
    "DETAILING REQUIRED": ("\u26a0", "detailing"),
    "UNSAFE": ("\u2717", "unsafe"),
    "NOT EVALUATED": ("\u25cf", "neutral"),
}


_BAR_FIT_COLORS = {
    "Excellent Fit": "#15803d",
    "Good Fit": "#b45309",
    "Congested": "#b91c1c",
}


_CONSTRUCTABILITY_COLORS = {
    "Excellent": "#15803d",
    "Good": "#b45309",
    "Congested": "#b91c1c",
}


def _utilization_color(ratio):
    """Sprint 2.2.2: 4-band color for the Capacity Utilization row,
    distinct from the 3-band SAFE/DETAILING REQUIRED/UNSAFE palette used
    elsewhere -- utilization specifically wants a finer-grained "how
    close to the edge" read (a column at 91% and one at 60% are both
    structurally SAFE, but aren't equally close to trouble), so this adds
    an orange band between amber and red rather than reuse the 3-band set.
    Thresholds: <75% green, 75-90% yellow, 90-100% orange, >100% red.
    Returns None if ratio is None (caller falls back to the default color).
    """
    if ratio is None:
        return None
    pct = ratio * 100
    if pct < 75:
        return "#15803d"   # green
    if pct < 90:
        return "#ca8a04"   # yellow
    if pct <= 100:
        return "#c2410c"   # orange
    return "#b91c1c"        # red


def verdict_label_color(verdict):
    # PASS/FAIL is the legacy two-state verdict still used by Footing --
    # left untouched. Beam, Slab, and Column 2.0 report SAFE/UNSAFE/
    # DETAILING REQUIRED (see beam_design._compute_verdict /
    # slab_design._compute_slab_verdict / column_design._compute_verdict)
    # -- DETAILING REQUIRED gets the same amber used for that status in
    # the checks tree, since it isn't a structural failure. Anything
    # unrecognised falls back to red.
    return {
        "PASS": "#15803d",
        "SAFE": "#15803d",
        "FAIL": "#b91c1c",
        "UNSAFE": "#b91c1c",
        "DETAILING REQUIRED": "#b45309",
    }.get(verdict, "#b91c1c")