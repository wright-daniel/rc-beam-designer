"""
ui/notes.py
Plain-text note builders for each structural element.
Return lists of (category, [bullet_strings]) or similar structures
consumed by populate_notes().
No tkinter dependency.
"""


from crack_width import advice


def build_beam_notes(result):
    """Sprint 2A item 4 / Sprint 2B item 4: plain observations, distinct
    from Recommendations. Recommendations only ever appear for UNSAFE/
    DETAILING REQUIRED checks (something to act on). Notes are the
    opposite case -- the design PASSED, but there's something worth an
    engineer's awareness anyway (under-utilized section, generous margin
    over the code minimum). Pure presentation over fields already
    computed elsewhere; no new engineering calculations, no severity, no
    actions -- just observations.

    Sprint 2B item 4 adds a category label per note ("Optimization",
    "Reinforcement", ...) for grouped display -- this does not filter or
    remove any note, every observation from Sprint 2A still appears,
    just organized under a heading.
    """
    notes = []

    flange = result.get("flange")
    if flange:
        notes.append((
            "Section",
            f"Designed as a {flange['type']}-beam for sagging moment, with an effective flange "
            f"width of {flange['bf']:.0f} mm. At the supports of a continuous beam the moment is "
            "hogging and the slab is in tension: design that section as a rectangle of the web "
            "width.",
        ))
    elif result.get("flangeNote"):
        notes.append(("Section", result["flangeNote"]))

    mu_util = result.get("momentUtilization")
    if mu_util and mu_util["ratio"] is not None and mu_util["ratio"] < 0.5:
        notes.append((
            "Optimization",
            f"Beam is lightly utilized in flexure ({mu_util['ratio'] * 100:.0f}% of moment "
            "capacity used). Section dimensions may be reducible if architectural or other "
            "constraints allow.",
        ))

    shear_util = result.get("shearUtilization")
    if shear_util and shear_util["ratio"] < 0.5:
        notes.append((
            "Optimization",
            f"Beam has a comfortable shear reserve ({shear_util['ratio'] * 100:.0f}% of "
            "shear capacity used).",
        ))

    min_steel = result.get("checks", {}).get("minimumSteel")
    if min_steel and min_steel.get("status") == "SAFE" and min_steel.get("required"):
        excess_pct = (min_steel["provided"] / min_steel["required"] - 1) * 100
        if excess_pct > 50:
            notes.append((
                "Reinforcement",
                "Provided reinforcement significantly exceeds the IS 456 Cl. 26.5.1.1(b) "
                f"minimum requirement ({excess_pct:.0f}% above minimum).",
            ))

    crack = result.get("crack")
    if crack and crack["advised"] < crack["width"] <= crack["limit"]:
        notes.append(("Cracks", advice(crack)))

    if result.get("torsion"):
        notes.append((
            "Twisting",
            "Stirrups must be closed, with a bar in every corner, and the supports must be able to hold the beam against "
            "twisting: design them for the same twisting moment.",
        ))
    else:
        notes.append((
            "Twisting",
            "No twisting moment was entered. A beam that carries a slab or balcony on one side only is usually twisted: "
            "enter the twisting moment for it.",
        ))
    notes.append((
        "Not covered",
        "This design does not check openings through the web, or twisting from point loads that sit off the beam's "
        "centre line. Check these separately where they apply.",
    ))
    if result.get("ductile"):
        eq = (result.get("loads") or {}).get("earthquake")
        if not eq:
            text = "Earthquake moments are not included. Add them, or use the Mu and Vu from a frame analysis to IS 1893. "
        elif eq["source"] == "estimate":
            text = ("The earthquake moment is an estimate for a regular building without a soft storey or twisting in plan. "
                    "Confirm it with a frame analysis before building. ")
        else:
            text = ""
        notes.append(("Earthquake", text + "Check the beam-column joints and column strengths separately."))

    return notes


def build_slab_notes(result):
    """Slab S5: plain observations, same convention as build_beam_notes --
    only fires for an otherwise-passing check that's worth an engineer's
    awareness (generous depth margin, light shear utilization, reinforcement
    well above the code minimum). Pure presentation over fields
    slab_design.py already computed; no new engineering calculations.
    """
    notes = []

    depth_check = result.get("checks", {}).get("depthAdequacy")
    if depth_check and depth_check.get("status") == "SAFE" and depth_check.get("required"):
        excess_pct = (depth_check["provided"] / depth_check["required"] - 1) * 100
        if excess_pct > 50:
            notes.append((
                "Optimization",
                f"Depth reserve available ({excess_pct:.0f}% above the minimum "
                "requirement). Section thickness may be reducible if deflection and other "
                "constraints allow.",
            ))

    shear_check = result.get("checks", {}).get("shear")
    if shear_check and shear_check.get("required"):
        ratio = shear_check["provided"] / shear_check["required"]
        if ratio < 0.5:
            notes.append((
                "Optimization",
                f"Shear utilization is low ({ratio * 100:.0f}%).",
            ))

    min_steel = result.get("checks", {}).get("minimumSteel")
    if min_steel and min_steel.get("status") == "SAFE" and min_steel.get("required"):
        excess_pct = (min_steel["provided"] / min_steel["required"] - 1) * 100
        if excess_pct > 50:
            notes.append((
                "Reinforcement",
                "Provided reinforcement exceeds the IS 456 Cl. 26.5.2.1 minimum code "
                f"requirement by {excess_pct:.0f}%.",
            ))

    return notes


