"""Data dictionary for every column of the public CSV exports.

Each entry gives the unit, definition, calculation window and aggregation.
``column_dictionary`` builds the table written as ``columns.csv`` next to each
export, and ``markdown`` renders docs/columns.md.
"""

from __future__ import annotations

import re

import pandas as pd

__all__ = [
    "column_dictionary",
    "describe_column",
    "is_reserved",
    "markdown",
    "rating_channels",
]

_INSP = "INSPI to EXPI"
_EXP = "EXPI to next INSPI"
_CYCLE = "INSPI to next INSPI"
_AT_INSPI = "Sample nearest INSPI"
_PER_CYCLE = "One value per cycle"

# name: (unit, definition, window)
_IDENTIFIERS = {
    "block_name": (
        "",
        "Block name from block_names, else the first comment that is not a "
        "cycle marker, else `Block <n>`",
        "",
    ),
    "block": ("", "LabChart block number", ""),
    "n_cycle": ("", "Cycle number within the block, from 1", ""),
    "t_inspi": ("s", "Time of the INSPI marker from the block start", ""),
    "t_expi": ("s", "Time of the first EXPI marker after t_inspi", ""),
    "t_next_inspi": ("s", "Time of the next INSPI marker, closing the cycle", ""),
}

_CYCLE_METRICS = {
    "Ti": ("s", "Inspiratory duration, t_expi − t_inspi", _INSP),
    "Te": ("s", "Expiratory duration, t_next_inspi − t_expi", _EXP),
    "Ttot": ("s", "Total cycle duration, Ti + Te", _CYCLE),
    "BF": ("breaths/min", "Breathing frequency of this cycle, 60 / Ttot", _CYCLE),
    "VT": (
        "L",
        "Inspired volume, from the volume channel change or the sign-adjusted "
        "integral of inspiratory flow",
        _INSP,
    ),
    "VTe": (
        "L",
        "Expired volume, sign-adjusted integral of flow, always from flow",
        _EXP,
    ),
    "VE": (
        "L/min",
        "Minute ventilation of this cycle, BF × VT (inspired volume)",
        _CYCLE,
    ),
    "VE_exp": (
        "L/min",
        "Expired minute ventilation of this cycle, BF × VTe",
        _CYCLE,
    ),
    "VT_minus_VTe": ("L", "VT − VTe", _CYCLE),
    "VTe_VT": ("", "VTe / VT, missing when VT ≤ 0", _CYCLE),
    "VT_Ti": ("L/s", "Mean inspiratory flow, VT / Ti", _INSP),
    "PIF": ("L/s", "Peak inspiratory flow magnitude", _INSP),
    "PEF": ("L/s", "Peak expiratory flow magnitude", _EXP),
    "IE": ("", "Inspiratory to expiratory time ratio, Ti / Te", _CYCLE),
    "Ti_Ttot": ("", "Inspiratory duty cycle, Ti / Ttot", _CYCLE),
    "PTP": (
        "cmH₂O·s",
        "Integral of baseline minus measured mouth pressure (spontaneous mode)",
        _INSP,
    ),
    "dPmo": (
        "cmH₂O",
        "Baseline mouth pressure minus the inspiratory minimum",
        _INSP,
    ),
    "Pmo_mean": ("cmH₂O", "Arithmetic mean of recorded mouth pressure", _INSP),
    "PetCO2": (
        "mmHg",
        "Maximum finite nonnegative PetCO₂ sample, no plateau or delay correction",
        _EXP,
    ),
    "SpO2": ("%", "Median of finite SpO₂ samples in (0, 100]", _CYCLE),
    "Pes_ee": ("cmH₂O", "Pes reference level, channel offset included", _AT_INSPI),
    "dPes": ("cmH₂O", "Baseline Pes minus minimum inspiratory Pes", _INSP),
    "dPga": ("cmH₂O", "Maximum inspiratory Pga minus its baseline", _INSP),
    "dPdi": ("cmH₂O", "Maximum inspiratory Pdi minus its baseline", _INSP),
    "dPga_corr": (
        "cmH₂O",
        "Maximum Pga minus the Pga nadir of the first third of inspiration",
        "Pga nadir to EXPI",
    ),
    "dPga_exp": (
        "cmH₂O",
        "Maximum Pga minus the Pga nadir of the first third of expiration",
        "Pga nadir to next INSPI",
    ),
    "PTPes": (
        "cmH₂O·s per cycle",
        "Integral of baseline Pes minus Pes, no chest wall recoil correction",
        _INSP,
    ),
    "PTPga": ("cmH₂O·s per cycle", "Integral of Pga minus its baseline", _INSP),
    "PTPdi": ("cmH₂O·s per cycle", "Integral of Pdi minus its baseline", _INSP),
    "PTPga_corr": (
        "cmH₂O·s per cycle",
        "Integral of Pga minus the nadir of the first third of inspiration",
        "Pga nadir to EXPI",
    ),
    "PTPga_exp": (
        "cmH₂O·s per cycle",
        "Integral of Pga minus the nadir of the first third of expiration",
        "Pga nadir to next INSPI",
    ),
    "WOB": (
        "J per cycle",
        "Integral of the Pes drop from baseline times inspiratory flow",
        _INSP,
    ),
    "PTPdi_PTPes": ("", "PTPdi / PTPes, when PTPes > 0", _INSP),
    "TTIdi": ("", "PTPdi / (Pdi_max × Ttot), missing without pdi_max", _CYCLE),
    "TTIabd": ("", "PTPga_exp / (Pga_max × Ttot), missing without pga_max", _CYCLE),
    "pes_artifact": (
        "boolean",
        "Pdi reference below pdi_ee_min (−5 cmH₂O by default); review Pes and Pdi",
        _AT_INSPI,
    ),
    "PEEP": ("cmH₂O", "Airway pressure reference", _AT_INSPI),
    "Ppeak": ("cmH₂O", "Maximum airway pressure", _INSP),
    "Pplat": (
        "cmH₂O",
        "End-inspiratory plateau pressure, ≥ 0.10 s with |flow| ≤ 0.05 L/s",
        "End of inspiration",
    ),
    "dP": ("cmH₂O", "Driving pressure, Pplat − PEEP, missing without plateau", _INSP),
    "Ppeak_minus_PEEP": (
        "cmH₂O",
        "Ppeak − PEEP, includes resistive pressure",
        _INSP,
    ),
    "plateau_missing": (
        "boolean",
        "Valid Ppeak and PEEP but no qualifying plateau",
        _INSP,
    ),
    "Cstat": ("L/cmH₂O", "Static compliance, VT / (Pplat − PEEP)", _INSP),
    "R": ("cmH₂O·s/L", "Resistance, (Ppeak − Pplat) / PIF", _INSP),
    "MAP": ("cmH₂O", "Mean airway pressure", _CYCLE),
    "condition": ("", "Condition label from the batch row or windows file", ""),
    "condition_start": (
        "s",
        "Start of the condition window from the block start",
        "",
    ),
    "time_in_condition": (
        "s",
        "t_inspi minus condition_start",
        "",
    ),
}

