# Contributing

Issues and PRs welcome.

## Setup

```bash
git clone https://github.com/Neures-1158/resp_metrics.git
cd resp_metrics
uv venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
uv pip install -e ".[dev,review]"
pre-commit install   # optional but recommended
```

Requires [uv](https://docs.astral.sh/uv/) and Python >=3.10.

## Workflow

```bash
pytest
pytest tests/test_ventilatory.py::TestVentilatoryCycleValidation -v
ruff check src/ tests/
black src/ tests/
isort --profile black src/ tests/
```

CI runs tests across Linux/macOS/Windows x Python 3.10-3.12, plus blocking
Black, isort, Ruff, and package build checks.

## Pull requests

- Branch from `main`, keep PRs small.
- Add tests for behavior changes in cycle detection, unit conversion, metric
  formulas, output schemas, or CSV export naming.
- Update [CHANGELOG.md](CHANGELOG.md) under `## [Unreleased]` for
  user-visible changes.
- Keep scientific assumptions explicit. Manual annotations stay the default.
  Automatic cycle markers are opt-in (`cycle_source`), and a change to their
  rules must be checked against manually annotated recordings.
- Pre-commit should pass; CI must be green.

By contributing you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).


## Numerical regression and release

Run `python scripts/reference_cycles.py` to reproduce the independent public
reference calculations. Run `pytest --cov=resp_metrics`, the formatting checks,
and the example notebook before tagging a release. The build job installs the
wheel into a clean environment and checks a public recording.

Check [the migration guide](docs/migration.md) for the changes that can alter
results between versions.
Keep the version in pyproject.toml, CITATION.cff and the README citation aligned for each release.

The `review` extra enables the optional Dash tests and their HTTP callback checks.

## Refresh the README screenshot

Install the `review` extra and Chrome or Chromium, then run this command from
the repository root.

```bash
python scripts/capture_review.py
```

The script opens the public pressure example in an isolated local Dash session
and rewrites `img/dash-review.png` once the curves and summary have rendered.
Pass `--chrome /path/to/chrome` if the executable is outside the standard
locations.
