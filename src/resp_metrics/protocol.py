"""Assign complete annotated cycles to explicit experimental time windows."""

import numpy as np
import pandas as pd

__all__ = ["assign_conditions"]


def assign_conditions(cycles, windows):
    """Return cycles with condition and time from window start.

    Parameters
    ----------
    cycles : DataFrame
        Must include block, t_inspi and t_next_inspi. Times are block-relative.
    windows : DataFrame
        Columns block, condition, start, end. Bounds are finite seconds from
        the first sample. Windows within a block must not overlap. A breath
        is assigned only when its whole interval fits inside one window.

    Returns
    -------
    DataFrame
        Copy with condition, condition_start, condition_end, time_in_condition.
        Unassigned cycles have missing labels and times. Boundaries are inclusive
        for complete-cycle assignment. Adjacent windows can share an endpoint.
    """
    required = {"block", "condition", "start", "end"}
    if not required.issubset(windows.columns):
        raise ValueError(f"Windows require columns {sorted(required)}")
    if not {"block", "t_inspi", "t_next_inspi"}.issubset(cycles.columns):
        raise ValueError("Cycles require block, t_inspi and t_next_inspi")
    windows = windows.copy()
    if (
        windows["block"].isna().any()
        or windows["condition"].isna().any()
        or windows["condition"].astype(str).str.strip().eq("").any()
    ):
        raise ValueError("Each window needs a block and a nonempty condition")
    bounds = windows[["start", "end"]].to_numpy(dtype=float)
    if not np.isfinite(bounds).all() or (bounds[:, 0] >= bounds[:, 1]).any():
        raise ValueError("Window bounds must be finite with start < end")
    windows[["start", "end"]] = bounds
    for _, group in windows.groupby("block"):
        ordered = group.sort_values("start")
        if (ordered["start"].to_numpy()[1:] < ordered["end"].to_numpy()[:-1]).any():
            raise ValueError("Experimental windows must not overlap within a block")
    result = cycles.copy()
    result["condition"] = pd.Series(None, index=result.index, dtype=object)
    for column in ("condition_start", "condition_end", "time_in_condition"):
        result[column] = np.nan
    for window in windows.to_dict("records"):
        mask = (
            (result["block"] == window["block"])
            & (result["t_inspi"] >= window["start"])
            & (result["t_next_inspi"] <= window["end"])
            & (result["t_next_inspi"] > result["t_inspi"])
        )
        result.loc[mask, "condition"] = str(window["condition"])
        result.loc[mask, "condition_start"] = window["start"]
        result.loc[mask, "condition_end"] = window["end"]
        result.loc[mask, "time_in_condition"] = (
            result.loc[mask, "t_inspi"] - window["start"]
        )
    return result
