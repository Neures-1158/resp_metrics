"""Describe a recording before analysis: channels, units, comments, guesses.

Used by the desktop setup screen to fill its channel menus. Guesses are only
suggestions shown to the user, who confirms every channel before analysis.
"""

from __future__ import annotations

import re
import tempfile
from collections import Counter
from pathlib import Path

from labchart_parser import LabChartFile

from ._adicht import adicht_metadata, export_adicht
from ._labchart import decimal_compatible_path, header_units

__all__ = ["guess_options", "inspect_recording"]

# Option: name patterns, tried in order, matched on the lowercased channel title.
_PATTERNS = {
    "flow_col": (r"flow", r"d[ée]bit", r"v'?dot", r".*flow$"),
    "volume_col": (r"vol(ume)?", r"vt"),
    "pressure_col": (r"pmo", r"paw", r"pao", r"pressure", r"pression", r"pm"),
    "pes_col": (r"pes", r"poes", r"oesophageal.*", r"esophageal.*"),
    "pga_col": (r"pga", r"gastric.*"),
    "pdi_col": (r"pdi",),
    "petco2_col": (r"petco2", r"etco2", r"co2", r"pco2"),
    "spo2_col": (r"spo2", r"sat", r"sao2"),
    "stim_col": (r"stim", r"stim.*", r"trig.*"),
}
_RATING = re.compile(r"^(vas|eva|borg)\b", re.IGNORECASE)


def _channels(lc):
    """Union of channel titles over blocks, with the first declared unit."""
    channels = {}
    for header in lc.metadata.get("blocks") or [{}]:
        titles = header.get("ChannelTitle", [])
        units, _ = header_units(header)
        for index, title in enumerate(titles):
            unit = units[index].strip() if index < len(units) else ""
            unit = "" if unit == "*" else unit
            if not channels.get(title):
                channels[title] = unit
    for title in getattr(lc, "channels", []) or []:
        channels.setdefault(title, "")
    return [dict(name=name, unit=unit) for name, unit in channels.items()]


def _comments(lc):
    labels = Counter(
        str(comment).strip()
        for comment in lc.comments["Comment"]
        if str(comment).strip()
    )
    return [dict(label=label, count=count) for label, count in labels.most_common(12)]


def _slug(title):
    return re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_") or "rating"


def guess_options(channels, comments):
    """Suggest analysis options from channel titles and comment labels."""
    names = [channel["name"] for channel in channels]
    taken, options = set(), {}
    for option, patterns in _PATTERNS.items():
        for pattern in patterns:
            match = next(
                (
                    name
                    for name in names
                    if name not in taken and re.fullmatch(pattern, name.lower())
                ),
                None,
            )
            if match:
                options[option] = match
                taken.add(match)
                break
    ratings = {}
    for name in names:
        if name not in taken and _RATING.match(name):
            ratings[_slug(name)] = name
    if ratings:
        options["rating_cols"] = ratings
    labels = [item["label"] for item in comments]
    for option, prefix, default in (
        ("insp_label", "insp", "INSPI"),
        ("expi_label", "exp", "EXPI"),
    ):
        candidates = [label for label in labels if label.lower().startswith(prefix)]
        options[option] = (
            default if default in labels or not candidates else candidates[0]
        )
    return options


def inspect_recording(path, adichtion=None):
    """Return blocks, channels with units, frequent comments and suggestions."""
    path = Path(path)
    metadata = (
        adicht_metadata(path)
        if path.suffix.lower() == ".adicht" and adichtion is None
        else None
    )
    if metadata is not None:
        blocks = metadata["blocks"]
        channels = [
            dict(name=item["name"], unit=item["unit"]) for item in metadata["channels"]
        ]
        counts = Counter(text.strip() for text in metadata["comments"] if text.strip())
        comments = [
            dict(label=label, count=count) for label, count in counts.most_common(12)
        ]
    else:
        with tempfile.TemporaryDirectory(prefix="resp-metrics-") as directory:
            if path.suffix.lower() == ".adicht":
                converted = Path(directory) / "recording.txt"
                export_adicht(path, converted, adichtion)
                lc = LabChartFile.from_file(converted)
            else:
                with decimal_compatible_path(path) as parser_path:
                    lc = LabChartFile.from_file(parser_path)
        blocks, channels, comments = list(lc.blocks), _channels(lc), _comments(lc)
    return dict(
        source=str(path),
        name=path.name,
        blocks=blocks,
        channels=channels,
        comments=comments,
        guesses=guess_options(channels, comments),
    )
