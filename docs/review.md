# Local cycle review

This Dash + Plotly proof of concept runs on the researcher's computer and opens
in a browser. Install it from the repository root.

```bash
uv pip install -e ".[review]"
resp-metrics-review --demo pressures
```

Open <http://127.0.0.1:8050>. The other examples are available through
`--demo spontaneous` and `--demo mechanical`. The demos require a repository
checkout containing `examples/data`. An installed wheel can open a supplied file.

```bash
resp-metrics-review recording.txt --flow-col flow --flow-unit L/s \
  --pressure-col Pmo --pes-col Pes --pga-col Pga \
  --review-file output/participant-session.review.json
```

The command reports flagged and total cycle counts by block. Use
`--review none` for counts in the terminal, `--review flagged` to open the
first flagged block with **Flagged only** selected, or `--review all` for
the full review (the default). When no cycles are flagged, `--review flagged`
ends after the terminal report. These options control the review workflow.
Saved decisions can be applied in a separate [batch run](batch.md).

## Reuse the batch configuration

Pass the batch JSON files with `--config` so the review and the batch analyse
the recording with the same settings. Repeat the option to apply the common
file first, then the recording's `options_file`. Options given on the command
line take precedence over both files.

```bash
resp-metrics-review data/session01.txt \
  --config analysis.json --config options/session01.json \
  --review-file reviews/session01.review.json
```

A saved review only replays in a batch run whose settings match the review
exactly. Unknown keys in a JSON file stop the command and list the accepted
options.

