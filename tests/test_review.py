"""Scientific overlays, replay safety, and the actual Dash callback endpoints."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("dash")
pytest.importorskip("plotly")

from resp_metrics import effort_from_cycles  # noqa: E402
from resp_metrics.batch import compute_batch, read_options  # noqa: E402
from resp_metrics.review import create_app, main  # noqa: E402
from resp_metrics.review_data import ReviewData  # noqa: E402
from resp_metrics.review_plot import (  # noqa: E402
    autoscale_figure,
    cycle_figure,
    envelope_indices,
    overview_figure,
)

DATA = Path(__file__).resolve().parents[1] / "examples/data"


@pytest.fixture(scope="module")
def recording():
    return ReviewData(
        DATA / "labchart_file_pressures.example.txt",
        flow_col="flow",
        pressure_col="Pmo",
        pes_col="Pes",
        pga_col="Pga",
    )


def test_exact_pressure_references(effort_signal_df, effort_cycles_for_signal):
    details = {999: {}}
    metrics = effort_from_cycles(
        effort_signal_df, effort_cycles_for_signal, details=details
    )
    assert 999 not in details
    t = effort_signal_df["time_block"].to_numpy()
    for row in metrics.to_dict("records"):
        ref = details[row["n_cycle"]]
        window = slice(ref["inspi_index"], ref["expi_index"] + 1)
        drop = ref["Pes_baseline"] - effort_signal_df["Pes"].to_numpy()[window]
        assert row["Pes_ee"] == ref["Pes_baseline"]
        assert np.trapezoid(drop, t[window]) == pytest.approx(row["PTPes"])
    empty = effort_from_cycles(
        effort_signal_df.iloc[:0], effort_cycles_for_signal, details=details
    )
    assert empty.empty and details == {}


def test_review_roundtrip_and_conflicts(recording, tmp_path):
    path = tmp_path / "review.json"
    state = recording.load(path)
    state["decisions"]["1:7"] = {"status": "excluded", "reason": "swallow"}
    saved = recording.save(path, state)
    assert recording.load(path) == saved
    assert len(recording.selected(1, saved["decisions"])) == 43
    assert recording.summary(1, saved["decisions"]).iloc[1]["n_cycles"] == 43
    with pytest.raises(ValueError, match="changed"):
        recording.save(path, state)
    assert not list(tmp_path.glob("*.lock"))
    path.with_name(path.name + ".lock").touch()
    with pytest.raises(ValueError, match="in progress"):
        recording.save(path, saved)


def test_reject_incompatible_or_invalid_reviews(recording, tmp_path):
    path = tmp_path / "review.json"
    for decisions in (
        {"1:7": {"status": "excluded", "reason": ""}},
        {"1:7": {"status": "bad"}},
        {"999:7": {"status": "accepted"}},
    ):
        with pytest.raises(ValueError):
            recording.document(decisions)
    document = recording.document({})
    document["analysis_fingerprint"] = "different settings"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="does not match"):
        recording.load(path)
    path.write_text("{broken")
    with pytest.raises(ValueError, match="valid JSON"):
        recording.load(path)


def test_plot_windows_and_envelope(recording):
    fig = cycle_figure(recording, 1, 7, ["Flow", "Pes", "Pga", "Pdi"])
    ref = recording.details[1][7]
    pes_fill = [
        trace
        for trace in fig.data
        if trace.type == "scatter" and trace.fill == "tonexty"
    ][0]
    t = recording.frames[1]["time_block"].to_numpy()
    assert pes_fill.x[0] == t[ref["inspi_index"]]
    assert pes_fill.x[-1] == t[ref["expi_index"]]
    corrected = cycle_figure(recording, 1, 7, ["Pga"], "nadir")
    assert len([trace for trace in corrected.data if trace.fill == "tonexty"]) == 2
    assert cycle_figure(recording, 1, None, []).layout.annotations
    overview = overview_figure(
        recording,
        1,
        7,
        flagged={7: "Pdi at INSPI is below the quality threshold."},
    )
    assert "Pdi at INSPI" in overview.data[-1].customdata[0]
    inspirations = recording.result["cycles"][1]
    bands = [shape for shape in overview.layout.shapes if shape.type == "rect"]
    assert [(shape.x0, shape.x1) for shape in bands[:-1]] == list(
        zip(inspirations["t_inspi"], inspirations["t_expi"], strict=True)
    )
    selected = recording.cycles["1:7"]
    assert (bands[-1].x0, bands[-1].x1) == (
        selected["t_inspi"],
        selected["t_next_inspi"],
    )
    quality = [shape for shape in overview.layout.shapes if shape.y0 == 0.05]
    assert len(quality) == len(inspirations)
    assert [(shape.x0, shape.x1) for shape in quality if shape.line.width == 5] == [
        (selected["t_inspi"], selected["t_next_inspi"])
    ]
    values = np.zeros(50000)
    values[173] = 100
    values[228] = -100
    values[350] = np.nan
    indices = envelope_indices(values)
    assert {0, 173, 228, 350, 49999}.issubset(set(indices))
    assert len(indices) <= 1800


def invoke(app, output, inputs, state=None, changed=None):
    """Exercise Dash's serialization and callback context through HTTP."""
    key = next(key for key in app.callback_map if output in key)
    callback = app.callback_map[key]
    outputs = callback["output"]
    if isinstance(outputs, list):
        outputs = [
            {"id": out.component_id, "property": out.component_property}
            for out in outputs
        ]
    else:
        outputs = {"id": outputs.component_id, "property": outputs.component_property}
    payload = dict(
        output=key,
        outputs=outputs,
        inputs=[dict(id=k, property=p, value=v) for k, p, v in inputs],
        state=[dict(id=k, property=p, value=v) for k, p, v in (state or [])],
        changedPropIds=[changed or f"{inputs[0][0]}.{inputs[0][1]}"],
    )
    response = app.server.test_client().post("/_dash-update-component", json=payload)
    assert response.status_code == 200, response.data.decode()[:1000]
    return response.json["response"]


def test_dash_selection_save_reload_export(recording, tmp_path, monkeypatch):
    path = tmp_path / "review.json"
    app = create_app(recording, path)
    client = app.server.test_client()
    assert client.get("/").status_code == 200
    assert client.get("/_dash-layout").status_code == 200
    assert client.get("/assets/review.css").status_code == 200
    changed = invoke(
        app,
        "channels.options",
        [("block", "value", 1)],
        [
            ("cycle-filter", "value", "all"),
            ("cycle-order", "value", "time"),
            ("review-state", "data", recording.load(path)),
        ],
    )
    assert changed["cycle"]["data"] == 1
    state = recording.load(path)
    buttons = [
        (k, "n_clicks", 1)
        for k in (
            "accept-cycle",
            "accept-pending",
            "exclude-cycle",
            "reset-cycle",
            "save-review",
            "reload-review",
        )
    ]

    def decision(trigger, reason="swallow", selection="all"):
        return invoke(
            app,
            "review-state.data",
            buttons,
            [
                ("block", "value", 1),
                ("cycle", "data", 7),
                ("reason", "value", reason),
                ("review-state", "data", state),
                ("cycle-filter", "value", selection),
                ("cycle-order", "value", "time"),
            ],
            trigger + ".n_clicks",
        )

    assert (
        "requires a reason" in decision("exclude-cycle", "")["save-status"]["children"]
    )
    with monkeypatch.context() as patch:
        patch.setattr(
            "resp_metrics.review._flag",
            lambda row: "Suspect" if row["n_cycle"] in (7, 9) else "",
        )
        result = decision("exclude-cycle", selection="flagged")
        assert result["cycle"]["data"] == 9
        state["decisions"]["1:9"] = {"status": "accepted"}
        assert decision("accept-cycle", selection="flagged")["cycle"]["data"] == 9
        del state["decisions"]["1:9"]
        rejected = decision("exclude-cycle", "", selection="flagged")
        assert "cycle" not in rejected
    state = result["review-state"]["data"]
    assert state["decisions"]["1:7"]["status"] == "excluded"
    bulk = decision("accept-pending", selection="flagged")["review-state"]["data"]
    assert bulk["decisions"]["1:7"] == state["decisions"]["1:7"]
    assert len(bulk["decisions"]) == len(recording.result["cycles"][1])
    assert all(
        item["status"] == "accepted"
        for key, item in bulk["decisions"].items()
        if key != "1:7"
    )
    summary = invoke(
        app,
        "summary.children",
        [
            ("review-state", "data", state),
            ("block", "value", 1),
        ],
    )
    assert "1 excluded" in summary["selection-count"]["children"]
    table = invoke(
        app,
        "cycle-table.children",
        [
            ("block", "value", 1),
            ("cycle-filter", "value", "excluded"),
            ("cycle-order", "value", "VT"),
            ("review-state", "data", state),
            ("cycle", "data", 7),
        ],
    )
    assert table["cycle-count"]["children"] == "1 shown"
    state = decision("save-review")["review-state"]["data"]
    assert path.exists()
    assert decision("reload-review")["review-state"]["data"] == state
    exported = invoke(
        app,
        "csv-download.data",
        [("export-csv", "n_clicks", 1)],
        [("block", "value", 1), ("review-state", "data", state)],
    )
    assert "reviewed_block1.csv" in exported["csv-download"]["data"]["filename"]
    figures = invoke(
        app,
        "signals.figure",
        [
            ("block", "value", 1),
            ("cycle", "data", 7),
            ("channels", "value", ["Flow", "Pes", "Pga", "Pdi"]),
            ("autoscale", "n_clicks", 0),
            ("trace-view", "value", "cycle"),
            ("review-state", "data", state),
        ],
    )
    assert figures["signals"]["figure"]["data"]
    measures = invoke(
        app,
        "measurements.children",
        [
            ("block", "value", 1),
            ("cycle", "data", 7),
        ],
    )
    assert measures["measurements"]["children"]
    details = json.dumps(
        measures["measurement-details"]["children"], ensure_ascii=False
    )
    assert "Pressure references" in details and "36.696–40.244" in details
    display = invoke(
        app,
        "reason.value",
        [("block", "value", 1), ("cycle", "data", 7), ("review-state", "data", state)],
    )
    assert display["reason"]["value"] == "swallow"
    state = decision("accept-cycle")["review-state"]["data"]
    assert state["decisions"]["1:7"]["status"] == "accepted"
    state = decision("reset-cycle")["review-state"]["data"]
    assert "1:7" not in state["decisions"]


@pytest.mark.parametrize(
    "filename,options",
    [
        ("labchart_file_vs.example.txt", dict(flow_col="Flow")),
        (
            "labchart_file.example.txt",
            dict(
                flow_col="Flow",
                flow_unit="L/min",
                pressure_col="Pressure",
                mechanically_ventilated=True,
            ),
        ),
    ],
)
def test_other_recordings(filename, options, tmp_path):
    data = ReviewData(DATA / filename, block=1, **options)
    assert cycle_figure(data, 1, 1, data.channels[1]).data
    assert (
        create_app(data, tmp_path / "review.json")
        .server.test_client()
        .get("/_dash-layout")
        .status_code
        == 200
    )


def test_navigation_callback(recording, tmp_path):
    app = create_app(recording, tmp_path / "review.json")
    pattern = '{"index":["ALL"],"type":"choose-cycle"}'
    inputs = [
        ("previous", "n_clicks", 1),
        ("next", "n_clicks", 1),
        (pattern, "n_clicks", [0, 1]),
        ("overview", "clickData", {"points": [{"x": 37.0}]}),
        ("cycle-filter", "value", "all"),
    ]
    state = [
        ("block", "value", 1),
        ("cycle", "data", 1),
        (
            pattern,
            "id",
            [
                {"index": 1, "type": "choose-cycle"},
                {"index": 7, "type": "choose-cycle"},
            ],
        ),
    ]
    state.extend(
        [
            ("cycle-order", "value", "time"),
            ("review-state", "data", {"decisions": {}}),
        ]
    )
    assert (
        invoke(app, "cycle.data@", inputs, state, "next.n_clicks")["cycle"]["data"] == 2
    )
    assert (
        invoke(app, "cycle.data@", inputs, state, "previous.n_clicks")["cycle"]["data"]
        == 1
    )
    assert (
        invoke(app, "cycle.data@", inputs, state, "overview.clickData")["cycle"]["data"]
        == 7
    )
    clicked = '{"index":7,"type":"choose-cycle"}.n_clicks'
    assert invoke(app, "cycle.data@", inputs, state, clicked)["cycle"]["data"] == 7
    inputs[4] = ("cycle-filter", "value", "flagged")
    flagged = recording.result["ventilatory"][1].index[
        recording.result["ventilatory"][1]["pes_artifact"].fillna(False).astype(bool)
    ]
    expected = (
        int(recording.result["ventilatory"][1].loc[flagged[0], "n_cycle"])
        if len(flagged)
        else None
    )
    filtered = invoke(app, "cycle.data@", inputs, state, "cycle-filter.value")
    assert filtered["cycle"]["data"] == expected
    inputs[4] = ("cycle-filter", "value", "excluded")
    state[4] = (
        "review-state",
        "data",
        {"decisions": {"1:1": {"status": "excluded"}, "1:7": {"status": "excluded"}}},
    )
    assert (
        invoke(app, "cycle.data@", inputs, state, "next.n_clicks")["cycle"]["data"] == 7
    )


def test_autoscale_restores_full_time_window(recording):
    figure = cycle_figure(recording, 1, 7, ["Flow", "Pes", "Pga"])
    expected_window = tuple(figure.layout.xaxis.range)
    scaled = autoscale_figure(figure, 1)
    for axis in ("xaxis", "xaxis2", "xaxis3"):
        assert tuple(scaled.layout[axis].range) == expected_window
        assert scaled.layout[axis].autorange is False
        assert scaled.layout[axis].uirevision == "time-1"
    assert all(
        scaled.layout[key].autorange is False for key in ("yaxis", "yaxis2", "yaxis3")
    )
    frame = recording.frames[1]
    pes = frame.loc[frame["time_block"].between(*expected_window), "Pes"]
    assert scaled.layout.yaxis2.range[0] < pes.min()
    assert scaled.layout.yaxis2.range[1] > pes.max()
    assert scaled.layout.yaxis2.uirevision == "amplitude-1"


@pytest.mark.parametrize("view", ["cycle", "mean"])
def test_autoscale_callback_resets_both_axes_on_every_click(recording, tmp_path, view):
    app = create_app(recording, tmp_path / "review.json")
    inputs = [
        ("block", "value", 1),
        ("cycle", "data", 7),
        ("channels", "value", ["Flow", "Pes"]),
        ("autoscale", "n_clicks", 0),
        ("trace-view", "value", view),
        ("review-state", "data", recording.load(tmp_path / "review.json")),
    ]
    initial = invoke(app, "signals.figure", inputs)["signals"]["figure"]["layout"]
    for clicks in (1, 2):
        inputs[3] = ("autoscale", "n_clicks", clicks)
        scaled = invoke(app, "signals.figure", inputs, changed="autoscale.n_clicks")[
            "signals"
        ]["figure"]["layout"]
        for axis in ("xaxis", "xaxis2"):
            assert scaled[axis]["range"] == initial[axis]["range"]
            assert scaled[axis]["uirevision"] == f"time-{clicks}"
            assert scaled[axis]["autorange"] is False
        for axis in ("yaxis", "yaxis2"):
            assert scaled[axis]["uirevision"] == f"amplitude-{clicks}"
            assert scaled[axis]["range"][0] < scaled[axis]["range"][1]


def test_channel_order_is_stable_when_toggled(recording):
    figure = cycle_figure(recording, 1, 7, ["Pdi", "Pes", "Pga", "Airway", "Flow"])
    for trace in (trace for trace in figure.data if trace.type == "scattergl"):
        assert trace.hovertemplate.count("%{x:") == 1
        assert ("L/s" if trace.name == "Flow" else "cmH₂O") in trace.hovertemplate
        assert trace.hovertemplate.endswith("<extra></extra>")
    names = [trace.name for trace in figure.data if trace.type == "scattergl"]
    assert names == ["Flow", "Pmo", "Pes", "Pga", "Pdi"]


def test_review_cli_accepts_custom_marker_labels(monkeypatch, tmp_path, capsys):
    source = tmp_path / "custom.txt"
    text = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "data"
        / "labchart_file_vs.example.txt"
    ).read_text()
    source.write_text(text.replace("INSPI", "INSP").replace("EXPI", "EXP"))
    argv = ["resp-metrics-review", str(source), "--review", "none"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit):
        main()
    error = capsys.readouterr().err
    assert "No complete cycle: read 0 'INSPI' and 0 'EXPI' markers" in error
    assert "--insp-label" in error
    monkeypatch.setattr(
        "sys.argv", argv + ["--insp-label", "INSP", "--expi-label", "EXP"]
    )
    main()
    assert "/11 cycles flagged" in capsys.readouterr().out


def test_review_cli_reuses_batch_configuration(monkeypatch, tmp_path, capsys):
    data_dir = Path(__file__).resolve().parents[1] / "examples" / "data"
    source = tmp_path / "custom.txt"
    source.write_text(
        (data_dir / "labchart_file_vs.example.txt").read_text().replace("INSPI", "I")
    )
    common = tmp_path / "common.json"
    common.write_text(json.dumps(dict(flow_col="Flow", insp_label="WRONG")))
    specific = tmp_path / "specific.json"
    specific.write_text(json.dumps(dict(insp_label="I", pressure_col="Pressure")))
    created = []
    monkeypatch.setattr(
        "resp_metrics.review.create_app",
        lambda data, review_file, **_: created.append((data, review_file))
        or SimpleNamespace(run=lambda **_: None),
    )
    review_file = tmp_path / "review.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "resp-metrics-review",
            str(source),
            "--config",
            str(common),
            "--config",
            str(specific),
            "--inspiratory-flow",
            "negative",
            "--review-file",
            str(review_file),
        ],
    )
    main()
    ((data, _),) = created
    parameters = data.result["analysis"]["parameters"]
    assert parameters["insp_label"] == "I"
    assert parameters["pressure_col"] == "Pressure"
    assert parameters["inspiratory_flow_positive"] is False
    assert "insp_label=I" in capsys.readouterr().out

    # A review saved from Dash replays in a batch using the same option files.
    state = data.load(review_file)
    state["decisions"]["1:1"] = dict(status="excluded", reason="artefact")
    data.save(review_file, state)
    records = pd.DataFrame(
        [
            dict(
                source=str(source),
                participant="P",
                session="S",
                options_file=str(specific),
                review_file=str(review_file),
            )
        ]
    )
    batch = compute_batch(
        records,
        options=dict(read_options(common), inspiratory_flow_positive=False),
        output_dir=tmp_path / "out",
    )
    log = batch["log"].iloc[0]
    assert log["status"] == "success", log["error"]
    assert (log["n_total"], log["n_excluded"]) == (11, 1)


def test_review_cli_default_paths_separate_sources_and_settings(
    monkeypatch, tmp_path, capsys
):
    text = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "data"
        / "labchart_file_vs.example.txt"
    ).read_text()
    first, second = tmp_path / "a" / "session.txt", tmp_path / "b" / "session.txt"
    for path, content in (
        (first, text),
        (second, text.replace("TopValue=\t2.56", "TopValue=\t2.57")),
    ):
        path.parent.mkdir()
        path.write_text(content)
    monkeypatch.chdir(tmp_path)
    opened = []
    monkeypatch.setattr(
        "resp_metrics.review.create_app",
        lambda data, review_file, **_: opened.append(review_file)
        or SimpleNamespace(run=lambda **_: None),
    )

    def launch(*args):
        monkeypatch.setattr("sys.argv", ["resp-metrics-review", *map(str, args)])
        main()
        return opened[-1]

    default = launch(first)
    assert default.parent == Path("output/reviews")
    assert default.name.startswith("session-") and default.suffix == ".json"
    assert launch(first) == default
    assert launch(second) != default
    assert launch(first, "--pressure-col", "Pressure") != default
    explicit = tmp_path / "chosen.review.json"
    assert launch(first, "--review-file", explicit) == explicit

    legacy = Path("output/reviews/session.review.json")
    legacy.parent.mkdir(parents=True)
    legacy.write_text("{}")
    capsys.readouterr()
    launch(first)
    assert "Earlier review found at output/reviews/session.review.json" in (
        capsys.readouterr().out
    )


def test_review_shows_named_ratings_from_config_and_cli(monkeypatch, tmp_path, capsys):
    from .test_workflows import RATINGS

    source = tmp_path / "ratings.txt"
    source.write_text(RATINGS)
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(dict(flow_col="Flow", rating_cols=dict(intensity="VAS S")))
    )
    created = []
    monkeypatch.setattr(
        "resp_metrics.review.create_app",
        lambda data, review_file, **_: created.append(data)
        or SimpleNamespace(run=lambda **_: None),
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "resp-metrics-review",
            str(source),
            "--config",
            str(config),
            "--rating",
            "unpleasantness=VAS A",
            "--review-file",
            str(tmp_path / "review.json"),
        ],
    )
    main()
    (data,) = created
    assert data.ratings == ["intensity", "unpleasantness"]
    assert "rating_cols={'intensity': 'VAS S', 'unpleasantness': 'VAS A'}" in (
        capsys.readouterr().out
    )
    app = create_app(data, tmp_path / "review.json")
    state = data.load(tmp_path / "review.json")
    summary = invoke(
        app,
        "summary.children",
        [("review-state", "data", state), ("block", "value", 1)],
    )
    text = json.dumps(summary)
    assert "Ratings" in text and "intensity_mean" in text
    assert "unpleasantness_mean" in text
    monkeypatch.setattr(
        "sys.argv", ["resp-metrics-review", str(source), "--rating", "broken"]
    )
    with pytest.raises(SystemExit):
        main()
    assert "--rating expects NAME=CHANNEL" in capsys.readouterr().err


def test_review_cli_rejects_unknown_configuration_keys(monkeypatch, tmp_path, capsys):
    config = tmp_path / "config.json"
    config.write_text(json.dumps(dict(flow_column="Flow")))
    monkeypatch.setattr(
        "sys.argv",
        ["resp-metrics-review", "--demo", "spontaneous", "--config", str(config)],
    )
    with pytest.raises(SystemExit):
        main()
    assert "unknown analysis options ['flow_column']" in capsys.readouterr().err


def test_review_orders_repo_metrics_and_accepts_tti_maxima(monkeypatch, tmp_path):
    apps = []
    monkeypatch.setattr(
        "resp_metrics.review.Dash.run", lambda app, **_: apps.append(app)
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "resp-metrics-review",
            "--demo",
            "pressures",
            "--pdi-max",
            "100",
            "--pga-max",
            "120",
            "--review-file",
            str(tmp_path / "review.json"),
        ],
    )
    main()
    (app,) = apps
    inputs = [
        ("block", "value", 1),
        ("cycle", "data", 7),
    ]
    data = invoke(app, "measurements.children", inputs)

    def labels(node, kind):
        if isinstance(node, list):
            return [value for part in node for value in labels(part, kind)]
        if isinstance(node, dict):
            children = node["props"].get("children")
            return [children] if node["type"] == kind else labels(children, kind)
        return []

    names = labels(data["measurements"]["children"], "Abbr")
    assert names == [
        "BF",
        "VT",
        "VTe",
        "VE",
        "VE_exp",
        "Ti",
        "Te",
        "Ti_Ttot",
        "VT_Ti",
        "dPes",
        "dPdi",
        "dPga",
        "dPga_corr",
        "PTPes",
        "PTPdi",
        "PTPga",
        "PTPga_corr",
        "TTIdi",
        "dPga_exp",
        "PTPga_exp",
        "TTIabd",
    ]
    report = invoke(
        app,
        "summary.children",
        [("review-state", "data", {"decisions": {}}), inputs[0]],
    )["summary"]["children"][0]
    names = labels(report, "Abbr")
    assert names == [
        "BF",
        "VT_mean",
        "VTe_mean",
        "VE",
        "VE_exp",
        "Ti_mean",
        "Te_mean",
        "Ti_Ttot_mean",
        "VT_Ti_mean",
        "dPes_mean",
        "dPdi_mean",
        "dPga_mean",
        "dPga_corr_mean",
        "PTPes_per_min",
        "PTPes_perbreath",
        "PTPdi_per_min",
        "PTPdi_perbreath",
        "PTPga_per_min",
        "PTPga_perbreath",
        "PTPga_corr_per_min",
        "PTPga_corr_perbreath",
        "TTIdi_mean",
        "dPga_exp_mean",
        "PTPga_exp_per_min",
        "PTPga_exp_perbreath",
        "TTIabd_mean",
    ]


def test_mean_view_and_new_summary_callback(recording, tmp_path):
    app = create_app(recording, tmp_path / "review.json")
    state = recording.load(tmp_path / "review.json")
    state["decisions"]["1:7"] = {"status": "excluded", "reason": "test"}
    response = invoke(
        app,
        "signals.figure",
        [
            ("block", "value", 1),
            ("cycle", "data", 7),
            ("channels", "value", ["Flow", "Pes"]),
            ("autoscale", "n_clicks", 0),
            ("trace-view", "value", "mean"),
            ("review-state", "data", state),
        ],
        changed="trace-view.value",
    )
    assert response["signals"]["figure"]["layout"]["uirevision"] == "mean-1"
    summary = invoke(
        app,
        "summary.children",
        [
            ("review-state", "data", state),
            ("block", "value", 1),
        ],
    )
    groups = json.dumps(summary["summary"]["children"])
    assert "PTPes_per_min" in groups and "PTPes_perbreath" in groups
    assert "PTPga_exp_per_min" in groups and "PTPga_exp_perbreath" in groups
    assert '"children": "TTIdi_mean"' not in groups
    assert "43 cycles" in groups
    mode = invoke(
        app,
        "review-sidebar.hidden",
        [("trace-view", "value", "mean")],
    )
    assert mode["review-sidebar"]["hidden"] and mode["cycle-toolbar"]["hidden"]
    layout = app.server.test_client().get("/_dash-layout").json

    def ids(node):
        if isinstance(node, list):
            return [item for child in node for item in ids(child)]
        if isinstance(node, dict):
            props = node.get("props", {})
            own = [props["id"]] if isinstance(props.get("id"), str) else []
            return own + ids(props.get("children", []))
        return []

    present = set(ids(layout))
    for callback in app.callback_map.values():
        outputs = callback["output"]
        for output in outputs if isinstance(outputs, list) else [outputs]:
            assert output.component_id in present


@pytest.mark.parametrize(
    ("mode", "flagged", "expected_filter"),
    [
        ("none", True, None),
        ("flagged", False, None),
        ("flagged", True, "flagged"),
        ("all", False, "all"),
    ],
)
def test_terminal_review_modes(
    recording, tmp_path, monkeypatch, capsys, mode, flagged, expected_filter
):
    monkeypatch.setattr(
        "resp_metrics.review.ReviewData", lambda *args, **kwargs: recording
    )
    monkeypatch.setattr(
        "resp_metrics.review._flag",
        lambda row: "Suspect" if flagged and row["n_cycle"] == 7 else "",
    )
    apps = []
    monkeypatch.setattr(
        "resp_metrics.review.Dash.run", lambda app, **kwargs: apps.append(app)
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "resp-metrics-review",
            str(recording.source),
            "--review",
            mode,
            "--review-file",
            str(tmp_path / "review.json"),
        ],
    )
    main()
    assert f"Block 1: {int(flagged)}/44 cycles flagged" in capsys.readouterr().out
    if expected_filter is None:
        assert not apps
    else:
        layout = apps[0].server.test_client().get("/_dash-layout").get_json()

        def find_filter(node):
            if isinstance(node, dict):
                props = node.get("props", {})
                if props.get("id") == "cycle-filter":
                    return props["value"]
                return find_filter(props.get("children"))
            if isinstance(node, list):
                return next(
                    (
                        value
                        for child in node
                        if (value := find_filter(child)) is not None
                    ),
                    None,
                )
            return None

        assert find_filter(layout) == expected_filter


def test_mean_cycle_export_uses_retained_cycles(recording):
    from resp_metrics.review_plot import mean_cycle_table

    data = recording
    block = data.blocks[0]
    table = mean_cycle_table(data, block, ["Flow", "Airway"], {})
    assert set(table["channel"]) == {"Flow", "Airway"}
    assert set(table["phase"]) == {"inspiration", "expiration"}
    assert {"mean", "std", "phase_fraction"} <= set(table.columns)
    assert mean_cycle_table(data, block, [], {}) is None
    app = create_app(data, Path("unused.review.json"))
    assert "export-mean" in str(app.layout())


def test_block_menu_names_blocks_by_their_first_comment():
    import pandas as pd

    from resp_metrics.review_data import block_labels

    class Fake:
        comments = pd.DataFrame(
            {"block": [1, 1, 2, 2], "Comment": ["INSPI", "vs", "e_40_1", "EXPI"]}
        )

    assert block_labels(Fake, ("INSPI", "EXPI")) == {1: "vs", 2: "e_40_1"}


def test_without_a_selected_cycle_the_whole_block_is_shown(recording):
    from resp_metrics.review_plot import cycle_figure

    block = recording.blocks[0]
    figure = cycle_figure(recording, block, None, ["Flow", "Pes"])
    assert [trace.name for trace in figure.data] == ["Flow", "Pes"]
    assert figure.data[0].x[-1] > 1
