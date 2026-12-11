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
from datetime import datetime, timezone
from pathlib import Path

from ._diagnostics import describe
from .batch import read_options, validate_options
from .recording_info import inspect_recording
from .review import create_app, default_review_file
from .review_data import ReviewData

__all__ = ["Api", "main", "review_path"]

RECORDING_SUFFIXES = (".txt", ".adicht")
SETUP_PAGE = Path(__file__).with_name("desktop_assets") / "setup.html"
ICON = SETUP_PAGE.with_name("icon.png")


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


def volt_formulas(info, options):
    """Apply LabChart's formula to pressures stored in volts.

    A native recording often stores a pressure in volts and shows it in cmH2O
    through a channel calculation. The stored volts cannot be analysed, so the
    formula is the only reading. A channel already named in
    ``labchart_formulas`` keeps its specification. Returns the options and the
    channels added.
    """
    if not str((info or {}).get("source", "")).lower().endswith(".adicht"):
        return options, []
    units = {item["name"]: item["unit"] for item in info.get("channels", [])}
    formulas = dict(options.get("labchart_formulas") or {})
    added = []
    for key, expected in _EXPECTED.items():
        channel = options.get(key)
        unit = units.get(channel, "").replace(" ", "")
        if channel and channel not in formulas and unit in ("V", "mV", "µV", "uV"):
            formulas[channel] = {"unit": expected}
            added.append(channel)
    if not added:
        return options, []
    return {**options, "labchart_formulas": formulas}, added


def _formula_note(added):
    if not added:
        return []
    return [
        f"{', '.join(added)} stored in volts: converted to cmH2O with the "
        "channel calculation saved in LabChart. Compare one value with LabChart."
    ]


def check_decisions(decisions):
    """Validate ``{item id: {"excluded": True, "reason": text}}``."""
    if not isinstance(decisions, dict):
        raise ValueError("Decisions must map item ids to exclusions")
    checked = {}
    for key, value in decisions.items():
        if not (
            isinstance(key, str)
            and isinstance(value, dict)
            and value.get("excluded") is True
            and isinstance(value.get("reason", ""), str)
        ):
            raise ValueError(f"Invalid decision for {key!r}: {value!r}")
        checked[key] = dict(excluded=True, reason=value.get("reason", "").strip())
    return checked


