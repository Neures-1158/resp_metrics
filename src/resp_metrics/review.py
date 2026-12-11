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

from ._diagnostics import describe, empty_reason, marker_counts
from .batch import read_options
from .review_data import ReviewData, cycle_key
from .review_plot import (
    autoscale_figure,
    cycle_figure,
    mean_cycle_figure,
    mean_cycle_table,
    overview_figure,
)


def _number(value, digits=2):
    return f"{value:.{digits}f}" if pd.notna(value) and np.isfinite(value) else "—"


def _flag(row, *, detail=False):
    messages = []
    for key, label, explanation in (
        (
            "pes_artifact",
            "Pes flag",
            "Pdi at INSPI is below the quality threshold.",
        ),
        (
            "plateau_missing",
            "No plateau",
            "Plateau pressure is unavailable for this cycle. Driving pressure is missing.",
        ),
    ):
        value = row.get(key)
        if pd.notna(value) and bool(value):
            messages.append(explanation if detail else label)
    return ("<br>" if detail else ", ").join(messages)


_METRICS = {
    "BF": ("Breathing frequency in breaths per minute.", "breaths/min"),
    "VT": ("Inspired tidal volume", "L"),
    "VTe": ("Expired tidal volume", "L"),
    "VE": ("Inspired minute ventilation", "L/min"),
    "VE_exp": ("Expired minute ventilation", "L/min"),
    "VT_minus_VTe": ("Inspired − expired volume", "L"),
    "VTe_VT": ("Expired / inspired volume", ""),
    "VT_Ti": (
        "Mean inspiratory flow (inspired tidal volume / inspiratory time)",
        "L/s",
    ),
    "Ti": ("Time from INSPI to EXPI.", "s"),
    "Te": ("Time from EXPI to the next INSPI.", "s"),
    "Ti_Ttot": ("Inspiratory duty cycle (Ti / Ttot)", ""),
    "Ttot": ("Cycle duration", "s"),
    "PetCO2": ("Maximum recorded PetCO₂ from EXPI to the next INSPI", "mmHg"),
    "SpO2": ("Median valid oxygen saturation during the cycle", "%"),
    "PIF": ("Peak inspiratory flow", "L/s"),
    "PEF": ("Peak expiratory flow", "L/s"),
    "dPes": (
        "Oesophageal pressure at INSPI minus its minimum during inspiration.",
        "cmH₂O",
    ),
    "PTPes": (
        "Inspiratory Pes area relative to a fixed reference at INSPI, "
        "without chest-wall recoil correction.",
        "cmH₂O·s",
    ),
    "dPdi": (
        "Maximum inspiratory transdiaphragmatic pressure minus its value at INSPI.",
        "cmH₂O",
    ),
    "dPga": ("Inspiratory Pga swing relative to its value at INSPI", "cmH₂O"),
    "dPga_corr": (
        "Inspiratory Pga swing relative to the inspiratory nadir",
        "cmH₂O",
    ),
    "dPga_exp": (
        "Expiratory Pga swing relative to the expiratory nadir",
        "cmH₂O",
    ),
    "PTPdi": (
        "Integral of transdiaphragmatic pressure above its value at INSPI, from INSPI to EXPI.",
        "cmH₂O·s",
    ),
    "PTPga": (
        "Integral of gastric pressure relative to its value at INSPI, from INSPI to EXPI.",
        "cmH₂O·s",
    ),
    "PTPga_corr": (
        "Integral of gastric pressure above its early inspiratory nadir, from that nadir to EXPI.",
        "cmH₂O·s",
    ),
    "PTPga_exp": (
        "Integral of gastric pressure above its early expiratory nadir, from that nadir to the next INSPI.",
        "cmH₂O·s",
    ),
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
    "Ppeak_minus_PEEP": ("Peak pressure above PEEP", "cmH₂O"),
    "Cstat": ("Static compliance", "L/cmH₂O"),
    "R": ("Airway resistance", "cmH₂O·s/L"),
    "MAP": ("Mean airway pressure", "cmH₂O"),
}

