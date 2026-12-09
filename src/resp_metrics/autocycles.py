"""Automatic INSPI and EXPI markers from the flow or the oesophageal pressure.

The detected onsets replace the cycle comments of a block, so cycles,
quality checks, review and exports work as with manual markers. They are
meant to be checked in the review window before export.
"""

import heapq

import numpy as np
import pandas as pd

from .utils import lowpass_zero_phase

__all__ = [
    "CYCLE_SOURCES",
    "detect_flow_cycles",
    "detect_pes_cycles",
    "with_detected_cycles",
]

CYCLE_SOURCES = ("comments", "flow", "pes")


def _merge_phases(bounds, cumulative, threshold, min_len):
    """Start samples of the phases left after merging the small or short ones.

    The smallest is merged first, together with its two neighbours, which have
    the same sign. A heap keeps this fast on long blocks without breathing.
    """
    starts, ends = bounds[:-1].tolist(), bounds[1:].tolist()
    n = len(starts)
    before, after = list(range(-1, n - 1)), list(range(1, n)) + [-1]
    alive, heap = [True] * n, []

    def push(i):
        if before[i] < 0 or after[i] < 0:
            return
        volume = abs(cumulative[ends[i]] - cumulative[starts[i]])
        if volume < threshold or ends[i] - starts[i] < min_len:
            heapq.heappush(heap, (volume, starts[i], ends[i], i))

    for i in range(n):
        push(i)
    while heap:
        _, _, end, i = heapq.heappop(heap)
        if not alive[i] or end != ends[i]:
            continue  # merged or extended since it was queued
        left, right = before[i], after[i]
        ends[left] = ends[right]
        alive[i] = alive[right] = False
        after[left] = after[right]
        if after[left] >= 0:
            before[after[left]] = left
        push(left)
    return np.array([starts[i] for i in range(n) if alive[i]])


