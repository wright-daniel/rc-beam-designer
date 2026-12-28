# How the results compare with published examples and with OpenSees

Written by `tools/proof.py`; checked by `tests/test_proof.py` every time the code changes.

## Printed examples

| What | Source | Printed | This app | Difference |
|---|---|---|---|---|
| Beams: Steel for 170 kN·m, 300 × 600 mm beam | SP 16:1980, example 1.  | 1002 mm² | 1002 mm² | +0.0% |
| Beams: Bottom steel for 320 kN·m, with steel in the top too | SP 16:1980, example 3. Theirs is read off a chart. | 1857 mm² | 1863 mm² | +0.3% |
| Beams: Top steel for the same beam | SP 16:1980, example 3. Theirs is read off a chart. | 674 mm² | 677 mm² | +0.4% |
| Beams: Shear that the concrete takes, 0.8% steel | SP 16:1980, example 10.  | 92.8 kN | 93.15 kN | +0.4% |
| Beams: Bending with a twist of 45 kN·m added | SP 16:1980, example 11.  | 194.4 kN·m | 194.4 kN·m | +0.0% |
| Beams: Shear with the same twist added | SP 16:1980, example 11.  | 335 kN | 335 kN | +0.0% |
| Slabs: Steel for 9.6 kN·m per metre, 100 mm slab, Fe415 | SP 16:1980, example 2. Theirs is read off a chart. | 380 mm² | 383.4 mm² | +0.9% |
| Slabs: The same with Fe250 | SP 16:1980, example 2. Theirs is read off a chart. | 624 mm² | 636.4 mm² | +2.0% |
| Slabs: Longest span for its depth, 0.6% steel | SP 16:1980, example 4. Theirs is read off a chart; ours is by the formula in SP 24:1983. | 22.2 times the depth | 23.22 times the depth | +4.6% |
| Columns: Steel for 2,500 kN and 200 kN·m, 450 mm square, bars on two sides | SP 16:1980, example 6. Theirs is read off a chart. | 4556 mm² | 4484 mm² | -1.6% |
| Columns: The same with bars on four sides | SP 16:1980, example 6. Theirs is read off a chart. | 5063 mm² | 5015 mm² | -0.9% |
| Columns: Steel for 1,600 kN and 125 kN·m, round, 500 mm | SP 16:1980, example 7. Theirs is read off a chart. | 3416 mm² | 3459 mm² | +1.3% |
| Columns: Bending strength along the long side, 600 × 400 mm under 1,600 kN | SP 16:1980, example 8. Theirs is read off a chart. | 205.2 kN·m | 206.1 kN·m | +0.4% |
| Columns: Bending strength along the short side | SP 16:1980, example 8. Theirs is read off a chart. | 122.4 kN·m | 126.1 kN·m | +3.0% |
| Columns: Load alone that the same column carries | SP 16:1980, example 8. Theirs is read off a chart. | 2496 kN | 2550 kN | +2.2% |
| Columns: Load at which the steel starts to yield, slender 400 × 300 mm column | SP 16:1980, example 9. Theirs is for bars at 0.15 of the depth. | 779 kN | 770.3 kN | -1.1% |
| Columns: Bending strength of that column under 1,500 kN | SP 16:1980, example 9. Theirs is read off a chart. | 149.8 kN·m | 150.5 kN·m | +0.5% |
| Footings: Bending in a 2.6 m square footing under 1,500 kN | IIT Kharagpur, lesson 29.  | 523.8 kN·m | 523.6 kN·m | -0.0% |
| Footings: Load that tries to punch through it | IIT Kharagpur, lesson 29.  | 1959.3 kN | 1951 kN | -0.4% |
| Footings: Bending in a 5 × 3 m footing under 3,000 kN | IIT Kharagpur, lesson 29.  | 2278 kN·m | 2278 kN·m | +0.0% |
| Joints in an earthquake: Push on a joint inside the building | IIT Gandhinagar, IITGN-WB-EQ5, example 4.  | 1839 kN | 1840 kN | +0.1% |
| Joints in an earthquake: Push that a 550 mm square column holds there | IIT Gandhinagar, IITGN-WB-EQ5, example 4.  | 2268 kN | 2269 kN | +0.0% |

