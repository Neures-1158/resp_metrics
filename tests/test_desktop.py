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


def test_desktop_api_opens_the_next_recording_with_the_same_settings(tmp_path):
    import urllib.request

    from resp_metrics.desktop import Api

    text = (DATA / "labchart_file_pressures.example.txt").read_text()
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(text)
    (tmp_path / "notes.csv").write_text("")
    api = Api()
    info = api.inspect(tmp_path / "a.txt")
    api.analyse(info["guesses"])
    assert api.next_source() == tmp_path / "b.txt"
    opened = api.open_next()
    assert "url" in opened, opened
    assert api._source == tmp_path / "b.txt"
    with urllib.request.urlopen(opened["url"] + "_dash-layout") as response:
        layout = response.read().decode()
    assert "next-recording" in layout and "open-recording" in layout
    assert "last recording" in api.open_next()["error"]


def test_desktop_setup_page_is_prefilled_after_a_failed_next_recording(tmp_path):
    from resp_metrics.desktop import Api

    (tmp_path / "a.txt").write_text(
        (DATA / "labchart_file_pressures.example.txt").read_text()
    )
    api = Api()
    info = api.inspect(tmp_path / "a.txt")
    page = api.setup_page({"flow_col": "Missing"}, "a.txt: </script> failed")
    assert "window.PRESET" in page and '"flow_col": "Missing"' in page
    assert "</script> failed" not in page
    assert info["name"] in page


def test_volt_formulas_apply_labchart_calculations_to_volt_pressures():
    from resp_metrics.desktop import volt_formulas

    info = dict(
        source="rec.adicht",
        channels=[
            dict(name="Pmo", unit="V"),
            dict(name="Pes", unit="cmH2O"),
            dict(name="Pga", unit="V"),
        ],
    )
    options = dict(
        flow_col="flow",
        pressure_col="Pmo",
        pes_col="Pes",
        pga_col="Pga",
        labchart_formulas={"Pga": {"unit": "cmH2O", "source": "stored"}},
    )
    updated, added = volt_formulas(info, options)
    assert added == ["Pmo"]
    assert updated["labchart_formulas"] == {
        "Pga": {"unit": "cmH2O", "source": "stored"},
        "Pmo": {"unit": "cmH2O"},
    }
    assert "labchart_formulas" in options and "Pmo" not in options["labchart_formulas"]
    assert volt_formulas({**info, "source": "rec.txt"}, options) == (options, [])


def test_desktop_maneuvers_open_in_the_main_window_and_chain(tmp_path):
    from resp_metrics.desktop import Api

    for name in ("a.txt", "b.txt"):
        write_maneuver_recording(tmp_path / name)

    class Window:
        def set_title(self, title):
            self.title = title

        def load_html(self, page):
            self.page = page

    api = Api()
    api._window = Window()
    api.inspect(tmp_path / "a.txt")
    api.measure_maneuvers({**MANEUVERS, "mip_label": "mip"})
    assert api._window.title == "MIP and twitches · a.txt"
    for action in ("show_setup", "review_breathing", "open_next"):
        assert f"go('{action}')" in api._window.page
    assert api.open_next() == dict(mip=1, twitch=1)
    assert api._window.title == "MIP and twitches · b.txt"
    assert "last recording" in api.open_next()["error"]


def test_desktop_saves_maneuver_exclusions_and_exports_them(tmp_path, monkeypatch):
    import pandas as pd

    from resp_metrics.desktop import Api

    source = tmp_path / "mip.txt"
    write_maneuver_recording(source)
    api = Api()
    api.inspect(source)
    api.measure_maneuvers({**MANEUVERS, "mip_label": "mip"})
    assert "Invalid decision" in api.save_maneuver_decisions({"x": 1})["error"]
    saved = api.save_maneuver_decisions(
        {"twitch-1-1": {"excluded": True, "reason": " leak "}}
    )
    assert saved["path"] == str(tmp_path / "reviews" / "mip.maneuvers.json")

    api = Api()  # A new session reads the saved decisions.
    api.inspect(source)
    api.measure_maneuvers({**MANEUVERS, "mip_label": "mip"})
    assert api._decisions == {"twitch-1-1": {"excluded": True, "reason": "leak"}}
    monkeypatch.setattr(api, "_dialog", lambda *a, **k: tmp_path / "s.csv")
    api.save_maneuvers()
    twitch = pd.read_csv(tmp_path / "s-twitch.csv", keep_default_na=False)
    mip = pd.read_csv(tmp_path / "s-mip.csv", keep_default_na=False)
    assert twitch[["excluded", "reason"]].values.tolist() == [[True, "leak"]]
    assert mip[["excluded", "reason"]].values.tolist() == [[False, ""]]
