# Metric definitions

Period summaries by experimental condition and phase-averaged waveforms are
described in [Conditions, effort summaries and average cycles](conditions.md).
The [public numerical references](references.md) give independently computed
values for the example recordings. Every exported column is listed with its
unit, window and aggregation in [Export columns](columns.md).

[Project overview](../README.md) · [Worked examples](../examples/example_notebook.ipynb)

## From markers to analysis windows

In a LabChart block, each pair of consecutive `INSPI` markers defines a
candidate cycle. The first `EXPI` strictly between them separates inspiration
from expiration. The package skips pairs without an intervening `EXPI`. The
final `INSPI` has no following marker to close the cycle.

The `cycles` table contains the original marker times (`t_inspi`, `t_expi`,
`t_next_inspi`) in seconds from the first sample of the block. The metric
calculations use the nearest signal samples. Flow is converted to L/s.
Channel names are case-sensitive. Use L for volume and cmH₂O for pressure.

## Automatic cycle markers

By default cycles come from the INSPI and EXPI comments. With
`cycle_source="flow"` they are placed at flow zero crossings, short or
small phases being merged with their neighbours. With `cycle_source="pes"`
INSPI marks the start of the fall of Pes (the start of the inspiratory
effort) and EXPI the start of its rise: Pes low-passed at 5 Hz, onset where
the slope first exceeds 20 % of its steepest value, breaths found by
hysteresis between running percentiles over 15 s.

Agreement with manual markers, within 250 ms, in one set of 30 files with
and without respiratory loading. It describes these files only; check yours.

| Blocks | Source | Marker | Manual markers | Found | Detections that match |
| --- | --- | --- | --- | --- | --- |
| Unloaded | flow | INSPI | 747 | 99 % | 99 % |
| Unloaded | flow | EXPI | 717 | 96 % | 96 % |
| Loaded | Pes | INSPI | 7758 | 80 % | 83 % |
| Loaded | Pes | EXPI | 7490 | 73 % | 76 % |

The annotators marked INSPI at the start of the effort on Pes in most loaded
recordings, but some appear annotated on flow. Under load, flow markers
matched only 27 % of manual INSPI.

`cycle_source` applies to every selected block. Select with `block` the ones
that contain breathing, because manoeuvre, stimulation or noise-only blocks
also receive markers. Check the markers in the review window before export.
Other comments, such as block names, are kept.

## Flow filtering

Signals are analysed at their recorded rate without filtering. Set
`flow_lowpass_hz` (for example 20) to low-pass the flow before every
flow-derived measurement. The filter is zero-phase, with the gain of a
4th-order Butterworth run forward and backward, so it does not shift breath
timing. Pressures are never filtered. The cut-off is recorded in the analysis
parameters. The review shows the filtered flow with the raw flow in grey
behind it, and labels the axis with the cut-off.

Filtering matters for peak flows during loaded breathing, where valve or
turbulence vibration adds 20–100 Hz content. Volumes and phase durations
barely change. A forward-backward filter would spread the stimulation
artefact before the pulse, which is why twitch pressures stay unfiltered.

## Ventilatory pattern

| Output | Definition | Unit |
| --- | --- | --- |
| `Ti`, `Te`, `Ttot` | Inspiration, expiration, and total cycle duration | s |
| `Ti_Ttot`, `IE` | Inspiratory duty cycle (`Ti / Ttot`) and inspiratory-to-expiratory time ratio (`Ti / Te`) | — |
| `BF` | Breathing frequency (`60 / Ttot`) | breaths/min |
| `VT` | Inspired volume from the change in the volume channel or the sign-adjusted integral of inspiratory flow | L |
| `VTe` | Expired volume from the sign-adjusted integral of flow over expiration | L |
| `VT_Ti`, `VE` | Mean inspiratory flow (`VT / Ti`) and per-breath minute ventilation (`BF × VT`) | L/s, L/min |
| `PIF`, `PEF` | Peak inspiratory and expiratory flow magnitudes | L/s |

`VT` integrates inspiratory flow when `volume_col` is omitted. In spontaneous
breathing, a negative volume change triggers a warning and a fallback to flow
integration if flow is available. `VTe` comes from flow even when you supply
a volume channel. It can be useful when the inspiratory flow is unreliable,
for example during inspiratory loading. Check flow zeroing and compare inspired
and expired volumes on unloaded breaths. A flow offset accumulates over the
integration window. `VE` and `VT_Ti` use `VT`.

