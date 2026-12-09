"""High-level convenience API for non-developers.

This module exposes a single function, :func:`compute_from_labchart`,
that orchestrates the full pipeline with *explicit* channel names and
comment-based cycles only. No auto-detection is performed.

Workflow:
1) Load a LabChart .txt export via labchart_parser.LabChartFile
2) Build cycles from INSPI/EXPI comments
3) Always compute ventilatory metrics from flow/volume
4) Compute respiratory effort indices (inspiratory and expiratory swings,
   PTPs, WOB, TTIdi, TTIabd) when a `pes_col` is given
5) Optionally compute ventilator mechanics (PEEP, Pplat, etc.) if
   `mechanically_ventilated=True` *and* a pressure channel name is given
   *and* the mechanical_vent module is available. (experimental)
"""

from __future__ import annotations

import os
import re
import warnings
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from labchart_parser import LabChartFile

from ._diagnostics import check_channel_units, check_flow_sign, check_pressure_amplitude
from ._labchart import block_labels, decimal_compatible_path, header_units
from .autocycles import with_detected_cycles
from .cycles import _cycles_with_quality
from .utils import convert_flow_unit, lowpass_zero_phase, nearest_idx
from .ventilatory import ventilatory_from_cycles

if TYPE_CHECKING:
    import pandas as pd

__all__ = ["compute_from_labchart"]

try:
    # Optional mechanical ventilation metrics
    from .mechanical_vent import mechanical_from_cycles

    _HAS_VENTILATOR = True
    _VENTILATOR_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - absence is allowed
    mechanical_from_cycles = None  # type: ignore
    _HAS_VENTILATOR = False
    _VENTILATOR_IMPORT_ERROR = exc

try:
    # Optional respiratory effort metrics (Pes/Pga/Pdi)
    from .effort import effort_from_cycles

    _HAS_EFFORT = True
    _EFFORT_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - absence is allowed
    effort_from_cycles = None  # type: ignore
    _HAS_EFFORT = False
    _EFFORT_IMPORT_ERROR = exc

# Effort columns extracted for the standalone 'effort' view
_EFFORT_COLS = [
    "Pes_ee",
    "dPes",
    "dPga",
    "dPga_corr",
    "dPdi",
    "WOB",
    "PTPes",
    "PTPga",
    "PTPga_corr",
    "PTPdi",
    "PTPdi_PTPes",
    "TTIdi",
    "dPga_exp",
    "PTPga_exp",
    "TTIabd",
    "pes_artifact",
]


def _gas_exchange_per_cycle(frame, cycles, channel, start, reduce, *, percent=False):
    time = frame["time_block"].to_numpy()
    values = frame[channel].to_numpy(dtype=float)
    starts = np.searchsorted(time, cycles[start].to_numpy())
    stops = np.searchsorted(time, cycles["t_next_inspi"].to_numpy())
    results = []
    for lo, hi in zip(starts, stops, strict=True):
        samples = values[lo:hi]
        valid = np.isfinite(samples)
        if percent:
            valid &= (samples > 0) & (samples <= 100)
        else:
            valid &= samples >= 0
        results.append(reduce(samples[valid]) if valid.any() else np.nan)
    return dict(zip(cycles["n_cycle"], results, strict=True))


