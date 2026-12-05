"""Duration-weighted summaries of researcher-selected breaths."""

import numpy as np
import pandas as pd


def summarize_cycles(breaths, by=None):
    """Summarize supplied rows, optionally grouped by a column or columns."""
    group_key = by[0] if isinstance(by, list) and len(by) == 1 else by
    groups = (
        [(None, breaths)] if by is None else breaths.groupby(group_key, dropna=False)
    )
    rows = []
    for key, frame in groups:
        timed = frame.loc[np.isfinite(frame["Ttot"]) & (frame["Ttot"] > 0)]
        volume = timed.loc[np.isfinite(timed["VT"])]
        duration = timed["Ttot"].sum()
        volume_duration = volume["Ttot"].sum()
        row = dict(
            n_cycles=len(frame),
            n_timed=len(timed),
            n_volume=len(volume),
            duration_s=duration,
            volume_duration_s=volume_duration,
            BF=60 * len(timed) / duration if duration else np.nan,
            VE=60 * volume["VT"].sum() / volume_duration if volume_duration else np.nan,
        )
        for flag in ("pes_artifact", "dP_fallback"):
            if flag in frame:
                row[flag + "_count"] = int(frame[flag].fillna(False).sum())
        if by is not None:
            names = [by] if isinstance(by, str) else list(by)
            values = [key] if len(names) == 1 else key
            row.update(zip(names, values, strict=True))
        rows.append(row)
    return pd.DataFrame(rows)
