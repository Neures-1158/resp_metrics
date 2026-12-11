# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-11

### Added

- Desktop review: **Open recording…** and **Next recording** buttons in the header. Both save the review first. Next recording analyses the next `.txt` or `.adicht` file in the folder, by name, with the same settings, and opens the setup page prefilled with those settings when the analysis fails. The File menu offers the same two actions, and the setup page keeps the previous settings when you open another recording.
- Desktop app: a pressure stored in volts in a native `.adicht` recording is converted to cmH₂O with the channel calculation saved in LabChart, with no configuration to load. The setup page lists these channels before the review opens. A channel already named in `labchart_formulas` keeps its specification.
- MIP and twitch window: each twitch plot shows the stimulation channel on a second axis, with the detection threshold.
- Desktop app: the Dock shows the resp_metrics icon when the app is started from Python.
- Desktop app: MIP and twitches open in the main window instead of a second one. The header leads back to the settings (**← Settings**), to the breathing review of the same recording (**Review breathing**) and to the next recording (**Next recording**, which measures MIP and twitches again). The breathing review gains a **MIP and twitches** button.
- MIP and twitches: each item can be excluded with a reason. Decisions are saved in `reviews/<name>.maneuvers.json` and exported in the CSVs as `excluded` and `reason`. A summary gives the best 1 s MIP and the mean ± SD twitch amplitudes over the retained items. **View** jumps from a table row to its traces, and **↑ Table** returns. Pmo is drawn dark and thick on the MIP traces.
- Twitches: `intensity_pct`, the stimulation intensity read from the block comments (`r_stim_90_1` or `90%`, set by `intensity_pattern`). The desktop app draws a recruitment curve of the retained twitches, with the change from one intensity to the next.
- MIP and twitches: `condition`, the block name without its trailing numbers (`r_stim_90_1` → `r_stim`). The desktop summary gives the best 1 s MIP per condition and the mean ± SD twitch amplitude per condition and intensity.
- Twitch kinetics for each pressure: latency, contraction time, half-relaxation time, maximal rates of rise and relaxation (cmH₂O/ms and %/ms), and `Pga_Pes_tw`. The desktop page lists them for the main pressure and marks onset, peak and half-relaxation on the traces.

### Fixed

- Desktop setup page: options without a field, such as `labchart_formulas`, are kept when a configuration is loaded. MIP and twitch measurement now applies `labchart_formulas`.

## [0.3.4] - 2026-12-09

### Added

- Project logo and app icon in the line-icon style of the author's other research apps: SVG masters and PNG exports in `img/` (`logo.svg`, `logo-dark.svg`, `logo-mark.svg`), a favicon and header mark for the review app, and a macOS app icon (`packaging/macos/resp_metrics.icns`) used by `packaging/macos/build_app.sh`. Regenerate with `python scripts/make_logo.py`.

### Changed

- The setup window, the review and the MIP and twitches page share one style: warm neutral background, one blue accent, Inter, and orange for flagged cycles and warnings. Channel traces keep their colours, now also on the MIP and twitches page.

## [0.3.3] - 2026-12-09

### Changed

- The `desktop` extra pins adichtion 1.2.0 with the fix for records that leave channel slots inactive, in place of a fork commit based on 1.1.0. Native recordings read the same samples.
- The desktop setup window uses the review's colours and typeface, and each channel shows its trace colour in the setup and in the review's signal list.

## [0.3.2] - 2026-12-09

### Fixed

- Automatic cycle detection from Pes (`cycle_source="pes"`) no longer runs out of memory on long recordings, which closed the macOS app. Its running percentiles are now evaluated on a coarser grid; detected onsets are unchanged on the test signals.

## [0.3.1] - 2026-12-09

### Added

