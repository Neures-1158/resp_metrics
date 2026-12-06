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
    autoscale_figure,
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


_METRICS = {
    "BF": ("Breathing frequency", "breaths/min"),
    "VT": ("Inspired tidal volume", "L"),
    "VTe": ("Expired tidal volume", "L"),
    "VE": ("Inspired minute ventilation", "L/min"),
    "VE_exp": ("Expired minute ventilation", "L/min"),
    "VT_minus_VTe": ("Inspired − expired volume", "L"),
    "VTe_VT": ("Expired / inspired volume", ""),
    "Ti": ("Inspiratory time", "s"),
    "Te": ("Expiratory time", "s"),
    "Ti_Ttot": ("Inspiratory duty cycle (Ti / Ttot)", ""),
    "Ttot": ("Cycle duration", "s"),
    "PIF": ("Peak inspiratory flow", "L/s"),
    "PEF": ("Peak expiratory flow", "L/s"),
    "dPes": ("Pes swing", "cmH₂O"),
    "PTPes": (
        "Inspiratory Pes area relative to a fixed pre-inspiratory baseline, "
        "without chest-wall recoil correction.",
        "cmH₂O·s",
    ),
    "dPdi": ("Pdi swing", "cmH₂O"),
    "dPga": ("Inspiratory Pga swing relative to its pre-inspiratory baseline", "cmH₂O"),
    "dPga_corr": ("Inspiratory Pga swing relative to the inspiratory nadir", "cmH₂O"),
    "dPga_exp": ("Expiratory Pga swing relative to the expiratory nadir", "cmH₂O"),
    "PTPdi": ("Inspiratory transdiaphragmatic pressure–time product", "cmH₂O·s"),
    "PTPga": ("Inspiratory PTPga", "cmH₂O·s"),
    "PTPga_corr": ("Inspiratory PTPga · nadir", "cmH₂O·s"),
    "PTPga_exp": ("Expiratory PTPga · nadir", "cmH₂O·s"),
    "TTIdi": ("Diaphragm tension–time index (PTPdi / (Pdi_max × Ttot))", ""),
    "TTIabd": ("Abdominal tension–time index (PTPga_exp / (Pga_max × Ttot))", ""),
    "WOB": ("Work estimate", "J"),
    "PTP": ("Airway PTP", "cmH₂O·s"),
    "dPmo": ("Airway pressure swing", "cmH₂O"),
    "Pmo_mean": ("Mean airway pressure during inspiration", "cmH₂O"),
    "PEEP": ("PEEP", "cmH₂O"),
    "Ppeak": ("Peak airway pressure", "cmH₂O"),
    "Pplat": ("Plateau pressure", "cmH₂O"),
    "dP": ("Driving pressure", "cmH₂O"),
    "Cstat": ("Static compliance", "L/cmH₂O"),
    "R": ("Airway resistance", "cmH₂O·s/L"),
    "MAP": ("Mean airway pressure", "cmH₂O"),
}

_VENTILATION = ("BF", "VT", "VTe", "VE", "VE_exp", "Ti", "Te", "Ti_Ttot")
_RATE_SUPPORT = {
    "BF": ("n_timed", "duration_s"),
    "VE": ("n_volume", "volume_duration_s"),
    "VE_exp": ("n_expired", "expired_duration_s"),
}
_PTP_HELP = "Each PTP rate and its mean per cycle use the same valid cycles."


def _metric_groups(reference):
    pga = "_corr" if reference == "nadir" else ""
    return (
        ("Ventilation", _VENTILATION),
        (
            "Inspiratory effort",
            ("dPes", "dPdi", f"dPga{pga}", "PTPes", "PTPdi", f"PTPga{pga}", "TTIdi"),
        ),
        ("Expiratory effort", ("dPga_exp", "PTPga_exp", "TTIabd")),
    )


def _metric_value(row, key):
    precise = ("VT", "VTe", "VT_minus_VTe", "Cstat", "TTIdi", "TTIabd", "Ti_Ttot")
    return _number(row[key], 3 if key.removesuffix("_mean") in precise else 2)


def _table(headers, rows, class_name=None):
    return html.Table(
        [
            html.Thead(html.Tr([html.Th(label, scope="col") for label in headers])),
            html.Tbody(rows),
        ],
        className=class_name,
    )


