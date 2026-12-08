"""Channel unit and flow sign checks recorded with each analysis."""

from __future__ import annotations

import numpy as np

# Expected unit, then units of the same quantity that the package does not convert.
_EXPECTED = {
    "volume_col": ("l", {"ml"}),
    "pressure_col": ("cmh2o", {"mmhg", "kpa", "pa", "hpa", "mbar"}),
    "pes_col": ("cmh2o", {"mmhg", "kpa", "pa", "hpa", "mbar"}),
    "pga_col": ("cmh2o", {"mmhg", "kpa", "pa", "hpa", "mbar"}),
    "pdi_col": ("cmh2o", {"mmhg", "kpa", "pa", "hpa", "mbar"}),
    "petco2_col": ("mmhg", {"kpa", "%"}),
    "spo2_col": ("%", {"fraction"}),
}
_UNDECLARED = {"", "*"}


def _normalize(unit):
    return unit.strip().lower().replace(" ", "").replace("₂", "2")


def check_channel_units(block, channels, titles, units, sources=None):
    """Return unit diagnostics and raise for units the metrics cannot use.

    ``channels`` maps option names such as ``pes_col`` to channel titles.
    An undeclared unit is accepted as the expected one. An unknown unit is
    reported as suspect. ``sources`` gives the header field of each unit.
    """
    diagnostics, errors = [], []
    for option, title in channels.items():
        if title is None or option not in _EXPECTED:
            continue
        expected, incompatible = _EXPECTED[option]
        position = titles.index(title) if title in titles else None
        declared = (
            units[position]
            if position is not None and len(titles) == len(units)
            else ""
        )
        source = (
            sources[position]
            if sources and position is not None and position < len(sources)
            else "UnitName"
        )
        unit = _normalize(declared)
        if unit in _UNDECLARED:
            level = "undeclared"
        elif unit == expected:
            level = "ok"
        elif unit in incompatible:
            level = "incompatible"
        else:
            level = "suspect"
        item = dict(
            block=block,
            option=option,
            channel=title,
            declared=declared.strip(),
            declared_from=source if declared.strip() else "",
            expected=expected,
            level=level,
        )
        diagnostics.append(item)
        if level == "incompatible":
            errors.append(
                f"Block {block}: {option} {title!r} is declared in "
                f"{declared.strip()!r}; convert it to {expected} before analysis"
            )
    if errors:
        raise ValueError("; ".join(errors))
    return diagnostics


def check_flow_sign(block, frame, cycles, flow_col, inspiratory_positive):
    """Compare the mean flow sign of each inspiration with the convention."""
    time = frame["time_block"].to_numpy(dtype=float)
    flow = frame[flow_col].to_numpy(dtype=float)
    expected = 1.0 if inspiratory_positive else -1.0
    signs = []
    for start, end in cycles[["t_inspi", "t_expi"]].to_numpy(dtype=float):
        values = flow[(time >= start) & (time < end)]
        values = values[np.isfinite(values)]
        if values.size:
            mean = values.mean()
            if mean:
                signs.append(np.sign(mean))
    n_opposite = int(sum(sign != expected for sign in signs))
    level = (
        "unchecked" if not signs else "suspect" if n_opposite > len(signs) / 2 else "ok"
    )
    return dict(
        block=block,
        inspiratory_flow="positive" if inspiratory_positive else "negative",
        n_checked=len(signs),
        n_opposite=n_opposite,
        level=level,
    )


# Below this 1st-99th percentile spread, a pressure is unlikely to be in cmH2O.
_MIN_PRESSURE_SPREAD = 0.05
_PRESSURES = ("pressure_col", "pes_col", "pga_col", "pdi_col")


def check_pressure_amplitude(block, frame, channels):
    """Flag pressure channels whose spread is implausibly small for cmH2O."""
    checks = []
    for option in _PRESSURES:
        title = channels.get(option)
        if title is None or title not in frame:
            continue
        values = frame[title].to_numpy(dtype=float)
        values = values[np.isfinite(values)]
        if not values.size:
            continue
        low, high = np.percentile(values, [1, 99])
        spread = float(high - low)
        checks.append(
            dict(
                block=block,
                option=option,
                channel=title,
                spread=spread,
                level="suspect" if spread < _MIN_PRESSURE_SPREAD else "ok",
            )
        )
    return checks


def describe(diagnostics):
    """Return one readable line per suspect unit or flow sign."""
    lines = [
        f"Block {item['block']}: {item['option']} {item['channel']!r} declared "
        f"in {item['declared']!r}, expected {item['expected']}"
        for item in diagnostics.get("channel_units", [])
        if item["level"] == "suspect"
    ]
    lines += [
        f"Block {item['block']}: {item['option']} {item['channel']!r} spans only "
        f"{item['spread']:.3g} between its 1st and 99th percentiles, implausible "
        "in cmH2O; check its calibration"
        for item in diagnostics.get("pressure_amplitude", [])
        if item["level"] == "suspect"
    ]
    lines += [
        f"Block {item['block']}: mean flow opposes the {item['inspiratory_flow']} "
        f"inspiratory convention in {item['n_opposite']}/{item['n_checked']} "
        "inspirations"
        for item in diagnostics.get("flow_sign", [])
        if item["level"] == "suspect"
    ]
    return lines


QC_COUNTS = (
    "n_inspi",
    "n_expi",
    "missing_expiration",
    "multiple_expirations",
    "unpaired_expiration",
    "incomplete_final_inspiration",
    "marker_like_comment",
    "other_comment",
)


def marker_counts(qc_summaries):
    """Sum marker and rejection counts over per-block QC summaries."""
    return {
        key: int(sum(summary[key].sum() for summary in qc_summaries))
        for key in QC_COUNTS
    }


def empty_reason(counts, parameters):
    """Explain why an analysis produced no complete cycle."""
    reasons = ", ".join(f"{key}={counts[key]}" for key in QC_COUNTS[2:] if counts[key])
    return (
        "No complete cycle: read "
        f"{counts['n_inspi']} {parameters['insp_label']!r} and "
        f"{counts['n_expi']} {parameters['expi_label']!r} markers"
        + (f"; {reasons}" if reasons else "")
    )
