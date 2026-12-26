import base64
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.io as pio
import pytest
from streamlit.testing.v1 import AppTest

from src.cleaning import LAUNCH_TIME


ROOT = Path(__file__).resolve().parents[1]


def plotly_numeric_values(values):
    if isinstance(values, dict):
        return np.frombuffer(
            base64.b64decode(values["bdata"]),
            dtype=values["dtype"],
        )
    return np.asarray(values, dtype=float)


def test_dashboard_tabs_filters_empty_states_and_reset():
    app = AppTest.from_file(str(ROOT / "app" / "app.py"), default_timeout=240).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Overview",
        "Unit Economics",
        "Experiment",
        "Drill-down",
        "Data Quality",
    ]
    assert len(app.get("plotly_chart")) >= 8
    weekly_chart = pio.from_json(app.get("plotly_chart")[0].proto.spec)
    assert weekly_chart.layout.yaxis.rangemode == "tozero"
    assert weekly_chart.layout.yaxis2.rangemode == "tozero"
    assert (
        weekly_chart.layout.yaxis2.title.text == "Gross GMV (₹ crore)"
    )
    assert weekly_chart.data[1].name == "Gross GMV"
    assert any("GMV is shown in crore rupees" in item.value for item in app.caption)
    orders = pd.read_parquet(ROOT / "data" / "processed" / "orders_clean.parquet")
    since_launch_gmv = orders.loc[
        orders["created_at_ist"].ge(LAUNCH_TIME), "gmv"
    ].sum()
    displayed_since_launch_gmv = (
        plotly_numeric_values(weekly_chart.data[1].y).sum() * 10_000_000
    )
    assert displayed_since_launch_gmv == pytest.approx(since_launch_gmv, abs=0.01)
    assert app.selectbox(key="filter_period").value == "Since launch"
    assert app.selectbox(key="filter_period").options == [
        "Since launch",
        "All 16 weeks",
    ]
    assert any("All seven unfiltered since-launch measures match" in item.value for item in app.success)

    app.selectbox(key="filter_period").set_value("All 16 weeks").run()
    assert not app.exception
    assert app.selectbox(key="filter_period").value == "All 16 weeks"
    all_weeks_chart = pio.from_json(app.get("plotly_chart")[0].proto.spec)
    displayed_all_weeks_gmv = (
        plotly_numeric_values(all_weeks_chart.data[1].y).sum() * 10_000_000
    )
    assert displayed_all_weeks_gmv == pytest.approx(orders["gmv"].sum(), abs=0.01)

    filter_keys = [
        "filter_city",
        "filter_hour_band",
        "filter_week",
        "filter_experiment_group",
    ]
    for key in filter_keys:
        app.button(key="reset_filters").click().run()
        app.multiselect(key=key).set_value([]).run()
        assert not app.exception, (key, [item.value for item in app.exception])
        assert any(
            "No rows match the selected filters" in item.value for item in app.info
        ), key

    app.button(key="reset_filters").click().run()
    assert not app.exception
    assert all(widget.value for widget in app.multiselect)
    assert app.selectbox(key="filter_period").value == "Since launch"
