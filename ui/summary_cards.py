"""
ui/summary_cards.py
Pure-function row builders for each element's summary card.
Each function takes (input_dict, result) or (result,) and returns
a list of (label, value[, color]) tuples consumed by populate_kv_card().
No tkinter dependency.
"""
from .colors    import _CONSTRUCTABILITY_COLORS, _utilization_color, verdict_label_color
from .formatting import _design_driver_text


def build_slab_summary_rows(result):
    """Slab S2: executive 'Design Summary Card' rows -- same convention as
    build_beam_summary_rows (final outcomes only, no required-vs-provided
    arithmetic; that detail lives in the Design Checks table and, for
    failing/flagged checks, the Recommendations section below). Pure
    presentation over fields slab_design.py already computes -- exactly
    the seven fields called for in the Slab 2.0 S2 spec, deliberately no
    more (moment coefficients, utilization ratios, etc. stay out of the
    summary card and are not duplicated here).
    """
    ds = result["detailingSummary"]
    rq = result["reinforcementQuantity"]
    secondary_label = ds["secondarySteel"]["label"]  # "Distribution" or "Secondary (Y-direction)"

    return [
        ("Slab Type:", ds["slabType"]),
        ("Effective Depth:", f"{result['effectiveDepth']:.0f} mm"),
        ("Effective Span:", f"{result['effectiveSpan']:.3f} m"),
        ("Factored Load:", f"{result['factoredLoad']:.2f} kN/m\u00b2"),
        ("Main Reinforcement:", ds["mainSteelNotation"]),
        (f"{secondary_label} Reinforcement:", ds["secondarySteelNotation"]),
        ("Reinforcement Quantity:", f"{rq['totalKgPerM2']:.2f} kg/m\u00b2"),
    ]


def build_beam_summary_rows(result):
    """Executive 'Design Summary Card' rows -- final outcomes only.

    Deliberately leaves out tau_v/tau_c, clause numbers, and required-vs-
    provided arithmetic: that detail already lives in the Design Checks
    table and (for failing/flagged checks) the Recommendations section.
    Pure presentation over fields beam_design.py already computes.

    Sprint 2A adds Moment Demand/Capacity/Utilization and (when shear was
    run) Shear Demand/Capacity/Utilization rows, sourced from
    result["momentUtilization"]/["shearUtilization"] -- both pure ratios
    over numbers beam_design.py already computed elsewhere, not new
    engineering calculations.
    """
    ds = result["detailingSummary"]
    kind = "Doubly Reinforced" if result["isDoubly"] else "Singly Reinforced"

    bs = ds["bottomSteel"]
    bottom_text = bs["notation"] if bs["provided"] is not None else "DETAILING REQUIRED"

    if result["isDoubly"]:
        ts = ds["topSteel"]
        top_text = ts["notation"] if ts["provided"] is not None else "DETAILING REQUIRED"
    else:
        top_text = "Not Required"

    if ds.get("stirrups"):
        shear_text = ds["stirrups"]["notation"]
    else:
        shear_text = "Not Designed (no Vu supplied)"

    rows = [
        ("Section Type:", kind),
        ("Bottom Reinforcement:", bottom_text),
        ("Top Reinforcement:", top_text),
        ("Shear Reinforcement:", shear_text),
        ("Effective Depth:", f"{result['d']:.0f} mm"),
    ]

    # Sprint 2A item 3: state the single-layer "no issue" outcome plainly
    # in the summary instead of leaving it unsaid -- previously this case
    # produced no check at all and therefore no visible statement
    # anywhere in the UI. When multi-layer detailing did shift the
    # centroid, point to the existing Recommendations card (which already
    # carries the full interpretation + Design d/Actual d/Difference
    # breakdown) rather than duplicating those numbers here.
    #
    # Bug fix: reuse bs/ts (already resolved above) instead of re-deriving
    # layer counts straight from tensionBars/compressionBars. When no bar
    # arrangement fits at all, layerCount is explicitly set to None (not
    # omitted) by the optimizer, so `.get("layerCount", 1)` silently
    # returned None there (the default only applies when the key is
    # *missing*) and crashed on the `<= 1` comparison below. bs["provided"]
    # being None is the same "nothing fits" signal already used for the
    # Bottom/Top Reinforcement rows above, so check that first instead.
    if bs["provided"] is None or (result["isDoubly"] and ts["provided"] is None):
        eff_depth_text = "Not applicable -- bar arrangement not yet resolved (see Bottom/Top Reinforcement above)."
    else:
        tension_layers = (result.get("tensionBars") or {}).get("layerCount") or 1
        compression_layers = ((result.get("compressionBars") or {}).get("layerCount") or 1) if result["isDoubly"] else 1
        if tension_layers <= 1 and compression_layers <= 1:
            eff_depth_text = "Single-layer reinforcement. Provided effective depth matches design assumption."
        else:
            eff_depth_text = "Multi-layer reinforcement -- see Recommendations for centroid shift and impact."
    rows.append(("Effective Depth Review:", eff_depth_text))

    mu_util = result.get("momentUtilization")
    if mu_util and mu_util["ratio"] is not None:
        rows += [
            ("Moment Demand:", f"{mu_util['demand']:.1f} kNm"),
            ("Moment Capacity:", f"{mu_util['capacity']:.1f} kNm"),
            ("Moment Utilization:", f"{mu_util['ratio'] * 100:.0f}%"),
        ]
    else:
        # muLim is 0 only in a degenerate/invalid input case; fall back to
        # the original single-line capacity display rather than divide by
        # zero or show a misleading utilization percentage.
        rows.append(("Moment Capacity:", f"{result['muLim']:.2f} kNm"))

    shear_util = result.get("shearUtilization")
    if shear_util:
        rows += [
            ("Shear Demand (\u03c4v):", f"{shear_util['demand']:.2f} N/mm\u00b2"),
            ("Shear Capacity (\u03c4c,max):", f"{shear_util['capacity']:.2f} N/mm\u00b2"),
            ("Shear Utilization:", f"{shear_util['ratio'] * 100:.0f}%"),
        ]

    return rows


