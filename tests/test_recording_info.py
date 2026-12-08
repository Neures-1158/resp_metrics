from pathlib import Path

import pytest

from resp_metrics.recording_info import guess_options, inspect_recording

DATA = Path(__file__).resolve().parents[1] / "examples" / "data"


def test_inspect_reads_channels_units_and_markers():
    info = inspect_recording(DATA / "labchart_file_pressures.example.txt")
    channels = {item["name"]: item["unit"] for item in info["channels"]}
    assert channels["flow"] == "L/s" and channels["Pes"] == "cmH2O"
    assert channels["Stim"] == ""
    assert info["comments"][0] == dict(label="EXPI", count=46)
    assert info["guesses"] == dict(
        flow_col="flow",
        pressure_col="Pmo",
        pes_col="Pes",
        pga_col="Pga",
        stim_col="Stim",
        pdi_col="Pdi",
        insp_label="INSPI",
        expi_label="EXPI",
    )


def test_inspect_lists_every_block():
    assert inspect_recording(DATA / "labchart_file.example.txt")["blocks"] == list(
        range(1, 7)
    )


@pytest.mark.parametrize(
    "names, labels, expected",
    [
        (
            ["Débit", "Paw", "Poes", "EtCO2", "Sat", "VAS S", "Borg"],
            ["INSP", "EXP"],
            dict(
                flow_col="Débit",
                pressure_col="Paw",
                pes_col="Poes",
                petco2_col="EtCO2",
                spo2_col="Sat",
                rating_cols=dict(VAS_S="VAS S", Borg="Borg"),
                insp_label="INSP",
                expi_label="EXP",
            ),
        ),
        (
            ["FLOW I START", "Flow"],
            [],
            dict(flow_col="Flow", insp_label="INSPI", expi_label="EXPI"),
        ),
    ],
)
def test_guesses_follow_common_channel_names(names, labels, expected):
    channels = [dict(name=name, unit="") for name in names]
    comments = [dict(label=label, count=1) for label in labels]
    assert guess_options(channels, comments) == expected
