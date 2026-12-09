"""A self-contained HTML page showing MIP and twitch measurements with their traces."""

from __future__ import annotations

import html

import numpy as np
import plotly.graph_objects as go
from plotly.io import to_html

from .maneuvers import _DIRECTION, _pressures

__all__ = ["maneuver_page"]

# Same trace colours as the review (review_plot.COLORS; Pmo is the airway pressure).
_COLOURS = {"Pmo": "#63728a", "Pes": "#28629d", "Pga": "#ab6738", "Pdi": "#79578d"}
_TWITCH_WINDOW = (-0.1, 0.4)
_MAX_POINTS = 3000


def _table(frame, columns):
    if frame.empty:
        return "<p class='empty'>None found.</p>"
    shown = [c for c in columns if c in frame.columns]
    head = "".join(f"<th>{html.escape(c)}</th>" for c in shown)
    rows = []
    for _, row in frame.iterrows():
        cells = []
        for c in shown:
            value = row[c]
            text = f"{value:.1f}" if isinstance(value, float) else str(value)
            cells.append(f"<td>{html.escape(text)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(rows)}</table>"


def _figure(title, height=260):
    fig = go.Figure()
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color="#1D1C1A")),
        font=dict(
            family="Inter, system-ui, -apple-system, sans-serif",
            size=11,
            color="#6B675F",
        ),
        height=height,
        margin=dict(l=50, r=10, t=36, b=36),
        template="plotly_white",
        legend=dict(orientation="h", y=-0.25),
        yaxis_title="cmH₂O",
    )
    fig.update_xaxes(gridcolor="#EFEBE3")
    fig.update_yaxes(gridcolor="#EFEBE3", zerolinecolor="#DDD8CD")
    return fig


def _mip_figure(frame, signals, row):
    time = frame["time_block"].to_numpy(float)
    step = max(1, len(time) // _MAX_POINTS)
    fig = _figure(f"Block {row['block']} · {row['block_name']}")
    for name, x in signals.items():
        fig.add_scatter(
            x=time[::step], y=x[::step], name=name, line=dict(color=_COLOURS[name])
        )
    start = row.get("Pdi_1s_start", row.get("Pmo_1s_start"))
    if start is not None and np.isfinite(start):
        fig.add_vrect(
            x0=start, x1=start + 1.0, fillcolor="#999", opacity=0.15, line_width=0
        )
    fig.update_xaxes(title="Time in block (s)")
    return fig


def _twitch_figure(frame, signals, row, fs):
    time = frame["time_block"].to_numpy(float)
    onset = int(round(row["t_stim"] * fs))
    a = max(0, onset + int(_TWITCH_WINDOW[0] * fs))
    b = min(len(time), onset + int(_TWITCH_WINDOW[1] * fs))
    fig = _figure(
        f"Block {row['block']} · {row['block_name']} · stimulation {row['n_stim']}"
    )
    for name, x in signals.items():
        t = (time[a:b] - row["t_stim"]) * 1000
        colour = _COLOURS[name]
        fig.add_scatter(x=t, y=x[a:b], name=name, line=dict(color=colour))
        base = row[f"{name}_base"]
        peak = base + _DIRECTION[name] * row[f"d{name}_tw"]
        for level, dash in ((base, "dot"), (peak, "dash")):
            if np.isfinite(level):
                fig.add_hline(y=level, line=dict(color=colour, dash=dash, width=1))
    fig.add_vline(x=0, line=dict(color="#333", width=1))
    fig.update_xaxes(title="Time from stimulation (ms)")
    return fig


def maneuver_page(lc, result, options, title):
    """Return the HTML page for ``compute_maneuvers`` results."""
    figures = []
    cache = {}

    def block_data(number):
        if number not in cache:
            frame = lc.get_block_df(number)
            signals = _pressures(
                frame,
                options.get("pressure_col"),
                options.get("pes_col"),
                options.get("pga_col"),
                options.get("pdi_col"),
            )
            fs = 1.0 / float(np.median(np.diff(frame["time_block"].to_numpy(float))))
            cache[number] = frame, signals, fs
        return cache[number]

    for _, row in result["mip"].iterrows():
        frame, signals, _fs = block_data(row["block"])
        figures.append(_mip_figure(frame, signals, row))
    for _, row in result["twitch"].iterrows():
        frame, signals, fs = block_data(row["block"])
        figures.append(_twitch_figure(frame, signals, row, fs))
    plots = "".join(
        to_html(fig, full_html=False, include_plotlyjs="inline" if i == 0 else False)
        for i, fig in enumerate(figures)
    )
    names = [n for n in ("Pmo", "Pes", "Pga", "Pdi")]
    mip_cols = ["block", "block_name"] + [
        f"{n}_{k}" for n in names for k in ("1s", "peak")
    ]
    twitch_cols = ["block", "block_name", "n_stim", "t_stim"] + [
        col for n in names for col in (f"{n}_base", f"d{n}_tw")
    ]
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
body {{ font: 14px/1.5 Inter, system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; color: #1D1C1A; background: #F6F4EF; }}
header {{ position: sticky; top: 0; background: #FFFFFF; border-bottom: 1px solid #E6E2D9;
  padding: 12px 24px; display: flex; gap: 12px; align-items: center; z-index: 2; }}
h1, h2 {{ font-family: "Space Grotesk", Inter, system-ui, sans-serif; font-weight: 600; letter-spacing: -0.01em; }}
header h1 {{ font-size: 17px; margin: 0; flex: 1; }}
main {{ padding: 12px 24px 40px; }}
h2 {{ font-size: 16px; margin: 28px 0 10px; }}
table {{ border-collapse: collapse; font-variant-numeric: tabular-nums; background: #FFFFFF; border: 1px solid #E6E2D9; border-radius: 10px; }}
th, td {{ border-bottom: 1px solid #EFEBE3; padding: 5px 10px; text-align: right; }}
th {{ color: #6B675F; font-weight: 500; font-size: 12.5px; }}
th:nth-child(2), td:nth-child(2) {{ text-align: left; }}
.note {{ color: #4E4B45; max-width: 70ch; }}
.plots {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 10px; }}
.plots > * {{ background: #FFFFFF; border: 1px solid #E6E2D9; border-radius: 16px; overflow: hidden; }}
button {{ font: inherit; font-weight: 600; padding: 8px 14px; border-radius: 10px; border: 1px solid #1F5FA8; background: #1F5FA8; color: #fff; cursor: pointer; }}
button:hover {{ background: #174A84; }}
button:focus-visible {{ outline: 2px solid #1F5FA8; outline-offset: 2px; }}
#status {{ color: #0F6B63; }}
</style></head><body>
<header><h1>{html.escape(title)}</h1><span id="status"></span>
<button onclick="save()">Save CSV…</button></header>
<main>
<p class="note">MIP: best 1 s mean (shaded on the traces) and peak. Twitch: swing from
the mean of the 50 ms before the stimulation (dotted line) to the extreme between 5 and
300 ms after it (dashed line). Pressures in cmH₂O; Pdi is Pga − Pes unless recorded.</p>
<h2>MIP ({len(result["mip"])})</h2>{_table(result["mip"], mip_cols)}
<h2>Twitches ({len(result["twitch"])})</h2>{_table(result["twitch"], twitch_cols)}
<h2>Traces</h2><div class="plots">{plots}</div>
</main>
<script>
async function save() {{
  const result = await window.pywebview.api.save_maneuvers();
  const box = document.getElementById("status");
  if (result && result.error) box.textContent = result.error;
  else if (result) box.textContent = "Saved " + result.paths.join(", ");
}}
</script></body></html>"""
