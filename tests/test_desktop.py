from pathlib import Path

import pytest

pytest.importorskip("dash")

from resp_metrics.desktop import review_path  # noqa: E402
from resp_metrics.review import default_review_file  # noqa: E402
from resp_metrics.review_data import ReviewData  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "examples" / "data"


def test_desktop_saves_reviews_next_to_the_recording(tmp_path):
    source = tmp_path / "session.txt"
    source.write_text((DATA / "labchart_file_vs.example.txt").read_text())
    data = ReviewData(source, flow_col="Flow")
    path = review_path(data)
    assert path.parent == tmp_path / "reviews"
    assert path.name == default_review_file(data).name


def test_desktop_module_imports_without_pywebview():
    import resp_metrics.desktop as desktop

    assert callable(desktop.main)


def test_desktop_api_analyses_and_serves_the_review(tmp_path):
    import urllib.request

    from resp_metrics.desktop import Api

    source = tmp_path / "pressures.txt"
    source.write_text((DATA / "labchart_file_pressures.example.txt").read_text())
    api = Api()
    info = api.inspect(source)
    assert api.analyse({**info["guesses"], "bogus": 1})["error"].startswith(
        "ValueError: Analysis options: unknown analysis options ['bogus']"
    )
    result = api.analyse(info["guesses"])
    assert result == dict(cycles=44, warnings=[])
    with pytest.warns(RuntimeWarning, match="opposite sign"):
        flipped = api.analyse({**info["guesses"], "inspiratory_flow_positive": True})
    assert "opposes the positive inspiratory convention" in flipped["warnings"][0]
    opened = api.open_review()
    assert "url" in opened, opened
    with urllib.request.urlopen(opened["url"] + "_dash-layout") as response:
        assert response.status == 200


def test_desktop_api_reports_missing_cycles(tmp_path):
    from resp_metrics.desktop import Api

    source = tmp_path / "vs.txt"
    source.write_text((DATA / "labchart_file_vs.example.txt").read_text())
    api = Api()
    api.inspect(source)
    result = api.analyse(dict(flow_col="Flow", insp_label="I"))
    assert "No complete cycle" in result["error"]
    assert "Analyse the recording first" in api.open_review()["error"]


def write_maneuver_recording(path, unit="cmH2O"):
    """A 3 s recording with a 40 cmH2O inspiratory effort and one twitch."""
    lines = [
        "Interval=\t0.001 s",
        "TimeFormat=\tStartOfBlock",
        "ChannelTitle=\tPes\tPga\tStim",
        "Range=\t100 cmH2O\t100 cmH2O\t10 V",
        f"UnitName=\t{unit}\t{unit}\tV",
    ]
    for i in range(3000):
        pes = -10 if 1030 <= i < 1080 else -42 if 1500 <= i < 2600 else -2
        stim = 5 if 1000 <= i < 1002 else 0
        comment = "\t#* t_mip_1 " if i == 10 else ""
        lines.append(f"{i / 1000:g}\t{pes}\t5\t{stim}{comment}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


MANEUVERS = dict(pes_col="Pes", pga_col="Pga", stim_col="Stim")


def test_compute_maneuvers_reads_a_text_export(tmp_path):
    from resp_metrics import compute_maneuvers

    source = tmp_path / "mip.txt"
    write_maneuver_recording(source)
    out = compute_maneuvers(source, **MANEUVERS)
    assert out["mip"].iloc[0]["Pes_1s"] == -42
    assert out["twitch"].iloc[0]["dPes_tw"] == 8


def test_desktop_api_measures_and_saves_maneuvers(tmp_path, monkeypatch):
    from resp_metrics.desktop import Api

    source = tmp_path / "mip.txt"
    write_maneuver_recording(source)
    api = Api()
    assert "Choose a recording" in api.measure_maneuvers(MANEUVERS)["error"]
    assert "Measure the MIP" in api.save_maneuvers()["error"]
    api.inspect(source)
    assert api.measure_maneuvers({**MANEUVERS, "mip_label": "mip"}) == dict(
        mip=1, twitch=1
    )
    monkeypatch.setattr(api, "_dialog", lambda *args, **kwargs: None)
    assert api.save_maneuvers() is False
    chosen = tmp_path / "subject-maneuvers.csv"
    monkeypatch.setattr(api, "_dialog", lambda *args, **kwargs: chosen)
    assert api.save_maneuvers() == dict(
        paths=[
            str(tmp_path / "subject-mip.csv"),
            str(tmp_path / "subject-twitch.csv"),
        ]
    )
    assert (tmp_path / "subject-mip.csv").read_text().startswith("block,block_name")


def test_desktop_api_rejects_an_uncalibrated_pressure(tmp_path):
    from resp_metrics.desktop import Api

    source = tmp_path / "volts.txt"
    write_maneuver_recording(source, unit="V")
    api = Api()
    api.inspect(source)
    assert "expected cmH2O" in api.measure_maneuvers(MANEUVERS)["error"]


def test_desktop_api_saves_and_reloads_a_configuration(tmp_path, monkeypatch):
    from resp_metrics.desktop import Api

    api = Api()
    assert "Choose a recording" in api.analyse({})["error"]
    config = tmp_path / "analysis.json"
    monkeypatch.setattr(api, "_dialog", lambda *args, **kwargs: None)
    assert api.save_config(dict(flow_col="Flow")) is False
    assert api.load_config() is False
    assert api.choose_recording() is False
    monkeypatch.setattr(api, "_dialog", lambda *args, **kwargs: config)
    options = dict(flow_col="Flow", cycle_source="flow")
    assert api.save_config(options) == dict(path=str(config))
    assert api.load_config() == options
    assert "unknown analysis options" in api.save_config(dict(bogus=1))["error"]


def test_desktop_smoke_run_serves_the_review(tmp_path):
    from resp_metrics.desktop import smoke

    source = tmp_path / "pressures.txt"
    source.write_bytes((DATA / "labchart_file_pressures.example.txt").read_bytes())
    assert smoke(source) == dict(cycles=44, warnings=[])


def test_check_units_accepts_a_pressure_recomputed_by_labchart_formulas():
    from resp_metrics.desktop import check_units

    info = {"channels": [{"name": "Pes", "unit": "V"}, {"name": "Pga", "unit": "V"}]}
    with pytest.raises(ValueError, match="labchart_formulas"):
        check_units(info, {"pes_col": "Pes"})
    formulas = {"Pes": "cmH2O", "Pga": {"unit": "cmH2O", "source": "formula"}}
    check_units(
        info, {"pes_col": "Pes", "pga_col": "Pga", "labchart_formulas": formulas}
    )
    with pytest.raises(ValueError, match="'Pga' is stored in 'mmHg'"):
        check_units(info, {"pga_col": "Pga", "labchart_formulas": {"Pga": "mmHg"}})
