---
name: Bug Report
about: Report a wrong result, an error or a crash
title: '[BUG] '
labels: bug
assignees: ''
---

## Description
What went wrong, and which metric, table or command is affected.

## Command or code
The exact command (`resp-metrics-batch`, `resp-metrics-review`) or Python call.

```bash

```

## Configuration
The batch JSON or the options passed to `compute_from_labchart`, including
`insp_label`, `expi_label`, `mechanically_ventilated` and
`inspiratory_flow_positive` if set.

```json

```

## Channels
Channel names and the units declared in the LabChart header for flow, volume,
pressures and any optional channel. Paste the `analysis.diagnostics` section of
`manifest.json` or the `Settings:` lines printed by `resp-metrics-review` if
available.

## Expected and actual result
What you expected, what you obtained, and how you know the expected value.

## Data
Attach a synthetic or anonymised recording that reproduces the problem. Do not
attach participant data.

## Environment
- OS:
- Python version:
- resp_metrics version or commit SHA (`pip show resp_metrics`):
- labchart_parser version:
