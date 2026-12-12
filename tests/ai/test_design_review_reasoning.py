"""
tests/ai/test_design_review_reasoning.py

Unit tests for EC-002's Reasoning Strategy
(ai.capabilities.engineering_design_review.reasoning.render()), using
hand-built contexts -- same convention tests/ai/test_context_builder.py
and tests/drawing/test_metadata_builder.py already use for isolating a
single layer's behavior from the layers below it.
"""

import pytest

from ai.exceptions import AITaskUnsupportedError
from ai.capabilities.engineering_design_review.reasoning import render

_SECTION_KEYS = {
    "overall_review", "structural_behaviour", "drawing_review",
    "code_compliance", "engineering_observations", "closing_summary",
}

SAFE_CONTEXT = {
    "member_type": "beam",
    "verdict": "SAFE",
    "verdictReason": "All strength and serviceability checks satisfied.",
    "verdictBreakdown": [
        {"label": "Flexural Capacity", "status": "SAFE"},
        {"label": "Shear Capacity", "status": "SAFE"},
        {"label": "Development Length", "status": "SAFE"},
    ],
    "summary": "Beam design is SAFE. Governing check: Flexure (SAFE, 20.0% from limit).",
    "designDriver": {"key": "Flexure", "label": "Flexure", "status": "SAFE", "marginRatio": -0.2},
    "criticalityRanking": [
        {"label": "Flexure", "ratio": 0.8, "percent": "80.0%", "status": "SAFE", "classification": "Efficient"},
        {"label": "Shear", "ratio": 0.5, "percent": "50.0%", "status": "SAFE", "classification": "Conservative"},
    ],
    "utilization": {},
    "recommended": {"count": 4, "diameter": 20, "notation": "4-20\u00d8"},
    "isDoubly": False,
    "section": {"b": 300, "D": 600, "cover": 40},
    "drawing": {
        "metadata_lines": ["Bottom: 4-20\u00d8", "Stirrups: 2-legged 8mm dia stirrups @ 150 mm c/c"],
        "warnings": [],
    },
}

UNSAFE_CONTEXT = {
    "member_type": "beam",
    "verdict": "UNSAFE",
    "verdictReason": "Section fails flexural capacity.",
    "verdictBreakdown": [
        {"label": "Flexural Capacity", "status": "UNSAFE"},
    ],
    "summary": (
        "Beam design is UNSAFE. Governing check: Flexure (UNSAFE). "
        "Revise section geometry or reinforcement."
    ),
    "designDriver": {"key": "Flexure", "label": "Flexure", "status": "UNSAFE", "marginRatio": 0.3},
    "criticalityRanking": [
        {"label": "Flexure", "ratio": 1.3, "percent": "130.0%", "status": "UNSAFE", "classification": "Near Limit"},
    ],
    "utilization": {},
    "recommended": {"count": 2, "diameter": 12, "notation": "2-12\u00d8"},
    "isDoubly": False,
    "section": {"b": 200, "D": 350, "cover": 25},
    "drawing": {
        "metadata_lines": ["Bottom: 2-12\u00d8", "Stirrups: not checked (no vu supplied)"],
        "warnings": [],
    },
}

WARNING_CONTEXT = {
    "member_type": "beam",
    "verdict": "DETAILING REQUIRED",
    "verdictReason": "Development length / anchorage requires detailing review.",
    "verdictBreakdown": [
        {"label": "Flexural Capacity", "status": "SAFE"},
        {"label": "Development Length", "status": "DETAILING REQUIRED"},
    ],
    "summary": (
        "Beam design: DETAILING REQUIRED. Governing check: Dev Length (Bottom). "
        "Structural capacity is adequate; address detailing before construction."
    ),
    "designDriver": {"key": "Dev Length (Bottom)", "label": "Dev Length (Bottom)",
                      "status": "DETAILING REQUIRED", "marginRatio": 1.1},
    "criticalityRanking": [
        {"label": "Dev Length (Bottom)", "ratio": 2.1, "percent": "210.0%",
         "status": "DETAILING REQUIRED", "classification": "Near Limit"},
    ],
    "utilization": {},
    "recommended": {"count": 3, "diameter": 25, "notation": "3-25\u00d8 + 3-25\u00d8"},
    "isDoubly": True,
    "section": {"b": 200, "D": 350, "cover": 25},
    "drawing": {
        "metadata_lines": ["Bottom: 3-25\u00d8 + 3-25\u00d8",
                            "Stirrups: 2-legged 8mm dia stirrups @ 110 mm c/c"],
        "warnings": ["\u26a0 Compression reinforcement not shown \u2014 2130 mm\u00b2 "
                     "required, no verified single-layer arrangement."],
    },
}

