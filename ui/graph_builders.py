"""
ui/graph_builders.py
Pure-function graph-spec builders -- turn an already-verified design
result into the small, renderer-agnostic dicts ui/graphs.py draws.

Same convention as ui/summary_cards.py / ui/recommendations.py / ui/notes.py:
no tkinter dependency, and no new engineering calculations. Every number
here is either read straight off a result beam_design.py (etc.) already
computed, or a plain ratio/relabeling of two such numbers -- exactly the
same "pure derived ratio, not new engineering" rule Sprint 2A already
applied to momentUtilization/shearUtilization.

Engineering Workspace roadmap, Phase 3 ("Graph Builder layer"):
    build_beam_graphs(result)   -- IMPLEMENTED (this file)
    build_column_graphs(result) -- not yet implemented
    build_slab_graphs(result)   -- not yet implemented
    build_footing_graphs(result)-- not yet implemented
Each returns a list of graph specs in display order. A spec is:

    {
        "id": str,                    # stable key, e.g. "utilization"
        "title": str,                 # card header text
        "type": "hbar" | "beam_diagram",
        "available": bool,            # False -> GraphCard shows "reason" instead
        "reason": str | None,
        ... type-specific fields, see ui/graphs.py's draw_hbar_chart /
        draw_moment_diagram / draw_shear_diagram docstrings for the exact
        fields each renderer reads ...
    }

A spec being "available: False" is not an error -- it's the normal state
before a span/Vu is supplied, or before a bar arrangement resolves, same
as CollapsibleSection bodies and Recommendations already render an
explicit "nothing to show yet" state rather than nothing at all.
"""
from .colors import _utilization_color


#: Support types this module knows a closed-form single-span moment/shear
#: SHAPE for (not a full analysis -- see _build_moment_graph docstring).
#: "continuous" is deliberately excluded: a continuous beam's true moment
#: distribution depends on span/stiffness ratios this tool doesn't model,
#: and drawing a single-span shape under that label would misrepresent it.
_DIAGRAM_SUPPORTED_SUPPORT_TYPES = {"simply_supported", "cantilever"}


def build_beam_graphs(input_dict, result):
    """Ordered list of graph specs for the Beam tab's "Engineering Graphs"
    section. `input_dict` is the same dict on_design() built for
    design_beam(); `result` is design_beam()'s return value."""
    return [
        _build_utilization_graph(result),
        _build_moment_graph(input_dict, result),
        _build_shear_graph(input_dict, result),
        _build_optimizer_graph(result),
    ]


def _utilization_bar(label, ratio):
    return {
        "label": label,
        "value": ratio,
        "value_label": f"{ratio:.2f}",
        # Reuse the existing 4-band utilization color (ui/colors.py) --
        # the same green/yellow/orange/red thresholds the Column module's
        # Capacity Utilization row already uses -- rather than invent a
        # second palette for what is the same concept (demand/capacity).
        "color": _utilization_color(ratio) or "#3b82f6",
    }


def _build_utilization_graph(result):
    """Graph 1: one bar per check that already reports a demand/capacity
    (or required/provided) pair. Exactly the "Already computed. No
    calculations. Just plotting." case from the roadmap -- every ratio
    here is read from a field beam_design.py already populated.
    """
    bars = []

    mu_util = result.get("momentUtilization")
    if mu_util and mu_util.get("ratio") is not None:
        bars.append(_utilization_bar("Flexure (Mu)", mu_util["ratio"]))

    shear_util = result.get("shearUtilization")
    if shear_util and shear_util.get("ratio") is not None:
        bars.append(_utilization_bar("Shear (Vu)", shear_util["ratio"]))

    checks = result.get("checks", {})

    deflection = checks.get("deflection")
    if deflection and deflection.get("status") != "NOT EVALUATED" \
            and deflection.get("required") and deflection.get("provided") is not None:
        # required/provided here are L/d ratios (allowable vs actual), not
        # areas -- a HIGHER actual L/d is worse, so utilization is
        # provided/required (matches the check's own "actual <= allowable
        # is SAFE" sense), not the inverse.
        bars.append(_utilization_bar("Deflection (L/d)", deflection["provided"] / deflection["required"]))

    dev_length = checks.get("developmentLengthTension")
    if dev_length and dev_length.get("required") and dev_length.get("provided"):
        # Here it's the opposite direction: required Ld / available Ld
        # (more available headroom is better), matching that check's own
        # "available >= required is SAFE" sense.
        bars.append(_utilization_bar("Development Length", dev_length["required"] / dev_length["provided"]))

    if not bars:
        return {
            "id": "utilization", "title": "Utilization (All Checks)", "type": "hbar",
            "available": False,
            "reason": "Run a design to see utilization ratios.",
        }

    return {
        "id": "utilization",
        "title": "Utilization (All Checks)",
        "type": "hbar",
        "available": True,
        "x_axis_label": "Utilization (\u2264 1.00)",
        "reference_value": 1.0,
        "reference_label": "\u2264 1.00",
        # Same 4-band thresholds _utilization_color itself applies
        # (<75 / 75-90 / 90-100 / >100) -- restated here as a legend so the
        # bar colors are explained on the card, not just implied by a
        # semantic-but-uncaptioned red/green.
        "legend": [
            {"color": "#15803d", "label": "< 75%"},
            {"color": "#ca8a04", "label": "75\u201390%"},
            {"color": "#c2410c", "label": "90\u2013100%"},
            {"color": "#b91c1c", "label": "> 100%"},
        ],
        "bars": bars,
    }


