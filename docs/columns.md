# Export columns

Every analysis folder contains `columns.csv`, which lists each column of the
CSV files in that folder with its unit, definition, calculation window and
aggregation. A batch folder has its own `columns.csv` for `summary.csv` and
`batch_log.csv`. The dictionary comes from the installed version of
`resp_metrics`, recorded in `manifest.json`, so it stays valid for that run
even if a later version changes a definition.

[Metric definitions](metrics.md) · [Conditions and average cycles](conditions.md) · [Batch guide](batch.md)

## Reading the main quantities

**Inspired and expired volume.** `VT` is the inspired volume between `INSPI`
and `EXPI`. It comes from the volume channel when one is given, otherwise from
the integral of inspiratory flow. `VTe` is always integrated from flow between
`EXPI` and the next `INSPI`. On unloaded breaths with a well-zeroed flow signal,
`VT_minus_VTe` stays close to zero. A steady drift across cycles points to a
flow offset. Under inspiratory loading, `VTe` can be the more reliable volume.

**Minute ventilation per cycle and per period.** In the `metrics` table, `VE`
is `BF × VT` for one cycle and `VE_exp` is `BF × VTe`. In a `summary` table,
`VE` is `60 × ΣVT / ΣTtot` over the timed cycles with a valid volume, and `BF`
is `60 × n / ΣTtot`. For example, two breaths of 0.5 L lasting 2 s and 4 s give
per-cycle `VE` of 15 and 7.5 L/min, whose arithmetic mean is 11.25 L/min.
The period `VE` is `60 × 1.0 / 6 = 10` L/min, the ventilation actually
achieved over those 6 s. Use the period values to describe a condition.

**Pressure-time products.** In the `metrics` and `effort` tables, `PTPes`,
`PTPga`, `PTPdi` and their variants are areas per cycle in cmH₂O·s. A summary
reports them two ways:

- `<PTP>_per_min` is `60 × ΣPTP / ΣTtot` in cmH₂O·s/min, the effort per minute
  of breathing. It rises with breathing frequency.
- `<PTP>_mean` is `ΣPTP / n` in cmH₂O·s per cycle, the mean area of one breath.

For example, breaths of 10 cmH₂O·s every 4 s give 10 cmH₂O·s per cycle and
150 cmH₂O·s/min. The same breaths every 3 s keep 10 per cycle but reach
200 cmH₂O·s/min. Each rate has `_n` and `_duration_s` so that the cycles and
time behind it can be checked. `WOB_per_min` (J/min) and `WOB_per_L` (J/L)
follow the same rules for the work estimate. `TTIdi` and `TTIabd` normalise a
single cycle by the measured maximum pressure and `Ttot`.

**Windows.** `INSPI to EXPI` is inspiration, `EXPI to next INSPI` is expiration
and `INSPI to next INSPI` is the complete cycle. Samples are taken at the
nearest signal sample to each marker. Integrals include both end samples.

## Column tables

The tables below are generated from `resp_metrics.columns`. Run
`python scripts/column_docs.py` after changing a definition.

<!-- columns:start -->

### Cycle identifiers

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `block_name` |  | Block name from block_names, else the first comment that is not a cycle marker, else `Block <n>` |  |
| `block` |  | LabChart block number |  |
| `n_cycle` |  | Cycle number within the block, from 1 |  |
| `t_inspi` | s | Time of the INSPI marker from the block start |  |
| `t_expi` | s | Time of the first EXPI marker after t_inspi |  |
| `t_next_inspi` | s | Time of the next INSPI marker, closing the cycle |  |

