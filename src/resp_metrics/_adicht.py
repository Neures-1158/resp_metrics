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


def read_adichtion_export(path):
    """Read an adichtion text export as ``LabChartFile.from_file`` would.

    adichtion writes a regular layout: header lines per record, one
    numeric row per sample, and an optional ``#*`` comment after the last
    column. Each record is read with a single ``pandas.read_csv`` call instead
    of the line-by-line generic parser.
    """
    import io

    import pandas as pd
    from labchart_parser import LabChartFile
    from labchart_parser.parser import _finalize_block_meta, _parse_header_line

    text = Path(path).read_text(encoding="utf-8")
    sections = text.split("Interval=")[1:]
    if not sections:
        raise ValueError(f"adichtion did not produce the expected export. {TXT_HELP}")
    frames, metas = [], []
    for section in sections:
        meta, body = {}, "Interval=" + section
        while body and not body[0].isdigit() and body[0] != "-":
            line, _, body = body.partition("\n")
            _parse_header_line(line, meta)
        _finalize_block_meta(meta)
        titles = meta["ChannelTitle"]
        frame = pd.read_csv(
            io.StringIO(body),
            sep="\t",
            header=None,
            names=["Time", *titles, "Comment"],
            dtype={"Comment": str},
            na_values=["*"],
            keep_default_na=False,
            float_precision="round_trip",
        )
        if len(frame):
            frame["Comment"] = [
                (
                    (text.removeprefix("#*").strip() or None)
                    if isinstance(text, str)
                    else None
                )
                for text in frame["Comment"].tolist()
            ]
            frames.append(frame)
            metas.append(meta)
    if not frames:
        raise ValueError(f"adichtion did not produce the expected export. {TXT_HELP}")
    df = pd.concat(frames, ignore_index=True)
    df["block"] = np.repeat(np.arange(1, len(frames) + 1), [len(f) for f in frames])
    time_abs, offset = [], 0.0
    for meta, frame in zip(metas, frames, strict=True):
        tb = frame["Time"].to_numpy(float)
        tb0 = tb - tb[0]
        time_abs.append(tb0 + offset)
        interval = meta.get("Interval_s")
        if interval is None:
            interval = float(np.median(np.diff(tb0))) if len(tb0) > 1 else 0.0
        offset += tb0[-1] + interval
    df["time_abs"] = np.concatenate(time_abs)
    df["time_block"] = df["Time"] - df.groupby("block")["Time"].transform("first")
    df = df[
        [
            "Time",
            *metas[0]["ChannelTitle"],
            "Comment",
            "block",
            "time_abs",
            "time_block",
        ]
    ]
    top = dict(metas[0])
    for key in ("ChannelTitle", "Range", "TopValue", "BottomValue"):
        top.pop(key, None)
    top["blocks"] = metas
    return LabChartFile(df, top)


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