def build_column_notes(result):
    """Column Engineering Notes — structured format (v1.2+).

    Each note is a dict:
        clause    : IS 456 clause reference (e.g. "Cl. 26.5.3.1")
        severity  : "Info" | "Advisory" | "Warning"
        category  : display heading (e.g. "Optimization", "Capacity")
        message   : human-readable observation

    Severity guide:
        Info     — routine observation, no action needed
        Advisory — engineer should consider but no code failure
        Warning  — condition the engineer must review before sign-off
    """
    notes = []

    def _note(clause, severity, category, message):
        notes.append({"clause": clause, "severity": severity,
                      "category": category, "message": message})

    util = result.get("loadUtilization")
    if util and util["ratio"] is not None:
        band = util["classification"]
        pct  = util["ratio"] * 100
        if band == "Conservative":
            _note("Cl. 39.3", "Advisory", "Optimization",
                  f"Column is lightly loaded ({pct:.0f}% capacity utilization). "
                  "Section dimensions may be reducible if architectural constraints allow.")
        elif band in ("Highly Utilized", "Near Limit", "Unsafe"):
            margin     = util["capacity"] - util["demand"]
            margin_pct = (margin / util["capacity"] * 100) if util["capacity"] else 0
            sev = "Warning" if band in ("Near Limit", "Unsafe") else "Advisory"
            _note("Cl. 39.3", sev, "Capacity",
                  f"Capacity Margin = {margin:.0f} kN ({margin_pct:.1f}%) — "
                  + ("insufficient reserve." if band in ("Near Limit", "Unsafe")
                     else "column is highly utilized."))

    min_steel = result.get("checks", {}).get("minimumSteel")
    if min_steel and min_steel.get("status") == "SAFE" and min_steel.get("required"):
        excess_pct = (min_steel["provided"] / min_steel["required"] - 1) * 100
        if excess_pct > 50:
            _note("Cl. 26.5.3.1", "Info", "Reinforcement",
                  f"Provided reinforcement exceeds the IS 456 Cl. 26.5.3.1 minimum "
                  f"by {excess_pct:.0f}%.")

    driver = result.get("designDriver")
    if driver and driver["key"] == "minimumSteel" and result.get("verdict") == "SAFE":
        ast_req = result.get("astRequired", 0)
        demand_phrase = (
            "the concrete section alone is sufficient for this load, "
            "so no steel is structurally required by demand"
            if ast_req <= 0
            else f"actual demand requires only {ast_req:.0f} mm²"
        )
        _note("Cl. 26.5.3.1", "Advisory", "Optimization",
              f"Column governed by minimum steel ({demand_phrase}, but "
              f"IS 456 Cl. 26.5.3.1 minimum of "
              f"{min_steel['required']:.0f} mm² is provided). "
              "Consider reducing section size if architectural constraints permit.")

    tie_spacing = result.get("checks", {}).get("tieSpacing")
    if tie_spacing and tie_spacing.get("status") == "SAFE":
        _note("Cl. 26.5.3.2", "Info", "Detailing",
              "Tie spacing complies with IS 456 Cl. 26.5.3.2 limits.")

    sp_pitch = result.get("checks", {}).get("spiralPitch")
    if sp_pitch and sp_pitch.get("status") == "SAFE":
        sd = result.get("spiralDesign", {})
        _note("Cl. 26.5.3.2(a)", "Info", "Detailing",
              f"Spiral pitch {result.get('spiralPitch', 0):.0f} mm complies with "
              f"IS 456 Cl. 26.5.3.2(a) limits "
              f"[{sd.get('minPitch', 0):.0f}–{sd.get('maxPitch', 0):.0f} mm].")

    helix_ratio = result.get("checks", {}).get("helixVolumeRatio")
    if helix_ratio and helix_ratio.get("status") == "SAFE":
        _note("Cl. 39.4.1", "Info", "Detailing",
              "Helix volume ratio satisfies IS 456 Cl. 39.4.1 — "
              "the 5% capacity enhancement has been applied.")

    if helix_ratio and helix_ratio.get("status") == "DETAILING REQUIRED":
        _note("Cl. 39.4.1", "Warning", "Detailing",
              "Helix volume ratio below IS 456 Cl. 39.4.1 minimum. "
              "5% capacity enhancement CANNOT BE CLAIMED until detailing is satisfied.")

    min_bars = result.get("checks", {}).get("minimumBarCount")
    if min_bars and min_bars.get("status") == "SAFE":
        _note("Cl. 26.5.3.1", "Info", "Detailing",
              "Longitudinal reinforcement satisfies the minimum bar count requirement.")

    bar_fit = result.get("barFit")
    if bar_fit and bar_fit.get("status") == "Excellent Fit":
        _note("Cl. 26.3.2", "Info", "Detailing",
              f"Bar arrangement has excellent clear spacing "
              f"({bar_fit['availableClearSpacing']:.0f} mm available vs "
              f"{bar_fit['minClearSpacing']:.0f} mm minimum) — no congestion risk.")

    cn = result.get("classificationNote")
    if cn:
        _note("Cl. 25.1.2", "Warning", "Classification", cn)

    return notes
