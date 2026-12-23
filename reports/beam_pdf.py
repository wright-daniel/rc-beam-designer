"""
reports/beam_pdf.py

A4 calculation sheet for a beam, the kind a checking engineer expects:
title block, design data, the cross-section, every calculation step with
its clause and substituted numbers, a summary of checks, the bar bending
schedule (when the span is known), recommendations, and sign-off boxes.

Formatting only. Steps come from reports.beam_calc_steps, the schedule from
reports.beam_bbs, everything else from the design_beam() result.
"""

from __future__ import annotations

import datetime
from io import BytesIO
from typing import Any

from drawing.context_builder import DrawingContextError, build_beam_drawing_context
from drawing.layout import compute_beam_cross_section_layout
from reports.beam_bbs import build_beam_bbs
from reports.beam_calc_steps import build_beam_calc_steps
from ui.notes import build_beam_notes
from ui.recommendations import build_recommendations

# Helvetica (WinAnsi) can't draw these; replace with readable ASCII.
_GLYPHS = {
    "≤": "<=", "≥": ">=", "τ": "tau ", "×": "x", "√": "sqrt", "′": "'",
    "—": "-", "–": "-", "✓": "OK", "⚠": "!", "·": ".", "φ": "phi",
    "→": "->", "≈": "~",
}


def _t(text: Any) -> str:
    s = "" if text is None else str(text)
    for bad, good in _GLYPHS.items():
        s = s.replace(bad, good)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _num(x: Any, digits: int = 2) -> str:
    if x is None:
        return "-"
    if isinstance(x, (int, float)):
        if abs(x) >= 100:
            digits = min(digits, 1)
        return f"{x:,.{digits}f}"
    return _t(x)


def _section_drawing(inputs, result, max_w, max_h):
    from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Polygon, Rect, String
    from reportlab.lib import colors

    try:
        layout = compute_beam_cross_section_layout(build_beam_drawing_context(inputs, result))
    except DrawingContextError:
        return None
    W, H = layout["width"], layout["height"]
    s = min(max_w / W, max_h / H)
    g = Group()

    def Y(y):  # SVG y-down -> reportlab y-up
        return H - y

    for sh in layout["shapes"]:
        k = sh["kind"]
        if k in ("outline", "cover_line", "stirrup_outline"):
            r = Rect(sh["x"], Y(sh["y"] + sh["h"]), sh["w"], sh["h"], fillColor=None)
            r.strokeColor = {"outline": colors.black, "cover_line": colors.grey,
                             "stirrup_outline": colors.HexColor("#4682b4")}[k]
            r.strokeWidth = 2 if k == "outline" else 1.2
            if k == "cover_line":
                r.strokeDashArray = [4, 3]
            g.add(r)
        elif k == "outline_poly":
            pts = []
            for x, y in sh["points"]:
                pts += [x, Y(y)]
            g.add(Polygon(pts, fillColor=None, strokeColor=colors.black, strokeWidth=2))
        elif k == "bar":
            g.add(Circle(sh["cx"], Y(sh["cy"]), sh["r"], fillColor=colors.black, strokeColor=None))
        elif k in ("as_label", "metadata_line", "header"):
            size = 13 if k == "header" else 11
            g.add(String(sh["x"], Y(sh["y"]), _t(sh["text"]).replace("&amp;", "&"), fontSize=size,
                         fontName="Helvetica-Bold" if k == "header" else "Helvetica"))
        elif k == "dim_h":
            y = Y(sh["y"])
            g.add(Line(sh["x1"], y, sh["x2"], y))
            for tx in (sh["x1"], sh["x2"]):
                g.add(Line(tx, Y(sh["ext_from_y"]), tx, y - 4, strokeColor=colors.grey))
            g.add(String((sh["x1"] + sh["x2"]) / 2, y - 14, sh["text"], fontSize=11, textAnchor="middle"))
        elif k == "dim_v":
            x = sh["x"]
            g.add(Line(x, Y(sh["y1"]), x, Y(sh["y2"])))
            for ty in (sh["y1"], sh["y2"]):
                g.add(Line(sh["ext_from_x"], Y(ty), x - 4, Y(ty), strokeColor=colors.grey))
            lab = String(0, 0, sh["text"], fontSize=11, textAnchor="middle")
            sub = Group(lab)
            sub.rotate(90)
            sub.translate(Y((sh["y1"] + sh["y2"]) / 2), -(x - 6))
            g.add(sub)
    g.scale(s, s)
    d = Drawing(W * s, H * s)
    d.add(g)
    return d