def _process_single_block(
    lc: LabChartFile,
    block: int,
    *,
    flow_col: str,
    flow_unit: str,
    volume_col: str | None,
    pressure_col: str | None,
    pes_col: str | None,
    pga_col: str | None,
    pdi_col: str | None,
    petco2_col: str | None,
    spo2_col: str | None,
    ratings: dict[str, str],
    pdi_max: float | None,
    pga_max: float | None,
    mechanically_ventilated: bool,
    inspiratory_flow_positive: bool,
    insp_label: str,
    expi_label: str,
    block_name: str,
    flow_lowpass_hz: float | None = None,
    comments=None,
) -> dict[str, object]:
    """Process a single block and return results.

    Parameters
    ----------
    lc : LabChartFile
        The loaded LabChart file.
    block : int
        Block index to analyze.
    flow_col : str
        Name of the flow column.
    flow_unit : str
        Unit of the flow signal.
    volume_col : str or None
        Name of the volume column.
    pressure_col : str or None
        Name of the airway pressure column.
    pes_col : str or None
        Name of the esophageal pressure column.
    pga_col : str or None
        Name of the gastric pressure column.
    pdi_col : str or None
        Name of the transdiaphragmatic pressure column.
    petco2_col, spo2_col : str or None
        Optional recorded gas exchange channels.
    ratings : dict
        Output column name to recorded rating channel, such as a VAS.
    pdi_max : float or None
        Maximal transdiaphragmatic pressure (cmH2O) used to normalise TTIdi.
    pga_max : float or None
        Maximal gastric pressure (cmH2O) used to normalise TTIabd.
    inspiratory_flow_positive : bool
        Whether the recorded flow is positive during inspiration.
    mechanically_ventilated : bool
        Whether to compute ventilator mechanics.
    insp_label, expi_label : str
        Comment labels for cycle detection.
    block_name : str
        Name written to the ``block_name`` column of every output.

    Returns
    -------
    dict
        {
          'cycles': DataFrame,
          'ventilatory': DataFrame,
          'ventilator': DataFrame or None,
          'effort': DataFrame or None
        }
    """
    # Get block data
    df_block = filtered_block(lc, block, flow_col, flow_lowpass_hz)

    # Cycles from comments (strictly)
    cycles, quality, quality_summary = _cycles_with_quality(
        lc.comments if comments is None else comments,
        block=block,
        insp_label=insp_label,
        expi_label=expi_label,
        block_name=block_name,
    )
    cycles = _with_block_columns(cycles, block, block_name)

    if mechanically_ventilated and pressure_col is None:
        warnings.warn(
            "mechanically_ventilated=True but pressure_col is None; "
            "falling back to ventilatory metrics only.",
            RuntimeWarning,
            stacklevel=2,
        )
    elif mechanically_ventilated and not _HAS_VENTILATOR:
        detail = (
            f" Import error: {_VENTILATOR_IMPORT_ERROR}"
            if _VENTILATOR_IMPORT_ERROR is not None
            else ""
        )
        warnings.warn(
            "mechanically_ventilated=True but mechanical ventilation metrics "
            f"are unavailable; falling back to ventilatory metrics only.{detail}",
            RuntimeWarning,
            stacklevel=2,
        )

    if mechanically_ventilated and _HAS_VENTILATOR and pressure_col is not None:
        # Mechanical ventilation path: compute combined ventilatory+mechanical table
        vent = mechanical_from_cycles(  # type: ignore[misc]
            df_block,
            cycles,
            flow_col=flow_col,
            pressure_col=pressure_col,
            volume_col=volume_col,
            flow_unit=flow_unit,
            inspiratory_flow_positive=inspiratory_flow_positive,
            block=block,
            block_name=block_name,
        )
        vent = _with_block_columns(vent, block, block_name)
        # Extract only mechanical columns for the 'ventilator' view
        mech_cols = [
            c
            for c in [
                "n_cycle",
                "t_inspi",
                "t_expi",
                "PEEP",
                "Ppeak",
                "Pplat",
                "dP",
                "Ppeak_minus_PEEP",
                "plateau_missing",
                "Cstat",
                "R",
                "MAP",
            ]
            if c in vent.columns
        ]
        ventmech = vent[mech_cols].copy() if mech_cols else None
        ventmech = _with_block_columns(ventmech, block, block_name)
    else:
        # Spontaneous path: standard ventilatory variables only
        vent = ventilatory_from_cycles(
            df_block,
            cycles,
            flow_col=flow_col,
            pressure_col=pressure_col,
            volume_col=volume_col,
            flow_unit=flow_unit,
            mechanically_ventilated=inspiratory_flow_positive,
            block=block,
            block_name=block_name,
        )
        vent = _with_block_columns(vent, block, block_name)
        ventmech = None

    # Effort measurements use the same raw-flow convention as ventilation.
    venteff = None
    if pes_col is not None and not _HAS_EFFORT:
        detail = (
            f" Import error: {_EFFORT_IMPORT_ERROR}"
            if _EFFORT_IMPORT_ERROR is not None
            else ""
        )
        warnings.warn(
            "pes_col was provided but respiratory effort metrics are "
            f"unavailable; skipping them.{detail}",
            RuntimeWarning,
            stacklevel=2,
        )
    elif pes_col is not None:
        eff = effort_from_cycles(  # type: ignore[misc]
            df_block,
            cycles,
            pes_col=pes_col,
            pga_col=pga_col,
            pdi_col=pdi_col,
            flow_col=flow_col,
            flow_unit=flow_unit,
            pdi_max=pdi_max,
            pga_max=pga_max,
            mechanically_ventilated=inspiratory_flow_positive,
        )
        if not eff.empty:
            # Drop the keys already carried by the ventilatory table to avoid
            # duplicated columns with _x/_y suffixes.
            dupes = [
                c
                for c in ("block_name", "block", "t_inspi", "t_expi")
                if c in eff.columns
            ]
            vent = vent.merge(eff.drop(columns=dupes), on="n_cycle", how="left")
            vent = _with_block_columns(vent, block, block_name)
            eff_cols = [
                c
                for c in ["n_cycle", "t_inspi", "t_expi"] + _EFFORT_COLS
                if c in vent.columns
            ]
            venteff = _with_block_columns(vent[eff_cols].copy(), block, block_name)

    if petco2_col is not None:
        vent["PetCO2"] = vent["n_cycle"].map(
            _gas_exchange_per_cycle(df_block, cycles, petco2_col, "t_expi", np.max)
        )
    if spo2_col is not None:
        vent["SpO2"] = vent["n_cycle"].map(
            _gas_exchange_per_cycle(
                df_block, cycles, spo2_col, "t_inspi", np.median, percent=True
            )
        )

    if ratings:
        time = df_block["time_block"].to_numpy()
        indices = [nearest_idx(time, onset) for onset in vent["t_inspi"]]
        for metric, channel in ratings.items():
            samples = df_block[channel].to_numpy(dtype=float)[indices]
            vent[metric] = np.where(np.isfinite(samples), samples, np.nan)

    for flag in ("pes_artifact", "plateau_missing"):
        if flag in vent:
            quality_summary[flag + "_count"] = int(vent[flag].fillna(False).sum())
    quality_summary["n_metrics"] = len(vent)

    return {
        "cycles": cycles,
        "qc": quality,
        "qc_summary": quality_summary,
        "ventilatory": vent,
        "ventilator": ventmech,
        "effort": venteff,
    }


