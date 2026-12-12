"""Column recommendation rules."""

COLUMN_DETAILING_CHECK_KEYS = {
    # Tied column detailing
    "tieSpacing", "minimumBarCount", "tieDiameter", "barArrangementFeasibility",
    # Spiral column detailing
    "spiralPitch", "spiralDiameter", "helixVolumeRatio",
}


COLUMN_RECOMMENDATION_RULES = {
    "loadCapacity": {
        "title": "Load Capacity Deficit",
        "required_label": "Required Pu", "provided_label": "Available Capacity", "unit": "kN",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase column dimensions", "High"),
            ("Increase concrete grade", "High"),
            ("Increase longitudinal reinforcement", "Medium"),
            ("Reduce applied load where feasible", "Low"),
        ],
    },
    "minimumSteel": {
        "title": "Minimum Reinforcement Deficit",
        "required_label": "Required Ast", "provided_label": "Provided Ast", "unit": "mm\u00b2",
        "deficit_label": "Shortfall",
        "actions": [
            ("Increase longitudinal reinforcement area by at least {deficit:.0f} mm\u00b2", "High"),
            ("Increase number of bars", "Medium"),
            ("Increase bar diameter", "Medium"),
        ],
    },
    # maximumSteel's failure direction is provided > required (congestion),
    # opposite of minimumSteel's required > provided -- _build_single_
    # recommendation_card only computes a deficit when required > provided
    # is the rule's actual shortfall direction (deficit_label present AND
    # both values numeric still computes required-provided regardless of
    # sign, so this rule omits deficit_label and reports Excess explicitly
    # instead, matching the "Excess" framing the spec uses for congestion).
    "maximumSteel": {
        "title": "Reinforcement Congestion",
        "required_label": "Maximum Ast", "provided_label": "Provided Ast", "unit": "mm\u00b2",
        "actions": [
            ("Increase column size", "High"),
            ("Reduce reinforcement ratio", "Medium"),
            ("Use larger section dimensions", "Medium"),
        ],
    },
    "steelPercentage": {
        "title": "Reinforcement Percentage Out of Range",
        "required_label": "Limit", "provided_label": "Provided", "unit": "%",
        "actions": [
            ("Review section size and reinforcement together (0.8%-6% range)", "High"),
            ("If below 0.8%: increase longitudinal steel area", "Medium"),
            ("If above 6%: increase column size or reduce bar count", "Medium"),
        ],
    },
}


COLUMN_DEFICIT_FALLBACK = {
    "minimumSteel": "Increase longitudinal reinforcement area",
}
