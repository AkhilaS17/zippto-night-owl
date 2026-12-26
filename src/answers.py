"""Run the 12 DuckDB answers and independently cross-check them with pandas."""

import json
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
SQL_DIR = ROOT / "sql"
REPORT_PATH = ROOT / "reports" / "answers.md"
LAUNCH_TIME = pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
QUESTIONS = {
    1: "How many delivered orders are there after cleaning (all 16 weeks)?",
    2: "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
    3: "What share of orders since launch are night orders (%)?",
    4: "What is the average order value (GMV) of night orders and of day orders since launch?",
    5: "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?",
    6: "What is the contribution margin per order for night and for day orders since launch?",
    7: "Which city has the most negative contribution margin per night order?",
    8: "What is the night repeat rate for customers with at least one night order since launch?",
    9: "What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?",
    10: "How many duplicate order rows did you remove?",
    11: "How many raw rows have timestamps stamped in UTC?",
    12: "How many night orders per assigned user did free delivery and control place since launch, and what is the % lift?",
}
ASSUMPTIONS = {
    1: "Use the cleaned delivered-only table across the full observation period.",
    2: "Use delivered parent orders since launch; net GMV is gmv minus the positive refund_amount linked to the parent; rank descending.",
    3: "Night is local IST hour 00–03; denominator is all delivered orders since launch.",
    4: "AOV uses gross gmv as asked, not GMV net of refunds; only delivered orders since launch.",
    5: "Denominator is all delivered orders in each period; an order is on time only when delivered_minutes <= promised_minutes.",
    6: "Main result follows the cost sheet and does not subtract refunds; sensitivity subtracts the full linked refund amount. The full fixed cost covers every night-enabled store and every calendar night from launch through the final order date.",
    7: "Rank city-level night contribution margin per night order under the main cost-sheet treatment; city store cost includes every night-enabled store-night.",
    8: "Repeat customers are those with at least two delivered night orders; the denominator is customers with one or more.",
    9: "Refund rate is positive linked refund_amount divided by gross gmv of delivered parent orders in the same night/day period.",
    10: "Count extra raw rows beyond the first row for each order_id, after the strict duplicate agreement validation.",
    11: "Count raw orders.csv timestamps whose original text ends in Z; no cleaned-data filter is applied.",
    12: "Divide by all assigned users in each group, including users with zero delivered night orders; lift is (free/control - 1) × 100.",
}


def load_pandas_inputs() -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    dict,
]:
    orders = pd.read_parquet(PROCESSED_DIR / "orders_clean.parquet")
    raw_orders = pd.read_csv(RAW_DIR / "orders.csv", dtype=str, keep_default_na=False)
    assignments = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    rider_costs = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    return orders, raw_orders, assignments, stores, rider_costs, cost_sheet


