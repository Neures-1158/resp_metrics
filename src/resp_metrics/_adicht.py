"""Convert native LabChart recordings with the adichtion converter."""

import os
import re
import shutil
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import numpy as np

from .utils import convert_flow_unit

INSTALL_HELP = "Install it separately (uv tool install adichtion==1.1.0)."
# Apps started from the macOS Finder do not inherit the shell PATH.
_TOOL_DIRS = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
# Tells a frozen desktop app to run adichtion instead of its own window.
RUN_ADICHTION = "RESP_METRICS_RUN_ADICHTION"


def _converter(executable):
    """Return the adichtion command prefix and environment."""
    name = executable or "adichtion"
    found = shutil.which(name) or (
        None
        if executable
        else shutil.which(
            name, path=os.pathsep.join(str(Path(d).expanduser()) for d in _TOOL_DIRS)
        )
    )
    if found is not None:
        # Resolve relative executable paths before passing them to subprocess.
        return [str(Path(found).resolve())], None
    if executable is None and find_spec("adichtion") is not None:
        if getattr(sys, "frozen", False):
            return [sys.executable], {**os.environ, RUN_ADICHTION: "1"}
        return [sys.executable, "-m", "adichtion"], None
    raise ValueError(f"adichtion executable not found. {INSTALL_HELP}")


TXT_HELP = "Export the required channels and comments to TXT in LabChart."


def adicht_metadata(path):
    """Read stored channels, units and comments without exporting samples.

    Return None when the adichtion library is not importable here.
    """
    if find_spec("adichtion") is None:
        return None
    from adichtion import AdichtFile

    with AdichtFile(str(path)) as recording:
        first = recording.records[0] if recording.records else None
        channels = [
            dict(
                name=channel.title,
                unit=first.value_label(channel.index) if first else "",
                number=channel.index + 1,
            )
            for channel in recording.channels
            if recording.has_data(channel.index)
        ]
        comments = [
            comment.text for record in recording.records for comment in record.comments
        ]
        return dict(
            blocks=list(range(1, len(recording.records) + 1)),
            channels=channels,
            comments=comments,
        )


def export_adicht(source, target, executable, channels=None):
    """Export all records and return the converter version for the review.

    ``channels`` limits the export to these titles when the adichtion library
    can resolve their numbers, which keeps the text export small.
    """
    selection = []
    if channels and executable is None:
        try:
            metadata = adicht_metadata(source)
        except Exception:  # The converter reports unreadable files below.
            metadata = None
        if metadata is not None:
            numbers = {item["name"]: item["number"] for item in metadata["channels"]}
            if set(channels) <= numbers.keys():
                selection = [
                    "--channels",
                    ",".join(str(numbers[name]) for name in dict.fromkeys(channels)),
                ]
    prefix, env = _converter(executable)
    try:
        version = subprocess.run(
            [*prefix, "--version"], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()
        export = subprocess.run(
            [
                *prefix,
                "export",
                str(source),
                "-o",
                str(target),
                "--format",
                "txt",
                "--all-records",
                *selection,
            ],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip().splitlines()
        error = detail[-1] if detail else f"exit status {exc.returncode}"
        raise ValueError(f"adichtion failed: {error}. {TXT_HELP}") from exc
    records = re.search(r"\(all (\d+) records\)", export.stdout)
    if records is None or not target.is_file():
        raise ValueError(f"adichtion did not produce the expected export. {TXT_HELP}")
    return version, int(records[1])


def validate_adicht(lc, records, options):
    """Reject ambiguous markers and signals with missing or incompatible units."""
    if len(lc.blocks) != records:
        raise ValueError(f"adichtion did not preserve all recording blocks. {TXT_HELP}")

    block = options["block"]
    selected = (
        lc.blocks if block is None else block if isinstance(block, list) else [block]
    )
    flow = options["flow_col"]
    flow_override = options.get("flow_unit")
    channel_units = {
        "pressure_col": "cmH2O",
        "pes_col": "cmH2O",
        "pga_col": "cmH2O",
        "pdi_col": "cmH2O",
        "volume_col": "L",
        "petco2_col": "mmHg",
        "spo2_col": "%",
        "vas_s_col": None,
        "vas_a_col": None,
    }
    channels = {
        key: options[key] for key in channel_units if options.get(key) is not None
    }
    for name, channel in (options.get("rating_cols") or {}).items():
        channel_units[f"rating {name}"] = None
        channels[f"rating {name}"] = channel
    labels = {
        options.get("insp_label", "INSPI").strip().upper(),
        options.get("expi_label", "EXPI").strip().upper(),
    }
    for number in selected:
        if number not in lc.blocks:
            continue  # The analysis API validates the block selection.
        header = lc.metadata["blocks"][number - 1]
        titles, units = header.get("ChannelTitle", []), header.get("UnitName", [])
        frame = lc.get_block_df(number)
        declared = {}
        for channel in (flow, *channels.values()):
            if (
                titles.count(channel) != 1
                or channel not in frame.columns
                or not np.isfinite(frame[channel]).any()
            ):
                raise ValueError(
                    f"Block {number}: missing or ambiguous stored channel {channel!r}. "
                    f"Available channels: {lc.channels}. {TXT_HELP}"
                )
            index = titles.index(channel)
            declared[channel] = units[index].strip() if index < len(units) else ""
        try:
            factor = convert_flow_unit(np.ones(1), declared[flow])[0]
            if (
                flow_override is not None
                and factor != convert_flow_unit(np.ones(1), flow_override)[0]
            ):
                raise ValueError("Flow unit override differs from the stored unit")
        except ValueError as exc:
            raise ValueError(
                f"Block {number}: flow channel {flow!r} has unit {declared[flow]!r}. "
                f"Use the calibrated stored flow unit. {TXT_HELP}"
            ) from exc
        for channel, unit in (options.get("channel_units") or {}).items():
            if channel in declared:
                declared[channel] = unit
        for key, channel in channels.items():
            expected = channel_units[key]
            unit = declared[channel].lower().replace(" ", "").replace("₂", "2")
            if expected is not None and unit != expected.lower():
                raise ValueError(
                    f"Block {number}: {channel!r} is stored in "
                    f"{declared[channel] or 'no unit'!r}, expected {expected}. "
                    "Apply a units conversion to this channel in LabChart, "
                    "or leave it unselected."
                )

    comments = lc.comments
    for comment in comments.loc[comments["block"].isin(selected), "Comment"]:
        # adichtion joins comments on the same row with this unescaped separator.
        parts = comment.split(" | ")
        if len(parts) > 1 and labels.intersection(
            part.strip().upper() for part in parts
        ):
            raise ValueError(
                f"adichtion grouped a respiratory marker with another comment. {TXT_HELP}"
            )
