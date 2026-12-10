<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="img/logo-dark.png">
    <img src="img/logo.png" alt="resp_metrics" width="360">
  </picture>
</p>

# resp_metrics

**Breath-by-breath analysis for respiratory physiology research**

[![CI](https://github.com/Neures-1158/resp_metrics/actions/workflows/ci.yml/badge.svg)](https://github.com/Neures-1158/resp_metrics/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![MIT license](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

`resp_metrics` is an open-source Python package built by respiratory physiology
researchers for their own research and shared with the research community.
It turns annotated
ADInstruments LabChart recordings into one row per breath, with measurements of
ventilation, respiratory effort, and, for suitable recordings, ventilator
mechanics. It also measures maximal inspiratory manoeuvres and twitch pressures.

Breath timing comes from the inspiration and expiration markers you place after
reviewing the traces. Every result can be traced back to the marked cycle.
[Automatic markers](docs/metrics.md#automatic-cycle-markers) from flow or
oesophageal pressure are optional and are checked in the review like manual ones.

[Quick start](#quick-start) · [Prepare a recording](#prepare-a-recording) · [Examples](examples/README.md) · [Metric definitions](docs/metrics.md) · [Contribute](#contribute)

![Respiratory flow for one spontaneous breath, with negative flow during inspiration and positive flow during expiration.](img/annotated-breath.png)

*One spontaneous breath. The two `INSPI` markers bound the cycle, and the
`EXPI` marker separates inspiration from expiration.*

## Quick start

There are three ways to use `resp_metrics`. All three run the same
calculations and read the same JSON configuration files.

- **Desktop app (macOS).** Choose a recording, check the channels and review
  the breaths without a terminal.
- **Command line.** Review one recording in the browser, or analyse a whole
  study from a table of recordings.
- **Python.** Call the functions from a script or a Jupyter notebook.

### Desktop app

Download `resp_metrics-<version>-macos-arm64.zip` from the
[latest release](https://github.com/Neures-1158/resp_metrics/releases/latest)
for a Mac with Apple silicon. The app is not signed: open it once, then allow
it under **System Settings › Privacy & Security › Open Anyway**. It opens
LabChart text exports and native `.adicht` files.
[Desktop app guide](docs/desktop.md)

### Install the package

With Python 3.10+, Git, and [uv](https://docs.astral.sh/uv/getting-started/installation/),
clone the repository and install the package.

```bash
git clone https://github.com/Neures-1158/resp_metrics.git
cd resp_metrics
uv venv
uv pip install -e ".[review]"
source .venv/bin/activate
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`. The
`review` extra adds the browser review. Without it, `uv pip install -e .`
provides the Python API and the batch command. To open native `.adicht` files,
install the `desktop` extra instead, which requires Python 3.11 or later.
Installation fetches some
dependencies from GitHub, which is why Git is required.

### Describe your channels

Write the channel names of your recordings once in a JSON file. Every command
and the desktop app read it, and the desktop app can write it for you.

```json
{
  "flow_col": "flow",
  "pes_col": "Pes",
  "pga_col": "Pga"
}
```

[All options](docs/batch.md#configure-your-own-recordings)

### Command line

Review the breaths of one recording in the browser:

```bash
resp-metrics-review recording.adicht --config analysis.json --review flagged
```

`--review flagged` shows the breaths with a quality flag, `--review all` every
breath and `--review none` only prints the counts.
[Review guide](docs/review.md)

Analyse a whole study from a table that lists the recordings, with their
review files when they exist:

```bash
resp-metrics-batch recordings.csv --config analysis.json --output output/batch
```

Each run writes the analysis tables, a summary and a log per recording.
[Batch guide](docs/batch.md)

### Python

```python
from resp_metrics import compute_from_labchart

result = compute_from_labchart(
    "recording.txt", block=None, flow_col="flow", pes_col="Pes",
    output_dir="results",
)
breaths = result["ventilatory"]  # one table per block, one row per breath
```

The Python API reads text exports and, with the `desktop` extra, native
`.adicht` files.
[Working with the results](#working-with-the-results)

### Try it on the example recordings

The repository includes example recordings, a batch configuration
and a notebook. [Examples](examples/README.md)

## What you can measure

- **Ventilatory pattern.** Breath timing, breathing frequency, inspired and expired
  volumes, minute ventilation, and peak flows. For spontaneous breathing, a mouth
  pressure channel adds pressure swing, mean inspiratory pressure, and a
  pressure–time product.
- **Respiratory effort.** Oesophageal, gastric, and transdiaphragmatic pressures
  support pressure swings, pressure–time products, and diaphragm and abdominal
  tension–time indices. Oesophageal pressure and flow support a work-of-breathing
  estimate. [Inputs and definitions](#respiratory-effort-pes--pga--pdi)
- **Maximal manoeuvres and twitches.** In blocks without breathing cycles,
  maximal inspiratory pressure (peak and best 1 s mean) and the pressure swing
  of each twitch located on a stimulation channel.
  [Definitions](docs/metrics.md#mip-and-twitch-pressures)
- **Gas exchange.** Select recorded PetCO2 and SpO2 channels to report values
  per breath and in block summaries. [Definitions](docs/metrics.md#gas-exchange)
- **Ratings.** Read any number of named rating channels, such as visual
  analogue scales entered on a slider connected to the acquisition system, at
  each inspiration onset. [How ratings are sampled](docs/metrics.md#visual-analogue-scales-and-other-ratings)
- **Measurements made outside LabChart.** Summarise a separately sampled time
  series, such as imaging measurements, over each breath with `series_per_cycle`.
  [Definitions](docs/metrics.md#external-measurements-per-cycle)
- **Ventilator mechanics (experimental).** With an airway pressure channel, set
  `mechanically_ventilated=True` to estimate PEEP, peak and plateau pressure,
  driving pressure, compliance, resistance, and mean airway pressure.
  [Requirements and limitations](docs/metrics.md#ventilator-mechanics-experimental)

Block summaries, condition windows and the mean cycle of the retained breaths
are described in [Conditions and average cycles](docs/conditions.md).

### Respiratory effort (Pes / Pga / Pdi)

Supply `pes_col` to enable effort metrics and add `pga_col` for gastric metrics.
Supply `pdi_col` for a recorded Pdi channel or let the package derive Pdi from
`Pga − Pes`. Baseline-referenced pressure metrics use the sample nearest
`INSPI` by default. The [effort metric definitions](docs/metrics.md#respiratory-effort)
give the reference pressures, integration windows, and quality flag.

## Prepare a recording

1. **Mark the breaths.** In LabChart, mark the onset of each inspiration with
   `INSPI` and of each expiration with `EXPI`. A complete cycle needs the next
   `INSPI` marker. During unloaded breathing, inspiration starts when flow
   changes direction. Under inspiratory loading, the effort can start before
   flow does: place `INSPI` at the start of the fall in oesophageal pressure.
   [Example LabChart annotations](img/lc_inspi-expi_comments.png)
2. **Name the blocks.** Add a first comment to each block, such as `vs` or
   `e_40_1`. It becomes the `block_name` column of every output.
3. **Calibrate the channels.** Pressures must be in cmH₂O and volume in litres,
   through a LabChart units conversion or a channel calculation. The analysis
   warns about a pressure declared in volts, and the desktop app refuses it.
4. **Open or export the recording.** Every command opens native `.adicht`
   files when the `desktop` extra is installed. A pressure that LabChart
   converts or derives with a channel calculation, such as a pressure stored in
   volts or a Pdi that is not stored, needs
   [`labchart_formulas`](docs/review.md#channels-calculated-by-labchart).
   Otherwise, set the LabChart time display to **Start from Block** and export
   as text with **Block header** selected. [Export settings](img/lc_signal_export.png)
5. **Give the channel names and the flow sign.** Inspiratory flow is
   **negative for spontaneous breathing** and **positive for mechanical
   ventilation** unless `inspiratory_flow_positive` says otherwise.

Timestamps are in seconds from the first sample of each block. Account for that
offset when comparing the output with a LabChart display that starts at a negative
time. Tab-delimited LabChart text exports can use decimal points or commas.
LabChart text files are read with [labchart_parser](https://github.com/Neures-1158/labchart_txt_parser)
and native files with a fork of [adichtion](https://github.com/Neures-1158/adichtion).

## Organize a study

Keep recordings and results in a study folder outside the software checkout.
The example below uses study-relative paths. Run commands from that folder.

```text
study/
  data/          # Original LabChart recordings or TXT exports
  reviews/       # One review JSON per recording and set of analysis settings
  analysis.json  # Channel names and options shared by every command
  recordings.csv # Optional batch manifest
  output/        # Batch results and exported tables
```

With the `review` extra installed, open the review with the recording and its
settings. Use stable recording identifiers in the review filenames.

```bash
resp-metrics-review data/session01.txt --config analysis.json \
  --review flagged --review-file reviews/session01.review.json
```

Open the local address printed by the command. The review opens one recording
per launch. Use **Save review** to keep the decisions, or export the retained
breaths and their mean cycle as CSV for the current block. For reproducible
bulk output, list the recordings and their review files in the manifest and run
the batch command.
[Review guide](docs/review.md) · [Batch guide](docs/batch.md) · [Desktop app guide](docs/desktop.md)

![Review of the public pressure example, with the block overview, synchronized signals and block summary.](img/dash-review.png)

## Working with the results

`result["cycles"]` contains the marker timestamps. `result["ventilatory"]`
contains the per-breath measurements, with additional `effort` and `ventilator`
tables when requested. Use `block=None` to process all blocks. With
`output_dir="results"`, each analysis writes its CSV tables to a new folder in
`results`, given by `result["run_dir"]`, with `columns.csv` describing every
column and `manifest.json` recording the source file hash, the settings and the
package versions.

For a period summary, calculate breathing frequency and minute ventilation from
the total time and volume of the included breaths.
[Aggregation formulas](docs/metrics.md#summarising-a-period) ·
[Export columns](docs/columns.md) ·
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

> Bachasson, D. *resp_metrics* (Version 0.3.4) [Computer software].
> [github.com/Neures-1158/resp_metrics](https://github.com/Neures-1158/resp_metrics)

## Licence

The `resp_metrics` package is released under the [MIT license](LICENSE). The
prebuilt macOS app bundles [adichtion](https://github.com/Neures-1158/adichtion),
licensed under GPL-3.0-or-later, so the app as a whole is distributed under
that licence.
