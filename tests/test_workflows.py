"""Public-file regressions and complete analysis runs."""

import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from resp_metrics import compute_from_labchart, effort_from_cycles, summarize_cycles
from resp_metrics.cycles import _cycles_with_quality

DATA = Path(__file__).resolve().parents[1] / "examples/data"
SPONT = DATA / "labchart_file_vs.example.txt"
MECH = DATA / "labchart_file.example.txt"
PRESS = DATA / "labchart_file_pressures.example.txt"


def test_public_reference_cycles():
    spont = compute_from_labchart(SPONT, flow_col="Flow")
    row = spont["ventilatory"].iloc[0]
    assert row["VT"] == pytest.approx(0.3248327093055, abs=1e-10)
    assert row["VTe"] == pytest.approx(0.32776818986386, abs=1e-10)
    assert row["VE"] == pytest.approx(5.4747085838, abs=1e-9)
    press = compute_from_labchart(PRESS, flow_col="flow", pes_col="Pes", pga_col="Pga")
    row = press["effort"].set_index("n_cycle").loc[7]
    assert row["dPes"] == pytest.approx(62.892570757, abs=1e-5)
    assert row["PTPes"] == pytest.approx(164.894969115522, abs=1e-5)
    assert row["WOB"] == pytest.approx(2.8994871624, abs=1e-5)
    mech = compute_from_labchart(
        MECH,
        flow_col="Flow",
        flow_unit="L/min",
        pressure_col="Pressure",
        mechanically_ventilated=True,
    )
    row = mech["ventilatory"].iloc[0]
    assert row["VT"] == pytest.approx(0.400350, abs=1e-6)
    assert row["VTe"] == pytest.approx(0.708057, abs=1e-6)
    assert row["Ppeak"] == pytest.approx(49.19904, abs=1e-5)
    assert pd.isna(row["Pplat"])
    assert mech["ventilator"]["plateau_missing"].all()
    assert mech["ventilator"]["dP"].isna().all()
    np.testing.assert_allclose(
        mech["ventilator"]["Ppeak_minus_PEEP"],
        mech["ventilator"]["Ppeak"] - mech["ventilator"]["PEEP"],
    )
    ventilation_only = compute_from_labchart(
        MECH, flow_col="Flow", flow_unit="L/min", inspiratory_flow_positive=True
    )
    assert ventilation_only["ventilator"] is None
    with pytest.warns(RuntimeWarning, match="pressure_col"):
        fallback = compute_from_labchart(
            MECH, flow_col="Flow", flow_unit="L/min", mechanically_ventilated=True
        )
    for col in ("VT", "VTe", "BF", "VE", "PIF", "PEF"):
        np.testing.assert_allclose(
            ventilation_only["ventilatory"][col], mech["ventilatory"][col]
        )
        np.testing.assert_allclose(
            fallback["ventilatory"][col], mech["ventilatory"][col]
        )


def test_units_channels_and_invalid_blocks(tmp_path):
    with pytest.raises(ValueError, match="flow_unit"):
        compute_from_labchart(MECH, flow_col="Flow", output_dir=tmp_path)
    with pytest.raises(ValueError, match="missing channel"):
        compute_from_labchart(SPONT, flow_col="flow", output_dir=tmp_path)
    with pytest.raises(ValueError, match="available blocks"):
        compute_from_labchart(SPONT, block=99, flow_col="Flow")
    with pytest.raises(ValueError, match="Unsupported"):
        compute_from_labchart(SPONT, flow_col="Flow", flow_unit="bad")
    assert not list(tmp_path.iterdir())
    with pytest.warns(RuntimeWarning, match="overrides"):
        result = compute_from_labchart(SPONT, flow_col="Flow", flow_unit="L/min")
    assert result["analysis"]["units"][1]["declared"] == "L/s"


def test_real_marker_quality():
    result = compute_from_labchart(
        MECH,
        block=4,
        flow_col="Flow",
        flow_unit="L/min",
        inspiratory_flow_positive=True,
    )
    event = result["qc"].loc[result["qc"]["Comment"] == "INSPI #* Para"].iloc[0]
    assert event["event"] == "marker_like_comment"
    assert event["time_block"] == pytest.approx(2.09)
    assert event["Time"] == pytest.approx(2.59)
    assert result["qc_summary"].iloc[0]["n_cycles"] == 23


