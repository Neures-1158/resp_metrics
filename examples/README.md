# Examples

Example recordings and configurations to try `resp_metrics` right after
installation. Run the commands from the repository root.

| File | Content |
| --- | --- |
| `data/labchart_file_vs.example.txt` | Spontaneous breathing, flow and airway pressure |
| `data/labchart_file_pressures.example.txt` | Loaded breathing, flow, Pes, Pga and Pdi |
| `data/labchart_file.example.txt` | Mechanical ventilation, flow and airway pressure |
| `batch/recordings.csv` | Batch manifest listing the recordings above |
| `batch/*.json` | Channel configurations |
| `batch/windows.csv` | Condition windows for one recording |
| `example_notebook.ipynb` | Analysis, summaries, review and export of the loaded recording |

## Review

Count the flagged breaths of the loaded recording without opening the review:

```bash
resp-metrics-review --demo pressures --review none
```

Use `--review flagged` or `--review all` to open it.

## Batch

```bash
resp-metrics-batch examples/batch/recordings.csv \
  --config examples/batch/analysis.json \
  --output output/batch
```

## Python

```python
from resp_metrics import compute_from_labchart

result = compute_from_labchart(
    "examples/data/labchart_file_vs.example.txt",
    block=1,
    flow_col="Flow",
    flow_unit="L/s",
)

breaths = result["ventilatory"]
columns = ["n_cycle", "BF", "VT", "VTe", "VE"]
print(breaths[columns].head(3).round(2).to_string(index=False))
```

| Breath | Breathing frequency (breaths/min) | Inspired volume (L) | Expired volume (L) | Minute ventilation (L/min) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 16.85 | 0.32 | 0.33 | 5.47 |
| 2 | 16.39 | 0.33 | 0.34 | 5.35 |
| 3 | 17.05 | 0.31 | 0.32 | 5.23 |

## Notebook

```bash
uv pip install jupyterlab
jupyter lab examples/example_notebook.ipynb
```
