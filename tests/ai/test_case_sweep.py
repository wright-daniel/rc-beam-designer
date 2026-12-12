"""
tests/ai/test_case_sweep.py

Sprint 4 (Refinement): a broad sweep of real design_beam()/design_column()
results, chosen specifically to vary the governing check and
classification beyond what Sprints 1-3 happened to exercise. Purely
additive.

Includes a specific regression guard for a real case where designDriver
and the top of criticalityRanking are DIFFERENT checks (a spiral column:
governed by Helix Volume Ratio, most critical by Min. Bar Count) — the
first case where these two fields diverge. The template must keep them
correctly attributed rather than conflating which check "narrow margin"
etc. refers to.
"""

from beam_design import design_beam
from column_design import design_column
from ai.capabilities.engineering_explanation.context_builder import build_context
from ai.capabilities.engineering_explanation.reasoning import render

FORBIDDEN_PHRASES = ["revise", "increase", "reduce spacing", "add reinforcement"]

CASES = [
    ("beam", {"b": 250, "D": 450, "cover": 25, "mainBarDia": 16, "fck": 20,
              "fy": 415, "mu": 40, "vu": 180}),
    ("beam", {"b": 200, "D": 350, "cover": 25, "mainBarDia": 12, "fck": 20,
              "fy": 415, "mu": 5}),
    ("beam", {"b": 400, "D": 800, "cover": 40, "mainBarDia": 25, "fck": 30,
              "fy": 500, "mu": 300, "vu": 250}),
    ("column", {"b": 400, "d": 400, "pu": 800, "fck": 25, "fy": 415,
                "cover": 40, "barDia": 20, "tieDia": 8}),
    ("column", {"b": 230, "d": 230, "pu": 600, "fck": 20, "fy": 415,
                "cover": 40, "barDia": 16, "tieDia": 8}),
    ("column", {"diameter": 400, "pu": 1500, "fck": 25, "fy": 415,
                "cover": 40, "barDia": 20, "spiralDia": 8,
                "columnType": "spiral"}),
]


def _run(member_type, inputs):
    fn = design_beam if member_type == "beam" else design_column
    result = fn(inputs)
    context = build_context(result, member_type)
    facts, interpretation = render(context)
    return result, facts, interpretation


def test_sweep_contains_no_remediation_language():
    for member_type, inputs in CASES:
        _, facts, interpretation = _run(member_type, inputs)
        combined = (facts + " " + interpretation).lower()
        for phrase in FORBIDDEN_PHRASES:
            assert phrase not in combined, (
                f"Forbidden phrase '{phrase}' found for {member_type} {inputs}"
            )


def test_sweep_unsafe_cases_never_claim_a_comfortable_margin():
    for member_type, inputs in CASES:
        result, facts, interpretation = _run(member_type, inputs)
        if result.get("verdict") == "UNSAFE":
            assert "comfortable margin" not in interpretation.lower()
            assert "efficient" not in interpretation.lower()


def test_sweep_every_case_names_its_governing_check():
    for member_type, inputs in CASES:
        result, facts, interpretation = _run(member_type, inputs)
        driver_label = result["designDriver"]["label"]
        assert driver_label in facts
        assert driver_label in interpretation


def test_divergent_driver_and_top_check_stay_correctly_attributed():
    """The spiral column case: designDriver ('Helix Volume Ratio') and
    criticalityRanking[0] ('Min. Bar Count') are genuinely different
    checks. Both must appear, and the margin/classification language must
    be attached to the check it actually describes (top_check), not
    silently reassigned to the governing driver."""
    result, facts, interpretation = _run("column", {
        "diameter": 400, "pu": 1500, "fck": 25, "fy": 415, "cover": 40,
        "barDia": 20, "spiralDia": 8, "columnType": "spiral",
    })
    driver_label = result["designDriver"]["label"]
    top_label = result["criticalityRanking"][0]["label"]
    assert driver_label != top_label, (
        "This test's fixture is supposed to exercise a divergent case — "
        "if the engine no longer produces one for these inputs, replace "
        "the fixture rather than deleting this test."
    )
    assert driver_label in interpretation
    assert top_label in interpretation
    # The margin/status sentence must be anchored to top_label by name,
    # not left ambiguous as to which check it's describing.
    assert f"the {top_label} check" in interpretation.lower() or \
           f"Based on the {top_label}" in interpretation
