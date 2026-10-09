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


def cycles_from_comments(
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
    if comments_df is None or comments_df.empty:
        return pd.DataFrame(
            columns=[
                "block_name",
                "block",
                "n_cycle",
                "t_inspi",
                "t_expi",
                "t_next_inspi",
            ]
        )

    # filter
    c = comments_df.loc[comments_df["block"] == block].copy()
    if c.empty:
        return pd.DataFrame(
            columns=[
                "block_name",
                "block",
                "n_cycle",
                "t_inspi",
                "t_expi",
                "t_next_inspi",
            ]
        )

    # Ensure chronological ordering before pairing
    c = c.sort_values("time_block").reset_index(drop=True)
    lab = c["Comment"].astype(str).str.strip().str.upper()
    t = c["time_block"].to_numpy()

    # identify INSPI and EXPI times
    t_inspi = t[lab == insp_label.upper()]
    t_expi = t[lab == expi_label.upper()]

    rows = []
    for i, ti in enumerate(
        t_inspi[:-1]
    ):  # Skip last INSPI as it won't have a next INSPI
        next_inspi = t_inspi[i + 1]  # Get next INSPI
        # Select the first EXPI strictly between this INSPI and the next INSPI
        ex_between = t_expi[(t_expi > ti) & (t_expi < next_inspi)]
        if ex_between.size:
            rows.append(
                {
                    "t_inspi": float(ti),
                    "t_expi": float(ex_between[0]),
                    "t_next_inspi": float(next_inspi),
                }
            )

    out = pd.DataFrame(rows)
    name = block_name if block_name is not None else f"Block {block}"
    if not out.empty:
        out.insert(0, "n_cycle", range(1, len(out) + 1))
        out.insert(0, "block", block)
        out.insert(0, "block_name", name)
    else:
        out = pd.DataFrame(
            columns=[
                "block_name",
                "block",
                "n_cycle",
                "t_inspi",
                "t_expi",
                "t_next_inspi",
            ]
        )
    return out