_LOADED = {}


def load_labchart(path):
    """Parse a LabChart text export, reusing the last file if it is unchanged.

    Opening a review parses the same file for the analysis and for display.
    Large native conversions make the second parse costly. The returned
    object is shared and must not be modified.
    """
    path = Path(path)
    try:
        stat = path.stat()
        key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size, LabChartFile)
    except OSError:
        key = None
    if key is not None and _LOADED.get("key") == key:
        return _LOADED["file"]
    with decimal_compatible_path(path) as parser_path:
        lc = LabChartFile.from_file(parser_path)
    _LOADED.clear()
    if key is not None:
        _LOADED.update(key=key, file=lc)
    return lc


def _load_native(path, channels, labchart_formulas=None):
    """Read an ``.adicht`` recording in memory, reusing the remembered one.

    A remembered recording is reused only when it was read with the same
    ``labchart_formulas``.
    """
    from ._adicht import in_process, read_adicht

    lc = _LOADED.get("file")
    stat = Path(path).stat()
    key = (str(Path(path).resolve()), stat.st_mtime_ns, stat.st_size, LabChartFile)
    wanted = dict(labchart_formulas or {})
    if (
        lc is not None
        and _LOADED.get("key") == key
        and lc.metadata.get("labchart_formulas", {}) == wanted
        and set(channels) <= set(lc.channels)
    ):
        return lc
    if not in_process():
        raise ValueError(
            "Reading .adicht files needs the adichtion library. "
            'Install the desktop extra: uv pip install "resp_metrics[desktop]".'
        )
    lc = read_adicht(path, channels, labchart_formulas)[0]
    remember_labchart(path, lc)
    return lc


def remember_labchart(path, lc):
    """Make ``load_labchart(path)`` return ``lc`` while the file is unchanged."""
    stat = Path(path).stat()
    _LOADED.clear()
    _LOADED.update(
        key=(str(Path(path).resolve()), stat.st_mtime_ns, stat.st_size, LabChartFile),
        file=lc,
    )


