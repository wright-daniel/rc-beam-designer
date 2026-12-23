"""
reports/beam_bbs.py

Bar bending schedule for one simply supported / continuous / cantilever
rectangular beam, from a design_beam() result. Needs the span.

Cutting-length conventions (stated in the schedule's assumptions so a site
engineer can check them):

- Span input is the effective span, taken as centre-to-centre of supports.
  Overall beam length = span + support width; clear span = span - support
  width.
- Longitudinal bars run the full length less end cover at each end, with a
  90 degree bend at each end whose leg is 8 x bar dia (the same anchorage
  the development-length check assumes). Bend deduction 2 x dia per 90 deg.
- Without designed compression steel, 2 nominal 12 mm hanger bars are
  scheduled at the top.
- Stirrups: closed rectangular links with two 135 degree hooks of
  max(10 x dia, 75 mm) (IS 2502 / IS 13920 practice). Cutting length =
  2(A + B) + 2 x hook - 3 x (2 x dia) - 2 x (3 x dia), where A and B are
  the centre-line dimensions. Number = clear span / spacing + 1.
- Unit weight = dia^2 / 162.2 kg/m.
"""

from __future__ import annotations

import math
from typing import Any

HANGER_DIA = 12
from code_limits import compression_link_limit
from beam_loads import support_bar_extension


def unit_weight(dia: float) -> float:
    return dia * dia / 162.2


def _bars_from_selection(sel: dict[str, Any]) -> list[tuple[int, int]]:
    """[(count, dia), ...] from a bar selection (one entry per layer)."""
    if not sel or not sel.get("fits"):
        return []
    out: list[tuple[int, int]] = []
    for layer in sel.get("layers") or []:
        out.append((int(layer["count"]), int(layer["diameter"])))
    return out


