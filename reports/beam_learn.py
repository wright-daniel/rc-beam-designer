"""
reports/beam_learn.py

Plain-language teaching text for the calculation steps: what each part of
the design is for ("intro") and why each step is done ("why"). Learn mode
shows it; the PDF report leaves it out. Wording only, no engineering.
"""

from __future__ import annotations

from typing import Any

SECTION_INTRO = {
    "Loads and design forces": "First find out how hard the beam is being bent and sheared. Everything after this is about "
                               "giving the beam enough strength for these two numbers.",
    "Twisting (torsion)": "A load to one side of a beam, such as a balcony, twists it. The code turns the twist into extra "
                          "shear and extra bending, so the usual steps can be used.",
    "Crack width": "Reinforced concrete always cracks a little when it bends. The cracks must stay thin, so water cannot "
                   "reach the steel and rust it.",
    "T-beam flange": "A slab cast with the beam helps it carry compression, so the beam behaves like a letter T. The code "
                     "limits how much of the slab may be counted.",
    "L-beam flange": "A slab on one side of the beam helps it carry compression. The code limits how much of the slab may "
                     "be counted.",
    "Section and materials": "Find the largest moment this size of beam can carry with steel in the tension face only. That "
                             "decides which kind of design is needed.",
    "Flexural reinforcement": "Concrete is weak when stretched, so steel bars carry the tension. Here you find how much steel "
                              "the moment needs, and check it against the code's smallest and largest amounts.",
    "Reinforcement provided and capacity": "Real bars come in fixed sizes, so you round up to actual bars. Then check the beam "
                                           "again with those bars, because their size and position change its strength.",
    "Shear": "Near the supports a beam tends to crack diagonally. Concrete resists part of this and stirrups carry the rest.",
    "Deflection (span/depth)": "A beam can be strong enough and still sag too much. The code controls this by limiting the span "
                               "compared with the depth.",
    "Flange": "Here the slab is on the stretched side of the beam, so it cannot help carry compression.",
    "Development length": "A bar only works if the concrete grips enough of its length. Too short, "
                          "and it pulls out before reaching its strength.",
    "Detailing and durability limits": "These rules keep cracks fine, protect the steel from rust and keep the beam stable. "
                                       "Strength alone does not cover them.",
    "Ductile detailing (IS 13920:2016)": "In an earthquake a beam must bend a long way without breaking. Extra steel rules and "
                                         "closely spaced hoops near the ends make that possible.",
    "Support section (hogging moment)": "Over a support a continuous beam bends the other way: the top is stretched. So the "
                                        "main bars there go at the top.",
}

