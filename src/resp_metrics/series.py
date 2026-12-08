"""Summarise an external time series per respiratory cycle.

Measurements sampled independently of LabChart (elastography maps, imaging,
ratings entered elsewhere) are placed on block time first. This module then
reduces them over the cycles returned by :func:`cycles_from_comments`.
"""

import numpy as np
import pandas as pd


def series_per_cycle(cycles, times, values, name="value"):
    """Reduce irregular samples over each respiratory cycle.

    Parameters
    ----------
    cycles : pandas.DataFrame
        Output of :func:`cycles_from_comments` (``t_inspi``, ``t_expi``,
        ``t_next_inspi`` in seconds from the block start).
    times, values : array-like
        Sample times on the same block time and their values. Non-finite
        values are ignored.
    name : str
        Prefix of the output columns.

    Returns
    -------
    pandas.DataFrame
        One row per cycle with ``block`` and ``n_cycle`` and, for the cycle
        ``[t_inspi, t_next_inspi)``: ``<name>_n`` (finite samples),
        ``<name>_max``, ``<name>_mean``; ``<name>_min_exp`` over the expiration
        ``[t_expi, t_next_inspi)``; ``<name>_swing`` = max - expiratory min;
        ``<name>_at_inspi``, the sample nearest to ``t_inspi``. Statistics of a
        cycle without the samples they need are NaN.
    """
    t = np.asarray(times, float)
    v = np.asarray(values, float)
    if t.shape != v.shape:
        raise ValueError("times and values must have the same length")
    finite = np.isfinite(t) & np.isfinite(v)
    t, v = t[finite], v[finite]
    rows = []
    for c in cycles.itertuples():
        whole = (t >= c.t_inspi) & (t < c.t_next_inspi)
        expiration = (t >= c.t_expi) & (t < c.t_next_inspi)
        top = v[whole].max() if whole.any() else np.nan
        low = v[expiration].min() if expiration.any() else np.nan
        rows.append(
            {
                "block": c.block,
                "n_cycle": c.n_cycle,
                f"{name}_n": int(whole.sum()),
                f"{name}_max": top,
                f"{name}_mean": v[whole].mean() if whole.any() else np.nan,
                f"{name}_min_exp": low,
                f"{name}_swing": top - low,
                f"{name}_at_inspi": (
                    v[np.abs(t - c.t_inspi).argmin()] if len(t) else np.nan
                ),
            }
        )
    return pd.DataFrame(rows)