def pandas_answers() -> dict[int, pd.DataFrame]:
    (
        orders,
        raw_orders,
        assignments,
        stores,
        rider_costs,
        cost_sheet,
    ) = load_pandas_inputs()
    local_hour = orders["created_at_ist"].dt.hour
    since_launch = orders["created_at_ist"].ge(LAUNCH_TIME)
    launch_orders = orders.loc[since_launch].copy()
    launch_hours = local_hour.loc[since_launch]
    launch_orders["local_hour"] = launch_hours
    launch_orders["period"] = np.where(launch_hours.lt(4), "Night", "Day")

    answers: dict[int, pd.DataFrame] = {}
    answers[1] = pd.DataFrame({"delivered_orders": [len(orders)]})

    city_net = (
        launch_orders.assign(net_gmv=launch_orders["gmv"] - launch_orders["refund_amount"])
        .groupby("city", as_index=False)["net_gmv"]
        .sum()
    )
    city_net["city_rank"] = city_net["net_gmv"].rank(
        ascending=False, method="dense"
    ).astype(int)
    answers[2] = city_net.sort_values(["city_rank", "city"]).reset_index(drop=True)[
        ["city", "net_gmv", "city_rank"]
    ]

    night_count = int(launch_hours.lt(4).sum())
    answers[3] = pd.DataFrame(
        {
            "night_orders": [night_count],
            "total_orders": [len(launch_orders)],
            "night_order_share_pct": [100.0 * night_count / len(launch_orders)],
        }
    )

    answers[4] = (
        launch_orders.groupby("period")
        .agg(orders=("order_id", "size"), average_order_value_gmv=("gmv", "mean"))
        .reset_index()
    )
    answers[4]["_sort"] = answers[4]["period"].map({"Night": 1, "Day": 2})
    answers[4] = answers[4].sort_values("_sort").drop(columns="_sort").reset_index(drop=True)

    on_time = launch_orders.assign(
        is_on_time=launch_orders["delivered_minutes"].le(
            launch_orders["promised_minutes"]
        )
    )
    answers[5] = (
        on_time.groupby("period")
        .agg(orders=("order_id", "size"), on_time_pct=("is_on_time", lambda s: 100.0 * s.mean()))
        .reset_index()
    )
    answers[5]["_sort"] = answers[5]["period"].map({"Night": 1, "Day": 2})
    answers[5] = answers[5].sort_values("_sort").drop(columns="_sort").reset_index(drop=True)

    calendar = pd.date_range(
        start=LAUNCH_TIME.date(),
        end=orders["created_at_ist"].dt.date.max(),
        freq="D",
    )
    stores["night_enabled"] = (
        stores["night_enabled"].astype(str).str.strip().str.casefold().map(
            {"true": True, "false": False}
        )
    )
    enabled_stores = stores.loc[stores["night_enabled"]]
    total_store_cost = (
        len(enabled_stores)
        * len(calendar)
        * float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    )
    rider_by_hour = rider_costs.set_index("hour")["rider_cost_per_order"]
    launch_orders["rider_cost"] = launch_orders["local_hour"].map(rider_by_hour)
    launch_orders["core_margin"] = (
        float(cost_sheet["gross_margin_on_goods"])
        * (launch_orders["gmv"] - launch_orders["discount"])
        + launch_orders["delivery_fee"]
        - launch_orders["rider_cost"]
        - float(cost_sheet["packaging_cost_per_order"])
    )
    margin_rows = []
    for period in ("Night", "Day"):
        group = launch_orders.loc[launch_orders["period"].eq(period)]
        store_cost = total_store_cost if period == "Night" else 0.0
        main_total = float(group["core_margin"].sum() - store_cost)
        refund_total = main_total - float(group["refund_amount"].sum())
        margin_rows.append(
            {
                "period": period,
                "orders": int(len(group)),
                "gmv": float(group["gmv"].sum()),
                "refunds": float(group["refund_amount"].sum()),
                "night_store_cost": store_cost,
                "margin_per_order_no_refunds": main_total / len(group),
                "margin_per_order_with_refunds": refund_total / len(group),
            }
        )
    answers[6] = pd.DataFrame(margin_rows)

    city_store_cost = (
        enabled_stores.groupby("city").size()
        * len(calendar)
        * float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    )
    night = launch_orders.loc[launch_orders["period"].eq("Night")].copy()
    night["core_margin"] = (
        float(cost_sheet["gross_margin_on_goods"])
        * (night["gmv"] - night["discount"])
        + night["delivery_fee"]
        - night["local_hour"].map(rider_by_hour)
        - float(cost_sheet["packaging_cost_per_order"])
    )
    night_city = night.groupby("city").agg(
        night_orders=("order_id", "size"),
        core_margin=("core_margin", "sum"),
        refunds=("refund_amount", "sum"),
    )
    night_city["city_store_cost"] = city_store_cost
    night_city["margin_per_night_order_no_refunds"] = (
        night_city["core_margin"] - night_city["city_store_cost"]
    ) / night_city["night_orders"]
    night_city["margin_per_night_order_with_refunds"] = (
        night_city["core_margin"]
        - night_city["refunds"]
        - night_city["city_store_cost"]
    ) / night_city["night_orders"]
    worst_city = night_city.reset_index().sort_values(
        ["margin_per_night_order_no_refunds", "city"]
    )
    answers[7] = worst_city.head(1)[
        [
            "city",
            "night_orders",
            "city_store_cost",
            "margin_per_night_order_no_refunds",
            "margin_per_night_order_with_refunds",
        ]
    ].reset_index(drop=True)

    customer_night_counts = night.groupby("customer_id").size()
    answers[8] = pd.DataFrame(
        {
            "customers_with_night_orders": [len(customer_night_counts)],
            "repeat_night_customers": [int(customer_night_counts.ge(2).sum())],
            "night_repeat_rate_pct": [
                100.0 * customer_night_counts.ge(2).mean()
            ],
        }
    )

    answers[9] = (
        launch_orders.groupby("period")
        .agg(
            gmv=("gmv", "sum"),
            refunded_gmv=("refund_amount", "sum"),
        )
        .reset_index()
    )
    answers[9]["refund_rate_pct"] = (
        100.0 * answers[9]["refunded_gmv"] / answers[9]["gmv"]
    )
    answers[9]["_sort"] = answers[9]["period"].map({"Night": 1, "Day": 2})
    answers[9] = answers[9].sort_values("_sort").drop(columns="_sort").reset_index(drop=True)

    answers[10] = pd.DataFrame(
        {"duplicate_rows_removed": [int(raw_orders["order_id"].duplicated().sum())]}
    )
    answers[11] = pd.DataFrame(
        {
            "raw_utc_timestamp_rows": [
                int(raw_orders["created_at"].str.endswith("Z").sum())
            ]
        }
    )

    night_orders_per_user = night.groupby("customer_id").size().rename("night_orders")
    assigned = assignments[["customer_id", "experiment_group"]].merge(
        night_orders_per_user,
        how="left",
        left_on="customer_id",
        right_index=True,
    )
    assigned["night_orders"] = assigned["night_orders"].fillna(0)
    group_means = assigned.groupby("experiment_group").agg(
        assigned_users=("customer_id", "size"),
        night_orders=("night_orders", "sum"),
        night_orders_per_assigned_user=("night_orders", "mean"),
    )
    free = group_means.loc["free_delivery"]
    control = group_means.loc["control"]
    answers[12] = pd.DataFrame(
        {
            "free_delivery_orders_per_user": [free["night_orders_per_assigned_user"]],
            "control_orders_per_user": [control["night_orders_per_assigned_user"]],
            "percent_lift": [
                100.0
                * (free["night_orders_per_assigned_user"] / control["night_orders_per_assigned_user"] - 1)
            ],
            "free_delivery_assigned_users": [int(free["assigned_users"])],
            "control_assigned_users": [int(control["assigned_users"])],
        }
    )
    return answers