_QC = {
    "time_block": ("s", "Comment time from the block start", ""),
    "Time": ("s", "Comment time as exported by LabChart", ""),
    "Comment": ("", "Raw LabChart comment text", ""),
    "event": ("", "Annotation check result for this comment", ""),
}

_QC_COUNTS = {
    "n_inspi": "Inspiration markers read",
    "n_expi": "Expiration markers read",
    "n_cycles": "Complete cycles built",
    "missing_expiration": "INSPI pairs without an EXPI between them",
    "multiple_expirations": "Extra EXPI markers inside a cycle (first one used)",
    "unpaired_expiration": "EXPI markers outside any INSPI pair",
    "incomplete_final_inspiration": "Final INSPI without a following INSPI",
    "marker_like_comment": "Comments resembling a marker label without matching it",
    "other_comment": "Other comments, informational",
    "pes_artifact_count": "Cycles with pes_artifact set",
    "plateau_missing_count": "Cycles with plateau_missing set",
    "n_metrics": "Rows in the metrics table",
}

_SUMMARY = {
    "n_cycles": ("", "Rows summarised", "Selected cycles"),
    "n_timed": ("", "Cycles with a finite positive Ttot", "Selected cycles"),
    "n_volume": ("", "Timed cycles with a finite VT", "Selected cycles"),
    "n_expired": ("", "Timed cycles with a finite VTe", "Selected cycles"),
    "duration_s": ("s", "Sum of Ttot over timed cycles", "Selected cycles"),
    "volume_duration_s": (
        "s",
        "Sum of Ttot over cycles counted in n_volume",
        "Selected cycles",
    ),
    "expired_duration_s": (
        "s",
        "Sum of Ttot over cycles counted in n_expired",
        "Selected cycles",
    ),
    "BF": (
        "breaths/min",
        "Period breathing frequency, 60 × n_timed / duration_s",
        "Selected cycles",
    ),
    "VE": (
        "L/min",
        "Period minute ventilation, 60 × ΣVT / volume_duration_s",
        "Selected cycles",
    ),
    "VE_exp": (
        "L/min",
        "Period expired minute ventilation, 60 × ΣVTe / expired_duration_s",
        "Selected cycles",
    ),
    "WOB_per_L": (
        "J/L",
        "ΣWOB / ΣVT on cycles with valid WOB and VT > 0",
        "Selected cycles",
    ),
    "WOB_per_L_n": ("", "Cycles used for WOB_per_L", "Selected cycles"),
    "WOB_volume_L": ("L", "ΣVT used for WOB_per_L", "Selected cycles"),
    "WOB_volume_duration_s": (
        "s",
        "ΣTtot of the cycles used for WOB_per_L",
        "Selected cycles",
    ),
}