def detect_flow_cycles(
    flow,
    fs,
    *,
    inspiratory_flow_positive=False,
    lowpass_hz=10.0,
    min_volume_frac=0.15,
    min_phase_s=0.2,
):
    """Inspiration and expiration onsets (s) at flow zero crossings.

    Phases with a volume below ``min_volume_frac`` of the typical phase
    volume, or shorter than ``min_phase_s``, are merged with their neighbours,
    smallest first.
    """
    s = np.asarray(flow, float)
    s = np.nan_to_num(s if inspiratory_flow_positive else -s)
    if len(s) < 3:
        return np.array([]), np.array([])
    if lowpass_hz and lowpass_hz < fs / 2:
        s = lowpass_zero_phase(s, fs, lowpass_hz)
    positive = s > 0
    edges = np.flatnonzero(positive[1:] != positive[:-1]) + 1
    bounds = np.concatenate([[0], edges, [len(s)]])
    cumulative = np.concatenate([[0.0], np.cumsum(s) / fs])
    if len(bounds) < 4:
        return np.array([]), np.array([])
    volumes = np.abs(np.diff(cumulative[bounds]))
    big = np.sort(volumes[volumes > 0])
    threshold = min_volume_frac * np.median(big[len(big) // 2 :]) if len(big) else 0.0
    starts = _merge_phases(bounds, cumulative, threshold, min_phase_s * fs)
    signs = positive[starts]
    # A phase cut by the block start has no true onset.
    insp = starts[signs][1:] if signs[0] else starts[signs]
    expi = starts[~signs][1:] if not signs[0] else starts[~signs]
    return insp / fs, expi / fs


def _running_percentile(x, n, q, step=10, points_per_window=50):
    xs = x[::step]
    w = max(1, min(n // step, len(xs)))
    padded = np.pad(xs, (w // 2, w - w // 2 - 1), mode="edge")
    # Evaluating every window would need len(xs) * w values in memory.
    hop = max(1, w // points_per_window)
    centers = np.arange(0, len(xs), hop)
    windows = np.lib.stride_tricks.sliding_window_view(padded, w)[centers]
    out = np.percentile(windows, q, axis=1)
    return np.interp(np.arange(len(x)), centers * step, out)


def detect_pes_cycles(
    pes,
    fs,
    *,
    smooth_hz=2.0,
    window_s=15.0,
    low_q=10,
    high_q=80,
    down=0.3,
    up=0.7,
    slope_frac=0.2,
    min_phase_s=0.3,
):
    """Inspiration and expiration onsets (s) from the oesophageal pressure.

    Breaths are found by hysteresis on Pes low-passed at ``smooth_hz``, with
    thresholds at ``down`` and ``up`` of the range between running
    percentiles over ``window_s``. The inspiration onset is where the fall
    in Pes (low-passed at 5 Hz) first exceeds ``slope_frac`` of its steepest
    slope, going back from that slope; the expiration onset is the same rule
    on the rise. This marks the start of the inspiratory effort, also under
    load when flow lags behind it.
    """
    x = np.asarray(pes, float)
    if len(x) < 3 or not np.isfinite(x).any():
        return np.array([]), np.array([])
    index = np.arange(len(x))
    ok = np.isfinite(x)
    x = np.interp(index, index[ok], x[ok])
    smooth = lowpass_zero_phase(x, fs, min(smooth_hz, fs / 2.5))
    slope = np.gradient(lowpass_zero_phase(x, fs, min(5.0, fs / 2.5))) * fs
    n = int(window_s * fs)
    high = _running_percentile(smooth, n, high_q)
    low = _running_percentile(smooth, n, low_q)
    lo_t, hi_t = low + down * (high - low), low + up * (high - low)
    state, falls, rises = 0, [], []
    for i in np.flatnonzero((smooth < lo_t) | (smooth > hi_t)):
        if state == 0 and smooth[i] < lo_t[i]:
            state = 1
            falls.append(i)
        elif state == 1 and smooth[i] > hi_t[i]:
            state = 0
            rises.append(i)
    rises = np.array(rises, dtype=int)
    insp, expi = [], []
    for d in falls:
        before = rises[rises < d]
        start = before[-1] if len(before) else max(0, d - int(4 * fs))
        seg = slope[start : d + 1]
        after = rises[rises > d]
        if len(seg) < 3 or not len(after):
            continue
        k = int(np.argmin(seg))
        back = np.flatnonzero(seg[: k + 1] > slope_frac * seg[k])
        onset = start + (back[-1] + 1 if len(back) else 0)
        seg = slope[d : after[0] + 1]
        k = int(np.argmax(seg))
        back = np.flatnonzero(seg[: k + 1] < slope_frac * seg[k])
        relax = d + (back[-1] + 1 if len(back) else 0)
        if relax - onset >= min_phase_s * fs:
            insp.append(onset / fs)
            expi.append(relax / fs)
    return np.array(insp), np.array(expi)


def with_detected_cycles(
    lc,
    comments,
    blocks,
    source,
    *,
    flow_col,
    pes_col,
    inspiratory_flow_positive,
    insp_label,
    expi_label,
    flow_lowpass_hz=None,
):
    """Comments table with the markers of ``blocks`` replaced by detected ones.

    Other comments, such as block names, are kept.
    """
    if source not in CYCLE_SOURCES:
        raise ValueError(f"cycle_source must be one of {CYCLE_SOURCES}, got {source!r}")
    if source == "comments":
        return comments
    if source == "pes" and pes_col is None:
        raise ValueError("cycle_source='pes' needs pes_col")
    markers = {insp_label.strip().casefold(), expi_label.strip().casefold()}
    text = comments["Comment"].astype(str).str.strip().str.casefold()
    keep = ~(comments["block"].isin(blocks) & text.isin(markers))
    rows = [comments[keep]]
    for block in blocks:
        frame = lc.get_block_df(block)
        t = frame["time_block"].to_numpy(dtype=float)
        if len(t) < 3:
            continue
        fs = 1.0 / np.median(np.diff(t))
        if source == "flow":
            insp, expi = detect_flow_cycles(
                frame[flow_col].to_numpy(dtype=float),
                fs,
                inspiratory_flow_positive=inspiratory_flow_positive,
                lowpass_hz=flow_lowpass_hz or 10.0,
            )
        else:
            insp, expi = detect_pes_cycles(frame[pes_col].to_numpy(dtype=float), fs)
        for times, label in ((insp, insp_label), (expi, expi_label)):
            idx = np.clip(np.searchsorted(t, t[0] + times), 0, len(t) - 1)
            found = frame.iloc[idx].reindex(columns=["Time", "time_block", "time_abs"])
            found["block"] = block
            found["Comment"] = label
            rows.append(found)
    out = pd.concat(rows, ignore_index=True)
    return out.sort_values(["block", "time_block"], kind="stable").reset_index(
        drop=True
    )
