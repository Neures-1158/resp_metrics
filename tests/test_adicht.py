"""Verify the native import boundary without requiring the external converter."""

import hashlib
import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from resp_metrics.review_data import ReviewData

OPTIONS = dict(flow_col="Flow", pes_col="Pes")


@pytest.fixture(autouse=True)
def converter_route(monkeypatch):
    """These tests cover the external converter with fake files."""
    monkeypatch.setattr("resp_metrics.review_data.in_process", lambda *_: False)


@pytest.fixture
def chart(tmp_path, monkeypatch):
    source = tmp_path / "session with spaces.ADICHT"
    source.write_bytes(b"native recording")
    export = tmp_path / "export.txt"
    header = (
        "Interval=\t0.1 s\nTimeFormat=\tStartOfBlock\n"
        "ChannelTitle=\tFlow\tPes\nUnitName=\tL/s\tcmH2O\n"
    )
    rows = []
    for sample in range(60):
        during_inspiration = 10 <= sample < 20 or 30 <= sample < 40
        flow, pes = (-0.5, -8) if during_inspiration else (0.5, -3)
        comment = {10: "INSPI", 20: "EXPI", 30: "INSPI", 40: "EXPI", 50: "INSPI"}
        marker = f"\t#* {comment[sample]}" if sample in comment else ""
        rows.append(f"{sample / 10}\t{flow}\t{pes}{marker}\n")
    export.write_text((header + "".join(rows)) * 2)
    temporary = []

    def run(command, **kwargs):
        assert kwargs == dict(check=True, capture_output=True, text=True, env=None)
        if command[1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, stdout="adichtion 1.1.0\n")
        assert command[1:4] == ["export", str(source), "-o"]
        assert command[5:] == ["--format", "txt", "--all-records"]
        target = Path(command[4])
        target.write_bytes(export.read_bytes())
        temporary.append(target)
        return subprocess.CompletedProcess(command, 0, stdout="wrote (all 2 records)\n")

    monkeypatch.setattr("resp_metrics._adicht.shutil.which", lambda name: name)
    monkeypatch.setattr("resp_metrics._adicht.subprocess.run", run)
    return source, export, temporary


def test_native_import_replays_and_keeps_source_identity(chart, tmp_path):
    source, export, temporary = chart
    data = ReviewData(source, adichtion="/converter path/adichtion", **OPTIONS)
    reference = ReviewData(export, **OPTIONS)
    assert data.blocks == [1, 2]
    assert len(data.cycles) == 4 and data.cycles == reference.cycles
    for block in data.blocks:
        pd.testing.assert_frame_equal(data.frames[block], reference.frames[block])
        pd.testing.assert_frame_equal(
            data.result["ventilatory"][block], reference.result["ventilatory"][block]
        )
    assert data.source == source
    assert data.source_sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
    assert data.result["analysis"]["source_import"] == {
        "format": "adicht",
        "converter": "adichtion 1.1.0",
        "txt_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
    }

    review = tmp_path / "session.review.json"
    state = dict(decisions={"2:1": {"status": "excluded", "reason": "artefact"}})
    saved = data.save(review, state)
    assert ReviewData(source, **OPTIONS).load(review) == saved
    with pytest.raises(ValueError, match="does not match"):
        reference.load(review)
    export.write_text(export.read_text().replace("-8\t", "-7\t"))
    with pytest.raises(ValueError, match="does not match"):
        ReviewData(source, **OPTIONS).load(review)
    assert all(not path.parent.exists() for path in temporary)


@pytest.mark.parametrize(
    "old,new,options,error",
    [
        ("cmH2O", "V", {}, "expected cmH2O"),
        ("L/s", "counts", {"flow_unit": "L/s"}, "calibrated stored flow unit"),
        ("L/s", "L/min", {"flow_unit": "L/s"}, "calibrated stored flow unit"),
        ("\tPes\n", "\tPdi\n", {}, "missing or ambiguous stored channel 'Pes'"),
        ("#* INSPI", "#* INSPI | swallow", {}, "grouped a respiratory marker"),
        ("\tPes\n", "\tPes\n", {"volume_col": "Pes"}, "expected L"),
    ],
)
def test_native_import_rejects_ambiguous_measurements(chart, old, new, options, error):
    source, export, temporary = chart
    export.write_text(export.read_text().replace(old, new))
    with pytest.raises(ValueError, match=error):
        ReviewData(source, **(OPTIONS | options))
    assert all(not path.parent.exists() for path in temporary)


