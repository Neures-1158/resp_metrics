import struct

import numpy as np
import pytest

from resp_metrics import _labchart_formulas as lf
from resp_metrics.utils import lowpass_zero_phase


def _tagged(text):
    units = (text + "\x00").encode("utf-16le")
    n = len(units) // 2
    return b"\x01\x00\x00\x80" + struct.pack("<ii", n, -n) + units


def _formula(owner, text, tag=0x80000000, kind=1, field=4):
    return struct.pack("<IIIHHI", owner, 0, tag, kind, 0, field) + _tagged(text)


def test_registrar_keeps_formula_records_by_owner_in_stream_order():
    data = (
        b"\x00" * 24
        + _formula(1, "Ch2*2")
        + _formula(9, "Ch1")  # owner beyond the channel count
        + _formula(2, "Ch3-Ch2", kind=2)  # another record type
        + _formula(1, " Ch2*3 ")
        + _tagged("free text without a record")
    )
    assert lf.registrar_formulas(data, 4) == {1: ("Ch2*2", "Ch2*3")}


def test_evaluate_arithmetic_references_and_lowpass():
    a, b = np.arange(5.0), np.ones(5)
    channels = {0: a, 1: b}
    np.testing.assert_array_equal(
        lf.evaluate("2*Ch1 - Ch2/4 + -1", channels.__getitem__, 100), 2 * a - 0.25 - 1
    )
    x = np.sin(np.arange(400) / 3.0)
    np.testing.assert_allclose(
        lf.evaluate("Lowpass(Ch1,5)*3", {0: x}.__getitem__, 100),
        3 * lowpass_zero_phase(x, 100, 5, order=2),
    )
    for bad in ("Ch1**2", "abs(Ch1)", "Lowpass(Ch1,Ch1)"):
        with pytest.raises(ValueError):
            lf.evaluate(bad, {0: x}.__getitem__, 100)


def test_channel_spec():
    assert lf.channel_spec("Pes", "cmH2O") == ("cmH2O", "auto")
    assert lf.channel_spec("Pmo", {"unit": "cmH2O", "source": "formula"}) == (
        "cmH2O",
        "formula",
    )
    with pytest.raises(ValueError, match="labchart_formulas"):
        lf.channel_spec("Pmo", {"unit": "cmH2O", "source": "export"})


class _Units:
    def __init__(self, enabled, units, lsb=0.5, slope=2.0, offset=0.0):
        self.enabled, self.units, self.lsb = enabled, units, lsb
        self.slope, self.offset = slope, offset


class _Record:
    """Stored counts with an LSB, and a conversion applied when it is on."""

    tick_rate_hz, ticks = 100.0, 4

    def __init__(self, counts, units):
        self.counts, self._units = counts, units

    def samples_per_tick(self, slot):
        return 1.0 if slot in self.counts else 0.0

    def units(self, slot):
        return self._units.get(slot)

    def read_ticks(self, slot, units=True):
        raw = np.asarray(self.counts[slot], float)
        u = self._units.get(slot)
        if not units:
            return raw
        value = raw * (u.lsb if u else 1.0)
        return value * u.slope + u.offset if u and u.enabled else value


TITLES = ["Flow", "Pes", "Pga", "Pdi"]


