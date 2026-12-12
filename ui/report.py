"""
ui/report.py
PDF report generation for RC design results.
All PDF logic lives here; the rest of the UI imports
generate_footing_pdf_report() / generate_beam_pdf_report() from this
module.

Requires reportlab (optional; guarded by _pdf_try_import).
"""
import datetime

from .formatting     import _pdf_try_import, _pdf_safe, _build_footing_design_driver_narrative
from .notes          import build_footing_notes, build_beam_notes
from .recommendations import build_footing_recommendations, build_recommendations
from .summary_cards  import build_beam_summary_rows
from .tables         import build_footing_optimizer_text, build_footing_size_advisor


def generate_footing_pdf_report(input_dict, result, alt_data, filepath):
    """P9.5: write a PDF design report to filepath.

    Sections (in order):
        1. Header / title block
        2. Input Data
        3. Design Summary (P9.1 card)
        4. Design Checks (all 8 checks)
        5. Criticality Ranking (P9.2)
        6. Engineering Notes (P9.3 observations)
        7. Recommendations (P9.4 actionable cards)
        8. Alternative Configurations summary
        9. Disclaimer footer

    All numbers come from fields footing_design.py already computed.
    No new engineering logic here — purely formatting.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        HRFlowable, KeepTogether,
    )
    from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT

    PAGE_W, PAGE_H = A4
    MARGIN = 20 * mm

    # ── Colour palette (IS engineering blue + status greens/reds) ──────────
    C_BLUE      = colors.HexColor("#1e3a5f")
    C_BLUE_LIGHT= colors.HexColor("#dbeafe")
    C_GREEN     = colors.HexColor("#15803d")
    C_AMBER     = colors.HexColor("#b45309")
    C_RED       = colors.HexColor("#b91c1c")
    C_GREY_BG   = colors.HexColor("#f8fafc")
    C_GREY_LINE = colors.HexColor("#e2e8f0")
    C_TEXT      = colors.HexColor("#1e293b")
    C_MUTED     = colors.HexColor("#64748b")

    def status_color(s):
        if s == "SAFE":            return C_GREEN
        if s == "UNSAFE":          return C_RED
        if s == "DETAILING REQUIRED": return C_AMBER
        return C_MUTED

    # ── Styles ──────────────────────────────────────────────────────────────
    base = getSampleStyleSheet()

    def S(name, **kw):
        """Clone 'Normal' and apply keyword overrides."""
        s = ParagraphStyle(name, parent=base["Normal"], **kw)
        return s

    sTitle     = S("sTitle",    fontSize=18, textColor=C_BLUE,
                   fontName="Helvetica-Bold", spaceAfter=2*mm, alignment=TA_LEFT)
    sSubtitle  = S("sSubtitle", fontSize=10, textColor=C_MUTED,
                   fontName="Helvetica", spaceAfter=4*mm)
    sSection   = S("sSection",  fontSize=11, textColor=C_BLUE,
                   fontName="Helvetica-Bold", spaceBefore=5*mm, spaceAfter=2*mm)
    sNormal    = S("sNormal",   fontSize=9,  textColor=C_TEXT,
                   fontName="Helvetica", leading=13)
    sSmall     = S("sSmall",    fontSize=8,  textColor=C_MUTED,
                   fontName="Helvetica", leading=11)
    sBold      = S("sBold",     fontSize=9,  textColor=C_TEXT,
                   fontName="Helvetica-Bold", leading=13)
    sGreen     = S("sGreen",    fontSize=9,  textColor=C_GREEN,
                   fontName="Helvetica-Bold", leading=13)
    sAmber     = S("sAmber",    fontSize=9,  textColor=C_AMBER,
                   fontName="Helvetica-Bold", leading=13)
    sRed       = S("sRed",      fontSize=9,  textColor=C_RED,
                   fontName="Helvetica-Bold", leading=13)

    def verdict_para_style(v):
        return sGreen if v == "SAFE" else (sRed if v == "UNSAFE" else sAmber)

    def status_para(txt, status):
        return Paragraph(txt, {
            "SAFE": sGreen, "UNSAFE": sRed, "DETAILING REQUIRED": sAmber
        }.get(status, sNormal))

    # ── Table style helpers ─────────────────────────────────────────────────
    def base_ts(header_bg=C_BLUE):
        return TableStyle([
            ("BACKGROUND",  (0, 0), (-1, 0),  header_bg),
            ("TEXTCOLOR",   (0, 0), (-1, 0),  colors.white),
            ("FONTNAME",    (0, 0), (-1, 0),  "Helvetica-Bold"),
            ("FONTSIZE",    (0, 0), (-1, 0),  8),
            ("FONTNAME",    (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE",    (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, C_GREY_BG]),
            ("GRID",        (0, 0), (-1, -1), 0.3, C_GREY_LINE),
            ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING",  (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING",   (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 3),
        ])

    # ── Document ────────────────────────────────────────────────────────────
    doc = SimpleDocTemplate(
        filepath, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
        title="RC Footing Design Report",
        author="RC Design Suite (IS 456:2000)",
    )

    story = []
    cw = PAGE_W - 2 * MARGIN    # content width

    # ── 1. Title block ───────────────────────────────────────────────────────
    now = datetime.datetime.now().strftime("%d %b %Y  %H:%M")
    story.append(Paragraph("RC Footing Design Report", sTitle))
    story.append(Paragraph(
        f"Isolated Square Footing  —  IS 456:2000  &nbsp;&nbsp;|&nbsp;&nbsp; {now}",
        sSubtitle,
    ))
    story.append(HRFlowable(width=cw, thickness=1.5, color=C_BLUE, spaceAfter=4*mm))

    # ── 2. Input Data ─────────────────────────────────────────────────────────
    story.append(Paragraph("1.  Input Data", sSection))
    input_rows = [
        ["Parameter", "Value"],
        ["Column load Pu",              f"{input_dict['pu']:.1f} kN"],
        ["Safe Bearing Capacity (SBC)", f"{input_dict['sbc']:.4f} N/mm\u00b2"],
        ["Concrete grade fck",          f"M{input_dict['fck']}"],
        ["Steel grade fy",              f"Fe{input_dict['fy']}"],
        ["Nominal cover",               f"{input_dict['cover']:.0f} mm"],
        ["Bar diameter",                f"\u00f8{input_dict['barDia']} mm"],
        ["Column size",                 f"{input_dict['columnB']:.0f} \u00d7 {input_dict['columnD']:.0f} mm"],
    ]
    t = Table(input_rows, colWidths=[cw * 0.55, cw * 0.45])
    t.setStyle(base_ts())
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 3. Design Summary Card (P9.1) ─────────────────────────────────────────
    story.append(Paragraph("2.  Design Summary", sSection))

    util       = result.get("utilization", {})
    bearing_r  = (util.get("bearingPressure") or {}).get("ratio")
    flexure_r  = (util.get("flexure")        or {}).get("ratio")
    oneway_r   = (util.get("oneWayShear")    or {}).get("ratio", 0.0)
    punching_r = (util.get("punchingShear")  or {}).get("ratio", 0.0)
    shear_r    = max(oneway_r, punching_r)
    shear_governing = "One-Way" if oneway_r >= punching_r else "Punching"

    ast_req  = result["astRequired"]
    ast_prov = result["astProvided"]
    eff      = (ast_req / ast_prov * 100) if ast_prov else 0.0
    reinf    = result.get("reinforcementEfficiency", {})
    if reinf.get("minimumSteelDeficient"):
        # P9.11: don't let a flexure-only efficiency band ("Excellent")
        # sit next to an UNSAFE verdict driven by minimumSteel -- name
        # the deficiency instead.
        steel_eff_str = f"{eff:.1f}% (Minimum Steel Deficiency)"
    elif reinf.get("governingByMinimumSteel"):
        steel_eff_str = f"{eff:.1f}% (Governed by Minimum Steel)"
    else:
        steel_eff_str = f"{eff:.1f}% ({reinf.get('classification', 'N/A')})"

    verdict      = result.get("verdict", "SAFE")
    driver       = result.get("designDriver")
    governing_lbl = driver["label"] if driver else "N/A"

    bearing_cls  = (util.get("bearingPressure") or {}).get("classification", "")
    flexure_cls  = (util.get("flexure")        or {}).get("classification", "")
    shear_cls    = ((util.get("oneWayShear") if oneway_r >= punching_r
                     else util.get("punchingShear")) or {}).get("classification", "")

    def pct_str(r, cls=""):
        if r is None:
            return "N/A"
        return f"{r * 100:.1f}%  ({cls})" if cls else f"{r * 100:.1f}%"

    summary_data = [
        ["Item", "Value"],
        ["Footing Size",
         f"{result['length']:.0f} \u00d7 {result['width']:.0f} \u00d7 {result['depth']:.0f} mm"],
        ["Concrete",           f"M{input_dict['fck']}"],
        ["Steel",              f"Fe{input_dict['fy']}"],
        ["Reinforcement",
         f"\u00f8{input_dict['barDia']} @ {result.get('spacing', 0):.0f} mm c/c (EW)"],
        ["Bearing Utilization",  pct_str(bearing_r, bearing_cls)],
        ["Flexure Utilization",  pct_str(flexure_r, flexure_cls)],
        [f"Shear Utilization ({shear_governing})",
                                 pct_str(shear_r, shear_cls)],
        ["Steel Efficiency",     steel_eff_str],
        ["Verdict",              verdict],
        ["Governing Check",      governing_lbl],
    ]

    ts_summary = base_ts()
    # Color-code verdict row
    verdict_row_idx = next(
        i for i, r in enumerate(summary_data) if r[0] == "Verdict"
    )
    ts_summary.add("TEXTCOLOR", (1, verdict_row_idx), (1, verdict_row_idx),
                   status_color(verdict))
    ts_summary.add("FONTNAME",  (1, verdict_row_idx), (1, verdict_row_idx),
                   "Helvetica-Bold")

    t = Table(summary_data, colWidths=[cw * 0.40, cw * 0.60])
    t.setStyle(ts_summary)
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 3b. Design Driver Narrative (P9.6) ───────────────────────────────────
    # Turns the bare "Governing Check" row above into a short engineering
    # narrative: which check governs, what's secondary, and what changing
    # the footing would do to that balance. Built entirely from fields
    # footing_design.py already computes (criticalityRanking, designDriver)
    # -- no new engineering logic, purely narration of the existing ranking.
    story.append(Paragraph("Design Driver", sBold))
    driver_lines = _build_footing_design_driver_narrative(result)
    for line in driver_lines:
        story.append(Paragraph(line, sNormal))
    story.append(Spacer(1, 4*mm))

    # ── 4. Design Checks ──────────────────────────────────────────────────────
    story.append(Paragraph("3.  Design Checks  (IS 456:2000)", sSection))
    checks = result.get("checks", {})
    check_rows = [["#", "Check", "Required", "Provided", "Unit", "Status"]]
    for i, (key, chk) in enumerate(checks.items(), start=1):
        req  = chk.get("required")
        prov = chk.get("provided")
        req_str  = f"{req:.4g}"  if isinstance(req,  (int, float)) else str(req)
        prov_str = f"{prov:.4g}" if isinstance(prov, (int, float)) else str(prov)
        check_rows.append([
            str(i),
            chk.get("shortName", key),
            req_str,
            prov_str,
            chk.get("unit", ""),
            chk.get("status", ""),
        ])

    ts_checks = base_ts()
    for i, row in enumerate(check_rows[1:], start=1):
        st = row[-1]
        ts_checks.add("TEXTCOLOR", (5, i), (5, i), status_color(st))
        ts_checks.add("FONTNAME",  (5, i), (5, i), "Helvetica-Bold")

    t = Table(
        check_rows,
        colWidths=[cw * 0.05, cw * 0.32, cw * 0.15, cw * 0.15, cw * 0.10, cw * 0.23],
    )
    t.setStyle(ts_checks)
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 5. Criticality Ranking (P9.2) ─────────────────────────────────────────
    story.append(Paragraph("4.  Criticality Ranking", sSection))
    ranking = result.get("criticalityRanking", [])
    rank_rows = [["Rank", "Check", "Utilization", "Classification", "Status"]]
    for i, entry in enumerate(ranking, start=1):
        cls = entry.get("classification") or "N/A"
        rank_rows.append([
            str(i),
            entry["label"],
            entry["percent"],
            cls,
            entry["status"],
        ])

    ts_rank = base_ts()
    for i, row in enumerate(rank_rows[1:], start=1):
        st = row[-1]
        ts_rank.add("TEXTCOLOR", (4, i), (4, i), status_color(st))
        ts_rank.add("FONTNAME",  (4, i), (4, i), "Helvetica-Bold")
        # Highlight governing check (row 1)
        if i == 1:
            ts_rank.add("FONTNAME", (0, i), (-1, i), "Helvetica-Bold")

    t = Table(
        rank_rows,
        colWidths=[cw * 0.08, cw * 0.30, cw * 0.17, cw * 0.27, cw * 0.18],
    )
    t.setStyle(ts_rank)
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 6. Engineering Notes (P9.3) ───────────────────────────────────────────
    story.append(Paragraph("5.  Engineering Notes", sSection))
    notes = build_footing_notes(result)
    if notes:
        # Group by category
        cats = {}
        for cat, text in notes:
            cats.setdefault(cat, []).append(text)
        for cat, texts in cats.items():
            story.append(Paragraph(f"<b>{cat}</b>", sNormal))
            for txt in texts:
                story.append(Paragraph(_pdf_safe(f"\u2022  {txt}"), sNormal))
            story.append(Spacer(1, 2*mm))
    else:
        story.append(Paragraph("No additional engineering notes.", sSmall))
    story.append(Spacer(1, 4*mm))

    # ── 7. Recommendations (P9.4) ─────────────────────────────────────────────
    story.append(Paragraph("6.  Recommendations", sSection))
    recommendations = build_footing_recommendations(result)
    if recommendations:
        for rec in recommendations:
            title  = rec.get("title", "")
            prov   = rec.get("provided")
            req    = rec.get("required")
            unit   = rec.get("unit", "")
            status = rec.get("status", "UNSAFE")
            actions = rec.get("actions", [])

            rec_header = Paragraph(
                f"<b>{title}</b>  ({status})", sAmber if status == "DETAILING REQUIRED" else sRed
            )
            rec_lines = [rec_header]
            if req is not None and prov is not None:
                rec_lines.append(Paragraph(
                    _pdf_safe(f"Required: {req:.4g} {unit}   \u2502   Provided: {prov:.4g} {unit}"),
                    sNormal,
                ))
            for action_text, priority in actions:
                color = {"High": "#b91c1c", "Medium": "#b45309", "Low": "#15803d"}.get(priority, "#1e293b")
                rec_lines.append(Paragraph(
                    _pdf_safe(f"&nbsp;&nbsp;&nbsp;\u2192  {action_text}  ")
                    + f'<font color="{color}">[{priority}]</font>',
                    sNormal,
                ))
            story.append(KeepTogether(rec_lines + [Spacer(1, 3*mm)]))
    else:
        story.append(Paragraph("No outstanding recommendations. All checks satisfied.", sSmall))
    story.append(Spacer(1, 4*mm))

    # ── 8. Alternative Configurations ─────────────────────────────────────────
    story.append(Paragraph("7.  Alternative Configurations", sSection))
    if alt_data and alt_data.get("alternatives"):
        alts = alt_data["alternatives"]
        best_eco  = (alt_data.get("bestEconomy")     or {}).get("length")
        best_bal  = (alt_data.get("bestBalance")      or {}).get("length")
        best_perf = (alt_data.get("bestPerformance")  or {}).get("length")

        sTiny = S("sTiny", fontSize=7, textColor=C_TEXT, fontName="Helvetica", leading=9)

        alt_rows = [["Size (mm)", "Depth (mm)", "Reinf.", "Bearing Util.", "Concrete (m\u00b3)", "Flags"]]
        for a in alts:
            flags = []
            if a.get("_isCurrent"):         flags.append("Current")
            if a.get("length") == best_eco:  flags.append("Best Economy")
            if a.get("length") == best_bal:  flags.append("Best Balance")
            if a.get("length") == best_perf: flags.append("Best Performance")
            bearing_ratio = (a.get("utilization") or {}).get("bearingPressure", {}).get("ratio", 0.0)
            # Flags rendered as a Paragraph (not a bare string) so a long,
            # comma-joined flag list word-wraps within its column instead
            # of overflowing past the table's right edge.
            flags_cell = Paragraph(", ".join(flags), sTiny) if flags else ""
            alt_rows.append([
                f"{a['length']:.0f} \u00d7 {a['width']:.0f}",
                f"{a['depth']:.0f}",
                f"\u00f8{input_dict['barDia']} @ {a.get('spacing', 0):.0f}",
                f"{bearing_ratio * 100:.1f}%",
                f"{a.get('_concreteVolume', 0):.3f}",
                flags_cell,
            ])

        ts_alt = base_ts(header_bg=colors.HexColor("#334155"))
        t = Table(
            alt_rows,
            colWidths=[cw * 0.16, cw * 0.11, cw * 0.16, cw * 0.14, cw * 0.14, cw * 0.29],
        )
        t.setStyle(ts_alt)
        story.append(t)
    else:
        story.append(Paragraph("No alternative configurations generated.", sSmall))
    story.append(Spacer(1, 8*mm))

    # ── 8. Reinforcement Review (P9.8) ──────────────────────────────────────
    # Explains the bare "Steel Efficiency" figure already shown in the
    # Design Summary card: required vs provided Ast and what the
    # efficiency percentage means, using the same astRequired/astProvided/
    # reinforcementEfficiency fields footing_design.py already computed.
    story.append(Paragraph("8.  Reinforcement Review", sSection))
    reinf_required = result.get("astRequired")
    reinf_provided = result.get("astProvided")
    reinf_eff      = result.get("reinforcementEfficiency", {})
    reinf_pct      = reinf_eff.get("ratio")
    reinf_cls      = reinf_eff.get("classification", "N/A")
    governed_by_min = reinf_eff.get("governingByMinimumSteel", False)
    min_steel_deficient = reinf_eff.get("minimumSteelDeficient", False)
    # P9.11: when minimumSteel has failed, the binding requirement is the
    # IS 456 code minimum, not flexure's required Ast -- show that instead
    # so "Required Ast" reflects what the design is actually falling short
    # of (the minimumSteel check's own "required" field).
    min_steel_required = result.get("checks", {}).get("minimumSteel", {}).get("required")

    if reinf_required is not None and reinf_provided is not None:
        if min_steel_deficient and min_steel_required is not None:
            required_display = min_steel_required
            required_label = "Required Ast (IS 456 minimum)"
        else:
            required_display = reinf_required
            required_label = "Required Ast"

        review_rows = [
            ["Item", "Value"],
            [required_label,  f"{required_display:,.0f} mm\u00b2"],
            ["Provided Ast",  f"{reinf_provided:,.0f} mm\u00b2"],
            ["Efficiency",
             "Minimum steel not satisfied" if min_steel_deficient
             else ("Governed by minimum steel" if governed_by_min
                   else (f"{reinf_pct:.1f}%" if reinf_pct is not None else "N/A"))],
            ["Classification",
             "Minimum Steel Deficiency" if min_steel_deficient
             else ("Governed by Minimum Steel" if governed_by_min else reinf_cls)],
        ]
        t = Table(review_rows, colWidths=[cw * 0.40, cw * 0.60])
        ts_review = base_ts()
        if min_steel_deficient:
            # Highlight the Classification row red, same convention as the
            # Verdict row in the Design Summary table above.
            ts_review.add("TEXTCOLOR", (1, 4), (1, 4), C_RED)
            ts_review.add("FONTNAME",  (1, 4), (1, 4), "Helvetica-Bold")
        t.setStyle(ts_review)
        story.append(t)
        story.append(Spacer(1, 2*mm))
        if min_steel_deficient:
            shortfall = (min_steel_required - reinf_provided) if min_steel_required is not None else None
            shortfall_text = (
                f" (short by {shortfall:,.0f} mm\u00b2)" if shortfall and shortfall > 0 else ""
            )
            story.append(Paragraph(
                "Provided steel does not satisfy the IS 456:2000 Cl. 34.5 "
                f"minimum reinforcement requirement (Cl. 26.5.2.1){shortfall_text}. "
                "Increase the provided steel area to meet the code minimum "
                "before detailing.",
                sRed,
            ))
        elif governed_by_min:
            story.append(Paragraph(
                "Reinforcement is governed by the IS 456 minimum steel "
                "requirement rather than flexural demand. This is normal "
                "for lightly loaded footings and requires no action.",
                sNormal,
            ))
        else:
            story.append(Paragraph(
                "Provided reinforcement closely matches structural demand."
                if reinf_cls == "Excellent" else
                "Provided reinforcement carries headroom above structural "
                "demand; review against economy goals if desired.",
                sNormal,
            ))
    else:
        story.append(Paragraph("No reinforcement review data available.", sSmall))
    story.append(Spacer(1, 4*mm))

    # ── 9. Footing Size Advisor (P9.9) ──────────────────────────────────────
    # Reuses build_footing_size_advisor() verbatim -- the same advisory
    # text already shown in the GUI's collapsible Size Advisor panel
    # (F8.1/F8.2). No new engineering logic: this purely brings the GUI's
    # advisory text into the PDF so the report matches what the engineer
    # already sees on screen.
    story.append(Paragraph("9.  Footing Size Advisor", sSection))
    advisor_text = build_footing_size_advisor(result, input_dict)
    if advisor_text:
        for line in advisor_text.split("\n"):
            stripped = line.lstrip(" ")
            indent = len(line) - len(stripped)
            if stripped:
                prefix = "&nbsp;" * indent
                story.append(Paragraph(prefix + _pdf_safe(stripped), sNormal))
            else:
                story.append(Spacer(1, 1.5*mm))
    else:
        story.append(Paragraph("No advisory data available.", sSmall))
    story.append(Spacer(1, 4*mm))

    # ── 10. Reinforcement Optimizer (P9.10) ─────────────────────────────────
    # Reuses build_footing_optimizer_text() verbatim -- the same Pool A /
    # Pool B recommendation and near-miss text already shown in the GUI's
    # Reinforcement Optimizer panel (F7A/F7B). Brings the optimizer output
    # into the PDF so it stands as a complete design document.
    story.append(Paragraph("10.  Reinforcement Optimizer", sSection))
    optimizer_text = build_footing_optimizer_text(result.get("reinforcementOptimizer", {}))
    if optimizer_text:
        for line in optimizer_text.split("\n"):
            stripped = line.lstrip(" ")
            indent = len(line) - len(stripped)
            if stripped:
                prefix = "&nbsp;" * indent
                story.append(Paragraph(prefix + _pdf_safe(stripped), sNormal))
            else:
                story.append(Spacer(1, 1.5*mm))
    else:
        story.append(Paragraph("No optimizer data available.", sSmall))
    story.append(Spacer(1, 8*mm))

    # ── 11. Disclaimer footer ───────────────────────────────────────────────────
    story.append(HRFlowable(width=cw, thickness=0.5, color=C_GREY_LINE, spaceAfter=2*mm))
    story.append(Paragraph(
        "Generated by RC Design Suite (IS 456:2000).  "
        "This report is for reference only.  "
        "All results must be independently verified by a licensed structural engineer "
        "before use in construction.",
        sSmall,
    ))

    doc.build(story)


def generate_beam_pdf_report(input_dict, result, filepath):
    """Engineering Workspace Refactor -- Export section: write a PDF
    design report for a beam to filepath, mirroring
    generate_footing_pdf_report's structure/palette (same reportlab
    styling helpers, re-derived locally since each report function is
    meant to stay a single self-contained call).

    Sections (in order):
        1. Header / title block
        2. Input Data
        3. Design Summary (build_beam_summary_rows -- same rows the
           on-screen Summary section shows)
        4. Design Checks (every check in result["checks"])
        5. Recommendations (build_recommendations)
        6. Engineering Notes (build_beam_notes)
        7. Disclaimer footer

    All numbers come from fields beam_design.py already computed. No new
    engineering logic here -- purely formatting, same convention as the
    footing report above.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
    )
    from reportlab.lib.enums import TA_LEFT

    PAGE_W, PAGE_H = A4
    MARGIN = 20 * mm

    C_BLUE      = colors.HexColor("#1e3a5f")
    C_GREEN     = colors.HexColor("#15803d")
    C_AMBER     = colors.HexColor("#b45309")
    C_RED       = colors.HexColor("#b91c1c")
    C_GREY_BG   = colors.HexColor("#f8fafc")
    C_GREY_LINE = colors.HexColor("#e2e8f0")
    C_TEXT      = colors.HexColor("#1e293b")
    C_MUTED     = colors.HexColor("#64748b")

    def status_color(s):
        if s == "SAFE":               return C_GREEN
        if s == "UNSAFE":              return C_RED
        if s == "DETAILING REQUIRED":  return C_AMBER
        return C_MUTED

    base = getSampleStyleSheet()

    def S(name, **kw):
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    sTitle    = S("bTitle",    fontSize=18, textColor=C_BLUE,
                  fontName="Helvetica-Bold", spaceAfter=2*mm, alignment=TA_LEFT)
    sSubtitle = S("bSubtitle", fontSize=10, textColor=C_MUTED,
                  fontName="Helvetica", spaceAfter=4*mm)
    sSection  = S("bSection",  fontSize=11, textColor=C_BLUE,
                  fontName="Helvetica-Bold", spaceBefore=5*mm, spaceAfter=2*mm)
    sNormal   = S("bNormal",   fontSize=9, textColor=C_TEXT,
                  fontName="Helvetica", leading=13)
    sSmall    = S("bSmall",    fontSize=8, textColor=C_MUTED,
                  fontName="Helvetica", leading=11)
    sGreen    = S("bGreen",    fontSize=13, textColor=C_GREEN,
                  fontName="Helvetica-Bold", leading=16)
    sAmber    = S("bAmber",    fontSize=13, textColor=C_AMBER,
                  fontName="Helvetica-Bold", leading=16)
    sRed      = S("bRed",      fontSize=13, textColor=C_RED,
                  fontName="Helvetica-Bold", leading=16)

    def verdict_para_style(v):
        return {"SAFE": sGreen, "UNSAFE": sRed}.get(v, sAmber)

    def base_ts(header_bg=C_BLUE):
        return TableStyle([
            ("BACKGROUND",  (0, 0), (-1, 0),  header_bg),
            ("TEXTCOLOR",   (0, 0), (-1, 0),  colors.white),
            ("FONTNAME",    (0, 0), (-1, 0),  "Helvetica-Bold"),
            ("FONTSIZE",    (0, 0), (-1, 0),  8),
            ("FONTNAME",    (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE",    (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, C_GREY_BG]),
            ("GRID",        (0, 0), (-1, -1), 0.3, C_GREY_LINE),
            ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING",  (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING",   (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 3),
        ])

    doc = SimpleDocTemplate(
        filepath, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
        title="RC Beam Design Report",
        author="RC Design Suite (IS 456:2000)",
    )
    story = []
    cw = PAGE_W - 2 * MARGIN

    # ── 1. Title block ──────────────────────────────────────────────────
    now = datetime.datetime.now().strftime("%d %b %Y  %H:%M")
    story.append(Paragraph("RC Beam Design Report", sTitle))
    story.append(Paragraph(
        f"Reinforced Concrete Beam  \u2014  IS 456:2000 &nbsp;&nbsp;|&nbsp;&nbsp; {now}",
        sSubtitle,
    ))
    story.append(Paragraph(_pdf_safe(f"Overall Verdict: {result['verdict']}"),
                            verdict_para_style(result["verdict"])))
    if result.get("verdictReason"):
        story.append(Paragraph(_pdf_safe(result["verdictReason"]), sNormal))
    story.append(HRFlowable(width=cw, thickness=1.5, color=C_BLUE, spaceBefore=3*mm, spaceAfter=4*mm))

    # ── 2. Input Data ────────────────────────────────────────────────────
    story.append(Paragraph("1.  Input Data", sSection))
    input_rows = [
        ["Parameter", "Value"],
        ["Width b",            f"{input_dict['b']:.0f} mm"],
        ["Overall depth D",    f"{input_dict['D']:.0f} mm"],
        ["Nominal cover",      f"{input_dict['cover']:.0f} mm"],
        ["Main bar dia",       f"\u00f8{input_dict['mainBarDia']} mm"],
        ["Concrete grade",     f"M{input_dict['fck']}"],
        ["Steel grade",        f"Fe{input_dict['fy']}"],
        ["Factored moment Mu", f"{input_dict['mu']:.2f} kNm"],
        ["Factored shear Vu",  f"{input_dict['vu']:.2f} kN" if input_dict.get("vu") is not None else "Not supplied"],
        ["Span L",             f"{input_dict['span']:.2f} m" if input_dict.get("span") is not None else "Not supplied"],
    ]
    t = Table(input_rows, colWidths=[cw * 0.5, cw * 0.5])
    t.setStyle(base_ts())
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 3. Design Summary ───────────────────────────────────────────────
    story.append(Paragraph("2.  Design Summary", sSection))
    summary_rows = [[str(r[0]).rstrip(":"), str(r[1])] for r in build_beam_summary_rows(result)]
    t = Table([["Item", "Value"]] + summary_rows, colWidths=[cw * 0.45, cw * 0.55])
    t.setStyle(base_ts())
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 4. Design Checks ────────────────────────────────────────────────
    story.append(Paragraph("3.  Design Checks", sSection))
    check_rows = [["Check", "Required", "Provided", "Status"]]
    for check in result.get("checks", {}).values():
        name = check.get("shortName", check.get("name", ""))
        unit = check.get("unit", "")
        required = check.get("required")
        provided = check.get("provided")
        required_str = f"{required:,.2f} {unit}".strip() if required is not None else "N/A"
        provided_str = f"{provided:,.2f} {unit}".strip() if provided is not None else "N/A"
        check_rows.append([_pdf_safe(name), required_str, provided_str, check.get("status", "")])
    t = Table(check_rows, colWidths=[cw * 0.36, cw * 0.2, cw * 0.2, cw * 0.24])
    ts_checks = base_ts()
    for i, check in enumerate(result.get("checks", {}).values(), start=1):
        ts_checks.add("TEXTCOLOR", (3, i), (3, i), status_color(check.get("status")))
        ts_checks.add("FONTNAME", (3, i), (3, i), "Helvetica-Bold")
    t.setStyle(ts_checks)
    story.append(t)
    story.append(Spacer(1, 4*mm))

    # ── 5. Recommendations ──────────────────────────────────────────────
    story.append(Paragraph("4.  Recommendations", sSection))
    cards = build_recommendations(result)
    if not cards:
        story.append(Paragraph("No outstanding recommendations.", sSmall))
    sCardTitle = S("bCardTitle", fontSize=9, textColor=C_AMBER,
                    fontName="Helvetica-Bold", spaceBefore=2*mm)
    for card in cards:
        story.append(Paragraph(_pdf_safe(f"[!] {card['title']}"), sCardTitle))
        if card.get("detail"):
            story.append(Paragraph(_pdf_safe(f"Reason: {card['detail']}"), sNormal))
        for j, (text, impact) in enumerate(card.get("actions", []), start=1):
            story.append(Paragraph(_pdf_safe(f"{j}. {text} ({impact} Impact)"), sNormal))
    story.append(Spacer(1, 4*mm))

    # ── 6. Engineering Notes ────────────────────────────────────────────
    story.append(Paragraph("5.  Engineering Notes", sSection))
    notes = build_beam_notes(result)
    if not notes:
        story.append(Paragraph("No additional notes.", sSmall))
    for note in notes:
        if isinstance(note, dict):
            category = note.get("category", note.get("clause", "Note"))
            text = note.get("message", "")
        else:
            category, text = note
        story.append(Paragraph(_pdf_safe(f"{category}: {text}"), sNormal))
    story.append(Spacer(1, 8*mm))

    # ── 7. Disclaimer footer ────────────────────────────────────────────
    story.append(HRFlowable(width=cw, thickness=0.5, color=C_GREY_LINE, spaceAfter=2*mm))
    story.append(Paragraph(
        "Generated by RC Design Suite (IS 456:2000).  "
        "This report is for reference only.  "
        "All results must be independently verified by a licensed structural engineer "
        "before use in construction.",
        sSmall,
    ))

    doc.build(story)