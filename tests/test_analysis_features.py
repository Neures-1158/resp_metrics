"""Independent duration, unit and phase-normalization scenarios."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from resp_metrics import (
    assign_conditions,
    average_cycles,
    compute_from_labchart,
    summarize_cycles,
)
from resp_metrics.batch import compute_batch, main
from resp_metrics.review_data import ReviewData

DATA = Path(__file__).resolve().parents[1] / "examples/data"


def test_effort_summaries_use_matching_durations():
    breaths = pd.DataFrame(
        dict(
            Ttot=[2.0, 4.0, 6.0, 0.0, np.nan],
            VT=[0.5, 1.0, np.nan, 1.0, 1.0],
            VTe=[0.4, np.nan, 0.8, 1.0, 1.0],
            PTPes=[10.0, 20.0, np.nan, 100.0, 100.0],
            PTPga_exp=[-1.0, np.nan, 5.0, 100.0, 100.0],
            WOB=[1.0, 3.0, 5.0, 100.0, 100.0],
            dPes=[10.0, 20.0, np.nan, 30.0, np.inf],
        )
    )
    row = summarize_cycles(breaths).iloc[0]
    assert row["PTPes_per_min"] == 300
    assert row["PTPes_mean"] == 15
    assert row["PTPes_duration_s"] == 6
    assert row["PTPes_n"] == 2
    assert row["PTPga_exp_mean"] == 2
    assert row["PTPga_exp_per_min"] == 30
    assert row["WOB_per_min"] == 45
    assert row["WOB_per_L"] == pytest.approx(4 / 1.5)
    assert row["WOB_volume_duration_s"] == 6
    assert row["VE_exp"] == pytest.approx(60 * 1.2 / 8)
    assert row["expired_duration_s"] == 8
    assert row["dPes_mean"] == 20
    assert row["dPes_median"] == 20
    empty = summarize_cycles(breaths.iloc[:0]).iloc[0]
    assert pd.isna(empty["VE_exp"]) and pd.isna(empty["WOB_per_L"])
    assert empty["PTPes_n"] == 0
    assert pd.isna(empty["PTPes_mean"])


def cycles():
    return pd.DataFrame(
        dict(
            block=[1, 1, 1, 2],
            n_cycle=[1, 2, 3, 1],
            t_inspi=[0.0, 2.0, 4.0, 0.0],
            t_expi=[1.0, 3.0, 5.0, 1.0],
            t_next_inspi=[2.0, 4.0, 6.0, 2.0],
        )
    )


def test_protocol_adjacent_windows_complete_breaths():
    windows = pd.DataFrame(
        dict(
            block=[1, 1, 2],
            condition=["rest", "load", "rest"],
            start=[0.0, 3.0, 0.0],
            end=[3.0, 6.0, 2.0],
        )
    )
    result = assign_conditions(cycles(), windows)
    assert result.loc[0, "condition"] == "rest"
    assert pd.isna(result.loc[1, "condition"])
    assert result.loc[2, "condition"] == "load"
    assert result.loc[2, "time_in_condition"] == 1
    assert result.loc[3, "condition"] == "rest"
    assert "condition" not in cycles()
    assert assign_conditions(cycles().iloc[:0], windows).empty
    assert assign_conditions(cycles(), windows.iloc[:0])["condition"].isna().all()
    touching = pd.DataFrame(
        dict(block=[1, 1], condition=["A", "B"], start=[0.0, 2.0], end=[2.0, 6.0])
    )
    assert assign_conditions(cycles(), touching).loc[1, "condition"] == "B"


@pytest.mark.parametrize("start,end", [(0, 0), (2, 1), (np.nan, 2), (0, np.inf)])
def test_invalid_window_bounds(start, end):
    with pytest.raises(ValueError, match="bounds"):
        assign_conditions(
            cycles(),
            pd.DataFrame(dict(block=[1], condition=["A"], start=[start], end=[end])),
        )


def test_reject_ambiguous_protocol():
    windows = pd.DataFrame(
        dict(block=[1, 1], condition=["A", "B"], start=[0, 1], end=[2, 3])
    )
    with pytest.raises(ValueError, match="overlap"):
        assign_conditions(cycles(), windows)
    with pytest.raises(ValueError, match="nonempty"):
        assign_conditions(cycles(), windows.assign(condition=""))
    with pytest.raises(ValueError, match="columns"):
        assign_conditions(cycles(), pd.DataFrame())
    with pytest.raises(ValueError, match="Cycles require"):
        assign_conditions(pd.DataFrame(), windows)


@pytest.fixture
def signals():
    time = np.linspace(0, 9, 91)
    value = np.interp(time, [0, 1, 3, 5, 9], [0, 1, 0, 3, 0])
    frame = pd.DataFrame(dict(time_block=time, signal=value))
    cycle = pd.DataFrame(
        dict(
            n_cycle=[1, 2],
            t_inspi=[0.0, 3.0],
            t_expi=[1.0, 5.0],
            t_next_inspi=[3.0, 9.0],
            condition=["A", "B"],
        )
    )
    return frame, cycle


def test_phase_normalized_template_and_amplitude(signals):
    frame, selected = signals
    result = average_cycles(frame, selected, ["signal"], points_per_phase=3)
    inspiration = result["template"].query('phase == "inspiration"')
    np.testing.assert_allclose(inspiration["mean"], [0, 1, 2])
    np.testing.assert_allclose(inspiration["std"], [0, np.sqrt(0.5), np.sqrt(2)])
    assert (inspiration["n"] == 2).all()
    assert len(result["waveforms"]) == 12
    grouped = average_cycles(
        frame, selected, ["signal"], points_per_phase=3, by="condition"
    )["template"]
    assert set(grouped["condition"]) == {"A", "B"}
    assert grouped["std"].isna().all()
    empty = average_cycles(frame, selected.iloc[:0], ["signal"])
    assert empty["template"].empty and empty["waveforms"].empty


def test_missing_signal_phase_is_not_bridged(signals):
    frame, selected = signals
    frame.loc[5, "signal"] = np.nan
    template = average_cycles(frame, selected, ["signal"], points_per_phase=3)[
        "template"
    ]
    assert (template.query('phase == "inspiration"')["n"] == 1).all()
    assert (template.query('phase == "expiration"')["n"] == 2).all()


@pytest.mark.parametrize(
    "change,match",
    [
        ("outside", "out-of-range"),
        ("reversed", "invalid"),
        ("duplicate", "unique"),
        ("time", "strictly"),
        ("block", "one signal"),
    ],
)
def test_template_validation(signals, change, match):
    frame, selected = signals
    if change == "outside":
        selected.loc[1, "t_next_inspi"] = 100
    if change == "reversed":
        selected.loc[0, "t_expi"] = 0
    if change == "duplicate":
        selected["n_cycle"] = 1
    if change == "time":
        frame.loc[1, "time_block"] = 0
    if change == "block":
        selected["block"] = [1, 2]
    with pytest.raises(ValueError, match=match):
        average_cycles(frame, selected, ["signal"])


def test_batch_logs_errors_and_exports_public_data(tmp_path):
    source = DATA / "labchart_file_vs.example.txt"
    windows = pd.DataFrame(
        dict(
            block=[1, 1],
            condition=["early", "empty"],
            start=[0.0, 42.0],
            end=[20.0, 43.0],
        )
    )
    windows.to_csv(tmp_path / "windows.csv", index=False)
    data = ReviewData(source, flow_col="Flow")
    state = data.load(tmp_path / "review.json")
    state["decisions"]["1:1"] = dict(status="excluded", reason="test selection")
    data.save(tmp_path / "review.json", state)
    records = pd.DataFrame(
        dict(
            source=[str(source), "missing.txt", str(source)],
            participant=["001", "002", "003"],
            session=["A"] * 3,
            condition=["", "rest", "rest"],
            windows=["windows.csv", "", ""],
            review_file=["", "", "review.json"],
        )
    )
    records.to_csv(tmp_path / "records.csv", index=False)
    result = compute_batch(
        tmp_path / "records.csv",
        options=dict(flow_col="Flow"),
        output_dir=tmp_path / "out",
        template_channels=["Flow"],
        points_per_phase=5,
    )
    assert result["log"]["status"].tolist() == ["success", "error", "success"]
    assert (
        result["summary"]
        .query('participant == "001" and condition == "empty"')
        .iloc[0]["n_cycles"]
        == 0
    )
    assert result["summary"].query('participant == "003"').iloc[0]["n_cycles"] == 10
    assert (result["run_dir"] / "batch_log.csv").exists()
    run = result["run_dir"] / result["log"].iloc[0]["run_dir"]
    assert list(run.glob("*_template_block1.csv"))
    manifest = json.loads((run / "manifest.json").read_text())
    assert manifest["analysis"]["batch"]["participant"] == "001"
    assert manifest["analysis"]["batch"]["windows"][0]["condition"] == "early"
    selected = pd.read_csv(next(run.glob("*_retained_block1.csv")))
    assert {"condition", "time_in_condition", "VE_exp"}.issubset(selected.columns)
    again = compute_batch(
        records.iloc[[1]], options=dict(flow_col="Flow"), output_dir=tmp_path / "out"
    )
    assert again["run_dir"] != result["run_dir"]
    assert again["summary"].empty


def test_batch_reports_records_without_complete_cycles(tmp_path):
    source = DATA / "labchart_file_vs.example.txt"
    records = pd.DataFrame(
        dict(source=[str(source)] * 2, participant=["001", "002"], session=["A"] * 2)
    )
    override = tmp_path / "options.json"
    override.write_text(json.dumps(dict(insp_label="I")))
    records["options_file"] = ["", str(override)]
    result = compute_batch(
        records, options=dict(flow_col="Flow"), output_dir=tmp_path / "out"
    )
    log = result["log"]
    assert log["status"].tolist() == ["success", "empty"]
    assert log["error"].iloc[0] == ""
    empty = log.iloc[1]
    assert (empty["n_total"], empty["n_inspi"], empty["n_expi"]) == (0, 0, 11)
    assert empty["unpaired_expiration"] == 11
    assert empty["marker_like_comment"] == 12
    assert empty["error"] == (
        "No complete cycle: read 0 'I' and 11 'EXPI' markers; "
        "unpaired_expiration=11, marker_like_comment=12"
    )
    assert (result["run_dir"] / empty["run_dir"] / "manifest.json").exists()


def test_batch_cli_and_per_record_options(tmp_path, monkeypatch):
    override = tmp_path / "options.json"
    override.write_text(json.dumps(dict(flow_col="flow", pes_col="Pes", pga_col="Pga")))
    records = pd.DataFrame(
        [
            dict(
                source=str(DATA / "labchart_file_pressures.example.txt"),
                participant="P",
                session="S",
                options_file="options.json",
            )
        ]
    )
    records.to_csv(tmp_path / "records.csv", index=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "resp-metrics-batch",
            str(tmp_path / "records.csv"),
            "--output",
            str(tmp_path / "out"),
        ],
    )
    main()
    summary = pd.read_csv(next((tmp_path / "out").glob("*/summary.csv")))
    assert "PTPes_per_min" in summary
    bad = records.assign(source="missing.txt")
    bad.to_csv(tmp_path / "bad.csv", index=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "resp-metrics-batch",
            str(tmp_path / "bad.csv"),
            "--output",
            str(tmp_path / "out"),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    with pytest.raises(ValueError):
        compute_batch(pd.DataFrame(), output_dir=tmp_path)


def test_batch_requires_an_explicit_review_file_to_exist(tmp_path):
    records = pd.DataFrame(
        [
            dict(
                source=str(DATA / "labchart_file_vs.example.txt"),
                participant="P",
                session="S",
                review_file=str(tmp_path / "missing.review.json"),
            )
        ]
    )
    result = compute_batch(
        records, options=dict(flow_col="Flow"), output_dir=tmp_path / "out"
    )
    assert result["log"].iloc[0]["status"] == "error"
    assert "Review file not found" in result["log"].iloc[0]["error"]
    assert result["summary"].empty


@pytest.mark.parametrize("mechanical", [False, True])
def test_expired_metrics_with_both_flow_conventions(mechanical):
    from resp_metrics import compute_from_labchart

    source = DATA / (
        "labchart_file.example.txt" if mechanical else "labchart_file_vs.example.txt"
    )
    result = compute_from_labchart(
        source,
        flow_col="Flow",
        flow_unit="L/min" if mechanical else "L/s",
        pressure_col="Pressure",
        mechanically_ventilated=mechanical,
    )
    frame = result["ventilatory"]
    np.testing.assert_allclose(frame["VE_exp"], frame["BF"] * frame["VTe"])
    np.testing.assert_allclose(frame["VT_minus_VTe"], frame["VT"] - frame["VTe"])
    np.testing.assert_allclose(frame["VTe_VT"], frame["VTe"] / frame["VT"])


def test_empty_recording_schema_produces_zero_summary(tmp_path):
    empty = pd.DataFrame(columns=["Ttot", "VT", "VTe", "PTPes", "WOB", "dPes"])
    row = summarize_cycles(empty).iloc[0]
    assert row["n_cycles"] == 0 and row["PTPes_n"] == 0
    assert pd.isna(row["VE_exp"]) and pd.isna(row["WOB_per_L"])
    path = tmp_path / "unmarked.txt"
    with (DATA / "labchart_file_vs.example.txt").open() as stream:
        lines = [next(stream) for _ in range(30)]
    path.write_text("".join(lines))
    records = pd.DataFrame(
        [dict(source=str(path), participant="P", session="unmarked")]
    )
    batch = compute_batch(
        records,
        options=dict(flow_col="Flow"),
        output_dir=tmp_path / "out",
        template_channels=["Flow"],
    )
    assert batch["log"].iloc[0]["status"] == "empty"
    assert batch["log"].iloc[0]["error"].startswith("No complete cycle: read 0")
    assert batch["summary"].iloc[0]["n_cycles"] == 0


def test_flow_lowpass_is_zero_phase_and_recorded():
    from resp_metrics.utils import lowpass_zero_phase

    fs = 1000.0
    t = np.arange(0, 4, 1 / fs)
    slow = np.sin(2 * np.pi * 0.5 * t)
    noisy = slow + 0.3 * np.sin(2 * np.pi * 80 * t)
    filtered = lowpass_zero_phase(noisy, fs, 20)
    assert np.max(np.abs(filtered[200:-200] - slow[200:-200])) < 0.01
    assert np.argmax(filtered[:1000]) == np.argmax(slow[:1000])  # no lag
    with pytest.raises(ValueError, match="flow_lowpass_hz"):
        lowpass_zero_phase(noisy, fs, 600)

    raw = compute_from_labchart(
        DATA / "labchart_file_vs.example.txt", flow_col="Flow", flow_unit="L/s"
    )
    smooth = compute_from_labchart(
        DATA / "labchart_file_vs.example.txt",
        flow_col="Flow",
        flow_unit="L/s",
        flow_lowpass_hz=20,
    )
    assert smooth["analysis"]["parameters"]["flow_lowpass_hz"] == 20.0
    assert "flow_lowpass_hz" not in raw["analysis"]["parameters"]
    assert smooth["ventilatory"]["VT"].to_numpy() == pytest.approx(
        raw["ventilatory"]["VT"].to_numpy(), rel=0.02
    )


def test_review_shows_raw_flow_behind_the_filtered_one():
    pytest.importorskip("plotly")
    from resp_metrics.review_data import ReviewData
    from resp_metrics.review_plot import cycle_figure, overview_figure

    data = ReviewData(
        DATA / "labchart_file_vs.example.txt",
        flow_col="Flow",
        flow_unit="L/s",
        flow_lowpass_hz=20,
    )
    block = data.blocks[0]
    assert "Flow_raw" in data.frames[block]
    number = data.result["cycles"][block]["n_cycle"].iloc[0]
    names = [trace.name for trace in cycle_figure(data, block, number, ["Flow"]).data]
    assert names[:2] == ["Flow (raw)", "Flow"]
    assert overview_figure(data, block, number).data[-1].name == "Flow"