def test_displayed_channels_choose_stored_conversion_or_formula():
    record = _Record(
        {0: [1, 2, 3, 4], 1: [2, 4, 6, 8], 2: [10, 10, 10, 10]},
        {1: _Units(False, ""), 2: _Units(True, "cmH2O")},
    )
    formulas = {1: ("Ch2*1", "Ch2*100+1"), 3: ("Ch3-Ch2",)}
    values, sources = lf.displayed_channels(
        record,
        TITLES,
        ["Pes", "Pga", "Pdi"],
        formulas,
        {"Pes": "cmH2O", "Pga": "cmH2O", "Pdi": "cmH2O"},
    )
    pes = np.array([2, 4, 6, 8]) * 0.5 * 100 + 1  # own slot in volts, last formula
    pga = np.full(4, 10 * 0.5 * 2.0)  # conversion on, in the declared unit
    np.testing.assert_allclose(values["Pes"], pes)
    np.testing.assert_allclose(values["Pga"], pga)
    np.testing.assert_allclose(values["Pdi"], pga - pes)  # not stored, displayed inputs
    assert sources == {
        "Pes": "formula Ch2*100+1",
        "Pga": "stored",
        "Pdi": "formula Ch3-Ch2",
    }
    # A converted channel that also holds a formula, such as a zero offset.
    both = {**formulas, 2: ("Ch3 - 0.9",)}
    with pytest.raises(ValueError, match=r"both converted .* Pga \('Ch3 - 0.9'\)"):
        lf.displayed_channels(record, TITLES, ["Pga"], both, {"Pga": "cmH2O"})
    forced, sources = lf.displayed_channels(
        record,
        TITLES,
        ["Pga"],
        both,
        {"Pga": {"unit": "cmH2O", "source": "formula"}},
    )
    # Own slot: the input in volts, before the conversion.
    np.testing.assert_allclose(forced["Pga"], np.full(4, 10 * 0.5) - 0.9)
    assert sources == {"Pga": "formula Ch3 - 0.9"}
    kept, sources = lf.displayed_channels(
        record, TITLES, ["Pga"], both, {"Pga": {"unit": "cmH2O", "source": "stored"}}
    )
    np.testing.assert_allclose(kept["Pga"], pga)
    assert sources == {"Pga": "stored"}
    with pytest.raises(ValueError, match="not converted to cmH2O"):
        lf.displayed_channels(
            record,
            TITLES,
            ["Pes"],
            formulas,
            {"Pes": {"unit": "cmH2O", "source": "stored"}},
        )


def test_displayed_channels_report_missing_or_circular_formulas():
    record = _Record({1: [1, 1, 1, 1]}, {1: _Units(False, "")})
    with pytest.raises(ValueError, match="neither converted"):
        lf.displayed_channels(record, TITLES, ["Pes"], {}, {"Pes": "cmH2O"})
    with pytest.raises(ValueError, match="Circular"):
        lf.displayed_channels(
            record,
            TITLES,
            ["Pga"],
            {2: ("Ch4",), 3: ("Ch3",)},
            {"Pga": "cmH2O", "Pdi": "cmH2O"},
        )


def _recording(tmp_path):
    synth = pytest.importorskip("adichtion.synth")
    ticks = 3000
    phase = np.arange(ticks) / 300
    flow = (np.sin(phase) * 1000).astype(np.int32)
    pes = (np.cos(phase) * 800).astype(np.int32)
    pga = np.full(ticks, 400, dtype=np.int32)
    channels = [
        synth.SynthChannel("Flow", units=("L/s", 0.002, 0)),
        synth.SynthChannel("Pes"),
        synth.SynthChannel("Pga"),
    ]
    comments = [(t, -1, label) for t in range(100, 2900, 300) for label in ("INSPI",)]
    comments += [(t + 150, -1, "EXPI") for t, *_ in comments]
    records = [
        synth.SynthRecord(ticks, data={0: -flow, 1: pes, 2: pga}, comments=comments)
    ]
    source = tmp_path / "recording.adicht"
    synth.write_synthetic(source, channels, records, tick_rate=1000)
    lsb = 10.0 * 1.024 / 32768
    return source, pes * lsb, pga * lsb


