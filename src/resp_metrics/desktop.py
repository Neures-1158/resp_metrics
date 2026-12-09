"""Desktop app: choose a recording, confirm its channels, review its cycles.

A setup page lists the channels read from the recording header with suggested
assignments. The confirmed options, in the batch JSON format, open the same
local Dash review as ``resp-metrics-review`` in the native window.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.request
from pathlib import Path

from ._diagnostics import describe
from .batch import read_options, validate_options
from .recording_info import inspect_recording
from .review import create_app, default_review_file
from .review_data import ReviewData

__all__ = ["Api", "main", "review_path"]

SETUP_PAGE = Path(__file__).with_name("desktop_assets") / "setup.html"


def review_path(data):
    """Save reviews in a ``reviews`` folder next to the recording."""
    return data.source.parent / "reviews" / default_review_file(data).name


_EXPECTED = {
    "pressure_col": "cmH2O",
    "pes_col": "cmH2O",
    "pga_col": "cmH2O",
    "pdi_col": "cmH2O",
}


def check_units(info, options):
    """Reject an uncalibrated pressure before the slow analysis starts.

    A channel named in ``labchart_formulas`` takes the unit given there.
    """
    units = {item["name"]: item["unit"] for item in (info or {}).get("channels", [])}
    for title, spec in (options.get("labchart_formulas") or {}).items():
        units[title] = spec if isinstance(spec, str) else spec.get("unit", "")
    for key, expected in _EXPECTED.items():
        channel = options.get(key)
        unit = units.get(channel, "")
        if channel and unit and unit.replace(" ", "").lower() != expected.lower():
            raise ValueError(
                f"{channel!r} is stored in {unit!r}, expected {expected}. Apply a "
                "units conversion to this channel in LabChart, recompute it with "
                "labchart_formulas in the configuration, or leave it unselected."
            )


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for(port, timeout=60.0):
    """Wait until the local review server accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError("The review server did not start")


def _errors_as_messages(method):
    """Return {"error": text} to the page instead of raising in JavaScript."""

    def wrapper(self, *args):
        try:
            return method(self, *args)
        except Exception as exc:  # Shown on the setup page.
            return {"error": f"{type(exc).__name__}: {exc}"}

    wrapper.__name__ = method.__name__
    return wrapper


