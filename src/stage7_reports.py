"""Generate the Stage 7 management report, one-page memo, and PDF exports."""

import html
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepInFrame,
    Paragraph,
    PageBreak,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.answers import (
    ASSUMPTIONS,
    QUESTIONS,
    SQL_DIR,
    format_answer,
    frames_match,
    pandas_answers,
    run_sql_answers,
)
from src.cleaning import (
    PARQUET_PATH,
    PROCESSED_DIR,
    RAW_DIR,
    clean_orders,
    standardize_city,
    validate_cleaned_orders,
)
from src.dashboard import control_city_scenario
from src.experiment import (
    BOOTSTRAP_ITERATIONS,
    CONFIDENCE_LEVEL,
    CONTROL_GROUP,
    PERMUTATION_ITERATIONS,
    analyze_experiment,
    render_metric_table,
)
from src.unit_economics import build_economics


REPORT_PATH = ROOT / "reports" / "report.md"
MEMO_PATH = ROOT / "reports" / "cfo_memo.md"
REPORT_PDF_PATH = ROOT / "reports" / "report.pdf"
MEMO_PDF_PATH = ROOT / "reports" / "cfo_memo.pdf"
AI_LOG_PATH = ROOT / "AI_LOG.md"


def money(value: float) -> str:
    numeric = float(value)
    sign = "−" if numeric < 0 else ""
    return f"{sign}₹{abs(numeric):,.2f}"


def fmt_number(value: float, decimals: int = 2) -> str:
    return f"{float(value):,.{decimals}f}"


def p_value(value: float) -> str:
    return f"{float(value):.4g}"


def whole_order_break_even(store_night_cost: float, order_margin: float) -> int | None:
    if not np.isfinite(order_margin) or order_margin <= 0:
        return None
    return math.ceil(store_night_cost / order_margin)


def recorded_test_summary(log_entry: str) -> str:
    match = re.search(r"\d+ passed in [\d.]+s", log_entry)
    if not match:
        raise ValueError("The AI_LOG entry does not contain a recorded pytest result")
    return match.group(0)