def _build_moment_graph(input_dict, result):
    """Graph 2: bending moment diagram.

    This is a SHAPE, not a re-analysis: Mu itself is a direct user input
    to design_beam() (not derived from span/load here), so the only thing
    this can legitimately draw is the standard textbook moment shape for
    the selected single-span support condition, scaled so its peak equals
    the already-computed/-supplied Mu -- e.g. for a simply-supported span
    under UDL, M(x) = 4*Mu*x*(L-x)/L^2 is the general parabola satisfying
    M(0)=M(L)=0 and M(L/2)=Mu; it does not depend on knowing the actual
    load, only on the well-established shape for that support condition.
    Restricted to support types this shape genuinely applies to (see
    _DIAGRAM_SUPPORTED_SUPPORT_TYPES) -- "continuous" is refused rather
    than guessed at.
    """
    spec = {"id": "moment", "title": "Bending Moment Diagram", "type": "beam_diagram", "subtype": "moment"}

    span = input_dict.get("span")
    mu = input_dict.get("mu")
    support_type = input_dict.get("supportType") or "simply_supported"

    if not span:
        spec.update(available=False, reason="Provide a span (L) to see the bending moment diagram.")
        return spec
    if support_type not in _DIAGRAM_SUPPORTED_SUPPORT_TYPES:
        spec.update(available=False, reason=(
            "Moment diagram shape is available for simply-supported and cantilever "
            "spans only -- a continuous beam's true distribution depends on span/"
            "stiffness ratios this tool doesn't model."
        ))
        return spec

    spec.update(
        available=True,
        span_m=span,
        support_type=support_type,
        peak_value=mu,
        unit="kN-m",
        peak_label=f"Mu,max = {mu:.1f} kN-m",
        subtitle=("Simply-supported span, UDL shape" if support_type == "simply_supported"
                   else "Cantilever span, UDL shape"),
    )
    return spec


def _build_shear_graph(input_dict, result):
    """Graph 3: shear force diagram -- same "known shape, known peak"
    logic as _build_moment_graph, using the already-supplied Vu."""
    spec = {"id": "shear", "title": "Shear Force Diagram", "type": "beam_diagram", "subtype": "shear"}

    span = input_dict.get("span")
    vu = input_dict.get("vu")
    support_type = input_dict.get("supportType") or "simply_supported"

    if not vu:
        spec.update(available=False, reason="Provide a factored shear Vu to see the shear force diagram.")
        return spec
    if not span:
        spec.update(available=False, reason="Provide a span (L) to see the shear force diagram.")
        return spec
    if support_type not in _DIAGRAM_SUPPORTED_SUPPORT_TYPES:
        spec.update(available=False, reason=(
            "Shear diagram shape is available for simply-supported and cantilever "
            "spans only -- a continuous beam's true distribution depends on span/"
            "stiffness ratios this tool doesn't model."
        ))
        return spec

    spec.update(
        available=True,
        span_m=span,
        support_type=support_type,
        peak_value=vu,
        unit="kN",
        peak_label=f"Vu = {vu:.1f} kN",
        subtitle=("Simply-supported span, UDL shape" if support_type == "simply_supported"
                   else "Cantilever span, UDL shape"),
    )
    return spec


def _build_optimizer_graph(result):
    """Graph 4: the recommended bar arrangement vs. its ranked runner-ups
    -- reinforcement_optimizer.select_beam_bars() already ranks and
    returns these (`recommended` + `alternatives`); this just relabels
    them as bar-chart rows. Only available for the single-layer case,
    since that's the only path that returns ranked alternatives today
    (multi-layer detailing returns just the one best-found arrangement --
    see select_beam_bars_with_layers's docstring).
    """
    spec = {"id": "optimizer", "title": "Optimization Comparison (Beam)", "type": "hbar"}

    tension_bars = result.get("tensionBars")
    if not tension_bars or not tension_bars.get("fits") or not tension_bars.get("alternatives"):
        spec.update(available=False, reason=(
            "Optimizer comparison is shown once a single-layer tension bar "
            "arrangement is found (not available for multi-layer detailing)."
        ))
        return spec

    ast_required = tension_bars["astRequired"]
    recommended = {"notation": tension_bars["notation"], "totalArea": tension_bars["totalArea"]}
    options = [recommended] + tension_bars["alternatives"][:4]

    bars = []
    for i, opt in enumerate(options):
        area = opt["totalArea"]
        ratio = ast_required / area if area else None
        label = f"{i + 1} (Best): {opt['notation']}" if i == 0 else f"{i + 1}: {opt['notation']}"
        value_label = f"{area:.0f} mm\u00b2 (util. {ratio:.2f})" if ratio is not None else f"{area:.0f} mm\u00b2"
        bars.append({
            "label": label,
            "value": area,
            "value_label": value_label,
            "color": "#15803d" if i == 0 else "#3b82f6",
        })

    spec.update(
        available=True,
        x_axis_label="Provided Steel Area (mm\u00b2)",
        reference_value=ast_required,
        reference_label=f"Required = {ast_required:.0f} mm\u00b2",
        legend=[
            {"color": "#15803d", "label": "Recommended"},
            {"color": "#3b82f6", "label": "Alternative"},
        ],
        bars=bars,
    )
    return spec