def _cycle_group(label, row, keys):
    values = [
        html.Div(
            [
                html.Dt(key, title=_METRICS[key][0]),
                html.Dd([_metric_value(row, key), html.Small(_METRICS[key][1])]),
            ],
            className="paired-metric" if key in ("VT", "VTe", "VE", "VE_exp") else "",
        )
        for key in keys
        if pd.notna(row.get(key)) and np.isfinite(row[key])
    ]
    return html.Div([html.H3(label), html.Dl(values)]) if values else None


def _pressure_references(data, block, number, reference):
    ref = data.details[block].get(number)
    if ref is None:
        return None
    frame = data.frames[block]
    rows = []
    for channel in ("Pes", "Pdi", "Pga"):
        if channel not in frame:
            continue
        first, last = ref["inspi_index"], ref["expi_index"]
        definitions = [(channel, ref[channel + "_baseline"], first, last)]
        if channel == "Pga" and reference == "nadir":
            definitions = [
                (label, frame[channel].iloc[lo], lo, hi)
                for label, lo, hi in (
                    ("Pga · inspiration", ref["pga_nadir_index"], last),
                    (
                        "Pga · expiration",
                        ref["pga_exp_nadir_index"],
                        ref["next_inspi_index"],
                    ),
                )
                if lo is not None and hi is not None
            ]
        rows.extend(
            html.Tr(
                [
                    html.Td(label),
                    html.Td(_number(base)),
                    html.Td(
                        f"{frame['time_block'].iloc[lo]:.3f}–{frame['time_block'].iloc[hi]:.3f}"
                    ),
                ]
            )
            for label, base, lo, hi in definitions
            if np.isfinite(base)
        )
    return (
        _table(("Signal", "Reference · cmH₂O", "Integration range · s"), rows)
        if rows
        else None
    )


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
        def select(id, choices, value):
            return dcc.Dropdown(
                id=id,
                options=[{"value": key, "label": label} for key, label in choices],
                value=value,
                clearable=False,
            )

        def segmented(id, choices, value, style):
            return dcc.RadioItems(
                id=id,
                options=dict(choices),
                value=value,
                className=style,
            )

        header = html.Header(
            [
                html.Div(
                    [
                        html.H1("resp_metrics"),
                        html.Div(data.source.name, className="source"),
                    ],
                    className="recording",
                ),
                html.Div(
                    [
                        html.Div(
                            [
                                html.Label("Block", htmlFor="block"),
                                select(
                                    "block",
                                    [(n, str(n)) for n in data.blocks],
                                    first_block,
                                ),
                            ],
                            className="block-control",
                        ),
                        html.Button(
                            "Reload",
                            id="reload-review",
                            title=f"Reload saved decisions from {review_file.name}",
                        ),
                        html.Button(
                            "Save review",
                            id="save-review",
                            className="primary",
                            title=f"Save decisions to {review_file.name}",
                        ),
                    ],
                    className="header-actions",
                ),
            ],
            className="topbar",
        )
        display = html.Details(
            [
                html.Summary("Display"),
                html.Div(
                    [
                        html.Label("Signals"),
                        dcc.Checklist(id="channels", className="channel-list"),
                    ],
                    className="display-options",
                ),
            ],
            className="display-control",
        )
        toolbar = html.Div(
            [
                segmented(
                    "trace-view",
                    [("cycle", "Single cycle"), ("mean", "Retained mean ± SD")],
                    "cycle",
                    "segmented",
                ),
                html.Div(
                    [
                        html.Button(
                            "Autoscale",
                            id="autoscale",
                            title="Restore the full time range and fit each channel",
                        ),
                        display,
                    ],
                    className="plot-actions",
                ),
            ],
            className="signal-toolbar",
        )
        cycle_toolbar = html.Div(
            [
                html.Div(
                    [
                        html.Div(
                            [
                                html.Button(
                                    "‹",
                                    id="previous",
                                    **{"aria-label": "Previous cycle"},
                                ),
                                html.H2(id="cycle-title"),
                                html.Button(
                                    "›", id="next", **{"aria-label": "Next cycle"}
                                ),
                            ],
                            className="cycle-navigation",
                        ),
                        html.Span(id="cycle-timing", className="muted"),
                    ],
                    className="cycle-heading",
                ),
            ],
            id="cycle-toolbar",
        )
        signal_panel = html.Section(
            [
                toolbar,
                cycle_toolbar,
                dcc.Loading(
                    dcc.Graph(
                        id="signals",
                        config={
                            "displaylogo": False,
                            "scrollZoom": True,
                            "modeBarButtonsToRemove": [
                                "lasso2d",
                                "select2d",
                                "autoScale2d",
                                "resetScale2d",
                            ],
                        },
                    ),
                    type="dot",
                ),
                html.Div(
                    [
                        html.Details(
                            [
                                html.Summary("Cycle measurements"),
                                html.Div(id="measurements", className="detail-groups"),
                            ],
                            className="disclosure",
                            open=True,
                        ),
                        html.Details(
                            [
                                html.Summary("Additional measurements and references"),
                                html.Div(
                                    id="measurement-details", className="detail-groups"
                                ),
                            ],
                            className="disclosure",
                        ),
                        html.Details(
                            [
                                html.Summary("Recording overview · click flow to jump"),
                                dcc.Graph(
                                    id="overview", config={"displayModeBar": False}
                                ),
                            ],
                            className="disclosure",
                            open=True,
                        ),
                    ],
                    id="cycle-details",
                ),
            ],
            className="panel signal-panel",
        )
        decision_panel = html.Section(
            [
                html.Div(
                    [html.H2("Decision"), html.Div(id="decision-status")],
                    className="section-heading",
                ),
                html.Div(
                    [
                        html.Button("Accept", id="accept-cycle", className="primary"),
                        html.Button("Exclude", id="exclude-cycle", className="exclude"),
                    ],
                    className="decision-actions",
                ),
                html.Label(
                    "Exclusion reason", htmlFor="reason", className="reason-label"
                ),
                dcc.Input(
                    id="reason",
                    type="text",
                    maxLength=2000,
                    placeholder="Reason required to exclude",
                ),
                html.Button(
                    "Return to pending", id="reset-cycle", className="text-button"
                ),
            ],
            className="panel decision-panel",
        )
        cycle_panel = html.Section(
            [
                html.Div(
                    [
                        html.H2("Cycle list"),
                        html.Span(id="cycle-count", className="muted"),
                    ],
                    className="section-heading",
                ),
                html.Div(
                    [
                        html.Div(
                            [
                                html.Label("Filter", htmlFor="cycle-filter"),
                                select(
                                    "cycle-filter",
                                    [
                                        ("all", "All"),
                                        ("flagged", "Flagged"),
                                        ("excluded", "Excluded"),
                                        ("pending", "Pending"),
                                    ],
                                    "all",
                                ),
                            ]
                        ),
                        html.Div(
                            [
                                html.Label("Sort", htmlFor="cycle-order"),
                                select(
                                    "cycle-order",
                                    [
                                        ("time", "Time"),
                                        ("VT", "Lowest VT"),
                                        ("dPes", "Largest ΔPes"),
                                    ],
                                    "time",
                                ),
                            ]
                        ),
                    ],
                    className="cycle-filters",
                ),
                html.Div(id="cycle-table", className="cycle-table"),
            ],
            className="panel cycle-panel",
        )
        review_view = html.Div(
            [
                signal_panel,
                html.Aside(
                    [decision_panel, cycle_panel],
                    id="review-sidebar",
                    className="review-sidebar",
                ),
            ],
            id="review-view",
            className="workspace",
        )
        summary_view = html.Section(
            [
                html.Div(
                    [
                        html.Div(
                            [
                                html.H2("Block summary"),
                                html.P(
                                    "Pending cycles are retained until excluded. "
                                    + _PTP_HELP,
                                    className="muted",
                                ),
                            ]
                        ),
                        html.Button("Export retained CSV", id="export-csv"),
                    ],
                    className="summary-heading",
                ),
                html.Div(id="summary", className="summary-groups"),
                html.Details(
                    [
                        html.Summary(
                            id="qc-title", children="Annotation review events"
                        ),
                        html.Div(id="qc-events"),
                    ],
                    className="disclosure",
                ),
            ],
            id="summary-view",
            className="panel summary-panel",
            hidden=True,
        )
        return html.Div(
            [
                dcc.Store(id="review-state", data=data.load(review_file)),
                dcc.Store(id="cycle"),
                dcc.Download(id="csv-download"),
                header,
                html.Nav(
                    [
                        segmented(
                            "workspace-view",
                            [("review", "Cycle review"), ("summary", "Block summary")],
                            "review",
                            "workspace-tabs",
                        ),
                        html.Div(
                            [
                                html.Label("Pga reference", htmlFor="pga-reference"),
                                select(
                                    "pga-reference",
                                    [
                                        ("baseline", "Pre-INSPI"),
                                        ("nadir", "Phase nadir"),
                                    ],
                                    "baseline",
                                ),
                            ],
                            id="pga-settings",
                            className="pga-control",
                        ),
                        html.Span(id="selection-count", className="selection-count"),
                    ],
                    className="workspace-bar",
                    **{"aria-label": "Workspace"},
                ),
                html.Main([review_view, summary_view]),
                html.Div(id="save-status", role="status", className="save-status"),
            ],
            className="app-shell",
        )

    app.layout = layout

    @app.callback(
        Output("review-view", "hidden"),
        Output("summary-view", "hidden"),
        Output("cycle-toolbar", "hidden"),
        Output("cycle-details", "hidden"),
        Output("review-sidebar", "hidden"),
        Output("pga-settings", "hidden"),
        Input("workspace-view", "value"),
        Input("trace-view", "value"),
        Input("block", "value"),
    )
    def display_mode(workspace, view, block):
        summary = workspace == "summary"
        mean = view == "mean"
        return (
            summary,
            not summary,
            mean,
            mean,
            mean,
            (mean and not summary) or "Pga" not in data.channels[block],
        )

    @app.callback(
        Output("cycle", "data"),
        Output("channels", "options"),
        Output("channels", "value"),
        Input("block", "value"),
    )
    def change_block(block):
        cycles = data.result["cycles"][block]["n_cycle"]
        return (
            int(cycles.iloc[0]) if not cycles.empty else None,
            [
                {
                    "label": data.parameters["pressure_col"] if ch == "Airway" else ch,
                    "value": ch,
                }
                for ch in data.channels[block]
            ],
            data.channels[block],
        )

    def queue(block, selection, order, state):
        frame = data.result["ventilatory"][block]
        if order in frame:
            frame = frame.sort_values(
                order, ascending=(order != "dPes"), na_position="last", kind="stable"
            )
        decisions = state["decisions"]
        for row in frame.to_dict("records"):
            number = int(row["n_cycle"])
            status = decisions.get(cycle_key(block, number), {}).get(
                "status", "pending"
            )
            flag = _flag(row)
            if (selection == "flagged" and not flag) or (
                selection in ("excluded", "pending") and status != selection
            ):
                continue
            yield row, number, status, flag

    @app.callback(
        Output("cycle", "data", allow_duplicate=True),
        Input("previous", "n_clicks"),
        Input("next", "n_clicks"),
        Input({"type": "choose-cycle", "index": ALL}, "n_clicks"),
        Input("overview", "clickData"),
        State("block", "value"),
        State("cycle", "data"),
        State({"type": "choose-cycle", "index": ALL}, "id"),
        State("cycle-filter", "value"),
        State("cycle-order", "value"),
        State("review-state", "data"),
        prevent_initial_call=True,
    )
    def navigate(
        _previous,
        _next,
        clicks,
        click,
        block,
        number,
        button_ids,
        selection,
        order,
        state,
    ):
        trigger = ctx.triggered_id
        cycles = data.result["cycles"][block]
        if isinstance(trigger, dict):
            clicked = [item["index"] for item in button_ids].index(trigger["index"])
            return trigger["index"] if clicks[clicked] else no_update
        if trigger == "overview":
            if not click:
                return no_update
            time = click["points"][0]["x"]
            match = cycles.loc[
                (cycles["t_inspi"] <= time) & (time < cycles["t_next_inspi"])
            ]
            return int(match.iloc[0]["n_cycle"]) if not match.empty else no_update
        numbers = [n for _, n, _, _ in queue(block, selection, order, state)]
        if not numbers:
            return no_update
        if number not in numbers:
            return numbers[-1] if trigger == "previous" else numbers[0]
        offset = -1 if trigger == "previous" else 1
        return numbers[min(max(0, numbers.index(number) + offset), len(numbers) - 1)]

    @app.callback(
        Output("cycle-table", "children"),
        Output("cycle-count", "children"),
        Input("block", "value"),
        Input("cycle-filter", "value"),
        Input("cycle-order", "value"),
        Input("review-state", "data"),
        Input("cycle", "data"),
    )
    def cycle_table(block, selection, order, state, selected):
        key, label, digits = {
            "VT": ("VT", "VT · L", 3),
            "dPes": ("dPes", "ΔPes · cmH₂O", 1),
        }.get(order, ("t_inspi", "Onset · s", 2))
        rows = [
            html.Tr(
                [
                    html.Td(
                        html.Button(
                            f"{number:02d}",
                            id={"type": "choose-cycle", "index": number},
                            n_clicks=0,
                            title=f"Inspect cycle {number}",
                            className="cycle-link",
                            **{
                                "aria-current": (
                                    "true" if number == selected else "false"
                                )
                            },
                        )
                    ),
                    html.Td(_number(row.get(key), digits)),
                    html.Td(
                        [
                            html.Span(
                                status.capitalize(), className=f"status {status}"
                            ),
                            html.Small(flag, className="queue-flag") if flag else None,
                        ]
                    ),
                ],
                className="selected-row" if number == selected else "",
            )
            for row, number, status, flag in queue(block, selection, order, state)
        ]
        return (
            (
                _table(("Cycle", label, "Review"), rows)
                if rows
                else html.P("No cycles match this filter.", className="muted")
            ),
            f"{len(rows)} shown",
        )

    @app.callback(
        Output("overview", "figure"),
        Input("block", "value"),
        Input("cycle", "data"),
    )
    def overview(block, number):
        number = (
            number
            if number is not None and cycle_key(block, number) in data.cycles
            else None
        )
        return overview_figure(data, block, number)

    @app.callback(
        Output("signals", "figure"),
        Input("block", "value"),
        Input("cycle", "data"),
        Input("channels", "value"),
        Input("pga-reference", "value"),
        Input("autoscale", "n_clicks"),
        Input("trace-view", "value"),
        Input("review-state", "data"),
    )
    def figures(block, number, channels, reference, scale_clicks, view, state):
        number = (
            number
            if number is not None and cycle_key(block, number) in data.cycles
            else None
        )
        figure = (
            mean_cycle_figure(data, block, channels or [], state["decisions"])
            if view == "mean"
            else cycle_figure(data, block, number, channels or [], reference)
        )
        if ctx.triggered_id == "autoscale":
            figure = autoscale_figure(figure, scale_clicks)
        return figure

    @app.callback(
        Output("cycle-title", "children"),
        Output("cycle-timing", "children"),
        Output("measurements", "children"),
        Output("measurement-details", "children"),
        Input("block", "value"),
        Input("cycle", "data"),
        Input("pga-reference", "value"),
    )
    def measurements(block, number, reference):
        cycle = (
            data.cycles.get(cycle_key(block, number)) if number is not None else None
        )
        if cycle is None:
            return "No cycle selected", "", [], []
        frame = data.result["ventilatory"][block]
        match = frame.loc[frame["n_cycle"] == number]
        timing = f'{cycle["t_inspi"]:.3f}–{cycle["t_next_inspi"]:.3f} s'
        if match.empty:
            return f"Cycle {number:02d}", timing, [], []
        row = match.iloc[0]
        flags = _flag(row)
        groups = [
            _cycle_group(label, row, keys) for label, keys in _metric_groups(reference)
        ]
        details = [
            _cycle_group(
                "Additional measurements",
                row,
                ("Ttot", "PIF", "PEF", "VT_minus_VTe", "VTe_VT", "WOB"),
            ),
            _cycle_group(
                "Airway and mechanics",
                row,
                (
                    "PTP",
                    "dPmo",
                    "Pmo_mean",
                    "PEEP",
                    "Ppeak",
                    "Pplat",
                    "dP",
                    "Cstat",
                    "R",
                    "MAP",
                ),
            ),
        ]
        refs = _pressure_references(data, block, number, reference)
        if refs:
            details.append(
                html.Div(
                    [html.H3("Pressure references"), refs],
                    className="reference-details",
                )
            )
        return (
            [
                f"Cycle {number:02d}",
                html.Span(flags, className="quality-badge") if flags else None,
            ],
            timing,
            groups,
            details,
        )

    @app.callback(
        Output("qc-events", "children"),
        Output("qc-title", "children"),
        Input("block", "value"),
    )
    def qc_events(block):
        qc = data.result["qc"][block]
        rows = [
            html.Tr(
                [
                    html.Td(_number(row["time_block"], 3)),
                    html.Td(str(row["Comment"])),
                    html.Td(row["event"].replace("_", " ")),
                ]
            )
            for row in qc.to_dict("records")
        ]
        return (
            (
                _table(("Block time · s", "Comment", "Event"), rows)
                if rows
                else html.P("No annotation events in this block.", className="muted")
            ),
            f"Annotation review events · {len(rows)}",
        )

    @app.callback(
        Output("reason", "value"),
        Output("decision-status", "children"),
        Input("block", "value"),
        Input("cycle", "data"),
        Input("review-state", "data"),
    )
    def decision_display(block, number, state):
        decision = (
            state["decisions"].get(cycle_key(block, number), {})
            if number is not None
            else {}
        )
        status = decision.get("status", "pending")
        return (
            decision.get("reason", ""),
            (
                html.Span(status.capitalize(), className=f"decision-badge {status}")
                if number is not None
                else "No cycle selected"
            ),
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
        State("cycle", "data"),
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
        Input("review-state", "data"),
        Input("block", "value"),
        Input("pga-reference", "value"),
    )
    def summary(state, block, reference):
        decisions = state["decisions"]
        summary_rows = data.summary(block, decisions)
        all_cycles, retained = summary_rows.iloc[0], summary_rows.iloc[1]
        pending = sum(
            cycle_key(block, n) not in decisions
            for n in data.result["cycles"][block]["n_cycle"]
        )
        excluded = int(all_cycles["n_cycles"] - retained["n_cycles"])
        headers = ["Measure", "Retained"]
        if excluded:
            headers.append("All cycles")
        headers.append("Retained data")

        def render_rows(fields):
            rows = []
            for key, base, unit, count, duration in fields:
                if key not in retained or pd.isna(all_cycles[key]):
                    continue
                coverage = f"{int(retained[count])} cycles"
                if duration:
                    coverage += f" · {_number(retained[duration], 1)} s"
                rows.append(
                    html.Tr(
                        [
                            html.Td(
                                [
                                    html.Span(key, title=_METRICS[base][0]),
                                    html.Small(unit),
                                ]
                            ),
                            html.Td(
                                _metric_value(retained, key), className="retained-value"
                            ),
                            *(
                                [html.Td(_metric_value(all_cycles, key))]
                                if excluded
                                else []
                            ),
                            html.Td(coverage, className="muted"),
                        ],
                        className=(
                            "summary-secondary"
                            if base.startswith("PTP") and key.endswith("_mean")
                            else ""
                        ),
                    )
                )
            return rows

        report = []
        for heading, metrics in _metric_groups(reference):
            fields = []
            for base in metrics:
                unit = _METRICS[base][1]
                if base in _RATE_SUPPORT:
                    count, duration = _RATE_SUPPORT[base]
                    fields.append((base, base, unit, count, duration))
                elif base.startswith("PTP"):
                    count, duration = base + "_n", base + "_duration_s"
                    fields.extend(
                        (base + suffix, base, unit + interval, count, duration)
                        for suffix, interval in (
                            ("_per_min", "/min"),
                            ("_mean", "/cycle"),
                        )
                    )
                else:
                    fields.append((base + "_mean", base, unit, base + "_n", None))
            rows = render_rows(fields)
            if rows:
                report.append(
                    html.Tr(
                        html.Th(heading, colSpan=len(headers)),
                        className="summary-group",
                    )
                )
                report.extend(rows)
        additional = render_rows(
            (
                ("dPes_median", "dPes", "cmH₂O", "dPes_n", None),
                ("WOB_per_min", "WOB", "J/min", "WOB_n", "WOB_duration_s"),
                ("WOB_per_L", "WOB", "J/L", "WOB_per_L_n", "WOB_volume_duration_s"),
            )
        )
        tables = [
            (
                _table(headers, report, "summary-table")
                if report
                else html.P("No valid measurements in this block.", className="muted")
            )
        ]
        if additional:
            tables.append(
                html.Details(
                    [
                        html.Summary("Additional measurements"),
                        _table(headers, additional, "summary-table"),
                    ],
                    className="disclosure",
                )
            )
        return (
            tables,
            f'{int(retained["n_cycles"])}/{int(all_cycles["n_cycles"])} retained · {excluded} excluded · {pending} pending',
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
    parser.add_argument("--pdi-max", type=float, help="Measured maximum Pdi (cmH₂O)")
    parser.add_argument("--pga-max", type=float, help="Measured maximum Pga (cmH₂O)")
    parser.add_argument("--mechanically-ventilated", action="store_true", default=None)
    parser.add_argument("--block", nargs="+", type=int)
    parser.add_argument("--review-file", type=Path)
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    if args.source and args.demo:
        parser.error("Choose a source file or a demo")
    for arg in ("pdi_max", "pga_max"):
        maximum = getattr(args, arg)
        if maximum is not None and (not np.isfinite(maximum) or maximum <= 0):
            parser.error(f"--{arg.replace('_', '-')} must be finite and positive")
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
        "pdi_max",
        "pga_max",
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
