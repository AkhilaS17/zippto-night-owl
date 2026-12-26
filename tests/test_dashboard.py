import numpy as np
import pandas as pd
import pytest

from src.dashboard import (
    break_even_orders,
    control_city_scenario,
    duckdb_kpis,
    filter_orders,
    margin_waterfall_values,
    make_kpi_checks,
    pandas_kpis,
    sql_answer_kpis,
)


@pytest.fixture
def sample_orders():
    return pd.DataFrame(
        {
            "order_id": ["o1", "o2", "o3", "o4"],
            "customer_id": ["c1", "c1", "c2", "c3"],
            "city": ["Bengaluru", "Bengaluru", "Mumbai", "Mumbai"],
            "hour_band": ["00-04", "12-17", "00-04", "17-22"],
            "week_start": [
                pd.Timestamp("2026-09-28").date(),
                pd.Timestamp("2026-09-28").date(),
                pd.Timestamp("2026-10-05").date(),
                pd.Timestamp("2026-10-05").date(),
            ],
            "experiment_group": [
                "free_delivery",
                "free_delivery",
                "control",
                "Not assigned",
            ],
            "since_launch": [True, True, True, False],
            "is_night": [True, False, True, False],
            "gmv": [100.0, 200.0, 300.0, 400.0],
            "refund_amount": [0.0, 10.0, 20.0, 0.0],
            "margin_before_refunds": [-5.0, 20.0, -10.0, 30.0],
            "delivered_minutes": [30, 20, 40, 25],
            "promised_minutes": [35, 25, 35, 25],
        }
    )


def test_each_filter_and_empty_selection(sample_orders):
    all_values = {
        "cities": ["Bengaluru", "Mumbai"],
        "hour_bands": ["00-04", "12-17", "17-22"],
        "weeks": ["2026-09-28", "2026-10-05"],
        "experiment_groups": ["free_delivery", "control", "Not assigned"],
    }
    assert len(filter_orders(sample_orders, **all_values, period="All 16 weeks")) == 4
    assert len(
        filter_orders(
            sample_orders,
            **{**all_values, "cities": ["Bengaluru"]},
            period="All 16 weeks",
        )
    ) == 2
    assert len(
        filter_orders(
            sample_orders,
            **{**all_values, "hour_bands": ["12-17"]},
            period="All 16 weeks",
        )
    ) == 1
    assert len(
        filter_orders(
            sample_orders,
            **{**all_values, "weeks": ["2026-10-05"]},
            period="All 16 weeks",
        )
    ) == 2
    assert len(
        filter_orders(
            sample_orders,
            **{**all_values, "experiment_groups": ["control"]},
            period="All 16 weeks",
        )
    ) == 1
    assert filter_orders(
        sample_orders,
        **{**all_values, "cities": []},
        period="All 16 weeks",
    ).empty


def test_period_filter_and_gross_gmv_aov_identity(sample_orders):
    all_values = {
        "cities": ["Bengaluru", "Mumbai"],
        "hour_bands": ["00-04", "12-17", "17-22"],
        "weeks": ["2026-09-28", "2026-10-05"],
        "experiment_groups": ["free_delivery", "control", "Not assigned"],
    }
    cases = [
        filter_orders(sample_orders, **all_values, period="All 16 weeks"),
        filter_orders(sample_orders, **all_values, period="Since launch"),
        filter_orders(
            sample_orders,
            **{**all_values, "cities": ["Bengaluru"], "hour_bands": ["00-04"]},
            period="All 16 weeks",
        ),
        filter_orders(
            sample_orders,
            **{**all_values, "weeks": ["2026-10-05"], "experiment_groups": ["control"]},
            period="Since launch",
        ),
    ]
    assert [len(case) for case in cases[:2]] == [4, 3]
    for selected in cases:
        values = pandas_kpis(selected)
        if values["Orders"]:
            assert values["GMV"] / values["Orders"] == pytest.approx(values["AOV"])


def test_filter_rejects_unknown_period(sample_orders):
    with pytest.raises(ValueError, match="Unknown dashboard period"):
        filter_orders(
            sample_orders,
            ["Bengaluru"],
            ["00-04"],
            ["2026-09-28"],
            ["free_delivery"],
            "Last 8 weeks",
        )