def filtered_block(lc, block, flow_col, flow_lowpass_hz=None):
    """Block data with the flow low-pass filtered when ``flow_lowpass_hz`` is set."""
    frame = lc.get_block_df(block)
    if not flow_lowpass_hz:
        return frame
    time = frame["time_block"].to_numpy(float)
    fs = 1.0 / float(np.median(np.diff(time)))
    frame = frame.copy()
    frame[flow_col] = lowpass_zero_phase(
        frame[flow_col].to_numpy(float), fs, float(flow_lowpass_hz)
    )
    return frame


def _resolve_ratings(rating_cols, vas_s_col, vas_a_col):
    """Merge rating channels and validate their output names."""
    from .columns import is_reserved

    ratings = {}
    for name, channel in (("VAS_S", vas_s_col), ("VAS_A", vas_a_col)):
        if channel is not None:
            warnings.warn(
                "vas_s_col and vas_a_col are deprecated; use "
                f'rating_cols={{"{name}": {channel!r}}}',
                DeprecationWarning,
                stacklevel=3,
            )
            ratings[name] = channel
    if rating_cols is not None and not isinstance(rating_cols, dict):
        raise ValueError("rating_cols must map output names to channel names")
    for name, channel in (rating_cols or {}).items():
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*", name
        ):
            raise ValueError(
                f"Rating name {name!r} must start with a letter and contain only "
                "letters, digits and underscores"
            )
        if not isinstance(channel, str) or not channel:
            raise ValueError(f"Rating {name!r} needs a channel name")
        if name in ratings or is_reserved(name):
            raise ValueError(f"Rating name {name!r} is already an output column")
        ratings[name] = channel
    return ratings


def _with_block_columns(
    df: pd.DataFrame | None, block: int, block_name: str
) -> pd.DataFrame | None:
    """Ensure 'block_name' and 'block' columns are present and first."""
    if df is None:
        return None
    if "block" not in df.columns:
        df = df.copy()
        df.insert(0, "block", block)
    if "block_name" not in df.columns:
        df = df.copy()
        df.insert(0, "block_name", block_name)
    cols = ["block_name", "block"] + [
        c for c in df.columns if c not in ("block_name", "block")
    ]
    return df[cols]