## Whole buildings beside OpenSees

OpenSees solves each building by itself as one frame in space (`tools/compare_opensees.py`). It gets the app's loads, sizes and cracked stiffness, so this tests the
analysis and not the loads. Each range is the least and the most difference over all places with more than a quarter of the largest value. Wind and P-delta are off in both.

Limits set for this: sways 2%, push on the building 0.5%, movement 1.5%, earthquake forces 6%, the largest bending under weight 6%, and the bars of
every beam must hold the bending that OpenSees finds under 1.5 times the weight (within 1%), with floors that are held and floors that may lean.

| Building | Inside the limits | Strength used by the bending OpenSees finds | Slowest sway, app and OpenSees | Movement of a floor | Beams, earthquake | Columns, earthquake | Beams, weight only | Weight, columns that shorten floor by floor | What the beams are designed for, beside that and a leaning building |
|---|---|---|---|---|---|---|---|---|---|
| Regular, 4 floors, zone IV | yes | 49% | 0.900 s, 0.900 s | +0.1% | -0.1% to +0.2% | -0.5% to +0.2% | -5.9% to +4.4% | -4.2% to +3.8% | -4.2% to +46.1% |
| Uneven spans, 5 floors, zone V | yes | 41% | 0.801 s, 0.801 s | +0.6% | -1.3% to +1.1% | -1.4% to +1.7% | -5.3% to +15.4% | -10.3% to +7.1% | -6.0% to +57.1% |
| L shape, 3 floors, zone III | yes | 80% | 0.854 s, 0.854 s | -0.1% | -0.5% to +0.6% | -0.7% to +3.0% | -17.3% to +9.4% | -6.3% to +5.8% | -8.1% to +24.7% |
| Columns 230 x 450 and 600 x 300, tall ground floor, zone IV | yes | 54% | 1.110 s, 1.108 s | -0.7% | -2.2% to +0.9% | -0.9% to +5.5% | -8.9% to +13.7% | -6.1% to +13.1% | -13.9% to +80.3% |
| Hard soil, 8 floors, zone III | yes | 59% | 1.602 s, 1.602 s | -0.8% | -1.9% to +1.0% | -1.4% to +1.4% | -4.6% to +8.6% | -9.8% to +11.1% | -10.9% to +43.8% |
| Upper floors set back, 5 floors, zone IV | yes | 43% | 0.911 s, 0.910 s | +0.4% | -0.1% to +1.3% | -0.6% to +1.3% | -2.7% to +7.1% | -6.5% to +6.9% | -4.5% to +61.8% |
| U shape, 3 floors, zone V | yes | 48% | 0.608 s, 0.608 s | +0.1% | -0.4% to +0.4% | -1.1% to +2.5% | -22.9% to +9.5% | -14.8% to +5.1% | -16.3% to +35.2% |
| Offices with long spans, 4 floors, zone III | yes | 87% | 0.877 s, 0.877 s | +0.1% | -0.6% to +0.3% | -1.3% to +0.5% | -2.5% to +6.2% | -4.6% to +3.8% | -3.1% to +27.3% |
| House, 2 floors, zone III | yes | 92% | 0.568 s, 0.568 s | +0.1% | -0.1% to +0.1% | -0.1% to +1.8% | -5.4% to +17.6% | -3.4% to +8.5% | -2.9% to +32.0% |
| Light walls, 10 floors, zone III | yes | 43% | 1.741 s, 1.741 s | +0.4% | -2.1% to +0.2% | -0.8% to +2.2% | -4.3% to +4.1% | -8.8% to +3.5% | -4.9% to +23.0% |
| Every storey its own height, soft soil, zone IV | yes | 49% | 0.879 s, 0.879 s | +0.1% | -0.2% to +0.6% | -0.2% to +0.6% | -4.2% to +9.9% | -8.1% to +9.5% | -3.8% to +73.4% |
| L shape in the mildest zone, 3 floors, zone II | yes | 100% | 0.927 s, 0.927 s | +0.2% | -0.4% to +0.8% | -1.1% to +3.0% | -17.8% to +9.4% | -5.7% to +4.9% | -7.7% to +19.5% |