def run_sql_answers() -> dict[int, pd.DataFrame]:
    answers = {}
    connection = duckdb.connect(database=":memory:")
    try:
        for number in QUESTIONS:
            candidates = list(SQL_DIR.glob(f"q{number:02d}_*.sql"))
            if len(candidates) != 1:
                raise FileNotFoundError(
                    f"Expected one SQL file for question {number}; found {len(candidates)}"
                )
            answers[number] = connection.execute(
                candidates[0].read_text(encoding="utf-8")
            ).fetchdf()
    finally:
        connection.close()
    return answers


def frames_match(sql_frame: pd.DataFrame, pandas_frame: pd.DataFrame) -> bool:
    if list(sql_frame.columns) != list(pandas_frame.columns):
        return False
    if sql_frame.shape != pandas_frame.shape:
        return False
    for column in sql_frame.columns:
        left = sql_frame[column].reset_index(drop=True)
        right = pandas_frame[column].reset_index(drop=True)
        if pd.api.types.is_numeric_dtype(left) and pd.api.types.is_numeric_dtype(right):
            if not np.allclose(
                left.astype(float),
                right.astype(float),
                rtol=1e-9,
                atol=1e-8,
                equal_nan=True,
            ):
                return False
        elif left.astype(str).tolist() != right.astype(str).tolist():
            return False
    return True


