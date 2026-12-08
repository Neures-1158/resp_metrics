# Using version 0.2.0

Flow units are read separately for each block when omitted. If a header has an
unknown or empty unit, supply `flow_unit="L/min"` or another supported unit.
This applies to the distributed mechanical example. An explicit unit overrides
the header with an advisory warning when the conversion differs. The resolved
units are available in `result["analysis"]["units"]`.

A misspelled explicitly requested channel raises an error listing available
columns. The public low-level metric functions retain their existing unit
defaults. Set `mechanically_ventilated=True` on effort calculations for positive
inspiratory raw flow.

With `output_dir`, each invocation creates a distinct folder. Retrieve it with
`result["run_dir"]`, then list its CSV files. The prefix defaults to the source
file stem. A failed write does not publish an execution folder.

`manifest.json` records source SHA-256, versions, calculation parameters,
resolved units and relative output filenames. Keep it alongside the source data.
Compare the source hash before repeating a published analysis. Install the cited
release and use the recorded parameters and dependency versions.

Annotation review events retain raw comments and timestamps. Missing and
multiple expiration markers are listed, together with unpaired expirations and
marker-like comments. Ordinary protocol comments are informational.
The final inspiration without a following onset is counted separately.
The pairing rule uses the first expiration strictly between two inspirations.

`summarize_cycles` reports the number of input rows, valid durations, volume
observations and their covered durations. It includes available quality-flag
counts. Select rows explicitly before summarising to apply an exclusion policy.

The work estimate integrates the baseline-referenced Pes drop against inspired
volume. Changing the flow convention corrects its sign. Chest-wall elastic
recoil correction still requires additional measurements and methodology.


## Pressure references at INSPI

The default baseline window is now zero. Pressure-based effort metrics, airway
PTP and ventilator PEEP use the sample nearest INSPI. This can change numerical
results and which breaths trigger the Pdi quality flag. Existing review JSON
files fingerprint the original analysis settings. Use a new review file with
the new defaults and keep the original file as a record of the previous review.

## Ventilator pressure differences

`dP` now contains only `Pplat − PEEP` and is missing when the plateau is
unavailable. Use `Ppeak_minus_PEEP` for the peak pressure difference.
Replace references to `dP_fallback` with `plateau_missing` when checking which
cycles have a valid peak and PEEP but no plateau.