_VENTILATION = ("BF", "VT", "VTe", "VE", "VE_exp", "Ti", "Te", "Ti_Ttot", "VT_Ti")
_RATE_SUPPORT = {
    "BF": ("n_timed", "duration_s"),
    "VE": ("n_volume", "volume_duration_s"),
    "VE_exp": ("n_expired", "expired_duration_s"),
}
_PTP_HELP = "Each PTP rate and its mean per cycle use the same valid cycles."


def _metric_info(key):
    """Return (help, unit), treating unknown keys as recorded ratings."""
    return _METRICS.get(
        key, ("Recorded rating nearest INSPI, in the original scale and sign", "")
    )


def _metric_groups(ratings=()):
    return (
        ("Ventilation", _VENTILATION),
        ("Gas exchange", ("PetCO2", "SpO2")),
        ("Ratings", tuple(ratings)),
        (
            "Inspiratory effort",
            (
                "dPes",
                "dPdi",
                "dPga",
                "dPga_corr",
                "PTPes",
                "PTPdi",
                "PTPga",
                "PTPga_corr",
                "TTIdi",
            ),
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


def _metric_label(label, definition, unit, context):
    tooltip_id = f"metric-help-{context}-{label}"
    text = f"{definition.rstrip('.')}. Unit: {unit}." if unit else definition
    return _tooltip(label, text, tooltip_id)


def _tooltip(label, text, tooltip_id, badge=None):
    return html.Div(
        [
            html.Abbr(
                label, tabIndex=0, className=badge, **{"aria-describedby": tooltip_id}
            ),
            html.Div(text, id=tooltip_id, role="tooltip", className="metric-tooltip"),
        ],
        className="metric-label",
    )


def _cycle_group(label, row, keys):
    values = [
        html.Div(
            [
                html.Dt(_metric_label(key, *_metric_info(key), "cycle")),
                html.Dd([_metric_value(row, key), html.Small(_metric_info(key)[1])]),
            ],
            className="paired-metric" if key in ("VT", "VTe", "VE", "VE_exp") else "",
        )
        for key in keys
        if pd.notna(row.get(key)) and np.isfinite(row[key])
    ]
    return html.Div([html.H3(label), html.Dl(values)]) if values else None


def _pressure_references(data, block, number):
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
        if channel == "Pga":
            definitions += [
                (label, frame[channel].iloc[lo], lo, hi)
                for label, lo, hi in (
                    ("Pga · inspiratory nadir", ref["pga_nadir_index"], last),
                    (
                        "Pga · expiratory nadir",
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


def create_app(
    data, review_file, *, initial_filter="all", initial_block=None, desktop=False
):
    """Build a single-recording app with browser-local decisions and disk saves.

    With ``desktop``, the header offers to open another recording or the next
    one in the folder; both save the review first.
    """
    review_file = Path(review_file).resolve()
    data.load(review_file)  # Fail early on an incompatible saved review.
    app = Dash(
        __name__,
        assets_folder=str(Path(__file__).with_name("review_assets")),
        title="resp_metrics · Review",
    )
    first_block = data.blocks[0] if initial_block is None else initial_block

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
                        html.Img(
                            src=app.get_asset_url("mark.svg"),
                            alt="",
                            className="brand-mark",
                        ),
                        html.Div(
                            [
                                html.H1("resp_metrics"),
                                html.Div(data.source.name, className="source"),
                            ],
                        ),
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
                                    [
                                        (
                                            n,
                                            (
                                                f"{n} · {data.block_labels[n]}"
                                                if n in data.block_labels
                                                else str(n)
                                            ),
                                        )
                                        for n in data.blocks
                                    ],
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
                        *(
                            [
                                html.Button(
                                    "Open recording…",
                                    id="open-recording",
                                    title="Save this review and choose another recording",
                                ),
                                html.Button(
                                    "MIP and twitches",
                                    id="open-maneuvers",
                                    title="Save this review and measure MIP and "
                                    "twitches in this recording",
                                ),
                                html.Button(
                                    "Next recording",
                                    id="next-recording",
                                    title="Save this review and analyse the next "
                                    "recording in this folder with the same settings",
                                ),
                                dcc.Store(id="switch-recording"),
                                html.Div(id="switch-sink", hidden=True),
                            ]
                            if desktop
                            else []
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
                                    **{
                                        "aria-label": "Previous cycle",
                                        "aria-keyshortcuts": "ArrowLeft",
                                    },
                                ),
                                html.H2(id="cycle-title"),
                                html.Button(
                                    "›",
                                    id="next",
                                    **{
                                        "aria-label": "Next cycle",
                                        "aria-keyshortcuts": "ArrowRight",
                                    },
                                ),
                            ],
                            className="cycle-navigation",
                        ),
                        html.Span(id="cycle-timing", className="muted"),
                        html.Div(
                            [
                                html.Div(id="decision-status"),
                                html.Button(
                                    "Accept",
                                    id="accept-cycle",
                                    className="primary",
                                    title="Accept (A)",
                                    **{"aria-keyshortcuts": "A"},
                                ),
                                html.Details(
                                    [
                                        html.Summary(
                                            "Exclude",
                                            title="Exclude (E)",
                                            **{"aria-keyshortcuts": "E"},
                                        ),
                                        html.Div(
                                            [
                                                html.Label(
                                                    "Exclusion reason", htmlFor="reason"
                                                ),
                                                dcc.Input(
                                                    id="reason",
                                                    type="text",
                                                    maxLength=2000,
                                                ),
                                                html.Button(
                                                    "Confirm exclusion",
                                                    id="exclude-cycle",
                                                    className="exclude",
                                                ),
                                            ],
                                            className="exclusion-form",
                                        ),
                                    ],
                                    id="exclude-menu",
                                    className="exclude-menu",
                                ),
                                html.Button(
                                    "Return to pending",
                                    id="reset-cycle",
                                    className="text-button",
                                ),
                            ],
                            className="decision-actions",
                        ),
                    ],
                    className="cycle-heading",
                ),
            ],
            id="cycle-toolbar",
        )
        signal_panel = html.Section(
            [
                toolbar,
                html.Details(
                    [
                        html.Summary("Block overview · click flow to jump"),
                        html.Div(
                            [
                                html.Span("INSPI", className="overview-inspi"),
                                html.Span("EXPI", className="overview-expi"),
                                html.Span(
                                    "Selected cycle", className="overview-selected"
                                ),
                                html.Span("Unflagged", className="overview-unflagged"),
                                html.Span("Flagged", className="overview-flagged"),
                            ],
                            className="overview-key",
                        ),
                        dcc.Graph(id="overview", config={"displayModeBar": False}),
                    ],
                    className="disclosure block-overview",
                    open=True,
                ),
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
                    ],
                    id="cycle-details",
                ),
            ],
            className="panel signal-panel",
        )
        cycle_panel = html.Section(
            [
                html.Div(
                    [
                        html.H2("Cycle list"),
                    ],
                    className="section-heading",
                ),
                html.Div(id="cycle-table", className="cycle-table"),
            ],
            className="panel cycle-panel",
        )
        review_view = html.Div(
            [
                html.Div(
                    [
                        html.H2("Cycle review"),
                        html.Button("Export retained breaths (CSV)", id="export-csv"),
                        html.Button("Export mean cycle (CSV)", id="export-mean"),
                        html.Span(id="mean-message", className="note"),
                    ],
                    className="section-heading",
                ),
                html.Div(
                    [
                        html.Label("Cycles", htmlFor="cycle-filter"),
                        select(
                            "cycle-filter",
                            [
                                ("all", "All cycles"),
                                ("flagged", "Flagged only"),
                                ("excluded", "Excluded only"),
                                ("pending", "Pending only"),
                            ],
                            initial_filter,
                        ),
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
                        html.Span(id="cycle-count", className="muted", role="status"),
                    ],
                    className="review-filter",
                ),
                signal_panel,
                html.Aside(
                    cycle_panel,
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
                                    id="selection-count", className="selection-count"
                                ),
                            ]
                        ),
                        html.Button(
                            "Accept all pending",
                            id="accept-pending",
                            title="Accept all pending cycles in this block, including flagged cycles",
                        ),
                    ],
                    className="summary-heading",
                ),
                html.Div(id="summary", className="summary-groups"),
                html.Details(
                    [
                        html.Summary("Calculation notes"),
                        html.P(
                            "Pending cycles are retained until excluded. " + _PTP_HELP
                        ),
                    ],
                    className="disclosure",
                ),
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
        )
        return html.Div(
            [
                dcc.Store(id="review-state", data=data.load(review_file)),
                dcc.Store(id="cycle"),
                dcc.Download(id="csv-download"),
                dcc.Download(id="mean-download"),
                header,
                html.Main([review_view, summary_view], className="review-columns"),
                html.Div(id="save-status", role="status", className="save-status"),
            ],
            className="app-shell",
        )

    app.layout = layout

    @app.callback(
        Output("cycle-toolbar", "hidden"),
        Output("cycle-details", "hidden"),
        Output("review-sidebar", "hidden"),
        Input("trace-view", "value"),
    )
    def display_mode(view):
        mean = view == "mean"
        return mean, mean, mean

    @app.callback(
        Output("cycle", "data"),
        Output("channels", "options"),
        Output("channels", "value"),
        Input("block", "value"),
        State("cycle-filter", "value"),
        State("cycle-order", "value"),
        State("review-state", "data"),
    )
    def change_block(block, selection, order, state):
        first = next(queue(block, selection, order, state), None)
        return (
            first[1] if first is not None else None,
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
        Input("cycle-filter", "value"),
        State("block", "value"),
        State("cycle", "data"),
        State({"type": "choose-cycle", "index": ALL}, "id"),
        State("cycle-order", "value"),
        State("review-state", "data"),
        prevent_initial_call=True,
    )
    def navigate(
        _previous,
        _next,
        clicks,
        click,
        selection,
        block,
        number,
        button_ids,
        order,
        state,
    ):
        trigger = ctx.triggered_id
        cycles = data.result["cycles"][block]
        if isinstance(trigger, dict):
            clicked = [item["index"] for item in button_ids].index(trigger["index"])
            return trigger["index"] if clicks[clicked] else no_update
        numbers = [n for _, n, _, _ in queue(block, selection, order, state)]
        if trigger == "cycle-filter":
            return number if number in numbers else next(iter(numbers), None)
        if trigger == "overview":
            if not click:
                return no_update
            time = click["points"][0]["x"]
            match = cycles.loc[
                (cycles["t_inspi"] <= time)
                & (time < cycles["t_next_inspi"])
                & cycles["n_cycle"].isin(numbers)
            ]
            return int(match.iloc[0]["n_cycle"]) if not match.empty else no_update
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
        flagged = {
            int(row["n_cycle"]): reason
            for row in data.result["ventilatory"][block].to_dict("records")
            if (reason := _flag(row, detail=True))
        }
        return overview_figure(data, block, number, flagged=flagged)

    @app.callback(
        Output("signals", "figure"),
        Input("block", "value"),
        Input("cycle", "data"),
        Input("channels", "value"),
        Input("autoscale", "n_clicks"),
        Input("trace-view", "value"),
        Input("review-state", "data"),
    )
    def figures(block, number, channels, scale_clicks, view, state):
        number = (
            number
            if number is not None and cycle_key(block, number) in data.cycles
            else None
        )
        figure = (
            mean_cycle_figure(data, block, channels or [], state["decisions"])
            if view == "mean"
            else cycle_figure(data, block, number, channels or [])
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
    )
    def measurements(block, number):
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
            _cycle_group(label, row, keys)
            for label, keys in _metric_groups(data.ratings)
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
                    "Ppeak_minus_PEEP",
                    "Cstat",
                    "R",
                    "MAP",
                ),
            ),
        ]
        refs = _pressure_references(data, block, number)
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
                (
                    _tooltip(
                        flags,
                        _flag(row, detail=True).replace("<br>", " "),
                        "cycle-flag-help",
                        "quality-badge",
                    )
                    if flags
                    else None
                ),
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

    if desktop:

        @app.callback(
            Output("switch-recording", "data"),
            Output("save-status", "children", allow_duplicate=True),
            Input("open-recording", "n_clicks"),
            Input("next-recording", "n_clicks"),
            Input("open-maneuvers", "n_clicks"),
            State("review-state", "data"),
            prevent_initial_call=True,
        )
        def switch_recording(_open, _next, _maneuvers, state):
            try:
                data.save(review_file, state)
            except (ValueError, OSError) as exc:
                return no_update, f"Review not saved, recording kept open: {exc}"
            action = {
                "open-recording": "show_setup",
                "next-recording": "open_next",
                "open-maneuvers": "measure_maneuvers",
            }[ctx.triggered_id]
            return action, f"Review saved · {review_file.name}. Opening…"

        app.clientside_callback(
            """async (action) => {
                if (!action || !window.pywebview) return "";
                const result = await window.pywebview.api[action]();
                if (result && result.error) window.alert(result.error);
                return "";
            }""",
            Output("switch-sink", "children"),
            Input("switch-recording", "data"),
        )

    @app.callback(
        Output("review-state", "data"),
        Output("save-status", "children"),
        Output("cycle", "data", allow_duplicate=True),
        Input("accept-cycle", "n_clicks"),
        Input("accept-pending", "n_clicks"),
        Input("exclude-cycle", "n_clicks"),
        Input("reset-cycle", "n_clicks"),
        Input("save-review", "n_clicks"),
        Input("reload-review", "n_clicks"),
        State("block", "value"),
        State("cycle", "data"),
        State("reason", "value"),
        State("review-state", "data"),
        State("cycle-filter", "value"),
        State("cycle-order", "value"),
        prevent_initial_call=True,
    )
    def decisions(
        _accept,
        _accept_pending,
        _exclude,
        _reset,
        _save,
        _reload,
        block,
        number,
        reason,
        state,
        selection,
        order,
    ):
        trigger = ctx.triggered_id
        try:
            if trigger == "reload-review":
                return data.load(review_file), "Loaded the saved review.", no_update
            if trigger == "save-review":
                return (
                    data.save(review_file, state),
                    f"Review saved · {review_file.name}",
                    no_update,
                )
            if trigger == "accept-pending":
                pending = [
                    cycle_key(block, n)
                    for n in data.result["cycles"][block]["n_cycle"]
                    if cycle_key(block, n) not in state["decisions"]
                ]
                if not pending:
                    return no_update, "No pending cycles in this block.", no_update
                state = copy.deepcopy(state)
                timestamp = datetime.now(timezone.utc).isoformat()
                state["decisions"].update(
                    (key, dict(status="accepted", reason="", updated_utc=timestamp))
                    for key in pending
                )
                data.document(state["decisions"])
                selection_update = None if selection == "pending" else no_update
                return (
                    state,
                    f"Accepted {len(pending)} pending cycles in block {block}. Save to keep your decisions.",
                    selection_update,
                )
            if number is None:
                return no_update, "Choose a cycle first.", no_update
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
            following = no_update
            if selection == "flagged" and trigger in ("accept-cycle", "exclude-cycle"):
                flagged_cycles = [
                    n for _, n, _, _ in queue(block, selection, order, state)
                ]
                if number in flagged_cycles:
                    next_index = flagged_cycles.index(number) + 1
                    if next_index < len(flagged_cycles):
                        following = flagged_cycles[next_index]
            return (
                state,
                "Review updated in this tab. Save to keep your decisions.",
                following,
            )
        except (ValueError, OSError) as exc:
            return no_update, str(exc), no_update

    @app.callback(
        Output("summary", "children"),
        Output("selection-count", "children"),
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
        excluded = int(all_cycles["n_cycles"] - retained["n_cycles"])
        headers = ["Measure", "Retained"]
        if excluded:
            headers.append("All cycles")
        headers.append("Retained data")

        def render_rows(fields, common_count=False, common_duration=False):
            rows = []
            for key, base, unit, count, duration in fields:
                if key not in retained or pd.isna(all_cycles[key]):
                    continue
                coverage = [] if common_count else [f"{int(retained[count])} cycles"]
                if duration and not common_duration:
                    coverage.append(f"{_number(retained[duration], 1)} s")
                per_breath = base.startswith("PTP") and key.endswith("_mean")
                label = f"{base}_perbreath" if per_breath else key
                title = _metric_info(base)[0]
                if per_breath:
                    title = title.rstrip(".") + ". Mean per breath across valid cycles."
                elif key.endswith("_per_min") and base.startswith("PTP"):
                    title = (
                        title.rstrip(".")
                        + ". Sum over valid cycles divided by their total duration in minutes."
                    )
                elif key.endswith("_median"):
                    title = title.rstrip(".") + ". Median across valid cycles."
                elif key.endswith("_mean"):
                    title = title.rstrip(".") + ". Mean across valid cycles."
                rows.append(
                    html.Tr(
                        [
                            html.Td(
                                [
                                    _metric_label(label, title, unit, "block"),
                                    html.Small(unit),
                                ]
                            ),
                            html.Td(
                                _metric_value(retained, key), className="retained-value"
                            ),
                            *(
                                [
                                    html.Td(
                                        _metric_value(all_cycles, key),
                                        className="all-value",
                                    )
                                ]
                                if excluded
                                else []
                            ),
                            html.Td(" · ".join(coverage), className="muted"),
                        ],
                        className=("summary-secondary" if per_breath else ""),
                    )
                )
            return rows

        report = []
        for heading, metrics in _metric_groups(data.ratings):
            fields = []
            for base in metrics:
                unit = _metric_info(base)[1]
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
                    statistic = "_median" if base == "SpO2" else "_mean"
                    fields.append((base + statistic, base, unit, base + "_n", None))
            fields = [
                field
                for field in fields
                if field[0] in retained and not pd.isna(all_cycles[field[0]])
            ]
            if fields:
                counts = {int(retained[count]) for _, _, _, count, _ in fields}
                durations = {
                    float(retained[duration]) if duration else None
                    for _, _, _, _, duration in fields
                }
                shared_count = len(counts) == 1
                shared_duration = len(durations) == 1 and None not in durations
                support = [f"{next(iter(counts))} cycles"] if shared_count else []
                if shared_duration:
                    support.append(f"{_number(next(iter(durations)), 1)} s")
                report.append(
                    html.Tr(
                        html.Th(
                            (
                                [
                                    heading,
                                    html.Small(
                                        " · ".join(support), className="group-coverage"
                                    ),
                                ]
                                if support
                                else heading
                            ),
                            colSpan=len(headers),
                        ),
                        className="summary-group",
                    )
                )
                rows = render_rows(fields, shared_count, shared_duration)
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

    @app.callback(
        Output("mean-download", "data"),
        Output("mean-message", "children"),
        Input("export-mean", "n_clicks"),
        State("block", "value"),
        State("channels", "value"),
        State("review-state", "data"),
        prevent_initial_call=True,
    )
    def export_mean(_click, block, channels, state):
        table = mean_cycle_table(data, block, channels or [], state["decisions"])
        if table is None:
            return no_update, "No retained cycles or selected channels."
        pressure = data.parameters.get("pressure_col")
        if pressure:
            table = table.replace({"channel": {"Airway": pressure}})
        table.insert(0, "block", block)
        return (
            dcc.send_data_frame(
                table.to_csv,
                f"{data.source.stem}_mean_cycle_block{block}.csv",
                index=False,
            ),
            "",
        )

    return app


REVIEW_DIR = Path("output/reviews")


def default_review_file(data):
    """Return a review path unique to the source content and analysis settings."""
    return REVIEW_DIR / (
        f"{data.source.stem}-{data.source_sha256[:8]}-{data.fingerprint[:8]}"
        ".review.json"
    )


def main():
    """Launch an offline, loopback-only review of a recording or bundled demo."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="LabChart .txt or .adicht")
    parser.add_argument("--adichtion", help="Path to the adichtion executable")
    parser.add_argument("--demo", choices=["pressures", "spontaneous", "mechanical"])
    parser.add_argument(
        "--config",
        type=Path,
        action="append",
        default=[],
        help="JSON analysis options as used by resp-metrics-batch. Repeat to "
        "apply a common file then a per-recording file. Command-line options "
        "take precedence.",
    )
    parser.add_argument("--flow-col")
    parser.add_argument("--flow-unit")
    for channel in ("pressure", "volume", "pes", "pga", "pdi", "petco2", "spo2"):
        parser.add_argument(f"--{channel}-col")
    parser.add_argument(
        "--rating",
        action="append",
        default=[],
        metavar="NAME=CHANNEL",
        help="Recorded rating channel, such as a VAS, read at each INSPI. "
        "Repeat for several ratings.",
    )
    parser.add_argument("--vas-s-col", help=argparse.SUPPRESS)
    parser.add_argument("--vas-a-col", help=argparse.SUPPRESS)
    parser.add_argument("--pdi-max", type=float, help="Measured maximum Pdi (cmH₂O)")
    parser.add_argument("--pga-max", type=float, help="Measured maximum Pga (cmH₂O)")
    parser.add_argument("--mechanically-ventilated", action="store_true", default=None)
    parser.add_argument("--inspiratory-flow", choices=("positive", "negative"))
    parser.add_argument(
        "--insp-label", help="Comment marking inspiration onset (default INSPI)"
    )
    parser.add_argument(
        "--expi-label", help="Comment marking expiration onset (default EXPI)"
    )
    parser.add_argument("--block", nargs="+", type=int)
    parser.add_argument("--review-file", type=Path)
    parser.add_argument(
        "--review",
        choices=("none", "flagged", "all"),
        default="all",
        help="Report flags only, open flagged cycles when present, or open all cycles (default)",
    )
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
        if not source.exists():
            parser.error(
                "The demos read the example recordings of a repository checkout. "
                "Clone https://github.com/Neures-1158/resp_metrics and install it "
                "with `uv pip install -e .[review]`, or pass your own recording."
            )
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
    try:
        for path in args.config:
            options.update(read_options(path))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for key in (
        "flow_col",
        "flow_unit",
        "pressure_col",
        "volume_col",
        "pes_col",
        "pga_col",
        "pdi_col",
        "petco2_col",
        "spo2_col",
        "vas_s_col",
        "vas_a_col",
        "pdi_max",
        "pga_max",
        "block",
        "mechanically_ventilated",
        "insp_label",
        "expi_label",
    ):
        value = getattr(args, key)
        if value is not None:
            options[key] = value
    if args.inspiratory_flow is not None:
        options["inspiratory_flow_positive"] = args.inspiratory_flow == "positive"
    if args.rating:
        ratings = dict(options.get("rating_cols") or {})
        for item in args.rating:
            name, separator, channel = item.partition("=")
            if not separator or not name.strip() or not channel:
                parser.error(f"--rating expects NAME=CHANNEL, got {item!r}")
            ratings[name.strip()] = channel
        options["rating_cols"] = ratings
    options.setdefault("flow_col", "Flow")
    review_file = args.review_file
    try:
        data = ReviewData(source, adichtion=args.adichtion, **options)
        if review_file is None:
            review_file = default_review_file(data)
            legacy = REVIEW_DIR / f"{data.source.stem}.review.json"
            if legacy.exists() and not review_file.exists():
                print(
                    f"Earlier review found at {legacy}. "
                    "Pass it with --review-file to resume it."
                )
        parameters = data.result["analysis"]["parameters"]
        print(
            "Settings: "
            + ", ".join(
                f"{key}={value}"
                for key, value in parameters.items()
                if key.endswith(("_col", "_cols", "_label", "_unit", "_positive"))
                or key in ("mechanically_ventilated", "cycle_source", "flow_lowpass_hz")
                if value is not None
            )
        )
        for block, unit in data.result["analysis"]["units"].items():
            print(f"Block {block}: flow in {unit['used']} ({unit['source']})")
        for line in describe(data.result["analysis"]["diagnostics"]):
            print(f"Warning: {line}")
        if not data.cycles:
            counts = marker_counts(data.result["qc_summary"].values())
            raise ValueError(
                empty_reason(counts, parameters)
                + ". Check --insp-label and --expi-label."
            )
        flagged_blocks = []
        for block in data.blocks:
            cycles = data.result["ventilatory"][block]
            flagged = sum(bool(_flag(row)) for row in cycles.to_dict("records"))
            print(f"Block {block}: {flagged}/{len(cycles)} cycles flagged")
            if flagged:
                flagged_blocks.append(block)
        if args.review == "none":
            return
        if args.review == "flagged" and not flagged_blocks:
            print("No flagged cycles. Use --review all to inspect the recording.")
            return
        app = create_app(
            data,
            review_file,
            initial_filter=args.review,
            initial_block=flagged_blocks[0] if args.review == "flagged" else None,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Review file: {review_file.resolve()}")
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