def test_native_import_detects_dropped_block(chart):
    source, export, _ = chart
    text = export.read_text()
    export.write_text(text[: len(text) // 2])
    with pytest.raises(ValueError, match="did not preserve all recording blocks"):
        ReviewData(source, **OPTIONS)


def test_native_import_missing_converter(chart, monkeypatch):
    source, _, _ = chart
    monkeypatch.setattr("resp_metrics._adicht.shutil.which", lambda *a, **k: None)
    monkeypatch.setattr("resp_metrics._adicht.find_spec", lambda name: None)
    with pytest.raises(ValueError, match="adichtion executable not found"):
        ReviewData(source, **OPTIONS)


def test_converter_falls_back_to_tool_dirs_and_module(monkeypatch, tmp_path):
    from resp_metrics import _adicht

    tool = tmp_path / ("adichtion.bat" if os.name == "nt" else "adichtion")
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setattr(_adicht, "_TOOL_DIRS", (str(tmp_path),))
    monkeypatch.setenv("PATH", "/nonexistent")
    prefix, env = _adicht._converter(None)
    # Windows paths compare without case; PATHEXT may change that of the suffix.
    assert Path(prefix[0]) == tool.resolve() and env is None
    monkeypatch.setattr(_adicht, "_TOOL_DIRS", ())
    monkeypatch.setattr(_adicht, "find_spec", lambda name: object())
    assert _adicht._converter(None)[0][1:] == ["-m", "adichtion"]
    monkeypatch.setattr(_adicht.sys, "frozen", True, raising=False)
    prefix, env = _adicht._converter(None)
    assert prefix == [_adicht.sys.executable]
    assert env[_adicht.RUN_ADICHTION] == "1"
    with pytest.raises(ValueError, match="not found"):
        _adicht._converter("/missing/adichtion")


def test_native_import_failed_conversion(chart, monkeypatch):
    source, _, _ = chart

    def fail(command, **kwargs):
        if command[1] == "export":
            raise subprocess.CalledProcessError(
                1, command, stderr="Unreadable recording"
            )
        return subprocess.CompletedProcess(command, 0, stdout="adichtion 1.1.0\n")

    monkeypatch.setattr("resp_metrics._adicht.subprocess.run", fail)
    with pytest.raises(ValueError, match="Unreadable recording"):
        ReviewData(source, **OPTIONS)


def test_adichtion_export_reader_matches_the_generic_parser(tmp_path):
    import pandas as pd
    from labchart_parser import LabChartFile

    from resp_metrics._adicht import read_adichtion_export

    header = (
        "Interval=\t0.01 s\nExcelDateTime=\t46112.6\t2026-03-31 17:35:32\n"
        "TimeFormat=\tStartOfBlock\nDateFormat=\tY-M-D\n"
        "ChannelTitle=\tflow\tPm\nRange=\t0.5 V\t0.02 V\nUnitName=\tL/s\tcmH2O\n"
    )
    rows = ["0\t0.1\t1.5", "0.01\t0.2\t*\t#* INSPI", "0.02\t-0.3\t2.25"]
    path = tmp_path / "recording.txt"
    path.write_text(header + "\n".join(rows) + "\n" + header + "0\t0.4\t3\t#* EXPI\n")
    generic, fast = LabChartFile.from_file(path), read_adichtion_export(path)
    pd.testing.assert_frame_equal(generic._data, fast._data)
    assert generic.metadata == fast.metadata


def test_in_memory_read_matches_the_text_export(tmp_path):
    synth = pytest.importorskip("adichtion.synth")
    from resp_metrics._adicht import in_process, read_adicht, read_adichtion_export

    assert in_process()
    ticks = 3000
    flow = (np.sin(np.arange(ticks) / 300) * 1000).astype(np.int32)
    pes = (np.cos(np.arange(ticks) / 300) * 800).astype(np.int32)
    channels = [
        synth.SynthChannel("Flow", units=("L/s", 2, 0)),
        synth.SynthChannel("Pes", units=("cmH2O", 3, 1)),
    ]
    records = [
        synth.SynthRecord(ticks, data={0: flow, 1: pes}, comments=[(10, -1, "INSPI")]),
        synth.SynthRecord(ticks, data={0: -flow, 1: pes}, comments=[(20, -1, "EXPI")]),
    ]
    source = tmp_path / "recording.adicht"
    synth.write_synthetic(source, channels, records, tick_rate=1000)
    memory, version = read_adicht(source)
    text = tmp_path / "recording.txt"
    from adichtion.cli import main

    main(["export", str(source), "-o", str(text), "--format", "txt", "--all-records"])
    exported = read_adichtion_export(text)
    assert version.startswith("adichtion")
    assert memory.metadata == exported.metadata
    assert memory.comments["Comment"].tolist() == ["INSPI", "EXPI"]
    for column in ("Time", "Flow", "Pes", "time_abs", "time_block"):
        np.testing.assert_allclose(
            memory._data[column], exported._data[column], rtol=1e-6, atol=1e-9
        )