def build_column_summary_rows(input_dict, result):
    """Column 2.0 (Sprint 1): executive 'Design Summary Card' rows, same
    convention as build_beam_summary_rows / build_slab_summary_rows --
    final outcomes only, no required-vs-provided arithmetic (that detail
    lives in the Design Checks table). Pure presentation over fields
    column_design.py already computes; the field list mirrors the
    Column 2.0 upgrade plan's worked example (Column Type / Size /
    Factored Load / Concrete / Steel / Longitudinal Reinforcement /
    Ast Required / Ast Provided / Steel % / Tie Reinforcement) plus a
    Capacity Utilization row for the loadUtilization field.

    Sprint 2.2 adds a colored Bar Fit row (full breakdown in the Bar Fit
    Review collapsible) and rewrites Design Driver from a bare percentage
    into a check-specific narrative (_design_driver_text).
    """
    util = result["loadUtilization"]
    util_text = f"{util['ratio'] * 100:.1f}%" if util["ratio"] is not None else "N/A"
    util_color = _utilization_color(util["ratio"])
    # Sprint 4A: append the 5-band classification
    # (column_design._classify_capacity_utilization) to the bare
    # percentage already shown -- "90.9% (Highly Utilized)" instead of
    # just "90.9%", so the summary card states the engineering read, not
    # just the number, without the engineer having to open the Capacity
    # Review panel for it.
    if util["ratio"] is not None:
        util_text = f"{util_text} ({util['classification']})"

    # Constructability (Sprint 4A): replaces the old raw Bar Fit row
    # ("Excellent Fit (172 mm clear spacing)" -- true for almost every
    # practical column, so it carried little signal) with the
    # count+symmetry+congestion composite rating from
    # column_design._classify_constructability. The full geometric
    # clear-spacing breakdown (including the original Bar Fit status)
    # still lives in the Bar Fit Review collapsible below, unchanged.
    bar_fit = result.get("barFit", {})
    constructability_rating = bar_fit.get("constructabilityRating", "N/A")
    constructability_text = (
        f"{constructability_rating} ({bar_fit.get('availableClearSpacing', 0):.0f} mm clear spacing)"
        if bar_fit else "N/A"
    )

    # Design Driver (Sprint 2.1, item 3; narrative rewritten Sprint 2.2):
    # which single check is closest to/furthest past its limit -- see
    # column_design._compute_design_driver for the direction-aware
    # margin-ratio logic, and _design_driver_text above for the
    # check-specific narrative (replaces the old bare-percentage text;
    # a 0.0 margin is now a real finding -- e.g. "Minimum Steel
    # Requirement governs" -- rather than being suppressed as "no
    # driver", since tieSpacing's tautological 0.0 margin is excluded
    # from candidacy upstream in column_design.py).
    driver_text = _design_driver_text(result)

    # Lookup table: one entry per supported column type.
    # Adding a new type (e.g. "long_spiral") requires only a new dict here,
    # not a search for binary branches throughout the function.
    _COLUMN_TYPE_UI = {
        "tied": {
            "label": "Short Tied Column",
            "size_label": "Size:",
            "transverse_label": "Tie Reinforcement:",
        },
        "long_tied": {
            "label": "Long Tied Column",
            "size_label": "Size:",
            "transverse_label": "Tie Reinforcement:",
        },
        "spiral": {
            "label": "Spiral Column",
            "size_label": "Diameter:",
            "transverse_label": "Spiral Reinforcement:",
        },
    }

    column_type = input_dict.get("columnType", "tied")
    column_behavior = input_dict.get("columnBehavior", "short")
    # "long_tied" is a UI-only key -- design_column() itself never sees or
    # returns it (it dispatches on columnType="tied"/"spiral" plus a
    # separate columnBehavior="long" flag; see main.py's on_design Sprint 0
    # comment). Recombine the two fields here, at the one place that needs
    # a single label, rather than teaching the engine a label it has no
    # other use for.
    ui_key = "long_tied" if (column_type == "tied" and column_behavior == "long") else column_type
    ui = _COLUMN_TYPE_UI.get(ui_key, _COLUMN_TYPE_UI["tied"])

    col_type_label    = ui["label"]
    size_label        = ui["size_label"]
    transverse_label  = ui["transverse_label"]

    if column_type == "spiral":
        size_value = f"\u00d8{input_dict['diameter']:.0f} mm"
        transverse_value = (
            f"\u00d8{input_dict['spiralDia']:.0f} mm @ {result['spiralPitch']:.0f} mm pitch"
        )
    else:
        size_value = f"{input_dict['b']:.0f} \u00d7 {input_dict['d']:.0f} mm"
        transverse_value = (
            f"{input_dict['tieDia']:.0f} mm @ {result['tieSpacing']:.0f} mm c/c"
        )

    rows = [
        ("Column Type:", col_type_label),
        (size_label, size_value),
        ("Gross Area Ag:", f"{result['area']:,.0f} mm\u00b2"),
        ("Factored Load:", f"{input_dict['pu']:.1f} kN"),
        ("Load Capacity Pu,max:", f"{util['capacity']:.1f} kN"),
        ("Concrete:", f"M{input_dict['fck']:.0f}"),
        ("Steel:", f"Fe{input_dict['fy']:.0f}"),
        ("Longitudinal Reinforcement:", f"{result['numBars']}-{input_dict['barDia']:.0f} mm bars"),
        ("Ast Required:", f"{result['astRequired']:.0f} mm\u00b2"),
        ("Ast Provided:", f"{result['astProvided']:.0f} mm\u00b2"),
        ("Steel Percentage:", f"{result['steelPercent']:.2f}%"),
        (transverse_label, transverse_value),
    ]

    # Long Tied columns carry slenderness data that Short Tied / Spiral
    # columns do not. Append the IS 456 Cl. 25.1.2 / 39.7.1 quantities
    # immediately after transverse reinforcement so the engineer can see
    # the governing axis, amplification factor, and method applicability
    # without opening the Checks table.
    if ui_key == "long_tied":
        slender = result.get("slender")
        if slender:
            gov_axis   = slender.get("governingAxis", "—")
            slend_x    = slender.get("slendernessX", 0)
            slend_y    = slender.get("slendernessY", 0)
            le         = slender.get("effectiveLength", 0)
            k          = slender.get("effectiveLengthFactor", 0)
            emin       = slender.get("eMinGoverning", 0)
            madd       = slender.get("mAddGoverning", 0)
            pu_orig    = slender.get("puOriginal", 0)
            pu_design  = slender.get("puDesign", 0)
            e_over_d   = slender.get("eOverD", 0)
            applicability = slender.get("methodApplicability")
            if isinstance(applicability, dict):
                applicability_text = f"{applicability.get('label', '—')}\n{applicability.get('note', '')}"
            else:
                # methodApplicability isn't computed by column_slenderness.py
                # yet (pending roadmap work) -- show a plain placeholder
                # rather than crashing on .get() against a non-dict default.
                applicability_text = "—"
            rows += [
                ("Effective Length:",
                    f"{le:.0f} mm  (k = {k:.2f})"),
                ("Slenderness Ratio:",
                    f"X = {slend_x:.1f},  Y = {slend_y:.1f}  (governing: {gov_axis})"),
                ("Minimum Eccentricity:",
                    f"{emin:.1f} mm  (governing axis)"),
                ("Additional Moment:",
                    f"{madd:.2f} kN\u00b7m  (IS 456 Cl. 39.7.1)"),
                ("Amplified Pu:",
                    f"{pu_orig:.0f} kN \u2192 {pu_design:.0f} kN"),
                ("e/D Ratio:",
                    f"{e_over_d:.3f}"),
                ("Method Applicability:", applicability_text),
            ]

    rows += [
        ("Capacity Utilization:", util_text, util_color),
        ("Constructability:", constructability_text, _CONSTRUCTABILITY_COLORS.get(constructability_rating)),
        ("Design Driver:", driver_text),
    ]

    return rows


