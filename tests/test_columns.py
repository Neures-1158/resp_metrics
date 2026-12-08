import json
from pathlib import Path

import pandas as pd
import pytest

from resp_metrics.api import compute_from_labchart
from resp_metrics.batch import compute_batch
from resp_metrics.columns import column_dictionary, describe_column, markdown
from resp_metrics.summary import summarize_cycles

TABLES = (
    "qc_summary",
    "metrics",
    "cycles",
    "effort",
    "ventilator",
    "qc",
    "retained",
    "summary",
    "template",
)
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "data"
OPTIONAL = (
    "Interval=\t0.5 s\nTimeFormat=\tStartOfBlock\n"
    "ChannelTitle=\tFlow\tCO2\tSat\tVS\tVA\nUnitName=\tL/s\tmmHg\t%\t*\t*\n"
    "0\t-1\t70\t98\t2\t3\t#* INSPI\n"
    "0.5\t-1\t60\t97\t2\t3\n"
    "1\t1\t40\t96\t2\t3\t#* EXPI\n"
    "1.5\t1\t45\t95\t2\t3\n"
    "2\t-1\t50\t96\t2\t3\t#* INSPI\n"
)


def _documented(run_dir):
    dictionary = pd.read_csv(run_dir / "columns.csv", keep_default_na=False)
    pairs = set(zip(dictionary["table"], dictionary["column"], strict=True))
    for path in run_dir.glob("*_block*.csv"):
        stem = path.stem.rsplit("_block", 1)[0]
        table = next(name for name in TABLES if stem.endswith("_" + name))
        for column in pd.read_csv(path, nrows=0).columns:
            assert (table, column) in pairs, (path.name, column)
    assert (dictionary["definition"] != "").all()
    return dictionary


@pytest.mark.parametrize(
    "source, options",
    [
        (
            "labchart_file_pressures.example.txt",
            dict(
                flow_col="flow",
                pressure_col="Pmo",
                pes_col="Pes",
                pga_col="Pga",
                pdi_col="Pdi",
                pdi_max=100,
                pga_max=100,
            ),
        ),
        (
            "labchart_file.example.txt",
            dict(
                flow_col="Flow",
                flow_unit="L/min",
                pressure_col="Pressure",
                mechanically_ventilated=True,
            ),
        ),
    ],
)
def test_every_exported_column_is_documented(tmp_path, source, options):
    result = compute_from_labchart(
        DATA / source, block=None, output_dir=tmp_path, **options
    )
    dictionary = _documented(result["run_dir"])
    manifest = json.loads((result["run_dir"] / "manifest.json").read_text())
    assert "columns.csv" in manifest["files"]
    summary = summarize_cycles(
        pd.concat(result["ventilatory"].values(), ignore_index=True)
    )
    column_dictionary(dict(summary=summary.columns))
    assert set(dictionary["table"]) >= {"cycles", "metrics", "qc", "qc_summary"}


def test_optional_channels_and_batch_outputs_are_documented(tmp_path):
    recording = tmp_path / "optional.txt"
    recording.write_text(OPTIONAL)
    options = dict(
        flow_col="Flow",
        petco2_col="CO2",
        spo2_col="Sat",
        rating_cols=dict(breathlessness="VS", borg="VA"),
    )
    records = pd.DataFrame(
        [
            dict(
                source=str(recording),
                participant="P",
                session="S",
                options_file=str(tmp_path / "optional.json"),
            ),
            dict(
                source=str(DATA / "labchart_file_pressures.example.txt"),
                participant="Q",
                session="S",
                options_file=str(tmp_path / "pressures.json"),
            ),
        ]
    )
    (tmp_path / "optional.json").write_text(json.dumps(options))
    (tmp_path / "pressures.json").write_text(
        json.dumps(dict(flow_col="flow", pressure_col="Pmo", pes_col="Pes"))
    )
    result = compute_batch(
        records,
        output_dir=tmp_path / "out",
        template_channels=["Flow"],
    )
    assert (result["log"]["status"] == "success").all(), result["log"]["error"]
    root = pd.read_csv(result["run_dir"] / "columns.csv")
    assert set(root["table"]) == {"summary", "batch_log"}
    assert {"PetCO2_mean", "SpO2_median", "breathlessness_n", "borg_median"} <= set(
        root["column"]
    )
    for run in result["log"]["run_dir"]:
        _documented(result["run_dir"] / run)


@pytest.mark.parametrize(
    "table, column, unit",
    [
        ("metrics", "VE", "L/min"),
        ("summary", "VE", "L/min"),
        ("summary", "PTPes_per_min", "cmH₂O·s/min"),
        ("summary", "WOB_per_min", "J/min"),
        ("summary", "PTPdi_mean", "cmH₂O·s per cycle"),
        ("summary", "dPes_median", "cmH₂O"),
    ],
)
def test_units_follow_the_metric_definitions(table, column, unit):
    assert describe_column(table, column)[0] == unit


def test_period_and_cycle_ventilation_are_distinguished():
    per_cycle = describe_column("metrics", "VE")[1]
    period = describe_column("summary", "VE")[1]
    assert "BF × VT" in per_cycle and "ΣVT" in period


def test_unknown_columns_are_rejected():
    with pytest.raises(ValueError, match="metrics.mystery"):
        column_dictionary(dict(metrics=["n_cycle", "mystery"]))


def test_docs_match_the_dictionary():
    text = (ROOT / "docs" / "columns.md").read_text(encoding="utf-8")
    assert markdown() in text, "Run python scripts/column_docs.py"
