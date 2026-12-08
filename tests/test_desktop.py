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