_TEMPLATE = {
    "condition": ("", "Condition label, or the whole block", ""),
    "phase": ("", "inspiration or expiration", ""),
    "phase_fraction": ("", "Position in the phase from 0 to 1", ""),
    "channel": ("", "Averaged channel", ""),
    "mean": ("channel unit", "Mean of the cycles at this position", ""),
    "std": ("channel unit", "Sample SD (ddof=1); missing with one cycle", ""),
    "n": ("", "Cycles with a finite value at this position", ""),
}

_BATCH_LOG = {
    "participant": ("", "Participant ID from the recording table", ""),
    "session": ("", "Session ID from the recording table", ""),
    "record_id": ("", "Row number in the recording table, zero-padded", ""),
    "source": ("", "Recording path as given in the recording table", ""),
    "status": ("", "success, empty (no complete cycle) or error", ""),
    "error": ("", "Error message, or the reason for an empty record", ""),
    "warnings": ("", "Suspect channel units or flow sign, separated by ;", ""),
    "run_dir": ("", "Folder of this record's run inside the batch folder", ""),
    "n_total": ("", "Complete cycles across selected blocks", ""),
    "n_retained": ("", "Cycles not excluded in the review", ""),
    "n_excluded": ("", "Cycles excluded in the review", ""),
    "n_assigned": ("", "Retained cycles inside a condition window", ""),
    "n_unassigned": ("", "Retained cycles outside every window", ""),
}

_SUMMARY_SUFFIX = re.compile(
    r"^(?P<base>.+)_(?P<kind>n|mean|median|per_min|duration_s)$"
)
_CYCLE_TABLES = ("cycles", "metrics", "effort", "ventilator", "retained")


def rating_channels(parameters):
    """Return ``{output_name: channel}`` for the ratings of an analysis."""
    ratings = {}
    for name, key in (("VAS_S", "vas_s_col"), ("VAS_A", "vas_a_col")):
        if parameters.get(key) is not None:
            ratings[name] = parameters[key]
    ratings.update(parameters.get("rating_cols") or {})
    return ratings


def _rating_entry(channel):
    return (
        "recorded channel unit",
        f"Rating channel {channel!r}, scale and sign kept",
        _AT_INSPI,
    )


def is_reserved(name):
    """Whether a rating name would collide with another output column."""
    return any(
        describe_column(table, name) is not None
        for table in (*_CYCLE_TABLES, "qc", "qc_summary", "summary", "batch_log")
    ) or name in ("Flow", "time_block")


def _per_unit(unit):
    return unit.replace(" per cycle", "")


def _summary_entry(name, metrics):
    if name in _SUMMARY:
        return _SUMMARY[name]
    if name in _QC_COUNTS:
        return ("", _QC_COUNTS[name], "Selected cycles")
    if name in ("participant", "session", "record_id", "block", "condition"):
        return ("", "Identifier of the summarised group", "")
    match = _SUMMARY_SUFFIX.match(name)
    if not match or match["base"] not in metrics:
        return None
    base, kind = match["base"], match["kind"]
    unit = metrics[base][0]
    integral = base.startswith("PTP") or base == "WOB"
    if kind == "n":
        valid = "finite value and positive Ttot" if integral else "finite value"
        return ("", f"Cycles with a {valid} for {base}", "Selected cycles")
    if kind == "duration_s":
        return ("s", f"ΣTtot over the cycles counted in {base}_n", "Selected cycles")
    if kind == "per_min":
        return (
            f"{_per_unit(unit)}/min",
            f"60 × Σ{base} / {base}_duration_s",
            "Selected cycles",
        )
    if kind == "mean" and integral:
        return (unit, f"Σ{base} / {base}_n, mean area per cycle", "Selected cycles")
    statistic = "Arithmetic mean" if kind == "mean" else "Median"
    return (unit, f"{statistic} of finite per-cycle {base}", "Selected cycles")


