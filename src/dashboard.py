"""Prepare reproducible data and calculations for the Streamlit dashboard."""

import math
import os
from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.answers import ROOT, run_sql_answers
from src.cleaning import (
    PARQUET_PATH,
    RAW_DIR,
    clean_orders,
    standardize_city,
    validate_cleaned_orders,
)
from src.experiment import (
    DASHBOARD_METRICS_PATH,
    DASHBOARD_WEEKLY_PATH,
    ExperimentResult,
    analyze_experiment,
    write_dashboard_summaries,
)
from src.unit_economics import EconomicsResult, build_economics


@dataclass
class DashboardData:
    orders: pd.DataFrame
    cleaning_audit: dict[str, int]
    economics: EconomicsResult
    experiment: ExperimentResult
    sql_answers: dict[int, pd.DataFrame]
    assigned_users: pd.DataFrame


@dataclass
class DashboardExperimentData:
    metrics: pd.DataFrame
    weekly: pd.DataFrame


KPI_NAMES = [
    "Orders",
    "GMV",
    "AOV",
    "Margin per order",
    "Repeat rate",
    "On-time %",
]
KPI_CHECK_NAMES = [*KPI_NAMES, "Net GMV"]


def filter_orders(
    orders: pd.DataFrame,
    cities: list[str],
    hour_bands: list[str],
    weeks: list[str],
    experiment_groups: list[str],
    period: str = "All 16 weeks",
) -> pd.DataFrame:
    if period not in ("Since launch", "All 16 weeks"):
        raise ValueError(f"Unknown dashboard period: {period}")
    week_values = orders["week_start"].astype(str)
    mask = (
        orders["city"].isin(cities)
        & orders["hour_band"].astype(str).isin(hour_bands)
        & week_values.isin(weeks)
        & orders["experiment_group"].isin(experiment_groups)
    )
    if period == "Since launch":
        mask &= orders["since_launch"]
    return orders.loc[mask].copy()


def pandas_kpis(orders: pd.DataFrame) -> dict[str, float]:
    night = orders.loc[orders["is_night"]]
    night_customer_counts = night.groupby("customer_id").size()
    repeat_rate = (
        100.0 * night_customer_counts.ge(2).mean()
        if not night_customer_counts.empty
        else np.nan
    )
    return {
        "Orders": float(len(orders)),
        "GMV": float(orders["gmv"].sum()),
        "Net GMV": float((orders["gmv"] - orders["refund_amount"]).sum()),
        "AOV": (
            float(orders["gmv"].sum() / len(orders))
            if not orders.empty
            else np.nan
        ),
        "Margin per order": (
            float(orders["margin_before_refunds"].mean())
            if not orders.empty
            else np.nan
        ),
        "Repeat rate": float(repeat_rate),
        "On-time %": (
            100.0
            * float(
                orders["delivered_minutes"]
                .le(orders["promised_minutes"])
                .mean()
            )
            if not orders.empty
            else np.nan
        ),
    }


def duckdb_kpis(orders: pd.DataFrame) -> dict[str, float]:
    connection = duckdb.connect(database=":memory:")
    try:
        connection.register("dashboard_orders", orders)
        result = connection.execute(
            """
            WITH night_customer_counts AS (
                SELECT customer_id, COUNT(*) AS night_orders
                FROM dashboard_orders
                WHERE is_night
                GROUP BY customer_id
            )
            SELECT
                (SELECT COUNT(*) FROM dashboard_orders) AS orders,
                COALESCE((SELECT SUM(gmv) FROM dashboard_orders), 0.0) AS gmv,
                COALESCE(
                    (SELECT SUM(gmv - refund_amount) FROM dashboard_orders), 0.0
                ) AS net_gmv,
                (SELECT SUM(gmv) / NULLIF(COUNT(*), 0) FROM dashboard_orders) AS aov,
                (SELECT AVG(margin_before_refunds) FROM dashboard_orders) AS margin_per_order,
                (
                    SELECT 100.0 * COUNT(*) FILTER (WHERE night_orders >= 2)
                        / NULLIF(COUNT(*), 0)
                    FROM night_customer_counts
                ) AS repeat_rate,
                (
                    SELECT 100.0 * COUNT(*) FILTER (
                        WHERE delivered_minutes <= promised_minutes
                    ) / NULLIF(COUNT(*), 0)
                    FROM dashboard_orders
                ) AS on_time
            """
        ).fetchone()
    finally:
        connection.close()

    return {
        name: float(value) if value is not None else np.nan
        for name, value in zip(
            [
                "Orders",
                "GMV",
                "Net GMV",
                "AOV",
                "Margin per order",
                "Repeat rate",
                "On-time %",
            ],
            result,
        )
    }