class Api:
    """Functions called from the setup page through pywebview."""

    def __init__(self):
        self._window = None
        self._source = None
        self._data = None
        self._url = None
        self._info = None
        self._maneuvers = None

    def _dialog(self, kind, types, **kwargs):
        import webview

        chosen = self._window.create_file_dialog(
            getattr(webview.FileDialog, kind), file_types=types, **kwargs
        )
        if not chosen:
            return None
        return Path(chosen if isinstance(chosen, str) else chosen[0])

    def inspect(self, path):
        self._source = Path(path)
        self._data = None
        self._info = inspect_recording(self._source)
        return self._info

    @_errors_as_messages
    def choose_recording(self):
        path = self._dialog(
            "OPEN", ("LabChart recordings (*.txt;*.adicht)", "All files (*.*)")
        )
        return self.inspect(path) if path else False

    @_errors_as_messages
    def load_config(self):
        path = self._dialog("OPEN", ("Configuration (*.json)",))
        return read_options(path) if path else False

    @_errors_as_messages
    def save_config(self, options):
        validate_options(options)
        name = f"{self._source.stem}.json" if self._source else "analysis.json"
        path = self._dialog("SAVE", ("Configuration (*.json)",), save_filename=name)
        if path is None:
            return False
        path.write_text(json.dumps(options, indent=2) + "\n", encoding="utf-8")
        return {"path": str(path)}

    @_errors_as_messages
    def analyse(self, options):
        if self._source is None:
            raise ValueError("Choose a recording first")
        options = validate_options(dict(options))
        check_units(self._info, options)
        data = ReviewData(self._source, **options)
        if not data.cycles:
            raise ValueError(
                "No complete cycle was found. Check the marker labels and the "
                "flow channel."
            )
        self._data = data
        return {
            "cycles": len(data.cycles),
            "warnings": describe(data.result["analysis"]["diagnostics"]),
        }

    @_errors_as_messages
    def open_review(self):
        if self._data is None:
            raise ValueError("Analyse the recording first")
        app = create_app(self._data, review_path(self._data))
        port = _free_port()
        threading.Thread(
            target=app.run,
            kwargs=dict(host="127.0.0.1", port=port, debug=False),
            daemon=True,
        ).start()
        _wait_for(port)
        self._url = f"http://127.0.0.1:{port}/"
        if self._window is not None:
            self._window.set_title(f"resp_metrics · {self._data.source.name}")
            self._window.load_url(self._url)
        return {"url": self._url}

    @_errors_as_messages
    def measure_maneuvers(self, options):
        """Measure MIP and twitches and show them in a second window."""
        from .maneuver_page import maneuver_page
        from .maneuvers import (
            load_recording,
            maneuver_channels,
            maneuvers_from_labchart,
        )

        if self._source is None:
            raise ValueError("Choose a recording first")
        options = validate_options(dict(options))
        check_units(self._info, options)
        keys = ("pressure_col", "pes_col", "pga_col", "pdi_col", "stim_col")
        settings = {key: options[key] for key in keys if options.get(key)}
        if options.get("mip_label"):
            settings["mip_label"] = options["mip_label"]
        lc = load_recording(self._source, maneuver_channels(settings))
        result = maneuvers_from_labchart(lc, **settings)
        self._maneuvers = result
        page = maneuver_page(
            lc, result, settings, f"MIP and twitches · {self._source.name}"
        )
        if self._window is not None:
            import webview

            webview.create_window(
                f"MIP and twitches · {self._source.name}",
                html=page,
                js_api=self,
                width=1200,
                height=860,
            )
        return {"mip": len(result["mip"]), "twitch": len(result["twitch"])}

    @_errors_as_messages
    def save_maneuvers(self):
        if self._maneuvers is None:
            raise ValueError("Measure the MIP and twitches first")
        name = f"{self._source.stem}-maneuvers.csv"
        path = self._dialog("SAVE", ("CSV (*.csv)",), save_filename=name)
        if path is None:
            return False
        stem = path.with_suffix("")
        stem = stem.with_name(stem.name.removesuffix("-maneuvers"))
        paths = []
        for kind in ("mip", "twitch"):
            target = stem.with_name(f"{stem.name}-{kind}.csv")
            self._maneuvers[kind].to_csv(target, index=False)
            paths.append(str(target))
        return {"paths": paths}

    def show_setup(self):
        self._data = None
        self._window.set_title("resp_metrics")
        self._window.load_html(SETUP_PAGE.read_text(encoding="utf-8"))


def smoke(source, config=None):
    """Run the setup steps without dialogs and check the served review."""
    api = Api()
    info = api.inspect(source)
    options = {**info["guesses"], **(read_options(config) if config else {})}
    result = api.analyse(options)
    if "error" in result:
        raise RuntimeError(result["error"])
    opened = api.open_review()
    if "error" in opened:
        raise RuntimeError(opened["error"])
    for path in ("", "_dash-layout", "assets/review.css", "assets/review.js"):
        with urllib.request.urlopen(api._url + path) as response:
            assert response.status == 200, path
    return result


def main():
    """Open the desktop app, or run a smoke test when a source is preset."""
    preset = os.environ.get("RESP_METRICS_DESKTOP_SOURCE")
    if preset:
        try:
            result = smoke(preset, os.environ.get("RESP_METRICS_DESKTOP_CONFIG"))
        except Exception as exc:
            print(f"SMOKE FAILED {type(exc).__name__}: {exc}", flush=True)
            raise SystemExit(1) from exc
        print(
            f"SMOKE OK {result['cycles']} cycles, {len(result['warnings'])} warnings",
            flush=True,
        )
        return

    import webview
    from webview.menu import Menu, MenuAction

    webview.settings["ALLOW_DOWNLOADS"] = True

    api = Api()
    window = webview.create_window(
        "resp_metrics",
        html=SETUP_PAGE.read_text(encoding="utf-8"),
        js_api=api,
        width=1100,
        height=860,
        min_size=(760, 560),
    )
    api._window = window
    menu = [Menu("File", [MenuAction("Open another recording…", api.show_setup)])]
    webview.start(menu=menu)


if __name__ == "__main__":
    main()
