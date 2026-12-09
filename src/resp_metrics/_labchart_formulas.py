"""Recompute LabChart channel calculations stored in an ``.adicht`` file.

LabChart for Windows keeps the arithmetic expression of a calculated channel in
the ``Settings/SettingsRegistrar`` stream. A recording may store a pressure in
volts and display it in cmH2O through such an expression, or not store a
derived channel such as Pdi at all. These values are recomputed here, on
request, for the channels the user names.
"""

import ast
import operator
import struct
from collections import defaultdict

import numpy as np

from .utils import lowpass_zero_phase

REGISTRAR = "Settings/SettingsRegistrar"
_TAG = b"\x01\x00\x00\x80"
_ARITHMETIC = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def _tagged_strings(data):
    """``(offset, text)`` of every tagged UTF-16 string in ``data``."""
    i = data.find(_TAG)
    while i != -1:
        text, end = None, i + 1
        if i + 12 <= len(data):
            n, neg = struct.unpack_from("<ii", data, i + 4)
            stop = i + 12 + 2 * n
            if 0 < n <= 1 << 20 and neg == -n and stop <= len(data):
                try:
                    raw = data[i + 12 : stop].decode("utf-16le")
                except UnicodeDecodeError:
                    raw = ""
                if raw.endswith("\x00"):
                    text, end = raw[:-1], stop
        if text is not None:
            yield i, text
        i = data.find(_TAG, end)


def registrar_formulas(data, n_channels):
    """Formula strings in stream order, keyed by the zero-based channel slot.

    A formula record stores its owner slot 20 bytes before the string. ``ChN``
    inside the expression is an input reference and may name another slot.
    The last string of a slot is the formula in use.
    """
    formulas = defaultdict(list)
    for offset, text in _tagged_strings(data):
        if offset < 20:
            continue
        owner, _, tag, kind, _, field = struct.unpack_from("<IIIHHI", data, offset - 20)
        if owner < n_channels and tag >> 31 and kind == 1 and field == 4:
            formulas[owner].append(text.strip())
    return {slot: tuple(texts) for slot, texts in formulas.items()}


def evaluate(expression, channel, rate_hz):
    """Evaluate a LabChart expression with ``channel(slot)`` giving input arrays.

    Supported: numbers, ``ChN``, unary and binary ``+ - * /`` and
    ``Lowpass(x, cutoff_hz)``. ``Lowpass`` is approximated by a zero-phase
    second-order Butterworth gain, so values differ from LabChart's causal
    filter mostly near the record edges.
    """
    tree = ast.parse(expression.strip(), mode="eval")

    def node_value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if (
            isinstance(node, ast.Name)
            and node.id[:2].casefold() == "ch"
            and node.id[2:].isdigit()
        ):
            return channel(int(node.id[2:]) - 1)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = node_value(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in _ARITHMETIC:
            return _ARITHMETIC[type(node.op)](
                node_value(node.left), node_value(node.right)
            )
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id.casefold() == "lowpass"
            and len(node.args) == 2
            and not node.keywords
        ):
            signal, cutoff = node_value(node.args[0]), node_value(node.args[1])
            if not np.isscalar(cutoff):
                raise ValueError("Lowpass cutoff must be a number")
            return lowpass_zero_phase(signal, rate_hz, cutoff, order=2)
        raise ValueError(f"Unsupported LabChart expression element in {expression!r}")

    return node_value(tree.body)


def read_formulas(path, n_channels):
    """Formulas of the recording at ``path`` (empty when it stores none)."""
    from adichtion.container import AdichtContainer

    with AdichtContainer(path) as container:
        entry = container.streams().get(REGISTRAR)
        if entry is None:
            return {}
        return registrar_formulas(container.read_stream(entry), n_channels)


SOURCES = ("auto", "stored", "formula")


