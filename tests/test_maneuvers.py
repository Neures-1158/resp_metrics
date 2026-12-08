import numpy as np
import pandas as pd
import pytest
from labchart_parser import LabChartFile

from resp_metrics.maneuvers import maneuvers_from_labchart, stim_onsets

FS = 1000


def _recording(blocks):
    frames = []
    for number, (comment, pes, pga, stim) in enumerate(blocks, start=1):
        n = len(pes)
        t = np.arange(n) / FS
        comments = [None] * n
        comments[n // 2] = comment
        frames.append(
            pd.DataFrame(
                dict(
                    Time=t,
                    Pes=pes,
                    Pga=pga,
                    Stim=stim,
                    Comment=comments,
                    block=number,
                    time_abs=t,
                    time_block=t,
                )
            )
        )
    return LabChartFile(pd.concat(frames, ignore_index=True), {"blocks": []})


def test_mip_takes_the_best_one_second_mean_and_twitch_the_swing():
    n = 4000
    pes = np.zeros(n)
    pes[1000:2500] = -60.0
    pes[1500] = -90.0  # a spike: the peak, not the 1 s mean
    pga = -0.5 * pes
    twitch_pes = np.full(n, -2.0)
    twitch_pga = np.full(n, 5.0)
    stim = np.zeros(n)
    stim[1000:1002] = 5.0
    twitch_pes[1020:1080] = -12.0
    twitch_pga[1020:1080] = 9.0
    lc = _recording(
        [
            ("t_mip_1", pes, pga, np.zeros(n)),
            ("r_stim_100", twitch_pes, twitch_pga, stim),
            ("suppr", twitch_pes, twitch_pga, stim),
        ]
    )
    out = maneuvers_from_labchart(lc, pes_col="Pes", pga_col="Pga", stim_col="Stim")
    mip = out["mip"].iloc[0]
    assert mip["Pes_peak"] == -90.0
    assert mip["Pes_1s"] == pytest.approx(-60.03, abs=0.01)
    assert mip["Pdi_1s"] == pytest.approx(90.0, abs=0.1)
    twitch = out["twitch"]
    assert list(twitch["block"]) == [2]
    row = twitch.iloc[0]
    assert row["t_stim"] == 1.0
    assert row["dPes_tw"] == pytest.approx(10.0)
    assert row["dPga_tw"] == pytest.approx(4.0)
    assert row["dPdi_tw"] == pytest.approx(14.0)


def test_stim_onsets_merge_edges_within_the_refractory_period():
    stim = np.zeros(1000)
    stim[[100, 103, 500]] = 5.0
    assert list(stim_onsets(stim, FS)) == [100, 500]


def test_a_pressure_channel_is_required():
    with pytest.raises(ValueError, match="pressure"):
        maneuvers_from_labchart(
            _recording([("mip", np.zeros(10), np.zeros(10), np.zeros(10))])
        )


def test_page_and_options(tmp_path):
    from resp_metrics.batch import validate_options
    from resp_metrics.maneuver_page import maneuver_page

    n = 3000
    stim = np.zeros(n)
    stim[1000] = 5.0
    pes = np.full(n, -2.0)
    pes[1030:1060] = -10.0
    lc = _recording(
        [
            ("t_mip_1", -40 + 0 * pes, 20 + 0 * pes, np.zeros(n)),
            ("stim", pes, -pes, stim),
        ]
    )
    settings = dict(pes_col="Pes", pga_col="Pga", stim_col="Stim")
    result = maneuvers_from_labchart(lc, **settings)
    page = maneuver_page(lc, result, settings, "MIP and twitches")
    assert page.count("plotly-graph-div") == 2 and "t_mip_1" in page
    assert validate_options(
        {"flow_col": "Flow", "stim_col": "Stim", "mip_label": "mip"}
    )


def test_stimulation_artefact_stays_out_of_baseline_and_peak():
    n = 3000
    stim = np.zeros(n)
    stim[1000] = 5.0
    pga = np.full(n, 5.0)
    pga[999:1004] = -20.0  # artefact from -0.1 to +0.4 ms at 10 kHz, here 1 kHz
    pga[1020:1080] = 9.0
    pes = np.full(n, -2.0)
    lc = _recording([("r_stim", pes, pga, stim)])
    row = maneuvers_from_labchart(lc, pes_col="Pes", pga_col="Pga", stim_col="Stim")[
        "twitch"
    ].iloc[0]
    assert row["Pga_base"] == 5.0 and row["dPga_tw"] == pytest.approx(4.0)