def format_answer(number: int, frame: pd.DataFrame) -> str:
    def amount(value: float) -> str:
        return f"₹{value:,.2f}"

    def percent(value: float) -> str:
        return f"{value:,.2f}%"

    if number == 1:
        return f"{int(frame.iloc[0]['delivered_orders']):,} delivered orders"
    if number == 2:
        return "; ".join(
            f"{int(row.city_rank)}. {row.city}: {amount(row.net_gmv)}"
            for row in frame.itertuples(index=False)
        )
    if number == 3:
        row = frame.iloc[0]
        return (
            f"{percent(row.night_order_share_pct)} "
            f"({int(row.night_orders):,} / {int(row.total_orders):,})"
        )
    if number == 4:
        return "; ".join(
            f"{row.period}: {amount(row.average_order_value_gmv)} "
            f"(n={int(row.orders):,})"
            for row in frame.itertuples(index=False)
        )
    if number == 5:
        return "; ".join(
            f"{row.period}: {percent(row.on_time_pct)} (n={int(row.orders):,})"
            for row in frame.itertuples(index=False)
        )
    if number == 6:
        return "; ".join(
            f"{row.period}: {amount(row.margin_per_order_no_refunds)} main; "
            f"{amount(row.margin_per_order_with_refunds)} with refunds deducted "
            f"(n={int(row.orders):,})"
            for row in frame.itertuples(index=False)
        )
    if number == 7:
        row = frame.iloc[0]
        return (
            f"{row.city}: {amount(row.margin_per_night_order_no_refunds)} "
            f"per night order before refunds; "
            f"{amount(row.margin_per_night_order_with_refunds)} after refunds"
        )
    if number == 8:
        row = frame.iloc[0]
        return (
            f"{percent(row.night_repeat_rate_pct)} "
            f"({int(row.repeat_night_customers):,} / "
            f"{int(row.customers_with_night_orders):,} customers)"
        )
    if number == 9:
        return "; ".join(
            f"{row.period}: {percent(row.refund_rate_pct)}"
            for row in frame.itertuples(index=False)
        )
    if number == 10:
        return f"{int(frame.iloc[0]['duplicate_rows_removed']):,} duplicate rows"
    if number == 11:
        return f"{int(frame.iloc[0]['raw_utc_timestamp_rows']):,} raw UTC-stamped rows"
    row = frame.iloc[0]
    return (
        f"Free: {row.free_delivery_orders_per_user:.4f} "
        f"(n={int(row.free_delivery_assigned_users):,}); "
        f"control: {row.control_orders_per_user:.4f} "
        f"(n={int(row.control_assigned_users):,}) night orders per assigned user; "
        f"lift: {percent(row.percent_lift)}"
    )


def write_report(
    sql_answers: dict[int, pd.DataFrame],
    pandas_results: dict[int, pd.DataFrame],
) -> list[bool]:
    matches = {
        number: frames_match(sql_answers[number], pandas_results[number])
        for number in QUESTIONS
    }
    summary_rows = []
    for number in QUESTIONS:
        summary_rows.append(
            {
                "Q": number,
                "Question": QUESTIONS[number],
                "Answer": format_answer(number, sql_answers[number]),
                "SQL vs pandas": "PASS" if matches[number] else "FAIL",
            }
        )

    sections = [
        "# Stage 4 — The 12 Business Questions",
        "Answers use the cleaned delivered-order table unless the question explicitly asks for raw rows. "
        "All SQL was executed with DuckDB; a separate pandas calculation was compared result-by-result.",
        "## Answer and cross-check table",
        markdown_table(pd.DataFrame(summary_rows)),
    ]
    for number in QUESTIONS:
        query_path = next(SQL_DIR.glob(f"q{number:02d}_*.sql"))
        query = query_path.read_text(encoding="utf-8").strip()
        sections.extend(
            [
                f"## Q{number}: {QUESTIONS[number]}",
                f"**Answer:** {format_answer(number, sql_answers[number])}",
                f"**Assumption:** {ASSUMPTIONS[number]}",
                f"**SQL file:** `{query_path.relative_to(ROOT)}`",
                "```sql\n" + query + "\n```",
            ]
        )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    return [matches[number] for number in QUESTIONS]


def markdown_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No rows._"

    def show(value: object) -> str:
        if pd.isna(value):
            return "—"
        return str(value).replace("|", r"\|").replace("\n", " ")

    headers = [str(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(show(value) for value in row) + " |")
    return "\n".join(lines)


def main() -> None:
    previous_directory = Path.cwd()
    os.chdir(ROOT)
    try:
        sql_results = run_sql_answers()
        pandas_results = pandas_answers()
        matches = write_report(sql_results, pandas_results)
        print(f"Wrote {REPORT_PATH.relative_to(ROOT)}")
        for number in QUESTIONS:
            answer = format_answer(number, sql_results[number]).replace("₹", "INR ")
            print(
                f"Q{number:02d} {'PASS' if matches[number - 1] else 'FAIL'}: "
                f"{answer}"
            )
        if not all(matches):
            raise AssertionError("One or more DuckDB answers do not match pandas")
    finally:
        os.chdir(previous_directory)


if __name__ == "__main__":
    main()