def build_footing_notes(result):
    """Foundation Sprint F5: plain observations, same convention as
    build_beam_notes / build_slab_notes / build_column_notes -- only fires
    for an otherwise-passing check that's worth an engineer's awareness.
    These are observations, not recommendations (Recommendations is F6,
    not yet built -- it only ever fires on a failing/flagged check).
    Pure presentation over fields footing_design.py already computes
    (utilization classification, reinforcementEfficiency, designDriver);
    no new engineering calculations.
    """
    notes = []

    bearing = result.get("utilization", {}).get("bearingPressure")
    if bearing:
        band = bearing["classification"]
        pct = bearing["ratio"] * 100
        if band == "Overdesigned":
            notes.append((
                "Optimization",
                f"Bearing pressure utilizes only {pct:.0f}% of the safe bearing capacity. "
                "Consider reducing footing size.",
            ))
        elif band in ("Highly Utilized", "Near Limit"):
            check = result.get("checks", {}).get("bearingPressure", {})
            sbc, q = check.get("required"), check.get("provided")
            margin = (sbc - q) if (sbc is not None and q is not None) else None
            margin_pct = (margin / sbc * 100) if margin is not None and sbc else None
            if margin is not None:
                notes.append((
                    "Capacity",
                    f"Bearing Margin = {margin:.4f} N/mm\u00b2 ({margin_pct:.1f}%) -- "
                    + ("little reserve against soil bearing capacity."
                       if band == "Near Limit" else "footing is highly utilized in bearing.")
                ))

    punching = result.get("utilization", {}).get("punchingShear")
    if punching and punching["status"] == "SAFE" and punching["classification"] in ("Highly Utilized", "Near Limit"):
        notes.append((
            "Capacity",
            f"Punching shear utilization is {punching['ratio'] * 100:.0f}% of capacity -- "
            "the governing shear mechanism for this footing.",
        ))

    min_steel = result.get("checks", {}).get("minimumSteel")
    if min_steel and min_steel.get("status") == "SAFE" and min_steel.get("required"):
        excess_pct = (min_steel["provided"] / min_steel["required"] - 1) * 100
        if excess_pct > 50:
            notes.append((
                "Reinforcement",
                "Provided reinforcement significantly exceeds the IS 456 Cl. 34.5 "
                f"minimum requirement ({excess_pct:.0f}% above minimum).",
            ))

    # F4: when minimumSteel is the flexure check's actual governing
    # constraint (Ast,provided clamps to exactly Ast,min while load-driven
    # demand falls short of it), that's a distinct, more actionable finding
    # than the excess note above -- same convention as Column's Sprint 2.3.
    reinf = result.get("reinforcementEfficiency", {})
    if reinf.get("governingByMinimumSteel") and result.get("verdict") == "SAFE":
        notes.append((
            "Optimization",
            "Footing governed by minimum steel requirement, not load demand. "
            "Reinforcement demand from flexure is lower than the IS 456 Cl. 34.5 "
            "minimum that governs the provided steel.",
        ))

    dev_length = result.get("checks", {}).get("developmentLength")
    if dev_length and dev_length.get("status") == "SAFE" and dev_length.get("required"):
        reserve_pct = (dev_length["provided"] / dev_length["required"] - 1) * 100
        if reserve_pct > 100:
            notes.append((
                "Detailing",
                "Development length reserve exceeds 100% -- no anchorage concern exists.",
            ))
        else:
            notes.append((
                "Detailing",
                "Development length satisfies IS 456 Cl. 26.2.1 with adequate margin.",
            ))

    bar_spacing = result.get("checks", {}).get("barSpacing")
    if bar_spacing and bar_spacing.get("status") == "SAFE":
        notes.append((
            "Detailing",
            "Bar spacing complies with IS 456 Cl. 26.3.3(b) limits.",
        ))

    return notes