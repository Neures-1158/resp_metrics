# Analyse multiple recordings

Install the checkout with `uv pip install -e .`, then run the public example.

```bash
resp-metrics-batch examples/batch/recordings.csv \
  --config examples/batch/analysis.json \
  --template-channel Flow \
  --output output/batch
```

The bundled [recording manifest](../examples/batch/recordings.csv) and
[JSON configuration](../examples/batch/analysis.json) work with the public recordings.

## Configure your own recordings

Copy the example manifest and JSON. Set the recording paths in the CSV and
use the exact LabChart channel names in the JSON. This configuration is an
example for an export with flow, mouth pressure, PetCO2 and two visual
analogue scale channels recorded from a slider. `rating_cols` names each
rating in the outputs. See [ratings](metrics.md#visual-analogue-scales-and-other-ratings).

```json
{
  "flow_col": "FLOW",
  "flow_unit": "L/s",
  "pressure_col": "PRESSION",
  "insp_label": "INSP",
  "expi_label": "EXPI",
  "petco2_col": "PetCO2",
  "rating_cols": {
    "dyspnea_intensity": "VAS S",
    "dyspnea_unpleasantness": "VAS A"
  }
}
```

Use the same files with `resp-metrics-review --config` to review the recordings
with identical settings. See [Reuse the batch configuration](review.md#reuse-the-batch-configuration).
Unknown keys stop the record with an error listing the accepted options.

Include only optional channels present in the recording. For a saturation
channel, add `"spo2_col": "SpO2"` using its actual name. Set `insp_label` and
`expi_label` to match your annotations. The defaults are `INSPI` and `EXPI`.

The CSV requires `source`, `participant` and `session`. IDs are read as strings,
including leading zeros. Optional columns are `condition`, `windows`,
`options_file` and `review_file`. Paths in these columns are relative to the
recording table's directory. The supplied examples illustrate different source
channel names, flow units and both breathing modes.

- `--config` supplies a JSON object of common `compute_from_labchart` options.
  A row's `options_file` overrides those options. Batch processing controls its
  output directories. Add `petco2_col` or `spo2_col` to name optional
  [gas exchange channels](metrics.md#gas-exchange).
- `condition` assigns a fixed condition to all selected blocks of that record.
  Without it, labels are the block identifiers. Alternatively, `windows` points
  to a CSV with `block,condition,start,end`. Use one of these two approaches per
  record. Windows use block-relative seconds and retain only complete breaths.
- `review_file` replays saved acceptance and exclusion decisions after validating
  source and analysis fingerprints. Its analysis options must match the review.
  A supplied path must exist, otherwise the recording is logged as an error.
- `--template-channel` can be repeated to export average waveforms. Channels use
  canonical names `Flow`, `Airway`, `Pes`, `Pga`, `Pdi`, as available. Flow is
  converted to L/s and pressures are in cmH₂O. `--points-per-phase` defaults to 101.

Every invocation creates an isolated batch directory containing `summary.csv`,
`batch_log.csv`, and individual recording runs with provenance manifests. The
recording runs include original tables, retained/condition-labelled rows,
per-condition summaries and optional templates. Their manifests include the
protocol windows, replayed decisions and template units and resolution.

Each folder also contains `columns.csv`, the [dictionary of its columns](columns.md).

`batch_log.csv` records the status of each row (`success`, `empty` or `error`)
and gives counts of total, retained, excluded, assigned and unassigned breaths.
It also gives the number of `INSPI` and `EXPI` markers read and the rejection
counts from cycle quality control. A record that yields no complete cycle, for
example because `insp_label` does not match the file's comments, is marked
`empty` and its `error` column names the markers read and the rejection reasons.
A failed or empty record does not stop the remaining records. The command exits
with status 1 if any record fails or is empty.
A condition with no complete retained cycle appears with zero counts and missing
rates. Retained cycles outside windows remain visible in the retained CSV and
in the unassigned count. They do not enter a window's summary or template.

Windows, condition summaries and templates follow the rules in
[Conditions, effort summaries and average cycles](conditions.md).

## Channel unit and flow sign checks

Every analysis checks the units declared in the recording header for the
selected channels and the flow direction during each inspiration. The results
are stored under `analysis.diagnostics` in each manifest.

The unit comes from the `UnitName` line of the block header. LabChart often
writes `*` there for a channel with a units conversion and gives the unit in
the `Range` line instead, for example `11.88 cmH2O`. When `UnitName` is empty
or `*`, the package uses the `Range` unit if it is a physical unit.
A `Range` in volts describes the input amplifier, not the exported values, and
leaves the unit undeclared. `declared_from` in the diagnostics records which
line was used. The same rule gives the flow unit when `flow_unit` is omitted.

When a header is wrong or missing, `"channel_units": {"Pes": "cmH2O"}` sets the
unit of a channel. The values are not rescaled. `declared_from` then reads
`channel_units`. Every pressure channel is also checked for amplitude: a spread
between its 1st and 99th percentiles below 0.05 is reported as implausible in
cmH₂O, which usually means an uncalibrated channel stored in volts.

| Check | Result | Effect |
| --- | --- | --- |
| Unit matches the expected one (L for volume, cmH₂O for pressures, mmHg for PetCO₂, % for SpO₂) | `ok` | None |
| No unit declared (`*` or empty) | `undeclared` | Expected unit assumed |
| Same quantity in a unit the package does not convert, such as mmHg or kPa for a pressure, kPa or % for PetCO₂, mL for volume | `incompatible` | The record fails with an error naming the channel |
| Unknown unit, such as V | `suspect` | Analysis continues with a warning |
| Mean flow between `INSPI` and `EXPI` has the opposite sign to the convention in more than half of the inspirations | `suspect` | Analysis continues with a warning |

Suspect results appear in the `warnings` column of `batch_log.csv`. A flow sign
warning usually means that `inspiratory_flow_positive` or
`mechanically_ventilated` does not match the recording.

```python
from resp_metrics.batch import compute_batch

batch = compute_batch(
    "examples/batch/recordings.csv",
    options={"flow_col": "Flow", "pressure_col": "Pressure"},
    output_dir="output/batch",
    template_channels=["Flow"],
)
print(batch["summary"])
print(batch["log"])
```

For a DataFrame recording table, relative paths resolve from the working directory.