## Beside four real soil reports

The layers of the report go into the app, which works out the safe values by itself. A report rests on more than its table, so equal numbers are not expected.
The app stays under what all of them work out. But two then advise a lower, rounder value, and the app is over that (13% and 31%): a value from a report comes first.

| Site | What | Report | This app | Difference |
|---|---|---|---|---|
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Footing 2 m square, 1.5 m down. The report does not say whether its value is net. | 80 kN/m² | 62 kN/m² | -22.5% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Footing 2 m square, 2 m down. The report does not say whether its value is net. | 90 kN/m² | 62 kN/m² | -31.1% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Footing 2 m square, 2.5 m down. The report does not say whether its value is net. | 100 kN/m² | 76 kN/m² | -24.0% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Bored pile 450 mm wide and 15 m long, borehole 1. The app takes the weakest test of every layer. | 300 kN | 212 kN | -29.3% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Bored pile 450 mm wide and 15 m long, borehole 2. The app takes the weakest test of every layer. | 380 kN | 270 kN | -28.9% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Bored pile 450 mm wide and 15 m long, borehole 3. The app takes the weakest test of every layer. | 405 kN | 280 kN | -30.9% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Bored pile 450 mm wide and 15 m long, borehole 4. The app takes the weakest test of every layer. | 335 kN | 287 kN | -14.3% |
| Clay and plastic silt, five boreholes, water at 1 to 1.6 m | Bored pile 450 mm wide and 15 m long, borehole 5. The app takes the weakest test of every layer. | 335 kN | 177 kN | -47.2% |
| Stiff clay on silty sand, water at 8 m | Footing 2 m square, 1.5 m down. Its sum has a safety factor of 2.5; this app takes 3. From this and the sinking, the report then advises 98 and 108. | 123 kN/m² | 111 kN/m² | -9.8% |
| Stiff clay on silty sand, water at 8 m | Footing 2 m square, 2 m down. Its sum has a safety factor of 2.5; this app takes 3. From this and the sinking, the report then advises 98 and 108. | 125 kN/m² | 111 kN/m² | -11.2% |
| Medium stiff clay on dense sand, water at 4 m | Footing 1.5 by 18 m, 1.5 m down. Its sum has a safety factor of 2.5 and counts the depth; this app takes 3 and does not. | 128 kN/m² | 87 kN/m² | -32.0% |
| Very stiff clay, no water found | Footing 1 m square, 1.7 m down. Its sum has a safety factor of 2.5; this app takes 3. The report then advises 220. | 374 kN/m² | 288 kN/m² | -23.0% |

## What this shows and what it does not

- The earthquake forces agree closely. The small differences come from corner columns: the app lets a column shorten apart in its two frames.
- For the weight the app takes one floor at a time with the columns held at their far ends (IS 456 Cl. 22.4.2). The largest shortfalls are at single beams
  with small moments, such as the roof of a wing one room wide: there the column below turns the other way at its foot and holds the beam more than the code's simple frame says. It does not
  decide the steel: at all 1,906 places the bars hold what OpenSees finds, with 100% of the strength used at most. In the mildest
  zone one place is 0.4% over, which is less than the rounding of a bar.
- The twist of the tallest building takes 1.8% longer in the app, most likely for the same reason as at the corner columns.
- Columns that shorten under the weight are counted floor by floor: OpenSees built the same buildings one floor after the other, each made level. The app designs every beam for the
  worse of with and without it, so most are designed for more than OpenSees finds.
- **To confirm by a structural engineer:** an uneven building also leans a little under its own weight. The app leaves that out (last column). That walls and finishes come when the
  frame stands, and that concrete which keeps giving way changes columns and beams alike, are assumptions too.
- The longest span for its depth is 4.6% more generous than the chart in SP 16. The app uses the formula printed in SP 24:1983 for the curve in IS 456 Fig. 4.
- STAAD.Pro and ETABS were not used. They need a licence.
- This is a check of the method. It does not replace the review of a design by an engineer.
