"""
ui/formatting.py
Design-driver narrative builders and PDF text sanitisers.
No tkinter dependency.
"""


def _design_driver_text(result):
    """Returns the narrative BODY only (no leading 'Design Driver' header)
    -- this is used as the value half of a ('Design Driver:', value) row
    in build_column_summary_rows's kv-card, where the row label already
    supplies the heading.
    """
    driver = result.get("designDriver")
    checks = result.get("checks", {})
    if not driver:
        return "No single check dominates -- comfortable margin across all checks."

    check = checks.get(driver["key"], {})
    required, provided = check.get("required"), check.get("provided")
    label, status, margin = driver["label"], driver["status"], driver["marginRatio"]
    sign = "exceeds" if margin > 0 else "below"
    margin_pct = abs(margin) * 100

    if driver["key"] == "loadCapacity":
        demand, capacity = required, provided
        body = f"Demand = {demand:.0f} kN\nCapacity = {capacity:.0f} kN\n"
        body += (
            f"Deficit = {demand - capacity:.0f} kN" if demand > capacity
            else f"Margin = {capacity - demand:.0f} kN"
        )
        return f"Load Capacity governs.\n\n{body}"

    if driver["key"] == "minimumSteel":
        if abs(margin) < 0.01:
            return (
                "Minimum Steel Requirement governs.\n\n"
                f"Actual demand requires only {result['astRequired']:.0f} mm\u00b2,\n"
                f"but code minimum requires {required:.0f} mm\u00b2."
            )
        return (
            "Minimum Steel Requirement governs.\n\n"
            f"Ast,min = {required:.0f} mm\u00b2\nAst Provided = {provided:.0f} mm\u00b2\n"
            f"Shortfall = {required - provided:.0f} mm\u00b2"
        )

    if driver["key"] == "maximumSteel":
        return (
            "Maximum Steel Limit governs.\n\n"
            f"Ast,max = {required:.0f} mm\u00b2\nAst Provided = {provided:.0f} mm\u00b2\n"
            f"Excess = {provided - required:.0f} mm\u00b2"
        )

    if driver["key"] == "minimumBarCount":
        return (
            "Minimum Bar Count governs.\n\n"
            f"Required = {required:.0f} bars\nProvided = {provided:.0f} bars"
        )

    if driver["key"] == "tieDiameter":
        return (
            "Tie Diameter governs.\n\n"
            f"Required = {required:.0f} mm\nProvided = {provided:.0f} mm"
        )

    if driver["key"] == "spiralDiameter":
        return (
            "Spiral Diameter governs.\n\n"
            f"Required \u2265 {required:.0f} mm\nProvided = {provided:.0f} mm"
        )

    if driver["key"] == "helixVolumeRatio":
        return (
            "Helix Volume Ratio governs (IS 456 Cl. 39.4.1).\n\n"
            f"Required \u2265 {required:.5f}\nProvided = {provided:.5f}\n\n"
            "The 5% capacity enhancement (IS 456 Cl. 39.4) has not been\n"
            "applied. Reduce pitch or increase spiral bar diameter."
        )

    if driver["key"] == "barArrangementFeasibility":
        return (
            "Bar Spacing governs.\n\n"
            f"Required clear spacing = {required:.0f} mm\n"
            f"Available clear spacing = {provided:.0f} mm"
        )

    # Fallback for any future check added to _DESIGN_DRIVER_DIRECTION
    # without a dedicated template above -- same generic phrasing the old
    # implementation always used, kept only as a safety net.
    return f"{label} ({status}, {margin_pct:.0f}% {sign} limit)"


def _footing_design_driver_text(result):
    """Returns the narrative BODY only (no leading 'Design Driver' header)
    -- value half of a ('Design Driver:', value) row on Footing's Design
    Summary card, same as Column's driver_text.
    """
    driver = result.get("designDriver")
    checks = result.get("checks", {})
    if not driver:
        return "No single check dominates -- comfortable margin across all checks."

    check = checks.get(driver["key"], {})
    required, provided = check.get("required"), check.get("provided")
    label = driver["label"]
    unit = check.get("unit", "")

    if driver["key"] == "bearingPressure":
        return (
            "Bearing Pressure governs.\n\n"
            f"Bearing pressure (q) = {provided:.4f} {unit}\n"
            f"Safe bearing capacity (SBC) = {required:.4f} {unit}"
        )

    if driver["key"] == "oneWayShear":
        return (
            "One-Way Shear governs.\n\n"
            f"\u03c4v = {provided:.4f} {unit}\n\u03c4c = {required:.4f} {unit}"
        )

    if driver["key"] == "punchingShear":
        return (
            "Punching Shear governs.\n\n"
            f"\u03c4v = {provided:.4f} {unit}\n\u03c4c (punching) = {required:.4f} {unit}"
        )

    if driver["key"] == "flexure":
        return (
            "Flexure governs.\n\n"
            f"Ast,required = {required:.0f} {unit}\nAst,provided = {provided:.0f} {unit}"
        )

    if driver["key"] == "minimumSteel":
        return (
            "Minimum Steel Requirement governs.\n\n"
            f"Ast,min = {required:.0f} {unit}\nAst Provided = {provided:.0f} {unit}"
        )

    if driver["key"] == "maximumSteel":
        return (
            "Maximum Steel Limit governs.\n\n"
            f"Ast,max = {required:.0f} {unit}\nAst Provided = {provided:.0f} {unit}"
        )

    if driver["key"] == "barSpacing":
        return (
            "Bar Spacing governs.\n\n"
            f"Spacing used = {provided:.0f} {unit}\nMax spacing allowed = {required:.0f} {unit}"
        )

    if driver["key"] == "developmentLength":
        return (
            "Development Length governs.\n\n"
            f"Ld,required = {required:.0f} {unit}\nAvailable straight length = {provided:.0f} {unit}"
        )

    return f"{label} ({driver['status']})"