def test_read_adicht_recomputes_named_channels(tmp_path, monkeypatch):
    from resp_metrics._adicht import read_adicht

    source, pes_volts, pga_volts = _recording(tmp_path)
    monkeypatch.setattr(
        lf, "read_formulas", lambda path, n: {1: ("Ch2*1000-3",), 2: ("Ch3*1000",)}
    )
    lc, _ = read_adicht(source, ["Flow", "Pes", "Pga"], {"Pes": "cmH2O"})
    frame = lc.get_block_df(1)
    np.testing.assert_allclose(frame["Pes"], pes_volts * 1000 - 3)
    np.testing.assert_allclose(frame["Pga"], pga_volts)  # not named: stored volts
    header = lc.metadata["blocks"][0]
    assert header["UnitName"][header["ChannelTitle"].index("Pes")] == "cmH2O"
    assert header["Computed"] == {"Pes": "formula Ch2*1000-3"}
    assert lc.metadata["labchart_formulas"] == {"Pes": "cmH2O"}
    with pytest.raises(ValueError, match="unread channels"):
        read_adicht(source, ["Flow"], {"Pes": "cmH2O"})


def test_analysis_of_a_native_recording_records_computed_channels(
    tmp_path, monkeypatch
):
    from resp_metrics import compute_from_labchart
    from resp_metrics.api import _LOADED

    source, pes_volts, _ = _recording(tmp_path)
    monkeypatch.setattr(
        lf, "read_formulas", lambda path, n: {1: ("Ch2*1000",), 2: ("Ch3*1000",)}
    )
    _LOADED.clear()
    formulas = {"Pes": "cmH2O", "Pga": "cmH2O"}
    result = compute_from_labchart(
        source,
        flow_col="Flow",
        pes_col="Pes",
        pga_col="Pga",
        labchart_formulas=formulas,
    )
    analysis = result["analysis"]
    assert analysis["parameters"]["labchart_formulas"] == formulas
    assert analysis["computed_channels"] == {
        1: {"Pes": "formula Ch2*1000", "Pga": "formula Ch3*1000"}
    }
    assert len(result["effort"]) > 0
    assert result["effort"]["dPes"].abs().max() > 1  # cmH2O, not volts
    with pytest.raises(ValueError, match="native .adicht"):
        compute_from_labchart(
            tmp_path / "recording.txt", flow_col="Flow", labchart_formulas=formulas
        )


def test_comment_at_the_end_of_a_block_stays_on_its_last_row(tmp_path, monkeypatch):
    synth = pytest.importorskip("adichtion.synth")
    import dataclasses

    from adichtion.file import Record

    from resp_metrics._adicht import read_adicht

    ticks = 500
    channels = [synth.SynthChannel("Pes")]
    records = [
        synth.SynthRecord(
            ticks,
            data={0: np.arange(ticks, dtype=np.int32)},
            comments=[(ticks - 2, -1, "last"), (ticks - 1, -1, "b_mip_1")],
        )
    ]
    source = tmp_path / "end.adicht"
    synth.write_synthetic(source, channels, records, tick_rate=1000)
    # The synthetic writer keeps comments inside the block. LabChart can store
    # one at tick == ticks, as in recordings whose block names come last.
    stored = Record.comments.fget

    def comments(record):
        return [
            dataclasses.replace(c, tick=record.ticks) if c.text == "b_mip_1" else c
            for c in stored(record)
        ]

    monkeypatch.setattr(Record, "comments", property(comments))
    lc, _ = read_adicht(source)
    assert lc.comments["Comment"].tolist() == ["last", "b_mip_1"]
    assert lc.comments["time_block"].tolist() == [0.498, 0.499]


def test_tagged_strings_skip_malformed_records():
    bad_length = b"\x01\x00\x00\x80" + struct.pack("<ii", 3, 3) + b"\x00" * 8
    truncated = b"\x01\x00\x00\x80" + struct.pack("<ii", 50, -50) + b"a\x00"
    odd = b"\x01\x00\x00\x80" + struct.pack("<ii", 1, -1) + b"\x00\xd8"
    unterminated = (
        b"\x01\x00\x00\x80" + struct.pack("<ii", 1, -1) + "A".encode("utf-16le")
    )
    data = bad_length + odd + unterminated + _tagged("Ch1") + truncated + b"\x01\x00"
    assert [text for _, text in lf._tagged_strings(data)] == ["Ch1"]


