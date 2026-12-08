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
[Automatic markers](docs/metrics.md#automatic-cycle-markers) from flow or Pes are
optional (`cycle_source`) and should be checked in the review.

[Quick start](#quick-start) · [Command line](#command-line) · [Example notebook](examples/example_notebook.ipynb) · [Metric definitions](docs/metrics.md) · [Contribute](#contribute)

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
uv pip install -e ".[review]"
source .venv/bin/activate
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`. The
`review` extra adds the Dash review interface. Without it, `uv pip install -e .`
provides the Python API and the batch command. Installation fetches the
[LabChart text parser](https://github.com/Neures-1158/labchart_txt_parser)
from GitHub, which is why Git is required.

### Command line

To count flagged breaths in the demo directly in the terminal, run:

```bash
resp-metrics-review --demo pressures --review none
```

This prints the flagged and total breath counts by block. Use `--review flagged`
to open Dash on flagged breaths, or `--review all` for the full review.
Replace `--demo pressures` with a recording path and its channel options to use
your own file. [Review command and options](docs/review.md)

To export analysis tables from the terminal, run the batch command with a
recording manifest. A manifest can list one recording or an entire study.
The batch command is also available with the base installation.

```bash
resp-metrics-batch examples/batch/recordings.csv \
  --config examples/batch/analysis.json \
  --output output/batch
```

Each batch run writes analysis CSVs, a summary and a per-recording log. Include
saved review files in the manifest to apply manual decisions to the results.
[Example manifest](examples/batch/recordings.csv) · [Example JSON configuration](examples/batch/analysis.json) · [Batch configuration guide](docs/batch.md#configure-your-own-recordings)

### Python and Jupyter

For interactive exploration or custom analysis, run this Python example from the
repository root.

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

To open the example notebook, install Jupyter in the same environment with
`uv pip install jupyterlab` and run `jupyter lab examples/example_notebook.ipynb`.
The [example notebook](examples/example_notebook.ipynb) uses one loaded-breathing recording to demonstrate breath-by-breath analysis,
block summaries, visual review in Dash, and CSV export.

## What you can measure

- **Ventilatory pattern.** Breath timing, breathing frequency, inspired and expired
  volumes, minute ventilation, and peak flows. For spontaneous breathing, a mouth
  pressure channel adds pressure swing, mean inspiratory pressure, and a
  pressure–time product.
- **Gas exchange.** Select recorded PetCO2 and SpO2 channels to report values
  per breath and in block summaries. [Definitions](docs/metrics.md#gas-exchange)
- **Ratings.** Read any number of named rating channels, such as visual
  analogue scales entered on a slider connected to the acquisition system, at
  each inspiration onset. [How ratings are sampled](docs/metrics.md#visual-analogue-scales-and-other-ratings)
- **Respiratory effort.** Oesophageal, gastric, and transdiaphragmatic pressures
  support pressure swings, pressure–time products, and diaphragm and abdominal
  tension–time indices. Oesophageal pressure and flow support a work-of-breathing
  estimate. [Inputs and definitions](#respiratory-effort-pes--pga--pdi)
- **Ventilator mechanics (experimental).** With an airway pressure channel, set
  `mechanically_ventilated=True` to estimate PEEP, peak and plateau pressure,
  driving pressure, compliance, resistance, and mean airway pressure. Override
  the default positive inspiratory flow convention with
  `inspiratory_flow_positive=False` if needed.
  [Requirements and limitations](docs/metrics.md#ventilator-mechanics-experimental)

### Respiratory effort (Pes / Pga / Pdi)

Supply `pes_col` to enable effort metrics and add `pga_col` for gastric metrics.
Supply `pdi_col` for a recorded Pdi channel or let the package derive Pdi from
`Pga − Pes`. Baseline-referenced pressure metrics use the sample nearest
`INSPI` by default. The [effort metric definitions](docs/metrics.md#respiratory-effort)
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
time. Tab-delimited LabChart text exports can use decimal points or commas.
LabChart text files are read with [labchart_parser](https://github.com/Neures-1158/labchart_txt_parser).

## Organize a study

Keep recordings and results in a study folder outside the software checkout.
The example below uses study-relative paths. Run commands from that folder.

```text
study/
  data/          # Original LabChart recordings or TXT exports
  reviews/       # One review JSON per recording and set of analysis settings
  recordings.csv # Optional batch manifest
  output/        # Batch results and exported tables
```

With the `review` extra installed, start Dash with the recording and channel
names. Use stable recording identifiers in the review filenames.

```bash
resp-metrics-review data/session01.txt --flow-col flow --pes-col Pes \
  --review flagged --review-file reviews/session01.review.json
```

Open the local address printed by the command. Dash opens one recording per
launch. A new recording is selected by launching the command with its path.
Use **Save review** to persist the decisions, or **Export retained breaths
(CSV)** for a table of the current block. For reproducible bulk output, list the
recordings and their review files in the manifest and run the batch command.
[Dash guide](docs/review.md) · [Batch guide](docs/batch.md) · [macOS desktop app (prototype)](docs/desktop.md)

![Dash review of the public pressure example, with the block overview, synchronized signals and block summary.](img/dash-review.png)

## Working with the results

`result["cycles"]` contains the marker timestamps. `result["ventilatory"]`
contains the per-breath measurements, with additional `effort` and `ventilator`
tables available when requested. Use `block=None` to process all blocks and
`output_dir="results"` to save a CSV per table and block.
The [example notebook](examples/example_notebook.ipynb) exports cycle, ventilation, and effort tables for the loaded-breathing demo.

For a period summary, calculate breathing frequency and minute ventilation from
the total time and volume of the included breaths.
[Aggregation formulas](docs/metrics.md#summarising-a-period) ·
[Export columns](docs/columns.md) ·
[Conditions and average cycles](docs/conditions.md) ·
[Numerical references](docs/references.md) ·
[Migration guide](docs/migration.md)

## Contribute

If you use `resp_metrics` in your research, we’d like to hear what you measured
and where the workflow could be clearer. Questions, corrections to metric
definitions, and examples from other protocols are welcome.
[GitHub Issues](https://github.com/Neures-1158/resp_metrics/issues) · [Contributing guide](CONTRIBUTING.md)

Maintained by NEURES (Experimental and Clinical Respiratory Neurophysiology).
The lead maintainer is Damien Bachasson.
[Lab](https://sante.sorbonne-universite.fr/structures-de-recherche/neurophysiologie-respiratoire-experimentale-et-clinique) · [ORCID](https://orcid.org/0000-0001-6335-9916)

## Cite the software

If you use `resp_metrics` in a publication, cite the software with the version
given in [CITATION.cff](CITATION.cff). For an analysis run from an unreleased
checkout, also report the commit SHA. Each run's `manifest.json` records the
versions used.

> Bachasson, D. _resp_metrics [Computer software].
> [Neures-1158/resp_metrics](https://github.com/Neures-1158/resp_metrics).

Released under the [MIT license](LICENSE).