def _pdf_try_import():
    """Lazy import reportlab; return True/False so the caller can show a
    helpful error if it is absent rather than crashing with an ImportError."""
    try:
        import reportlab  # noqa: F401
        return True
    except ImportError:
        return False


_PDF_SAFE_GLYPHS = {
    "\u2713": "[OK]",       # ✓
    "\u26a0": "[!]",        # ⚠
    "\u2022": "-",          # •
    "\u2192": "->",         # →
    "\u2191": "^",          # ↑
    "\u2193": "v",          # ↓
    "\u2502": "|",          # │
}


def _pdf_safe(text):
    """Replace symbols Helvetica can't render with ASCII-safe equivalents."""
    for bad, good in _PDF_SAFE_GLYPHS.items():
        text = text.replace(bad, good)
    return text


_DESIGN_DRIVER_IMPLICATIONS = {
    "flexure": (
        "Reducing footing size would increase bending demand and may "
        "require additional reinforcement."
    ),
    "oneWayShear": (
        "Shear capacity is depth-dependent; reducing footing depth without "
        "re-checking one-way shear is not recommended."
    ),
    "punchingShear": (
        "Punching shear capacity is depth-dependent; reducing footing depth "
        "without re-checking punching shear is not recommended."
    ),
    "bearingPressure": (
        "Reducing footing plan size would raise bearing pressure further "
        "toward the safe bearing capacity."
    ),
    "minimumSteel": (
        "Reinforcement is governed by the IS 456 minimum rather than "
        "flexural demand; this is normal for lightly loaded footings."
    ),
    "maximumSteel": (
        "Reinforcement is approaching the maximum steel limit; a larger "
        "bar spacing or footing size would relieve this."
    ),
    "barSpacing": (
        "Bar spacing is close to its detailing limit; a wider footing or "
        "smaller bar diameter would relieve this."
    ),
    "developmentLength": (
        "Available straight length is close to the required development "
        "length; a larger footing projection or bend/hook anchorage would "
        "relieve this."
    ),
}


def _build_footing_design_driver_narrative(result):
    """Return a list of Paragraph-ready strings narrating the design driver.

    Line 1: which check governs and at what utilization (from designDriver,
            matched against criticalityRanking[0] for its classification).
    Line 2: the secondary check, if criticalityRanking has a second entry.
    Line 3: a one-line engineering implication of changing footing size,
            keyed off the governing check (P9.6 implication library above).

    minimumSteel needs special handling: the same check key covers two
    different situations -- (a) provided steel sits exactly at the IS 456
    minimum because flexural demand falls short of it (benign, flagged by
    reinforcementEfficiency["governingByMinimumSteel"]), and (b) provided
    steel is actually below the required minimum, an UNSAFE shortfall.
    Using the benign "this is normal" wording for case (b) would describe
    a real failure as expected behaviour, so the driver's own status is
    checked first.
    """
    driver = result.get("designDriver")
    ranking = result.get("criticalityRanking", [])

    if not driver or not ranking:
        return ["No governing check could be determined."]

    top = ranking[0]
    top_pct = top.get("percent", "N/A")
    lines = [f"<b>{top['label']}</b> governs at {top_pct} utilization."]

    if len(ranking) > 1:
        second = ranking[1]
        lines.append(
            f"{second['label']} is secondary at {second.get('percent', 'N/A')} utilization."
        )

    driver_key = driver.get("key")
    min_steel_deficient = result.get("reinforcementEfficiency", {}).get("minimumSteelDeficient", False)
    if driver_key == "minimumSteel" and min_steel_deficient:
        lines.append(
            "Provided reinforcement is below the IS 456 minimum steel "
            "requirement. Increase the provided steel area to meet the "
            "code minimum before detailing."
        )
    else:
        implication = _DESIGN_DRIVER_IMPLICATIONS.get(driver_key)
        if implication:
            lines.append(implication)
        elif driver.get("status") == "UNSAFE":
            # Generic UNSAFE fallback for any driver key without a specific
            # implication string above -- never silent on a failed check.
            lines.append(
                f"{top['label']} exceeds its IS 456 limit; the design "
                "requires revision before detailing."
            )

    return lines