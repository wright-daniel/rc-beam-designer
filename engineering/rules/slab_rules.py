"""Slab recommendation rules."""

SLAB_RECOMMENDATION_RULES = {
    "depthAdequacy": {
        "title": "Effective Depth Inadequate",
        "required_label": "Required Depth", "provided_label": "Effective Depth", "unit": "mm",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase slab overall depth by at least {deficit:.0f} mm", "High"),
            ("Increase concrete grade fck", "Low"),
        ],
    },
    "cover": {
        "title": "Cover Inadequate",
        "required_label": "Required Cover", "provided_label": "Provided Cover", "unit": "mm",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase nominal cover to meet the durability/fire requirement", "High"),
        ],
    },
    "shear": {
        "title": "Shear Section Inadequate",
        "required_label": "\u03c4c,max allowed", "provided_label": "\u03c4v applied", "unit": "N/mm\u00b2",
        "actions": [
            ("Increase slab overall depth", "High"),
            ("Increase concrete grade fck", "Low"),
        ],
    },
    "minimumSteel": {
        "title": "Minimum Steel Not Satisfied",
        "required_label": "Ast,min", "provided_label": "Ast Provided", "unit": "mm\u00b2",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase main steel area by at least {deficit:.0f} mm\u00b2", "High"),
            ("Reduce bar spacing / use larger bars", "Medium"),
        ],
    },
    "maximumSteel": {
        "title": "Maximum Steel Exceeded",
        "required_label": "Ast,max", "provided_label": "Ast Provided", "unit": "mm\u00b2",
        "actions": [
            ("Increase slab overall depth", "High"),
            ("Use a smaller bar diameter with wider spacing", "Medium"),
        ],
    },
    "deflection": {
        "title": "Deflection Limit Exceeded",
        "required_label": "Allowable L/d", "provided_label": "Actual L/d", "unit": "",
        "actions": [
            ("Increase slab depth (see recommended depth in Detailing Review)", "High"),
            ("Increase main reinforcement to raise the modification factor (one-way slabs)", "Medium"),
            ("Re-check after redesign -- allowable L/d shifts with the new depth", "Low"),
        ],
    },
    # developmentLength / developmentLengthSecondary are deliberately absent
    # here -- per the Slab-only polish pass, those two checks no longer go
    # through this generic per-check table. They're special-cased into one
    # merged card by _build_slab_dev_length_card instead (see
    # build_slab_recommendations), since both layers share the same support
    # geometry and, in practice, the same fix.
    "mainSteelMaxSpacing": {
        "title": "Main Steel Spacing Exceeds Code Maximum",
        "required_label": "Max Allowed", "provided_label": "Spacing Adopted", "unit": "mm",
        "actions": [
            ("Reduce spacing to the code maximum (lesser of 3d or 300 mm)", "High"),
        ],
    },
    "distSteelMaxSpacing": {
        "title": "Secondary/Distribution Spacing Exceeds Code Maximum",
        "required_label": "Max Allowed", "provided_label": "Spacing Adopted", "unit": "mm",
        "actions": [
            ("Reduce spacing to the code maximum", "High"),
        ],
    },
}


SLAB_DEFICIT_FALLBACK = {
    "depthAdequacy": "Increase slab overall depth",
    "minimumSteel": "Increase main steel area",
}
