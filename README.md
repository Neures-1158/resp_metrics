# Resp Metrics

[![CI](https://github.com/Neures-1158/resp_metrics/actions/workflows/ci.yml/badge.svg)](https://github.com/Neures-1158/resp_metrics/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

Cycle-by-cycle respiratory metrics from ADInstruments LabChart text exports.
`resp_metrics` builds on
[labchart_parser](https://github.com/Neures-1158/labchart_txt_parser).

## Export from LabChart

<img src="img/lc_signal_export.png" width="300" alt="LabChart export dialog">

Set time display to **"Start from Block"** before exporting, and make sure **"Block header"** is ticked.
All output times (`t_inspi`, `t_expi`, ...) are counted from the first sample
of the block, so they are shifted from the LabChart display when the export
starts at a negative time.

Respiratory cycles are read from user-placed `INSPI` and `EXPI` comments. No
automatic breath detection is performed. This is deliberate so signals are
visually inspected before analysis.

<img src="img/lc_inspi-expi_comments.png" width="500" alt="LabChart respiratory cycle comments">

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv venv                      # creates .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
uv pip install git+https://github.com/Neures-1158/resp_metrics.git
```

For development, clone the repository and run `uv pip install -e ".[dev]"`
instead (adds pytest, pytest-cov, ruff, black, isort, pre-commit, build and
twine).

## Quick start

```python
from resp_metrics import compute_from_labchart

result = compute_from_labchart(
    "examples/data/labchart_file_vs.example.txt",
    block=1,
    flow_col="Flow",
    flow_unit="L/s",
    volume_col=None,
    pressure_col="Pressure",
    mechanically_ventilated=False,
)

result["cycles"].head()
result["ventilatory"].head()
```

Lower-level functions are available for custom pipelines:

```python
from labchart_parser import LabChartFile
from resp_metrics import cycles_from_comments, ventilatory_from_cycles

lc = LabChartFile.from_file("data/recording.txt")
cycles = cycles_from_comments(lc.comments, block=1)
metrics = ventilatory_from_cycles(
    lc.get_block_df(1),
    cycles,
    flow_col="Flow",
    flow_unit="L/s",
)
```

See [examples/example_notebook.ipynb](examples/example_notebook.ipynb).

## Metrics

- Spontaneous breathing: inspiration is negative flow.
- Mechanical ventilation: inspiration is positive flow.
- Both modes: `BF`, `VT`, `VTe`, `VT_Ti`, `VE`, `Ti`, `Te`, `Ttot`, `Ti_Ttot`, `IE`,
  `PIF` and `PEF`.
- `VT` is the inspired volume. `VTe` is the expired volume, flow integrated from
  `t_expi` to `t_next_inspi` (never from `volume_col`), for recordings where the
  inspiratory flow is unreliable, e.g. under inspiratory loading. `VT_Ti` and
  `VE` are based on `VT`. A flow zero offset accumulates over the whole
  expiration, so check that `VT` and `VTe` agree on unloaded breathing.
- Spontaneous breathing adds `PTP`, `dPmo` and `Pmo_mean` from `pressure_col`.
- Mechanical ventilation (experimental) adds `PEEP`, `Ppeak`, `Pplat`, `dP`,
  `dP_fallback`, `Cstat`, `R` and `MAP` when signals support them.

### Aggregating rate metrics

`BF` and `VE` are instantaneous per-breath values (`BF = 60 / Ttot`,
`VE = BF × VT`). Averaging them across a block **overestimates** the true
rate, because the mean of reciprocals exceeds the reciprocal of the mean.
Aggregate from the durations instead:

```python
bf = 60 / df["Ttot"].mean()                  # breaths/min over the block
ve = df["VT"].sum() / (df["Ttot"].sum() / 60)  # L/min over the block
```

Cycles are contiguous (`Ttot` runs from one inspiration onset to the next),
so `Ttot.sum()` is the covered duration and both expressions are exact.

The error scales roughly as the squared coefficient of variation of `Ttot`:
about 2% on a regular recording (`CV` ≈ 13%), but 9–16% when breathing is
irregular (`CV` 30–40%). A rolling window over *k* breaths shrinks the bias as
`1/k` but costs *k−1* cycles per block, so it is worth using for smoothing a
trend, not for computing a block mean.

### Respiratory effort (Pes / Pga / Pdi)

Pass `pes_col` (and optionally `pga_col`, `pdi_col`, `pdi_max`, `pga_max`) to
add per-cycle indices of inspiratory and expiratory effort. They are merged
into the `ventilatory` table and also returned as a standalone `effort` table.

| Metric | Definition | Unit |
| --- | --- | --- |
| `Pes_ee` | end-expiratory Pes, absolute (indirect marker of operating lung volume) | cmH2O |
| `dPes` | `Pes_baseline − min(Pes)` | cmH2O |
| `dPga` | `max(Pga) − Pga_baseline` | cmH2O |
| `dPga_corr` | `max(Pga) − Pga[nadir]`, from the nadir to `t_expi` | cmH2O |
| `dPdi` | `max(Pdi) − Pdi_baseline` | cmH2O |
| `WOB` | `∫ (Pes_baseline − Pes) × (−Flow) dt`, work of breathing | J |
| `PTPes` | `∫ (Pes_baseline − Pes) dt` | cmH2O·s·breath⁻¹ |
| `PTPga` | `∫ (Pga − Pga_baseline) dt` | cmH2O·s·breath⁻¹ |
| `PTPga_corr` | `∫ (Pga − Pga[nadir]) dt`, from the nadir to `t_expi` | cmH2O·s·breath⁻¹ |
| `PTPdi` | `∫ (Pdi − Pdi_baseline) dt` | cmH2O·s·breath⁻¹ |
| `PTPdi_PTPes` | `PTPdi / PTPes`, diaphragmatic contribution to the effort | — |
| `TTIdi` | `(mean inspiratory Pdi / Pdi_max) × (Ti / Ttot)` | — |
| `dPga_exp` | `max(Pga) − Pga[nadir]`, from the nadir to `t_next_inspi` | cmH2O |
| `PTPga_exp` | `∫ (Pga − Pga[nadir]) dt`, from the nadir to `t_next_inspi` | cmH2O·s·breath⁻¹ |
| `TTIabd` | `PTPga_exp / (Pga_max × Ttot)` | — |
| `pes_artifact` | quality flag: end-expiratory Pdi below `pdi_ee_min` | boolean |

Two reference conventions coexist, and the split is not inspiratory versus
expiratory:

- **Baseline-referenced** — `dPes`, `dPga`, `dPdi`, `WOB`, `PTPes`, `PTPga`,
  `PTPdi`. Computed over `[t_inspi, t_expi]` and referenced to the median of
  the `baseline_window` preceding inspiration onset (0.2 s by default), i.e.
  the resting end-expiratory level. `Pes_ee` is that baseline itself.
- **Nadir-referenced** — `dPga_corr`, `PTPga_corr`, `dPga_exp`, `PTPga_exp`.
  Computed *from the Pga nadir* to the end of the phase, and referenced to
  Pga at that instant. The nadir is searched over the first `pga_nadir_frac`
  of the phase: `[t_inspi, t_expi]` for the inspiratory pair,
  `[t_expi, t_next_inspi]` for the expiratory pair.

`TTIdi` and `TTIabd` additionally divide by `Ttot`, so they span the whole
cycle. `Pdi` is read from `pdi_col` when given, otherwise derived as
`Pga − Pes`. Definitions follow the
[ATS/ERS Statement on Respiratory Muscle Testing](https://www.atsjournals.org/doi/10.1164/rccm.166.4.518)
(*Am J Respir Crit Care Med* 2002;166:518-624) and the
[ERS statement on respiratory muscle testing at rest and during exercise](https://publications.ersnet.org/content/erj/53/6/1801214)
(Laveneziana et al., *Eur Respir J* 2019;53:1801214).

`baseline_window`, `pga_nadir_frac` and `pdi_ee_min` are arguments of
`effort_from_cycles()`; `compute_from_labchart()` uses their defaults.

```python
from resp_metrics import compute_from_labchart

res = compute_from_labchart(
    "examples/data/labchart_file_pressures.example.txt",
    block=1,
    flow_col="flow",
    flow_unit="L/s",
    volume_col=None,
    pressure_col="Pmo",
    pes_col="Pes",
    pga_col="Pga",
    pdi_col="Pdi",
    pdi_max=97.0,  # cmH2O, measured during a maximal inspiratory manoeuvre
    pga_max=110.0,  # cmH2O, measured during a maximal expiratory manoeuvre
)
res["effort"].head()
```

## Limitations

- `Pplat`, `Cstat`, and `R` require a low-flow inspiratory plateau.
- If `Pplat` is unavailable, `dP = Ppeak - PEEP` is a fallback and
  overestimates true driving pressure.
- `dPmo` (swing) and `Pmo_mean` (mean) come from `pressure_col`. Under
  inspiratory threshold loading that channel carries the applied load, which is
  why they sit with the ventilatory pattern rather than the effort indices.
  `dPmo` is referenced to the pre-inspiratory baseline and is immune to a DC
  offset; `Pmo_mean` is absolute, matching the average inspiratory mouth
  pressure (`PM`) reported by
  [Bird et al.](https://doi.org/10.1016/j.chest.2024.04.026)
  (*Chest* 2024;166:821-834), so comparing it with `PTP`/`Ti` reveals an
  offset on the channel.
- `WOB` requires oesophageal pressure (`pes_col`) and flow; airway pressure is
  not substituted, as it would not represent patient effort.
- `PTPes` is not corrected for chest wall elastic recoil, which would require
  chest wall elastance. It is a practical within-subject index of global
  inspiratory effort, not an absolute measure.
- Gastric metrics are reported twice. When expiratory abdominal muscles are
  recruited, Pga is still elevated at the INSPI marker and falls as they relax
  at the start of inspiration, so the end-expiratory baseline sits above the
  relaxed level and `dPga` / `PTPga` are underestimated — an artifact ATS/ERS
  2002 explicitly flags. `dPga_corr` and `PTPga_corr` reference the Pga nadir
  instead (search window `pga_nadir_frac`, default the first third of the
  phase) and match the uncorrected values when no such recruitment is
  present. `Pes` and `Pdi` are left uncorrected: their swings are an order of
  magnitude larger so the same offset is negligible, and `Pdi` equals
  `Pga − Pes`, whether recorded or derived, so it cannot take an independent
  reference.
- `Pes_ee` is reported as an absolute value, so unlike every other effort
  column it carries any DC offset of the channel. ERS 2019 uses end-expiratory
  Poes to reveal intrinsic PEEP when hyperinflation is suspected, but it is a
  surrogate only — the reference method for end-expiratory lung volume is the
  inspiratory capacity manoeuvre. Read changes across conditions rather than a
  single absolute level.
- `TTIdi` needs `Pdi_max` from a maximal manoeuvre; it cannot be derived from
  tidal breathing and stays `NaN` when not supplied. The diaphragm fatigue
  threshold is a `TTIdi` of 0.15–0.18 (ATS/ERS).
- The expiratory columns (`_exp`) are gastric: ERS 2019 designates Pga as the
  signal of the main expiratory muscles, the abdominals. They reference Pga to
  the nadir over the first `pga_nadir_frac` of expiration — the relaxed
  abdominal level — and integrate from that instant, not from `t_expi`.
  Unlike `dPga`, they have no uncorrected counterpart because neither boundary
  of the expiratory window is a resting instant: at `t_expi` the inspiratory
  effort is still ending (Pes is far below its resting level), and
  end-expiration is the peak of abdominal contraction, which drives the
  pressure-time products negative on most cycles. ATS/ERS 2002 sanctions the
  measurement ("PTP of the expiratory muscles can also be measured") and points
  at this signal ("Examination of the Pga signal during expiration. This
  allows detection of phasic expiratory muscle activity").
- `TTIabd` needs `Pga_max` from a maximal expiratory manoeuvre and stays `NaN`
  otherwise, exactly like `TTIdi` with `Pdi_max`.
- `pes_artifact` flags cycles whose end-expiratory `Pdi` falls below
  `pdi_ee_min` (−5 cmH2O by default). A relaxed subject cannot have a negative
  resting `Pdi`, since `Pga` exceeds `Pes`, so such a value means the `Pes`
  trace is corrupted at that instant — oesophageal peristalsis during a
  swallow being the usual cause. On a flagged cycle every `Pes`- and
  `Pdi`-derived column is unreliable while the gastric columns stay valid.
  Nothing is masked or dropped: values are reported as computed and the flag
  is advisory. It is missing, not `False`, when `Pdi` is unavailable.
- The final cycle in each block is excluded because the next inspiration onset
  is unknown.

## Tests

```bash
pytest
```

## Maintainer

Maintained under [NEURES](https://github.com/Neures-1158). Lead: Damien Bachasson, PhD, HDR ([GitHub](https://github.com/dambach) |
[ORCID](https://orcid.org/0000-0001-6335-9916) |
[Lab](https://sante.sorbonne-universite.fr/structures-de-recherche/neurophysiologie-respiratoire-experimentale-et-clinique)).
Issues and PRs welcome.

MIT licensed. See [LICENSE](LICENSE).
