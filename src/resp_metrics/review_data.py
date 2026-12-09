"""Data and replayable decisions for the optional local review application."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from labchart_parser.exceptions import FileParsingError, NoDataError

from ._adicht import (
    TXT_HELP,
    export_adicht,
    in_process,
    read_adicht,
    read_adichtion_export,
    validate_adicht,
)
from ._labchart import block_labels
from .api import compute_from_labchart, filtered_block, load_labchart, remember_labchart
from .columns import rating_channels
from .effort import effort_from_cycles
from .summary import summarize_cycles
from .utils import convert_flow_unit


def _digest(path):
    checksum = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def cycle_key(block, number):
    """Cycle number is safe within the fingerprinted analysis and marker set."""
    return f"{int(block)}:{int(number)}"


def _selected_channels(options):
    """Channel titles an analysis reads, to limit a native export."""
    keys = (
        "flow_col",
        "volume_col",
        "pressure_col",
        "pes_col",
        "pga_col",
        "pdi_col",
        "petco2_col",
        "spo2_col",
        "vas_s_col",
        "vas_a_col",
    )
    selected = [options[key] for key in keys if options.get(key)]
    return selected + list((options.get("rating_cols") or {}).values())


class ReviewData:
    """Load immutable signals and analysis once, keeping decisions per browser."""

    def __init__(self, source, *, adichtion=None, **options):
        native = Path(source).suffix.lower() == ".adicht"
        self.source = Path(source).resolve()
        checksum = _digest(self.source)
        options = dict(options)
        options.pop("output_dir", None)
        options.pop("output_prefix", None)
        for key in ("stim_col", "mip_label"):  # MIP and twitch options
            options.pop(key, None)
        options.setdefault("block", None)
        if native and in_process(adichtion):
            try:
                self.lc, version = read_adicht(
                    self.source,
                    _selected_channels(options),
                    options.get("labchart_formulas"),
                )
            except Exception as exc:
                raise ValueError(f"adichtion failed: {exc}. {TXT_HELP}") from exc
            remember_labchart(self.source, self.lc)
            validate_adicht(self.lc, len(self.lc.blocks), options)
            self.result = compute_from_labchart(self.source, **options)
            self.result["analysis"]["source_import"] = dict(
                format="adicht", converter=version, reader="in-memory"
            )
        elif native and options.get("labchart_formulas"):
            raise ValueError(
                "labchart_formulas needs the adichtion library in this environment"
            )
        elif native:
            with tempfile.TemporaryDirectory(prefix="resp-metrics-") as directory:
                converted = Path(directory) / "recording.txt"
                version, records = export_adicht(
                    self.source, converted, adichtion, _selected_channels(options)
                )
                try:
                    self.lc = read_adichtion_export(converted)
                    remember_labchart(converted, self.lc)
                except (FileParsingError, NoDataError, KeyError) as exc:
                    raise ValueError(
                        f"Unable to read the adichtion export. {TXT_HELP}"
                    ) from exc
                validate_adicht(self.lc, records, options)
                self.result = compute_from_labchart(converted, **options)
                self.result["analysis"]["source_import"] = dict(
                    format="adicht", converter=version, txt_sha256=_digest(converted)
                )
        else:
            self.result = compute_from_labchart(self.source, **options)
            self.lc = load_labchart(self.source)
        if checksum != _digest(self.source):
            raise ValueError(
                "The source changed while loading. Open the recording again."
            )
        self.blocks = self.result["analysis"]["blocks"]
        # The UI uses dictionaries even for a single explicitly selected block.
        for key in (
            "cycles",
            "ventilatory",
            "effort",
            "ventilator",
            "qc",
            "qc_summary",
        ):
            if not isinstance(self.result[key], dict):
                self.result[key] = {self.blocks[0]: self.result[key]}
        self.parameters = self.result["analysis"]["parameters"]
        self.ratings = list(rating_channels(self.parameters))
        self.block_labels = block_labels(
            self.lc,
            (
                self.parameters.get("insp_label", "INSPI"),
                self.parameters.get("expi_label", "EXPI"),
            ),
        )
        self.frames, self.details, self.channels = {}, {}, {}
        self.cycles = {}
        for block in self.blocks:
            flow_col = self.parameters["flow_col"]
            lowpass = self.parameters.get("flow_lowpass_hz")
            raw = self.lc.get_block_df(block)
            frame = filtered_block(self.lc, block, flow_col, lowpass).copy()
            unit = self.result["analysis"]["units"][block]["used"]
            signals = pd.DataFrame({"time_block": frame["time_block"].to_numpy()})
            signals["Flow"] = convert_flow_unit(frame[flow_col].to_numpy(), unit)
            if lowpass:
                # Shown behind the filtered flow; never measured.
                signals["Flow_raw"] = convert_flow_unit(raw[flow_col].to_numpy(), unit)
            channels = ["Flow"]
            for label, parameter in (
                ("Airway", "pressure_col"),
                ("Pes", "pes_col"),
                ("Pga", "pga_col"),
                ("Pdi", "pdi_col"),
            ):
                channel = self.parameters[parameter]
                if channel is not None:
                    signals[label] = frame[channel].to_numpy()
                    channels.append(label)
            if "Pdi" not in signals and "Pes" in signals and "Pga" in signals:
                signals["Pdi"] = signals["Pga"] - signals["Pes"]
                channels.append("Pdi")
            references = {}
            if self.parameters["pes_col"] is not None:
                effort_from_cycles(
                    frame,
                    self.result["cycles"][block],
                    pes_col=self.parameters["pes_col"],
                    pga_col=self.parameters["pga_col"],
                    pdi_col=self.parameters["pdi_col"],
                    flow_col=self.parameters["flow_col"],
                    flow_unit=unit,
                    mechanically_ventilated=self.parameters.get(
                        "inspiratory_flow_positive",
                        self.parameters["mechanically_ventilated"],
                    ),
                    pdi_max=self.parameters["pdi_max"],
                    pga_max=self.parameters["pga_max"],
                    details=references,
                )
            self.frames[block], self.details[block], self.channels[block] = (
                signals,
                references,
                channels,
            )
            for row in self.result["cycles"][block].to_dict("records"):
                self.cycles[cycle_key(block, row["n_cycle"])] = row
        markers = list(self.cycles.values())
        # Diagnostics derive from the source and settings already fingerprinted.
        analysis = {
            key: value
            for key, value in self.result["analysis"].items()
            if key != "diagnostics"
        }
        signature = dict(source_sha256=checksum, analysis=analysis, cycles=markers)
        self.fingerprint = hashlib.sha256(
            json.dumps(signature, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
        self.source_sha256 = checksum

    def document(self, decisions):
        """Validate decisions before saving, replaying or exporting a selection."""
        if not isinstance(decisions, dict):
            raise ValueError("Review decisions must be a mapping")
        for key, decision in decisions.items():
            if key not in self.cycles or not isinstance(decision, dict):
                raise ValueError("Review contains an unknown cycle")
            if decision.get("status") not in ("accepted", "excluded"):
                raise ValueError("Unknown review status")
            reason = decision.get("reason", "")
            if not isinstance(reason, str) or len(reason) > 2000:
                raise ValueError("Reasons must contain at most 2000 characters")
            if decision["status"] == "excluded" and not reason.strip():
                raise ValueError("An exclusion requires a reason")
        return dict(
            schema_version=1,
            source_name=self.source.name,
            source_sha256=self.source_sha256,
            analysis_fingerprint=self.fingerprint,
            analysis=self.result["analysis"],
            cycles=list(self.cycles.values()),
            decisions=decisions,
        )

    def load(self, path):
        """Read a review only when it matches the data, settings and markers."""
        path = Path(path)
        if not path.exists():
            return dict(decisions={}, revision=None)
        try:
            content = path.read_bytes()
            document = json.loads(content)
            if (
                not isinstance(document, dict)
                or document.get("schema_version") != 1
                or document.get("analysis_fingerprint") != self.fingerprint
                or document.get("source_sha256") != self.source_sha256
            ):
                raise ValueError("Review does not match this recording and analysis")
            self.document(document.get("decisions"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("The review file is not valid JSON") from exc
        return dict(
            decisions=document["decisions"],
            revision=hashlib.sha256(content).hexdigest(),
        )

    def save(self, path, state):
        """Atomically save with conflict detection across tabs and app processes."""
        document = self.document(state["decisions"])
        document["saved_utc"] = datetime.now(timezone.utc).isoformat()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_name(path.name + ".lock")
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise ValueError("Another save is in progress. Try again.") from exc
        os.close(descriptor)
        temporary = None
        try:
            current = _digest(path) if path.exists() else None
            if current != state.get("revision"):
                raise ValueError("The saved review changed. Reload it before saving.")
            content = (json.dumps(document, indent=2, allow_nan=False) + "\n").encode()
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            os.replace(temporary, path)
            return dict(
                decisions=state["decisions"],
                revision=hashlib.sha256(content).hexdigest(),
            )
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            lock.unlink()

    def selected(self, block, decisions):
        """Apply explicit exclusions, retaining unreviewed breaths."""
        frame = self.result["ventilatory"][block]
        keep = [
            decisions.get(cycle_key(block, n), {}).get("status") != "excluded"
            for n in frame["n_cycle"]
        ]
        return frame.loc[keep].copy()

    def summary(self, block, decisions):
        """Compare all and retained breaths using the package summary function."""
        return pd.concat(
            [
                summarize_cycles(
                    self.result["ventilatory"][block], ratings=self.ratings
                ).assign(selection="All cycles"),
                summarize_cycles(
                    self.selected(block, decisions), ratings=self.ratings
                ).assign(selection="Retained cycles"),
            ],
            ignore_index=True,
        )
