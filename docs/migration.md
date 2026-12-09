# Migration guide

Each section lists the changes that can alter results or break existing code
when upgrading. See the [changelog](../CHANGELOG.md) for the full list.

## From 0.3.0 to 0.3.1

Native `.adicht` recordings whose block names sit at the very end of the
block now keep them. Those blocks change `block_name`, and MIP or twitch
blocks named that way are now measured.

## From 0.2.0 to 0.3.0

### Block names

Without `block_names`, `block_name` is now the first comment of the block that
is not a cycle marker, such as `vs` or `e_40_1`, instead of `Block <n>`. Code
that selects rows by `Block <n>` should use the `block` column.

### Pressure references at INSPI

The default baseline window is zero. Pressure-based effort metrics, airway
PTP and ventilator PEEP use the sample nearest INSPI. This can change numerical
results and which breaths trigger the Pdi quality flag. Existing review JSON
files fingerprint the original analysis settings. Use a new review file with
the new defaults and keep the original file as a record of the previous review.

### Ventilator pressure differences

`dP` contains only `Pplat − PEEP` and is missing when the plateau is
unavailable. Use `Ppeak_minus_PEEP` for the peak pressure difference.
Replace references to `dP_fallback` with `plateau_missing` when checking which
cycles have a valid peak and PEEP but no plateau.

### Default review file names

Without `--review-file`, the review CLI saves to
`output/reviews/<source-stem>-<source-hash>-<analysis-hash>.review.json`. A
review saved under the earlier `<source-stem>.review.json` name is not opened
automatically. The command reports it, and `--review-file` opens it.

### Rating channels

`vas_s_col` and `vas_a_col` still work but raise a `DeprecationWarning`. Replace
them with `rating_cols`, for example
`"rating_cols": {"VAS_S": "VAS S", "VAS_A": "VAS A"}` to keep the existing
column names, or choose descriptive names. The analysis settings then differ,
so a review saved with the old options needs a new review file. In the review
CLI, replace `--vas-s-col` with `--rating VAS_S=CHANNEL`.

### Units from the Range header line

Channels whose `UnitName` is `*` but whose `Range` gives a physical unit now
have that unit checked. A pressure range in mmHg or kPa therefore stops the
analysis, and a flow range such as `L/min` sets the flow unit when `flow_unit`
is omitted. In the second case the recorded analysis settings change, so a
review saved earlier for that recording needs a new review file.

### Batch status and channel checks

A batch record without any complete cycle is logged as `empty` instead of
`success`, and the command exits with status 1. Pressure, PetCO₂, SpO₂ and
volume channels declared in a unit the package does not convert, such as mmHg
for a pressure, stop the analysis with an error. Convert those channels in
LabChart before export. See the
[channel checks](batch.md#channel-unit-and-flow-sign-checks).

## From 0.1.0 to 0.2.0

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
