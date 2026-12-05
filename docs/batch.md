# Analyse multiple recordings

Install the checkout with `uv pip install -e .`, then run the public example.

```bash
resp-metrics-batch examples/batch/recordings.csv \
  --config examples/batch/analysis.json \
  --template-channel Flow \
  --output output/batch
```

The CSV requires `source`, `participant` and `session`. IDs are read as strings,
including leading zeros. Optional columns are `condition`, `windows`,
`options_file` and `review_file`. Paths in these columns are relative to the
recording table's directory. The supplied examples illustrate different source
channel names, flow units and both breathing modes.

- `--config` supplies a JSON object of common `compute_from_labchart` options.
  A row's `options_file` overrides those options. Batch processing controls its
  output directories.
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

`batch_log.csv` records success or failure for each row and gives counts of total,
retained, excluded, assigned and unassigned breaths. A failed record does not
stop the remaining records. The command exits with status 1 if any record fails.
A condition with no complete retained cycle appears with zero counts and missing
rates. Retained cycles outside windows remain visible in the retained CSV and
in the unassigned count. They do not enter a window's summary or template.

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