def test_native_reads_reuse_the_remembered_recording(tmp_path, monkeypatch):
    import pandas as pd
    from labchart_parser import LabChartFile

    from resp_metrics import _adicht, api

    source = tmp_path / "recording.adicht"
    source.write_bytes(b"native")
    frame = pd.DataFrame(
        dict(Time=[0.0], time_block=[0.0], time_abs=[0.0], block=[1], Pes=[1.0])
    )
    frame["Comment"] = None
    calls = []

    def read(path, channels, formulas):
        calls.append(formulas)
        lc = LabChartFile(frame, {"blocks": [{}]})
        if formulas:
            lc.metadata["labchart_formulas"] = dict(formulas)
        return lc, "adichtion test"

    monkeypatch.setattr(_adicht, "in_process", lambda executable=None: True)
    monkeypatch.setattr(_adicht, "read_adicht", read)
    first = api._load_native(source, ["Pes"])
    assert api._load_native(source, ["Pes"]) is first
    api._load_native(source, ["Pes"], {"Pes": "cmH2O"})
    assert api._load_native(source, ["Pes"], {"Pes": "cmH2O"}) is not first
    assert calls == [None, {"Pes": "cmH2O"}]
    monkeypatch.setattr(_adicht, "in_process", lambda executable=None: False)
    with pytest.raises(ValueError, match="needs the adichtion library"):
        api._load_native(source, ["Pes", "Pga"])


def test_formulas_need_a_native_recording_read_in_memory(tmp_path, monkeypatch):
    from pathlib import Path

    from resp_metrics import _adicht
    from resp_metrics.maneuvers import load_recording
    from resp_metrics.review_data import ReviewData

    text = (
        Path(__file__).resolve().parents[1]
        / "examples/data/labchart_file_vs.example.txt"
    )
    formulas = {"Pes": "cmH2O"}
    with pytest.raises(ValueError, match="native .adicht"):
        load_recording(text, ["Pes"], labchart_formulas=formulas)
    native = tmp_path / "recording.adicht"
    native.write_bytes(b"native")
    monkeypatch.setattr(_adicht, "in_process", lambda executable=None: False)
    with pytest.raises(ValueError, match="adichtion library"):
        load_recording(native, ["Pes"], labchart_formulas=formulas)
    monkeypatch.setattr(
        "resp_metrics.review_data.in_process", lambda executable=None: False
    )
    with pytest.raises(ValueError, match="adichtion library"):
        ReviewData(native, flow_col="Flow", labchart_formulas=formulas)


def test_read_formulas_from_the_settings_stream(monkeypatch):
    import sys
    import types

    data = {"Settings/SettingsRegistrar": b"\x00" * 24 + _formula(1, "Ch2*2")}

    class Container:
        def __init__(self, path):
            self.streams_ = data if path == "with.adicht" else {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def streams(self):
            return {name: name for name in self.streams_}

        def read_stream(self, entry):
            return self.streams_[entry]

    module = types.ModuleType("adichtion.container")
    module.AdichtContainer = Container
    monkeypatch.setitem(sys.modules, "adichtion", types.ModuleType("adichtion"))
    monkeypatch.setitem(sys.modules, "adichtion.container", module)
    assert lf.read_formulas("with.adicht", 4) == {1: ("Ch2*2",)}
    assert lf.read_formulas("without.adicht", 4) == {}
    # A tag too close to the start of the stream has no record header.
    assert lf.registrar_formulas(_tagged("Ch1"), 4) == {}


def test_a_formula_needs_its_stored_input():
    record = _Record({}, {})
    with pytest.raises(ValueError, match="no stored samples"):
        lf.displayed_channels(
            record, TITLES, ["Pes"], {1: ("Ch2*2",)}, {"Pes": "cmH2O"}
        )