def test_marker_intervals():
    comments = pd.DataFrame(
        dict(
            block=[1] * 7,
            time_block=[0, 1, 1.5, 3, 5, 6, 7],
            Comment=["INSPI", "EXPI", "EXPI", "INSPI", "INSPI", "EXPI", "note"],
        )
    )
    cycles, events, summary = _cycles_with_quality(comments, 1)
    assert len(cycles) == 1
    assert summary.iloc[0]["multiple_expirations"] == 1
    assert summary.iloc[0]["missing_expiration"] == 1
    assert summary.iloc[0]["incomplete_final_inspiration"] == 1
    assert "other_comment" in set(events["event"])


def test_runs_are_complete_and_separate(tmp_path):
    args = dict(flow_col="flow", output_dir=tmp_path, output_prefix="sample")
    first = compute_from_labchart(PRESS, pes_col="Pes", **args)
    second = compute_from_labchart(PRESS, **args)
    assert first["run_dir"] != second["run_dir"]
    assert (first["run_dir"] / "sample_effort_block1.csv").exists()
    assert not (second["run_dir"] / "sample_effort_block1.csv").exists()
    manifest = json.loads((second["run_dir"] / "manifest.json").read_text())
    assert len(manifest["source_sha256"]) == 64
    assert set(manifest["files"]) == {p.name for p in second["run_dir"].glob("*.csv")}
    with patch("pandas.DataFrame.to_csv", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            compute_from_labchart(PRESS, **args)
    assert len(list(tmp_path.iterdir())) == 2


def test_summary_and_selection():
    frame = pd.DataFrame(
        dict(
            condition=["A"] * 4,
            Ttot=[2, 4, np.nan, -1],
            VT=[0.5, 1, 2, 3],
            pes_artifact=[True, False, False, False],
        )
    )
    row = summarize_cycles(frame).iloc[0]
    assert row["BF"] == 20
    assert row["VE"] == 15
    assert row["n_timed"] == 2
    assert row["pes_artifact_count"] == 1
    assert summarize_cycles(frame, by="condition").iloc[0]["condition"] == "A"
    assert summarize_cycles(frame, by=["condition"]).iloc[0]["condition"] == "A"
    assert summarize_cycles(frame.iloc[:0]).iloc[0]["n_cycles"] == 0
    assert pd.isna(summarize_cycles(frame.iloc[:0]).iloc[0]["BF"])


@pytest.mark.parametrize("unit,scale", [("L/s", 1), ("L/min", 60)])
def test_effort_flow_polarity(effort_signal_df, effort_cycles_for_signal, unit, scale):
    original = effort_signal_df.copy()
    original["Flow"] = -0.5 * scale
    positive = original.copy()
    positive["Flow"] *= -1
    a = effort_from_cycles(original, effort_cycles_for_signal, flow_unit=unit)
    b = effort_from_cycles(
        positive, effort_cycles_for_signal, flow_unit=unit, mechanically_ventilated=True
    )
    np.testing.assert_allclose(a["WOB"], b["WOB"])


def test_per_block_units_and_prevalidation(tmp_path):
    from tests.test_api import MockLabChartFileMultiBlock

    lc = MockLabChartFileMultiBlock.from_file("mock")
    lc._metadata = {
        "blocks": [
            {"ChannelTitle": ["Flow"], "UnitName": ["L/s"]},
            {"ChannelTitle": ["Flow"], "UnitName": ["L/min"]},
        ]
    }
    with patch("resp_metrics.api.LabChartFile.from_file", return_value=lc):
        result = compute_from_labchart("mock", block=[1, 2], flow_col="Flow")
        assert result["analysis"]["units"][1]["used"] == "L/s"
        assert result["analysis"]["units"][2]["used"] == "L/min"
        lc._metadata["blocks"][1]["UnitName"] = ["*"]
        with pytest.raises(ValueError, match="Block 2"):
            compute_from_labchart(
                "mock", block=[1, 2], flow_col="Flow", output_dir=tmp_path
            )
        assert not list(tmp_path.iterdir())


def test_summary_missing_volume_and_multiple_groups():
    frame = pd.DataFrame(
        dict(
            condition=["A", "A", "B"],
            subject=[1, 1, 2],
            Ttot=[2.0, 4.0, 3.0],
            VT=[0.5, np.nan, 0.6],
        )
    )
    summary = summarize_cycles(frame, by=["condition", "subject"])
    a = summary.loc[summary["condition"] == "A"].iloc[0]
    assert a["duration_s"] == 6
    assert a["volume_duration_s"] == 2
    assert a["VE"] == 15


def test_labchart_decimal_commas_in_analysis_and_review(tmp_path):
    from hashlib import sha256

    from resp_metrics.review_data import ReviewData

    header = (
        "Interval=\t0.5 s\nTimeFormat=\tStartOfBlock\n"
        "ChannelTitle=\tFlow\tPressure, airway\nUnitName=\tL/s\tcmH2O\n"
    )
    lines = [
        ("-0.5", "0", "5.5", ""),
        ("0", "-1.0", "5.5", "#* INSPI"),
        ("0.5", "-1.0", "6.5", ""),
        ("1.0", "0", "5.5", "#* EXPI"),
        ("1.5", "1.0", "5.5", "#* note 1,5"),
        ("1.75", "#* short note 2,5"),
        ("2.0", "0", "5.5", "#* INSPI"),
    ]
    dot = tmp_path / "dot.txt"
    comma = tmp_path / "comma.txt"
    dot.write_text(header + "\n".join("\t".join(row) for row in lines) + "\n")
    comma.write_text(
        header.replace("0.5 s", "0,5 s")
        + "\n".join(
            "\t".join(
                (
                    field.replace(".", ",")
                    if index < 3 and not field.startswith("#*")
                    else field
                )
                for index, field in enumerate(row)
            )
            for row in lines
        )
        + "\n"
    )
    options = dict(flow_col="Flow", pressure_col="Pressure, airway")
    reference = compute_from_labchart(dot, **options)
    review = ReviewData(comma, **options)
    for key in ("cycles", "ventilatory", "qc"):
        pd.testing.assert_frame_equal(reference[key], review.result[key][1])
    assert review.result["ventilatory"][1].iloc[0]["VT"] == pytest.approx(0.75)
    assert review.lc.metadata["Interval_s"] == 0.5
    assert "note 1,5" in review.lc.comments["Comment"].tolist()
    assert "short note 2,5" in review.lc.comments["Comment"].tolist()
    assert review.source_sha256 == sha256(comma.read_bytes()).hexdigest()


def test_optional_gas_exchange_channels(tmp_path):
    recording = tmp_path / "gas_exchange.txt"
    recording.write_text(
        "Interval=\t0.5 s\nTimeFormat=\tStartOfBlock\n"
        "ChannelTitle=\tFlow\tCO2\tSat\nUnitName=\tL/s\tmmHg\t%\n"
        "0\t-1\t70\t98\t#* INSPI\n"
        "0.5\t-1\t60\t0\n"
        "1\t1\t40\t96\t#* EXPI\n"
        "1.5\t1\t45\t105\n"
        "2\t-1\t99\t90\t#* INSPI\n"
        "2.5\t-1\t80\t92\n"
        "3\t1\t-1\t*\t#* EXPI\n"
        "3.5\t1\t*\t94\n"
        "4\t0\t50\t100\t#* INSPI\n"
    )
    result = compute_from_labchart(
        recording,
        flow_col="Flow",
        petco2_col="CO2",
        spo2_col="Sat",
        output_dir=tmp_path / "output",
    )
    breaths = result["ventilatory"]
    np.testing.assert_allclose(breaths["PetCO2"], [45, np.nan])
    np.testing.assert_allclose(breaths["SpO2"], [97, 92])
    summary = summarize_cycles(breaths).iloc[0]
    assert summary["PetCO2_n"] == 1
    assert summary["PetCO2_mean"] == 45
    assert summary["SpO2_median"] == 94.5
    exported = pd.read_csv(next(Path(result["run_dir"]).glob("*_metrics_block1.csv")))
    pd.testing.assert_frame_equal(
        exported[["PetCO2", "SpO2"]], breaths[["PetCO2", "SpO2"]]
    )

    without_channels = compute_from_labchart(recording, flow_col="Flow")
    assert {"PetCO2", "SpO2"}.isdisjoint(without_channels["ventilatory"].columns)
    with pytest.raises(ValueError, match="missing channel 'missing'"):
        compute_from_labchart(recording, flow_col="Flow", spo2_col="missing")


RATINGS = (
    "Interval=\t0.5 s\nTimeFormat=\tStartOfBlock\n"
    "ChannelTitle=\tFlow\tVAS S\tVAS A\nUnitName=\tL/s\t\t\n"
    "0\t-1\t-0.01\t0\t#* INSPI\n"
    "0.5\t-1\t4\t2\n"
    "1\t1\t3\t6\t#* EXPI\n"
    "1.5\t1\t4\t9\n"
    "2\t-1\t2.75\t*\t#* INSPI\n"
    "2.5\t-1\t5\t2\n"
    "3\t1\t7\t5\t#* EXPI\n"
    "4\t0\t8\t8\t#* INSPI\n"
)


def test_ratings_use_inspiration_sample_in_recorded_scale(tmp_path):
    recording = tmp_path / "ratings.txt"
    recording.write_text(RATINGS)
    ratings = dict(dyspnea_intensity="VAS S", unpleasantness="VAS A", again="VAS S")
    result = compute_from_labchart(
        recording, flow_col="Flow", rating_cols=ratings, output_dir=tmp_path / "out"
    )
    breaths = result["ventilatory"]
    np.testing.assert_allclose(breaths["dyspnea_intensity"], [-0.01, 2.75])
    np.testing.assert_allclose(breaths["again"], [-0.01, 2.75])
    np.testing.assert_allclose(breaths["unpleasantness"], [0, np.nan])
    assert result["analysis"]["parameters"]["rating_cols"] == ratings
    summary = summarize_cycles(breaths, ratings=list(ratings)).iloc[0]
    assert summary["dyspnea_intensity_mean"] == pytest.approx(1.37)
    assert summary["unpleasantness_n"] == 1
    assert "dyspnea_intensity_mean" not in summarize_cycles(breaths)
    dictionary = pd.read_csv(Path(result["run_dir"]) / "columns.csv")
    row = dictionary.query('column == "unpleasantness"').iloc[0]
    assert row["definition"] == "Rating channel 'VAS A', scale and sign kept"
    assert row["window"] == "Sample nearest INSPI"


@pytest.mark.parametrize(
    "ratings, match",
    [
        ({"dPes": "VAS S"}, "already an output column"),
        ({"VT_mean": "VAS S"}, "already an output column"),
        ({"1st": "VAS S"}, "must start with a letter"),
        ({"with space": "VAS S"}, "must start with a letter"),
        ({"ok": ""}, "needs a channel name"),
        ({"ok": "missing"}, "missing channel 'missing'"),
        (["VAS S"], "must map output names"),
    ],
)
def test_rating_names_and_channels_are_validated(tmp_path, ratings, match):
    recording = tmp_path / "ratings.txt"
    recording.write_text(RATINGS)
    with pytest.raises(ValueError, match=match):
        compute_from_labchart(recording, flow_col="Flow", rating_cols=ratings)


def test_vas_uses_inspiration_sample_in_recorded_scale(tmp_path):
    recording = tmp_path / "perception.txt"
    recording.write_text(
        "Interval=\t0.5 s\nTimeFormat=\tStartOfBlock\n"
        "ChannelTitle=\tFlow\tVAS S\tVAS A\nUnitName=\tL/s\t\t\n"
        "0\t-1\t-0.01\t0\t#* INSPI\n"
        "0.5\t-1\t4\t2\n"
        "1\t1\t3\t6\t#* EXPI\n"
        "1.5\t1\t4\t9\n"
        "2\t-1\t2.75\t*\t#* INSPI\n"
        "2.5\t-1\t5\t2\n"
        "3\t1\t7\t5\t#* EXPI\n"
        "4\t0\t8\t8\t#* INSPI\n"
    )
    with pytest.warns(DeprecationWarning, match="rating_cols"):
        result = compute_from_labchart(
            recording, flow_col="Flow", vas_s_col="VAS S", vas_a_col="VAS A"
        )
    assert "rating_cols" not in result["analysis"]["parameters"]
    breaths = result["ventilatory"]
    np.testing.assert_allclose(breaths["VAS_S"], [-0.01, 2.75])
    np.testing.assert_allclose(breaths["VAS_A"], [0, np.nan])
    summary = summarize_cycles(breaths).iloc[0]
    assert summary["VAS_S_mean"] == pytest.approx(1.37)
    assert summary["VAS_A_n"] == 1
