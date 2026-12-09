"""Plotly views over original samples and references emitted by the engine."""

from html import escape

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


_INSPI_COLOR = "#237b62"
_EXPI_COLOR = "#c48b37"

_HOVER_LABEL = dict(
    bgcolor="#1D1C1A",
    bordercolor="#1D1C1A",
    font=dict(color="#ffffff", size=12),
    align="left",
)


def _signal_hover(label, channel, position="Block time %{x:.3f} s", details=""):
    unit = "L/s" if channel == "Flow" else "cmH₂O"
    precision = 3 if channel == "Flow" else 2
    return (
        f"{position}<br>{escape(label)} <b>%{{y:.{precision}f}} {unit}</b>"
        f"{details}<extra></extra>"
    )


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


RAW_COLOR = "#C9C4B9"


def _raw_flow(frame, x, index, **position):
    """Unfiltered flow drawn behind the filtered one, or None without a filter."""
    if "Flow_raw" not in frame:
        return None
    return go.Scattergl(
        x=x,
        y=frame["Flow_raw"].to_numpy()[index],
        mode="lines",
        name="Flow (raw)",
        line=dict(color=RAW_COLOR, width=1),
        hovertemplate=_signal_hover("Raw flow", "Flow"),
    )


def flow_label(data, label="Flow"):
    """Flow axis title stating the low-pass filter when one is applied."""
    cutoff = data.parameters.get("flow_lowpass_hz")
    return f"{label} (low-pass {cutoff:g} Hz)" if cutoff else label