- Add `labchart_formulas` to recompute channels that a native `.adicht`
  recording displays through a LabChart channel calculation, such as a
  pressure stored in volts or a Pdi that is not stored. The expressions come
  from the recording settings (arithmetic and `Lowpass`, the latter
  approximated by a zero-phase filter). When a channel holds both an active
  units conversion and a formula, the analysis asks for `"source": "stored"`
  or `"formula"`. The analysis records the source of every channel per
  block. Available in `compute_from_labchart`, `compute_maneuvers`, the
  review and the batch JSON. See
  [Channels calculated by LabChart](docs/review.md#channels-calculated-by-labchart).
- `compute_from_labchart` reads a native `.adicht` path in memory when the
  adichtion library is installed.

### Fixed

- Keep a comment that LabChart placed at the very end of a native block, one
  tick after its last sample, on the block's last row. The in-memory reader of
  0.3.0 dropped it, so the block lost its name and MIP blocks named that way
  were not measured.
- Accept a pressure recomputed by `labchart_formulas` in the desktop app,
  which refused it as stored in volts.

## [0.3.0] - 2026-12-08

### Changed

- Add `cycle_source` to place INSPI and EXPI automatically, from flow zero
  crossings (`"flow"`, for unloaded breathing) or from the onset of the
  fall and rise of Pes (`"pes"`, the start of the inspiratory effort, for
  loaded breathing). Detected markers replace the cycle comments and are
  checked in the review. Also available in the app setup and in the JSON
  options of the command-line tools.
- Add `compute_maneuvers` to measure MIP (peak and best 1 s mean) and
  twitch pressure swings, with twitches located on the stimulation channel.
  The desktop app shows them with their traces and saves them as CSV.
- Export the mean cycle of the retained breaths as CSV from the review, and
  name each block in the block menu by its first comment.
- Read `.adicht` files in memory when the adichtion library is installed,
  without writing and parsing a text export (5 s instead of 26 s for a
  1 GB export). The analysis records `reader: in-memory`.
- Name each block in the outputs by its first comment that is not a cycle
  marker (`vs`, `e_40_1`…) unless `block_names` is given. MIP and twitch
  tables use the same `block_name` column and show the pre-stimulation
  baselines.
- Add `flow_lowpass_hz`, an optional zero-phase low-pass on the flow,
  recorded in the parameters. The review draws the raw flow in grey behind
  the filtered one, and the desktop setup has a field for it.
- Show the whole block of the selected channels when no cycle is selected,
  for blocks without breaths such as MIP or stimulations.
- Read a channel's unit from the `Range` header line when `UnitName` is empty
  or `*` and the range is in a physical unit, for unit checks, the flow unit
  and the desktop channel menus. Ranges in volts are ignored. The diagnostics
  record the header line used.

- Install the review extra in the README quick start, explain how to open the
  example notebook, and explain the demo requirement when `--demo` runs from an
  installed package without the example recordings.

- Accept any number of named rating channels, such as visual analogue scales,
  with `rating_cols={name: channel}` in the API and batch JSON and
  `--rating NAME=CHANNEL` in the review CLI. Each name becomes an output column
  summarised with count, mean and median, and described in `columns.csv`.
  `summarize_cycles` takes the names with `ratings=`. `vas_s_col` and
  `vas_a_col` are deprecated in favour of `rating_cols`.
- Explain how rating channels are recorded, sampled and calibrated.

- Name default review files after the recording stem, the source hash and the
  analysis fingerprint so that different recordings or settings no longer
  share a file. Reviews saved under the earlier name are reported at launch.

- Accept the batch JSON configuration in the review CLI with a repeatable
  `--config`. Files apply in order and command-line options take precedence.
  Unknown option keys are rejected in both commands with the accepted list.

- Stop the review CLI with the marker counts and rejection reasons when no
  complete cycle is found, instead of opening an empty review.

- Align pre-commit hooks with the Black, isort and Ruff checks run in CI, check
  the command-line entry points in the CI build job, and ask for the command,
  configuration and channel units in bug reports.
- Document condition windows and average cycles in `docs/conditions.md`, link
  the numerical references and split the migration guide by version.

- Check declared channel units and the inspiratory flow sign in every analysis.
  Units the package does not convert raise an error, unknown units and an
  inverted flow convention raise a warning, and all results are stored in the
  manifest. The batch log gains a `warnings` column and the review CLI prints
  the effective settings at launch.

- Accept custom inspiration and expiration comment labels in the review CLI with
  `--insp-label` and `--expi-label`.

- Mark batch records without any complete cycle as `empty` rather than
  `success`, log marker counts and rejection reasons for every record, and exit
  with status 1 when a record is empty.

- Link the runnable CLI example and show how to configure optional gas exchange
  and VAS channels for batch analysis.

- Accept decimal points and commas in tab-delimited LabChart text exports.

- Show `VT_Ti` in Dash cycle review and its mean in block summaries.

- Allow the recorded inspiratory flow sign to be set independently of mechanical
  ventilation in the analysis API and review CLI.
- Reserve `dP` for `Pplat − PEEP`, export `Ppeak_minus_PEEP` separately, and
  replace `dP_fallback` with `plateau_missing`.

- Document terminal-only quality checks, Dash review modes, and batch CSV export
  in the README.

- Streamline the example notebook around one recording, from breath-by-breath
  analysis and a flow-based block summary to Dash review and CSV export.

- Default pressure references to the sample nearest INSPI (zero baseline window)
  for effort, airway PTP and ventilator PEEP.
- Organize Dash into synchronized cycle review and block summary panels. Show
  cycle boundaries and quality flags in the overview, with flag explanations
  and metric definitions.
- Report flagged cycle counts in the terminal and offer terminal-only,
  flagged-only and full review modes. Support keyboard navigation and decisions,
  automatic advancement through flagged cycles and bulk acceptance of pending
  cycles in the current block.
- Show both inspiratory Pga references and label average PTP per breath
  `_perbreath` alongside the rate per minute, using the same valid cycles.
  Allow measured Pdi and Pga maxima for tension–time indices.
- Include the source filename in review JSON and place the retained
  breath-by-breath CSV export with cycle review.
- Document the study folder workflow and generate example CSVs from the notebook.

### Removed

- Remove the unused `labchart_file_negTime.txt` example recording.

### Fixed

- The review Autoscale button resets X zoom as well as channel amplitudes,
  for both single-cycle and mean-cycle views.

### Added

- `series_per_cycle(cycles, times, values, name=...)` summarises an external
  time series sampled independently of LabChart (for example imaging measurements
  placed on block time) over each respiratory cycle: sample count, maximum and
  mean over the cycle, minimum over expiration, swing (maximum minus
  expiratory minimum) and the sample nearest to inspiration onset.
- Warn when a pressure channel's 1st–99th percentile spread is below 0.05,
  implausible in cmH₂O, which usually means an uncalibrated channel in volts.

- Add a setup screen to the desktop app. It lists the channels stored in the
  recording with their units, preselects likely channels, shows the most
  frequent comments for the marker labels, accepts ratings, breathing mode and
  maximum pressures, loads and saves batch JSON configurations, and lists unit
  and flow sign warnings before the review opens.
- Read native recording metadata without exporting samples, and convert only
  the selected channels of a native recording.
- Reuse the parsed LabChart file when a review reads the same file twice.

- Add a prototype macOS desktop app. `resp-metrics-desktop` and the bundled
  `resp_metrics.app` open a recording and an optional batch JSON configuration
  from file dialogs and show the cycle review in a native window. The `desktop`
  extra installs pywebview and adichtion, and `packaging/macos/build_app.sh`
  builds the app with PyInstaller and the bundled converter. The converter
  comes from the Neures-1158 fork of adichtion, which reads LabChart records
  with disabled channel slots.
- Find adichtion in `~/.local/bin` and Homebrew folders when it is not on
  `PATH`, or run it as a Python module when it is installed in the same
  environment.

- Write `columns.csv` with the unit, definition, window and aggregation of every
  exported column next to each analysis and batch output, and document the
  columns in `docs/columns.md`, generated from `resp_metrics.columns`.

- Add optional VAS S and VAS A measurements at INSPI to cycle metrics and summaries.

- Support recorded PetCO2 and SpO2 channels in cycle metrics, CSV exports,
  batch summaries and Dash review.

- Show how to launch Dash and replay saved review decisions in the example notebook.

- Add a reproducible screenshot of the Dash demo to the README.

- Open native LabChart `.adicht` recordings in Dash via an optional local
  `adichtion` executable, with channel unit checks and source provenance.
- Expired minute ventilation and inspired/expired volume comparison per cycle.
- Per-condition effort summaries with metric-specific counts and covered durations.
- Explicit protocol windows and phase-normalized waveforms with mean, SD and counts.
- Batch CLI for participant/session tables, per-record settings, replayed reviews,
  isolated exports, optional templates and failure logs.
- Mean-cycle and expanded physiological summary views in the Dash interface.
- Optional local Dash + Plotly review proof of concept (`resp_metrics[review]`).
  Inspect synchronized full-resolution cycle traces, browse quality flags,
  record acceptance or motivated exclusions, compare duration-weighted summaries,
  and export retained cycles. Saved reviews verify source and analysis fingerprints
  and detect conflicting saves from other browser tabs.
- Optional `details` output dictionary on `effort_from_cycles()` exposes the
  exact sample indices and pressure references used by the computation.



## [0.2.0] - 2026-12-05

### Added

- Timestamped annotation review tables and per-block quality counts.
- Duration-weighted summaries of researcher-selected cycles and conditions.
- Isolated execution folders with SHA-256 provenance manifests.
- Independently calculated public reference cycles and integration regressions.
- Research-community README, metric reference, migration guide and CITATION.cff.

### Fixed

- Read flow units from each block header when omitted and validate explicit channels.
- Preserve mechanical flow polarity without airway pressure and for WOB.
- Include dP_fallback in the dedicated ventilator output.

### Changed

- CSV exports now live inside result["run_dir"].
- Pin labchart_parser to commit 20105c15bfa708858f7a5321f4e237fa06c4faa1.



### Added

- `VTe` column (expired volume, L, integrated from flow between `t_expi` and
  `t_next_inspi`) in `ventilatory_from_cycles()` and
  `mechanical_from_cycles()`. `VT`, `VT_Ti` and `VE` are unchanged.
- New `resp_metrics.effort` module with `effort_from_cycles()`, computing
  per-cycle indices of inspiratory effort from oesophageal, gastric and
  transdiaphragmatic pressures: `dPes`, `dPga`, `dPdi`, `WOB`, `PTPes`,
  `PTPga`, `PTPdi`, `PTPdi_PTPes` and `TTIdi`, plus `dPga_corr` and
  `PTPga_corr`, which reference the gastric swing to the Pga nadir rather than
  the end-expiratory baseline (see README "Limitations"). Definitions follow the ATS/ERS
  Statement on Respiratory Muscle Testing (2002) and the ERS statement on
  respiratory muscle testing at rest and during exercise (Laveneziana et al.,
  2019). `Pdi` is read from `pdi_col` when given, otherwise derived as
  `Pga - Pes`.
- `compute_from_labchart()` accepts `pga_col`, `pdi_col` and `pdi_max`.
  Providing `pes_col` merges the effort columns into the `ventilatory` table,
  adds an `effort` key to the returned dict, and writes an
  `<prefix>_effort_block<N>.csv` when `output_dir` is set.
- `VT_Ti` (mean inspiratory flow, L/s) and `Ti_Ttot` (inspiratory duty cycle)
  in both `ventilatory_from_cycles()` and `mechanical_from_cycles()`.
- `dPmo` (baseline-referenced inspiratory swing) and `Pmo_mean` (absolute mean
  inspiratory pressure) in `ventilatory_from_cycles()`, both from
  `pressure_col`.
- Expiratory effort in `effort_from_cycles()`: `dPga_exp`, `PTPga_exp` and
  `TTIabd`. Pga is referenced to its nadir early in expiration, the relaxed
  abdominal level, and integrated from that instant to `t_next_inspi`;
  neither boundary of the window is a resting instant. `TTIabd` needs the new
  `pga_max` argument, also exposed on `compute_from_labchart()`.
- `pes_artifact`, a per-cycle quality flag on the oesophageal channel, raised
  when end-expiratory `Pdi` falls below the new `pdi_ee_min` threshold. It is
  advisory: nothing is masked or dropped.
- `Pes_ee`, the end-expiratory oesophageal pressure, in `effort_from_cycles()`.
  Reported as an absolute value; an indirect marker of operating lung volume.
- `convert_flow_unit()` accepts `mL/s` and `mL/min` (and their spelling
  variants) in addition to `L/s` and `L/min`.
- `dP_fallback` column in `mechanical_from_cycles()`, `True` when `dP` falls
  back to `Ppeak - PEEP` because no plateau was found.
- Pre-commit configuration.
- Contributor Covenant Code of Conduct.

### Fixed

- Fixed cycle pairing logic: EXPI is now required to fall strictly between two
  consecutive INSPI markers; cycles with invalid timing (e.g. t_expi ≤ t_inspi)
  are skipped rather than producing wrong metrics.
- `nearest_idx` now raises a clear `ValueError` when passed an empty array
  instead of a cryptic NumPy error.
- Fixed fragile `n_cycle` row lookup in `ventilatory_from_cycles` to use the
  loop variable directly rather than re-indexing the DataFrame.

### Changed

- `WOB` moved from `ventilatory_from_cycles()` to `effort_from_cycles()`, and
  `ventilatory_from_cycles()` no longer takes `pes_col`. `WOB` still appears
  in the `ventilatory` table of `compute_from_labchart()` when `pes_col` is
  given, so the high-level API is unchanged.
- Aligned project tooling and documentation with `labchart_txt_parser`.
- Raised Python support floor to 3.10.
- Installation and development setup instructions use `uv`.
- Added blocking Black, isort, Ruff, and package build checks to CI.
- Switched package `__version__` to `importlib.metadata`.
- `compute_from_labchart` now accepts `os.PathLike[str]` for the `path`
  argument (in addition to `str`), matching `LabChartFile.from_file`.
- Trapezoidal integration uses `numpy.trapezoid` (NumPy ≥ 2.0) with automatic
  fallback to `numpy.trapz` for older NumPy versions.
- Added module-level `__all__` to each source module for consistent public API
  declarations.
- Added `Raises` sections to `ventilatory_from_cycles` and
  `mechanical_from_cycles` docstrings.
- The negative-VT warning of `ventilatory_from_cycles()` names the actual
  `volume_col` instead of `VolumeResp`.
- `black`, `isort` and `pre-commit` added to the `dev` extra.
- The example notebook is rewritten as a guided tour for new users: signal
  plots with the `INSPI`/`EXPI` markers, how effort indices are measured on a
  cycle, and the common pitfalls (time offset, BF/VE averaging,
  `pes_artifact`, malformed comments, `dP_fallback`).

## [0.1.0] - 2025-08-25

### Added

- Initial release
- Cycle detection from INSPI/EXPI comments via `cycles_from_comments()`
- Ventilatory metrics for spontaneous breathing via `ventilatory_from_cycles()`:
  - Timing: Ti, Te, Ttot, BF, I:E ratio
  - Volumes: VT, VE, PIF, PEF
  - Work: WOB (requires esophageal pressure), PTP
- Mechanical ventilation metrics via `mechanical_from_cycles()`:
  - Pressures: PEEP, Ppeak, Pplat, dP, MAP
  - Mechanics: Cstat, R (when plateau detected)
- High-level API `compute_from_labchart()` with multi-block support
- Example scripts and Jupyter notebook
