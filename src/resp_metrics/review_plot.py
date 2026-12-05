"""Plotly views over original samples and references emitted by the engine."""

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .templates import average_cycles

COLORS = {
    "Flow": "#176c64",
    "Airway": "#63728a",
    "Pes": "#28629d",
    "Pga": "#ab6738",
    "Pdi": "#79578d",
}


def envelope_indices(values, limit=1800):
    """Keep the extrema of each overview bin, preserving gaps and endpoints."""
    if len(values) <= limit:
        return np.arange(len(values))
    indices = [0, len(values) - 1]
    for chunk in np.array_split(np.arange(len(values)), max(1, (limit - 2) // 3)):
        finite = np.isfinite(values[chunk])
        if finite.any():
            good = chunk[finite]
            indices.extend(
                (good[np.argmin(values[good])], good[np.argmax(values[good])])
            )
        if not finite.all():
            indices.append(chunk[np.flatnonzero(~finite)[0]])
    return np.unique(indices)


def overview_figure(data, block, number):
    frame = data.frames[block]
    t, flow = frame["time_block"].to_numpy(), frame["Flow"].to_numpy()
    indices = envelope_indices(flow)
    fig = go.Figure(
        go.Scattergl(
            x=t[indices],
            y=flow[indices],
            mode="lines",
            line=dict(color=COLORS["Flow"], width=1),
            hovertemplate="%{x:.3f} s · %{y:.3f} L/s<extra></extra>",
        )
    )
    if number is not None:
        cycle = data.cycles[f"{block}:{number}"]
        fig.add_vrect(
            x0=cycle["t_inspi"],
            x1=cycle["t_next_inspi"],
            fillcolor="#176c64",
            opacity=0.15,
            line_width=0,
        )
    fig.update_layout(
        template="plotly_white",
        height=145,
        margin=dict(l=50, r=20, t=8, b=30),
        showlegend=False,
        clickmode="event",
        uirevision=f"overview-{block}",
        font=dict(family="Arial", size=11, color="#52615c"),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_yaxes(title_text="L/s", zerolinecolor="#d8e1de")
    fig.update_xaxes(title_text="Time from block start (s)", gridcolor="#edf1ef")
    return fig


def cycle_figure(data, block, number, channels, reference_mode="baseline"):
    if number is None or not channels:
        fig = go.Figure()
        fig.add_annotation(
            text="Select a cycle and at least one channel", showarrow=False
        )
        fig.update_layout(template="plotly_white", height=300)
        return fig
    cycle = data.cycles[f"{block}:{number}"]
    frame = data.frames[block]
    t = frame["time_block"].to_numpy()
    ti, te, tn = (cycle[k] for k in ("t_inspi", "t_expi", "t_next_inspi"))
    lo, hi = np.searchsorted(t, [max(t[0], ti - 0.6), min(t[-1], tn + 0.4)])
    hi = min(len(t), hi + 1)
    ref = data.details[block].get(number)
    channels = [ch for ch in data.channels[block] if ch in channels]
    if not channels:
        return cycle_figure(data, block, None, [])
    fig = make_subplots(
        rows=len(channels), cols=1, shared_xaxes=True, vertical_spacing=0.012
    )
    for row, channel in enumerate(channels, 1):
        y = frame[channel].to_numpy()
        label = data.parameters["pressure_col"] if channel == "Airway" else channel
        fig.add_trace(
            go.Scattergl(
                x=t[lo:hi],
                y=y[lo:hi],
                mode="lines",
                name=label,
                line=dict(color=COLORS[channel], width=1.25),
                hovertemplate="%{x:.4f} s · %{y:.4f}<extra>" + label + "</extra>",
            ),
            row=row,
            col=1,
        )
        if ref and channel in ("Pes", "Pga", "Pdi"):
            base = ref[channel + "_baseline"]
            fig.add_vrect(
                x0=ref["baseline_start"],
                x1=ref["baseline_end"],
                fillcolor="#83938d",
                opacity=0.13,
                line_width=0,
                row=row,
                col=1,
            )
            if np.isfinite(base):
                fig.add_hline(
                    y=base,
                    line_dash="dash",
                    line_color="#7e9189",
                    line_width=1,
                    row=row,
                    col=1,
                )
            first, last = ref["inspi_index"], ref["expi_index"]
            if channel == "Pga" and reference_mode == "nadir":
                first = ref["pga_nadir_index"]
                base = y[first] if first is not None else np.nan
                exp_start, exp_end = ref["pga_exp_nadir_index"], ref["next_inspi_index"]
                if exp_start is not None and exp_end is not None:
                    _area(
                        fig,
                        t,
                        y,
                        exp_start,
                        exp_end,
                        y[exp_start],
                        "rgba(204,139,70,0.18)",
                        row,
                    )
            if first is not None and np.isfinite(base):
                _area(fig, t, y, first, last, base, "rgba(46,114,144,0.16)", row)
        if channel == "Flow":
            fig.add_hline(y=0, line_color="#c3d0ca", line_width=1, row=row, col=1)
        fig.update_yaxes(
            title_text=f"{label} · {'L/s' if channel == 'Flow' else 'cmH₂O'}",
            row=row,
            col=1,
            gridcolor="#edf1ef",
            zeroline=False,
        )
        for onset, label, color in (
            (ti, "INSPI", "#237b62"),
            (te, "EXPI", "#c48b37"),
            (tn, "INSPI", "#237b62"),
        ):
            fig.add_vline(x=onset, line_color=color, line_width=1, row=row, col=1)
            if row == 1:
                fig.add_annotation(
                    x=onset,
                    y=1.04,
                    xref="x",
                    yref="paper",
                    text=label,
                    font=dict(size=10, color=color),
                    showarrow=False,
                )
    fig.update_layout(
        template="plotly_white",
        height=max(280, 125 * len(channels)),
        showlegend=False,
        margin=dict(l=75, r=20, t=24, b=38),
        font=dict(family="Arial", size=11, color="#52615c"),
        paper_bgcolor="rgba(0,0,0,0)",
        hovermode="x unified",
        uirevision=f"cycle-{block}-{number}",
    )
    fig.update_xaxes(range=[float(t[lo]), float(t[hi - 1])], gridcolor="#edf1ef")
    fig.update_xaxes(title_text="Time from block start (s)", row=len(channels), col=1)
    return fig


def _area(fig, t, y, first, last, baseline, color, row):
    """Fill the signed integrand over the exact inclusive sample window."""
    segment = slice(first, last + 1)
    fig.add_trace(
        go.Scatter(
            x=t[segment],
            y=np.full(last - first + 1, baseline),
            mode="lines",
            line=dict(width=0),
            hoverinfo="skip",
        ),
        row=row,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=t[segment],
            y=y[segment],
            mode="lines",
            fill="tonexty",
            fillcolor=color,
            line=dict(width=0),
            hoverinfo="skip",
        ),
        row=row,
        col=1,
    )


def autoscale_visible(figure, relayout=None, revision=0):
    """Fit each channel's amplitude to visible original samples and references."""
    if not figure.data or figure.layout.xaxis.range is None:
        return figure
    original_window = list(figure.layout.xaxis.range)
    window = original_window
    relayout = relayout or {}
    for key, value in relayout.items():
        if key.startswith("xaxis") and key.endswith(".range"):
            window = value
            break
        if key.startswith("xaxis") and key.endswith(".range[0]"):
            window = [value, relayout.get(key.replace("[0]", "[1]"), window[1])]
            break
    lower, upper = sorted(window)
    if upper <= min(original_window) or lower >= max(original_window):
        lower, upper = sorted(original_window)
    values_by_axis = {}
    for trace in figure.data:
        x, y = np.asarray(trace.x), np.asarray(trace.y, dtype=float)
        visible = y[(x >= lower) & (x <= upper) & np.isfinite(y)]
        if visible.size:
            bounds = [float(visible.min()), float(visible.max())]
            if trace.name == "Flow":
                bounds.append(0.0)
            values_by_axis.setdefault(trace.yaxis or "y", []).extend(bounds)
    for axis, values in values_by_axis.items():
        low, high = min(values), max(values)
        padding = max((high - low) * 0.08, max(abs(low), abs(high), 1) * 0.01)
        figure.layout[axis.replace("y", "yaxis", 1)].update(
            range=[low - padding, high + padding],
            autorange=False,
            uirevision=f"amplitude-{revision}",
        )
    figure.update_xaxes(range=[lower, upper])
    return figure


def mean_cycle_figure(data, block, channels, decisions):
    """Mean and sample SD of retained cycles, normalized by respiratory phase."""
    channels = [ch for ch in data.channels[block] if ch in channels]
    retained = data.selected(block, decisions)
    cycles = data.result["cycles"][block]
    cycles = cycles.loc[cycles["n_cycle"].isin(retained["n_cycle"])]
    if cycles.empty or not channels:
        figure = go.Figure()
        figure.add_annotation(
            text="No retained cycles or selected channels", showarrow=False
        )
        figure.update_layout(template="plotly_white", height=300)
        return figure
    template = average_cycles(data.frames[block], cycles, channels)["template"]
    figure = make_subplots(
        rows=len(channels), cols=1, shared_xaxes=True, vertical_spacing=0.012
    )
    for row, channel in enumerate(channels, 1):
        label = data.parameters["pressure_col"] if channel == "Airway" else channel
        for phase, offset in (("inspiration", 0), ("expiration", 1)):
            part = template.loc[
                (template["channel"] == channel) & (template["phase"] == phase)
            ]
            x, mean, sd = (
                part["phase_fraction"].to_numpy() + offset,
                part["mean"].to_numpy(),
                part["std"].to_numpy(),
            )
            figure.add_trace(
                go.Scatter(
                    x=x, y=mean - sd, mode="lines", line=dict(width=0), hoverinfo="skip"
                ),
                row=row,
                col=1,
            )
            figure.add_trace(
                go.Scatter(
                    x=x,
                    y=mean + sd,
                    mode="lines",
                    line=dict(width=0),
                    fill="tonexty",
                    fillcolor="rgba(46,114,144,0.15)",
                    hoverinfo="skip",
                ),
                row=row,
                col=1,
            )
            figure.add_trace(
                go.Scatter(
                    x=x,
                    y=mean,
                    mode="lines",
                    name=label,
                    customdata=part["n"].to_numpy(),
                    line=dict(color=COLORS[channel], width=1.5),
                    hovertemplate="Mean %{y:.3f} · n=%{customdata}<extra>"
                    + label
                    + "</extra>",
                ),
                row=row,
                col=1,
            )
        figure.add_vline(x=1, line_color="#c48b37", row=row, col=1)
        figure.update_yaxes(
            title_text=f"{label} · {'L/s' if channel == 'Flow' else 'cmH₂O'}",
            row=row,
            col=1,
        )
    figure.update_layout(
        template="plotly_white",
        showlegend=False,
        height=max(280, 125 * len(channels)),
        margin=dict(l=75, r=20, t=24, b=38),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Arial", size=11, color="#52615c"),
        uirevision=f"mean-{block}",
    )
    figure.update_xaxes(
        range=[0, 2],
        tickvals=[0, 0.5, 1, 1.5, 2],
        ticktext=["INSPI", "50% insp.", "EXPI", "50% exp.", "Next INSPI"],
    )
    return figure