def overview_figure(data, block, number, *, flagged=None):
    flagged = flagged or {}
    frame = data.frames[block]
    t, flow = frame["time_block"].to_numpy(), frame["Flow"].to_numpy()
    indices = envelope_indices(flow)
    fig = go.Figure()
    raw = (
        _raw_flow(
            frame,
            t[envelope_indices(frame["Flow_raw"].to_numpy())],
            envelope_indices(frame["Flow_raw"].to_numpy()),
        )
        if "Flow_raw" in frame
        else None
    )
    if raw is not None:
        fig.add_trace(raw)
    fig.add_trace(
        go.Scattergl(
            x=t[indices],
            y=flow[indices],
            mode="lines",
            name="Flow",
            line=dict(color=COLORS["Flow"], width=1),
            hovertemplate=_signal_hover("Flow", "Flow"),
        )
    )
    cycles = data.result["cycles"][block]
    selected = data.cycles.get(f"{block}:{number}")
    shapes = [
        dict(
            type="rect",
            xref="x",
            yref="paper",
            y0=0.16,
            y1=1,
            layer="below",
            x0=cycle.t_inspi,
            x1=cycle.t_expi,
            fillcolor="rgba(35,123,98,0.10)",
            line_width=0,
        )
        for cycle in cycles.itertuples(index=False)
    ]
    if selected is not None:
        shapes.append(
            dict(
                type="rect",
                xref="x",
                yref="paper",
                y0=0.16,
                y1=1,
                layer="below",
                x0=selected["t_inspi"],
                x1=selected["t_next_inspi"],
                fillcolor="rgba(31,95,168,0.16)",
                line_width=1,
                line_color="#1F5FA8",
            )
        )
    for times, color in (
        (set(cycles["t_inspi"]) | set(cycles["t_next_inspi"]), _INSPI_COLOR),
        (set(cycles["t_expi"]), _EXPI_COLOR),
    ):
        shapes.extend(
            dict(
                type="line",
                xref="x",
                yref="paper",
                y0=0.16,
                y1=1,
                x0=time,
                x1=time,
                opacity=0.65,
                line=dict(color=color, width=1),
            )
            for time in sorted(times)
        )
    shapes.extend(
        dict(
            type="line",
            xref="x",
            yref="paper",
            y0=0.05,
            y1=0.05,
            x0=cycle.t_inspi,
            x1=cycle.t_next_inspi,
            line=dict(
                color="#C2560F" if cycle.n_cycle in flagged else "#A8A399",
                width=5 if cycle.n_cycle in flagged else 2,
            ),
        )
        for cycle in cycles.itertuples(index=False)
    )
    flagged_cycles = cycles[cycles["n_cycle"].isin(flagged)]
    if not flagged_cycles.empty:
        fig.add_trace(
            go.Scatter(
                x=(
                    (flagged_cycles["t_inspi"] + flagged_cycles["t_next_inspi"]) / 2
                ).to_list(),
                y=[0.5] * len(flagged_cycles),
                yaxis="y2",
                mode="markers",
                marker=dict(color="#C2560F", size=8, symbol="diamond"),
                customdata=[
                    f"<b>Cycle {n:02d} · Flagged</b><br>{flagged[n]}"
                    for n in flagged_cycles["n_cycle"]
                ],
                hovertemplate="%{customdata}<extra></extra>",
            )
        )
    fig.update_layout(
        template="plotly_white",
        height=145,
        shapes=shapes,
        yaxis=dict(domain=[0.16, 1]),
        yaxis2=dict(domain=[0, 0.10], range=[0, 1], visible=False, fixedrange=True),
        margin=dict(l=50, r=20, t=8, b=40),
        showlegend=False,
        clickmode="event",
        hovermode="closest",
        hoverlabel=_HOVER_LABEL,
        uirevision=f"overview-{block}",
        font=dict(
            family="Inter, system-ui, -apple-system, sans-serif",
            size=11,
            color="#6B675F",
        ),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_yaxes(title_text=flow_label(data, "L/s"), zerolinecolor="#DDD8CD")
    fig.update_xaxes(title_text="Time from block start (s)", gridcolor="#EFEBE3")
    return fig


def block_figure(data, block, channels, max_points=4000):
    """Whole block of the selected channels, for blocks without a selected cycle."""
    frame = data.frames[block]
    channels = [ch for ch in data.channels[block] if ch in channels]
    t = frame["time_block"].to_numpy()
    step = max(1, len(t) // max_points)
    fig = make_subplots(
        rows=len(channels), cols=1, shared_xaxes=True, vertical_spacing=0.012
    )
    for row, channel in enumerate(channels, 1):
        label = data.parameters["pressure_col"] if channel == "Airway" else channel
        if channel == "Flow":
            raw = _raw_flow(frame, t[::step], slice(None, None, step))
            if raw is not None:
                fig.add_trace(raw, row=row, col=1)
            label = flow_label(data)
        fig.add_trace(
            go.Scattergl(
                x=t[::step],
                y=frame[channel].to_numpy()[::step],
                mode="lines",
                name=label,
                line=dict(color=COLORS[channel], width=1.25),
                hovertemplate=_signal_hover(label, channel),
            ),
            row=row,
            col=1,
        )
        fig.update_yaxes(title_text=label, row=row, col=1)
    fig.update_xaxes(title_text="Time from block start (s)", row=len(channels), col=1)
    fig.update_layout(
        template="plotly_white",
        height=max(300, 170 * len(channels)),
        showlegend=False,
        margin=dict(l=70, r=20, t=20, b=50),
    )
    return fig


def cycle_figure(data, block, number, channels, reference_mode="baseline"):
    if number is None and channels and block in data.frames:
        if [ch for ch in data.channels[block] if ch in channels]:
            return block_figure(data, block, channels)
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
        if channel == "Flow":
            raw = _raw_flow(frame, t[lo:hi], slice(lo, hi))
            if raw is not None:
                fig.add_trace(raw, row=row, col=1)
        fig.add_trace(
            go.Scattergl(
                x=t[lo:hi],
                y=y[lo:hi],
                mode="lines",
                name=label,
                line=dict(color=COLORS[channel], width=1.25),
                hovertemplate=_signal_hover(label, channel),
            ),
            row=row,
            col=1,
        )
        if ref and channel in ("Pes", "Pga", "Pdi"):
            base = ref[channel + "_baseline"]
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
            else:
                if ref["baseline_start"] < ref["baseline_end"]:
                    fig.add_vrect(
                        x0=ref["baseline_start"],
                        x1=ref["baseline_end"],
                        fillcolor="#A8A399",
                        opacity=0.13,
                        line_width=0,
                        row=row,
                        col=1,
                    )
                if np.isfinite(base):
                    fig.add_hline(
                        y=base,
                        line_dash="dash",
                        line_color="#6B675F",
                        line_width=1,
                        row=row,
                        col=1,
                    )
            if first is not None and np.isfinite(base):
                _area(fig, t, y, first, last, base, "rgba(46,114,144,0.16)", row)
        if channel == "Flow":
            fig.add_hline(y=0, line_color="#DDD8CD", line_width=1, row=row, col=1)
        fig.update_yaxes(
            title_text=f"{flow_label(data) if channel == 'Flow' else label} · "
            f"{'L/s' if channel == 'Flow' else 'cmH₂O'}",
            row=row,
            col=1,
            gridcolor="#EFEBE3",
            zeroline=False,
        )
        for onset, label, color in (
            (ti, "INSPI", _INSPI_COLOR),
            (te, "EXPI", _EXPI_COLOR),
            (tn, "INSPI", _INSPI_COLOR),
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
        height=max(250, 108 * len(channels)),
        showlegend=False,
        margin=dict(l=75, r=20, t=24, b=38),
        font=dict(
            family="Inter, system-ui, -apple-system, sans-serif",
            size=11,
            color="#6B675F",
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        hovermode="closest",
        hoverlabel=_HOVER_LABEL,
        uirevision=f"cycle-{block}-{number}",
    )
    fig.update_xaxes(range=[float(t[lo]), float(t[hi - 1])], gridcolor="#EFEBE3")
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


def autoscale_figure(figure, revision=0):
    """Restore the full view and fit each channel's samples and references."""
    if not figure.data or figure.layout.xaxis.range is None:
        return figure
    lower, upper = sorted(figure.layout.xaxis.range)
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
    figure.update_xaxes(
        range=[lower, upper], autorange=False, uirevision=f"time-{revision}"
    )
    return figure


def mean_cycle_table(data, block, channels, decisions):
    """Mean and SD of the retained cycles per channel, phase and position.

    Returns None when no cycle is retained or no channel is selected.
    """
    channels = [ch for ch in data.channels[block] if ch in channels]
    retained = data.selected(block, decisions)
    cycles = data.result["cycles"][block]
    cycles = cycles.loc[cycles["n_cycle"].isin(retained["n_cycle"])]
    if cycles.empty or not channels:
        return None
    return average_cycles(data.frames[block], cycles, channels)["template"]


def mean_cycle_figure(data, block, channels, decisions):
    """Mean and sample SD of retained cycles, normalized by respiratory phase."""
    channels = [ch for ch in data.channels[block] if ch in channels]
    template = mean_cycle_table(data, block, channels, decisions)
    if template is None:
        figure = go.Figure()
        figure.add_annotation(
            text="No retained cycles or selected channels", showarrow=False
        )
        figure.update_layout(template="plotly_white", height=300)
        return figure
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
                    hovertemplate=_signal_hover(
                        label, channel, f"Mean · {phase}", "<br>%{customdata} breaths"
                    ),
                ),
                row=row,
                col=1,
            )
        figure.add_vline(x=1, line_color="#c48b37", row=row, col=1)
        figure.update_yaxes(
            title_text=f"{flow_label(data) if channel == 'Flow' else label} · "
            f"{'L/s' if channel == 'Flow' else 'cmH₂O'}",
            row=row,
            col=1,
        )
    figure.update_layout(
        template="plotly_white",
        showlegend=False,
        height=max(280, 125 * len(channels)),
        margin=dict(l=75, r=20, t=24, b=38),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="Inter, system-ui, -apple-system, sans-serif",
            size=11,
            color="#6B675F",
        ),
        hovermode="closest",
        hoverlabel=_HOVER_LABEL,
        uirevision=f"mean-{block}",
    )
    figure.update_xaxes(
        range=[0, 2],
        tickvals=[0, 0.5, 1, 1.5, 2],
        ticktext=["INSPI", "50% insp.", "EXPI", "50% exp.", "Next INSPI"],
    )
    return figure
