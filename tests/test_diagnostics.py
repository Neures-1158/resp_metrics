import json

import numpy as np
import pandas as pd
import pytest

from resp_metrics._diagnostics import check_channel_units, check_flow_sign, describe
from resp_metrics.api import compute_from_labchart
from resp_metrics.batch import compute_batch

from .test_analysis_features import DATA


@pytest.mark.parametrize(
    "unit, level",
    [
        ("cmH2O", "ok"),
        ("cm H₂O", "ok"),
        ("*", "undeclared"),
        ("", "undeclared"),
        ("V", "suspect"),
    ],
)
def test_channel_units_classify_declared_units(unit, level):
    (check,) = check_channel_units(
        1, dict(pes_col="Pes"), ["Flow", "Pes"], ["L/s", unit]
    )
    assert check["level"] == level


@pytest.mark.parametrize(
    "option, unit", [("pes_col", "mmHg"), ("petco2_col", "kPa"), ("volume_col", "mL")]
)
def test_channel_units_reject_unconverted_units(option, unit):
    with pytest.raises(ValueError, match=f"declared in '{unit}'"):
        check_channel_units(1, {option: "X"}, ["X"], [unit])


def _breathing(inspiratory_sign):
    time = np.arange(0.0, 12.0, 0.01)
    flow = inspiratory_sign * np.sin(2 * np.pi * time / 4)
    frame = pd.DataFrame(dict(time_block=time, flow=flow))
    cycles = pd.DataFrame(dict(t_inspi=[0.0, 4.0, 8.0], t_expi=[2.0, 6.0, 10.0]))
    return frame, cycles


@pytest.mark.parametrize(
    "recorded, positive, level, opposite",
    [(1, True, "ok", 0), (-1, False, "ok", 0), (1, False, "suspect", 3)],
)
def test_flow_sign_compares_inspiratory_mean(recorded, positive, level, opposite):
    frame, cycles = _breathing(recorded)
    check = check_flow_sign(1, frame, cycles, "flow", positive)
    assert (check["level"], check["n_checked"], check["n_opposite"]) == (
        level,
        3,
        opposite,
    )


def test_flow_sign_without_cycles_is_unchecked():
    frame, cycles = _breathing(1)
    check = check_flow_sign(1, frame, cycles.iloc[:0], "flow", True)
    assert check["level"] == "unchecked"


def test_analysis_records_diagnostics_and_warns_on_suspect_sign():
    with pytest.warns(RuntimeWarning, match="opposite sign in 11/11"):
        result = compute_from_labchart(
            DATA / "labchart_file_vs.example.txt",
            flow_col="Flow",
            inspiratory_flow_positive=True,
        )
    diagnostics = result["analysis"]["diagnostics"]
    assert diagnostics["flow_sign"][0]["level"] == "suspect"
    assert describe(diagnostics) == [
        "Block 1: mean flow opposes the positive inspiratory convention in "
        "11/11 inspirations"
    ]


def test_batch_logs_diagnostic_warnings(tmp_path):
    records = pd.DataFrame(
        dict(
            source=[str(DATA / "labchart_file_vs.example.txt")] * 2,
            participant=["001", "002"],
            session=["A"] * 2,
        )
    )
    override = tmp_path / "options.json"
    override.write_text(json.dumps(dict(inspiratory_flow_positive=True)))
    records["options_file"] = ["", str(override)]
    with pytest.warns(RuntimeWarning):
        result = compute_batch(
            records, options=dict(flow_col="Flow"), output_dir=tmp_path / "out"
        )
    log = result["log"]
    assert log["status"].tolist() == ["success", "success"]
    assert log["warnings"].iloc[0] == ""
    assert "11/11 inspirations" in log["warnings"].iloc[1]
    manifest = json.loads(
        (result["run_dir"] / log["run_dir"].iloc[1] / "manifest.json").read_text()
    )
    assert manifest["analysis"]["diagnostics"]["flow_sign"][0]["level"] == "suspect"


@pytest.mark.parametrize(
    "unit_name, range_text, unit, source",
    [
        ("L/s", "200.0 mV", "L/s", "UnitName"),
        ("*", "11.88 cmH2O", "cmH2O", "Range"),
        ("", "64.18 L/min", "L/min", "Range"),
        ("*", "1,5 mmHg", "mmHg", "Range"),
        ("*", "500.0 mV", "*", ""),
        ("", "10.000 V", "", ""),
        ("*", "1.1000 ", "*", ""),
    ],
)
def test_header_units_fall_back_to_physical_range_units(
    unit_name, range_text, unit, source
):
    from resp_metrics._labchart import header_units

    header = dict(ChannelTitle=["X"], UnitName=[unit_name], Range=[range_text])
    assert header_units(header) == ([unit], [source])


def test_range_units_are_checked_and_traced():
    (check,) = check_channel_units(
        1, dict(pes_col="Pes"), ["Pes"], ["cmH2O"], ["Range"]
    )
    assert (check["level"], check["declared_from"]) == ("ok", "Range")
    with pytest.raises(ValueError, match="declared in 'mmHg'"):
        check_channel_units(1, dict(pes_col="Pes"), ["Pes"], ["mmHg"], ["Range"])


def test_channel_units_override_header_and_are_traced(tmp_path):
    source = tmp_path / "volts.txt"
    text = (DATA / "labchart_file_pressures.example.txt").read_text()
    source.write_text(text.replace("11.88 cmH2O", "11.88 mmHg", 1))
    with pytest.raises(ValueError, match="declared in 'mmHg'"):
        compute_from_labchart(source, flow_col="flow", pes_col="Pes")
    result = compute_from_labchart(
        source, flow_col="flow", pes_col="Pes", channel_units={"Pes": "cmH2O"}
    )
    (check,) = result["analysis"]["diagnostics"]["channel_units"]
    assert (check["declared_from"], check["level"]) == ("channel_units", "ok")
    assert result["analysis"]["parameters"]["channel_units"] == {"Pes": "cmH2O"}


def test_tiny_pressure_spread_is_flagged():
    from resp_metrics._diagnostics import check_pressure_amplitude

    frame = pd.DataFrame(dict(Pes=np.linspace(-0.002, 0.001, 100), Pga=[0, 20] * 50))
    checks = check_pressure_amplitude(1, frame, dict(pes_col="Pes", pga_col="Pga"))
    assert [item["level"] for item in checks] == ["suspect", "ok"]
    (line,) = describe(dict(pressure_amplitude=checks))
    assert "implausible in cmH2O" in line