def channel_spec(title, spec):
    """``(unit, source)`` from a unit string or ``{"unit": ..., "source": ...}``."""
    if isinstance(spec, str):
        return spec, "auto"
    if isinstance(spec, dict) and set(spec) <= {"unit", "source"} and "unit" in spec:
        source = spec.get("source", "auto")
        if source in SOURCES and isinstance(spec["unit"], str):
            return spec["unit"], source
    raise ValueError(
        f"labchart_formulas[{title!r}] must be a unit or "
        f'{{"unit": ..., "source": one of {SOURCES}}}, got {spec!r}'
    )


def displayed_channels(record, titles, wanted, formulas, units):
    """Values of the ``wanted`` titles of one record, one per tick.

    ``units`` maps each recomputed title to its specification (see
    ``channel_spec``). ``source="stored"`` keeps the stored values, which needs
    LabChart's units conversion to the declared unit. ``source="formula"``
    evaluates the last formula of the channel. ``source="auto"`` uses whichever
    of the two the recording holds, and fails when it holds both: LabChart then
    shows the formula in some recordings, while others keep a formula copied
    from another recording that LabChart does not apply, and the file does not
    tell them apart. ``ChN`` names the displayed value of channel N. When the
    formula refers to its own slot, ``ChN`` is the channel input in volts,
    before any units conversion: LabChart applies the formula to the input.
    Returns ``(values, sources)``.
    """
    specs = {title: channel_spec(title, spec) for title, spec in units.items()}
    slots = {title: titles.index(title) for title in wanted}
    values, sources, cache = {}, {}, {}

    def converted(slot, unit):
        conversion = record.units(slot) if record.samples_per_tick(slot) else None
        return (
            conversion is not None
            and conversion.enabled
            and conversion.units.replace(" ", "") == unit.replace(" ", "")
        )

    ambiguous = [
        f"{title} ({formulas[titles.index(title)][-1]!r})"
        for title, (unit, source) in specs.items()
        if source == "auto"
        and title in titles
        and formulas.get(titles.index(title))
        and converted(titles.index(title), unit)
    ]
    if ambiguous:
        raise ValueError(
            "These channels are both converted by LabChart and calculated by a "
            f"formula: {', '.join(ambiguous)}. The recording does not say which "
            "one LabChart shows. Compare one block with a LabChart export, then "
            'give each of them {"unit": ..., "source": "stored"} or '
            '{"unit": ..., "source": "formula"} in labchart_formulas.'
        )

    def stored(slot, volts=False):
        if record.samples_per_tick(slot) == 0:
            raise ValueError(f"{titles[slot]!r} has no stored samples in this block")
        values = record.read_ticks(slot)
        conversion = record.units(slot) if volts else None
        if conversion is not None and conversion.enabled:
            values = (values - conversion.offset) / conversion.slope
        return values

    def shown(slot, active=frozenset()):
        if slot in cache:
            return cache[slot]
        title = titles[slot]
        if title not in units:
            cache[slot] = record.read_ticks(slot)
            return cache[slot]
        if slot in active:
            raise ValueError(f"Circular LabChart expression for {title!r}")
        unit, source = specs[title]
        is_converted = converted(slot, unit)
        expression = formulas[slot][-1] if formulas.get(slot) else None
        if source == "stored" or (source == "auto" and is_converted):
            if not is_converted:
                raise ValueError(f"{title!r} is not converted to {unit} in LabChart")
            cache[slot], sources[title] = stored(slot), "stored"
            return cache[slot]
        if not expression:
            raise ValueError(
                f"{title!r} is neither converted to {unit} nor calculated "
                "in this recording"
            )
        result = evaluate(
            expression,
            lambda ref: (
                stored(ref, volts=True) if ref == slot else shown(ref, active | {slot})
            ),
            record.tick_rate_hz,
        )
        result = np.broadcast_to(np.asarray(result, float), (record.ticks,)).copy()
        cache[slot], sources[title] = result, f"formula {expression}"
        return result

    for title, slot in slots.items():
        values[title] = shown(slot)
    return values, sources
