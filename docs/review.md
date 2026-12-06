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

1. Select the recording block. In **Cycle review**, choose a breath from the list
   or click the recording overview. Previous and next follow the current filter and
   sort order. Quality flags are advisory.
2. Inspect the synchronized signals. **Display** contains channel switches.
   **Autoscale** restores the full time range and fits each channel to its amplitude.
3. **Cycle measurements** shows ventilation first (with VT/VTe and VE/VE_exp
   paired), followed by inspiratory and expiratory effort (pressure swings, PTP
   and then TTI). The **Pga reference** selector switches between
   `dPga`/`PTPga` and `dPga_corr`/`PTPga_corr` in the cycle and block views.
   Expiratory gastric measures keep their expiratory nadir reference.
   **Additional measurements and references** shows the pressure reference and
   the sample times used for each integral.
4. Accept the cycle, exclude it with a reason, or return it to pending. Use
   **Save review** to persist your decisions. **Reload** restores the saved version.
5. Use **Retained mean ± SD** to inspect the phase-normalized signals across the
   retained cycles. Individual decisions are available in the single-cycle view.
6. Open **Block summary** for ventilation, effort and annotation events. PTP is
   shown first as a rate per minute, with the mean area per cycle directly below.
   Both use the same valid cycles. Coverage gives the contributing cycle count
   and duration. The comparison with all cycles appears after an exclusion.
   **Export retained CSV** downloads the cycle rows for the current block.

The interface uses the package names listed in [the metrics reference](metrics.md).
The `PTPes` tooltip explains its fixed pressure reference. Pass measured maxima
in cmH₂O using `--pdi-max` for `TTIdi` or `--pga-max` for `TTIabd`.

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