def sql_answer_kpis(sql_answers: dict[int, pd.DataFrame]) -> dict[str, float]:
    q2 = sql_answers[2]
    q4 = sql_answers[4]
    q5 = sql_answers[5]
    q6 = sql_answers[6]
    q8 = sql_answers[8].iloc[0]
    margin_orders = q6["orders"].sum()
    on_time_orders = q5["orders"].sum()
    total_orders = float(sql_answers[3].iloc[0]["total_orders"])
    gross_gmv = float((q4["average_order_value_gmv"] * q4["orders"]).sum())
    return {
        "Orders": total_orders,
        "GMV": gross_gmv,
        "Net GMV": float(q2["net_gmv"].sum()),
        "AOV": gross_gmv / total_orders,
        "Margin per order": float(
            (q6["margin_per_order_no_refunds"] * q6["orders"]).sum()
            / margin_orders
        ),
        "Repeat rate": float(q8["night_repeat_rate_pct"]),
        "On-time %": float(
            (q5["on_time_pct"] * q5["orders"]).sum() / on_time_orders
        ),
    }


def make_kpi_checks(
    actual: dict[str, float],
    expected: dict[str, float],
    reference: str,
) -> pd.DataFrame:
    rows = []
    for name in KPI_CHECK_NAMES:
        actual_value = actual[name]
        expected_value = expected[name]
        matches = (
            (np.isnan(actual_value) and np.isnan(expected_value))
            or np.isclose(actual_value, expected_value, rtol=1e-9, atol=1e-8)
        )
        rows.append(
            {
                "KPI": name,
                "Dashboard (pandas)": actual_value,
                reference: expected_value,
                "Match": "PASS" if matches else "FAIL",
            }
        )
    return pd.DataFrame(rows)


def control_city_scenario(
    orders: pd.DataFrame,
    assigned_users: pd.DataFrame,
    store_nights: pd.DataFrame,
) -> pd.DataFrame:
    users = assigned_users.copy()
    users["city"] = standardize_city(users["city"].astype(str), "customers.csv")
    all_users_by_city = users.groupby("city").size().rename("assigned_users")
    control = users.loc[users["experiment_group"].eq("control")].copy()
    control_by_city = control.groupby("city").size().rename("control_users")
    if control_by_city.empty or set(all_users_by_city.index) - set(control_by_city.index):
        raise ValueError("A city has no assigned control users for the scenario estimate")

    night_orders = orders.loc[orders["is_night"]]
    control_orders = night_orders.drop(columns=["city"], errors="ignore").merge(
        control[["customer_id", "city"]],
        on="customer_id",
        how="inner",
        validate="many_to_one",
    )
    per_control_user = control_orders.groupby("city").agg(
        control_night_orders=("order_id", "size"),
        control_core_margin=("core_margin", "sum"),
        control_refunds=("refund_amount", "sum"),
    )
    per_control_user = per_control_user.join(control_by_city).fillna(0.0)
    city_cost = store_nights.groupby("city")["store_night_cost"].sum()
    scenario = pd.DataFrame({"assigned_users": all_users_by_city}).join(
        per_control_user, how="left"
    )
    scenario["control_users"] = scenario["control_users"].fillna(0)
    for column in ("control_night_orders", "control_core_margin", "control_refunds"):
        scenario[column] = scenario[column].fillna(0.0)
    scenario["estimated_night_orders"] = (
        scenario["control_night_orders"]
        / scenario["control_users"]
        * scenario["assigned_users"]
    )
    scenario["estimated_margin_before_store_cost"] = (
        scenario["control_core_margin"]
        / scenario["control_users"]
        * scenario["assigned_users"]
    )
    scenario["estimated_refunds"] = (
        scenario["control_refunds"]
        / scenario["control_users"]
        * scenario["assigned_users"]
    )
    scenario["night_store_cost"] = city_cost.reindex(scenario.index, fill_value=0.0)
    scenario["estimated_night_margin"] = (
        scenario["estimated_margin_before_store_cost"] - scenario["night_store_cost"]
    )
    scenario["estimated_night_margin_after_refunds"] = (
        scenario["estimated_night_margin"] - scenario["estimated_refunds"]
    )
    return scenario.reset_index(names="city")