FORBIDDEN_PHRASES = [
    "revise", "increase", "reduce spacing", "add reinforcement",
    "recommend", "redesign", "you should",
]


def _all_text(sections: dict) -> str:
    return " ".join(sections.values()).lower()


@pytest.mark.parametrize("context", [SAFE_CONTEXT, UNSAFE_CONTEXT, WARNING_CONTEXT])
def test_render_returns_exactly_the_six_sections(context):
    sections = render(context)
    assert set(sections.keys()) == _SECTION_KEYS
    for key, text in sections.items():
        assert isinstance(text, str) and text.strip(), f"section '{key}' is empty"


def test_render_rejects_unsupported_member_type():
    context = dict(SAFE_CONTEXT, member_type="column")
    with pytest.raises(AITaskUnsupportedError):
        render(context)


@pytest.mark.parametrize("context", [SAFE_CONTEXT, UNSAFE_CONTEXT, WARNING_CONTEXT])
def test_no_remediation_or_redesign_language(context):
    combined = _all_text(render(context))
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in combined, f"Forbidden phrase '{phrase}' found"


def test_unsafe_case_never_claims_a_comfortable_margin():
    sections = render(UNSAFE_CONTEXT)
    combined = " ".join(sections.values()).lower()
    assert "comfortable margin" not in combined
    assert "efficiently utilized" not in combined
    # The failing check is restated plainly, not reassuringly:
    assert "flexure is currently at 130.0% (unsafe)" in combined


def test_overall_review_states_the_verdict():
    for context in (SAFE_CONTEXT, UNSAFE_CONTEXT, WARNING_CONTEXT):
        sections = render(context)
        assert context["verdict"] in sections["overall_review"]


def test_code_compliance_lists_every_verdict_breakdown_category():
    sections = render(WARNING_CONTEXT)
    for entry in WARNING_CONTEXT["verdictBreakdown"]:
        assert f"{entry['label']}: {entry['status']}" in sections["code_compliance"]


def test_drawing_review_only_repeats_the_drawings_own_text():
    """The Drawing Review section must never introduce a metadata or
    warning fact that isn't already one of context['drawing']'s own
    strings -- it may only rephrase the surrounding sentence, not the
    facts themselves."""
    sections = render(WARNING_CONTEXT)
    for line in WARNING_CONTEXT["drawing"]["metadata_lines"]:
        assert line in sections["drawing_review"]
    for warning in WARNING_CONTEXT["drawing"]["warnings"]:
        assert warning.lstrip("\u26a0").strip() in sections["drawing_review"]


def test_drawing_review_reports_no_warnings_when_there_are_none():
    sections = render(SAFE_CONTEXT)
    assert "no unverified detailing" in sections["drawing_review"].lower()


def test_structural_behaviour_reflects_is_doubly():
    singly = render(SAFE_CONTEXT)["structural_behaviour"]
    doubly = render(WARNING_CONTEXT)["structural_behaviour"]
    assert "singly reinforced" in singly.lower()
    assert "no compression reinforcement" in singly.lower()
    assert "doubly reinforced" in doubly.lower()
    assert "compression reinforcement is present" in doubly.lower()


def test_closing_summary_states_no_calculations_were_performed():
    for context in (SAFE_CONTEXT, UNSAFE_CONTEXT, WARNING_CONTEXT):
        sections = render(context)
        assert "no additional calculations were performed" in sections["closing_summary"].lower()
