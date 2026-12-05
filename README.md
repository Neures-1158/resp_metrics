# resp_metrics

**Breath-by-breath analysis for respiratory physiology research**

[![CI](https://github.com/Neures-1158/resp_metrics/actions/workflows/ci.yml/badge.svg)](https://github.com/Neures-1158/resp_metrics/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![MIT license](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

`resp_metrics` is an open-source Python package built by respiratory physiology
researchers at NEURES for the research community. It turns annotated
ADInstruments LabChart exports into one row per breath, with measurements of
ventilation, respiratory effort, and, for suitable recordings, ventilator mechanics.

Breath timing comes from the inspiration and expiration markers you place after
reviewing the traces. Every result can be traced back to the marked cycle.

[Quick start](#quick-start) · [Example notebook](examples/example_notebook.ipynb) · [Metric definitions](docs/metrics.md) · [Contribute](#contribute)

![Respiratory flow for one spontaneous breath, with negative flow during inspiration and positive flow during expiration.](img/annotated-breath.png)

*One breath from the included recording. The two `INSPI` markers bound the cycle,
and the `EXPI` marker separates inspiration from expiration.*

## Quick start

With Python 3.10+, Git, and [uv](https://docs.astral.sh/uv/getting-started/installation/),
clone the repository to get the package and the example recordings.

```bash
git clone https://github.com/Neures-1158/resp_metrics.git
cd resp_metrics
uv venv
uv pip install .
source .venv/bin/activate
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`.

Run this Python example from the repository root.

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

The [example notebook](examples/example_notebook.ipynb) walks through spontaneous
breathing, loaded breathing with respiratory pressure measurements, and mechanical
ventilation. It plots the traces and markers and shows how to review outliers.

## What you can measure

- **Ventilatory pattern.** Breath timing, breathing frequency, inspired and expired
  volumes, minute ventilation, and peak flows. For spontaneous breathing, a mouth
  pressure channel adds pressure swing, mean inspiratory pressure, and a
  pressure–time product.
- **Respiratory effort.** Oesophageal, gastric, and transdiaphragmatic pressures
  support pressure swings, pressure–time products, and diaphragm and abdominal
  tension–time indices. Oesophageal pressure and flow support a work-of-breathing
  estimate. [Inputs and definitions](#respiratory-effort-pes--pga--pdi)
- **Ventilator mechanics (experimental).** With positive inspiratory flow and an
  airway pressure channel, set `mechanically_ventilated=True` to estimate PEEP,
  peak and plateau pressure, driving pressure, compliance, resistance, and mean
  airway pressure. [Requirements and limitations](docs/metrics.md#ventilator-mechanics-experimental)

### Respiratory effort (Pes / Pga / Pdi)

Supply `pes_col` to enable effort metrics and add `pga_col` for gastric metrics.
Supply `pdi_col` for a recorded Pdi channel or let the package derive Pdi from
`Pga − Pes`. The [effort metric definitions](docs/metrics.md#respiratory-effort)
give the reference pressures, integration windows, and quality flag.

## Export from LabChart

1. Inspect the flow trace and mark the onset of inspiration with `INSPI` and
   the onset of expiration with `EXPI`. A complete cycle needs the next
   `INSPI` marker. [Example LabChart annotations](img/lc_inspi-expi_comments.png)
2. Set the LabChart time display to **Start from Block** and export as text with
   **Block header** selected. [Export settings](img/lc_signal_export.png)
3. In Python, specify the channel names and flow unit. Inspiratory flow is
   **negative for spontaneous breathing** and **positive for mechanical
   ventilation**. Pressure channels must be in cmH₂O and volume in litres.

Timestamps are in seconds from the first sample of each block. Account for that
offset when comparing the output with a LabChart display that starts at a negative
time. LabChart text files are read with [labchart_parser](https://github.com/Neures-1158/labchart_txt_parser).

## Working with the results

`result["cycles"]` contains the marker timestamps. `result["ventilatory"]`
contains the per-breath measurements, with additional `effort` and `ventilator`
tables available when requested. Use `block=None` to process all blocks and
`output_dir="results"` to save a CSV per table and block in a unique execution folder.
The folder is returned as `result["run_dir"]` and includes `manifest.json`.
[Example CSVs](examples/output)

For a period summary, calculate breathing frequency and minute ventilation from
the total time and volume of the included breaths.
[Aggregation formulas](docs/metrics.md#summarising-a-period)

## Contribute

If you use `resp_metrics` in your research, we’d like to hear what you measured
and where the workflow could be clearer. Questions, corrections to metric
definitions, and examples from other protocols are welcome.
[GitHub Issues](https://github.com/Neures-1158/resp_metrics/issues) · [Contributing guide](CONTRIBUTING.md)

Maintained by NEURES (Experimental and Clinical Respiratory Neurophysiology).
The lead maintainer is Damien Bachasson.
[Lab](https://sante.sorbonne-universite.fr/structures-de-recherche/neurophysiologie-respiratoire-experimentale-et-clinique) · [ORCID](https://orcid.org/0000-0001-6335-9916)

## Cite the software

If you use `resp_metrics` in a publication, cite the software repository and
report the commit SHA used for the analysis.

> Bachasson, D. _resp_metrics_ [Computer software].
> [Neures-1158/resp_metrics](https://github.com/Neures-1158/resp_metrics).

Released under the [MIT license](LICENSE).


## Review and summarise an analysis

`result["qc"]` lists annotations to review with LabChart and block-relative
timestamps. `result["qc_summary"]` gives counts per block, including incomplete
cycles and available quality flags. For a multi-block call, these are dictionaries
indexed by block.

```python
from resp_metrics import summarize_cycles

print(result["qc_summary"])
print(summarize_cycles(result["ventilatory"]))
```

Add a `condition` column to selected breaths and use
`summarize_cycles(breaths, by="condition")` for grouped summaries.
Counts, covered durations, BF and VE use the supplied rows. The researcher
chooses exclusions explicitly. [Migration and provenance](docs/migration.md)

## Numerical references

Three cycles from the distributed recordings have independent decimal
calculations using raw samples and the Python standard library.
[Reference calculations](scripts/reference_cycles.py) · [Expected results](docs/references.md)


## Local review proof of concept

Install the optional interface from a checkout and launch an included recording.

```bash
uv pip install -e ".[review]"
resp-metrics-review --demo pressures
```

Open <http://127.0.0.1:8050>. Select a cycle, inspect synchronized signals and
pressure integration windows, and accept or exclude it with a reason. Save the
review to resume it later. The summary updates from the retained cycles.
[Usage and current limits](docs/review.md)


## Experimental protocols and series

Summaries now include expired ventilation, available effort rates per minute,
work estimates per litre and descriptive pressure statistics. Use
`assign_conditions()` for complete breaths inside protocol windows and
`average_cycles()` for phase-normalized means and dispersion.
[Definitions and Python examples](docs/analysis.md)

```bash
resp-metrics-batch examples/batch/recordings.csv --config examples/batch/analysis.json --template-channel Flow --output output/batch
```

[Batch inputs, outputs and replaying saved reviews](docs/batch.md)