### Per-cycle metrics (metrics, effort, ventilator, retained)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `Ti` | s | Inspiratory duration, t_expi − t_inspi | INSPI to EXPI |
| `Te` | s | Expiratory duration, t_next_inspi − t_expi | EXPI to next INSPI |
| `Ttot` | s | Total cycle duration, Ti + Te | INSPI to next INSPI |
| `BF` | breaths/min | Breathing frequency of this cycle, 60 / Ttot | INSPI to next INSPI |
| `VT` | L | Inspired volume, from the volume channel change or the sign-adjusted integral of inspiratory flow | INSPI to EXPI |
| `VTe` | L | Expired volume, sign-adjusted integral of flow, always from flow | EXPI to next INSPI |
| `VE` | L/min | Minute ventilation of this cycle, BF × VT (inspired volume) | INSPI to next INSPI |
| `VE_exp` | L/min | Expired minute ventilation of this cycle, BF × VTe | INSPI to next INSPI |
| `VT_minus_VTe` | L | VT − VTe | INSPI to next INSPI |
| `VTe_VT` |  | VTe / VT, missing when VT ≤ 0 | INSPI to next INSPI |
| `VT_Ti` | L/s | Mean inspiratory flow, VT / Ti | INSPI to EXPI |
| `PIF` | L/s | Peak inspiratory flow magnitude | INSPI to EXPI |
| `PEF` | L/s | Peak expiratory flow magnitude | EXPI to next INSPI |
| `IE` |  | Inspiratory to expiratory time ratio, Ti / Te | INSPI to next INSPI |
| `Ti_Ttot` |  | Inspiratory duty cycle, Ti / Ttot | INSPI to next INSPI |
| `PTP` | cmH₂O·s | Integral of baseline minus measured mouth pressure (spontaneous mode) | INSPI to EXPI |
| `dPmo` | cmH₂O | Baseline mouth pressure minus the inspiratory minimum | INSPI to EXPI |
| `Pmo_mean` | cmH₂O | Arithmetic mean of recorded mouth pressure | INSPI to EXPI |
| `PetCO2` | mmHg | Maximum finite nonnegative PetCO₂ sample, no plateau or delay correction | EXPI to next INSPI |
| `SpO2` | % | Median of finite SpO₂ samples in (0, 100] | INSPI to next INSPI |
| `Pes_ee` | cmH₂O | Pes reference level, channel offset included | Sample nearest INSPI |
| `dPes` | cmH₂O | Baseline Pes minus minimum inspiratory Pes | INSPI to EXPI |
| `dPga` | cmH₂O | Maximum inspiratory Pga minus its baseline | INSPI to EXPI |
| `dPdi` | cmH₂O | Maximum inspiratory Pdi minus its baseline | INSPI to EXPI |
| `dPga_corr` | cmH₂O | Maximum Pga minus the Pga nadir of the first third of inspiration | Pga nadir to EXPI |
| `dPga_exp` | cmH₂O | Maximum Pga minus the Pga nadir of the first third of expiration | Pga nadir to next INSPI |
| `PTPes` | cmH₂O·s per cycle | Integral of baseline Pes minus Pes, no chest wall recoil correction | INSPI to EXPI |
| `PTPga` | cmH₂O·s per cycle | Integral of Pga minus its baseline | INSPI to EXPI |
| `PTPdi` | cmH₂O·s per cycle | Integral of Pdi minus its baseline | INSPI to EXPI |
| `PTPga_corr` | cmH₂O·s per cycle | Integral of Pga minus the nadir of the first third of inspiration | Pga nadir to EXPI |
| `PTPga_exp` | cmH₂O·s per cycle | Integral of Pga minus the nadir of the first third of expiration | Pga nadir to next INSPI |
| `WOB` | J per cycle | Integral of the Pes drop from baseline times inspiratory flow | INSPI to EXPI |
| `PTPdi_PTPes` |  | PTPdi / PTPes, when PTPes > 0 | INSPI to EXPI |
| `TTIdi` |  | PTPdi / (Pdi_max × Ttot), missing without pdi_max | INSPI to next INSPI |
| `TTIabd` |  | PTPga_exp / (Pga_max × Ttot), missing without pga_max | INSPI to next INSPI |
| `pes_artifact` | boolean | Pdi reference below pdi_ee_min (−5 cmH₂O by default); review Pes and Pdi | Sample nearest INSPI |
| `PEEP` | cmH₂O | Airway pressure reference | Sample nearest INSPI |
| `Ppeak` | cmH₂O | Maximum airway pressure | INSPI to EXPI |
| `Pplat` | cmH₂O | End-inspiratory plateau pressure, ≥ 0.10 s with |flow| ≤ 0.05 L/s | End of inspiration |
| `dP` | cmH₂O | Driving pressure, Pplat − PEEP, missing without plateau | INSPI to EXPI |
| `Ppeak_minus_PEEP` | cmH₂O | Ppeak − PEEP, includes resistive pressure | INSPI to EXPI |
| `plateau_missing` | boolean | Valid Ppeak and PEEP but no qualifying plateau | INSPI to EXPI |
| `Cstat` | L/cmH₂O | Static compliance, VT / (Pplat − PEEP) | INSPI to EXPI |
| `R` | cmH₂O·s/L | Resistance, (Ppeak − Pplat) / PIF | INSPI to EXPI |
| `MAP` | cmH₂O | Mean airway pressure | INSPI to next INSPI |
| `condition` |  | Condition label from the batch row or windows file |  |
| `condition_start` | s | Start of the condition window from the block start |  |
| `time_in_condition` | s | t_inspi minus condition_start |  |

### Ratings (metrics, retained)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `<rating name>` | recorded channel unit | Value of the channel given in rating_cols, scale and sign kept | Sample nearest INSPI |