def describe_column(table, name, ratings=None):
    """Return (unit, definition, window, aggregation) or None if undocumented.

    ``ratings`` maps rating output names to their recorded channels.
    """
    metrics = dict(_CYCLE_METRICS)
    for rating, channel in (ratings or {}).items():
        metrics.setdefault(rating, _rating_entry(channel))
    if table in _CYCLE_TABLES:
        entry = _IDENTIFIERS.get(name) or metrics.get(name)
        aggregation = "" if name in _IDENTIFIERS else _PER_CYCLE
    elif table == "qc":
        entry = _IDENTIFIERS.get(name) or _QC.get(name)
        aggregation = ""
    elif table == "qc_summary":
        entry = _IDENTIFIERS.get(name) or (
            ("", _QC_COUNTS[name], "Block") if name in _QC_COUNTS else None
        )
        aggregation = "Count per block" if name in _QC_COUNTS else ""
    elif table == "summary":
        entry = _IDENTIFIERS.get(name) or _summary_entry(name, metrics)
        aggregation = "Selected cycles of the block or condition"
    elif table == "template":
        entry = _TEMPLATE.get(name)
        aggregation = "Retained cycles of the condition, equal weight"
    elif table == "batch_log":
        entry = _BATCH_LOG.get(name) or (
            ("", _QC_COUNTS[name], "") if name in _QC_COUNTS else None
        )
        aggregation = "One row per recording"
    else:
        raise ValueError(f"Unknown table {table!r}")
    if entry is None:
        return None
    if name in _IDENTIFIERS or (table == "summary" and entry[1].startswith("Ident")):
        aggregation = ""
    return (*entry, aggregation)


def column_dictionary(tables, ratings=None):
    """Describe the columns of ``{table: columns}``. Raise for undocumented ones."""
    rows, missing = [], []
    for table, columns in tables.items():
        for name in columns:
            entry = describe_column(table, name, ratings)
            if entry is None:
                missing.append(f"{table}.{name}")
                continue
            unit, definition, window, aggregation = entry
            rows.append(
                dict(
                    table=table,
                    column=name,
                    unit=unit,
                    definition=definition,
                    window=window,
                    aggregation=aggregation,
                )
            )
    if missing:
        raise ValueError(f"Undocumented export columns: {missing}")
    return pd.DataFrame(
        rows,
        columns=["table", "column", "unit", "definition", "window", "aggregation"],
    )


def markdown():
    """Render the per-cycle and summary dictionaries as Markdown tables."""

    def table(entries, header):
        lines = [
            f"| Column | Unit | {header} | Window |",
            "| --- | --- | --- | --- |",
        ]
        for name, (unit, definition, window) in entries.items():
            lines.append(f"| `{name}` | {unit} | {definition} | {window} |")
        return "\n".join(lines)

    summary_patterns = {
        "<metric>_n": (
            "",
            "Cycles with a finite value (and positive Ttot for integrals)",
            "",
        ),
        "<metric>_mean": (
            "metric unit",
            "Arithmetic mean of finite per-cycle values",
            "",
        ),
        "<metric>_median": ("metric unit", "Median of finite per-cycle values", ""),
        "<PTP>_mean": ("cmH₂O·s per cycle", "Σ PTP / PTP_n, mean area per cycle", ""),
        "<integral>_duration_s": ("s", "ΣTtot over the cycles counted in _n", ""),
        "<PTP>_per_min": ("cmH₂O·s/min", "60 × Σ PTP / _duration_s", ""),
        "WOB_per_min": ("J/min", "60 × Σ WOB / WOB_duration_s", ""),
    }
    sections = [
        ("Cycle identifiers", _IDENTIFIERS, "Definition"),
        (
            "Per-cycle metrics (metrics, effort, ventilator, retained)",
            _CYCLE_METRICS,
            "Definition",
        ),
        (
            "Ratings (metrics, retained)",
            {
                "<rating name>": (
                    "recorded channel unit",
                    "Value of the channel given in rating_cols, scale and sign kept",
                    _AT_INSPI,
                )
            },
            "Definition",
        ),
        ("Annotation events (qc)", _QC, "Definition"),
        ("Period summaries (summary)", _SUMMARY, "Definition"),
        ("Summary column patterns", summary_patterns, "Definition"),
        ("Average cycles (template)", _TEMPLATE, "Definition"),
        ("Batch log (batch_log)", _BATCH_LOG, "Definition"),
    ]
    counts = {name: ("", text, "") for name, text in _QC_COUNTS.items()}
    sections.insert(
        3, ("Marker counts (qc_summary, batch_log, summary)", counts, "Definition")
    )
    return "\n\n".join(
        f"### {title}\n\n{table(entries, header)}"
        for title, entries, header in sections
    )
