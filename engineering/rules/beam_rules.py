"""Beam recommendation rules."""

BEAM_RECOMMENDATION_RULES = {
    "minimumSteel": {
        "title": "Minimum Steel Not Satisfied",
        "required_label": "Ast,min", "provided_label": "Ast Provided", "unit": "mm\u00b2",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase tension steel area by at least {deficit:.0f} mm\u00b2", "High"),
            ("Reduce bar spacing / use larger bars", "Medium"),
        ],
    },
    "maximumSteel": {
        "title": "Maximum Steel Exceeded",
        "required_label": "Ast,max", "provided_label": "Ast Provided", "unit": "mm\u00b2",
        "actions": [
            ("Increase section width or depth", "High"),
            ("Consider a doubly reinforced design", "Medium"),
        ],
    },
    "shearSectionAdequacy": {
        "title": "Shear Section Inadequate",
        "required_label": "\u03c4c,max allowed", "provided_label": "\u03c4v applied", "unit": "N/mm\u00b2",
        "actions": [
            ("Increase beam width b", "High"),
            ("Increase overall depth D", "High"),
            ("Increase concrete grade fck", "Low"),
        ],
    },
    "shearReinforcementSpacing": {
        "title": "Stirrup Spacing Inadequate",
        "required_label": "Spacing Required", "provided_label": "Spacing Adopted", "unit": "mm",
        "actions": [
            ("Reduce stirrup spacing", "High"),
            ("Increase stirrup diameter", "Medium"),
            ("Increase number of legs", "Medium"),
        ],
    },
    "shearMaxSpacing": {
        "title": "Stirrup Spacing Exceeds Code Maximum",
        "required_label": "Max Allowed", "provided_label": "Spacing Adopted", "unit": "mm",
        "actions": [
            ("Reduce spacing to the code maximum (lesser of 0.75d or 300 mm)", "High"),
        ],
    },
    "developmentLengthTension": {
        "title": "Development Length Shortfall (Bottom Bars)",
        "required_label": "Required Ld", "provided_label": "Available", "unit": "mm",
        "deficit_label": "Deficit",
        # "Increase support width" is the one action here with a single,
        # directly usable number behind it -- the deficit itself is the
        # minimum extra width needed, so spelling it out ("by at least
        # 441 mm") turns a generic suggestion into a concrete instruction.
        # The other three actions (hooks, anchorage extension, concrete
        # grade) don't reduce to one number this cleanly, so they stay
        # plain text rather than being forced into the same template.
        "actions": [
            ("Increase support width by at least {deficit:.0f} mm", "High"),
            ("Provide hooks/bends at bar ends", "Medium"),
            ("Extend anchorage length", "Medium"),
            ("Increase concrete grade (reduces required Ld)", "Low"),
        ],
    },
    "developmentLengthCompression": {
        "title": "Development Length Shortfall (Top Bars)",
        "required_label": "Required Ld", "provided_label": "Available", "unit": "mm",
        "deficit_label": "Deficit",
        "actions": [
            ("Increase support width by at least {deficit:.0f} mm", "High"),
            ("Extend anchorage length", "Medium"),
            ("Increase concrete grade (reduces required Ld)", "Low"),
        ],
    },
    "providedTensionSteel": {
        "title": "Tension Reinforcement Detailing Required",
        "required_label": "Ast Required", "provided_label": "Ast Provided", "unit": "mm\u00b2",
        "actions": [
            ("Increase beam width to fit bars in a single layer", "High"),
            ("Use a smaller bar diameter with more bars", "Medium"),
            ("Accept multi-layer detailing and re-verify effective depth", "Low"),
        ],
    },
    "providedCompressionSteel": {
        "title": "Compression Reinforcement Detailing Required",
        "required_label": "Asc Required", "provided_label": "Asc Provided", "unit": "mm\u00b2",
        "actions": [
            ("Increase beam width to fit bars in a single layer", "High"),
            ("Use a smaller bar diameter with more bars", "Medium"),
            ("Accept multi-layer detailing and re-verify effective depth", "Low"),
        ],
    },
    "effectiveDepthTension": {
        "title": "Effective Depth Review (Tension Steel)",
        "required_label": "Assumed Depth", "provided_label": "Provided Depth", "unit": "mm",
        # Unlike the other deficit_label rules, this one isn't a pass/fail
        # shortfall -- provided can be less OR more than assumed, and
        # neither direction is "wrong" on its own (see the note text
        # beam_design.py attaches). The card still benefits from showing
        # the signed difference plainly rather than making the engineer
        # do the subtraction themselves.
        "deficit_label": "Difference (Assumed - Provided)",
        "actions": [
            ("Re-run the design using the actual multi-layer centroid depth", "High"),
            ("Reduce the number of layers if possible", "Medium"),
        ],
    },
    "effectiveDepthCompression": {
        "title": "Effective Depth Review (Compression Steel)",
        "required_label": "Assumed Depth", "provided_label": "Provided Depth", "unit": "mm",
        "deficit_label": "Difference (Assumed - Provided)",
        "actions": [
            ("Re-run the design using the actual multi-layer centroid depth", "High"),
            ("Reduce the number of layers if possible", "Medium"),
        ],
    },
    "deflection": {
        "title": "Deflection Limit Exceeded",
        "required_label": "Allowable L/d", "provided_label": "Actual L/d", "unit": "",
        "actions": [
            ("Increase beam overall depth (see recommended depth in Detailing Review)", "High"),
            ("Increase tension steel area to raise the modification factor", "Medium"),
            ("Re-check after redesign -- Mt/Mc shift with the new depth", "Low"),
        ],
    },
    "torsionStirrups": {
        "title": "Stirrups Too Far Apart for Twisting",
        "required_label": "Max Allowed", "provided_label": "Spacing Adopted", "unit": "mm",
        "actions": [
            ("Increase stirrup diameter", "High"),
            ("Increase beam width b", "High"),
        ],
    },
    "torsionOppositeSteel": {
        "title": "Opposite Face Too Weak for Twisting",
        "required_label": "Me2", "provided_label": "Mu,R", "unit": "kN\u00b7m",
        "actions": [("Increase beam width or depth", "High")],
    },
    "crackWidth": {
        "title": "Cracks May Be Too Wide",
        "required_label": "Limit", "provided_label": "Calculated", "unit": "mm",
        "actions": [
            ("Use more, smaller bars", "High"),
            ("Provide a little more tension steel", "High"),
            ("Increase beam depth D", "Medium"),
        ],
    },
    "nominalCover": {
        "title": "Cover Too Small for the Exposure",
        "required_label": "Cover Required", "provided_label": "Cover Given", "unit": "mm",
        "actions": [("Increase the nominal cover", "High")],
    },
    "concreteGrade": {
        "title": "Concrete Grade Too Low",
        "required_label": "Minimum fck", "provided_label": "fck Given", "unit": "N/mm\u00b2",
        "actions": [("Use a higher concrete grade", "High")],
    },
    "barSpacingMax": {
        "title": "Tension Bars Too Far Apart",
        "required_label": "Largest Gap Allowed", "provided_label": "Gap", "unit": "mm",
        "actions": [("Use more, smaller bars across the width", "High")],
    },
    "lateralStability": {
        "title": "Beam Needs Sideways Restraint",
        "required_label": "Longest Free Length", "provided_label": "Free Length", "unit": "mm",
        "actions": [
            ("Hold the beam sideways at closer points, for example by casting the slab with it", "High"),
            ("Increase beam width b", "Medium"),
        ],
    },
    "compressionLinks": {
        "title": "Links Too Far Apart to Hold Compression Bars",
        "required_label": "Max Allowed", "provided_label": "Spacing Adopted", "unit": "mm",
        "actions": [("Reduce stirrup spacing", "High")],
    },
}


BEAM_DEFICIT_FALLBACK = {
    "developmentLengthTension": "Increase support width",
    "developmentLengthCompression": "Increase support width",
    "minimumSteel": "Increase tension steel area",
}
