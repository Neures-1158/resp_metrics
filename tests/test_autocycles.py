"""Automatic INSPI and EXPI markers."""

from pathlib import Path

import numpy as np
import pytest

from resp_metrics import compute_from_labchart
from resp_metrics.autocycles import (
    _running_percentile,
    detect_flow_cycles,
    detect_pes_cycles,
)

DATA = Path(__file__).resolve().parents[1] / "examples/data"


def breathing(fs=200.0, period=4.0, n=10):
    t = np.arange(0, period * n, 1 / fs)
    phase = (t % period) / period
    flow = -np.sin(2 * np.pi * phase)  # inspiration negative during [0, 0.5)
    effort = np.where(phase < 0.5, -10 * np.sin(np.pi * phase / 0.5) ** 2, 0.0)
    return t, flow, effort


def test_flow_onsets_at_zero_crossings():
    t, flow, _ = breathing()
    insp, expi = detect_flow_cycles(flow, 200.0)
    assert np.allclose(np.diff(insp), 4.0, atol=0.02)
    assert np.allclose(insp % 4.0, 0.0, atol=0.02)
    assert np.allclose(expi % 4.0, 2.0, atol=0.02)


def test_flow_sign_option():
    _, flow, _ = breathing()
    insp, _ = detect_flow_cycles(-flow, 200.0, inspiratory_flow_positive=True)
    assert np.allclose(insp % 4.0, 0.0, atol=0.02)


def test_short_reversals_do_not_split_a_breath():
    t, flow, _ = breathing()
    glitch = flow.copy()
    # 50 ms of reversed flow in the middle of every inspiration and expiration.
    for middle in (1.0, 3.0):
        glitch[np.abs((t % 4.0) - middle) < 0.025] *= -1
    clean = detect_flow_cycles(flow, 200.0, lowpass_hz=None)
    merged = detect_flow_cycles(glitch, 200.0, lowpass_hz=None)
    for expected, found in zip(clean, merged, strict=True):
        assert np.array_equal(found, expected)


def test_pes_onset_precedes_the_steepest_fall():
    _, _, effort = breathing()
    insp, expi = detect_pes_cycles(effort, 200.0)
    assert len(insp) >= 8 and len(insp) == len(expi)
    assert np.all((insp % 4.0) < 0.5)  # start of the effort, not mid-fall at 0.5 s
    assert np.all(((expi % 4.0) > 1.0) & ((expi % 4.0) < 2.0))


def test_detected_cycles_match_the_annotated_unloaded_block():
    options = dict(flow_col="Flow", flow_unit="L/s")
    manual = compute_from_labchart(DATA / "labchart_file_vs.example.txt", **options)
    auto = compute_from_labchart(
        DATA / "labchart_file_vs.example.txt", cycle_source="flow", **options
    )
    assert len(auto["cycles"]) == len(manual["cycles"])
    assert np.allclose(auto["cycles"].t_inspi, manual["cycles"].t_inspi, atol=0.1)
    assert auto["analysis"]["parameters"]["cycle_source"] == "flow"
    assert "cycle_source" not in manual["analysis"]["parameters"]


def test_pes_cycles_on_the_loaded_example_keep_the_block_name():
    options = dict(flow_col="flow", pes_col="Pes", flow_unit="L/s")
    path = DATA / "labchart_file_pressures.example.txt"
    manual = compute_from_labchart(path, **options)
    auto = compute_from_labchart(path, cycle_source="pes", **options)
    assert abs(len(auto["cycles"]) - len(manual["cycles"])) <= 2
    assert (
        auto["ventilatory"]["block_name"] == manual["ventilatory"]["block_name"].iloc[0]
    ).all()


def test_invalid_sources():
    options = dict(flow_col="Flow", flow_unit="L/s")
    with pytest.raises(ValueError, match="cycle_source"):
        compute_from_labchart(
            DATA / "labchart_file_vs.example.txt", cycle_source="emg", **options
        )
    with pytest.raises(ValueError, match="pes_col"):
        compute_from_labchart(
            DATA / "labchart_file_vs.example.txt", cycle_source="pes", **options
        )


def test_running_percentile_on_a_coarse_grid_follows_the_exact_one():
    x = np.random.default_rng(0).normal(size=20_000).cumsum()
    n, step = 5_000, 10
    xs = x[::step]
    w = n // step
    padded = np.pad(xs, (w // 2, w - w // 2 - 1), mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, w)
    exact = np.interp(
        np.arange(len(x)), np.arange(len(xs)) * step, np.percentile(windows, 80, axis=1)
    )
    approx = _running_percentile(x, n, 80, step=step)
    assert np.abs(approx - exact).max() < 0.05 * np.ptp(x)
