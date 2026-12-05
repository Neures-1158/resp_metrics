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

Use `--block 1 2` to select blocks, `--mechanically-ventilated` for positive
inspiratory flow, and `--port 8051` to choose another local port.
Channel names and units follow the analysis API. Pressure is in cmH₂O.
The server binds to `127.0.0.1` with local assets.

## Review workflow

1. Select the recording block. Choose a cycle from the table, the cycle selector,
   previous/next buttons, or by clicking the overview trace.
2. Filter the list by quality flags, pending decisions or exclusions. Order by
   volume or Pes swing to inspect outliers. Flags are advisory.
3. Inspect the synchronized channels. The overview keeps extrema within display
   bins. The selected cycle, including neighbouring context, uses original
   samples. Zoom and pan are linked across channels. Autoscale restores the full
   X range of the current view and fits each channel's amplitude after zooming.
4. The grey window and dashed line show the pre-inspiratory reference. Shaded
   pressure areas include both positive and negative contributions over the exact
   integration samples. Switch Pga to phase-nadir mode to inspect corrected
   inspiration and expiratory integration windows. These references come directly
   from `effort_from_cycles(details=...)`.
5. Accept the cycle or exclude it with a reason. Return to pending to remove a
   decision. Pending cycles contribute to the retained summary. Review is scoped
   to entire cycles, including all their measurements.
6. Save the review before closing the tab. Reload saved replaces the current tab's
   decisions. Export retained CSV downloads the selected block's metric rows.

The **Mean ± SD** control plots the phase-normalized average of retained cycles
and updates after exclusions. The expandable effort summary includes expired
ventilation, PTP per minute, work per minute and per litre, and Pes swing statistics.

The summary compares all and retained cycles. BF and VE use the existing
`summarize_cycles` function and report the duration represented by the data.

## Persistence and replay

By default, decisions are saved to `output/reviews/<source-stem>.review.json`
relative to the launching directory. Relaunch the same command with the same
source, channels and options to resume. The JSON file stores decisions and
reasons, cycle boundaries, analysis settings, source SHA-256 and an analysis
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