def markdown_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No rows._"

    def show(value: object) -> str:
        if pd.isna(value):
            return "—"
        return (
            str(value)
            .replace("₹-", "−₹")
            .replace("|", r"\|")
            .replace("\n", " ")
        )

    headers = [str(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(show(value) for value in row) + " |")
    return "\n".join(lines)


def data_quality_table(audit: dict[str, int]) -> pd.DataFrame:
    raw = audit["raw_rows"]
    table = pd.DataFrame(
        [
            {
                "Issue / step": "Legacy UTC timestamps",
                "Rows affected": audit["legacy_timestamp_rows"],
                "Fix": "Convert UTC to IST; keep app timestamps local.",
                "Rows before": raw,
                "Rows after": raw,
            },
            {
                "Issue / step": "City variants",
                "Rows affected": audit["city_rows_standardized"],
                "Fix": "Map recognized names to four canonical cities; fail on unknowns.",
                "Rows before": raw,
                "Rows after": raw,
            },
            {
                "Issue / step": "Duplicate order IDs",
                "Rows affected": audit["duplicate_rows_removed"],
                "Fix": "Remove only after strict field agreement validation.",
                "Rows before": raw,
                "Rows after": audit["rows_after_deduplication"],
            },
            {
                "Issue / step": "Test orders",
                "Rows affected": audit["test_rows_removed"],
                "Fix": "Remove test orders after deduplication.",
                "Rows before": audit["rows_after_deduplication"],
                "Rows after": audit["rows_after_test_removal"],
            },
            {
                "Issue / step": "Refund rows",
                "Rows affected": audit["refund_rows_linked"],
                "Fix": "Link positive refund to parent, then remove refund row.",
                "Rows before": audit["rows_after_test_removal"],
                "Rows after": audit["rows_after_refund_linking"],
            },
            {
                "Issue / step": "Non-delivered orders",
                "Rows affected": audit["non_delivered_rows_removed"],
                "Fix": "Keep only DELIVERED parent orders.",
                "Rows before": audit["rows_after_refund_linking"],
                "Rows after": audit["final_delivered_rows"],
            },
        ]
    )
    for column in ("Rows affected", "Rows before", "Rows after"):
        table[column] = table[column].map(lambda value: f"{int(value):,}")
    return table


def formatted_economics_table(frame: pd.DataFrame, index_column: str) -> pd.DataFrame:
    output = frame.copy()
    for column in ("orders", "night_orders"):
        if column in output:
            output[column] = output[column].map(lambda value: f"{int(value):,}")
    for column in (
        "gmv",
        "refunds",
        "store_cost",
        "allocated_store_cost",
    ):
        if column in output:
            output[column] = output[column].map(money)
    for column in (
        "margin_per_order_no_refunds",
        "margin_per_order_with_refunds",
    ):
        if column in output:
            output[column] = output[column].map(money)
    headings = {
        "hour_band": "Hour band",
        "city": "City",
        "period": "Period",
        "orders": "Orders",
        "night_orders": "Night orders",
        "gmv": "Gross GMV (₹)",
        "refunds": "Refunds (₹)",
        "store_cost": "Store cost (₹)",
        "allocated_store_cost": "Allocated store cost (₹)",
        "margin_per_order_no_refunds": "Margin/order (₹, before refunds)",
        "margin_per_order_with_refunds": "Margin/order (₹, after refunds)",
    }
    return output.rename(columns=headings)


def experiment_balance_table(experiment) -> pd.DataFrame:
    rows = []
    for row in experiment.balance.itertuples(index=False):
        measure = row.measure
        if measure == "Sample ratio (expected 50/50)":
            free, control, difference = (
                f"{int(row.free):,}",
                f"{int(row.control):,}",
                f"{int(row.difference_free_minus_control):,}",
            )
        elif measure == "Signup lead time (days)":
            free, control, difference = (
                fmt_number(row.free, 3),
                fmt_number(row.control, 3),
                fmt_number(row.difference_free_minus_control, 3),
            )
        elif "GMV" in measure or "AOV" in measure:
            free, control, difference = (
                money(row.free),
                money(row.control),
                money(row.difference_free_minus_control),
            )
        else:
            free, control, difference = (
                fmt_number(row.free, 4),
                fmt_number(row.control, 4),
                fmt_number(row.difference_free_minus_control, 4),
            )
        rows.append(
            {
                "Balance check": measure,
                "Free": free,
                "Control": control,
                "Free − control": difference,
                "Nominal p-value": p_value(row.p_value),
            }
        )
    return pd.DataFrame(rows)


def city_control_estimates(economics) -> pd.DataFrame:
    assignments = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    customers = pd.read_csv(RAW_DIR / "customers.csv")
    users = assignments.merge(
        customers[["customer_id", "city"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    if users["city"].isna().any():
        raise ValueError("An assigned user has no city for the control scenario")
    users["city"] = standardize_city(users["city"].astype(str), "customers.csv")

    scenario = control_city_scenario(
        economics.orders,
        users,
        economics.store_nights,
    ).set_index("city")
    controls = users.loc[
        users["experiment_group"].eq(CONTROL_GROUP), ["customer_id", "city"]
    ]
    control_night_orders = (
        economics.orders.loc[
            economics.orders["since_launch"] & economics.orders["is_night"]
        ]
        .drop(columns="city")
        .merge(
            controls,
            on="customer_id",
            how="inner",
            validate="many_to_one",
        )
    )
    observed = control_night_orders.groupby("city").agg(
        observed_control_night_orders=("order_id", "size"),
        observed_control_core_margin=("core_margin", "sum"),
        observed_control_refunds=("refund_amount", "sum"),
    )
    observed["control_margin_before_store_per_order"] = (
        observed["observed_control_core_margin"]
        / observed["observed_control_night_orders"]
    )
    observed["control_margin_after_refunds_per_order"] = (
        observed["observed_control_core_margin"]
        - observed["observed_control_refunds"]
    ) / observed["observed_control_night_orders"]
    store_counts = (
        economics.store_nights.groupby("city")["store_id"]
        .nunique()
        .rename("night_stores")
    )
    city_store_night_counts = (
        economics.store_nights.groupby("city")
        .size()
        .rename("city_store_night_count")
    )
    observed = observed.join(store_counts).join(city_store_night_counts)
    store_night_cost = float(
        economics.cost_sheet["night_store_cost_per_store_per_night_inr"]
    )

    observed["break_even_per_store_night_main"] = observed[
        "control_margin_before_store_per_order"
    ].map(lambda margin: whole_order_break_even(store_night_cost, margin))
    observed["break_even_per_store_night_refunds"] = observed[
        "control_margin_after_refunds_per_order"
    ].map(lambda margin: whole_order_break_even(store_night_cost, margin))
    observed["city_break_even_per_night_main"] = (
        observed["break_even_per_store_night_main"] * observed["night_stores"]
    )
    observed["city_break_even_per_night_refunds"] = (
        observed["break_even_per_store_night_refunds"] * observed["night_stores"]
    )
    result = scenario.join(observed)
    result["estimated_orders_per_store_night"] = (
        result["estimated_night_orders"] / result["city_store_night_count"]
    )
    return result.reset_index()


def city_estimate_markdown(city_estimates: pd.DataFrame) -> str:
    def show_break_even(value: int | None) -> str:
        return "not attainable" if value is None else f"{int(value):,}"

    rows = []
    for row in city_estimates.itertuples(index=False):
        rows.append(
            {
                "City": row.city,
                "Night stores": f"{int(row.night_stores):,}",
                "Paid-control orders observed": f"{int(row.control_night_orders):,}",
                "Projected night orders": fmt_number(row.estimated_night_orders, 1),
                "Estimated orders/store-night": fmt_number(
                    row.estimated_orders_per_store_night, 2
                ),
                "Full fixed cost": money(row.night_store_cost),
                "Control core margin/order": money(
                    row.control_margin_before_store_per_order
                ),
                "Break-even/store-night (main; refunds)": (
                    f"{show_break_even(row.break_even_per_store_night_main)}; "
                    f"{show_break_even(row.break_even_per_store_night_refunds)}"
                ),
                "Estimated total night margin (main)": money(
                    row.estimated_night_margin
                ),
                "Estimated total night margin (after refunds)": money(
                    row.estimated_night_margin_after_refunds
                ),
            }
        )
    return markdown_table(pd.DataFrame(rows))


def build_report(
    cleaning,
    economics,
    sql_answers: dict[int, pd.DataFrame],
    pandas_results: dict[int, pd.DataFrame],
    experiment,
    city_estimates: pd.DataFrame,
    ai_log: str,
) -> str:
    audit = cleaning.audit
    reconciled = (
        audit["final_delivered_rows"]
        + audit["duplicate_rows_removed"]
        + audit["test_rows_removed"]
        + audit["refund_rows_linked"]
        + audit["non_delivered_rows_removed"]
    )
    if reconciled != audit["raw_rows"]:
        raise AssertionError("Data-quality removals do not reconcile to raw rows")

    answer_matches = {
        number: frames_match(sql_answers[number], pandas_results[number])
        for number in QUESTIONS
    }
    if not all(answer_matches.values()):
        raise AssertionError("One or more SQL answers do not match pandas")
    answer_summary = pd.DataFrame(
        [
            {
                "Question": f"Q{number}",
                "Answer": format_answer(number, sql_answers[number]),
                "SQL vs pandas": "PASS" if answer_matches[number] else "FAIL",
            }
            for number in QUESTIONS
        ]
    )
    answer_sections = []
    for number in QUESTIONS:
        sql_path = next(SQL_DIR.glob(f"q{number:02d}_*.sql"))
        query = sql_path.read_text(encoding="utf-8").strip()
        answer = format_answer(number, sql_answers[number]).replace("₹-", "−₹")
        answer_sections.append(
            "\n\n".join(
                [
                    f"### Q{number}: {QUESTIONS[number]}",
                    f"**Answer:** {answer}",
                    f"**Assumption:** {ASSUMPTIONS[number]}",
                    f"**Validation:** {'PASS' if answer_matches[number] else 'FAIL'} (DuckDB vs independent pandas)",
                    f"**Query file:** `{sql_path.relative_to(ROOT)}`",
                    "```sql\n" + query + "\n```",
                ]
            )
        )

    full_store_cost = float(economics.audit["total_night_store_cost"])
    store_night_cost = float(
        economics.cost_sheet["night_store_cost_per_store_per_night_inr"]
    )
    city_total_main = float(city_estimates["estimated_night_margin"].sum())
    city_total_refunds = float(
        city_estimates["estimated_night_margin_after_refunds"].sum()
    )
    city_section = "\n\n".join(
        [
            "The following is an **estimate**, not an observed result: each city's paid-control night orders, core margin, and refunds per control user are projected to all assigned users in that city. The full fixed cost for every night-enabled store and every post-launch night is then subtracted. The projection covers the observed post-launch window.",
            city_estimate_markdown(city_estimates),
            (
                f"Across cities, the estimated paid-control night margin is "
                f"{money(city_total_main)} before refunds and "
                f"{money(city_total_refunds)} after refunds. The main estimate is "
                "not negative in every city: Bengaluru is positive before refunds, "
                "but its refund sensitivity is negative. All four cities are "
                "negative after refunds."
            ),
            (
                f"Break-even orders use the control group's average core margin per "
                f"night order and the cost-sheet fixed charge of {money(store_night_cost)} "
                "per store-night. The refund-sensitive break-even uses control core "
                "margin after linked refunds. Estimated orders/store-night are "
                "projected orders divided by all city store-nights in the cost "
                "calendar. City targets are per night across that city's night-enabled stores."
            ),
        ]
    )

    balance_table = experiment_balance_table(experiment)
    city_mix = experiment.city_mix.copy()
    city_mix["free_share_pct"] = city_mix["free_share_pct"].map(
        lambda value: f"{value:,.2f}%"
    )
    city_mix["control_share_pct"] = city_mix["control_share_pct"].map(
        lambda value: f"{value:,.2f}%"
    )
    for column in ("free_users", "control_users"):
        city_mix[column] = city_mix[column].map(lambda value: f"{int(value):,}")

    fee_table = experiment.fees.copy()
    fee_table["night_orders"] = fee_table["night_orders"].map(
        lambda value: f"{int(value):,}"
    )
    fee_table["expected_fee"] = fee_table["expected_fee"].map(money)

    costs = experiment.store_costs.copy()
    costs["assigned_users"] = costs["assigned_users"].map(
        lambda value: f"{int(value):,}"
    )
    costs["night_orders"] = costs["night_orders"].map(
        lambda value: f"{int(value):,}"
    )
    for column in (
        "proportional_store_cost",
        "equal_50_50_store_cost",
        "equal_cost_per_assigned_user",
    ):
        costs[column] = costs[column].map(money)
    for column in ("night_order_share_pct", "proportional_cost_share_pct"):
        costs[column] = costs[column].map(lambda value: f"{value:,.2f}%")

    weekly = experiment.weekly.copy()
    for column in (
        "free_orders_per_user",
        "control_orders_per_user",
        "difference_orders_per_user",
    ):
        weekly[column] = weekly[column].map(lambda value: fmt_number(value, 4))
    for column in ("lift_pct", "lift_ci_low_pct", "lift_ci_high_pct"):
        weekly[column] = weekly[column].map(lambda value: f"{value:,.2f}%")

    q_nights = int(economics.audit["night_enabled_stores"])
    q_nights_count = int(economics.audit["calendar_nights"])
    empty_store_nights = int(economics.audit["empty_store_nights"])
    post_launch_night_orders = economics.orders.loc[
        economics.orders["since_launch"] & economics.orders["is_night"]
    ]
    night_pre_store_after_refunds = float(
        (
            post_launch_night_orders["core_margin"]
            - post_launch_night_orders["refund_amount"]
        ).mean()
    )
    overall_break_even_main = whole_order_break_even(
        store_night_cost, float(post_launch_night_orders["core_margin"].mean())
    )
    overall_break_even_refunds = whole_order_break_even(
        store_night_cost, night_pre_store_after_refunds
    )
    if overall_break_even_main is None or overall_break_even_refunds is None:
        raise ValueError("The aggregate night break-even margin is not positive")

    stage6_entry = next(
        line for line in ai_log.splitlines() if line.startswith("| 6 — Dashboard |")
    )
    correction_entry = next(
        line
        for line in ai_log.splitlines()
        if line.startswith("| 6 — KPI period and metric correction |")
    )
    stage6_fields = [part.strip() for part in stage6_entry.strip("|").split("|")]
    correction_fields = [
        part.strip() for part in correction_entry.strip("|").split("|")
    ]
    earlier_test_run = recorded_test_summary(stage6_fields[3])
    corrected_test_run = recorded_test_summary(correction_fields[3])
    ai_judgment = "\n\n".join(
        [
            "### Where AI helped",
            (
                "The AI helped write code to clean the orders, calculate margins, "
                "answer the 12 questions, measure the delivery experiment, build "
                "the dashboard, and create the reports. The log also credits "
                "Claude with planning and the first raw-data profile."
            ),
            "### How it was checked",
            (
                "The log records checks against separate pandas calculations and "
                f"SQL answers. After the dashboard correction, it records "
                f"{corrected_test_run} and checks against the Stage 4 SQL answers."
            ),
            "### One place AI was wrong",
            (
                f"The first dashboard entry records {earlier_test_run}, but its "
                "checks missed a mistake: the order count covered all 16 weeks "
                "while other measures covered only the time since launch, and "
                "net GMV was labeled GMV. The log says the fix used one time "
                "period and showed gross and net GMV separately."
            ),
        ]
    )

    return "\n\n".join(
        [
            "# Zippto Night Owl: Are Late-Night Orders Making Money?",
            "## Data quality",
            markdown_table(data_quality_table(audit)),
            (
                f"Row-count reconciliation: {audit['raw_rows']:,} raw rows = "
                f"{audit['final_delivered_rows']:,} final delivered + "
                f"{audit['duplicate_rows_removed']:,} duplicate + "
                f"{audit['test_rows_removed']:,} test + "
                f"{audit['refund_rows_linked']:,} refund + "
                f"{audit['non_delivered_rows_removed']:,} other non-delivered rows. "
                f"Unique refunds linked: {audit['refund_rows_linked']:,}; "
                f"orphans: {audit['refund_orphan_rows']:,}. "
                f"Night delivered orders since launch: "
                f"{audit['night_delivered_since_launch']:,} across "
                f"{audit['nights_with_deliveries_since_launch']:,} delivery nights."
            ),
            (
                "Scope and method: cleaned, delivered parent orders; night means "
                "local IST hours 00–03. Launch begins at 2026-09-28 00:00 IST. Margin "
                "follows `cost_sheet.json`; the main result does not subtract "
                "refunds, and the sensitivity subtracts each linked refund. "
                "Night-store cost covers every night-enabled store-night since "
                "launch, including empty store-nights."
            ),
            "## Unit economics",
            (
                f"The fixed store cost is {money(full_store_cost)} "
                f"({q_nights:,} night-enabled stores × {q_nights_count:,} "
                f"post-launch calendar nights × {money(store_night_cost)} per "
                f"store-night). Empty store-nights: {empty_store_nights:,}; their "
                "cost remains in the total."
            ),
            (
                f"Night margin before fixed store cost is "
                f"{money(float(post_launch_night_orders['core_margin'].mean()))} "
                f"per order before refunds. At {money(store_night_cost)} per "
                f"store-night, break-even is {overall_break_even_main:,} whole "
                f"orders before refunds and {overall_break_even_refunds:,} after "
                "refunds."
            ),
            "### Margin by hour band",
            markdown_table(formatted_economics_table(economics.by_hour, "hour_band")),
            "### Margin by city and period",
            markdown_table(formatted_economics_table(economics.by_city, "city")),
            "### Paid-control city estimates and break-even",
            city_section,
            "## The 12 business questions — answer summary",
            (
                "DuckDB ran each query in `sql/`; pandas independently calculated "
                "each answer. The table shows all answers and their match results."
            ),
            markdown_table(answer_summary),
            "## Free-delivery experiment",
            (
                f"The assigned customer is the randomization unit. All "
                f"{experiment.audit['assigned_users']:,} assigned users are included, "
                "including users with zero delivered orders. Estimates cover all "
                "post-launch day and night orders. The primary total-margin measure "
                "includes the full night-store cost; its main version follows the "
                "cost sheet, with refunds deducted as sensitivity."
            ),
            (
                f"Group sizes: free delivery {experiment.audit['free_delivery_users']:,}; "
                f"control {experiment.audit['control_users']:,}. Sample-ratio p-value: "
                f"{p_value(float(experiment.balance.loc[experiment.balance['measure'].eq('Sample ratio (expected 50/50)'), 'p_value'].iloc[0]))}. "
                f"City-mix chi-square p-value: "
                f"{p_value(experiment.audit['city_mix_p_value'])}. "
                f"Intervals use {BOOTSTRAP_ITERATIONS:,} customer-bootstrap "
                f"replicates at {CONFIDENCE_LEVEL:.0%}; p-values use "
                f"{PERMUTATION_ITERATIONS:,} customer-level assignment permutations. "
                "For ratios such as AOV and margin per order, each bootstrap sample "
                "resamples customers, not orders."
            ),
            "### Pre-launch balance",
            markdown_table(balance_table),
            (
                "The signup lead-time difference is a caveat even though the other "
                "pre-launch comparisons show no detected difference. P-values are "
                "nominal balance diagnostics, not proof of perfect randomization."
            ),
            "### Treatment outcomes",
            (
                "For conversion, the difference and confidence interval are in "
                "percentage points; other differences use their metric's native "
                "unit. Percentage lift is relative to control."
            ),
            markdown_table(render_metric_table(experiment.metrics)),
            "### Delivery fees and store-cost allocation",
            (
                "Night delivery fees were checked against assignment: free delivery "
                "should pay zero and control should pay the supplied regular fee. "
                "Observed mismatches: "
                f"{experiment.audit['fee_mismatches']:,}."
            ),
            markdown_table(fee_table),
            (
                "Primary store-cost allocation divides each store-night cost among "
                "that store-night's orders and sums by customer group. The alternative "
                "splits the full fixed cost 50/50 between groups and divides by "
                "assigned users."
            ),
            markdown_table(costs),
            "### Day-to-night displacement",
            markdown_table(render_metric_table(experiment.shift)),
            (
                "The day-order difference-in-differences interval includes zero, so "
                "these data do not establish that free delivery moved individual "
                "day orders into the night."
            ),
            "### Weekly novelty",
            markdown_table(weekly),
            (
                f"Weekly lift slope: "
                f"{fmt_number(experiment.novelty['lift_slope_pct_points_per_week'], 2)} "
                "percentage points per week (customer-bootstrap 95% CI "
                f"[{fmt_number(experiment.novelty['lift_slope_ci_low'], 2)}, "
                f"{fmt_number(experiment.novelty['lift_slope_ci_high'], 2)}]). "
                f"Observed lift moved from "
                f"{fmt_number(float(experiment.weekly.iloc[0]['lift_pct']), 2)}% to "
                f"{fmt_number(float(experiment.weekly.iloc[-1]['lift_pct']), 2)}%. "
                "The weekly pattern is exploratory and based on the observed weeks."
            ),
            "### How the experiment could be wrong",
            "- Signup lead time differs between groups; adjustment was not part of the primary estimate.",
            "- The experiment covers only the observed post-launch period; future demand, costs, and customer behavior can differ.",
            "- Per-order AOV and margin compare customers who ordered at night, so treatment may change who enters that comparison.",
            "- Proportional and 50/50 fixed-cost allocations answer different accounting questions; neither makes the store cost incremental.",
            "- Aggregate pre/post day counts cannot identify whether a specific customer's daytime order shifted to night.",
            "- Weekly intervals are exploratory and involve multiple week-by-week comparisons.",
            "## AI judgment",
            ai_judgment,
            "## Appendix — SQL queries",
            (
                "Each query below is paired with its answer, assumption, and "
                "DuckDB-versus-pandas validation."
            ),
            "\n\n".join(answer_sections),
        ]
    ) + "\n"


def build_memo(
    economics,
    experiment,
    city_estimates: pd.DataFrame,
) -> str:
    metrics = experiment.metrics.set_index("metric")
    total_margin = metrics.loc[
        "Total contribution margin per assigned user, proportional cost, before refunds"
    ]
    total_margin_refunds = metrics.loc[
        "Total contribution margin per assigned user, proportional cost, refunds deducted"
    ]
    frequency = metrics.loc["Night orders per assigned user"]
    conversion = metrics.loc["Night conversion"]
    first_week = float(experiment.weekly.iloc[0]["lift_pct"])
    last_week = float(experiment.weekly.iloc[-1]["lift_pct"])
    slope = experiment.novelty["lift_slope_pct_points_per_week"]
    slope_low = experiment.novelty["lift_slope_ci_low"]
    slope_high = experiment.novelty["lift_slope_ci_high"]
    city_margin_main = float(city_estimates["estimated_night_margin"].sum())
    city_margin_refunds = float(
        city_estimates["estimated_night_margin_after_refunds"].sum()
    )
    main_night = economics.summary.loc[
        economics.summary["period"].eq("Night")
    ].iloc[0]

    city_rows = []
    def show_break_even(value: int | None) -> str:
        return "not attainable" if value is None else f"{int(value):,}"

    for row in city_estimates.itertuples(index=False):
        city_rows.append(
            {
                "City": row.city,
                "Stores": f"{int(row.night_stores):,}",
                "Estimated margin: main / refunds": (
                    f"{money(row.estimated_night_margin)} / "
                    f"{money(row.estimated_night_margin_after_refunds)}"
                ),
                "Estimated orders/store-night": fmt_number(
                    row.estimated_orders_per_store_night, 2
                ),
                "Break-even orders/store-night: main / refunds": (
                    f"{show_break_even(row.break_even_per_store_night_main)} / "
                    f"{show_break_even(row.break_even_per_store_night_refunds)}"
                ),
                "City orders/night: main / refunds": (
                    f"{show_break_even(row.city_break_even_per_night_main)} / "
                    f"{show_break_even(row.city_break_even_per_night_refunds)}"
                ),
            }
        )
    city_table = markdown_table(pd.DataFrame(city_rows))
    fixed_cost = money(float(economics.audit["total_night_store_cost"]))

    return "\n\n".join(
        [
            "# Zippto Night Owl: Are Late-Night Orders Making Money?",
            (
                "[Live dashboard](https://zippto-night-owl-8gg2v65mskynprvuabssyw.streamlit.app/) "
                "· [GitHub repository](https://github.com/AkhilaS17/zippto-night-owl) "
                "· [Report PDF](https://github.com/AkhilaS17/zippto-night-owl/blob/main/reports/report.pdf)"
            ),
            "## CFO Decision Memo",
            (
                "**Recommendation:** End free night delivery. Keep nights only as a "
                "time-limited paid trial in Mumbai and Bengaluru; fix or pause "
                "Hyderabad and Gurugram. This is a conditional trial, not a claim "
                "that the two selected cities are already profitable."
            ),
            "## Three pieces of evidence",
            (
                f"1. **Free delivery lowers total margin.** Margin per assigned user "
                f"(day + night) was {money(total_margin['free_value'])} free vs "
                f"{money(total_margin['control_value'])} control; difference "
                f"{money(total_margin['difference'])}, 95% CI "
                f"[{money(total_margin['ci_low'])}, {money(total_margin['ci_high'])}], "
                f"permutation p={p_value(total_margin['p_value'])}. After refunds, "
                f"difference was {money(total_margin_refunds['difference'])} "
                f"(95% CI [{money(total_margin_refunds['ci_low'])}, "
                f"{money(total_margin_refunds['ci_high'])}])."
            ),
            (
                f"2. **More night orders did not mean more profit.** Free delivery "
                f"raised night orders per assigned user by "
                f"{fmt_number(frequency['difference'], 4)} "
                f"({fmt_number(frequency['lift_pct'], 2)}%; p="
                f"{p_value(frequency['p_value'])}), while night conversion changed "
                f"by {fmt_number(conversion['difference'] * 100, 2)} percentage points "
                f"(p={p_value(conversion['p_value'])}). Night margin was "
                f"{money(main_night['margin_per_order_no_refunds'])} per order before "
                f"refunds and {money(main_night['margin_per_order_with_refunds'])} "
                "after refunds, after store cost."
            ),
            (
                f"3. **Paid-night city economics are still weak overall.** The "
                f"control-behavior scenario estimates {money(city_margin_main)} "
                f"total night margin before refunds and {money(city_margin_refunds)} "
                "after refunds across the observed post-launch window. Bengaluru is "
                "positive in the main estimate but negative after refunds; therefore "
                "the data do not support claiming every city is loss-making before "
                "refunds or claiming Bengaluru is profitable after refunds."
            ),
            "### City scenario and break-even (all figures are estimates)",
            city_table,
            (
                f"Each city has its full fixed cost included in the projection; the "
                f"four-city total is {fixed_cost}. Break-even is calculated from "
                "paid-control contribution per night order and cost-sheet fixed cost. "
                "Estimated orders/store-night project paid-control demand to all "
                "assigned users. "
                "The first number is before refunds; the second includes linked refunds. "
                "The scenario projects observed control behavior to all assigned users; "
                "it is not a forecast guarantee."
            ),
            (
                f"**Novelty and risk:** Weekly night-order lift fell from "
                f"{fmt_number(first_week, 2)}% to {fmt_number(last_week, 2)}%; slope "
                f"{fmt_number(slope, 2)} percentage points/week (95% CI "
                f"[{fmt_number(slope_low, 2)}, {fmt_number(slope_high, 2)}]). Signup timing "
                "was imbalanced; the post-launch evidence spans only the observed "
                "weeks; and group-level allocation of fixed costs affects accounting "
                "attribution. Conversion did not show a clear lift."
            ),
            (
                "**Conditions:** Set a fixed trial end date before restarting. At "
                "that date, continue a city only if its realized night contribution "
                "after linked refunds, including the full fixed store cost, is at "
                "least zero and its observed orders/store-night meet or exceed the "
                "refund-sensitive break-even in the city table. Otherwise pause that "
                "city. Do not restart free delivery as part of the trial."
            ),
        ]
    ) + "\n"


def register_fonts() -> None:
    regular = Path(r"C:\Windows\Fonts\arial.ttf")
    bold = Path(r"C:\Windows\Fonts\arialbd.ttf")
    if not regular.is_file() or not bold.is_file():
        raise FileNotFoundError("The PDF export requires Arial Unicode font files")
    if "ZipptoSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("ZipptoSans", str(regular)))
        pdfmetrics.registerFont(TTFont("ZipptoSans-Bold", str(bold)))
        pdfmetrics.registerFontFamily(
            "ZipptoSans",
            normal="ZipptoSans",
            bold="ZipptoSans-Bold",
            italic="ZipptoSans",
            boldItalic="ZipptoSans-Bold",
        )
        pdfmetrics.registerFont(TTFont("ZipptoCode", str(regular)))


def inline_markup(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        lambda match: (
            f'<link href="{html.escape(match.group(2), quote=True)}" '
            f'color="#176B72">{match.group(1)}</link>'
        ),
        escaped,
    )
    escaped = re.sub(r"`([^`]+)`", r'<font name="ZipptoCode">\1</font>', escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)
    return escaped


def pdf_styles():
    styles = getSampleStyleSheet()
    scale = 1.0
    body = ParagraphStyle(
        "ZipptoBody",
        parent=styles["BodyText"],
        fontName="ZipptoSans",
        fontSize=8.5 * scale,
        leading=10.4 * scale,
        spaceAfter=4.2 * scale,
        textColor=colors.HexColor("#172033"),
    )
    return {
        "body": body,
        "h1": ParagraphStyle(
            "ZipptoH1",
            parent=body,
            fontName="ZipptoSans-Bold",
            fontSize=16 * scale,
            leading=18 * scale,
            textColor=colors.HexColor("#10233F"),
            spaceBefore=1,
            spaceAfter=7 * scale,
            keepWithNext=True,
        ),
        "h2": ParagraphStyle(
            "ZipptoH2",
            parent=body,
            fontName="ZipptoSans-Bold",
            fontSize=12 * scale,
            leading=14 * scale,
            textColor=colors.HexColor("#163B62"),
            spaceBefore=7 * scale,
            spaceAfter=4 * scale,
            keepWithNext=True,
        ),
        "h3": ParagraphStyle(
            "ZipptoH3",
            parent=body,
            fontName="ZipptoSans-Bold",
            fontSize=9.5 * scale,
            leading=11 * scale,
            textColor=colors.HexColor("#176B72"),
            spaceBefore=5 * scale,
            spaceAfter=3 * scale,
            keepWithNext=True,
        ),
        "table": ParagraphStyle(
            "ZipptoTable",
            parent=body,
            fontSize=7 * scale,
            leading=8.5 * scale,
            spaceAfter=0,
        ),
        "table_header": ParagraphStyle(
            "ZipptoTableHeader",
            parent=body,
            fontName="ZipptoSans-Bold",
            fontSize=7.2 * scale,
            leading=8.8 * scale,
            textColor=colors.white,
            spaceAfter=0,
        ),
        "code": ParagraphStyle(
            "ZipptoCodeBlock",
            parent=body,
            fontName="ZipptoCode",
            fontSize=6.5 * scale,
            leading=8 * scale,
            leftIndent=3,
            rightIndent=3,
            spaceAfter=0,
            backColor=colors.HexColor("#F2F5F8"),
        ),
        "bullet": ParagraphStyle(
            "ZipptoBullet",
            parent=body,
            leftIndent=12 * scale,
            firstLineIndent=-7 * scale,
            spaceAfter=2.2 * scale,
        ),
    }


def table_flowable(rows: list[list[str]], available_width: float, styles) -> Table:
    columns = len(rows[0])
    cells = []
    for row_index, row in enumerate(rows):
        style = styles["table_header"] if row_index == 0 else styles["table"]
        cells.append(
            [Paragraph(inline_markup(cell), style) for cell in row]
        )
    table = Table(
        cells,
        colWidths=[available_width / columns] * columns,
        repeatRows=1,
        hAlign="LEFT",
        splitByRow=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#163B62")),
                ("BACKGROUND", (0, 1), (-1, -1), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6F9")]),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C8D2DE")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def markdown_flowables(text: str, available_width: float, styles) -> list:
    lines = text.splitlines()
    story = []
    paragraph_lines: list[str] = []
    table_lines: list[str] = []
    code_lines: list[str] = []
    in_code = False

    def flush_paragraph() -> None:
        if paragraph_lines:
            joined = " ".join(line.strip() for line in paragraph_lines)
            story.append(Paragraph(inline_markup(joined), styles["body"]))
            paragraph_lines.clear()

    def flush_table() -> None:
        if not table_lines:
            return
        rows = []
        for line in table_lines:
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                continue
            rows.append(cells)
        if rows:
            story.append(table_flowable(rows, available_width, styles))
            story.append(Spacer(1, 5))
        table_lines.clear()

    def flush_code() -> None:
        if code_lines:
            html_lines = []
            for line in code_lines:
                leading_space_count = len(line) - len(line.lstrip(" "))
                escaped_line = (
                    "&nbsp;" * leading_space_count
                    + html.escape(line[leading_space_count:], quote=False)
                )
                html_lines.append(escaped_line or "&#160;")
            story.append(Paragraph("<br/>".join(html_lines), styles["code"]))
            story.append(Spacer(1, 4))
            code_lines.clear()

    for line in lines:
        if line.strip().startswith("```"):
            flush_paragraph()
            flush_table()
            if in_code:
                flush_code()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        if line.startswith("|"):
            flush_paragraph()
            table_lines.append(line)
            continue
        flush_table()
        if not line.strip():
            flush_paragraph()
            continue
        if line.startswith("#"):
            flush_paragraph()
            level = min(len(line) - len(line.lstrip("#")), 3)
            heading = line[level:].strip()
            story.append(Paragraph(inline_markup(heading), styles[f"h{level}"]))
            continue
        if line.startswith("- "):
            flush_paragraph()
            story.append(
                Paragraph(
                    inline_markup(line[2:].strip()),
                    styles["bullet"],
                    bulletText="•",
                )
            )
            continue
        if re.fullmatch(r"-{3,}", line.strip()):
            flush_paragraph()
            continue
        paragraph_lines.append(line)

    flush_paragraph()
    flush_table()
    flush_code()
    return story


def pdf_page_count(path: Path) -> int:
    content = path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page\b", content))


def on_page(canvas, document) -> None:
    canvas.saveState()
    canvas.setFont("ZipptoSans", 7)
    canvas.setFillColor(colors.HexColor("#64748B"))
    canvas.drawString(document.leftMargin, 18, "Zippto Night Owl | Internal analysis")
    canvas.drawRightString(
        document.pagesize[0] - document.rightMargin,
        18,
        f"Page {document.page}",
    )
    canvas.restoreState()


def export_pdf(text: str, path: Path, memo: bool = False) -> int:
    register_fonts()
    styles = pdf_styles()
    page_width, page_height = A4
    margin = 26 if memo else 36
    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=margin,
        leftMargin=margin,
        topMargin=margin,
        bottomMargin=margin + (12 if not memo else 4),
        title="Zippto Night Owl: Are Late-Night Orders Making Money?"
        if memo
        else path.stem.replace("_", " ").title(),
        author="Zippto Night Owl",
    )
    story = markdown_flowables(text, page_width - 2 * margin, styles)
    if memo:
        story = [
            KeepInFrame(
                page_width - 2 * margin,
                page_height - 2 * margin - 4,
                story,
                mode="shrink",
                hAlign="LEFT",
                vAlign="TOP",
            )
        ]
    document.build(story, onFirstPage=on_page, onLaterPages=on_page)
    pages = pdf_page_count(path)
    if memo and pages != 1:
        raise AssertionError(f"CFO memo PDF must be one page; got {pages}")
    return pages


def export_combined_pdf(report: str, memo: str, path: Path) -> int:
    register_fonts()
    _, page_height = A4
    margin = 26
    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=margin,
        leftMargin=margin,
        topMargin=margin,
        bottomMargin=margin + 4,
        title="Zippto Night Owl: Are Late-Night Orders Making Money?",
        author="Zippto Night Owl",
    )
    report_story = markdown_flowables(
        report,
        document.width,
        pdf_styles(),
    )
    memo_story = markdown_flowables(
        memo,
        document.width,
        pdf_styles(),
    )
    story = [
        KeepInFrame(
            document.width,
            page_height - document.topMargin - document.bottomMargin,
            memo_story,
            mode="shrink",
            hAlign="LEFT",
            vAlign="TOP",
        ),
        PageBreak(),
        *report_story,
    ]
    document.build(story, onFirstPage=on_page, onLaterPages=on_page)
    pages = pdf_page_count(path)
    if pages < 2:
        raise AssertionError("Combined report PDF must include report and memo pages")
    return pages


def generate() -> tuple[str, str, int, int]:
    cleaning = clean_orders()
    validate_cleaned_orders(cleaning)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    cleaning.orders.to_parquet(PARQUET_PATH, index=False)
    economics = build_economics()
    sql_answers = run_sql_answers()
    pandas_results = pandas_answers()
    experiment = analyze_experiment()
    city_estimates = city_control_estimates(economics)
    ai_log = AI_LOG_PATH.read_text(encoding="utf-8")
    report = build_report(
        cleaning,
        economics,
        sql_answers,
        pandas_results,
        experiment,
        city_estimates,
        ai_log,
    )
    memo = build_memo(economics, experiment, city_estimates)
    REPORT_PATH.write_text(report, encoding="utf-8")
    MEMO_PATH.write_text(memo, encoding="utf-8")
    report_pages = export_combined_pdf(report, memo, REPORT_PDF_PATH)
    memo_pages = export_pdf(memo, MEMO_PDF_PATH, memo=True)
    return report, memo, report_pages, memo_pages


def main() -> None:
    import os

    previous_directory = Path.cwd()
    os.chdir(ROOT)
    try:
        report, memo, report_pages, memo_pages = generate()
        city_rows = sum(
            1
            for line in memo.splitlines()
            if line.startswith("| ")
            and not line.startswith("| City")
            and not all(
                re.fullmatch(r":?-{3,}:?", cell.strip())
                for cell in line.strip("|").split("|")
            )
        )
        print(f"Wrote {REPORT_PATH.relative_to(ROOT)} ({report_pages} PDF pages)")
        print(f"Wrote {MEMO_PATH.relative_to(ROOT)} ({memo_pages} PDF page)")
        print(f"CFO memo words: {len(memo.split())}")
        print(f"City data rows in memo table: {city_rows:,}")
        print(f"Since-launch orders: {int(run_sql_answers()[3].iloc[0]['total_orders']):,}")
    finally:
        os.chdir(previous_directory)


if __name__ == "__main__":
    main()
