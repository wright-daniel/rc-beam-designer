# Soil, settlement and foundation calculations: what is worked out, and from what

Checked on 25 December 2026 against the printed standards at law.resource.org. "To confirm" is work for a soil engineer.

| Calculation | File | Source and edition | Status |
|---|---|---|---|
| Safe soil pressure from the layers | `bearing.py` | IS 6403:1981 Cl. 5.1 to 5.3, Tables 1 to 3, Fig. 1; IS 1904:1986 for sinking | Formulas and tables read from the printed page, tested by hand sums |
| Strength of silt that sticks | `bearing.py` | IS 6403:1981 Table 1 with cohesion and friction together, when a layer has both | Compared with two real soil reports: the app gives 10 to 31% less |
| Safety factor 3 on that strength | `bearing.py` | IS 6403 asks for "a suitable factor" and gives no number | To confirm; 2.5 to 3 is usual |
| Local failure mixed in from 36 down to 28 degrees | `bearing.py` | IS 6403 Table 3 mixes by density; the angles are the borders in its Fig. 1 | To confirm |
| Friction angle for N 4 to 10 | `bearing.py` | Fig. 1 starts at N = 10; the line is carried on to 28 degrees at N = 4 | To confirm |
| Weaker layer below | `bearing.py` | Load spread 2 down to 1 out, then the lower layer as a larger footing. The chart of IS 6403 for two clays (Fig. 3) is not used | To confirm |
| Assumed soil strength without any data | `building.py` | Table of an older edition of IS 1904. The 1986 edition has no such table and asks for a calculation (Cl. 18.1) | Always shown as assumed |
| Corrected N | `ground_view.py` | IS 2131:1981 | Checked |
| Sinking, sand | `settle.py` | IS 8009 (Part 1):1976 Fig. 9; Bowles; Burland and Burbidge | Fig. 9 checked, the other two to confirm |
| Sinking, clay | `settle.py` | IS 8009 (Part 1):1976 Cl. 9.2.2.3; at once with E = 300 cu | The second part to confirm |
| Limits of sinking | `settle.py` | IS 1904:1986 Table 1 | Checked |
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

## Tests that are still wanted

A plate load test, and the same building in an established program.

# The building as a whole

| Check | File | Source and edition | Status |
|---|---|---|---|
| Soft and weak floor, weight, steps, inner corners | `whole.py` | IS 1893 (Part 1):2016 Tables 5 and 6, amendments 1 and 2 | Read from the print |
| Leaning (P-delta) | `frame.py` | Stability index of IS 456 Annex E-2; forces times 1 / (1 - Q) above 0.04 | The factor is common practice, to confirm |
| Sliding and falling over | `whole.py` | IS 1904:1986 Cl. 17 | Checked; friction 0.4 is assumed |
| Uneven sinking | `settle.py` | IS 1904:1986 Table 1 | Checked |
