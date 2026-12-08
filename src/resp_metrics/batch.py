"""Reproducible multi-recording analysis with per-record failure reporting."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from uuid import uuid4

import pandas as pd

from ._diagnostics import describe
from .export import save_run
from .protocol import assign_conditions
from .review_data import ReviewData
from .summary import summarize_cycles
from .templates import average_cycles

__all__ = ["compute_batch"]

_QC_COUNTS = (
    "n_inspi",
    "n_expi",
    "missing_expiration",
    "multiple_expirations",
    "unpaired_expiration",
    "incomplete_final_inspiration",
    "marker_like_comment",
    "other_comment",
)


def _empty_reason(counts, analysis):
    """Explain why a record produced no complete cycle."""
    labels = analysis["parameters"]
    reasons = ", ".join(f"{key}={counts[key]}" for key in _QC_COUNTS[2:] if counts[key])
    return (
        "No complete cycle: read "
        f"{counts['n_inspi']} {labels['insp_label']!r} and "
        f"{counts['n_expi']} {labels['expi_label']!r} markers"
        + (f"; {reasons}" if reasons else "")
    )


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
    summaries, logs = [], []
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
                    override = json.loads((base / record["options_file"]).read_text())
                    if not isinstance(override, dict):
                        raise ValueError("options_file must contain a JSON object")
                    kwargs.update(override)
                if {"output_dir", "output_prefix"} & kwargs.keys():
                    raise ValueError(
                        "Batch analysis controls its own output directories"
                    )
                data = ReviewData(base / record["source"], **kwargs)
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
                            selected.loc[selected["condition"] == condition]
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
                qc = pd.concat(
                    [data.result["qc_summary"][block] for block in data.blocks],
                    ignore_index=True,
                )
                counts = {key: int(qc[key].sum()) for key in _QC_COUNTS}
                log.update(counts)
                log["warnings"] = "; ".join(
                    describe(data.result["analysis"]["diagnostics"])
                )
                if n_total == 0:
                    log["error"] = _empty_reason(counts, data.result["analysis"])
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
        options = json.loads(args.config.read_text()) if args.config else {}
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