def compute_from_labchart(
    path: str | os.PathLike[str],
    *,
    block: int | list[int] | None = 1,
    flow_col: str,
    flow_unit: str | None = None,
    flow_lowpass_hz: float | None = None,
    volume_col: str | None = None,
    pressure_col: str | None = None,
    pes_col: str | None = None,
    pga_col: str | None = None,
    pdi_col: str | None = None,
    petco2_col: str | None = None,
    spo2_col: str | None = None,
    rating_cols: dict[str, str] | None = None,
    vas_s_col: str | None = None,
    vas_a_col: str | None = None,
    pdi_max: float | None = None,
    pga_max: float | None = None,
    mechanically_ventilated: bool = False,
    inspiratory_flow_positive: bool | None = None,
    insp_label: str = "INSPI",
    expi_label: str = "EXPI",
    output_dir: str | Path | None = None,
    output_prefix: str | None = None,
    block_names: dict[int, str] | None = None,
    cycle_source: str = "comments",
    labchart_formulas: dict[str, object] | None = None,
) -> dict[str, object]:
    """One-call pipeline with explicit channels and comment-based cycles.

    Parameters
    ----------
    path : str or os.PathLike[str]
        Path to LabChart .txt export.
    block : int, list of int, or None, default 1
        Block index(es) to analyze.
        - int: analyze a single block, return DataFrames directly
        - list of int: analyze specified blocks, return dict keyed by block number
        - None: analyze ALL blocks in the file, return dict keyed by block number
    flow_col : str (required)
        Name of the flow column.
    flow_unit : str or None, default None
        Unit of the flow signal: 'L/min', 'L/s', 'mL/min' or 'mL/s'
        (spelling and case variants handled by ``convert_flow_unit``).
        When omitted, read from each block header or raise if unavailable.
    flow_lowpass_hz : float or None, default None
        Cut-off of a zero-phase low-pass applied to the flow before every
        flow-derived measurement (gain of a 4th-order Butterworth run forward
        and backward). None leaves the flow unfiltered. Pressures are never
        filtered. Recorded in the analysis parameters.
    volume_col : str or None, default None
        Name of the volume column (L). If None, VT will be integrated from flow.
    pressure_col : str or None, default None
        Name of the airway pressure column (cmH2O). Required for PTP, dPmo and
        Pmo_mean, and for ventilator mechanics if mechanically_ventilated=True.
    pes_col : str or None, default None
        Name of the oesophageal pressure column (cmH2O). Enables the
        respiratory effort metrics (Pes_ee, dPes, PTPes, WOB, ...). If not
        provided, none of them are computed, including the gastric ones.
    pga_col : str or None, default None
        Name of the gastric pressure column (cmH2O). Enables the gastric
        metrics (dPga, PTPga, their ``_corr`` and ``_exp`` variants, TTIabd)
        and, with pes_col, the derivation of Pdi as ``Pga - Pes``.
    pdi_col : str or None, default None
        Name of a recorded transdiaphragmatic pressure column (cmH2O). When
        omitted, Pdi is derived from ``pga_col - pes_col`` if both are given.
    petco2_col : str or None, default None
        Recorded PetCO2 channel in mmHg. Take the maximum finite nonnegative
        sample in the expiration window.
    spo2_col : str or None, default None
        Recorded SpO2 channel in percent. Take the median of samples in
        (0, 100] over each complete cycle.
    rating_cols : dict or None, default None
        Recorded rating channels, such as visual analogue scales entered with
        a slider, as ``{output_name: channel}``. Each output column holds the
        sample nearest INSPI in the original scale and sign. Names must be
        identifiers that do not collide with another output column.
    vas_s_col, vas_a_col : str or None, default None
        Deprecated. Equivalent to ``rating_cols={"VAS_S": ..., "VAS_A": ...}``.
    pdi_max : float or None, default None
        Maximal transdiaphragmatic pressure (cmH2O) measured during a maximal
        manoeuvre. Required to normalise TTIdi; otherwise TTIdi is NaN.
    pga_max : float or None, default None
        Maximal gastric pressure (cmH2O) from a maximal expiratory manoeuvre.
        Required to normalise TTIabd; otherwise TTIabd is NaN.
    inspiratory_flow_positive : bool or None, default None
        Override the recorded inspiratory flow sign. By default, inspiration
        is positive in mechanical mode and negative in spontaneous mode.
    mechanically_ventilated : bool, default False
        If True and pressure_col is provided (and ventilator module available),
        compute ventilator mechanics (PEEP, Pplat, dP, Cstat, R, MAP). Otherwise skip.
    insp_label, expi_label : str
        Comment labels used to build cycles (default "INSPI"/"EXPI").
    output_dir : str or Path or None, default None
        If provided, save an isolated execution folder beneath this directory.
    output_prefix : str or None, default None
        Prefix for output filenames. Defaults to the input file stem.
    block_names : dict or None, default None
        Optional mapping from block number to block name. By default a block
        is named by its first comment that is not a cycle marker (for example
        ``vs`` or ``e_40_1``), or "Block {block}" when it has none.
    cycle_source : {"comments", "flow", "pes"}, default "comments"
        Where the INSPI and EXPI markers come from. "flow" places them at
        flow zero crossings (suited to unloaded breathing); "pes" at the
        start of the fall and of the rise of the oesophageal pressure, i.e.
        the start of the inspiratory effort (suited to loaded breathing).
        Detected markers replace the cycle comments of the analysed blocks
        and should be checked in the review window.
    labchart_formulas : dict or None, default None
        Native ``.adicht`` recordings only. Channels whose displayed values
        come from a LabChart channel calculation, mapped to their unit, for
        example ``{"Pes": "cmH2O", "Pdi": "cmH2O"}``. A channel uses
        LabChart's units conversion to that unit or the expression in the
        recording settings (arithmetic and ``Lowpass``), whichever the
        recording holds. When it holds both, the analysis stops until
        ``{"unit": "cmH2O", "source": "stored"}`` or ``"formula"`` is given. ``Lowpass`` is approximated by a zero-phase
        filter, so values can differ from LabChart within about one second of
        the block edges. The source of each channel is recorded per block in
        ``analysis["computed_channels"]``.

    Returns
    -------
    dict
        For single block (int):
        {
          'meta': metadata dict,
          'cycles': DataFrame (columns: n_cycle, t_inspi, t_expi,
                    t_next_inspi),
          'ventilatory': DataFrame (per-cycle ventilatory variables),
          'ventilator': DataFrame or None (per-cycle ventilator mechanics),
          'effort': DataFrame or None (per-cycle respiratory effort indices)
        }

        For multiple blocks (list or None):
        {
          'meta': metadata dict,
          'cycles': {block_num: DataFrame, ...},
          'ventilatory': {block_num: DataFrame, ...},
          'ventilator': {block_num: DataFrame or None, ...},
          'effort': {block_num: DataFrame or None, ...}
        }
        All output DataFrames include leading ``block_name`` and ``block`` columns.
        Additional keys are ``qc`` (timestamped annotation events),
        ``qc_summary`` (per-block counts), ``analysis`` (effective settings
        and channel unit and flow sign diagnostics),
        and ``run_dir`` (published export directory, or None).
        QC tables follow the same single/multi-block structure as metric tables.
    """
    if Path(path).suffix.lower() == ".adicht":
        lc = _load_native(
            path,
            [
                c
                for c in (
                    flow_col,
                    volume_col,
                    pressure_col,
                    pes_col,
                    pga_col,
                    pdi_col,
                    petco2_col,
                    spo2_col,
                    *_resolve_ratings(rating_cols, vas_s_col, vas_a_col).values(),
                )
                if c is not None
            ],
            labchart_formulas,
        )
    elif labchart_formulas:
        raise ValueError("labchart_formulas needs a native .adicht recording")
    else:
        lc = load_labchart(path)
    labels = block_labels(lc, (insp_label, expi_label))

    if output_dir is not None and output_prefix is None:
        output_prefix = Path(path).stem

    selected = (
        sorted(lc.blocks)
        if block is None
        else block if isinstance(block, list) else [block]
    )
    if (
        not selected
        or len(set(selected)) != len(selected)
        or any(n not in lc.blocks for n in selected)
    ):
        raise ValueError(f"Select distinct available blocks: {lc.blocks}")
    ratings = _resolve_ratings(rating_cols, vas_s_col, vas_a_col)
    resolved = {}
    unit_details = {}
    unit_checks, amplitude_checks = [], []
    channel_options = dict(
        volume_col=volume_col,
        pressure_col=pressure_col,
        pes_col=pes_col,
        pga_col=pga_col,
        pdi_col=pdi_col,
        petco2_col=petco2_col,
        spo2_col=spo2_col,
    )
    for number in selected:
        frame = lc.get_block_df(number)
        for channel in (
            flow_col,
            volume_col,
            pressure_col,
            pes_col,
            pga_col,
            pdi_col,
            petco2_col,
            spo2_col,
            *ratings.values(),
        ):
            if channel is not None and channel not in frame.columns:
                raise ValueError(
                    f"Block {number}: missing channel {channel!r}. Available: {list(frame.columns)}"
                )
        header = (
            lc.metadata.get("blocks", [])[number - 1]
            if lc.metadata.get("blocks")
            else {}
        )
        titles = header.get("ChannelTitle", [])
        units, unit_sources = header_units(header)
        frame = lc.get_block_df(number)
        amplitude_checks += check_pressure_amplitude(number, frame, channel_options)
        unit_checks += check_channel_units(
            number, channel_options, titles, units, unit_sources
        )
        declared = (
            units[titles.index(flow_col)]
            if flow_col in titles and len(titles) == len(units)
            else None
        )
        try:
            convert_flow_unit(np.array([1.0]), declared or "")
        except ValueError:
            declared = None
        unit = declared if flow_unit is None else flow_unit
        if unit is None:
            raise ValueError(f"Block {number}: supply flow_unit explicitly")
        convert_flow_unit(np.array([1.0]), unit)
        if (
            flow_unit
            and declared
            and not np.allclose(
                convert_flow_unit(np.array([1.0]), flow_unit),
                convert_flow_unit(np.array([1.0]), declared),
            )
        ):
            warnings.warn(
                f"Block {number}: explicit flow unit {flow_unit} overrides {declared}",
                RuntimeWarning,
                stacklevel=2,
            )
        resolved[number] = unit
        unit_details[number] = dict(
            declared=declared,
            used=unit,
            source="header" if flow_unit is None else "explicit",
        )

    inspiratory_positive = (
        mechanically_ventilated
        if inspiratory_flow_positive is None
        else inspiratory_flow_positive
    )
    comments = with_detected_cycles(
        lc,
        lc.comments,
        selected,
        cycle_source,
        flow_col=flow_col,
        pes_col=pes_col,
        inspiratory_flow_positive=inspiratory_positive,
        insp_label=insp_label,
        expi_label=expi_label,
        flow_lowpass_hz=flow_lowpass_hz,
    )
    results = {}
    for number in selected:
        results[number] = _process_single_block(
            lc,
            number,
            flow_col=flow_col,
            flow_unit=resolved[number],
            volume_col=volume_col,
            pressure_col=pressure_col,
            pes_col=pes_col,
            pga_col=pga_col,
            pdi_col=pdi_col,
            petco2_col=petco2_col,
            spo2_col=spo2_col,
            ratings=ratings,
            pdi_max=pdi_max,
            pga_max=pga_max,
            mechanically_ventilated=mechanically_ventilated,
            inspiratory_flow_positive=(
                mechanically_ventilated
                if inspiratory_flow_positive is None
                else inspiratory_flow_positive
            ),
            insp_label=insp_label,
            expi_label=expi_label,
            block_name=(block_names or {}).get(
                number, labels.get(number, f"Block {number}")
            ),
            flow_lowpass_hz=flow_lowpass_hz,
            comments=comments,
        )
    sign_checks = []
    for number in selected:
        check = check_flow_sign(
            number,
            lc.get_block_df(number),
            results[number]["cycles"],
            flow_col,
            inspiratory_positive,
        )
        sign_checks.append(check)
        if check["level"] == "suspect":
            warnings.warn(
                f"Block {number}: mean flow has the opposite sign in "
                f"{check['n_opposite']}/{check['n_checked']} inspirations; "
                "check inspiratory_flow_positive",
                RuntimeWarning,
                stacklevel=2,
            )
    for check in unit_checks:
        if check["level"] == "suspect":
            warnings.warn(
                f"Block {check['block']}: {check['option']} {check['channel']!r} "
                f"declared in {check['declared']!r}, expected {check['expected']}",
                RuntimeWarning,
                stacklevel=2,
            )
    keys = ("cycles", "ventilatory", "ventilator", "effort", "qc", "qc_summary")
    result = {"meta": lc.metadata}
    for key in keys:
        result[key] = (
            results[block][key]
            if isinstance(block, int)
            else {n: results[n][key] for n in selected}
        )
    parameters = dict(
        flow_col=flow_col,
        flow_unit=flow_unit,
        volume_col=volume_col,
        pressure_col=pressure_col,
        pes_col=pes_col,
        pga_col=pga_col,
        pdi_col=pdi_col,
        pdi_max=pdi_max,
        pga_max=pga_max,
        mechanically_ventilated=mechanically_ventilated,
        insp_label=insp_label,
        expi_label=expi_label,
        block_names=block_names,
        baseline_window=0.0,
        pga_nadir_frac=1 / 3,
        pdi_ee_min=-5.0,
    )
    if petco2_col is not None:
        parameters["petco2_col"] = petco2_col
    if spo2_col is not None:
        parameters["spo2_col"] = spo2_col
    if vas_s_col is not None:
        parameters["vas_s_col"] = vas_s_col
    if vas_a_col is not None:
        parameters["vas_a_col"] = vas_a_col
    if rating_cols:
        parameters["rating_cols"] = dict(rating_cols)
    if inspiratory_flow_positive is not None:
        parameters["inspiratory_flow_positive"] = inspiratory_flow_positive
    if cycle_source != "comments":
        parameters["cycle_source"] = cycle_source
    if flow_lowpass_hz:
        parameters["flow_lowpass_hz"] = float(flow_lowpass_hz)
    if labchart_formulas:
        parameters["labchart_formulas"] = dict(labchart_formulas)
    result["analysis"] = dict(
        parameters=parameters,
        blocks=selected,
        units=unit_details,
        diagnostics=dict(
            channel_units=unit_checks,
            pressure_amplitude=amplitude_checks,
            flow_sign=sign_checks,
        ),
    )
    if labchart_formulas:
        result["analysis"]["computed_channels"] = {
            n: lc.metadata["blocks"][n - 1].get("Computed", {}) for n in selected
        }
    result["run_dir"] = None
    if output_dir is not None:
        from .export import save_run

        result["run_dir"] = save_run(
            path, output_dir, output_prefix, results, result["analysis"]
        )
    return result