Use `--block 1 2` to select blocks, `--mechanically-ventilated` for positive
inspiratory flow by default, and `--port 8051` to choose another local port.
Cycles are built from `INSPI` and `EXPI` comments by default. If your
recordings use other comments, pass them with `--insp-label` and `--expi-label`,
for example `--insp-label I --expi-label E`, or set `insp_label` and
`expi_label` in a [configuration file](#reuse-the-batch-configuration).

Use `--inspiratory-flow positive` or `--inspiratory-flow negative` to override
the recorded flow convention independently of the mechanics mode.
Channel names and units follow the analysis API. Pressure is in cmH₂O.
At launch, the command prints the effective settings, the flow unit used for
each block and any [unit or flow sign warning](batch.md#channel-unit-and-flow-sign-checks).
If no complete cycle is found, it stops and reports the markers read and the
rejection reasons instead of opening an empty review.
Use `--petco2-col PetCO2` and `--spo2-col SpO2` to include calibrated
[gas exchange channels](metrics.md#gas-exchange) in cycle review and block summaries. Use `--rating NAME=CHANNEL`, for example
`--rating dyspnea_intensity="VAS S"`, once per recorded [rating channel such as a VAS](metrics.md#visual-analogue-scales-and-other-ratings).
Ratings appear under **Ratings** in cycle review and block summaries.
The server binds to `127.0.0.1` with local assets.

## Open a native LabChart recording (experimental)

Install the `desktop` extra (Python 3.11 or later). It adds the
[Neures-1158 fork of adichtion](https://github.com/Neures-1158/adichtion),
which also reads recordings with channels sampled at different rates or with
disabled channel slots. Then launch the review with the native file and its
channel names.

```bash
uv pip install -e ".[desktop]"
resp-metrics-review recording.adicht --flow-col flow --pes-col Pes
```

The selected channels are read in memory. With `--adichtion
/path/to/adichtion`, an adichtion executable converts the records to a
temporary TXT instead, removed after loading. The saved review records the
native file SHA-256 and the converter version. Use the same version when
resuming.

Select stored, calibrated channels. The app checks the flow unit in each
selected block, expects pressures in cmH₂O and an optional volume channel in
litres. Omit `--flow-unit` to use the stored unit. The converter may align
channels with differing sample rates by interpolation. For unavailable
calibration or grouped respiratory markers, use a LabChart TXT export. Check
agreement against a matching LabChart TXT before using native imports for
quantitative research.

### Channels calculated by LabChart

A recording can store a pressure in volts and display it in cmH₂O through a
LabChart channel calculation, or not store a derived channel such as Pdi at
all. The option `labchart_formulas` recomputes the named channels from the
expressions kept in the recording settings. It is read in memory only, so it
needs the adichtion library rather than an `--adichtion` executable. Give it
in the JSON configuration (`--config`), also accepted by the batch and by
`compute_from_labchart` and `compute_maneuvers`:

```json
{
  "labchart_formulas": {
    "Pmo": {"unit": "cmH2O", "source": "formula"},
    "Pes": "cmH2O",
    "Pga": "cmH2O",
    "Pdi": "cmH2O"
  }
}
```

A channel given by its unit uses whichever the recording holds: LabChart's
units conversion to that unit, or the last expression of the channel. When it
holds both, the analysis stops and lists those channels, because the recording
does not say which one LabChart shows. Some recordings show the expression,
such as an offset `Ch5 - 0.9` on a pressure already in cmH₂O, while others keep
an expression copied from another recording that LabChart does not apply.
Compare one block with a LabChart export, then give each of these channels
`"source": "stored"` or `"source": "formula"`. The choice can differ between
channels of one recording.

In an expression, `ChN` is the displayed value of channel N. When a channel
refers to itself, `ChN` is its stored value, in the converted unit when the
units conversion is on and in volts otherwise. Supported are numbers,
`+ - * /` and `Lowpass(x, cutoff)`.

`Lowpass` is approximated by a zero-phase second-order filter. In 28
recordings compared with LabChart exports of the same blocks, the recomputed
channels matched exactly, except channels with `Lowpass`, which differed by
about 0.015 cmH₂O inside a block and by up to 0.3 cmH₂O in its first half
second and last second.
The analysis records the option in its parameters and the source of every
channel per block under `computed_channels` in the manifest.

## Review workflow

1. Select the recording block. In **Cycle review**, choose a breath from the list
   or click the block overview above the signals. Select **Flagged only** to review
   cycles with a quality flag. The filter and sort controls are above the overview. Previous and next follow the current filter and
   sort order. Quality flags are advisory.
2. Inspect the synchronized signals. **Display** contains channel switches.
   **Autoscale** restores the full time range and fits each channel to its amplitude.
3. **Cycle measurements** shows ventilation first (with VT/VTe and VE/VE_exp
   paired), followed by inspiratory and expiratory effort (pressure swings, PTP
   and then TTI). The cycle and block views show both
   `dPga`/`PTPga` and `dPga_corr`/`PTPga_corr`.
   The default pressure reference is the sample nearest INSPI. Nadir-based
   gastric measures use the nadir of the corresponding phase.
   **Additional measurements and references** shows the pressure reference and
   the sample times used for each integral.
4. Use **Accept** or **Return to pending** above the signals. To exclude a cycle,
   open **Exclude**, enter a reason and select **Confirm exclusion**. With **Flagged only** active, accepting or excluding
   a cycle opens the next flagged cycle in the current sort order, if
   there is one. Use the left and right arrow keys to navigate when focus is
   outside a field or menu. **A** accepts the cycle. **E** opens the reason field,
   where **Enter** confirms the exclusion.
   **Accept all pending** in **Block summary** accepts all pending cycles in
   the current block, including flagged cycles. **Save review** persists your decisions. **Reload** restores the saved version.
5. Use **Retained mean ± SD** to inspect the phase-normalized signals across the
   retained cycles. Individual decisions are available in the single-cycle view.
6. Open **Block summary** for ventilation, effort and annotation events. PTP is
   shown first as a rate per minute, with the mean area per breath (`_perbreath`) directly below.
   Both use the same valid cycles. Coverage gives the contributing cycle count
   and duration. The comparison with all cycles appears after an exclusion.
   **Export retained breaths (CSV)** in **Cycle review** downloads one row per retained cycle in the current block.

The interface uses the package names listed in [the metrics reference](metrics.md).
The `PTPes` tooltip explains its fixed pressure reference. Pass measured maxima
in cmH₂O using `--pdi-max` for `TTIdi` or `--pga-max` for `TTIabd`.

## Persistence and replay

By default, decisions are saved to
`output/reviews/<source-stem>-<source-hash>-<analysis-hash>.review.json`
relative to the launching directory. The two 8-character hashes identify the
recording content and the analysis settings, so recordings with the same name
in different folders, or the same recording analysed with different settings,
get separate files. Relaunch the same command with the same source, channels
and options to resume. Pass `--review-file` to choose the path or to open an
existing review explicitly. A review saved under the earlier
`<source-stem>.review.json` name is reported at launch and opens with
`--review-file`. The JSON file stores decisions and
reasons, cycle boundaries, analysis settings, source filename, source SHA-256 and an analysis
fingerprint. Changed source data, settings or markers cause a mismatch error.
Use a separate review file for a different analysis.

Each browser tab has its own unsaved state. Saving replaces the file atomically.
A conflicting save is rejected if the file changed since the tab loaded it.
Reload the saved review before applying further decisions. The JSON and selected
CSV can be carried into an analysis script.

```python
from resp_metrics.review_data import ReviewData
from resp_metrics import summarize_cycles

data = ReviewData("recording.txt", flow_col="flow", pes_col="Pes", pga_col="Pga")
state = data.load("output/participant-session.review.json")
retained = data.selected(1, state["decisions"])
summary = summarize_cycles(retained)
```

Supply the same options used during review to reproduce its fingerprint.

## Proof-of-concept limits

The interface loads one source recording per launch, keeping its parsed signals
in memory. Switching files is done by relaunching the command. Marker placement
is performed in LabChart. The pressure overlays cover Pes/Pga/Pdi effort
references. Ventilator plateau and airway-pressure integration overlays remain
future work. The POC is intended for a local single-process server.

The unit and integration tests exercise the included recordings, exact overlay
windows, fingerprint validation, save conflicts, selection and Dash callback
endpoints. Performance on longer recordings needs measurement on those files.