### Marker counts (qc_summary, batch_log, summary)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `n_inspi` |  | Inspiration markers read |  |
| `n_expi` |  | Expiration markers read |  |
| `n_cycles` |  | Complete cycles built |  |
| `missing_expiration` |  | INSPI pairs without an EXPI between them |  |
| `multiple_expirations` |  | Extra EXPI markers inside a cycle (first one used) |  |
| `unpaired_expiration` |  | EXPI markers outside any INSPI pair |  |
| `incomplete_final_inspiration` |  | Final INSPI without a following INSPI |  |
| `marker_like_comment` |  | Comments resembling a marker label without matching it |  |
| `other_comment` |  | Other comments, informational |  |
| `pes_artifact_count` |  | Cycles with pes_artifact set |  |
| `plateau_missing_count` |  | Cycles with plateau_missing set |  |
| `n_metrics` |  | Rows in the metrics table |  |

### Annotation events (qc)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `time_block` | s | Comment time from the block start |  |
| `Time` | s | Comment time as exported by LabChart |  |
| `Comment` |  | Raw LabChart comment text |  |
| `event` |  | Annotation check result for this comment |  |

### Period summaries (summary)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `n_cycles` |  | Rows summarised | Selected cycles |
| `n_timed` |  | Cycles with a finite positive Ttot | Selected cycles |
| `n_volume` |  | Timed cycles with a finite VT | Selected cycles |
| `n_expired` |  | Timed cycles with a finite VTe | Selected cycles |
| `duration_s` | s | Sum of Ttot over timed cycles | Selected cycles |
| `volume_duration_s` | s | Sum of Ttot over cycles counted in n_volume | Selected cycles |
| `expired_duration_s` | s | Sum of Ttot over cycles counted in n_expired | Selected cycles |
| `BF` | breaths/min | Period breathing frequency, 60 × n_timed / duration_s | Selected cycles |
| `VE` | L/min | Period minute ventilation, 60 × ΣVT / volume_duration_s | Selected cycles |
| `VE_exp` | L/min | Period expired minute ventilation, 60 × ΣVTe / expired_duration_s | Selected cycles |
| `WOB_per_L` | J/L | ΣWOB / ΣVT on cycles with valid WOB and VT > 0 | Selected cycles |
| `WOB_per_L_n` |  | Cycles used for WOB_per_L | Selected cycles |
| `WOB_volume_L` | L | ΣVT used for WOB_per_L | Selected cycles |
| `WOB_volume_duration_s` | s | ΣTtot of the cycles used for WOB_per_L | Selected cycles |

### Summary column patterns

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `<metric>_n` |  | Cycles with a finite value (and positive Ttot for integrals) |  |
| `<metric>_mean` | metric unit | Arithmetic mean of finite per-cycle values |  |
| `<metric>_median` | metric unit | Median of finite per-cycle values |  |
| `<PTP>_mean` | cmH₂O·s per cycle | Σ PTP / PTP_n, mean area per cycle |  |
| `<integral>_duration_s` | s | ΣTtot over the cycles counted in _n |  |
| `<PTP>_per_min` | cmH₂O·s/min | 60 × Σ PTP / _duration_s |  |
| `WOB_per_min` | J/min | 60 × Σ WOB / WOB_duration_s |  |

### Average cycles (template)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `condition` |  | Condition label, or the whole block |  |
| `phase` |  | inspiration or expiration |  |
| `phase_fraction` |  | Position in the phase from 0 to 1 |  |
| `channel` |  | Averaged channel |  |
| `mean` | channel unit | Mean of the cycles at this position |  |
| `std` | channel unit | Sample SD (ddof=1); missing with one cycle |  |
| `n` |  | Cycles with a finite value at this position |  |

### Batch log (batch_log)

| Column | Unit | Definition | Window |
| --- | --- | --- | --- |
| `participant` |  | Participant ID from the recording table |  |
| `session` |  | Session ID from the recording table |  |
| `record_id` |  | Row number in the recording table, zero-padded |  |
| `source` |  | Recording path as given in the recording table |  |
| `status` |  | success, empty (no complete cycle) or error |  |
| `error` |  | Error message, or the reason for an empty record |  |
| `warnings` |  | Suspect channel units or flow sign, separated by ; |  |
| `run_dir` |  | Folder of this record's run inside the batch folder |  |
| `n_total` |  | Complete cycles across selected blocks |  |
| `n_retained` |  | Cycles not excluded in the review |  |
| `n_excluded` |  | Cycles excluded in the review |  |
| `n_assigned` |  | Retained cycles inside a condition window |  |
| `n_unassigned` |  | Retained cycles outside every window |  |

<!-- columns:end -->
