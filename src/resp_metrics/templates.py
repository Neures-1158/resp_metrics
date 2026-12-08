"""Phase-normalized waveforms and average respiratory cycles."""

import numpy as np
import pandas as pd

__all__ = ["average_cycles"]


def average_cycles(df_block, cycles, channels, *, points_per_phase=101, by=None):
    """Resample inspiration and expiration independently and return mean and SD.

    Parameters
    ----------
    df_block : DataFrame
        One block, with finite strictly increasing time_block and signal columns.
        Values retain their input units and polarity.
    cycles : DataFrame
        Selected cycles with n_cycle, t_inspi, t_expi, t_next_inspi. If present,
        block must identify a single block. Additional group labels can be used.
    channels : list of str
        Channels to resample, preserving their amplitudes.
    points_per_phase : int, default 101
        Equally spaced positions including both endpoints of each phase.
    by : str or list of str or None
        Optional grouping columns from cycles, for example condition.

    Returns
    -------
    dict
        waveforms contains one row per cycle/channel/phase/position, with value.
        template contains mean, sample SD (ddof=1) and finite n at each position.
        A phase containing missing samples in a channel yields NaN for that
        channel's phase. Missing values are not interpolated across gaps.
    """
    groups = [] if by is None else [by] if isinstance(by, str) else list(by)
    channels = list(channels)
    required = {"n_cycle", "t_inspi", "t_expi", "t_next_inspi", *groups}
    if not required.issubset(cycles.columns):
        raise ValueError(f"Cycles require columns {sorted(required)}")
    if (
        not channels
        or len(set(channels)) != len(channels)
        or not {"time_block", *channels}.issubset(df_block.columns)
    ):
        raise ValueError("Supply distinct existing signal channels and time_block")
    if (
        not isinstance(points_per_phase, int)
        or isinstance(points_per_phase, bool)
        or points_per_phase < 2
    ):
        raise ValueError("points_per_phase must be an integer >= 2")
    if "block" in cycles and cycles["block"].nunique() > 1:
        raise ValueError("Average one signal block at a time")
    if cycles["n_cycle"].duplicated().any():
        raise ValueError("Cycle numbers must be unique within the block")
    reserved = {
        "phase",
        "phase_fraction",
        "channel",
        "value",
        "mean",
        "std",
        "n",
        "n_cycle",
    }
    if set(groups) & reserved or len(set(groups)) != len(groups):
        raise ValueError("Grouping columns must be distinct cycle metadata")
    time = df_block["time_block"].to_numpy(dtype=float)
    if not time.size or not np.isfinite(time).all() or (np.diff(time) <= 0).any():
        raise ValueError("time_block must be finite and strictly increasing")
    progress = np.linspace(0, 1, points_per_phase)
    parts = []
    for cycle in cycles.to_dict("records"):
        bounds = np.array(
            [cycle[k] for k in ("t_inspi", "t_expi", "t_next_inspi")], dtype=float
        )
        if (
            not np.isfinite(bounds).all()
            or (np.diff(bounds) <= 0).any()
            or bounds[0] < time[0]
            or bounds[-1] > time[-1]
        ):
            raise ValueError(
                f"Cycle {cycle['n_cycle']} has invalid or out-of-range boundaries"
            )
        right = np.minimum(np.searchsorted(time, bounds), len(time) - 1)
        left = np.maximum(right - 1, 0)
        indices = np.where(
            np.abs(time[right] - bounds) < np.abs(time[left] - bounds), right, left
        )
        if any(b <= a for a, b in zip(indices[:-1], indices[1:], strict=True)):
            raise ValueError(
                f"Cycle {cycle['n_cycle']} has a phase shorter than one sample"
            )
        for phase, first, last in (
            ("inspiration", indices[0], indices[1]),
            ("expiration", indices[1], indices[2]),
        ):
            phase_time = time[first : last + 1]
            target = phase_time[0] + progress * (phase_time[-1] - phase_time[0])
            for channel in channels:
                raw = df_block[channel].iloc[first : last + 1].to_numpy(dtype=float)
                values = (
                    np.interp(target, phase_time, raw)
                    if np.isfinite(raw).all()
                    else np.full(points_per_phase, np.nan)
                )
                part = pd.DataFrame(
                    dict(
                        n_cycle=cycle["n_cycle"],
                        phase=phase,
                        phase_fraction=progress,
                        channel=channel,
                        value=values,
                    )
                )
                for name in groups:
                    part[name] = cycle[name]
                parts.append(part)
    columns = ["n_cycle", "phase", "phase_fraction", "channel", "value", *groups]
    waveforms = (
        pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=columns)
    )
    keys = [*groups, "phase", "phase_fraction", "channel"]
    if waveforms.empty:
        template = pd.DataFrame(columns=[*keys, "mean", "std", "n"])
    else:
        template = (
            waveforms.groupby(keys, dropna=False, observed=True)["value"]
            .agg(["mean", "std", "count"])
            .reset_index()
            .rename(columns={"count": "n"})
        )
    return dict(waveforms=waveforms, template=template)
