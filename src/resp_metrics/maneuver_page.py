"""A self-contained HTML page showing MIP and twitch measurements with their traces."""

from __future__ import annotations

import html
import json

import numpy as np
import plotly.graph_objects as go
from plotly.io import to_html

from .maneuvers import _DIRECTION, _pressures

__all__ = ["maneuver_page"]

# Same trace colours as the review (review_plot.COLORS; Pmo is the airway pressure).
_COLOURS = {"Pmo": "#63728a", "Pes": "#28629d", "Pga": "#ab6738", "Pdi": "#79578d"}
_STIM_COLOUR = "#8A8478"
_MIP_COLOUR = "#1D1C1A"
_TWITCH_WINDOW = (-0.1, 0.4)
_MAX_POINTS = 3000


def item_id(kind, row):
    """Stable identifier of a MIP block or a twitch, used for decisions."""
    if kind == "mip":
        return f"mip-{int(row['block'])}"
    return f"twitch-{int(row['block'])}-{int(row['n_stim'])}"


def _table(kind, frame, columns):
    if frame.empty:
        return "<p class='empty'>None found.</p>"
    shown = [c for c in columns if c in frame.columns]
    head = "".join(f"<th>{html.escape(c)}</th>" for c in shown)
    rows = []
    for _, row in frame.iterrows():
        key = html.escape(item_id(kind, row))
        cells = [
            f"<td class='actions'><button class='link' onclick=\"view('{key}')\" "
            "title='Show the traces'>View</button>"
            f"<button class='link exclude' onclick=\"toggle('{key}')\">Exclude</button></td>"
        ]
        for c in shown:
            value = row[c]
            digits = 2 if c.endswith(("_pct", "_Pes_tw")) else 1
            if isinstance(value, float):
                text = f"{value:.{digits}f}" if np.isfinite(value) else "–"
            else:
                text = str(value)
            cells.append(f"<td>{html.escape(text)}</td>")
        cells.append(
            f"<td class='reason'><input aria-label='Reason' placeholder='Reason' "
            f"data-reason='{key}' onchange=\"reason('{key}', this.value)\"></td>"
        )
        rows.append(f"<tr id='row-{key}' data-item='{key}'>" + "".join(cells) + "</tr>")
    return (
        f"<table><tr><th></th>{head}<th>Exclusion reason</th></tr>"
        f"{''.join(rows)}</table>"
    )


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
        # Pmo is the MIP itself: drawn dark and thick, on top of the others.
        line = (
            dict(color=_MIP_COLOUR, width=2.6)
            if name == "Pmo"
            else dict(color=_COLOURS[name], width=1.2)
        )
        fig.add_scatter(
            x=time[::step],
            y=x[::step],
            name="Pmo (MIP)" if name == "Pmo" else name,
            line=line,
            opacity=1 if name == "Pmo" else 0.75,
        )
    fig.data = sorted(fig.data, key=lambda trace: trace.name.startswith("Pmo"))
    start = row.get("Pdi_1s_start", row.get("Pmo_1s_start"))
    if start is not None and np.isfinite(start):
        fig.add_vrect(
            x0=start, x1=start + 1.0, fillcolor="#999", opacity=0.15, line_width=0
        )
    fig.update_xaxes(title="Time in block (s)")
    return fig


def _twitch_figure(frame, signals, row, fs, stim=None):
    """Pressures around one stimulation, with ``stim = (name, values, threshold)``
    drawn on a second axis to show the detection."""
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
    if stim is not None:
        name, values, threshold = stim
        fig.add_scatter(
            x=(time[a:b] - row["t_stim"]) * 1000,
            y=values[a:b],
            name=f"{name} (detection)",
            yaxis="y2",
            line=dict(color=_STIM_COLOUR, width=1),
        )
        fig.add_hline(
            y=threshold,
            yref="y2",
            line=dict(color=_STIM_COLOUR, dash="dot", width=1),
            annotation_text="threshold",
            annotation_font=dict(size=10, color=_STIM_COLOUR),
        )
        fig.update_layout(
            margin_r=50,
            yaxis2=dict(
                title=name,
                overlaying="y",
                side="right",
                showgrid=False,
                zeroline=False,
            ),
        )
    main = next((n for n in ("Pdi", "Pes", "Pmo", "Pga") if n in signals), None)
    if main is not None:
        latency = row.get(f"{main}_latency_ms", np.nan)
        peak = latency + row.get(f"{main}_ct_ms", np.nan)
        half = peak + row.get(f"{main}_rt50_ms", np.nan)
        for x, label in ((latency, "onset"), (peak, "peak"), (half, "½ relax")):
            if np.isfinite(x):
                fig.add_vline(
                    x=x,
                    line=dict(color=_COLOURS[main], width=1, dash="dot"),
                    annotation_text=label,
                    annotation_position="top",
                    annotation_font=dict(size=10, color=_COLOURS[main]),
                )
    fig.add_vline(x=0, line=dict(color="#333", width=1))
    fig.update_xaxes(title="Time from stimulation (ms)")
    return fig


