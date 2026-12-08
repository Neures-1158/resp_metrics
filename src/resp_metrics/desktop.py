"""Desktop launcher: open a recording and review it in a native window.

The window shows the same local Dash review as ``resp-metrics-review``. The
analysis options come from an optional JSON file in the batch format.
"""

from __future__ import annotations

import html
import os
import socket
import threading
import time
import urllib.request
from pathlib import Path

from .batch import read_options
from .review import create_app, default_review_file
from .review_data import ReviewData

__all__ = ["main", "review_path"]

_PAGE = """<!doctype html><meta charset="utf-8">
<body style="font: 15px -apple-system, sans-serif; margin: 3em; color: #222">
<h2 style="font-weight: 600">resp_metrics</h2>{}</body>"""


def review_path(data):
    """Save reviews in a ``reviews`` folder next to the recording."""
    return data.source.parent / "reviews" / default_review_file(data).name


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for(port, timeout=20.0):
    """Wait until the local review server accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError("The review server did not start")


def _message(window, text):
    window.load_html(_PAGE.format(text))


def _choose(window, webview, title, types):
    chosen = window.create_file_dialog(
        webview.FileDialog.OPEN, allow_multiple=False, file_types=types
    )
    return Path(chosen[0]) if chosen else None


def _run(window, webview):
    # RESP_METRICS_DESKTOP_SOURCE and _CONFIG skip the dialogs for smoke tests.
    preset = os.environ.get("RESP_METRICS_DESKTOP_SOURCE")
    source = (
        Path(preset)
        if preset
        else _choose(
            window,
            webview,
            "Recording",
            ("LabChart recordings (*.txt;*.adicht)", "All files (*.*)"),
        )
    )
    if source is None:
        window.destroy()
        return
    _message(
        window,
        f"<p>Recording: <b>{html.escape(source.name)}</b></p>"
        "<p>Choose an analysis configuration (JSON), or cancel to use "
        "<code>Flow</code> as the flow channel with default settings.</p>",
    )
    if preset:
        config = os.environ.get("RESP_METRICS_DESKTOP_CONFIG")
        config = Path(config) if config else None
    else:
        config = _choose(window, webview, "Configuration", ("JSON (*.json)",))
    try:
        options = read_options(config) if config else {}
        options.setdefault("flow_col", "Flow")
        _message(window, f"<p>Analysing {html.escape(source.name)}…</p>")
        data = ReviewData(source, **options)
        if not data.cycles:
            raise ValueError(
                "No complete cycle was found. Check the marker labels and the "
                "flow channel in the configuration."
            )
        app = create_app(data, review_path(data))
    except Exception as exc:  # Shown to the user instead of a silent failure.
        if preset:
            print(f"SMOKE FAILED {type(exc).__name__}: {exc}", flush=True)
            window.destroy()
            return
        _message(
            window,
            f"<p style='color:#a00'>{html.escape(f'{type(exc).__name__}: {exc}')}"
            "</p><p>Close the window and try again.</p>",
        )
        return
    port = _free_port()
    threading.Thread(
        target=app.run,
        kwargs=dict(host="127.0.0.1", port=port, debug=False),
        daemon=True,
    ).start()
    _wait_for(port)
    window.set_title(f"resp_metrics · {source.name}")
    window.load_url(f"http://127.0.0.1:{port}/")
    if preset:
        for path in ("/", "/_dash-layout", "/assets/review.css", "/assets/review.js"):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}") as response:
                assert response.status == 200, path
        print(f"SMOKE OK {len(data.cycles)} cycles", flush=True)
        window.destroy()


def main():
    """Open the desktop review window."""
    import webview

    window = webview.create_window(
        "resp_metrics",
        html=_PAGE.format("<p>Choose a LabChart recording to review.</p>"),
        width=1400,
        height=900,
    )
    webview.start(_run, (window, webview))


if __name__ == "__main__":
    main()
