from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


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
    assert app.selectbox(key="filter_period").value == "Since launch"
    assert app.selectbox(key="filter_period").options == [
        "Since launch",
        "All 16 weeks",
    ]
    assert any("All seven unfiltered since-launch measures match" in item.value for item in app.success)

    app.selectbox(key="filter_period").set_value("All 16 weeks").run()
    assert not app.exception
    assert app.selectbox(key="filter_period").value == "All 16 weeks"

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
