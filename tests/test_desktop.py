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