def generate_beam_calc_pdf(inputs: dict[str, Any], result: dict[str, Any],
                           meta: dict[str, str] | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    meta = {k: v for k, v in (meta or {}).items() if v}
    member = meta.get("member", "B1")
    date = meta.get("date") or datetime.date.today().strftime("%d %b %Y")

    BLUE = colors.HexColor("#1e3a5f")
    LINE = colors.HexColor("#cbd5e1")
    BG = colors.HexColor("#f1f5f9")
    MUTED = colors.HexColor("#64748b")
    STATUS = {"SAFE": colors.HexColor("#15803d"), "UNSAFE": colors.HexColor("#b91c1c"),
              "DETAILING REQUIRED": colors.HexColor("#b45309"), "NOT EVALUATED": MUTED}

    ss = getSampleStyleSheet()
    def P(name, **kw):
        base = dict(fontName="Helvetica", fontSize=8.5, leading=11)
        base.update(kw)
        return ParagraphStyle(name, parent=ss["Normal"], **base)

    sBody = P("body")
    sSmall = P("small", textColor=MUTED, fontSize=7.5, leading=9.5)
    sH1 = ParagraphStyle("h1", parent=sBody, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=BLUE)
    sH2 = ParagraphStyle("h2", parent=sBody, fontName="Helvetica-Bold", fontSize=10.5, leading=14,
                         textColor=BLUE, spaceBefore=8, spaceAfter=4)
    sMono = ParagraphStyle("mono", parent=sBody, fontName="Courier", fontSize=7.8, leading=10)

    W, H = A4
    M = 15 * mm
    cw = W - 2 * M

    def grid(data, widths, header=True, extra=None):
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        st = [
            ("GRID", (0, 0), (-1, -1), 0.4, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
        ]
        if header:
            st += [("BACKGROUND", (0, 0), (-1, 0), BLUE), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                   ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        t.setStyle(TableStyle(st + (extra or [])))
        return t

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(M, 9 * mm, _t(f"{meta.get('project', 'RC Design Suite')}  |  Beam {member}  |  IS 456:2000"))
        canvas.drawRightString(W - M, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    story: list[Any] = []

    # Title block
    story.append(Paragraph("Beam Design Calculation", sH1))
    tb = [
        [Paragraph("<b>Project</b>", sBody), Paragraph(_t(meta.get("project", "-")), sBody),
         Paragraph("<b>Member</b>", sBody), Paragraph(_t(member), sBody)],
        [Paragraph("<b>Prepared by</b>", sBody), Paragraph(_t(meta.get("preparedBy", "-")), sBody),
         Paragraph("<b>Date</b>", sBody), Paragraph(_t(date), sBody)],
        [Paragraph("<b>Design code</b>", sBody),
         Paragraph("IS 456:2000 (limit state)" + (" + IS 13920:2016 ductile" if result.get("ductile") else ""), sBody),
         Paragraph("<b>Software</b>", sBody), Paragraph("RC Design Suite 1.2 (open source)", sBody)],
    ]
    story.append(grid(tb, [cw * 0.15, cw * 0.4, cw * 0.13, cw * 0.32], header=False))
    story.append(Spacer(1, 6))

    v = result["verdict"]
    vt = Table([[Paragraph(f"<b>Result: {_t(v)}</b><br/>{_t(result.get('verdictReason', ''))}",
                           ParagraphStyle("v", parent=sBody, textColor=STATUS.get(v, BLUE), fontSize=9.5, leading=13))]],
               colWidths=[cw])
    vt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, STATUS.get(v, BLUE)), ("BACKGROUND", (0, 0), (-1, -1), BG),
                            ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story.append(vt)

    # Design data + drawing side by side
    story.append(Paragraph("1. Design data", sH2))
    sup = {"simply_supported": "Simply supported", "continuous": "Continuous", "cantilever": "Cantilever"}
    data = [
        ["Width b" if not result.get("flange") else "Web width bw", f"{inputs['b']:.0f} mm"],
        ["Overall depth D", f"{inputs['D']:.0f} mm"],
        *([[f"{result['flange']['type']}-beam flange",
            f"Df = {result['flange']['Df']:.0f} mm, effective bf = {result['flange']['bf']:.0f} mm"]]
          if result.get("flange") else []),
        ["Nominal cover (to stirrup)", f"{inputs['cover']:.0f} mm"],
        ["Concrete", f"M{inputs['fck']}  (fck = {inputs['fck']} N/mm2)"],
        ["Main steel", f"Fe{inputs['fy']}  (fy = {inputs['fy']} N/mm2)"],
        ["Assumed main bar", f"{inputs['mainBarDia']} mm"],
        ["Stirrups", f"{inputs.get('stirrupDia') or 8} mm, {inputs.get('stirrupLegs') or 2}-legged"
                     + (f", Fe{inputs['stirrupFy']}" if inputs.get("stirrupFy") else "")],
        *([["Loads (characteristic)",
            f"DL {result['loads']['deadLoad']:g} + self-weight {result['loads']['selfWeight']:.2f}, "
            f"LL {result['loads']['liveLoad']:g} kN/m"],
           ["Factored load wu", f"{result['loads']['wu']:.2f} kN/m"]] if result.get("loads") else []),
        *([["Point loads", "; ".join(f"DL {p['dead']:g} + LL {p['live']:g} kN at {p['at']:g} m"
                                     for p in result["loads"]["points"])]]
          if (result.get("loads") or {}).get("points") else []),
        *([["Earthquake moment ME", f"{result['loads']['earthquake']['me']:.1f} kN.m at each end, "
            + ("from frame analysis" if result["loads"]["earthquake"]["source"] != "estimate"
               else f"estimated, zone {result['loads']['earthquake']['zone']}")]]
          if (result.get("loads") or {}).get("earthquake") else []),
        ["Factored moment Mu" + (f" ({result['designSection']})" if result.get("designSection") else ""),
         f"{inputs['mu']:.2f} kN.m"],
        *([["Factored twisting moment Tu", f"{result['torsion']['tu']:.2f} kN.m"]] if result.get("torsion") else []),
        *([["Support moment Mu (hogging)", f"{result['supportSection']['mu']:.2f} kN.m"]]
          if result.get("supportSection") else []),
        ["Factored shear Vu", f"{inputs['vu']:.2f} kN" if inputs.get("vu") is not None else "Not given"],
        ["Effective span", f"{inputs['span']:g} m, {sup.get(inputs.get('supportType') or 'simply_supported')}"
                           if inputs.get("span") else "Not given"],
        ["Support width", f"{inputs['supportWidth']:.0f} mm" if inputs.get("supportWidth") else "230 mm (assumed)"],
        ["Seismic detailing", "IS 13920:2016 (ductile)" if inputs.get("ductile") else "Not applied"],
    ]
    left = grid([[Paragraph(_t(a), sBody), Paragraph(_t(b), sBody)] for a, b in data],
                [cw * 0.28, cw * 0.30], header=False, extra=[("BACKGROUND", (0, 0), (0, -1), BG)])
    drawing = _section_drawing(inputs, result, cw * 0.38, 230)
    story.append(Table([[left, drawing or ""]], colWidths=[cw * 0.6, cw * 0.4],
                       style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])))

    # Calculation steps
    for i, sec in enumerate(build_beam_calc_steps(inputs, result), start=2):
        rows = [["Step", "Formula and working", "Result", "Ref."]]
        for st in sec["steps"]:
            work = []
            if st["formula"]:
                work.append(_t(st["formula"]))
            if st["substitution"]:
                work.append("= " + _t(st["substitution"]))
            cell = Paragraph("<br/>".join(work) or "-", sMono)
            label = Paragraph(_t(st["label"]) + (f"<br/><font color='#64748b' size='7'>{_t(st['note'])}</font>"
                                                  if st["note"] else ""), sBody)
            val = "-" if st["value"] is None else f"{_num(st['value'], 3 if abs(st['value']) < 10 else 2)} {_t(st['unit'])}"
            rows.append([label, cell, Paragraph(f"<b>{val}</b>", sBody), Paragraph(_t(st["clause"] or ""), sSmall)])
        story.append(KeepTogether([Paragraph(f"{i}. {_t(sec['title'])}", sH2)]))
        story.append(grid(rows, [cw * 0.25, cw * 0.47, cw * 0.15, cw * 0.13]))
    n = i + 1

    # Summary of checks
    story.append(Paragraph(f"{n}. Summary of checks", sH2))
    rows = [["Check", "Required", "Provided", "Status"]]
    extra = []
    for j, ch in enumerate(result["checks"].values(), start=1):
        unit = _t(ch.get("unit", ""))
        rows.append([Paragraph(_t(ch.get("name", "")), sBody),
                     f"{_num(ch.get('required'))} {unit}", f"{_num(ch.get('provided'))} {unit}", ch.get("status", "")])
        extra += [("TEXTCOLOR", (3, j), (3, j), STATUS.get(ch.get("status"), MUTED)),
                  ("FONTNAME", (3, j), (3, j), "Helvetica-Bold")]
    story.append(grid(rows, [cw * 0.46, cw * 0.16, cw * 0.16, cw * 0.22], extra=extra))
    n += 1

    # BBS
    bbs = build_beam_bbs(inputs, result, member)
    if bbs:
        story.append(Paragraph(f"{n}. Bar bending schedule", sH2))
        rows = [["Mark", "Description", "Dia", "No.", "Cut length (mm)", "Total (m)", "Weight (kg)"]]
        for r in bbs["rows"]:
            rows.append([r["mark"], Paragraph(_t(r["description"]) + "<br/>" +
                                              f"<font size='7' color='#64748b'>{_t(r['shapeDims'])}</font>", sBody),
                         f"{r['dia']}", f"{r['count']}", f"{r['cuttingLength']:,.0f}", f"{r['totalLength']:,.2f}",
                         f"{r['weight']:,.2f}"])
        rows.append(["", Paragraph("<b>Total steel</b>", sBody), "", "", "", "", f"{bbs['totalWeight']:,.2f}"])
        story.append(grid(rows, [cw * 0.1, cw * 0.38, cw * 0.07, cw * 0.07, cw * 0.14, cw * 0.11, cw * 0.13],
                          extra=[("FONTNAME", (-1, -1), (-1, -1), "Helvetica-Bold")]))
        story.append(Paragraph(" ".join(_t(a) for a in bbs["assumptions"]), sSmall))
        n += 1

    recs = build_recommendations(result)
    if recs:
        story.append(Paragraph(f"{n}. Recommendations", sH2))
        for rec in recs:
            story.append(Paragraph(f"<b>{_t(rec['title'])}</b>", sBody))
            if rec.get("detail"):
                story.append(Paragraph(_t(rec["detail"]), sBody))
            for text, prio in rec.get("actions", []):
                story.append(Paragraph(f"- {_t(text)} ({_t(prio)} impact)", sBody))
            story.append(Spacer(1, 3))
        n += 1

    notes = build_beam_notes(result)
    if notes:
        story.append(Paragraph(f"{n}. Engineering notes", sH2))
        for cat, text in notes:
            story.append(Paragraph(f"<b>{_t(cat)}:</b> {_t(text)}", sBody))

    # Sign-off
    story.append(Spacer(1, 12))
    sign = [["Designed by", "Checked by", "Approved by"], ["\n\n\nName / signature / date"] * 3]
    story.append(grid(sign, [cw / 3] * 3, extra=[("FONTSIZE", (0, 1), (-1, 1), 7), ("TEXTCOLOR", (0, 1), (-1, 1), MUTED)]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "Preliminary design aid. Simplified IS 456:2000 procedures; results must be checked and signed by a "
        "qualified structural engineer before construction. The notes above list what is not checked here.", sSmall))

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=M, rightMargin=M, topMargin=M, bottomMargin=16 * mm,
                            title=f"Beam {member} design calculation", author=meta.get("preparedBy", "RC Design Suite"))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
