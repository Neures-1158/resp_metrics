"""Duration-weighted summaries of researcher-selected breaths."""

import numpy as np
import pandas as pd

_DESCRIPTIVE = (
    "VT",
    "VTe",
    "Ti",
    "Te",
    "Ti_Ttot",
    "VT_Ti",
    "PetCO2",
    "SpO2",
    "dPes",
    "dPga",
    "dPga_corr",
    "dPdi",
    "dPga_exp",
    "Pes_ee",
    "Pmo_mean",
    "VT_minus_VTe",
    "VTe_VT",
    "TTIdi",
    "TTIabd",
)
_INTEGRALS = ("PTPes", "PTPga", "PTPga_corr", "PTPdi", "PTPga_exp", "WOB")


def summarize_cycles(breaths, by=None, ratings=()):
    """Summarize supplied rows, optionally grouped by a column or columns.

    Rates use the summed valid cycle durations. Each effort rate reports its
    own valid count and covered duration. WOB_per_L is total work estimate / total
    inspired volume on the same valid, positive-volume breaths. Quality flags
    remain advisory and all signed pressure-time integrals are retained.
    ``ratings`` lists rating columns, such as the keys of ``rating_cols``, to
    summarise with count, mean and median. ``VAS_S`` and ``VAS_A`` are
    included when present.
    """
    descriptive = (*_DESCRIPTIVE, "VAS_S", "VAS_A", *ratings)
    numeric = {
        column: float
        for column in ("Ttot", *descriptive, *_INTEGRALS)
        if column in breaths
    }
    breaths = breaths.astype(numeric)
    group_key = by[0] if isinstance(by, list) and len(by) == 1 else by
    groups = (
        [(None, breaths)] if by is None else breaths.groupby(group_key, dropna=False)
    )
    rows = []
    for key, frame in groups:
        timed = frame.loc[np.isfinite(frame["Ttot"]) & (frame["Ttot"] > 0)]
        volume = timed.loc[np.isfinite(timed["VT"])]
        duration = timed["Ttot"].sum()
        volume_duration = volume["Ttot"].sum()
        row = dict(
            n_cycles=len(frame),
            n_timed=len(timed),
            n_volume=len(volume),
            duration_s=duration,
            volume_duration_s=volume_duration,
            BF=60 * len(timed) / duration if duration else np.nan,
            VE=60 * volume["VT"].sum() / volume_duration if volume_duration else np.nan,
        )
        if "VTe" in timed:
            expired = timed.loc[np.isfinite(timed["VTe"])]
            expired_duration = expired["Ttot"].sum()
            row.update(
                n_expired=len(expired),
                expired_duration_s=expired_duration,
                VE_exp=(
                    60 * expired["VTe"].sum() / expired_duration
                    if expired_duration
                    else np.nan
                ),
            )
        for column in dict.fromkeys(descriptive):
            if column in frame:
                valid = frame.loc[np.isfinite(frame[column]), column]
                row.update(
                    {
                        column + "_n": len(valid),
                        column + "_mean": valid.mean(),
                        column + "_median": valid.median(),
                    }
                )
        for column in _INTEGRALS:
            if column in timed:
                valid = timed.loc[np.isfinite(timed[column])]
                covered = valid["Ttot"].sum()
                area = valid[column].sum()
                row.update(
                    {
                        column + "_n": len(valid),
                        column + "_duration_s": covered,
                        column + "_per_min": 60 * area / covered if covered else np.nan,
                    }
                )
                if column.startswith("PTP"):
                    row[column + "_mean"] = area / len(valid) if len(valid) else np.nan
        if "WOB" in volume:
            valid = volume.loc[np.isfinite(volume["WOB"]) & (volume["VT"] > 0)]
            litres = valid["VT"].sum()
            row.update(
                WOB_per_L=valid["WOB"].sum() / litres if litres else np.nan,
                WOB_per_L_n=len(valid),
                WOB_volume_L=litres,
                WOB_volume_duration_s=valid["Ttot"].sum(),
            )
        for flag in ("pes_artifact", "plateau_missing"):
            if flag in frame:
                row[flag + "_count"] = int(frame[flag].fillna(False).sum())
        if by is not None:
            names = [by] if isinstance(by, str) else list(by)
            values = [key] if len(names) == 1 else key
            row.update(zip(names, values, strict=True))
        rows.append(row)
    return pd.DataFrame(rows)
