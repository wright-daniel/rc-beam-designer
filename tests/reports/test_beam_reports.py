"""Calculation steps, bar bending schedule and PDF report."""

from io import BytesIO

import pytest

from beam_design import design_beam
from reports.beam_bbs import bbs_to_xlsx, build_beam_bbs, unit_weight
from reports.beam_calc_steps import build_beam_calc_steps
from reports.beam_pdf import generate_beam_calc_pdf

BEAM = dict(b=230, D=450, cover=25, mainBarDia=16, fck=25, fy=500, mu=95, vu=80,
            span=5, supportType="simply_supported", supportWidth=230)


def _steps_by_key(inputs, result):
    out = {}
    for sec in build_beam_calc_steps(inputs, result):
        for st in sec["steps"]:
            if st["key"]:
                out[st["key"]] = st["value"]
    return out


@pytest.mark.parametrize("mu", [95, 180])
def test_steps_agree_with_engine(mu):
    inputs = {**BEAM, "mu": mu}
    r = design_beam(dict(inputs))
    s = _steps_by_key(inputs, r)
    assert s["d"] == pytest.approx(r["d"])
    assert s["xuMax"] == pytest.approx(r["xuMax"])
    assert s["muLim"] == pytest.approx(r["muLim"])
    assert s["astTotal"] == pytest.approx(r["astTotal"])
    assert s["muR"] == pytest.approx(r["providedSection"]["muR"])
    assert s["tauV"] == pytest.approx(r["shear"]["tauV"])
    assert s["spacingAdopted"] == r["shear"]["spacingAdopted"]
    assert s["actualLd"] == pytest.approx(r["checks"]["deflection"]["provided"])
    if r["isDoubly"]:
        assert s["asc"] == pytest.approx(r["asc"])


def test_steps_mu_lim_written_out_matches_formula():
    r = design_beam(dict(BEAM))
    d = 450 - 25 - 8 - 8
    xm = 0.46 * d
    assert _steps_by_key(BEAM, r)["muLim"] == pytest.approx(0.36 * 25 * 230 * xm * (d - 0.42 * xm) / 1e6)


def test_bbs_hand_calculated_lengths():
    r = design_beam(dict(BEAM))
    bbs = build_beam_bbs(BEAM, r)
    rows = {row["description"]: row for row in bbs["rows"]}
    bottom = rows["Bottom main bars"]
    dia = bottom["dia"]
    # overall 5000 + 230; less 25 cover each end; + 2 legs of 8 dia; - 2 bends x 2 dia
    assert bottom["cuttingLength"] == pytest.approx(5230 - 50 + 2 * 8 * dia - 2 * 2 * dia)
    st = rows["Stirrups, 2-legged"]
    a, b = 230 - 50 - 8, 450 - 50 - 8
    assert st["cuttingLength"] == pytest.approx(2 * (a + b) + 2 * 80 - 6 * 8 - 6 * 8)
    # clear span 4770 at the adopted spacing, plus one
    spacing = r["shear"]["spacingAdopted"]
    assert st["count"] == 4770 // spacing + 1
    assert rows["Top hanger bars"]["dia"] == 12
    total = sum(x["count"] * x["cuttingLength"] / 1000 * unit_weight(x["dia"]) for x in bbs["rows"])
    assert bbs["totalWeight"] == pytest.approx(total)


def test_bbs_needs_span():
    inputs = {k: v for k, v in BEAM.items() if k != "span"}
    assert build_beam_bbs(inputs, design_beam(dict(inputs))) is None


def test_bbs_doubly_uses_compression_bars_not_hangers():
    inputs = {**BEAM, "mu": 180}
    bbs = build_beam_bbs(inputs, design_beam(dict(inputs)))
    descs = [r["description"] for r in bbs["rows"]]
    assert "Top main bars" in descs and "Top hanger bars" not in descs


def test_bbs_xlsx_is_valid_workbook_with_formulas():
    from openpyxl import load_workbook

    r = design_beam(dict(BEAM))
    data = bbs_to_xlsx(build_beam_bbs(BEAM, r), {"project": "Test", "member": "B7"})
    wb = load_workbook(BytesIO(data))
    ws = wb["BBS"]
    assert ws["A1"].value == "Bar Bending Schedule"
    assert ws["B3"].value == "B7"
    assert str(ws["J9"].value).startswith("=")
    assert "Assumptions" in wb.sheetnames


@pytest.mark.parametrize("mu", [95, 180, 400])
def test_pdf_generates(mu):
    inputs = {**BEAM, "mu": mu}
    pdf = generate_beam_calc_pdf(inputs, design_beam(dict(inputs)), {"project": "P & Q <test>", "member": "B1"})
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 3000


def test_pdf_without_optional_inputs():
    inputs = {k: BEAM[k] for k in ("b", "D", "cover", "mainBarDia", "fck", "fy", "mu")}
    assert generate_beam_calc_pdf(inputs, design_beam(dict(inputs))).startswith(b"%PDF")
