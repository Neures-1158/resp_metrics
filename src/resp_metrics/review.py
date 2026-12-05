"""Local Dash proof of concept for reviewing annotated respiratory cycles.

Run ``python -m resp_metrics.review --demo pressures`` from a checkout.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

from .review_data import ReviewData, cycle_key
from .review_plot import (
    autoscale_visible,
    cycle_figure,
    mean_cycle_figure,
    overview_figure,
)


def _number(value, digits=2):
    return f"{value:.{digits}f}" if pd.notna(value) and np.isfinite(value) else "—"


def _flag(row):
    messages = []
    for key, label in (("pes_artifact", "Pes flag"), ("dP_fallback", "dP fallback")):
        value = row.get(key)
        if pd.notna(value) and bool(value):
            messages.append(label)
    return ", ".join(messages)


def create_app(data, review_file):
    """Build a single-recording app with browser-local decisions and disk saves."""
    review_file = Path(review_file).resolve()
    data.load(review_file)  # Fail early on an incompatible saved review.
    app = Dash(
        __name__,
        assets_folder=str(Path(__file__).with_name("review_assets")),
        title="resp_metrics · Review",
    )
    first_block = data.blocks[0]

    def layout():
        initial = data.load(review_file)
        return html.Div(
            [
                dcc.Store(id="review-state", data=initial),
                dcc.Download(id="csv-download"),
                html.Header(
                    [
                        html.Div(
                            [
                                html.Span("resp_metrics", className="wordmark"),
                                html.Span("RESEARCH TOOLS", className="eyebrow"),
                            ]
                        ),
                        html.Div(
                            [
                                html.Span("Local review", className="local-label"),
                                html.Button(
                                    "Reload saved",
                                    id="reload-review",
                                    title="Replace this tab's decisions with the saved review",
                                ),
                                html.Button(
                                    "Save review", id="save-review", className="primary"
                                ),
                            ],
                            className="header-actions",
                        ),
                    ],
                    className="topbar",
                ),
                html.Section(
                    [
                        html.Div(
                            [
                                html.P(data.source.name, className="source"),
                                html.H1("Breath review"),
                                html.P(
                                    "Inspect the traces. Record your decisions.",
                                    className="subtitle",
                                ),
                            ]
                        ),
                        html.Div(
                            [
                                html.Label("Recording block", htmlFor="block"),
                                dcc.Dropdown(
                                    id="block",
                                    options=[
                                        {"label": f"Block {n}", "value": n}
                                        for n in data.blocks
                                    ],
                                    value=first_block,
                                    clearable=False,
                                ),
                            ],
                            className="block-control",
                        ),
                    ],
                    className="page-heading",
                ),
                html.Div(
                    id="save-status",
                    children="Decisions are kept in this tab until you save.",
                    role="status",
                    className="save-status",
                ),
                html.Section(id="summary", className="summary-strip"),
                html.Main(
                    [
                        html.Aside(
                            [
                                html.Div(
                                    [
                                        html.H2("Cycles"),
                                        html.Span(id="cycle-count", className="muted"),
                                    ],
                                    className="section-heading",
                                ),
                                html.Label("Show", htmlFor="cycle-filter"),
                                dcc.Dropdown(
                                    id="cycle-filter",
                                    options=[
                                        {"label": label, "value": key}
                                        for key, label in (
                                            ("all", "All cycles"),
                                            ("flagged", "Quality flags"),
                                            ("excluded", "Excluded"),
                                            ("pending", "Awaiting review"),
                                        )
                                    ],
                                    value="all",
                                    clearable=False,
                                ),
                                html.Label("Order", htmlFor="cycle-order"),
                                dcc.Dropdown(
                                    id="cycle-order",
                                    options=[
                                        {"label": label, "value": key}
                                        for key, label in (
                                            ("time", "Recording order"),
                                            ("VT", "Lowest VT first"),
                                            ("dPes", "Largest Pes swing first"),
                                        )
                                    ],
                                    value="time",
                                    clearable=False,
                                ),
                                html.Div(id="cycle-table", className="cycle-table"),
                            ],
                            className="panel cycle-sidebar",
                        ),
                        html.Section(
                            [
                                html.Div(
                                    [
                                        html.H2("Recording overview"),
                                        html.Span(
                                            "Click the trace to select a breath",
                                            className="muted",
                                        ),
                                    ],
                                    className="section-heading",
                                ),
                                dcc.Graph(
                                    id="overview", config={"displayModeBar": False}
                                ),
                                html.Div(
                                    [
                                        html.Div(
                                            [
                                                html.Button(
                                                    "←",
                                                    id="previous",
                                                    title="Previous cycle",
                                                    **{"aria-label": "Previous cycle"},
                                                ),
                                                dcc.Dropdown(
                                                    id="cycle", clearable=False
                                                ),
                                                html.Button(
                                                    "→",
                                                    id="next",
                                                    title="Next cycle",
                                                    **{"aria-label": "Next cycle"},
                                                ),
                                            ],
                                            className="cycle-navigation",
                                        ),
                                        html.Div(id="cycle-timing", className="muted"),
                                    ],
                                    className="cycle-toolbar",
                                ),
                                html.Div(
                                    [
                                        dcc.RadioItems(
                                            id="trace-view",
                                            options=[
                                                {
                                                    "label": "Single cycle",
                                                    "value": "cycle",
                                                },
                                                {"label": "Mean ± SD", "value": "mean"},
                                            ],
                                            value="cycle",
                                            inline=True,
                                            className="channel-list",
                                        ),
                                        dcc.Checklist(
                                            id="channels",
                                            inline=True,
                                            className="channel-list",
                                        ),
                                        html.Button(
                                            "Autoscale",
                                            id="autoscale",
                                            title="Fit each channel to the visible time window",
                                        ),
                                        dcc.Dropdown(
                                            id="pga-reference",
                                            options=[
                                                {
                                                    "label": "Pga · baseline",
                                                    "value": "baseline",
                                                },
                                                {
                                                    "label": "Pga · phase nadir",
                                                    "value": "nadir",
                                                },
                                            ],
                                            value="baseline",
                                            clearable=False,
                                        ),
                                    ],
                                    className="plot-controls",
                                ),
                                dcc.Loading(
                                    dcc.Graph(
                                        id="signals",
                                        config={
                                            "displaylogo": False,
                                            "scrollZoom": True,
                                            "modeBarButtonsToRemove": [
                                                "lasso2d",
                                                "select2d",
                                            ],
                                        },
                                    ),
                                    type="dot",
                                ),
                                html.Div(
                                    [
                                        html.Span("Inspiration", className="inspi-key"),
                                        html.Span(
                                            "Expiration onset", className="expi-key"
                                        ),
                                        html.Span(
                                            "Shaded areas follow the selected pressure reference.",
                                            className="muted",
                                        ),
                                    ],
                                    className="plot-key",
                                ),
                            ],
                            className="panel signal-panel",
                        ),
                        html.Aside(
                            [
                                html.H2("Selected breath"),
                                html.Div(id="measurements"),
                                html.Div(
                                    id="decision-status", className="decision-status"
                                ),
                                html.Label("Reason for exclusion", htmlFor="reason"),
                                dcc.Textarea(
                                    id="reason",
                                    placeholder="e.g. swallow, displaced marker…",
                                    maxLength=2000,
                                ),
                                html.Div(
                                    [
                                        html.Button(
                                            "Accept",
                                            id="accept-cycle",
                                            className="primary",
                                        ),
                                        html.Button(
                                            "Exclude",
                                            id="exclude-cycle",
                                            className="exclude",
                                        ),
                                    ],
                                    className="decision-actions",
                                ),
                                html.Button(
                                    "Return to pending",
                                    id="reset-cycle",
                                    className="text-button",
                                ),
                                html.Hr(),
                                html.H3("Analysis selection"),
                                html.P(id="selection-count", className="muted"),
                                html.Button(
                                    "Export retained CSV",
                                    id="export-csv",
                                    className="full-width",
                                ),
                            ],
                            className="panel decision-panel",
                        ),
                    ],
                    className="workspace",
                ),
                html.Details(
                    [
                        html.Summary("Effort and expired-volume summaries"),
                        html.Div(id="effort-summary"),
                    ],
                    className="panel qc-panel",
                ),
                html.Details(
                    [
                        html.Summary("Annotation review events"),
                        html.Div(id="qc-events"),
                    ],
                    className="panel qc-panel",
                ),
                html.Footer(
                    [
                        html.Span("Dash + Plotly proof of concept"),
                        html.Span(f"Review file · {review_file.name}"),
                    ]
                ),
            ],
            className="app-shell",
        )

    app.layout = layout

    @app.callback(
        Output("cycle", "options"),
        Output("cycle", "value"),
        Output("channels", "options"),
        Output("channels", "value"),
        Input("block", "value"),
    )
    def change_block(block):
        cycles = data.result["cycles"][block]["n_cycle"].astype(int).tolist()
        return (
            [{"label": f"Cycle {n:02d}", "value": n} for n in cycles],
            cycles[0] if cycles else None,
            [
                {
                    "label": data.parameters["pressure_col"] if ch == "Airway" else ch,
                    "value": ch,
                }
                for ch in data.channels[block]
            ],
            data.channels[block],
        )

    @app.callback(
        Output("cycle", "value", allow_duplicate=True),
        Input("previous", "n_clicks"),
        Input("next", "n_clicks"),
        Input({"type": "choose-cycle", "index": ALL}, "n_clicks"),
        Input("overview", "clickData"),
        State("block", "value"),
        State("cycle", "value"),
        State({"type": "choose-cycle", "index": ALL}, "id"),
        prevent_initial_call=True,
    )
    def navigate(_previous, _next, _clicks, click, block, number, button_ids):
        trigger = ctx.triggered_id
        cycles = data.result["cycles"][block]
        numbers = cycles["n_cycle"].astype(int).tolist()
        if not numbers:
            return no_update
        if isinstance(trigger, dict):
            clicked = [item["index"] for item in button_ids].index(trigger["index"])
            return trigger["index"] if _clicks[clicked] else no_update
        if trigger == "overview" and click:
            time = click["points"][0]["x"]
            match = cycles.loc[
                (cycles["t_inspi"] <= time) & (time < cycles["t_next_inspi"])
            ]
            return int(match.iloc[0]["n_cycle"]) if not match.empty else no_update
        index = numbers.index(number) if number in numbers else 0
        offset = -1 if trigger == "previous" else 1
        return numbers[min(max(0, index + offset), len(numbers) - 1)]

    @app.callback(
        Output("cycle-table", "children"),
        Output("cycle-count", "children"),
        Input("block", "value"),
        Input("cycle-filter", "value"),
        Input("cycle-order", "value"),
        Input("review-state", "data"),
        Input("cycle", "value"),
    )
    def cycle_table(block, selection, order, state, selected):
        frame = data.result["ventilatory"][block]
        if order in frame:
            frame = frame.sort_values(
                order, ascending=(order != "dPes"), na_position="last"
            )
        rows = []
        for row in frame.to_dict("records"):
            number = int(row["n_cycle"])
            status = (
                state["decisions"]
                .get(cycle_key(block, number), {})
                .get("status", "pending")
            )
            flag = _flag(row)
            if (
                (selection == "flagged" and not flag)
                or (selection == "excluded" and status != "excluded")
                or (selection == "pending" and status != "pending")
            ):
                continue
            rows.append(
                html.Tr(
                    [
                        html.Td(
                            html.Button(
                                f"{number:02d}",
                                id={"type": "choose-cycle", "index": number},
                                n_clicks=0,
                                title=f"Inspect cycle {number}",
                                className="cycle-link",
                            )
                        ),
                        html.Td(_number(row["VT"], 3)),
                        html.Td(
                            [
                                html.Span(
                                    status.capitalize(), className=f"status {status}"
                                ),
                                html.Small(flag),
                            ]
                        ),
                    ],
                    className="selected-row" if number == selected else "",
                )
            )
        table = html.Table(
            [
                html.Thead(
                    html.Tr([html.Th("Cycle"), html.Th("VT · L"), html.Th("Review")])
                ),
                html.Tbody(rows),
            ]
        )
        return (
            table if rows else html.P("No cycles match this filter.", className="muted")
        ), f"{len(rows)} shown"

    @app.callback(
        Output("overview", "figure"),
        Output("signals", "figure"),
        Output("cycle-timing", "children"),
        Output("measurements", "children"),
        Output("qc-events", "children"),
        Input("block", "value"),
        Input("cycle", "value"),
        Input("channels", "value"),
        Input("pga-reference", "value"),
        Input("autoscale", "n_clicks"),
        Input("trace-view", "value"),
        Input("review-state", "data"),
        State("signals", "relayoutData"),
    )
    def figures(
        block, number, channels, reference, scale_clicks, view, state, relayout
    ):
        figure = (
            mean_cycle_figure(data, block, channels or [], state["decisions"])
            if view == "mean"
            else cycle_figure(data, block, number, channels or [], reference)
        )
        if ctx.triggered_id == "autoscale" and number is not None and channels:
            figure = autoscale_visible(figure, relayout, scale_clicks)
        timing, measures = "Select a cycle", []
        if number is not None:
            cycle = data.cycles[cycle_key(block, number)]
            timing = f'{cycle["t_inspi"]:.3f} – {cycle["t_next_inspi"]:.3f} s'
            frame = data.result["ventilatory"][block]
            match = frame.loc[frame["n_cycle"] == number]
            if not match.empty:
                row = match.iloc[0]
                fields = [
                    ("VT", "Inspired volume", "L"),
                    ("VTe", "Expired volume", "L"),
                    ("BF", "Frequency", "/min"),
                    ("Ti", "Inspiration", "s"),
                    ("dPes", "Pes swing", "cmH₂O"),
                    ("PTPes", "PTPes", "cmH₂O·s"),
                    ("WOB", "Work estimate", "J"),
                    ("dP", "Driving pressure", "cmH₂O"),
                ]
                measures = [
                    html.Div(
                        [
                            html.Span(label),
                            html.Strong(
                                _number(row[key], 3 if key in ("VT", "VTe") else 2)
                            ),
                            html.Small(unit),
                        ],
                        className="measure",
                    )
                    for key, label, unit in fields
                    if key in row
                ]
                if "PTPga" in row:
                    key = "PTPga_corr" if reference == "nadir" else "PTPga"
                    measures.append(
                        html.Div(
                            [
                                html.Span(key),
                                html.Strong(_number(row[key])),
                                html.Small("cmH₂O·s"),
                            ],
                            className="measure",
                        )
                    )
        qc = data.result["qc"][block]
        events = [
            html.Tr(
                [
                    html.Td(_number(row["time_block"], 3)),
                    html.Td(str(row["Comment"])),
                    html.Td(row["event"].replace("_", " ")),
                ]
            )
            for row in qc.to_dict("records")
        ]
        events_table = html.Table(
            [
                html.Thead(
                    html.Tr(
                        [
                            html.Th("Block time · s"),
                            html.Th("Comment"),
                            html.Th("Review event"),
                        ]
                    )
                ),
                html.Tbody(events),
            ]
        )
        return (
            overview_figure(data, block, number),
            figure,
            timing,
            measures,
            events_table,
        )

    @app.callback(
        Output("reason", "value"),
        Output("decision-status", "children"),
        Input("block", "value"),
        Input("cycle", "value"),
        Input("review-state", "data"),
    )
    def decision_display(block, number, state):
        decision = (
            state["decisions"].get(cycle_key(block, number), {})
            if number is not None
            else {}
        )
        return (
            decision.get("reason", ""),
            decision.get("status", "pending").capitalize(),
        )

    @app.callback(
        Output("review-state", "data"),
        Output("save-status", "children"),
        Input("accept-cycle", "n_clicks"),
        Input("exclude-cycle", "n_clicks"),
        Input("reset-cycle", "n_clicks"),
        Input("save-review", "n_clicks"),
        Input("reload-review", "n_clicks"),
        State("block", "value"),
        State("cycle", "value"),
        State("reason", "value"),
        State("review-state", "data"),
        prevent_initial_call=True,
    )
    def decisions(
        _accept, _exclude, _reset, _save, _reload, block, number, reason, state
    ):
        trigger = ctx.triggered_id
        try:
            if trigger == "reload-review":
                return data.load(review_file), "Loaded the saved review."
            if trigger == "save-review":
                return (
                    data.save(review_file, state),
                    f"Review saved · {review_file.name}",
                )
            if number is None:
                return no_update, "Choose a cycle first."
            state = copy.deepcopy(state)
            key = cycle_key(block, number)
            if trigger == "reset-cycle":
                state["decisions"].pop(key, None)
            else:
                status = "excluded" if trigger == "exclude-cycle" else "accepted"
                state["decisions"][key] = dict(
                    status=status,
                    reason=(reason or "").strip(),
                    updated_utc=datetime.now(timezone.utc).isoformat(),
                )
                data.document(state["decisions"])
            return state, "Review updated in this tab. Save to keep your decisions."
        except (ValueError, OSError) as exc:
            return no_update, str(exc)

    @app.callback(
        Output("summary", "children"),
        Output("selection-count", "children"),
        Output("effort-summary", "children"),
        Input("review-state", "data"),
        Input("block", "value"),
    )
    def summary(state, block):
        decisions = state["decisions"]
        summary_rows = data.summary(block, decisions)
        all_cycles, retained = summary_rows.iloc[0], summary_rows.iloc[1]
        pending = sum(
            cycle_key(block, n) not in decisions
            for n in data.result["cycles"][block]["n_cycle"]
        )
        cards = [
            html.Div(
                [
                    html.Span("RETAINED CYCLES"),
                    html.Strong(
                        f'{int(retained["n_cycles"])} / {int(all_cycles["n_cycles"])}'
                    ),
                    html.Small(f"{pending} awaiting review"),
                ],
                className="summary-card",
            )
        ]
        for key, label, unit in (
            ("duration_s", "COVERED TIME", "s"),
            ("BF", "FREQUENCY", "breaths/min"),
            ("VE", "VENTILATION", "L/min"),
        ):
            cards.append(
                html.Div(
                    [
                        html.Span(label),
                        html.Strong([_number(retained[key]), html.Small(unit)]),
                        html.Small(f"All cycles · {_number(all_cycles[key])}"),
                    ],
                    className="summary-card",
                )
            )
        extra = []
        for key, label, unit in (
            ("VE_exp", "Expired ventilation", "L/min"),
            ("PTPes_per_min", "PTPes / min", "cmH₂O·s/min"),
            ("PTPdi_per_min", "PTPdi / min", "cmH₂O·s/min"),
            ("PTPga_exp_per_min", "Expiratory PTPga / min", "cmH₂O·s/min"),
            ("WOB_per_min", "Work estimate / min", "J/min"),
            ("WOB_per_L", "Work estimate / litre", "J/L"),
            ("dPes_mean", "Mean Pes swing", "cmH₂O"),
            ("dPes_median", "Median Pes swing", "cmH₂O"),
        ):
            if key in retained:
                stem = key.removesuffix("_per_min")
                duration = retained.get(
                    stem + "_duration_s",
                    retained.get("expired_duration_s") if key == "VE_exp" else None,
                )
                count = retained.get(
                    stem + "_n", retained.get("n_expired") if key == "VE_exp" else None
                )
                if key == "WOB_per_L":
                    count, duration = (
                        retained["WOB_per_L_n"],
                        retained["WOB_volume_duration_s"],
                    )
                if key in ("dPes_mean", "dPes_median"):
                    count = retained.get("dPes_n")
                    coverage = f"{int(count)} valid cycles"
                else:
                    coverage = None
                if coverage is None:
                    coverage = (
                        f"{int(count)} cycles · {_number(duration)} s"
                        if pd.notna(count) and pd.notna(duration)
                        else "Selected valid observations"
                    )
                extra.append(
                    html.Tr(
                        [
                            html.Td(label),
                            html.Td(_number(all_cycles[key])),
                            html.Td(_number(retained[key])),
                            html.Td(unit),
                            html.Td(coverage),
                        ]
                    )
                )
        extra_table = html.Table(
            [
                html.Thead(
                    html.Tr(
                        [
                            html.Th("Measure"),
                            html.Th("All cycles"),
                            html.Th("Retained"),
                            html.Th("Unit"),
                            html.Th("Retained support"),
                        ]
                    )
                ),
                html.Tbody(extra),
            ]
        )
        return (
            cards,
            f'{int(all_cycles["n_cycles"]-retained["n_cycles"])} excluded · {pending} awaiting review. Pending cycles are retained.',
            extra_table,
        )

    @app.callback(
        Output("csv-download", "data"),
        Input("export-csv", "n_clicks"),
        State("block", "value"),
        State("review-state", "data"),
        prevent_initial_call=True,
    )
    def export(_click, block, state):
        return dcc.send_data_frame(
            data.selected(block, state["decisions"]).to_csv,
            f"{data.source.stem}_reviewed_block{block}.csv",
            index=False,
        )

    return app


def main():
    """Launch an offline, loopback-only review of a recording or bundled demo."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--demo", choices=["pressures", "spontaneous", "mechanical"])
    parser.add_argument("--flow-col")
    parser.add_argument("--flow-unit")
    for channel in ("pressure", "volume", "pes", "pga", "pdi"):
        parser.add_argument(f"--{channel}-col")
    parser.add_argument("--mechanically-ventilated", action="store_true", default=None)
    parser.add_argument("--block", nargs="+", type=int)
    parser.add_argument("--review-file", type=Path)
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    if args.source and args.demo:
        parser.error("Choose a source file or a demo")
    options = {}
    if args.demo or args.source is None:
        demo = args.demo or "pressures"
        files = {
            "pressures": "labchart_file_pressures.example.txt",
            "spontaneous": "labchart_file_vs.example.txt",
            "mechanical": "labchart_file.example.txt",
        }
        source = Path(__file__).resolve().parents[2] / "examples" / "data" / files[demo]
        options = dict(
            flow_col="flow" if demo == "pressures" else "Flow",
            pressure_col="Pmo" if demo == "pressures" else "Pressure",
        )
        if demo == "pressures":
            options.update(pes_col="Pes", pga_col="Pga", pdi_col="Pdi")
        if demo == "mechanical":
            options.update(flow_unit="L/min", mechanically_ventilated=True)
    else:
        source = args.source
    for key in (
        "flow_col",
        "flow_unit",
        "pressure_col",
        "volume_col",
        "pes_col",
        "pga_col",
        "pdi_col",
        "block",
        "mechanically_ventilated",
    ):
        value = getattr(args, key)
        if value is not None:
            options[key] = value
    options.setdefault("flow_col", "Flow")
    review_file = args.review_file or Path("output/reviews") / (
        source.stem + ".review.json"
    )
    try:
        data = ReviewData(source, **options)
        app = create_app(data, review_file)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Review file: {review_file.resolve()}")
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