# Matched on the start of the step's label.
STEP_WHY = {
    "Self-weight of beam": "The beam has to carry itself. Reinforced concrete weighs about 25 kN per cubic metre.",
    "Dead load": "Dead load is everything permanent: the beam, slab, finishes and walls.",
    "Live load": "Live load comes and goes: people, furniture and stored goods.",
    "Factored load": "Loads may turn out higher than expected, so they are multiplied by 1.5 for safety.",
    "Mid-span moment": "A simply supported beam with an even load bends most at the middle.",
    "Span moment": "Continuous beams share load with their neighbours, so the code gives ready-made coefficients.",
    "Support moment": "Over the support the beam bends the other way, stretching the top face.",
    "Shear at support": "Shear is largest at the support, where the load passes into the column or wall.",
    "Point load": "A load at one spot, such as another beam or a column resting on this one, with the same 1.5 for safety.",
    "Reaction at left support": "The supports share the load. The nearer a load is to a support, the more that support takes.",
    "Reaction at right support": "Whatever the left support does not carry, the right one must.",
    "Largest span moment": "With point loads the worst bending is where the shear changes sign, often under a load.",
    "Moment under everyday loads": "Cracks are checked for the loads the beam really sees, without the safety factor.",
    "Modular ratio for cracking": "Steel is much stiffer than concrete. This turns steel into the same amount of concrete.",
    "Neutral axis, cracked section": "Below this depth the concrete has cracked and only the steel pulls.",
    "Steel stress under everyday loads": "The harder the steel is stretched, the wider the cracks open.",
    "Average strain at the face": "How much the face stretches on average. Concrete between the cracks helps a little.",
    "Distance to the nearest bar": "Cracks are widest far from a bar, so close bars keep them thin.",
    "Crack width": "The expected width of a crack at the face, compared with what the code allows for the surroundings.",
    "Twisting moment at support": "The twist adds up along the beam and is largest where the support holds it.",
    "Equivalent shear": "Twisting puts shear on the sides of the beam. This counts it as extra shear force.",
    "Equivalent shear stress": "Shear and twisting together, spread over the web.",
    "Moment from twisting": "Twisting also stretches the bars along the beam. This counts it as extra bending.",
    "Equivalent moment, main steel": "Bending and twisting both pull on the main bars, so they are added.",
    "Equivalent moment, opposite face": "Twisting stretches every face. If it outweighs the bending, the other face needs steel too.",
    "Equivalent moment with twisting": "The support moment plus the extra bending from twisting.",
    "Opposite-face bars for twisting": "Whole bars for the face that bending alone would leave compressed.",
    "Core between corner bars": "Closed stirrups and corner bars work like a cage. This is the size of the cage.",
    "Spacing for shear and twisting": "Each stirrup has to resist the twist and the shear at the same time.",
    "Maximum spacing with twisting": "Twisting cracks spiral round the beam, so stirrups must be close enough to cross every one.",
    "Effective flange width by code": "Slab far from the beam does little work, so only a limited width counts.",
    "Flange width available": "You cannot count more slab than there is before the next beam's share begins.",
    "Effective flange width used": "The smaller of the code width and the width available.",
    "Effective depth": "Measured from the compressed face to the centre of the tension bars. This is the lever the steel works "
                       "with: more depth means more strength.",
    "Limiting neutral axis depth": "The neutral axis is where compression changes to tension. Keeping it high up makes the steel "
                                   "yield before the concrete crushes, so the beam gives warning before it fails.",
    "Limiting moment of resistance": "The largest moment the section can carry while still failing gradually, with no "
                                     "compression steel.",
    "Section type": "If the moment is above the limit, steel is needed in the compression face too.",
    "Neutral axis depth for Mu": "How deep the compression zone has to be to balance the moment.",
    "Tension steel required": "The steel area whose pull, times its lever arm, equals the design moment.",
    "Balanced tension steel": "The steel that works with the concrete alone, up to the limiting moment.",
    "Moment for compression steel": "The part of the moment left over, which extra steel in both faces has to carry.",
    "Stress in compression steel": "Compression bars sit close to the neutral axis, so they may not reach full stress.",
    "Stress in concrete at steel level": "The bars take the place of some concrete, so that concrete's share is subtracted.",
    "Compression steel required": "Enough steel in the compressed face to carry the left-over moment.",
    "Additional tension steel": "Matches the push of the compression steel, so the forces balance.",
    "Total tension steel required": "Both parts of the tension steel added together.",
    "Minimum tension steel": "With too little steel, the beam would snap as soon as the concrete cracks.",
    "Maximum tension steel": "With too much steel, concrete cannot flow around the bars properly.",
    "Tension bars provided": "Whole bars that give at least the area needed and fit in the width.",
    "Compression bars provided": "Whole bars for the compressed face.",
    "Actual effective depth": "Uses the bars really chosen, which may be larger than first assumed or in two layers.",
    "Neutral axis depth (provided steel)": "Checks that the real bars still give a gradual failure.",
    "Moment of resistance": "The final strength with the real bars. It must be at least the design moment.",
    "Nominal shear stress": "The shear force spread over the web of the beam.",
    "Maximum shear stress": "Above this the concrete crushes diagonally, and no amount of stirrups helps. The beam has to be bigger.",
    "Tension steel ratio": "More tension steel keeps cracks narrow, which helps the concrete carry shear.",
    "Design shear strength of concrete": "How much shear stress the concrete can carry by itself.",
    "Stirrup steel design strength": "The code caps stirrup steel at 415 so that shear cracks stay narrow.",
    "Stirrup area": "Each stirrup crosses a crack with this many legs.",
    "Shear carried by stirrups": "Whatever the concrete is not allowed to carry.",
    "Spacing for strength": "Closer stirrups means more of them cross each crack.",
    "Spacing for minimum shear steel": "Some stirrups are always needed, to stop a sudden shear failure.",
    "Maximum spacing": "Wider than this, a diagonal crack could pass between two stirrups.",
    "Spacing to hold compression bars": "Bars in compression can buckle outwards. Close stirrups hold them in.",
    "Spacing needed at the support section": "The support section can need closer stirrups than the middle.",
    "Stirrups provided": "The smallest of the limits, rounded down to a spacing that is easy to mark on site.",
    "Basic span/depth ratio": "The starting limit depends on the supports: a cantilever sags far more than a beam held at both ends.",
    "Long span factor": "Sag grows quickly with span, so the limit is tightened above 10 m.",
    "Steel stress at service": "Lower stress in the steel means less stretching, and less sag.",
    "Flanged beam factor": "A narrow web cracks and sags more than a full-width rectangle.",
    "Tension modification factor": "Corrects the basic ratio for how much tension steel there is and how hard it works.",
    "Compression modification factor": "Compression steel reduces long-term sag, so the limit is relaxed a little.",
    "Allowable L/d": "The basic ratio with all the corrections applied.",
    "Actual L/d": "The beam's own span divided by its effective depth. It must not be more than the allowable value.",
    "Design bond stress": "How strongly concrete grips the bar. Ribbed bars grip 60% better than plain ones.",
    "Development length": "The length of bar needed for that grip to build up the bar's full strength.",
    "Embedment into support": "Bottom bars have to reach well into the support.",
    "Anchorage beyond support centre": "The length past the centre of the support, counting the bend.",
    "Limit on Ld at simple support": "Near the support, tension in the bar builds up quickly. Smaller bars grip better for their strength.",
    "Limit on Ld at the point of zero moment": "The same check where the bending changes direction in a continuous beam.",
    "Anchorage available": "The length of bar inside the support, counting the bend.",
    "Cover for the exposure": "Cover keeps water and salt away from the steel. Harsher surroundings need more.",
    "Concrete grade": "Stronger concrete is also denser, so it protects the steel better.",
    "Clear gap between tension bars": "Bars close together make many fine cracks instead of a few wide ones.",
    "Side-face steel": "Tall beams can crack in the middle of their sides, away from the main bars.",
    "Longest length without sideways support": "A long, narrow beam can tip or buckle sideways unless something holds it.",
    "Width and proportions": "Very narrow or very deep beams do not bend well in an earthquake.",
    "Minimum steel ratio, each face": "Earthquakes shake both ways, so both faces need steel.",
    "Minimum steel area, each face": "The ratio above, turned into an area.",
    "Bars provided": "At least two good-sized bars have to run along each face.",
    "End-zone hoop spacing": "The ends bend the most in an earthquake. Close hoops stop the bars buckling and the concrete bursting.",
    "End-zone length": "The length at each end where that heavy bending happens.",
    "Hoop spacing elsewhere": "Away from the ends the demand is lower, so hoops can be wider apart.",
    "Hoops provided": "The final arrangement along the beam.",
    "Joint-face steel": "The bending can reverse at the column, so the bottom needs a good share of the top steel.",
    "Gravity shear": "The shear from ordinary loads during the earthquake.",
    "Sway shear": "The extra shear when both ends of the beam bend to their full strength.",
    "Capacity-design shear": "Making the beam stronger in shear than in bending means it bends, which gives warning, and does not snap.",
    "Design moment at support": "The moment that stretches the top of the beam here.",
    "Section": "At the support the slab is stretched, so only the web counts.",
    "Section acts as a rectangle": "Only the web carries compression, so the slab is ignored.",
    "Top steel required": "Steel area needed in the top face.",
    "Top bars provided at support": "Whole bars that give at least that area.",
    "Bottom bars at support": "The bottom is compressed here, and these bars help carry it.",
}


