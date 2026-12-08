"""Normalise decimal commas for the LabChart text parser."""

import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

_NUMBER = re.compile(rb"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?")
_COMMA_NUMBER = re.compile(rb"([ \t]*[+-]?(?:\d+,\d*|,\d+)(?:[eE][+-]?\d+)?)(?=\s|$)")


def _normalise_line(line, width):
    content = line.rstrip(b"\r\n")
    fields = content.split(b"\t", width)
    if fields[0] in (b"Interval=", b"ExcelDateTime=") and len(fields) > 1:
        match = _COMMA_NUMBER.match(fields[1])
        if match:
            fields[1] = match[0].replace(b",", b".") + fields[1][match.end() :]
    elif _NUMBER.fullmatch(fields[0].strip()):
        # Short annotation rows contain a timestamp followed by free text.
        count = width if len(fields) >= width else 1
        for index in range(count):
            if b"," in fields[index] and _NUMBER.fullmatch(fields[index].strip()):
                fields[index] = fields[index].replace(b",", b".")
    else:
        return line
    return b"\t".join(fields) + line[len(content) :]


def _normalised_lines(stream):
    width = None
    for line in stream:
        if line.startswith(b"ChannelTitle=\t"):
            width = line.count(b"\t") + 1
        elif width is None and _NUMBER.fullmatch(line.split(b"\t", 1)[0].strip()):
            width = line.count(b"\t") + 1
        yield line, _normalise_line(line, width or 2) if b"," in line else line


@contextmanager
def decimal_compatible_path(path):
    """Provide a parser input while retaining the original source for provenance."""
    source = Path(path)
    if source.suffix.lower() not in (".txt", ".text") or not source.is_file():
        yield path
        return

    with source.open("rb") as original:
        if not any(raw != converted for raw, converted in _normalised_lines(original)):
            yield path
            return
        original.seek(0)
        with TemporaryDirectory(prefix="resp-metrics-txt-") as directory:
            normalised = Path(directory) / source.name
            with normalised.open("wb") as target:
                target.writelines(
                    converted for _, converted in _normalised_lines(original)
                )
            yield normalised


_VOLTAGE = {"v", "mv", "uv", "µv", "kv"}
_RANGE = re.compile(r"^\s*[-+]?\d+(?:[.,]\d+)?\s*(?P<unit>\S.*?)?\s*$")


def header_units(header):
    """Return the unit and its header field for each channel of a block.

    ``UnitName`` is used when declared. When it is empty or ``*``, the unit of
    the ``Range`` field is used if it is a physical unit. A range in volts
    describes the input amplifier, not the exported values, so it is ignored.
    """
    titles = header.get("ChannelTitle", [])
    names = header.get("UnitName", [])
    ranges = header.get("Range", [])
    units, sources = [], []
    for index in range(len(titles)):
        name = names[index].strip() if index < len(names) else ""
        if name not in ("", "*"):
            units.append(name)
            sources.append("UnitName")
            continue
        match = _RANGE.match(ranges[index]) if index < len(ranges) else None
        unit = (match["unit"] or "").strip() if match else ""
        if unit and unit.lower() not in _VOLTAGE:
            units.append(unit)
            sources.append("Range")
        else:
            units.append(name)
            sources.append("")
    return units, sources


def block_labels(lc, markers):
    """First comment of each block that is not a cycle marker, e.g. ``e_40_1``."""
    skip = {str(m).strip().casefold() for m in markers}
    labels = {}
    for block, text in zip(lc.comments["block"], lc.comments["Comment"], strict=True):
        text = str(text).strip()
        if text and text.casefold() not in skip:
            labels.setdefault(int(block), text)
    return labels
