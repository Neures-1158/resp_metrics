"""Reproducible multi-recording analysis with per-record failure reporting."""

from __future__ import annotations

import argparse
import inspect
import json
import tempfile
from pathlib import Path
from uuid import uuid4

import pandas as pd

from ._diagnostics import describe, empty_reason, marker_counts
from .api import compute_from_labchart
from .columns import column_dictionary, rating_channels
from .export import save_run
from .protocol import assign_conditions
from .review_data import ReviewData
from .summary import summarize_cycles
from .templates import average_cycles

__all__ = ["compute_batch", "read_options", "validate_options"]

# Options for MIP and twitch measurements, ignored by the cycle analysis.
MANEUVER_OPTIONS = {"stim_col", "mip_label"}


def validate_options(options, origin="Analysis options"):
    """Check that analysis options are a JSON object of known API keywords."""
    if not isinstance(options, dict):
        raise ValueError(f"{origin} must contain a JSON object")
    if {"output_dir", "output_prefix"} & options.keys():
        raise ValueError("Analysis options cannot set output_dir or output_prefix")
    allowed = (
        set(inspect.signature(compute_from_labchart).parameters) - {"path"}
    ) | MANEUVER_OPTIONS
    unknown = sorted(options.keys() - allowed)
    if unknown:
        raise ValueError(
            f"{origin}: unknown analysis options {unknown}. "
            f"Use {sorted(allowed - {'output_dir', 'output_prefix'})}"
        )
    return options


def read_options(path):
    """Read a JSON object of analysis options shared by batch and review."""
    path = Path(path)
    try:
        options = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    return validate_options(options, str(path))


