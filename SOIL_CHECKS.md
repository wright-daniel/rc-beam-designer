# Soil, settlement and foundation calculations: what is worked out, and from what

Checked on 25 December 2026 against the printed standards at law.resource.org, and on 28 December 2026 against IS 6403:1981 with amendments 1 and 2, IS 1904:2021 and IS 1892:2021. "To confirm" is work for a soil engineer.

| Calculation | File | Source and edition | Status |
|---|---|---|---|
| Safe soil pressure from the layers | `bearing.py` | IS 6403:1981 Cl. 5.1 to 5.3, Tables 1 to 3, Fig. 1; IS 1904:2021 for sinking | Formulas and tables read from the printed page, tested by hand sums |
| Strength of silt that sticks | `bearing.py` | IS 6403:1981 Table 1 with cohesion and friction together, when a layer has both | Compared with two real soil reports: the app gives 10 to 31% less |
| Safety factor 3 on that strength | `bearing.py` | IS 6403 asks for "a suitable factor" and gives no number | To confirm; 2.5 to 3 is usual |
| Local failure mixed in from 36 down to 28 degrees | `bearing.py` | IS 6403 Table 3 mixes by density; the angles are the borders in its Fig. 1 | To confirm |
| Friction angle for N 4 to 10 | `bearing.py` | Fig. 1 starts at N = 10; the line is carried on to 28 degrees at N = 4 | To confirm |
| Weaker layer below | `bearing.py` | Load spread 2 down to 1 out, then the lower layer as a larger footing. Compared with the chart of IS 6403 for two clays (Fig. 3) | Gives 15 to 50% less than the chart for strips on softer clay below |
| Assumed soil strength without any data | `building.py` | Table of an older edition of IS 1904. The 1986 and 2021 editions have no such table and ask for a calculation | Always shown as assumed |
| Corrected N | `ground_view.py` | IS 2131:1981 | Checked |
| Sinking, sand | `settle.py` | IS 8009 (Part 1):1976 Fig. 9; Bowles; Burland and Burbidge | Fig. 9 checked, the other two to confirm |
| Sinking, clay | `settle.py` | IS 8009 (Part 1):1976 Cl. 9.2.2.3; at once with E = 300 cu | The second part to confirm |
| Clay without a consolidation test | `settle.py` | mv = 1 / (0.45 N) m²/MN (Stroud 1974), only to warn where a foundation could sink past the limit | To confirm. It never makes a foundation pass |
| Piles that stand on rock | `settle.py` | Only the pile itself is squeezed | To confirm. The hole must be cleaned out; what sinking clay hangs on the piles is not counted |
| Limits of sinking | `settle.py` | IS 1904:2021 Table 1, concrete structures: separate footings 50 mm on sand and hard clay, 75 mm on plastic clay; rafts 75 and 125 mm | Checked. For many-storey frames with infill walls the table allows 60 mm and 1 in 500; the app keeps the stricter 50 mm and 1 in 667 |
| Load for sinking | `settle.py` | The steady dead and live load. IS 1904:2021 Cl. 15.3.3 can be read as asking for wind or earthquake too on sand | To confirm |
| How many boreholes and how deep | `ground_view.py` | IS 1892:2021 Table 2 and Cl. 5.6.3.2, the lower end of each range | Checked |
| Sides of the pit, machines beside it, footings next door | `ground_advice.py` | IS 3764:1992 Cl. 5.1.1, 8.2, 9.1 and 4.1.3 | Checked. The boards and struts are not designed |
| Clay swelling up into the pit | `ground_advice.py` | 5.14 cu over the weight of the soil and 10 kN/m2 beside the pit; 1.5 is wanted | To confirm: common practice, not from a printed Indian Standard |
| Water under a clay layer bursting the bottom | `ground_advice.py` | Weight of the clay left over the push of the water; 1.2 is wanted | To confirm. Water is taken to push as high as it was found |
| How to keep the pit dry | `ground_advice.py` | IS 9759:1981 | Only which way suits the soil, no sizes |
| Pile strength | `borehole.py` | IS 2911 (Part 1/Sec 2):2010 Annex B | Checked |
| Pile group sinking | `settle.py` | IS 8009 (Part 2):1980 Fig. 1 | Checked |
| Footing pressure, bending, shear, punching | `footing_*.py`, `raft.py` | IS 456:2000 Cl. 34 and 31.6 | Hand sums in the tests |
| Soil springs in an earthquake | `soft_soil.py` | 120 times the safe pressure, half and twice | To confirm |