For spontaneous recordings, `pressure_col` also provides these measurements.

| Output | Definition | Unit |
| --- | --- | --- |
| `PTP` | Integral of baseline pressure minus measured pressure during inspiration | cmH₂O·s |
| `dPmo` | Baseline pressure minus the inspiratory minimum | cmH₂O |
| `Pmo_mean` | Arithmetic mean of the recorded inspiratory pressure | cmH₂O |

The default baseline for `PTP` and `dPmo` is the pressure sample nearest
`INSPI` (zero baseline window). `Pmo_mean` retains any zero offset. During inspiratory
threshold loading, mouth pressure describes the applied load.
[Bird et al., *Chest*, 2024](https://pubmed.ncbi.nlm.nih.gov/38821183/)

### Summarising a period

Use the sum of `Ttot` as the duration covered by the included breaths. It
represents the entire period only when those breaths cover the period without
gaps. Calculate minute ventilation using breaths with both valid duration and
inspired volume, and report any exclusions.

```python
timed = breaths.dropna(subset=["Ttot"])
with_volume = timed.dropna(subset=["VT"])

bf = 60 * len(timed) / timed["Ttot"].sum()           # breaths/min
ve = 60 * with_volume["VT"].sum() / with_volume["Ttot"].sum()  # L/min
```

These formulas require at least one valid breath for the corresponding
summary. An arithmetic average of per-breath `BF` overweights shorter breaths.
For `VE` the difference also depends on how volume varies with duration.

`VT_Ti_mean` in the summary is the arithmetic mean of valid per-cycle
`VT_Ti` values (L/s).

## Gas exchange

Select optional calibrated channels by name with `petco2_col` (mmHg) and
`spo2_col` (%). Both metrics appear in the breath-by-breath table and CSV.

| Output | Definition | Unit |
| --- | --- | --- |
| `PetCO2` | Maximum finite nonnegative sample from `EXPI` up to the next `INSPI` | mmHg |
| `SpO2` | Median of finite samples greater than 0 and at most 100, from `INSPI` up to the next `INSPI` | % |

Both windows include their starting marker and exclude the next `INSPI`.
A window without valid samples returns `NaN`. The PetCO2 rule is a peak
reduction of the supplied channel. It makes no plateau or signal delay
correction. Check that the selected channel and its timing are appropriate
for the recorded device and protocol.

`summarize_cycles` reports mean, median and valid cycle counts for both metrics.
Dash block review shows the mean of per-cycle PetCO2 and the median of
per-cycle SpO2 medians. Each valid retained cycle contributes one value.

## Visual analogue scales and other ratings

A continuous rating can be recorded alongside the respiratory signals. For
example, the participant moves a slider or potentiometer connected to an
analogue input of the acquisition system (such as a PowerLab) to rate
breathlessness on a visual analogue scale. The rating then appears in the
LabChart file as an ordinary channel, usually in volts or in the units set by
its LabChart calibration.

Name each rating and give its channel with `rating_cols`. Each name becomes
an output column, so the tables say what was rated. There is no limit on the
number of ratings.

```python
result = compute_from_labchart(
    "session01.txt",
    flow_col="Flow",
    rating_cols={"dyspnea_intensity": "VAS S", "dyspnea_unpleasantness": "VAS A"},
)
```

| Output | Definition | Unit |
| --- | --- | --- |
| `<rating name>` | Value of the rating channel at the sample nearest `INSPI` | Recorded channel unit |

Names must start with a letter, contain only letters, digits and underscores,
and differ from the other output columns such as `VT` or `dPes`. The batch
JSON accepts the same `"rating_cols"` object, and the review command takes
`--rating dyspnea_intensity="VAS S"`, repeated for each rating.

- The value is read once per cycle, at inspiration onset. It reflects the
  slider position at that moment, not an average over the breath. A rating
  updated between two breaths appears from the next cycle on.
- The package keeps the recorded scale and sign. It does not convert volts to
  millimetres or to a 0–100 score. Calibrate the channel in LabChart before
  export, for example 0 to 100 mm across the slider travel, or convert the
  output afterwards using the recording calibration.
- Missing or nonfinite samples produce `NaN`. Block summaries report
  `<name>_n`, `<name>_mean` and `<name>_median` over the valid cycles. When
  calling `summarize_cycles` directly, pass the names with
  `ratings=list(rating_cols)`.
- Any slowly varying channel read at inspiration onset, such as a Borg rating
  entered on the same device, can be declared the same way.

`vas_s_col` and `vas_a_col` remain accepted for existing configurations. They
are deprecated and equivalent to `rating_cols={"VAS_S": ..., "VAS_A": ...}`.

## Respiratory effort

Supply `pes_col` to `compute_from_labchart()` to enable effort measurements.
Supply `pga_col` for gastric metrics. The package uses the recorded Pdi
channel if available, or derives it as `Pga − Pes` when both signals are
available. Effort metrics appear in both `ventilatory` and `effort`.

**Baseline reference.** Baseline-referenced inspiratory effort metrics use
the pressure sample nearest `INSPI` by default (zero baseline window).
`Pes_ee` reports this reference level for Pes, including any channel offset.

**Gastric nadir reference.** Abdominal activity may leave Pga elevated at
inspiration onset. The `_corr` metrics use the Pga nadir in the first
third of inspiration by default and measure from that nadir to `EXPI`.
The `_exp` metrics use the corresponding nadir in the first third of
expiration and measure from there to the next `INSPI`.

| Output | Definition | Unit |
| --- | --- | --- |
| `Pes_ee` | Pes at INSPI by default | cmH₂O |
| `dPes` | Baseline Pes minus minimum inspiratory Pes | cmH₂O |
| `dPga`, `dPdi` | Maximum inspiratory Pga or Pdi minus its baseline | cmH₂O |
| `dPga_corr`, `dPga_exp` | Maximum Pga minus the nadir over the corresponding inspiratory or expiratory window | cmH₂O |
| `PTPes` | Integral of baseline Pes minus Pes during inspiration | cmH₂O·s per breath |
| `PTPga`, `PTPdi` | Integral of Pga or Pdi minus its baseline during inspiration | cmH₂O·s per breath |
| `PTPga_corr`, `PTPga_exp` | Integral of Pga minus the nadir over the corresponding inspiratory or expiratory window | cmH₂O·s per breath |
| `WOB` | Integral of the Pes drop from baseline multiplied by inspiratory flow, using `−Flow` for the spontaneous flow convention | J per breath |
| `PTPdi_PTPes` | `PTPdi / PTPes`, when `PTPes > 0` | — |
| `TTIdi` | `PTPdi / (Pdi_max × Ttot)` | — |
| `TTIabd` | `PTPga_exp / (Pga_max × Ttot)` | — |
| `pes_artifact` | Pdi reference (at INSPI by default) below the configured threshold (−5 cmH₂O by default) | boolean |

- `TTIdi` and `TTIabd` require the corresponding measured maximum from an
  inspiratory or expiratory manoeuvre. Otherwise they are `NaN`.
- `PTPes` integrates the drop in Pes from its baseline without a chest wall
  elastic recoil correction.
  `WOB` requires Pes and uses the flow convention selected by `mechanically_ventilated`.
- `pes_artifact` prompts a review of the Pes and Pdi traces and their derived
  metrics. The package retains flagged rows and their computed values. The flag
  is missing when the Pdi baseline is unavailable.

Use `effort_from_cycles()` directly to set `baseline_window`,
`pga_nadir_frac`, or `pdi_ee_min`.
[Implementation](../src/resp_metrics/effort.py) · [ATS/ERS statement, 2002](https://pubmed.ncbi.nlm.nih.gov/12186831/) · [ERS statement, 2019](https://publications.ersnet.org/lookup/pmid/30956204)

## Ventilator mechanics (experimental)

Set `mechanically_ventilated=True` and supply `pressure_col` to calculate mechanics.
The default is positive inspiratory flow in mechanical mode and negative flow in
spontaneous mode. Override the acquisition convention with
`inspiratory_flow_positive=True` or `False`. By default, the package estimates PEEP from the airway
pressure sample nearest `INSPI` and `Ppeak` from the inspiratory
maximum. `MAP` is mean airway pressure over the complete cycle.

- `Pplat` requires a low-flow plateau near the end of inspiration. By default
  it must last at least 0.10 s with absolute flow at or below 0.05 L/s.
- `Cstat` (`VT / (Pplat − PEEP)`, L/cmH₂O) and `R` (`(Ppeak − Pplat) / PIF`,
  cmH₂O·s/L) require a plateau and valid inputs. They are `NaN` without it.
- `dP` is `Pplat − PEEP` (cmH₂O). It is `NaN` when either input is unavailable.
- `Ppeak_minus_PEEP` (cmH₂O) includes resistive pressure and is reported separately.
  `plateau_missing` flags cycles with valid peak pressure and PEEP but no plateau.

## MIP and twitch pressures

Blocks without breathing cycles can hold maximal inspiratory manoeuvres and
phrenic stimulations. `compute_maneuvers` measures them from a `.txt` or
`.adicht` recording:

```python
from resp_metrics import compute_maneuvers

out = compute_maneuvers(
    "recording.adicht",
    pressure_col="Pmo", pes_col="Pes", pga_col="Pga", stim_col="Stim",
)
out["mip"], out["twitch"]
```

- **Block selection.** A block whose comment contains `mip` (`mip_label`) is a
  MIP block. Every rising edge of the stimulation channel above 1 V
  (`stim_threshold`) is a twitch. Edges less than 100 ms apart count once.
  Blocks with a `suppr` or `supp` comment (`exclude_labels`) are skipped.
- **Direction.** An inspiratory effort lowers Pmo and Pes and raises Pga and
  Pdi. Each extreme is taken in that direction. Pdi is Pga − Pes unless
  `pdi_col` is given.
- **MIP.** `<P>_peak` is the extreme sample. `<P>_1s` is the best mean over
  1 s (`mip_window_s`), with `<P>_1s_start` its start in the block, in s.
- **Twitch.** `<P>_base` is the mean over the 50 ms ending 1 ms before the
  pulse (`twitch_gap_s`), for
  example `Pes_base`, the oesophageal pressure just before the stimulation.
  `d<P>_tw` is the swing from that baseline to the extreme between 5 and
  300 ms after the pulse (`twitch_delay_s`, `twitch_window_s`). The
  stimulation artefact on a pressure channel can be as large as the twitch
  but lasts well under 1 ms, so both windows exclude it, positive for an inspiratory swing. `t_stim` is the
  pulse time in the block.
- **Twitch kinetics.** For each pressure, on the twitch turned positive
  (baseline removed, sign of an inspiratory effort):

  | Output | Definition | Unit |
  | --- | --- | --- |
  | `<P>_latency_ms` | Pulse to onset: the first sample after the last one below 5 % of `d<P>_tw` before the peak | ms |
  | `<P>_ct_ms` | Contraction time, onset to peak | ms |
  | `<P>_rt50_ms` | Half-relaxation time, peak to the first sample at or below 50 % of `d<P>_tw` within 500 ms of the pulse | ms |
  | `<P>_mrpd` | Maximal rate of pressure development, onset to peak | cmH₂O/ms |
  | `<P>_mrr` | Maximal relaxation rate, peak to half-relaxation, as a positive number | cmH₂O/ms |
  | `<P>_mrpd_pct`, `<P>_mrr_pct` | The same rates in % of `d<P>_tw` per ms | %/ms |
  | `Pga_Pes_tw` | `dPga_tw / dPes_tw`, both positive for an inspiratory swing | ratio |

  The peak time comes from the signal smoothed by a centred 3 ms mean, so
  that brief artefacts near the peak do not move it. The rates are the
  slope of a centred 10 ms mean. A value is NaN when it cannot be measured,
  for example `rt50` and `mrr` when the pressure does not fall to half within
  the window.
- **Stimulation intensity.** `intensity_pct` is read from the block comments
  with `intensity_pattern`: by default `r_stim_<intensity>_<repetition>`, such
  as `r_stim_90_1`, or a percentage such as `90%`. It is NaN when no comment
  gives a value between 0 and 100. The desktop app plots the mean ± SD twitch
  amplitude of the retained twitches against it as a recruitment curve.
- **Condition.** `condition` is the block name without its trailing numbers,
  so `r_stim_90_1` and `r_stim_90_2` are `r_stim`, and `b_mip_2` is `b_mip`.
  The desktop app summarises MIP and twitches per condition, and twitches
  also per intensity, with the prefixes as written in the comments.

Pressures must be in cmH₂O.

## External measurements per cycle

Measurements recorded outside LabChart, such as imaging or other devices,
can be summarised over the same cycles once their times are on block time:

```python
from resp_metrics import series_per_cycle

per_cycle = series_per_cycle(result["cycles"], times_s, values, name="mu")
```

Each row gives `<name>_n`, `<name>_max` and `<name>_mean` over the cycle,
`<name>_min_exp` over expiration, `<name>_swing` (maximum minus expiratory
minimum) and `<name>_at_inspi`. With sparse samples (for example 2 per
second), the maximum and minimum are taken on the samples and
underestimate the true swing of short cycles.