def compute_batch(
    records, *, options=None, output_dir, template_channels=(), points_per_phase=101
):
    """Process a CSV or DataFrame with source, participant and session columns.

    Optional columns are condition, windows, review_file and options_file.
    Paths are relative to the CSV's directory (or cwd for a DataFrame). Common
    analysis options can be overridden by a per-record JSON options_file.
    Windows use block-relative seconds. A supplied review is fingerprint-checked.
    Each record gets its own run and manifest. Errors are logged and processing
    continues. A record without complete cycles is logged as ``empty`` with its
    marker counts and rejection reasons. The returned run_dir contains combined summary.csv and batch_log.csv.
    """
    base = Path.cwd()
    if isinstance(records, (str, Path)):
        path = Path(records).resolve()
        base = path.parent
        records = pd.read_csv(path, dtype=str, keep_default_na=False)
    else:
        records = records.copy().fillna("")
    if records.empty or not {"source", "participant", "session"}.issubset(
        records.columns
    ):
        raise ValueError(
            "Records require nonempty source, participant and session columns"
        )
    if options is not None and not isinstance(options, dict):
        raise ValueError("Analysis options must be a JSON object")
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    summaries, logs, ratings = [], [], {}
    destination = root / f"batch_{uuid4().hex}"
    with tempfile.TemporaryDirectory(prefix=".batch-", dir=root) as temporary:
        staging = Path(temporary)
        for number, record in enumerate(records.to_dict("records"), 1):
            identity = {key: str(record[key]) for key in ("participant", "session")}
            identity["record_id"] = f"{number:04d}"
            log = dict(
                **identity,
                source=str(record["source"]),
                status="error",
                error="",
                warnings="",
                run_dir="",
            )
            try:
                if any(
                    not str(record[key]).strip()
                    for key in ("source", "participant", "session")
                ):
                    raise ValueError("Source, participant and session must be nonempty")
                kwargs = dict(options or {})
                if record.get("options_file"):
                    kwargs.update(read_options(base / record["options_file"]))
                if {"output_dir", "output_prefix"} & kwargs.keys():
                    raise ValueError(
                        "Batch analysis controls its own output directories"
                    )
                data = ReviewData(base / record["source"], **kwargs)
                for name, channel in rating_channels(data.parameters).items():
                    ratings.setdefault(name, set()).add(channel)
                decisions = {}
                if record.get("review_file"):
                    review_path = base / record["review_file"]
                    if not review_path.is_file():
                        raise FileNotFoundError(f"Review file not found: {review_path}")
                    decisions = data.load(review_path)["decisions"]
                windows = None
                if record.get("windows"):
                    if record.get("condition"):
                        raise ValueError("Use either condition or windows for a record")
                    windows = pd.read_csv(base / record["windows"])
                    if not set(windows["block"]).issubset(data.blocks):
                        raise ValueError(
                            "Window blocks must belong to the selected analysis blocks"
                        )
                tables, record_summaries = {}, []
                n_total = n_retained = n_assigned = 0
                for block in data.blocks:
                    cycles = data.result["cycles"][block]
                    labelled = (
                        assign_conditions(cycles, windows)
                        if windows is not None
                        else cycles.assign(
                            condition=record.get("condition") or f"Block {block}",
                            condition_start=0.0,
                            time_in_condition=cycles["t_inspi"],
                        )
                    )
                    labels = labelled[
                        [
                            "block",
                            "n_cycle",
                            "condition",
                            "condition_start",
                            "time_in_condition",
                        ]
                    ]
                    selected = data.selected(block, decisions).merge(
                        labels, on=["block", "n_cycle"], validate="one_to_one"
                    )
                    n_total += len(cycles)
                    n_retained += len(selected)
                    n_assigned += int(selected["condition"].notna().sum())
                    conditions = (
                        windows.loc[windows["block"] == block, "condition"]
                        .astype(str)
                        .unique()
                        if windows is not None
                        else [record.get("condition") or f"Block {block}"]
                    )
                    block_summaries = []
                    for condition in conditions:
                        row = summarize_cycles(
                            selected.loc[selected["condition"] == condition],
                            ratings=data.ratings,
                        )
                        for key, value in dict(
                            **identity, block=block, condition=condition
                        ).items():
                            row[key] = value
                        block_summaries.append(row)
                    summary = (
                        pd.concat(block_summaries, ignore_index=True)
                        if block_summaries
                        else pd.DataFrame()
                    )
                    record_summaries.append(summary)
                    tables[block] = {
                        key: data.result[key][block]
                        for key in (
                            "cycles",
                            "ventilatory",
                            "effort",
                            "ventilator",
                            "qc",
                            "qc_summary",
                        )
                    }
                    tables[block].update(retained=selected, summary=summary)
                    if template_channels:
                        frame = data.frames[block]
                        included = labelled.loc[
                            labelled["n_cycle"].isin(selected["n_cycle"])
                            & labelled["condition"].notna()
                        ]
                        average = average_cycles(
                            frame,
                            included,
                            template_channels,
                            points_per_phase=points_per_phase,
                            by="condition",
                        )
                        tables[block]["template"] = average["template"]
                analysis = dict(
                    data.result["analysis"],
                    batch=dict(
                        **identity,
                        windows=(
                            windows.to_dict("records") if windows is not None else None
                        ),
                        condition=record.get("condition") or None,
                        review=data.document(decisions),
                        template_channels=list(template_channels),
                        points_per_phase=points_per_phase,
                        template_units={
                            ch: "L/s" if ch == "Flow" else "cmH2O"
                            for ch in template_channels
                        },
                    ),
                )
                run = save_run(
                    data.source, staging / identity["record_id"], None, tables, analysis
                )
                summaries.extend(record_summaries)
                counts = marker_counts(data.result["qc_summary"].values())
                log.update(counts)
                log["warnings"] = "; ".join(
                    describe(data.result["analysis"]["diagnostics"])
                )
                if n_total == 0:
                    log["error"] = empty_reason(
                        counts, data.result["analysis"]["parameters"]
                    )
                log.update(
                    status="success" if n_total else "empty",
                    run_dir=str(run.relative_to(staging)),
                    n_total=n_total,
                    n_retained=n_retained,
                    n_excluded=n_total - n_retained,
                    n_assigned=n_assigned,
                    n_unassigned=n_retained - n_assigned,
                )
            except Exception as exc:
                log["error"] = f"{type(exc).__name__}: {exc}"
            logs.append(log)
        summary = (
            pd.concat(summaries, ignore_index=True)
            if summaries
            else pd.DataFrame(
                columns=["participant", "session", "record_id", "block", "condition"]
            )
        )
        log = pd.DataFrame(logs)
        summary.to_csv(staging / "summary.csv", index=False)
        log.to_csv(staging / "batch_log.csv", index=False)
        column_dictionary(
            dict(summary=summary.columns, batch_log=log.columns),
            {name: " or ".join(sorted(channels)) for name, channels in ratings.items()},
        ).to_csv(staging / "columns.csv", index=False)
        staging.rename(destination)
    return dict(run_dir=destination, summary=summary, log=log)


def main():
    """Command-line batch entry point with nonzero exit on record failures."""
    parser = argparse.ArgumentParser(
        description="Analyse a participant/session recording table"
    )
    parser.add_argument("records", type=Path)
    parser.add_argument(
        "--config", type=Path, help="JSON object of common analysis options"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--template-channel", action="append", default=[])
    parser.add_argument("--points-per-phase", type=int, default=101)
    args = parser.parse_args()
    try:
        options = read_options(args.config) if args.config else {}
        result = compute_batch(
            args.records,
            options=options,
            output_dir=args.output,
            template_channels=args.template_channel,
            points_per_phase=args.points_per_phase,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(result["run_dir"])
    print(
        result["log"][["record_id", "status", "error", "warnings"]].to_string(
            index=False
        )
    )
    if result["log"]["status"].isin(["error", "empty"]).any():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
