"""Recalculate three public reference cycles using only the standard library.

Run from the repository root with python scripts/reference_cycles.py.
Windows are in seconds from the first sample. Integrals include both endpoints.
This independent calculation reads raw tab-separated samples and uses Decimal.
"""

from decimal import Decimal as D
from pathlib import Path


def load_first_block(filename):
    channels, samples = [], []
    with (
        Path(__file__).resolve().parents[1] / "examples/data" / filename
    ).open() as stream:
        for line in stream:
            fields = line.rstrip("\n").split("\t")
            if fields[0] == "ChannelTitle=":
                channels = fields[1:]
            try:
                time = D(fields[0])
            except Exception:
                if samples:
                    break
                continue
            samples.append(
                (
                    time,
                    dict(
                        zip(
                            channels, map(D, fields[1 : len(channels) + 1]), strict=True
                        )
                    ),
                )
            )
    start = samples[0][0]
    return [(t - start, values) for t, values in samples]


def integral(samples, function):
    return sum(
        (b[0] - a[0]) * (function(a[1]) + function(b[1])) / 2
        for a, b in zip(samples[:-1], samples[1:], strict=True)
    )


def reference(filename, ti, te, tn, channel, factor, pressure=None):
    raw = load_first_block(filename)
    ti, te, tn = map(D, (ti, te, tn))
    inspiration = [(t, v) for t, v in raw if ti <= t <= te]
    expiration = [(t, v) for t, v in raw if te <= t <= tn]
    vt = integral(inspiration, lambda v: v[channel] * factor)
    vte = integral(expiration, lambda v: -v[channel] * factor)
    result = dict(VT=vt, VTe=vte, VE=60 * vt / (tn - ti))
    if pressure:
        baseline = min(raw, key=lambda row: abs(row[0] - ti))[1][pressure]
        result["dPes"] = baseline - min(v[pressure] for t, v in inspiration)
        result["PTPes"] = integral(inspiration, lambda v: baseline - v[pressure])
        result["WOB"] = integral(
            inspiration,
            lambda v: (baseline - v[pressure]) * v[channel] * factor * D("0.0980665"),
        )
    return {key: str(value) for key, value in result.items()}


if __name__ == "__main__":
    print(
        reference(
            "labchart_file_vs.example.txt", "3.59", "4.95", "7.15", "Flow", D("-1")
        )
    )
    print(
        reference(
            "labchart_file_pressures.example.txt",
            "36.696",
            "40.244",
            "42.360",
            "flow",
            D("-1"),
            "Pes",
        )
    )
    print(
        reference(
            "labchart_file.example.txt", "1.93", "2.41", "4.24", "Flow", D(1) / 60
        )
    )