def test_filtered_pandas_kpis_match_independent_duckdb(sample_orders):
    cases = [
        sample_orders,
        sample_orders.loc[sample_orders["city"].eq("Bengaluru")],
        sample_orders.loc[sample_orders["hour_band"].eq("00-04")],
        sample_orders.loc[sample_orders["week_start"].astype(str).eq("2026-10-05")],
        sample_orders.loc[sample_orders["experiment_group"].eq("control")],
        sample_orders.iloc[0:0],
    ]
    for case_number, selected in enumerate(cases):
        checks = make_kpi_checks(
            pandas_kpis(selected),
            duckdb_kpis(selected),
            "Filtered DuckDB",
        )
        assert checks["Match"].eq("PASS").all(), (
            f"filter case {case_number}: {checks.to_dict('records')}"
        )


def test_empty_selection_has_no_divide_by_zero_results(sample_orders):
    values = pandas_kpis(sample_orders.iloc[0:0])
    assert values["Orders"] == 0
    assert values["GMV"] == 0
    assert values["Net GMV"] == 0
    assert np.isnan(values["AOV"])
    assert np.isnan(values["Repeat rate"])
    assert np.isnan(values["On-time %"])


def test_sql_answers_are_combined_using_their_documented_denominators():
    answers = {
        1: pd.DataFrame({"delivered_orders": [100]}),
        2: pd.DataFrame({"net_gmv": [400.0, 600.0]}),
        3: pd.DataFrame({"total_orders": [100]}),
        4: pd.DataFrame(
            {
                "orders": [20, 80],
                "average_order_value_gmv": [100.0, 200.0],
            }
        ),
        5: pd.DataFrame({"orders": [20, 80], "on_time_pct": [50.0, 75.0]}),
        6: pd.DataFrame(
            {
                "orders": [20, 80],
                "margin_per_order_no_refunds": [-10.0, 20.0],
            }
        ),
        8: pd.DataFrame({"night_repeat_rate_pct": [85.0]}),
    }
    values = sql_answer_kpis(answers)
    assert values == {
        "Orders": 100.0,
        "GMV": 18000.0,
        "Net GMV": 1000.0,
        "AOV": 180.0,
        "Margin per order": 14.0,
        "Repeat rate": 85.0,
        "On-time %": 70.0,
    }


def test_control_city_scenario_uses_clean_city_names_and_full_city_cost():
    users = pd.DataFrame(
        {
            "customer_id": ["c1", "c2", "c3", "c4"],
            "city": ["blr", "Bengaluru", "Mumbai", "mumbai"],
            "experiment_group": ["control", "free_delivery", "control", "control"],
        }
    )
    orders = pd.DataFrame(
        {
            "order_id": ["o1", "o2"],
            "customer_id": ["c1", "c3"],
            "since_launch": [True, True],
            "is_night": [True, True],
            "core_margin": [50.0, 30.0],
            "refund_amount": [5.0, 0.0],
        }
    )
    store_nights = pd.DataFrame(
        {
            "city": ["Bengaluru", "Bengaluru", "Mumbai"],
            "store_night_cost": [100.0, 100.0, 100.0],
        }
    )
    scenario = control_city_scenario(orders, users, store_nights).set_index("city")
    assert set(scenario.index) == {"Bengaluru", "Mumbai"}
    assert scenario.loc["Bengaluru", "estimated_night_margin"] == -100.0
    assert scenario.loc["Mumbai", "estimated_night_margin"] == -70.0


def test_control_city_scenario_fails_if_a_city_has_no_control_users():
    users = pd.DataFrame(
        {
            "customer_id": ["c1"],
            "city": ["Mumbai"],
            "experiment_group": ["free_delivery"],
        }
    )
    with pytest.raises(ValueError, match="no assigned control users"):
        control_city_scenario(
            pd.DataFrame(
                columns=[
                    "order_id",
                    "customer_id",
                    "since_launch",
                    "is_night",
                    "core_margin",
                    "refund_amount",
                ]
            ),
            users,
            pd.DataFrame(columns=["city", "store_night_cost"]),
        )


@pytest.mark.parametrize(
    ("margin", "expected"),
    [(48.71, 48), (35.79, 65), (0.0, None), (-1.0, None)],
)
def test_break_even_orders(margin, expected):
    assert break_even_orders(margin, 2300.0) == expected


def test_margin_waterfall_reconciles_from_gmv_to_contribution_margin():
    orders = pd.DataFrame(
        {
            "gmv": [100.0],
            "discount": [10.0],
            "delivery_fee": [25.0],
            "rider_cost": [20.0],
            "night_store_cost_share": [5.0],
            "margin_before_refunds": [12.8],
        }
    )
    values = margin_waterfall_values(
        orders,
        {
            "gross_margin_on_goods": 0.22,
            "packaging_cost_per_order": 7.0,
        },
    )
    assert values["Gross GMV"] == 100.0
    assert sum(list(values.values())[:-1]) == pytest.approx(12.8)
    assert values["Contribution margin"] == pytest.approx(12.8)
