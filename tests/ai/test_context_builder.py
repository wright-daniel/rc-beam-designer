import pytest

from ai.capabilities.engineering_explanation.context_builder import (
    ContextBuilderError,
    build_context,
)

VERIFIED_RESULT = {
    "summary": "Beam design is SAFE. Governing check: Flexure.",
    "designDriver": {"key": "Flexure", "label": "Flexure", "status": "SAFE",
                      "marginRatio": -0.2},
    "utilization": {"flexure": {"ratio": 0.8, "percent": "80.0%",
                                 "label": "Flexure", "status": "SAFE",
                                 "classification": "Efficient"}},
    "criticalityRanking": [
        {"label": "Flexure", "ratio": 0.8, "percent": "80.0%",
         "status": "SAFE", "classification": "Efficient"},
    ],
    "recommended": {"count": 4, "diameter": 20, "notation": "4-20\u00d8"},
    # deliberately present to prove the Context Builder leaves it out:
    "adequate": [{"notation": "irrelevant"}],
    "nearMiss": [{"notation": "also irrelevant"}],
    "b": 300, "D": 600,  # raw geometry inputs, must not leak into context
}


def test_build_context_returns_only_allowed_fields():
    context = build_context(VERIFIED_RESULT, "beam")

    assert set(context.keys()) == {
        "member_type", "summary", "designDriver", "utilization",
        "criticalityRanking", "recommended",
    }
    assert context["member_type"] == "beam"
    assert context["summary"] == VERIFIED_RESULT["summary"]


def test_build_context_excludes_forbidden_fields():
    context = build_context(VERIFIED_RESULT, "beam")

    assert "adequate" not in context
    assert "nearMiss" not in context
    assert "b" not in context
    assert "D" not in context


def test_build_context_rejects_unknown_member_type():
    with pytest.raises(ContextBuilderError):
        build_context(VERIFIED_RESULT, "spaceship")


@pytest.mark.parametrize("missing_field", [
    "summary", "designDriver", "utilization", "criticalityRanking", "recommended",
])
def test_build_context_rejects_incomplete_result(missing_field):
    incomplete = dict(VERIFIED_RESULT)
    del incomplete[missing_field]
    with pytest.raises(ContextBuilderError):
        build_context(incomplete, "beam")