_MARK = (
    '<span class="brand-mark"><svg width="24" height="24" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><g stroke-width="1.3" '
    'opacity="0.55"><path d="M6 5v14"/><path d="M14 5v14"/></g><path d="M3 '
    '12h3C8 12 8 18 10 18C12 18 13 14 14 12C15 10 16 6 18 6C20 6 20.5 12 21 12" '
    'stroke-width="2.3"/></svg></span>'
)
_NAVIGATION = """<button class="secondary" onclick="go('show_setup')"
 title="Change the channels or settings of this recording">← Settings</button>
<button class="secondary" onclick="go('review_breathing')"
 title="Analyse the breathing cycles of this recording with the same settings">Review breathing</button>
"""
_NEXT = """<button class="secondary" onclick="go('open_next')"
 title="Measure MIP and twitches in the next recording of this folder">Next recording</button>"""


def _summary_data(result):
    """Values the page summarises over the retained items, by item id."""
    data = {}
    for kind in ("mip", "twitch"):
        for _, row in result[kind].iterrows():
            values = {
                key: float(value)
                for key, value in row.items()
                if isinstance(value, (int, float, np.floating, np.integer))
                and key.endswith(("_1s", "_peak", "_tw"))
                and np.isfinite(value)
            }
            intensity = row.get("intensity_pct", np.nan)
            data[item_id(kind, row)] = dict(
                kind=kind,
                values=values,
                intensity=float(intensity) if np.isfinite(intensity) else None,
                condition=str(row.get("condition", "")),
            )
    return data


