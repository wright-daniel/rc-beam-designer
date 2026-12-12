"""
tests/ai/test_column_explanation.py

Sprint 2 (Reuse Test): extends EC-001's coverage to member_type="column".
This file is purely additive — no existing test file was modified to
support Column.
"""

from ai.capabilities.engineering_explanation.context_builder import build_context
from ai.capabilities.engineering_explanation.reasoning import render
from ai.interfaces import AIRequest, AITask
from ai.providers.local_provider import LocalAIProvider

COLUMN_RESULT = {
    "summary": "Column design is SAFE. Governing check: Minimum Steel "
                "(SAFE, 0.0% from limit).",
    "designDriver": {"key": "minimumSteel", "label": "Minimum Steel",
                      "status": "SAFE", "marginRatio": 0.0},
    "utilization": {},
    "criticalityRanking": [
        {"label": "Minimum Steel", "ratio": 1.0, "percent": "100.0%",
         "status": "SAFE", "classification": "Near Limit"},
        {"label": "Load Capacity", "ratio": 0.73, "percent": "73.2%",
         "status": "SAFE", "classification": "Efficient"},
    ],
    # column's optimizer result has no 'notation' key, unlike beam's —
    # this is the real shape returned by design_column().
    "recommended": {"count": 4, "diameter": 16, "totalArea": 804.25,
                     "spacing": 263.0},
    "adequate": [{"count": 6, "diameter": 12}],  # must not leak into context
}


def test_build_context_accepts_column_member_type():
    context = build_context(COLUMN_RESULT, "column")
    assert context["member_type"] == "column"
    assert "adequate" not in context


def test_reasoning_render_supports_column():
    context = build_context(COLUMN_RESULT, "column")
    facts, interpretation = render(context)
    assert "Minimum Steel" in facts
    assert "column" in interpretation
    # Notation must be built from count/diameter since column's
    # 'recommended' dict has no pre-built 'notation' string.
    assert "4-16\u00d8" in facts


def test_local_provider_generates_column_explanation_end_to_end():
    context = build_context(COLUMN_RESULT, "column")
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=context)
    response = LocalAIProvider().generate(request)

    assert response.success
    assert response.facts
    assert response.interpretation
    assert response.facts != response.interpretation


def test_column_explanation_via_real_design_column_result():
    """The actual end-to-end path: a real design_column() result, through
    the same Context Builder and provider used for beams, with zero
    changes to AIService, the provider interface, or the Context Builder
    contract."""
    from column_design import design_column

    result = design_column({
        "b": 300, "d": 450, "pu": 1200, "fck": 25, "fy": 415,
        "cover": 40, "barDia": 20, "tieDia": 8,
    })
    context = build_context(result, "column")
    request = AIRequest(task=AITask.EXPLAIN_RESULT, context=context)
    response = LocalAIProvider().generate(request)

    assert response.success
    assert response.facts
    assert response.interpretation