def load_dashboard_data() -> DashboardData:
    required = [
        "orders.csv",
        "customers.csv",
        "stores.csv",
        "riders.csv",
        "experiment_assignment.csv",
        "cost_sheet.json",
        "cost_rider_by_hour.csv",
    ]
    missing = [name for name in required if not (RAW_DIR / name).is_file()]
    if missing:
        raise FileNotFoundError(
            "The dashboard requires these tracked data/raw files: "
            + ", ".join(missing)
        )

    cleaning = clean_orders()
    validate_cleaned_orders(cleaning)
    PARQUET_PATH.parent.mkdir(parents=True, exist_ok=True)
    cleaning.orders.to_parquet(PARQUET_PATH, index=False)

    economics = build_economics()
    experiment = load_experiment_summary()
    previous_directory = Path.cwd()
    try:
        os.chdir(ROOT)
        sql_answers = run_sql_answers()
    finally:
        os.chdir(previous_directory)

    assignments = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    orders = economics.orders.copy()
    orders["experiment_group"] = (
        orders["customer_id"]
        .map(assignments.set_index("customer_id")["experiment_group"])
        .fillna("Not assigned")
    )
    customers = pd.read_csv(RAW_DIR / "customers.csv")
    assigned_users = assignments.merge(
        customers[["customer_id", "city"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    if assigned_users["city"].isna().any():
        raise ValueError("An assigned experiment user has no customer city")
    assigned_users["city"] = standardize_city(
        assigned_users["city"].astype(str), "customers.csv"
    )
    return DashboardData(
        orders=orders,
        cleaning_audit=cleaning.audit,
        economics=economics,
        experiment=experiment,
        sql_answers=sql_answers,
        assigned_users=assigned_users[["customer_id", "city", "experiment_group"]],
    )


def load_experiment_summary() -> DashboardExperimentData:
    if DASHBOARD_METRICS_PATH.is_file() and DASHBOARD_WEEKLY_PATH.is_file():
        metrics = pd.read_csv(DASHBOARD_METRICS_PATH)
        weekly = pd.read_csv(DASHBOARD_WEEKLY_PATH)
        weekly["week_start"] = pd.to_datetime(
            weekly["week_start"], format="%Y-%m-%d", errors="raise"
        ).dt.date
        return DashboardExperimentData(metrics=metrics, weekly=weekly)

    experiment: ExperimentResult = analyze_experiment()
    write_dashboard_summaries(experiment)
    return DashboardExperimentData(
        metrics=experiment.metrics,
        weekly=experiment.weekly,
    )


def break_even_orders(pre_store_margin: float, store_night_cost: float) -> int | None:
    if not np.isfinite(pre_store_margin) or pre_store_margin <= 0:
        return None
    return math.ceil(store_night_cost / pre_store_margin)


def margin_waterfall_values(
    orders: pd.DataFrame,
    cost_sheet: dict[str, float | str],
) -> dict[str, float]:
    gmv = float(orders["gmv"].sum())
    discount = float(orders["discount"].sum())
    margin_rate = float(cost_sheet["gross_margin_on_goods"])
    values = {
        "Gross GMV": gmv,
        "Discounts": -discount,
        "Cost of goods sold": -(gmv - discount) * (1.0 - margin_rate),
        "Delivery fees": float(orders["delivery_fee"].sum()),
        "Rider costs": -float(orders["rider_cost"].sum()),
        "Packaging": -len(orders) * float(cost_sheet["packaging_cost_per_order"]),
        "Night store cost": -float(orders["night_store_cost_share"].sum()),
    }
    if not np.isclose(
        sum(values.values()),
        float(orders["margin_before_refunds"].sum()),
        rtol=1e-9,
        atol=1e-6,
    ):
        raise AssertionError("Waterfall components do not reconcile to contribution margin")
    values["Contribution margin"] = float(orders["margin_before_refunds"].sum())
    return values
