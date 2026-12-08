# Conditions, effort summaries and average cycles

## Expired ventilation and volume agreement

The ventilatory tables include `VE_exp = BF × VTe` (L/min),
`VT_minus_VTe = VT − VTe` (L) and `VTe_VT = VTe / VT` (dimensionless).
The ratio is missing for non-positive or unavailable VT. Per-breath inspired
ventilation `VE` is `BF × VT`.

`summarize_cycles` calculates period `VE_exp` as `60 × ΣVTe / ΣTtot`, using the
same breaths for volume and duration. `n_expired` and `expired_duration_s`
identify that subset. Flow calibration and zeroing affect the comparison.

## Effort over a period

Passing a ventilatory table containing effort columns to `summarize_cycles`
adds the available quantities below. Grouping by condition uses the same rules.

| Output | Definition | Unit |
| --- | --- | --- |
| `PTPes_per_min`, `PTPdi_per_min`, gastric PTP variants | `60 × ΣPTP / ΣTtot` on valid paired observations | cmH₂O·s/min |
| `WOB_per_min` | `60 × ΣWOB / ΣTtot` on valid paired observations | J/min |
| `WOB_per_L` | `ΣWOB / ΣVT` on breaths with valid work, duration and positive inspired volume | J/L |
| `dPes_mean`, `dPes_median`, other swings and tension-time indices | Arithmetic mean and median of finite observations | Same as original measurement |

Each pressure-time or work rate includes `<metric>_n` and `<metric>_duration_s`.
Each PTP `<metric>_mean` reports the mean area per cycle over the same valid
cycles as its per-minute rate. The summaries also report the mean, median
and count for `VT`, `VTe`, `Ti`, `Te` and `Ti_Ttot`. Swings include `<metric>_n`.
Work per litre includes `WOB_per_L_n`,
`WOB_volume_L` and `WOB_volume_duration_s`. Missing measurements are excluded
from that measure's numerator and denominator together. Empty subsets return
NaN rates and zero counts. Signed pressure-time integrals are preserved.
The work estimate keeps the assumptions of the Pes-based calculation in [the metric definitions](metrics.md#respiratory-effort).
Quality flags are counted. The researcher explicitly selects excluded cycles.

## Experimental windows

```python
import pandas as pd
from resp_metrics import assign_conditions, summarize_cycles

windows = pd.DataFrame([
    {"block": 1, "condition": "early", "start": 0, "end": 20},
    {"block": 1, "condition": "late", "start": 20, "end": 44},
])
labelled = assign_conditions(result["cycles"], windows)
labels = labelled[["block", "n_cycle", "condition", "time_in_condition"]]
breaths = result["ventilatory"].merge(labels, on=["block", "n_cycle"])
summary = summarize_cycles(breaths.loc[breaths["condition"].notna()], by="condition")
```

Window times are seconds from the first sample of the block. The entire interval
from INSPI to the following INSPI must fit in the window. A crossing cycle has
no assigned condition. Windows within a block must not overlap. Adjacent windows
can share an endpoint. Different non-overlapping windows may use the same
condition label. `time_in_condition` measures inspiration onset from the window
start. For the last 30 seconds of a stage ending at `end`, use `start=end-30`.

## Phase-normalized waveforms

```python
from labchart_parser import LabChartFile
from resp_metrics import average_cycles

lc = LabChartFile.from_file("examples/data/labchart_file_vs.example.txt")
frame = lc.get_block_df(1)
selected = labelled.loc[labelled["condition"].notna()]
average = average_cycles(frame, selected, ["Flow"], by="condition")
waveforms = average["waveforms"]
template = average["template"]
```

Call once per signal block. Inspiration and expiration each have 101 equally
spaced positions from 0 to 1, including endpoints. `points_per_phase` changes
that resolution. Boundaries use the same nearest-sample convention as the metric
engine. Amplitudes retain the input units and sign. Each breath has equal weight
within its phase. `template` gives mean, sample SD (`ddof=1`) and finite count
`n` for each channel, phase and position. A single contributing breath has a
mean and missing SD. The phase with any missing channel sample contributes NaN
for that channel, so interpolation does not bridge an observed gap.

The Dash interface's **Mean ± SD** view applies this operation to the retained
breaths of the current block. It uses canonical flow in L/s, shows each phase
on its own normalized axis segment, and updates after review decisions.