## How the safe pressure is compared

- The designs compare the whole pressure, with the footing and the earth on it, with the safe value. Soil reports often give a net value, which leaves the earth out. Using a net value here is on the careful side.
- A value from a soil report is never replaced. The estimate is shown beside it.

## What is not worked out

- Rock, filled ground, sand with N under 4, and layers without a strength.
- Slanted loads and the pressure moving to one edge, in the strength of the soil. The footing design keeps the highest edge pressure under the safe value instead.
- The help from earth beside the footing (depth factors), which needs well compacted filling.
- Swelling clay, sand that turns liquid (only a warning), and slopes.
- The soil between two boreholes: the worst borehole counts for every footing.

- Footings and pits of the neighbours. IS 1904:2021 Cl. 14 wants a clear gap as wide as the wider footing, or a study of the effect.
- Footings at different levels beside each other (Cl. 8.1).

## Compared with real soil reports

The safe strength from the layers was set beside what the engineers worked out in five reports. Net values in kN/m², with the water where the report has it or at the ground:

| Ground | Report, by strength | App, by strength | Advised in the report |
|---|---|---|---|
| Two reports on silt and clay | | 10 to 31% less | |
| Dense sand, footing 2 m, two boreholes | 565 and 703 | 274 to 580 and 215 to 461, by where the water is | 150 |
| Medium stiff clay, strip 1.5 m | 128 (factor 2.5) | 87 (factor 3, no gain for depth) | piles or a strip |
| Very stiff clay, footing 1 to 2 m | 374 (factor 2.5) | 288 (factor 3) | 220 |

So the app stays under the worked strength of the reports, but an engineer can still advise less than both, for reasons that the layers do not show.

## From the report to the foundation

Six reports were taken all the way: the layers read from the file, a building of the same number of floors on columns 4 m apart, every kind of foundation designed, and the first choice of the app set beside the engineer's.

| Ground | The engineer chose | App's first choice |
|---|---|---|
| Hard clay, 1 floor | Separate footings | The same |
| Weathered rock at 5 m, 7 floors | Separate footings | The same |
| Sand over clay, 4 floors | Separate footings at 2 m | The same |
| Hard silty clay, 6 floors | Combined footings or a raft | Separate footings; both others pass and cost more |
| 3 to 4 m of medium clay on dense sand, 5 floors | Piles of 15 m, because a strip of footings is not enough | A raft; separate footings overlap. Piles pass and cost more |
| Sand with soft clay from 13 to 21 m, rock at 29 m, 6 floors | Piles down to rock | The same, after the changes below |

The last one was wrong before. The page left out the end of the table, which stood on the next page without titles, so the app never saw the rock. The soft clay was named as not counted, but the raft was still put first. Both are put right, and each has a test.

The strength of the clay was taken as 6 times N where the report gave none, and layers that the page could not name were typed as rock from the words of the report. The buildings are not those of the reports, so this compares the choice and not the sizes.

## Tests that are still wanted

A plate load test, and the same building in an established program.

# The building as a whole

| Check | File | Source and edition | Status |
|---|---|---|---|
| Soft and weak floor, weight, steps, inner corners | `whole.py` | IS 1893 (Part 1):2016 Tables 5 and 6, amendments 1 and 2 | Read from the print |
| Leaning (P-delta) | `frame.py` | Stability index of IS 456 Annex E-2; forces times 1 / (1 - Q) above 0.04 | The factor is common practice, to confirm |
| Sliding and falling over | `whole.py` | IS 1904:2021 Cl. 17 | Checked; friction 0.4 is assumed |
| Uneven sinking | `settle.py` | IS 1904:2021 Table 1 | Checked |
