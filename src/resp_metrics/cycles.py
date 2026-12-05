"""
Cycle detection utilities for respiratory metrics.

This module defines helper functions for detecting respiratory cycles
from comment annotations. A cycle is defined as an inspiration start
followed by expiration start and the next inspiration start. This relies
on comment labels exported from LabChart (e.g. ``INSPI`` for inspiration,
``EXPI`` for expiration) and the time stamps associated with those comments.
"""

from __future__ import annotations

import pandas as pd

__all__ = ["cycles_from_comments"]


def _cycles_with_quality(
    comments_df: pd.DataFrame,
    block: int,
    insp_label: str = "INSPI",
    expi_label: str = "EXPI",
    block_name: str | None = None,
) -> pd.DataFrame:
    """
    Build a cycles DataFrame by identifying complete respiratory cycles
    (INSPI → EXPI → next INSPI) within a block.

    Parameters
    ----------
    comments_df : pandas.DataFrame
        DataFrame of comments with at least columns ``time_block``, ``block``,
        and ``Comment``. Comments are sorted by ``time_block`` before pairing.
    block : int
        Block index to extract cycles from.
    insp_label : str, default="INSPI"
        Label text used for inspiration onset.
    expi_label : str, default="EXPI"
        Label text used for expiration onset.
    block_name : str or None, default None
        Name written to the ``block_name`` column. Defaults to
        ``"Block {block}"``.

    Returns
    -------
    pandas.DataFrame
        DataFrame with columns:
          - ``block_name``: block name
          - ``block``: block identifier
          - ``n_cycle``: 1-based cycle index within the block
          - ``t_inspi``: inspiration onset (s, ``time_block``)
          - ``t_expi``: expiration onset (s, ``time_block``)
          - ``t_next_inspi``: next inspiration onset (s, ``time_block``)
        Times are relative to the block start as given by the parser's
        ``time_block``, so they may differ from the LabChart display when the
        export starts at a negative time.
        Cycles are only kept when an EXPI occurs strictly between two consecutive
        INSPI markers.
    """
    columns = ["block_name", "block", "n_cycle", "t_inspi", "t_expi", "t_next_inspi"]
    event_columns = ["block_name", "block", "time_block", "Time", "Comment", "event"]
    name = block_name if block_name is not None else f"Block {block}"
    c = (
        pd.DataFrame()
        if comments_df is None
        else comments_df.loc[comments_df["block"] == block].copy()
    )
    if c.empty:
        c = pd.DataFrame(columns=["time_block", "Comment", "Time"])
    c = c.sort_values("time_block", kind="stable").reset_index(drop=True)
    labels = c["Comment"].astype(str).str.strip().str.upper()
    insp_label, expi_label = insp_label.strip().upper(), expi_label.strip().upper()
    if not insp_label or not expi_label or insp_label == expi_label:
        raise ValueError(
            "Inspiration and expiration labels must be distinct and nonempty"
        )
    inspirations = c.index[labels == insp_label].tolist()
    expirations = c.index[labels == expi_label].tolist()
    events, rows, used = [], [], set()

    def event(index, kind):
        row = c.loc[index]
        events.append(
            dict(
                block_name=name,
                block=block,
                time_block=row["time_block"],
                Time=row.get("Time", float("nan")),
                Comment=row["Comment"],
                event=kind,
            )
        )

    for first, following in zip(inspirations[:-1], inspirations[1:], strict=True):
        ti, next_ti = c.loc[first, "time_block"], c.loc[following, "time_block"]
        between = [i for i in expirations if ti < c.loc[i, "time_block"] < next_ti]
        if between:
            rows.append(
                [
                    name,
                    block,
                    len(rows) + 1,
                    ti,
                    c.loc[between[0], "time_block"],
                    next_ti,
                ]
            )
            used.update(between)
            for index in between[1:]:
                event(index, "multiple_expirations")
        else:
            event(first, "missing_expiration")
    if inspirations:
        event(inspirations[-1], "incomplete_final_inspiration")
    for index in expirations:
        if index not in used:
            event(index, "unpaired_expiration")
    for index, label in labels.items():
        if label not in (insp_label, expi_label):
            kind = (
                "marker_like_comment"
                if insp_label in label or expi_label in label
                else "other_comment"
            )
            event(index, kind)
    cycles = pd.DataFrame(rows, columns=columns)
    quality = pd.DataFrame(events, columns=event_columns)
    counts = quality["event"].value_counts()
    summary = dict(
        block_name=name,
        block=block,
        n_inspi=len(inspirations),
        n_expi=len(expirations),
        n_cycles=len(cycles),
    )
    for kind in (
        "missing_expiration",
        "multiple_expirations",
        "unpaired_expiration",
        "incomplete_final_inspiration",
        "marker_like_comment",
        "other_comment",
    ):
        summary[kind] = int(counts.get(kind, 0))
    return cycles, quality, pd.DataFrame([summary])


def cycles_from_comments(
    comments_df, block, insp_label="INSPI", expi_label="EXPI", block_name=None
):
    """Build complete cycles from explicit inspiration and expiration markers.

    Times are relative to the first sample of the block. The first expiration
    strictly between consecutive inspiration markers is used.
    """
    return _cycles_with_quality(comments_df, block, insp_label, expi_label, block_name)[
        0
    ]
