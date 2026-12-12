"""
tests/drawing/test_metadata_builder.py

Beam Drawing Module v2 — unit tests for metadata/warning text, with no
geometry involved at all.
"""

from drawing.metadata_builder import compute_beam_metadata, compute_beam_warnings


def test_metadata_strip_never_repeats_b_d_cover():
    """Phase 4: b/D/cover are already in the Results panel and must not
    reappear in the drawing's metadata strip."""
    lines = compute_beam_metadata(
        recommended={"notation": "3-32\u00d8"}, top_notation=None,
        shear={"notation": "2L-8mm@120"},
    )
    joined = " ".join(lines)
    for forbidden in ("b =", "D =", "cover ="):
        assert forbidden not in joined


def test_metadata_strip_singly_reinforced_has_no_top_line():
    lines = compute_beam_metadata(
        recommended={"notation": "2-20\u00d8"}, top_notation=None, shear=None,
    )
    assert not any(line.startswith("Top:") for line in lines)
    assert any("2-20\u00d8" in line for line in lines)


def test_metadata_strip_doubly_reinforced_has_top_line():
    lines = compute_beam_metadata(
        recommended={"notation": "3-32\u00d8"}, top_notation="2-32\u00d8",
        shear={"notation": "2L-8mm@120"},
    )
    assert any(line == "Top: 2-32\u00d8" for line in lines)


def test_no_warnings_for_a_clean_singly_reinforced_case():
    """Phase 4: successfully-drawn, unremarkable reinforcement gets no
    explanatory caption at all — the drawing already shows it."""
    warnings = compute_beam_warnings(
        bottom_congested=False, bottom_notation="2-20\u00d8",
        is_doubly=False, top_bars=None, top_congested=False, asc=0,
    )
    assert warnings == []


def test_no_warning_when_compression_bars_successfully_drawn():
    """A doubly-reinforced beam with a verified, non-congested top row
    gets NO warning — only the metadata strip communicates it."""
    warnings = compute_beam_warnings(
        bottom_congested=False, bottom_notation="3-32\u00d8",
        is_doubly=True, top_bars={"count": 2, "diameter": 32, "notation": "2-32\u00d8"},
        top_congested=False, asc=1258.6,
    )
    assert warnings == []


def test_warning_when_compression_bars_not_verified():
    warnings = compute_beam_warnings(
        bottom_congested=False, bottom_notation="3-32\u00d8",
        is_doubly=True, top_bars=None, top_congested=False, asc=1258.6,
    )
    assert len(warnings) == 1
    assert "not shown" in warnings[0]
    assert "1259" in warnings[0]


def test_warning_when_bottom_row_congested():
    warnings = compute_beam_warnings(
        bottom_congested=True, bottom_notation="10-25\u00d8",
        is_doubly=False, top_bars=None, top_congested=False, asc=0,
    )
    assert len(warnings) == 1
    assert "congested" in warnings[0]
    assert "10-25\u00d8" in warnings[0]


def test_warning_when_top_row_congested():
    warnings = compute_beam_warnings(
        bottom_congested=False, bottom_notation="3-25\u00d8",
        is_doubly=True, top_bars={"count": 8, "diameter": 25, "notation": "8-25\u00d8"},
        top_congested=True, asc=1200,
    )
    assert len(warnings) == 1
    assert "congested" in warnings[0]
    assert "8-25\u00d8" in warnings[0]


def test_both_rows_congested_gives_two_separate_warnings():
    warnings = compute_beam_warnings(
        bottom_congested=True, bottom_notation="10-25\u00d8",
        is_doubly=True, top_bars={"count": 8, "diameter": 25, "notation": "8-25\u00d8"},
        top_congested=True, asc=1200,
    )
    assert len(warnings) == 2
