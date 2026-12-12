"""Footing recommendation rules."""

FOOTING_RECOMMENDATION_RULES = {
    # These three are Capacity checks where "provided" is the applied
    # demand and "required" is the permissible limit (comparator "<=") --
    # the opposite shape from Reinforcement checks like flexure/
    # minimumSteel where "required" is the demand. required - provided
    # would be negative here, so deficit_label is omitted on all three
    # (same fix as barSpacing/maximumSteel above) and the actual excess
    # is stated in the action text instead.
    "bearingPressure": {
        "title": "Bearing Pressure Exceedance",
        "required_label": "Safe Bearing Capacity", "provided_label": "Bearing Pressure", "unit": "N/mm\u00b2",
        "actions": [
            ("Increase footing plan dimensions", "High"),
            ("Increase footing depth (reduces net upward pressure marginally)", "Low"),
            ("Verify soil safe bearing capacity (SBC) with a geotechnical report", "Medium"),
        ],
    },
    "oneWayShear": {
        "title": "One-Way Shear Deficit",
        "required_label": "Permissible \u03c4c", "provided_label": "Applied \u03c4v", "unit": "N/mm\u00b2",
        "actions": [
            ("Increase footing depth", "High"),
            ("Increase concrete grade", "Medium"),
            ("Increase footing plan dimensions to reduce shear demand", "Medium"),
        ],
    },
    "punchingShear": {
        "title": "Punching Shear Deficit",
        "required_label": "Required \u03c4c", "provided_label": "Provided \u03c4v", "unit": "N/mm\u00b2",
        "actions": [
            ("Increase footing depth", "High"),
            ("Increase footing plan dimensions", "High"),
            ("Increase concrete grade", "Medium"),
        ],
    },
    "flexure": {
        "title": "Flexural Reinforcement Deficit",
        "required_label": "Required Ast", "provided_label": "Provided Ast", "unit": "mm\u00b2",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase reinforcement area by at least {deficit:.0f} mm\u00b2", "High"),
            ("Increase bar diameter", "Medium"),
            ("Reduce bar spacing", "Medium"),
            ("Increase footing depth to reduce demand", "Low"),
        ],
    },
    "minimumSteel": {
        "title": "Minimum Reinforcement Deficit",
        "required_label": "Required Ast", "provided_label": "Provided Ast", "unit": "mm\u00b2",
        "deficit_label": "Shortfall",
        "actions": [
            ("Reduce spacing", "High"),
            ("Increase bar diameter", "Medium"),
            ("Increase reinforcement layers", "Medium"),
        ],
    },
    # maximumSteel's failure direction is provided > required
    # (congestion) -- omit deficit_label so the renderer doesn't compute
    # a negative "required - provided" figure, same convention Column
    # uses for its own maximumSteel rule.
    "maximumSteel": {
        "title": "Reinforcement Congestion",
        "required_label": "Maximum Ast", "provided_label": "Provided Ast", "unit": "mm\u00b2",
        "actions": [
            ("Increase footing depth or plan dimensions", "High"),
            ("Reduce bar diameter or increase spacing within detailing limits", "Medium"),
            ("Reconsider reinforcement layout", "Low"),
        ],
    },
    # barSpacing's failure direction is provided > required (spacing too
    # wide), the same "wrong-direction" shape as maximumSteel above --
    # deficit_label is deliberately omitted so _build_single_
    # recommendation_card's "required - provided" doesn't render a
    # negative excess figure. The action text states the actual excess
    # directly instead.
    "barSpacing": {
        "title": "Bar Spacing Exceeds Limit",
        "required_label": "Maximum Spacing", "provided_label": "Provided Spacing", "unit": "mm",
        "actions": [
            ("Reduce bar spacing to within the IS 456 Cl. 26.3.3(b) limit (lesser of 3d or 300 mm)", "High"),
            ("Increase number of bars", "Medium"),
            ("Reduce bar diameter while adding bars to maintain Ast", "Low"),
        ],
    },
    "developmentLength": {
        "title": "Development Length Deficit",
        "required_label": "Required Ld", "provided_label": "Available Ld", "unit": "mm",
        "deficit_label": "Deficit",
        "actions": [
            ("Provide a bend/hook anchorage at the bar end", "High"),
            ("Increase footing projection (overhang) beyond the column face", "Medium"),
            ("Reduce bar diameter (lowers required Ld)", "Low"),
        ],
    },
}


FOOTING_DEFICIT_FALLBACK = {
    "minimumSteel": "Increase reinforcement area",
    "developmentLength": "Increase footing projection or provide bend/hook anchorage",
}