STEP_WHY.update({
    "Building period": "The time the building takes to sway once. Stiff, low buildings sway fast and feel more force.",
    "Earthquake coefficient": "The share of the building's weight that pushes it sideways. It grows with the zone and soft soil.",
    "Weight carried by this frame": "Heavier buildings are pushed harder, because the force comes from their own weight.",
    "Base shear": "The total sideways push on this frame at the ground.",
    "Earthquake moment at beam ends": "As the frame sways, the columns bend and the beams joined to them bend too.",
    "With earthquake": "Earthquake and gravity act together. The code gives several mixes, because the worst one is not obvious.",
    "Design sagging moment": "The bottom bars must cope with the worst mix.",
    "Design hogging moment": "The top bars at the supports must cope with the worst mix.",
    "Design shear with earthquake": "Swaying pushes one end of the beam up and the other down, which adds shear.",
})


def _why(label: str) -> str | None:
    best = max((k for k in STEP_WHY if label.startswith(k)), key=len, default=None)
    return STEP_WHY[best] if best else None


def explain(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds "intro" to each section and "why" to each step, in place."""
    for sec in sections:
        sec["intro"] = next((t for k, t in SECTION_INTRO.items() if sec["title"].startswith(k)), None)
        for st in sec["steps"]:
            st["why"] = _why(st["label"])
    return sections