def with_decisions(maneuvers, decisions):
    """MIP and twitch tables with ``excluded`` and ``reason`` columns."""
    from .maneuver_page import item_id

    out = {}
    for kind in ("mip", "twitch"):
        frame = maneuvers[kind].copy()
        keys = [item_id(kind, row) for _, row in frame.iterrows()]
        frame["excluded"] = [key in decisions for key in keys]
        frame["reason"] = [decisions.get(key, {}).get("reason", "") for key in keys]
        out[kind] = frame
    return out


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
        self._options = None
        self._mode = "review"
        self._decisions = {}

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
        chosen = validate_options(dict(options))
        options, added = volt_formulas(self._info, chosen)
        check_units(self._info, options)
        data = ReviewData(self._source, **options)
        if not data.cycles:
            raise ValueError(
                "No complete cycle was found. Check the marker labels and the "
                "flow channel."
            )
        self._data = data
        self._options = chosen  # Formulas are added again for each recording.
        return {
            "cycles": len(data.cycles),
            "warnings": _formula_note(added)
            + describe(data.result["analysis"]["diagnostics"]),
        }

    @_errors_as_messages
    def open_review(self):
        if self._data is None:
            raise ValueError("Analyse the recording first")
        app = create_app(self._data, review_path(self._data), desktop=True)
        port = _free_port()
        threading.Thread(
            target=app.run,
            kwargs=dict(host="127.0.0.1", port=port, debug=False),
            daemon=True,
        ).start()
        _wait_for(port)
        self._mode = "review"
        self._url = f"http://127.0.0.1:{port}/"
        if self._window is not None:
            self._window.set_title(f"resp_metrics · {self._data.source.name}")
            self._window.load_url(self._url)
        return {"url": self._url}

    @_errors_as_messages
    def measure_maneuvers(self, options=None):
        """Measure MIP and twitches and show them in the main window."""
        from .maneuver_page import maneuver_page
        from .maneuvers import (
            load_recording,
            maneuver_channels,
            maneuvers_from_labchart,
        )

        if self._source is None:
            raise ValueError("Choose a recording first")
        chosen = validate_options(dict(self._options if options is None else options))
        options, _ = volt_formulas(self._info, chosen)
        check_units(self._info, options)
        keys = ("pressure_col", "pes_col", "pga_col", "pdi_col", "stim_col")
        settings = {key: options[key] for key in keys if options.get(key)}
        if options.get("mip_label"):
            settings["mip_label"] = options["mip_label"]
        lc = load_recording(
            self._source,
            maneuver_channels(settings),
            labchart_formulas=options.get("labchart_formulas"),
        )
        result = maneuvers_from_labchart(lc, **settings)
        self._maneuvers = result
        self._decisions = self._load_decisions()
        self._options = chosen
        self._mode = "maneuvers"
        title = f"MIP and twitches · {self._source.name}"
        page = maneuver_page(
            lc, result, settings, title, desktop=True, decisions=self._decisions
        )
        if self._window is not None:
            self._window.set_title(title)
            self._window.load_html(page)
        return {"mip": len(result["mip"]), "twitch": len(result["twitch"])}

    @_errors_as_messages
    def review_breathing(self):
        """Analyse the cycles of the current recording with the same settings."""
        options = dict(self._options or {})
        try:
            result = self.analyse(options)
            if "error" in result:
                raise ValueError(result["error"])
            return self.open_review()
        except Exception as exc:
            self.show_setup(options, f"{self._source.name}: {exc}")
            return {"setup": str(self._source)}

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
        for kind, frame in with_decisions(self._maneuvers, self._decisions).items():
            target = stem.with_name(f"{stem.name}-{kind}.csv")
            frame.to_csv(target, index=False)
            paths.append(str(target))
        return {"paths": paths}

    def decisions_path(self):
        """MIP and twitch decisions, in the ``reviews`` folder of the recording."""
        return self._source.parent / "reviews" / f"{self._source.stem}.maneuvers.json"

    def _load_decisions(self):
        path = self.decisions_path()
        if not path.exists():
            return {}
        saved = json.loads(path.read_text(encoding="utf-8"))
        return check_decisions(saved.get("decisions", {}))

    @_errors_as_messages
    def save_maneuver_decisions(self, decisions):
        if self._maneuvers is None:
            raise ValueError("Measure the MIP and twitches first")
        self._decisions = check_decisions(decisions)
        path = self.decisions_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        document = dict(
            source=self._source.name,
            saved_utc=datetime.now(timezone.utc).isoformat(),
            decisions=self._decisions,
        )
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        return {"path": str(path)}

    def next_source(self):
        """Return the recording after the current one in its folder, by name."""
        if self._source is None:
            raise ValueError("Choose a recording first")
        siblings = sorted(
            path
            for path in self._source.parent.iterdir()
            if path.suffix.lower() in RECORDING_SUFFIXES
            and path.is_file()
            and not path.name.startswith(".")
        )
        later = [path for path in siblings if path.name > self._source.name]
        if not later:
            raise ValueError(f"{self._source.name} is the last recording in its folder")
        return later[0]

    @_errors_as_messages
    def open_next(self):
        """Open the next recording in the folder with the same settings.

        After MIP and twitches, it measures them; otherwise it reviews the
        cycles. When that fails, the setup page opens on that recording with
        the settings filled in and the reason shown.
        """
        source = self.next_source()
        options = dict(self._options or {})
        self.inspect(source)
        try:
            if self._mode == "maneuvers":
                result = self.measure_maneuvers(options)
                if "error" in result:
                    raise ValueError(result["error"])
                return result
            result = self.analyse(options)
            if "error" in result:
                raise ValueError(result["error"])
            return self.open_review()
        except Exception as exc:
            self.show_setup(options, f"{source.name}: {exc}")
            return {"setup": str(source)}

    def setup_page(self, options=None, message=None):
        """Return the setup page, prefilled with the current recording."""
        page = SETUP_PAGE.read_text(encoding="utf-8")
        if self._info is None:
            return page
        info = {**self._info, "guesses": {**self._info["guesses"], **(options or {})}}
        preset = json.dumps({"info": info, "message": message}).replace("</", "<\\/")
        return page.replace(
            "</head>", f"<script>window.PRESET = {preset};</script>\n</head>", 1
        )

    def show_setup(self, options=None, message=None):
        self._data = None
        if options is None:
            options = self._options
        self._window.set_title("resp_metrics")
        self._window.load_html(self.setup_page(options, message))
        return {}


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
    menu = [
        Menu(
            "File",
            [
                MenuAction("Open another recording…", lambda: api.show_setup()),
                MenuAction("Next recording in folder", api.open_next),
            ],
        )
    ]
    webview.start(menu=menu, icon=str(ICON))


if __name__ == "__main__":
    main()