def build_beam_bbs(inputs: dict[str, Any], result: dict[str, Any], member: str = "B1") -> dict[str, Any] | None:
    span_m = inputs.get("span")
    if not span_m:
        return None
    b, D, c = inputs["b"], inputs["D"], inputs["cover"]
    ws = inputs.get("supportWidth") or 230
    span = span_m * 1000
    overall = span + ws
    clear = max(span - ws, 0)
    rows: list[dict[str, Any]] = []
    mark = 1

    def long_bar(desc: str, count: int, dia: int, note: str) -> None:
        nonlocal mark
        leg = 8 * dia
        straight = overall - 2 * c
        length = straight + 2 * leg - 2 * (2 * dia)
        rows.append({
            "mark": f"{member}-{mark}", "description": desc, "shape": "L-bends both ends",
            "shapeDims": f"{straight:.0f} straight + 2 x {leg:.0f} legs",
            "dia": dia, "count": count, "cuttingLength": length, "note": note,
        })
        mark += 1

    cantilever = inputs.get("supportType") == "cantilever"
    main_face, other_face = ("Top", "Bottom") if cantilever else ("Bottom", "Top")
    for i, (n, dia) in enumerate(_bars_from_selection(result.get("tensionBars"))):
        long_bar(f"{main_face} main bars" + (f", layer {i + 1}" if i else ""), n, dia, "Tension reinforcement")

    comp = _bars_from_selection(result.get("compressionBars"))
    seismic_top = _bars_from_selection(result.get("topBars")) if not comp else []
    if comp:
        for i, (n, dia) in enumerate(comp):
            long_bar(f"{other_face} main bars" + (f", layer {i + 1}" if i else ""), n, dia, "Compression reinforcement")
    elif seismic_top:
        for i, (n, dia) in enumerate(seismic_top):
            long_bar(f"{other_face} bars" + (f", layer {i + 1}" if i else ""), n, dia,
                     result["topBars"].get("role") or "IS 13920 minimum steel")
    else:
        long_bar(f"{other_face} hanger bars", 2, HANGER_DIA, "Nominal, holds stirrups")

    # Continuous beam designed from loads: extra top bars over the supports.
    sup = result.get("supportSection")
    n_sup = 0
    if sup and not cantilever:
        lo = result.get("loads") or {}
        # In an earthquake the outer end of an end span bends up as well.
        n_sup = 2 if lo.get("spanPosition") == "interior" or lo.get("earthquake") else 1
        for i, (n, dia) in enumerate(_bars_from_selection(sup.get("topBars"))):
            ext = support_bar_extension(inputs, result.get("loads"), dia)
            if n_sup == 2 and ext > (span - ws) / 2:  # the same bars reach both supports
                n_sup = 1
            piece = ws + 2 * ext
            rows.append({
                "mark": f"{member}-{mark}", "description": "Top bars at support" + (f", layer {i + 1}" if i else ""),
                "shape": "Straight", "shapeDims": f"{ext:.0f} + {ws:.0f} + {ext:.0f}",
                "dia": dia, "count": n * n_sup, "cuttingLength": piece,
                "note": f"Hogging steel, {n} per support x {n_sup}",
            })
            mark += 1

    side = result.get("sideFaceBars")
    if side:
        rows.append({
            "mark": f"{member}-{mark}", "description": "Side-face bars", "shape": "Straight",
            "shapeDims": f"{overall - 2 * c:.0f} straight", "dia": side["dia"], "count": 2 * side["perFace"],
            "cuttingLength": overall - 2 * c, "note": f"{side['perFace']} on each side face (IS 456 Cl. 26.5.1.3)",
        })
        mark += 1

    shear = result.get("shear") or {}
    st_dia = int(inputs.get("stirrupDia") or shear.get("stirrupDia") or 8)
    spacing = shear.get("spacingAdopted")
    if not spacing:
        d = result.get("d") or (D - c)
        links = compression_link_limit(b, result.get("compressionBars")) or 300
        spacing = math.floor(min(0.75 * d, 300, links) / 10) * 10
        st_note = "Minimum stirrups (no Vu given): max spacing per Cl. 26.5.1.5"
    else:
        st_note = shear.get("notation", "")
    a = b - 2 * c - st_dia
    bb = D - 2 * c - st_dia
    hook = max(10 * st_dia, 75)
    st_len = 2 * (a + bb) + 2 * hook - 3 * (2 * st_dia) - 2 * (3 * st_dia)
    legs = int(inputs.get("stirrupLegs") or shear.get("legs") or 2)
    sets = math.floor(clear / spacing) + 1
    ductile = result.get("ductile")
    if ductile:
        # IS 13920: close hoops over 2d at each end (first at 50 mm), wider
        # spacing in the middle.
        zone, s_end, s_mid = ductile["endZoneLength"], ductile["endSpacing"], ductile["midSpacing"]
        zone = min(zone, clear / 2)
        n_end = math.floor((zone - ductile["firstHoop"]) / s_end) + 1
        middle = max(clear - 2 * zone, 0)
        n_mid = max(math.ceil(middle / s_mid) - 1, 0)
        sets = 2 * n_end + n_mid
        spacing = s_mid
        st_note = ductile["notation"]
    rows.append({
        "mark": f"{member}-{mark}", "description": f"Stirrups, {legs}-legged", "shape": "Closed link, 135 deg hooks",
        "shapeDims": f"{a:.0f} x {bb:.0f} c/l, hooks {hook:.0f}",
        "dia": st_dia, "count": sets * (legs // 2), "cuttingLength": st_len,
        "note": st_note if ductile else f"@ {spacing:.0f} c/c. {st_note}",
    })

    for r in rows:
        r["totalLength"] = r["count"] * r["cuttingLength"] / 1000  # m
        r["unitWeight"] = unit_weight(r["dia"])
        r["weight"] = r["totalLength"] * r["unitWeight"]

    by_dia: dict[int, float] = {}
    for r in rows:
        by_dia[r["dia"]] = by_dia.get(r["dia"], 0.0) + r["weight"]

    return {
        "member": member,
        "overallLength": overall,
        "clearSpan": clear,
        "rows": rows,
        "weightByDia": [{"dia": k, "weight": v} for k, v in sorted(by_dia.items())],
        "totalWeight": sum(by_dia.values()),
        "assumptions": [
            f"Span {span_m:g} m taken as centre-to-centre of supports; support width {ws:.0f} mm.",
            f"Overall bar run {overall:.0f} mm less {c:.0f} mm end cover each end.",
            "Longitudinal bars: 90 deg bend at each end, leg 8 x dia; bend deduction 2 x dia per 90 deg bend.",
            "Stirrups: closed links, two 135 deg hooks of max(10 x dia, 75 mm); deductions 2 x dia per 90 deg, 3 x dia per 135 deg.",
            "Unit weight = dia^2 / 162.2 kg/m. Add wastage and laps as per site practice.",
            *([] if (comp or seismic_top) else
              [f"No compression steel designed: 2 x {HANGER_DIA} mm hanger bars scheduled at top."]),
            *([f"Hoops per IS 13920: {ductile['notation']}."] if ductile else []),
            *([f"Top bars at supports: one straight piece per continuous support, extending "
               f"{ext:.0f} mm from each face into the adjoining spans; schedule each "
               f"support once when combining spans. They are in addition to the continuous top bars."]
              if n_sup else []),
            *(["Cantilever: main tension bars at the top, anchored into the support."] if cantilever else []),
        ],
    }


def bbs_to_xlsx(bbs: dict[str, Any], meta: dict[str, str] | None = None) -> bytes:
    """Excel workbook: schedule sheet with totals, plus assumptions."""
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    meta = meta or {}
    wb = Workbook()
    ws = wb.active
    ws.title = "BBS"
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="1E3A5F")
    thin = Side(style="thin", color="BFC7D1")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws["A1"] = "Bar Bending Schedule"
    ws["A1"].font = Font(bold=True, size=14)
    info = [
        ("Project", meta.get("project") or "-"),
        ("Member", meta.get("member") or bbs["member"]),
        ("Prepared by", meta.get("preparedBy") or "-"),
        ("Date", meta.get("date") or __import__("datetime").date.today().strftime("%d %b %Y")),
        ("Reference", "IS 2502 / IS 456:2000"),
    ]
    for i, (k, v) in enumerate(info, start=2):
        ws.cell(row=i, column=1, value=k).font = bold
        ws.cell(row=i, column=2, value=v)

    headers = ["Bar mark", "Description", "Shape", "Shape dimensions (mm)", "Dia (mm)", "No. of bars",
               "Cutting length (mm)", "Total length (m)", "Unit wt (kg/m)", "Weight (kg)", "Remarks"]
    hr = 8
    for j, h in enumerate(headers, start=1):
        cell = ws.cell(row=hr, column=j, value=h)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = box
    r = hr
    for row in bbs["rows"]:
        r += 1
        vals = [row["mark"], row["description"], row["shape"], row["shapeDims"], row["dia"], row["count"],
                round(row["cuttingLength"]), None, round(row["unitWeight"], 3), None, row["note"]]
        for j, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=j, value=v)
            c.border = box
        # live formulas so the sheet stays correct if someone edits a count or length
        ws.cell(row=r, column=8, value=f"=F{r}*G{r}/1000").number_format = "0.00"
        ws.cell(row=r, column=10, value=f"=H{r}*I{r}").number_format = "0.00"
    first, last = hr + 1, r
    r += 2
    ws.cell(row=r, column=1, value="Steel by diameter").font = bold
    for item in bbs["weightByDia"]:
        r += 1
        ws.cell(row=r, column=1, value=f"{item['dia']} mm")
        c = ws.cell(row=r, column=10, value=f'=SUMIF(E{first}:E{last},{item["dia"]},J{first}:J{last})')
        c.number_format = "0.00"
    r += 1
    ws.cell(row=r, column=1, value="Total steel (kg)").font = bold
    tc = ws.cell(row=r, column=10, value=f"=SUM(J{first}:J{last})")
    tc.font = bold
    tc.number_format = "0.00"

    widths = [10, 24, 22, 30, 9, 11, 14, 13, 12, 12, 44]
    for j, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = ws.cell(row=hr + 1, column=1)

    wa = wb.create_sheet("Assumptions")
    wa["A1"] = "Cutting-length assumptions"
    wa["A1"].font = Font(bold=True, size=12)
    for i, text in enumerate(bbs["assumptions"], start=3):
        wa.cell(row=i, column=1, value=f"- {text}")
    wa.cell(row=len(bbs["assumptions"]) + 4, column=1,
            value="Generated by RC Design Suite. Check against the approved drawings before cutting.")
    wa.column_dimensions["A"].width = 110

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
