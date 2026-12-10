import numpy as np
import pandas as pd
import pytest

from resp_metrics import series_per_cycle


def cycles():
    return pd.DataFrame(
        {
            "block": [1, 1],
            "n_cycle": [1, 2],
            "t_inspi": [0.0, 4.0],
            "t_expi": [1.5, 5.5],
            "t_next_inspi": [4.0, 8.0],
        }
    )


def test_statistics_per_cycle():
    t = np.arange(0, 8, 0.5)  # 2 Hz, a sparse external series
    v = np.r_[[10, 20, 30, 25, 15, 12, 11, 10], [10, 40, 50, 30, 20, 9, 8, 12]]
    out = series_per_cycle(cycles(), t, v, name="mu")
    first, second = out.iloc[0], out.iloc[1]
    assert first.mu_n == 8 and first.mu_max == 30 and first.mu_min_exp == 10
    assert first.mu_swing == 20 and first.mu_at_inspi == 10
    assert second.mu_max == 50 and second.mu_min_exp == 8 and second.mu_swing == 42
    assert first.mu_mean == pytest.approx(np.mean(v[:8]))


def test_missing_values_and_empty_cycles():
    t = np.array([0.5, 1.0, 2.0])
    v = np.array([np.nan, 5.0, 3.0])
    out = series_per_cycle(cycles(), t, v)
    assert out.value_n.tolist() == [2, 0]
    assert np.isnan(out.value_max.iloc[1]) and np.isnan(out.value_swing.iloc[1])
    assert out.value_swing.iloc[0] == 2.0


def test_lengths_must_match():
    with pytest.raises(ValueError):
        series_per_cycle(cycles(), [0, 1], [1])