def build_footing_summary_card_rows(input_dict, result):
    """P9.1: executive summary card rows for the Footing Design tab.

    Returns a list of (label, value[, color]) tuples suitable for
    populate_kv_card().  Every value comes from fields footing_design.py
    already computes — no new engineering here.

    The card shows:
        Footing Size        2400 × 2400 × 450 mm
        Concrete            M25
        Steel               Fe415
        Reinforcement       ⌀12 @ 150 mm c/c (EW)
        Bearing Utilization   92.6%  (classification)
        Flexure Utilization   97.5%  (classification)
        Shear Utilization     79.7%  (worst of 1-way / punching)
        Steel Efficiency      82.4%  (Good / Governed by Min Steel)
        Verdict             SAFE
        Governing Check     Flexure
    """
    util       = result.get("utilization", {})
    checks     = result.get("checks", {})
    bar_dia    = input_dict["barDia"]
    spacing    = result.get("spacing", 0)
    ast_req    = result["astRequired"]
    ast_prov   = result["astProvided"]
    efficiency = (ast_req / ast_prov * 100) if ast_prov else 0.0

    # Bearing utilization
    bearing_u  = util.get("bearingPressure", {})
    bearing_r  = bearing_u.get("ratio")
    bearing_pct = f"{bearing_r * 100:.1f}%" if bearing_r is not None else "N/A"
    bearing_cls = bearing_u.get("classification", "")
    bearing_text = f"{bearing_pct}  ({bearing_cls})" if bearing_cls else bearing_pct
    bearing_color = _utilization_color(bearing_r)

    # Flexure utilization
    flexure_u  = util.get("flexure", {})
    flexure_r  = flexure_u.get("ratio")
    flexure_pct = f"{flexure_r * 100:.1f}%" if flexure_r is not None else "N/A"
    flexure_cls = flexure_u.get("classification", "")
    flexure_text = f"{flexure_pct}  ({flexure_cls})" if flexure_cls else flexure_pct
    flexure_color = _utilization_color(flexure_r)

    # Shear utilization — worst of one-way and punching
    oneway_r   = (util.get("oneWayShear")   or {}).get("ratio", 0.0)
    punching_r = (util.get("punchingShear") or {}).get("ratio", 0.0)
    shear_r    = max(oneway_r, punching_r)
    shear_governing = "One-Way" if oneway_r >= punching_r else "Punching"
    shear_cls  = (util.get("oneWayShear") if oneway_r >= punching_r
                  else util.get("punchingShear") or {}).get("classification", "")
    shear_text = (f"{shear_r * 100:.1f}%  ({shear_cls}, {shear_governing})"
                  if shear_cls else f"{shear_r * 100:.1f}%  ({shear_governing})")
    shear_color = _utilization_color(shear_r)

    # Steel efficiency / reinforcement
    reinf = result.get("reinforcementEfficiency", {})
    if reinf.get("minimumSteelDeficient"):
        # P9.11: minimumSteel has actually failed -- showing an Excellent/
        # Good efficiency band here would contradict the UNSAFE verdict,
        # since this percentage is required-vs-provided against flexural
        # demand only and says nothing about the (separately failing)
        # code-minimum check.
        steel_eff_text = f"{efficiency:.1f}%  (Minimum Steel Deficiency)"
    elif reinf.get("governingByMinimumSteel"):
        steel_eff_text = f"{efficiency:.1f}%  (Governed by Minimum Steel)"
    else:
        cls = reinf.get("classification", "")
        steel_eff_text = f"{efficiency:.1f}%  ({cls})" if cls else f"{efficiency:.1f}%"
    steel_eff_color = (
        verdict_label_color("UNSAFE") if reinf.get("minimumSteelDeficient")
        else _utilization_color(efficiency / 100.0)
    )

    # Verdict
    verdict = result.get("verdict", "SAFE")
    verdict_color = verdict_label_color(verdict)

    # Governing check (Design Driver)
    driver = result.get("designDriver")
    governing_text = driver["label"] if driver else "N/A"

    rows = [
        ("Footing Size:",     f"{result['length']:.0f} × {result['width']:.0f} × {result['depth']:.0f} mm"),
        ("Concrete:",         f"M{input_dict['fck']}"),
        ("Steel:",            f"Fe{input_dict['fy']}"),
        ("Reinforcement:",    f"⌀{bar_dia} @ {spacing:.0f} mm c/c (EW)"),
        ("Bearing Utilization:",  bearing_text,  bearing_color),
        ("Flexure Utilization:",  flexure_text,  flexure_color),
        ("Shear Utilization:",    shear_text,    shear_color),
        ("Steel Efficiency:",     steel_eff_text, steel_eff_color),
        ("Verdict:",          verdict,           verdict_color),
        ("Governing Check:",  governing_text),
    ]
    return rows