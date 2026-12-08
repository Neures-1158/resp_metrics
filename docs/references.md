# Public numerical references

These hand-checked values anchor the public examples. They are recomputed
independently of the package and compared in the test suite.

Run `python scripts/reference_cycles.py` from the repository root.
The independent script uses raw tab-separated samples, decimal arithmetic and
explicit cycle windows. It imports the Python standard library.

| Recording | Block, cycle | Window INSPI / EXPI / next INSPI (s) | Expected measurements |
| --- | --- | --- | --- |
| Spontaneous | 1, 1 | 3.59 / 4.95 / 7.15 | VT 0.3248327093055 L, VTe 0.32776818986386 L, VE 5.4747085838 L/min |
| Pressures | 1, 7 | 36.696 / 40.244 / 42.360 | dPes 62.892570757 cmH₂O, PTPes 164.894969115522 cmH₂O·s, WOB estimate 2.8994871624 J |
| Mechanical | 1, 1 | 1.93 / 2.41 / 4.24 | VT 0.40034975675 L, VTe 0.70805657413 L |

Times are measured from the first sample. Integration includes both endpoint
samples. The Pes baseline is the pressure sample nearest INSPI.
The mechanical flow conversion is L/min to L/s.
Tests use absolute tolerances of 1e-10 L for spontaneous volumes, 1e-9 L/min
for spontaneous VE, 1e-5 for pressure-effort values and 1e-6 L for the rounded
mechanical reference values.

The mechanical recording has no qualifying end-inspiratory plateau. Its
integration regression additionally checks Ppeak 49.19904 cmH₂O, missing Pplat
and `plateau_missing` set on every cycle, so `dP` is missing. Synthetic plateau
tests cover compliance and resistance. These checks establish numerical
agreement for specified inputs and definitions.