def maneuver_page(lc, result, options, title, desktop=False, decisions=None):
    """Return the HTML page for ``compute_maneuvers`` results.

    Each MIP and twitch can be excluded with a reason; ``decisions`` maps item
    ids (see ``item_id``) to ``{"excluded": True, "reason": ...}``. The summary
    covers the retained items. With ``desktop``, decisions are saved through
    the desktop API as they change, and the header leads back to the
    settings, to the breathing review and to the next recording.
    """
    cards = []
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

    def card(kind, row, fig):
        key = html.escape(item_id(kind, row))
        plot = to_html(
            fig,
            full_html=False,
            include_plotlyjs="inline" if not cards else False,
            config=dict(displaylogo=False),
        )
        cards.append(
            f"<section class='card' id='card-{key}' data-item='{key}' tabindex='-1'>"
            "<div class='card-actions'>"
            f"<button class='link' onclick=\"back('{key}')\">↑ Table</button>"
            f"<button class='link exclude' onclick=\"toggle('{key}')\">Exclude</button>"
            f"<input class='card-input' aria-label='Exclusion reason' "
            f"placeholder='Reason' data-reason='{key}' "
            f"onchange=\"reason('{key}', this.value)\">"
            f"<span class='card-reason' data-card-reason='{key}'></span></div>"
            f"{plot}</section>"
        )

    for _, row in result["mip"].iterrows():
        frame, signals, _fs = block_data(row["block"])
        card("mip", row, _mip_figure(frame, signals, row))
    for _, row in result["twitch"].iterrows():
        frame, signals, fs = block_data(row["block"])
        stim_col = options.get("stim_col")
        stim = (
            (
                stim_col,
                frame[stim_col].to_numpy(float),
                options.get("stim_threshold", 1.0),
            )
            if stim_col in frame
            else None
        )
        card("twitch", row, _twitch_figure(frame, signals, row, fs, stim))
    names = [n for n in ("Pmo", "Pes", "Pga", "Pdi")]
    mip_cols = ["block", "block_name", "condition"] + [
        f"{n}_{k}" for n in names for k in ("1s", "peak")
    ]
    twitch_cols = [
        "block",
        "block_name",
        "condition",
        "n_stim",
        "t_stim",
        "intensity_pct",
    ] + [col for n in names for col in (f"{n}_base", f"d{n}_tw")]
    main = next(
        (n for n in ("Pdi", "Pes", "Pmo") if f"{n}_ct_ms" in result["twitch"]), None
    )
    if main is not None:
        twitch_cols += [
            f"{main}_{key}"
            for key in ("latency_ms", "ct_ms", "rt50_ms", "mrpd_pct", "mrr_pct")
        ]
    twitch_cols.append("Pga_Pes_tw")

    def script_json(value):
        return json.dumps(value).replace("</", "<\\/")

    items = script_json(_summary_data(result))
    saved = script_json(decisions or {})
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
th:nth-child(3), td:nth-child(3), th:nth-child(4), td:nth-child(4) {{ text-align: left; }}
td.actions {{ white-space: nowrap; text-align: left; }}
td.reason input {{ font: inherit; font-size: 12.5px; width: 14ch; padding: 3px 6px; border: 1px solid #DDD8CD; border-radius: 6px; }}
tr.excluded td:not(.actions):not(.reason) {{ color: #9A958B; text-decoration: line-through; }}
tr.excluded {{ background: #FBF3F2; }}
tr.flash {{ background: #EAF1FA; }}
.note {{ color: #4E4B45; max-width: 70ch; }}
.summary {{ display: flex; flex-wrap: wrap; gap: 10px; }}
.summary {{ align-items: flex-start; gap: 24px; }}
.summary h3 {{ font-size: 13px; font-weight: 600; margin: 0 0 6px; }}
.summary th, .summary td {{ text-align: right; }}
.summary td:first-child, .summary th:first-child {{ text-align: left; }}
.recruitment {{ padding: 8px; max-width: 760px; }}
code {{ font-size: 12.5px; }}
.plots {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 10px; }}
.card {{ background: #FFFFFF; border: 1px solid #E6E2D9; border-radius: 16px; overflow: hidden; scroll-margin-top: 80px; }}
.card:focus {{ outline: 2px solid #1F5FA8; outline-offset: 2px; }}
.card.excluded {{ border-color: #B42318; background: #FBF3F2; }}
.card.excluded > div:not(.card-actions) {{ opacity: .45; }}
.card-actions {{ display: flex; gap: 6px; align-items: center; padding: 6px 10px 0; }}
.card-reason {{ color: #B42318; font-size: 12px; font-weight: 500; }}
.card-input {{ font: inherit; font-size: 12.5px; width: 22ch; padding: 3px 6px; border: 1px solid #DDD8CD; border-radius: 6px; }}
button {{ font: inherit; font-weight: 600; padding: 8px 14px; border-radius: 10px; border: 1px solid #1F5FA8; background: #1F5FA8; color: #fff; cursor: pointer; }}
button:hover {{ background: #174A84; }}
button.secondary {{ background: #FFFFFF; color: #1D1C1A; border-color: #DDD8CD; font-weight: 500; }}
button.secondary:hover {{ background: #F1EEE7; }}
button.link {{ background: none; border: none; color: #1F5FA8; padding: 2px 6px; font-weight: 500; font-size: 12.5px; }}
button.link:hover {{ background: #EAF1FA; }}
button.link.exclude {{ color: #B42318; }}
.excluded button.link.exclude {{ color: #1F5FA8; }}
.brand-mark {{ width: 40px; height: 40px; border-radius: 12px; background: #EAF1FA; color: #1F5FA8; display: flex; align-items: center; justify-content: center; flex: none; }}
button:focus-visible {{ outline: 2px solid #1F5FA8; outline-offset: 2px; }}
#status {{ color: #0F6B63; }}
</style></head><body>
<header>{_MARK}<h1>{html.escape(title)}</h1><span id="status" role="status"></span>
{_NAVIGATION if desktop else ""}<button onclick="save()">Save CSV…</button>
{_NEXT if desktop else ""}</header>
<main>
<p class="note">MIP: best 1 s mean (shaded on the traces) and peak. Twitch: swing from
the mean of the 50 ms before the stimulation (dotted line) to the extreme between 5 and
300 ms after it (dashed line). Dotted lines mark the onset, peak and half-relaxation
of the main pressure (Pdi when available). The table gives its latency, contraction
time (ct), half-relaxation time (rt50) and maximal rates of rise and fall in % of the
amplitude per ms (mrpd_pct, mrr_pct). A twitch starts where the stimulation channel, drawn
in grey on the right axis, rises above the detection threshold. Pressures in cmH₂O; Pdi is Pga − Pes unless recorded.
Excluded items stay listed, and the summary covers the retained ones.</p>
<h2>Summary by condition</h2><p class="note">A condition is the block name
without its trailing numbers, so <code>r_stim_90_1</code> and <code>r_stim_90_2</code>
are one condition at 90 %. Only retained items count.</p><div class="summary" id="summary"></div>
<div id="recruitment-section" hidden><h2>Recruitment curve</h2>
<p class="note">Mean ± SD twitch amplitude of the retained twitches at each
stimulation intensity, read from the block comments (such as
<code>r_stim_90_1</code> or <code>90%</code>). Labels on ΔPdi give the change from
the previous intensity, and hovering a point gives it for every pressure: a plateau near 100 % supports a supramaximal stimulation.</p>
<div class="card recruitment" id="recruitment"></div></div>
<h2>MIP ({len(result["mip"])})</h2>{_table("mip", result["mip"], mip_cols)}
<h2>Twitches ({len(result["twitch"])})</h2>{_table("twitch", result["twitch"], twitch_cols)}
<h2>Traces</h2><div class="plots">{"".join(cards)}</div>
</main>
<script>
const ITEMS = {items};
let decisions = {saved};
const SCROLL = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
const DIRECTION = {{ Pmo: -1, Pes: -1, Pga: 1, Pdi: 1 }};
const $all = (selector) => document.querySelectorAll(selector);
function setStatus(text) {{ document.getElementById("status").textContent = text; }}

function render() {{
  for (const element of $all("[data-item]")) {{
    const decision = decisions[element.dataset.item];
    element.classList.toggle("excluded", !!decision);
    const button = element.querySelector("button.exclude");
    if (button) button.textContent = decision ? "Include" : "Exclude";
  }}
  for (const input of $all("[data-reason]")) input.value = (decisions[input.dataset.reason] || {{}}).reason || "";
  for (const span of $all("[data-card-reason]")) {{
    const decision = decisions[span.dataset.cardReason];
    span.textContent = decision ? "Excluded" : "";
  }}
  summary();
}}

function stats(values) {{
  const n = values.length;
  const mean = values.reduce((a, b) => a + b, 0) / n;
  const sd = n > 1 ? Math.sqrt(values.reduce((a, b) => a + (b - mean) ** 2, 0) / (n - 1)) : NaN;
  return {{ n, mean, sd }};
}}

function summary() {{
  const names = Object.keys(DIRECTION).filter((name) => Object.values(ITEMS).some(
    (item) => Number.isFinite(item.values[name + "_1s"]) || Number.isFinite(item.values["d" + name + "_tw"])));
  const groups = (kind) => {{
    const out = new Map();
    for (const [id, item] of Object.entries(ITEMS)) {{
      if (item.kind !== kind) continue;
      const key = item.condition + (kind === "twitch" && item.intensity !== null ? ` · ${{item.intensity}} %` : "");
      if (!out.has(key)) out.set(key, {{ total: 0, kept: [], intensity: item.intensity ?? -1 }});
      const group = out.get(key);
      group.total += 1;
      if (!decisions[id]) group.kept.push(item);
    }}
    return [...out.entries()].sort(([a, x], [b, y]) => a.split(" · ")[0].localeCompare(b.split(" · ")[0]) || x.intensity - y.intensity);
  }};
  const head = (label) => `<tr><th>${{label}}</th><th>Retained</th>${{names.map((n) => `<th>${{n}}</th>`).join("")}}</tr>`;
  const escape = (text) => text.replace(/[&<>"']/g, (c) => `&#${{c.charCodeAt(0)}};`);
  let mip = "";
  for (const [key, group] of groups("mip")) {{
    const cells = names.map((name) => {{
      const values = group.kept.map((item) => item.values[name + "_1s"]).filter(Number.isFinite);
      if (!values.length) return "<td>–</td>";
      return `<td>${{(DIRECTION[name] < 0 ? Math.min(...values) : Math.max(...values)).toFixed(1)}}</td>`;
    }});
    mip += `<tr><td>${{escape(key)}}</td><td>${{group.kept.length}} / ${{group.total}}</td>${{cells.join("")}}</tr>`;
  }}
  let twitch = "";
  for (const [key, group] of groups("twitch")) {{
    const cells = names.map((name) => {{
      const values = group.kept.map((item) => item.values["d" + name + "_tw"]).filter(Number.isFinite);
      if (!values.length) return "<td>–</td>";
      const s = stats(values);
      return `<td>${{s.mean.toFixed(1)}}${{Number.isFinite(s.sd) ? " ± " + s.sd.toFixed(1) : ""}}</td>`;
    }});
    twitch += `<tr><td>${{escape(key)}}</td><td>${{group.kept.length}} / ${{group.total}}</td>${{cells.join("")}}</tr>`;
  }}
  recruitment();
  document.getElementById("summary").innerHTML =
    (mip ? `<div><h3>Best MIP, 1 s mean (cmH₂O)</h3><table>${{head("Condition")}}${{mip}}</table></div>` : "") +
    (twitch ? `<div><h3>Twitch amplitude, mean ± SD (cmH₂O)</h3><table>${{head("Condition")}}${{twitch}}</table></div>` : "") ||
    "<p class='empty'>Nothing found.</p>";
}}

const COLOURS = {json.dumps(_COLOURS)};
function recruitment() {{
  const twitches = Object.entries(ITEMS).filter(([id, item]) => item.kind === "twitch" && !decisions[id] && item.intensity !== null);
  const intensities = [...new Set(twitches.map(([, item]) => item.intensity))].sort((a, b) => a - b);
  const section = document.getElementById("recruitment-section");
  section.hidden = intensities.length < 2 || !window.Plotly;
  if (section.hidden) return;
  const traces = [];
  for (const name of Object.keys(DIRECTION)) {{
    const points = intensities.map((x) => {{
      const values = twitches.filter(([, item]) => item.intensity === x)
        .map(([, item]) => item.values["d" + name + "_tw"]).filter(Number.isFinite);
      return values.length ? {{ x, ...stats(values) }} : null;
    }}).filter(Boolean);
    if (!points.length) continue;
    const text = points.map((p, i) => i === 0 ? "" :
      `${{(100 * (p.mean - points[i - 1].mean) / Math.abs(points[i - 1].mean)).toFixed(0)}} %`);
    traces.push({{
      x: points.map((p) => p.x), y: points.map((p) => p.mean), name: "Δ" + name,
      mode: name === "Pdi" ? "lines+markers+text" : "lines+markers", text, textposition: "top center",
      textfont: {{ size: 10, color: COLOURS[name] }},
      error_y: {{ type: "data", array: points.map((p) => Number.isFinite(p.sd) ? p.sd : 0), thickness: 1, width: 3 }},
      line: {{ color: COLOURS[name], width: name === "Pdi" ? 2.4 : 1.4 }},
      customdata: points.map((p) => p.n),
      hovertext: text,
      hovertemplate: "%{{x}} %: %{{y:.1f}} cmH₂O (n = %{{customdata}}) %{{hovertext}}<extra>Δ" + name + "</extra>",
    }});
  }}
  Plotly.react("recruitment", traces, {{
    height: 320, margin: {{ l: 56, r: 16, t: 16, b: 48 }}, template: "plotly_white",
    font: {{ family: "Inter, system-ui, sans-serif", size: 11, color: "#6B675F" }},
    xaxis: {{ title: {{ text: "Stimulation intensity (%)" }}, gridcolor: "#EFEBE3", tickvals: intensities }},
    yaxis: {{ title: {{ text: "Twitch amplitude (cmH₂O)" }}, rangemode: "tozero", gridcolor: "#EFEBE3", zerolinecolor: "#DDD8CD" }},
    legend: {{ orientation: "h", y: -0.25 }},
  }}, {{ displaylogo: false, responsive: true }});
}}

async function persist() {{
  render();
  if (!window.pywebview) {{ setStatus("Decisions are kept in this page only."); return; }}
  const result = await window.pywebview.api.save_maneuver_decisions(decisions);
  setStatus(result && result.error ? result.error : "Decisions saved.");
}}

function toggle(id) {{
  if (decisions[id]) delete decisions[id];
  else {{
    const input = document.querySelector(`[data-reason="${{id}}"]`);
    decisions[id] = {{ excluded: true, reason: input ? input.value.trim() : "" }};
  }}
  persist();
}}

function reason(id, text) {{
  decisions[id] = {{ excluded: true, reason: text.trim() }};
  persist();
}}

function flash(element) {{
  element.classList.add("flash");
  setTimeout(() => element.classList.remove("flash"), 1200);
}}

function view(id) {{
  const card = document.getElementById("card-" + id);
  card.scrollIntoView({{ behavior: SCROLL, block: "center" }});
  card.focus({{ preventScroll: true }});
}}

function back(id) {{
  const row = document.getElementById("row-" + id);
  row.scrollIntoView({{ behavior: SCROLL, block: "center" }});
  flash(row);
  row.querySelector("button").focus({{ preventScroll: true }});
}}

async function go(action) {{
  setStatus("Opening…");
  for (const button of $all("header button")) button.disabled = true;
  const result = await window.pywebview.api[action]();
  if (result && result.error) {{
    setStatus(result.error);
    for (const button of $all("header button")) button.disabled = false;
  }}
}}

async function save() {{
  const result = await window.pywebview.api.save_maneuvers();
  if (result && result.error) setStatus(result.error);
  else if (result) setStatus("Saved " + result.paths.join(", "));
}}
render();
</script></body></html>"""
