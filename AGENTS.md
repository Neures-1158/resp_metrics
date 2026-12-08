# resp_metrics

`resp_metrics` is a Python research package for auditable breath-by-breath analysis. Use [CONTRIBUTING.md](CONTRIBUTING.md) for setup and contributor checks.

## Scientific conventions

- Build cycles from user-placed `INSPI` and `EXPI` annotations. A complete cycle has an `EXPI` strictly between two consecutive `INSPI` markers.
- Preserve the flow convention: inspiration is negative during spontaneous breathing and positive during mechanical ventilation. Use `NaN` for physiologically unavailable metrics where the API represents them as missing.
- When changing a metric, check its physiological definition, units, sign, reference value and calculation window against [docs/metrics.md](docs/metrics.md). Keep the implementation, documentation and numerical tests aligned. For pressure–time products, check the pressure reference, integration bounds and any per-minute normalization explicitly.

## Verification

- Run the relevant tests with `pytest` from the repository root. For Python changes, use `ruff check src/ tests/`, `black --check src/ tests/` and `isort --check-only --profile black src/ tests/`.
- For a change to a calculation, use synthetic signals with independently known expected values. Check the end-to-end workflow on a LabChart example when it is affected.
- For numerical changes covered by the public reference cases, run `python scripts/reference_cycles.py`. Use [the example notebook](examples/example_notebook.ipynb) to verify changes that affect the documented analysis workflow.
- For public API or CSV export changes, verify the output schema and the examples that consume it.
- Record user-visible changes under `Unreleased` in [CHANGELOG.md](CHANGELOG.md).
