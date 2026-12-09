"""Maximal inspiratory manoeuvres (MIP) and twitch pressures in blocks without cycles.

A block is a MIP block when one of its comments contains ``mip_label``. Every
rising edge of the stimulation channel is a twitch. Blocks with an excluded
comment are skipped. Pressures are in cmH2O. When ``pdi_col`` is not given,
Pdi is computed as Pga − Pes.

Inspiratory efforts lower Pmo and Pes and raise Pga and Pdi, so the extreme
of each channel is taken in that direction.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

__all__ = ["maneuvers_from_labchart", "compute_maneuvers"]

# Output name: sign of an inspiratory effort (-1: pressure falls).
_DIRECTION = {"Pmo": -1, "Pes": -1, "Pga": 1, "Pdi": 1}


def _pressures(frame, pressure_col, pes_col, pga_col, pdi_col):
    out = {}
    for name, column in (("Pmo", pressure_col), ("Pes", pes_col), ("Pga", pga_col)):
        if column:
            out[name] = frame[column].to_numpy(float)
    if pdi_col:
        out["Pdi"] = frame[pdi_col].to_numpy(float)
    elif "Pes" in out and "Pga" in out:
        out["Pdi"] = out["Pga"] - out["Pes"]
    return out


def stim_onsets(stim, fs, threshold=1.0, refractory_s=0.1):
    """Sample indices where the stimulation channel rises above ``threshold``.

    Edges closer than ``refractory_s`` to the previous one belong to the same
    stimulation and are ignored.
    """
    above = np.asarray(stim, float) > threshold
    edges = np.flatnonzero(above[1:] & ~above[:-1]) + 1
    kept, last = [], -np.inf
    for edge in edges:
        if edge - last >= refractory_s * fs:
            kept.append(int(edge))
            last = edge
    return np.array(kept, dtype=int)


def _mip_row(signals, fs, window_s):
    row = {}
    width = max(1, int(round(window_s * fs)))
    for name, x in signals.items():
        sign = _DIRECTION[name]
        y = sign * x
        row[f"{name}_peak"] = sign * float(np.nanmax(y))
        if len(y) >= width:
            total = np.concatenate([[0.0], np.cumsum(np.nan_to_num(y))])
            means = (total[width:] - total[:-width]) / width
            start = int(np.argmax(means))
            row[f"{name}_1s"] = sign * float(means[start])
            row[f"{name}_1s_start"] = start / fs
        else:
            row[f"{name}_1s"] = np.nan
            row[f"{name}_1s_start"] = np.nan
    return row


def _twitch_row(signals, fs, onset, baseline_s, gap_s, delay_s, window_s):
    row = {}
    end = onset - int(round(gap_s * fs))
    b0 = max(0, end - int(round(baseline_s * fs)))
    w0 = onset + int(round(delay_s * fs))
    w1 = onset + int(round(window_s * fs))
    for name, x in signals.items():
        sign = _DIRECTION[name]
        base = float(np.nanmean(x[b0:end])) if end > b0 else np.nan
        segment = x[w0:w1]
        if not len(segment) or np.isnan(base):
            peak = amplitude = np.nan
        else:
            peak = sign * float(np.nanmax(sign * segment))
            amplitude = sign * (peak - base)
        row[f"{name}_base"] = base
        row[f"d{name}_tw"] = amplitude
    return row


def maneuvers_from_labchart(
    lc,
    *,
    pressure_col=None,
    pes_col=None,
    pga_col=None,
    pdi_col=None,
    stim_col=None,
    block=None,
    mip_label="mip",
    exclude_labels=("suppr", "supp"),
    stim_threshold=1.0,
    mip_window_s=1.0,
    twitch_baseline_s=0.05,
    twitch_gap_s=0.001,
    twitch_delay_s=0.005,
    twitch_window_s=0.3,
):
    """Return ``{"mip": DataFrame, "twitch": DataFrame}`` for a parsed recording.

    MIP rows give, per pressure, the peak and the best mean over
    ``mip_window_s`` (``*_1s``) with its start time in the block. Twitch rows
    give, per stimulation, the baseline mean over the ``twitch_baseline_s``
    ending ``twitch_gap_s`` before the pulse (the stimulation artefact can
    start a fraction of a millisecond before the detected edge) and the amplitude from it to the peak found between
    ``twitch_delay_s`` and ``twitch_window_s`` after the pulse (positive for
    an inspiratory swing).
    """
    if not any((pressure_col, pes_col, pga_col, pdi_col)):
        raise ValueError("Select at least one pressure channel")
    blocks = (
        lc.blocks if block is None else block if isinstance(block, list) else [block]
    )
    mip_rows, twitch_rows = [], []
    excluded = {label.casefold() for label in exclude_labels}
    data = lc._data
    ids = data["block"].to_numpy()
    for number in blocks:
        rows = np.flatnonzero(ids == number)
        frame = data.iloc[rows[0] : rows[-1] + 1] if len(rows) else data.iloc[:0]
        if len(frame) < 2:
            continue
        comments = [str(c).strip() for c in frame["Comment"].dropna()]
        lowered = [c.casefold() for c in comments]
        if any(c in excluded for c in lowered):
            continue
        time = frame["time_block"].to_numpy(float)
        fs = 1.0 / float(np.median(np.diff(time)))
        signals = _pressures(frame, pressure_col, pes_col, pga_col, pdi_col)
        label = comments[0] if comments else f"Block {number}"
        if any(mip_label.casefold() in c for c in lowered):
            mip_rows.append(
                dict(
                    block=number,
                    block_name=label,
                    **_mip_row(signals, fs, mip_window_s),
                )
            )
        if stim_col:
            onsets = stim_onsets(frame[stim_col].to_numpy(float), fs, stim_threshold)
            for n, onset in enumerate(onsets, start=1):
                twitch_rows.append(
                    dict(
                        block=number,
                        block_name=label,
                        n_stim=n,
                        t_stim=float(time[onset]),
                        **_twitch_row(
                            signals,
                            fs,
                            onset,
                            twitch_baseline_s,
                            twitch_gap_s,
                            twitch_delay_s,
                            twitch_window_s,
                        ),
                    )
                )
    return {"mip": pd.DataFrame(mip_rows), "twitch": pd.DataFrame(twitch_rows)}


def load_recording(path, channels, adichtion=None, labchart_formulas=None):
    """Parse a text export, or convert the listed channels of an ``.adicht`` file.

    ``labchart_formulas`` is described in ``compute_from_labchart``.
    """
    import tempfile

    from ._adicht import export_adicht, in_process, read_adicht, read_adichtion_export
    from .api import load_labchart

    path = Path(path)
    if path.suffix.lower() != ".adicht":
        if labchart_formulas:
            raise ValueError("labchart_formulas needs a native .adicht recording")
        return load_labchart(path)
    if in_process(adichtion):
        return read_adicht(path, channels, labchart_formulas)[0]
    if labchart_formulas:
        raise ValueError(
            "labchart_formulas needs the adichtion library in this environment"
        )
    with tempfile.TemporaryDirectory(prefix="resp-metrics-") as directory:
        converted = Path(directory) / "recording.txt"
        export_adicht(path, converted, adichtion, channels)
        return read_adichtion_export(converted)


def maneuver_channels(options):
    """Channels a measurement with ``options`` reads."""
    keys = ("pressure_col", "pes_col", "pga_col", "pdi_col", "stim_col")
    return [options[key] for key in keys if options.get(key)]


def compute_maneuvers(path, *, adichtion=None, labchart_formulas=None, **options):
    """Read a LabChart text export or a native ``.adicht`` file and measure it."""
    lc = load_recording(path, maneuver_channels(options), adichtion, labchart_formulas)
    return maneuvers_from_labchart(lc, **options)
