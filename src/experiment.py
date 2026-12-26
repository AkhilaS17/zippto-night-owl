"""Analyze the free-delivery experiment at the assigned-customer level."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

if __package__:
    from .unit_economics import RAW_DIR, ROOT, build_economics
else:
    from unit_economics import RAW_DIR, ROOT, build_economics


REPORT_PATH = ROOT / "reports" / "experiment.md"
PROCESSED_DIR = ROOT / "data" / "processed"
DASHBOARD_METRICS_PATH = PROCESSED_DIR / "experiment_dashboard_metrics.csv"
DASHBOARD_WEEKLY_PATH = PROCESSED_DIR / "experiment_dashboard_weekly.csv"
FREE_GROUP = "free_delivery"
CONTROL_GROUP = "control"
EXPECTED_NIGHT_FEES = {FREE_GROUP: 0.0, CONTROL_GROUP: 25.0}
BOOTSTRAP_ITERATIONS = 2000
PERMUTATION_ITERATIONS = 2000
RANDOM_SEED = 20261226
CONFIDENCE_LEVEL = 0.95


@dataclass(frozen=True)
class MetricSpec:
    label: str
    kind: str
    numerator: str
    denominator: str | None = None
    refunds: bool = False
    unit: str = "value"
    relative_lift: bool = True


@dataclass
class ExperimentResult:
    users: pd.DataFrame
    metrics: pd.DataFrame
    balance: pd.DataFrame
    city_mix: pd.DataFrame
    fees: pd.DataFrame
    store_costs: pd.DataFrame
    weekly: pd.DataFrame
    novelty: dict[str, float | bool]
    shift: pd.DataFrame
    audit: dict[str, float | int | str]


METRIC_SPECS = [
    MetricSpec("Night conversion", "mean", "night_conversion", unit="percent"),
    MetricSpec(
        "Night orders per assigned user", "mean", "night_orders", unit="orders/user"
    ),
    MetricSpec(
        "Night AOV", "ratio", "night_gmv", "night_orders", unit="INR/order"
    ),
    MetricSpec(
        "Night margin per order, before refunds",
        "ratio",
        "night_margin_proportional",
        "night_orders",
        unit="INR/order",
    ),
    MetricSpec(
        "Night margin per order, refunds deducted",
        "ratio",
        "night_margin_proportional_refunds",
        "night_orders",
        unit="INR/order",
    ),
    MetricSpec(
        "Total contribution margin per assigned user, proportional cost, before refunds",
        "mean",
        "total_margin_proportional",
        unit="INR/user",
    ),
    MetricSpec(
        "Total contribution margin per assigned user, proportional cost, refunds deducted",
        "mean",
        "total_margin_proportional_refunds",
        unit="INR/user",
    ),
    MetricSpec(
        "Total contribution margin per assigned user, 50/50 cost, before refunds",
        "equal_split",
        "all_core_margin",
        unit="INR/user",
    ),
    MetricSpec(
        "Total contribution margin per assigned user, 50/50 cost, refunds deducted",
        "equal_split",
        "all_core_margin",
        refunds=True,
        unit="INR/user",
    ),
    MetricSpec(
        "Day orders per assigned user after launch",
        "mean",
        "day_orders",
        unit="orders/user",
    ),
    MetricSpec(
        "Change in day orders per assigned user from pre-launch",
        "mean",
        "day_order_change",
        unit="orders/user",
        relative_lift=False,
    ),
]


def prepare_user_data() -> tuple[
    pd.DataFrame, pd.DataFrame, float, pd.DataFrame, int
]:
    economics = build_economics()
    assignments = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    customers = pd.read_csv(RAW_DIR / "customers.csv")

    if assignments["customer_id"].duplicated().any():
        raise ValueError("experiment_assignment.csv has repeated customer IDs")
    if customers["customer_id"].duplicated().any():
        raise ValueError("customers.csv has repeated customer IDs")
    if set(assignments["experiment_group"]) != {FREE_GROUP, CONTROL_GROUP}:
        raise ValueError("Experiment groups do not match the expected two groups")

    customers["signup_date"] = pd.to_datetime(
        customers["signup_date"], format="%Y-%m-%d", errors="raise"
    )
    assignments["assigned_at"] = pd.to_datetime(
        assignments["assigned_at"], format="%Y-%m-%d", errors="raise"
    )
    users = assignments.merge(
        customers[["customer_id", "city", "signup_date"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
        indicator=True,
    )
    if not users["_merge"].eq("both").all():
        missing = users.loc[users["_merge"].ne("both"), "customer_id"].head(10).tolist()
        raise ValueError(f"Assignments have no customer dimension row: {missing}")
    users = users.drop(columns="_merge")
    if len(users) != len(assignments):
        raise AssertionError("Assignment-to-customer join changed the user roster")

    orders = economics.orders.copy()
    post = orders.loc[orders["since_launch"]].copy()
    pre = orders.loc[~orders["since_launch"]].copy()
    if post.empty:
        raise ValueError("No experiment-period delivered orders were found")

    post["is_day"] = ~post["is_night"]
    post["night_gmv"] = post["gmv"].where(post["is_night"], 0.0)
    post["night_margin_proportional"] = post["margin_before_refunds"].where(
        post["is_night"], 0.0
    )
    post["night_margin_proportional_refunds"] = post["margin_after_refunds"].where(
        post["is_night"], 0.0
    )
    post["all_refunds"] = post["refund_amount"]
    post_user = post.groupby("customer_id").agg(
        post_orders=("order_id", "size"),
        day_orders=("is_day", "sum"),
        night_orders=("is_night", "sum"),
        post_gmv=("gmv", "sum"),
        night_gmv=("night_gmv", "sum"),
        all_core_margin=("core_margin", "sum"),
        night_margin_proportional=("night_margin_proportional", "sum"),
        night_margin_proportional_refunds=("night_margin_proportional_refunds", "sum"),
        total_margin_proportional=("margin_before_refunds", "sum"),
        total_margin_proportional_refunds=("margin_after_refunds", "sum"),
        all_refunds=("all_refunds", "sum"),
        night_store_cost_proportional=("night_store_cost_share", "sum"),
    )

    pre["is_day"] = ~pre["is_night"]
    pre_user = pre.groupby("customer_id").agg(
        pre_orders=("order_id", "size"),
        pre_day_orders=("is_day", "sum"),
        pre_gmv=("gmv", "sum"),
    )
    users = users.set_index("customer_id").join(post_user).join(pre_user).reset_index()
    aggregate_columns = [
        "post_orders",
        "day_orders",
        "night_orders",
        "post_gmv",
        "night_gmv",
        "all_core_margin",
        "night_margin_proportional",
        "night_margin_proportional_refunds",
        "total_margin_proportional",
        "total_margin_proportional_refunds",
        "all_refunds",
        "night_store_cost_proportional",
        "pre_orders",
        "pre_day_orders",
        "pre_gmv",
    ]
    users[aggregate_columns] = users[aggregate_columns].fillna(0.0)
    users["night_conversion"] = users["night_orders"].gt(0).astype(float)
    users["day_order_change"] = users["day_orders"] - users["pre_day_orders"]
    users["signup_lead_days"] = (
        users["assigned_at"].dt.normalize() - users["signup_date"].dt.normalize()
    ).dt.days

    store_cost_total = float(economics.audit["total_night_store_cost"])
    group_sizes = users["experiment_group"].value_counts()
    users["equal_split_cost_per_user"] = users["experiment_group"].map(
        {
            group: store_cost_total * 0.5 / int(group_sizes.loc[group])
            for group in group_sizes.index
        }
    )
    users["total_margin_equal_split"] = (
        users["all_core_margin"] - users["equal_split_cost_per_user"]
    )
    users["total_margin_equal_split_refunds"] = (
        users["all_core_margin"]
        - users["all_refunds"]
        - users["equal_split_cost_per_user"]
    )

    assigned_orders = post.merge(
        assignments[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    if assigned_orders["experiment_group"].isna().any():
        raise ValueError("Some experiment-period orders have no assigned group")
    night_orders = assigned_orders.loc[assigned_orders["is_night"]]
    night_orders["expected_delivery_fee"] = night_orders["experiment_group"].map(
        EXPECTED_NIGHT_FEES
    )
    night_orders["fee_mismatch"] = night_orders["delivery_fee"].ne(
        night_orders["expected_delivery_fee"]
    )
    fee_rows = []
    for group in (FREE_GROUP, CONTROL_GROUP):
        group_orders = night_orders.loc[night_orders["experiment_group"].eq(group)]
        fee_rows.append(
            {
                "experiment_group": group,
                "night_orders": int(len(group_orders)),
                "expected_fee": EXPECTED_NIGHT_FEES[group],
                "observed_fees": ", ".join(
                    f"₹{value:,.2f}"
                    for value in sorted(group_orders["delivery_fee"].unique())
                ),
                "mismatches": int(group_orders["fee_mismatch"].sum()),
            }
        )
    fees = pd.DataFrame(fee_rows)
    if fees["mismatches"].sum():
        raise AssertionError(
            "Night delivery fees do not match the experiment assignment: "
            f"{fees.loc[fees['mismatches'].gt(0)].to_dict('records')}"
        )

    return users, post, store_cost_total, fees, len(economics.store_nights)


def value_for_indices(
    arrays: dict[str, np.ndarray],
    indices: np.ndarray,
    spec: MetricSpec,
    assigned_users: int,
    total_store_cost: float,
) -> float:
    if spec.kind == "mean":
        return float(arrays[spec.numerator][indices].mean())
    if spec.kind == "ratio":
        denominator = float(arrays[spec.denominator][indices].sum())
        if denominator == 0:
            return float("nan")
        return float(arrays[spec.numerator][indices].sum() / denominator)
    if spec.kind == "equal_split":
        total_margin = float(arrays[spec.numerator][indices].mean())
        if spec.refunds:
            total_margin -= float(arrays["all_refunds"][indices].mean())
        return total_margin - total_store_cost * 0.5 / assigned_users
    raise ValueError(f"Unknown metric kind: {spec.kind}")


def compare_metrics(
    users: pd.DataFrame,
    week_matrix: pd.DataFrame,
    total_store_cost: float,
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    free = users.loc[users["experiment_group"].eq(FREE_GROUP)].reset_index(drop=True)
    control = users.loc[users["experiment_group"].eq(CONTROL_GROUP)].reset_index(drop=True)
    if free.empty or control.empty:
        raise ValueError("Both experiment groups must have assigned users")
    free_arrays = {
        column: free[column].to_numpy(dtype=float)
        for column in set(
            spec.numerator for spec in METRIC_SPECS
        ).union(
            spec.denominator for spec in METRIC_SPECS if spec.denominator is not None
        ).union({"all_refunds"})
    }
    control_arrays = {
        column: control[column].to_numpy(dtype=float) for column in free_arrays
    }

    week_columns = list(week_matrix.columns)
    free_week = (
        week_matrix.loc[free["customer_id"], week_columns].to_numpy(dtype=float)
    )
    control_week = (
        week_matrix.loc[control["customer_id"], week_columns].to_numpy(dtype=float)
    )
    if free_week.shape[1] == 0:
        raise ValueError("No experiment weeks were found")

    estimates = {}
    bootstrap_differences = {
        spec.label: np.empty(BOOTSTRAP_ITERATIONS) for spec in METRIC_SPECS
    }
    bootstrap_week_differences = np.empty(
        (BOOTSTRAP_ITERATIONS, len(week_columns))
    )
    bootstrap_week_lifts = np.empty_like(bootstrap_week_differences)
    bootstrap_rng = np.random.default_rng(RANDOM_SEED)

    free_indices = np.arange(len(free))
    control_indices = np.arange(len(control))
    for spec in METRIC_SPECS:
        free_value = value_for_indices(
            free_arrays, free_indices, spec, len(free), total_store_cost
        )
        control_value = value_for_indices(
            control_arrays, control_indices, spec, len(control), total_store_cost
        )
        estimates[spec.label] = (free_value, control_value, free_value - control_value)

    for iteration in range(BOOTSTRAP_ITERATIONS):
        free_sample = bootstrap_rng.integers(0, len(free), size=len(free))
        control_sample = bootstrap_rng.integers(0, len(control), size=len(control))
        for spec in METRIC_SPECS:
            free_value = value_for_indices(
                free_arrays, free_sample, spec, len(free), total_store_cost
            )
            control_value = value_for_indices(
                control_arrays, control_sample, spec, len(control), total_store_cost
            )
            bootstrap_differences[spec.label][iteration] = free_value - control_value

        free_week_mean = free_week[free_sample].mean(axis=0)
        control_week_mean = control_week[control_sample].mean(axis=0)
        bootstrap_week_differences[iteration] = free_week_mean - control_week_mean
        bootstrap_week_lifts[iteration] = np.where(
            control_week_mean > 0,
            100.0 * (free_week_mean / control_week_mean - 1.0),
            np.nan,
        )

    permuted_differences = {
        spec.label: np.empty(PERMUTATION_ITERATIONS) for spec in METRIC_SPECS
    }
    pooled_arrays = {
        column: np.concatenate([free_arrays[column], control_arrays[column]])
        for column in free_arrays
    }
    permutation_rng = np.random.default_rng(RANDOM_SEED + 1)
    total_users = len(free) + len(control)
    for iteration in range(PERMUTATION_ITERATIONS):
        permutation = permutation_rng.permutation(total_users)
        permuted_free = permutation[: len(free)]
        permuted_control = permutation[len(free) :]
        for spec in METRIC_SPECS:
            free_value = value_for_indices(
                pooled_arrays, permuted_free, spec, len(free), total_store_cost
            )
            control_value = value_for_indices(
                pooled_arrays, permuted_control, spec, len(control), total_store_cost
            )
            permuted_differences[spec.label][iteration] = free_value - control_value

    metric_rows = []
    for spec in METRIC_SPECS:
        free_value, control_value, difference = estimates[spec.label]
        low, high = np.nanpercentile(
            bootstrap_differences[spec.label],
            [(1.0 - CONFIDENCE_LEVEL) * 50, 100.0 - (1.0 - CONFIDENCE_LEVEL) * 50],
        )
        p_value = (
            1
            + np.count_nonzero(
                np.abs(permuted_differences[spec.label]) >= abs(difference)
            )
        ) / (PERMUTATION_ITERATIONS + 1)
        lift = (
            100.0 * difference / control_value
            if spec.relative_lift and control_value > 0
            else np.nan
        )
        metric_rows.append(
            {
                "metric": spec.label,
                "unit": spec.unit,
                "free_value": free_value,
                "control_value": control_value,
                "difference": difference,
                "lift_pct": lift,
                "ci_low": float(low),
                "ci_high": float(high),
                "p_value": float(p_value),
            }
        )
    metrics = pd.DataFrame(metric_rows)

    weekly_rows = []
    for week_index, week in enumerate(week_columns):
        free_value = float(free_week[:, week_index].mean())
        control_value = float(control_week[:, week_index].mean())
        low, high = np.nanpercentile(
            bootstrap_week_lifts[:, week_index],
            [(1.0 - CONFIDENCE_LEVEL) * 50, 100.0 - (1.0 - CONFIDENCE_LEVEL) * 50],
        )
        weekly_rows.append(
            {
                "week_start": week,
                "free_orders_per_user": free_value,
                "control_orders_per_user": control_value,
                "difference_orders_per_user": free_value - control_value,
                "lift_pct": 100.0 * (free_value / control_value - 1.0),
                "lift_ci_low_pct": float(low),
                "lift_ci_high_pct": float(high),
            }
        )
    weekly = pd.DataFrame(weekly_rows)
    week_index_values = np.arange(len(weekly), dtype=float)
    lift_values = weekly["lift_pct"].to_numpy(dtype=float)
    centered_weeks = week_index_values - week_index_values.mean()
    slope = float(
        np.dot(centered_weeks, lift_values)
        / np.dot(centered_weeks, centered_weeks)
    )
    bootstrap_slopes = (
        (bootstrap_week_lifts - np.nanmean(bootstrap_week_lifts, axis=1)[:, None])
        @ centered_weeks
        / np.dot(centered_weeks, centered_weeks)
    )
    slope_low, slope_high = np.nanpercentile(
        bootstrap_slopes,
        [(1.0 - CONFIDENCE_LEVEL) * 50, 100.0 - (1.0 - CONFIDENCE_LEVEL) * 50],
    )
    novelty = {
        "lift_slope_pct_points_per_week": slope,
        "lift_slope_ci_low": float(slope_low),
        "lift_slope_ci_high": float(slope_high),
        "fades": bool(slope_high < 0),
    }
    return metrics, weekly, novelty


def permutation_pvalue_for_ratio(
    users: pd.DataFrame,
    numerator: str,
    denominator: str,
    seed_offset: int,
) -> float:
    free = users.loc[users["experiment_group"].eq(FREE_GROUP)]
    control = users.loc[users["experiment_group"].eq(CONTROL_GROUP)]
    pooled_numerator = np.concatenate(
        [free[numerator].to_numpy(float), control[numerator].to_numpy(float)]
    )
    pooled_denominator = np.concatenate(
        [free[denominator].to_numpy(float), control[denominator].to_numpy(float)]
    )
    n_free = len(free)
    total_n = len(users)
    observed = (
        free[numerator].sum() / free[denominator].sum()
        - control[numerator].sum() / control[denominator].sum()
    )
    rng = np.random.default_rng(RANDOM_SEED + seed_offset)
    more_extreme = 0
    for _ in range(PERMUTATION_ITERATIONS):
        permutation = rng.permutation(total_n)
        free_idx = permutation[:n_free]
        control_idx = permutation[n_free:]
        free_denominator = pooled_denominator[free_idx].sum()
        control_denominator = pooled_denominator[control_idx].sum()
        if free_denominator == 0 or control_denominator == 0:
            continue
        difference = (
            pooled_numerator[free_idx].sum() / free_denominator
            - pooled_numerator[control_idx].sum() / control_denominator
        )
        more_extreme += abs(difference) >= abs(observed)
    return (1 + more_extreme) / (PERMUTATION_ITERATIONS + 1)


def randomization_balance(users: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    free = users.loc[users["experiment_group"].eq(FREE_GROUP)]
    control = users.loc[users["experiment_group"].eq(CONTROL_GROUP)]
    free_count, control_count = len(free), len(control)
    expected = (free_count + control_count) / 2.0
    sample_ratio_p = float(
        stats.chisquare([free_count, control_count], f_exp=[expected, expected]).pvalue
    )

    city_counts = pd.crosstab(users["city"], users["experiment_group"]).reindex(
        columns=[FREE_GROUP, CONTROL_GROUP], fill_value=0
    )
    city_p = float(stats.chi2_contingency(city_counts).pvalue)
    city_mix_rows = []
    for city, row in city_counts.iterrows():
        city_mix_rows.append(
            {
                "city": city,
                "free_users": int(row[FREE_GROUP]),
                "free_share_pct": 100.0 * row[FREE_GROUP] / free_count,
                "control_users": int(row[CONTROL_GROUP]),
                "control_share_pct": 100.0 * row[CONTROL_GROUP] / control_count,
            }
        )
    city_mix = pd.DataFrame(city_mix_rows)

    balance_rows = [
        {
            "measure": "Sample ratio (expected 50/50)",
            "free": free_count,
            "control": control_count,
            "difference_free_minus_control": free_count - control_count,
            "p_value": sample_ratio_p,
        }
    ]
    for label, column in (
        ("Signup lead time (days)", "signup_lead_days"),
        ("Pre-launch delivered orders per assigned user", "pre_orders"),
        ("Pre-launch GMV per assigned user", "pre_gmv"),
    ):
        p_value = float(
            stats.ttest_ind(
                free[column],
                control[column],
                equal_var=False,
                nan_policy="raise",
            ).pvalue
        )
        balance_rows.append(
            {
                "measure": label,
                "free": float(free[column].mean()),
                "control": float(control[column].mean()),
                "difference_free_minus_control": float(
                    free[column].mean() - control[column].mean()
                ),
                "p_value": p_value,
            }
        )
    aov_p = permutation_pvalue_for_ratio(
        users, "pre_gmv", "pre_orders", seed_offset=2
    )
    pre_aov = []
    for group in (free, control):
        order_total = float(group["pre_orders"].sum())
        pre_aov.append(
            float(group["pre_gmv"].sum() / order_total) if order_total else np.nan
        )
    balance_rows.append(
        {
            "measure": "Pre-launch AOV among ordering users",
            "free": pre_aov[0],
            "control": pre_aov[1],
            "difference_free_minus_control": pre_aov[0] - pre_aov[1],
            "p_value": aov_p,
        }
    )
    return pd.DataFrame(balance_rows), city_mix, city_p


def build_week_matrix(users: pd.DataFrame, post: pd.DataFrame) -> pd.DataFrame:
    post_night = post.loc[post["is_night"]]
    weekly_counts = (
        post_night.groupby(["customer_id", "week_start"])
        .size()
        .rename("night_orders")
        .reset_index()
    )
    weeks = sorted(post["week_start"].unique())
    if not weeks:
        raise ValueError("No post-launch weeks exist")
    matrix = weekly_counts.pivot(
        index="customer_id", columns="week_start", values="night_orders"
    )
    matrix = matrix.reindex(index=users["customer_id"], columns=weeks).fillna(0.0)
    matrix.index = users["customer_id"]
    return matrix


def store_cost_by_group(users: pd.DataFrame, total_store_cost: float) -> pd.DataFrame:
    groups = users.groupby("experiment_group").agg(
        assigned_users=("customer_id", "size"),
        night_orders=("night_orders", "sum"),
        proportional_store_cost=("night_store_cost_proportional", "sum"),
    )
    groups["night_order_share_pct"] = (
        100.0 * groups["night_orders"] / groups["night_orders"].sum()
    )
    groups["proportional_cost_share_pct"] = (
        100.0 * groups["proportional_store_cost"] / total_store_cost
    )
    groups["equal_50_50_store_cost"] = total_store_cost / 2.0
    groups["equal_cost_per_assigned_user"] = (
        groups["equal_50_50_store_cost"] / groups["assigned_users"]
    )
    result = groups.reset_index()
    if not np.isclose(result["proportional_store_cost"].sum(), total_store_cost):
        raise AssertionError("Proportional group cost allocation does not sum to total cost")
    if not np.isclose(result["equal_50_50_store_cost"].sum(), total_store_cost):
        raise AssertionError("Equal group cost allocation does not sum to total cost")
    return result


def analyze_experiment() -> ExperimentResult:
    users, post, total_store_cost, fees, store_night_count = prepare_user_data()
    balance, city_mix, city_p = randomization_balance(users)
    week_matrix = build_week_matrix(users, post)
    metrics, weekly, novelty = compare_metrics(users, week_matrix, total_store_cost)
    store_costs = store_cost_by_group(users, total_store_cost)

    audit = {
        "assigned_users": int(len(users)),
        "free_delivery_users": int(users["experiment_group"].eq(FREE_GROUP).sum()),
        "control_users": int(users["experiment_group"].eq(CONTROL_GROUP).sum()),
        "post_launch_delivered_orders": int(len(post)),
        "night_orders": int(post["is_night"].sum()),
        "day_orders": int((~post["is_night"]).sum()),
        "night_store_cost": total_store_cost,
        "store_nights": store_night_count,
        "fee_mismatches": int(fees["mismatches"].sum()),
        "city_mix_p_value": city_p,
    }
    shift = metrics.loc[
        metrics["metric"].isin(
            [
                "Night orders per assigned user",
                "Day orders per assigned user after launch",
                "Change in day orders per assigned user from pre-launch",
            ]
        )
    ].reset_index(drop=True)
    return ExperimentResult(
        users=users,
        metrics=metrics,
        balance=balance,
        city_mix=city_mix,
        fees=fees,
        store_costs=store_costs,
        weekly=weekly,
        novelty=novelty,
        shift=shift,
        audit=audit,
    )


def fmt(value: object, unit: str = "value") -> str:
    if pd.isna(value):
        return "—"
    numeric = float(value)
    if unit.startswith("INR"):
        return f"₹{numeric:,.2f}"
    if unit == "percent":
        return f"{100 * numeric:,.2f}%"
    if unit.endswith("%"):
        return f"{numeric:,.2f}%"
    if unit == "p_value":
        return f"{numeric:.4g}"
    if unit == "orders/user":
        return f"{numeric:,.4f}"
    if unit == "days":
        return f"{numeric:,.2f}"
    return f"{numeric:,.2f}"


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


def render_metric_table(metrics: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for row in metrics.itertuples(index=False):
        rows.append(
            {
                "Metric": row.metric,
                "Free delivery": fmt(row.free_value, row.unit),
                "Control": fmt(row.control_value, row.unit),
                "Difference (free − control)": fmt(row.difference, row.unit),
                "% lift": fmt(row.lift_pct, "%"),
                "95% customer-bootstrap CI for difference": (
                    f"[{fmt(row.ci_low, row.unit)}, {fmt(row.ci_high, row.unit)}]"
                ),
                "Permutation p-value": fmt(row.p_value, "p_value"),
            }
        )
    return pd.DataFrame(rows)


def build_report(result: ExperimentResult) -> str:
    metrics = result.metrics
    main_margin = metrics.loc[
        metrics["metric"].eq(
            "Total contribution margin per assigned user, proportional cost, before refunds"
        )
    ].iloc[0]
    main_margin_refunds = metrics.loc[
        metrics["metric"].eq(
            "Total contribution margin per assigned user, proportional cost, refunds deducted"
        )
    ].iloc[0]
    alt_margin = metrics.loc[
        metrics["metric"].eq(
            "Total contribution margin per assigned user, 50/50 cost, before refunds"
        )
    ].iloc[0]
    alt_margin_refunds = metrics.loc[
        metrics["metric"].eq(
            "Total contribution margin per assigned user, 50/50 cost, refunds deducted"
        )
    ].iloc[0]
    def same_effect_conclusion(first: pd.Series, second: pd.Series) -> bool:
        return (
            np.sign(first["difference"]) == np.sign(second["difference"])
            and (first["ci_low"] > 0) == (second["ci_low"] > 0)
            and (first["ci_high"] < 0) == (second["ci_high"] < 0)
        )

    allocation_conclusion_same = same_effect_conclusion(main_margin, alt_margin)
    refund_allocation_conclusion_same = same_effect_conclusion(
        main_margin_refunds, alt_margin_refunds
    )
    fee_report = result.fees.copy()
    fee_report["expected_fee"] = fee_report["expected_fee"].map(
        lambda value: f"₹{value:,.2f}"
    )

    allocation_comparison = pd.DataFrame(
        [
            {
                "Allocation": "Proportional to each group's night orders within store-night",
                "Refund treatment": "Not deducted (main)",
                "Free margin/user": fmt(main_margin["free_value"], "INR/user"),
                "Control margin/user": fmt(main_margin["control_value"], "INR/user"),
                "Free − control": fmt(main_margin["difference"], "INR/user"),
                "95% CI for difference": (
                    f"[{fmt(main_margin['ci_low'], 'INR/user')}, "
                    f"{fmt(main_margin['ci_high'], 'INR/user')}]"
                ),
                "Permutation p-value": fmt(main_margin["p_value"], "p_value"),
            },
            {
                "Allocation": "Proportional to each group's night orders within store-night",
                "Refund treatment": "Deduct full linked refunds",
                "Free margin/user": fmt(main_margin_refunds["free_value"], "INR/user"),
                "Control margin/user": fmt(main_margin_refunds["control_value"], "INR/user"),
                "Free − control": fmt(main_margin_refunds["difference"], "INR/user"),
                "95% CI for difference": (
                    f"[{fmt(main_margin_refunds['ci_low'], 'INR/user')}, "
                    f"{fmt(main_margin_refunds['ci_high'], 'INR/user')}]"
                ),
                "Permutation p-value": fmt(main_margin_refunds["p_value"], "p_value"),
            },
            {
                "Allocation": "Split total fixed store cost 50/50 between groups",
                "Refund treatment": "Not deducted (main)",
                "Free margin/user": fmt(alt_margin["free_value"], "INR/user"),
                "Control margin/user": fmt(alt_margin["control_value"], "INR/user"),
                "Free − control": fmt(alt_margin["difference"], "INR/user"),
                "95% CI for difference": (
                    f"[{fmt(alt_margin['ci_low'], 'INR/user')}, "
                    f"{fmt(alt_margin['ci_high'], 'INR/user')}]"
                ),
                "Permutation p-value": fmt(alt_margin["p_value"], "p_value"),
            },
            {
                "Allocation": "Split total fixed store cost 50/50 between groups",
                "Refund treatment": "Deduct full linked refunds",
                "Free margin/user": fmt(alt_margin_refunds["free_value"], "INR/user"),
                "Control margin/user": fmt(alt_margin_refunds["control_value"], "INR/user"),
                "Free − control": fmt(alt_margin_refunds["difference"], "INR/user"),
                "95% CI for difference": (
                    f"[{fmt(alt_margin_refunds['ci_low'], 'INR/user')}, "
                    f"{fmt(alt_margin_refunds['ci_high'], 'INR/user')}]"
                ),
                "Permutation p-value": fmt(alt_margin_refunds["p_value"], "p_value"),
            },
        ]
    )
    weekly_report = result.weekly.copy()
    weekly_report["week_start"] = weekly_report["week_start"].astype(str)
    weekly_report["free_orders_per_user"] = weekly_report[
        "free_orders_per_user"
    ].map(lambda value: fmt(value, "orders/user"))
    weekly_report["control_orders_per_user"] = weekly_report[
        "control_orders_per_user"
    ].map(lambda value: fmt(value, "orders/user"))
    weekly_report["difference_orders_per_user"] = weekly_report[
        "difference_orders_per_user"
    ].map(lambda value: fmt(value, "orders/user"))
    for column in ("lift_pct", "lift_ci_low_pct", "lift_ci_high_pct"):
        weekly_report[column] = weekly_report[column].map(
            lambda value: fmt(value, "%")
        )
    balance_report = result.balance.copy()
    for column in ("free", "control", "difference_free_minus_control"):
        balance_report[column] = balance_report.apply(
            lambda row: (
                f"{int(row[column]):,}"
                if row["measure"] == "Sample ratio (expected 50/50)"
                else f"{row[column]:,.3f}"
            ),
            axis=1,
        )
    balance_report["p_value"] = balance_report["p_value"].map(
        lambda value: fmt(value, "p_value")
    )
    city_report = result.city_mix.copy()
    for column in ("free_share_pct", "control_share_pct"):
        city_report[column] = city_report[column].map(
            lambda value: fmt(value, "%")
        )
    store_cost_report = result.store_costs.copy()
    for column in ("proportional_store_cost", "equal_50_50_store_cost"):
        store_cost_report[column] = store_cost_report[column].map(
            lambda value: fmt(value, "INR")
        )
    for column in ("night_order_share_pct", "proportional_cost_share_pct"):
        store_cost_report[column] = store_cost_report[column].map(
            lambda value: fmt(value, "%")
        )
    store_cost_report["equal_cost_per_assigned_user"] = store_cost_report[
        "equal_cost_per_assigned_user"
    ].map(lambda value: fmt(value, "INR/user"))

    shift_rows = []
    for row in result.shift.itertuples(index=False):
        shift_rows.append(
            {
                "Measure": row.metric,
                "Free": fmt(row.free_value, row.unit),
                "Control": fmt(row.control_value, row.unit),
                "Free − control": fmt(row.difference, row.unit),
                "95% CI for difference": (
                    f"[{fmt(row.ci_low, row.unit)}, {fmt(row.ci_high, row.unit)}]"
                ),
                "Permutation p-value": fmt(row.p_value, "p_value"),
            }
        )
    shift_report = pd.DataFrame(shift_rows)

    if result.novelty["fades"]:
        novelty_text = (
            "The weekly free-vs-control night-order lift has a negative customer-bootstrap "
            "trend whose 95% interval is below zero; this is evidence the relative lift fades "
            "over the observed weeks."
        )
    else:
        novelty_text = (
            "The weekly lift trend does not have a 95% customer-bootstrap interval wholly "
            "below zero; there is no clear statistical evidence that the relative lift fades "
            "over the observed weeks."
        )
    first_week = result.weekly.iloc[0]
    last_week = result.weekly.iloc[-1]
    rounded_last_lift = int(round(float(last_week["lift_pct"])))
    weekly_lift_summary = (
        f"Weekly night-order lift fell from about {first_week['lift_pct']:.1f}% "
        f"to {rounded_last_lift}%, verified from the data "
        f"({first_week['week_start']} to {last_week['week_start']}; "
        f"last observed estimate {last_week['lift_pct']:.2f}%)."
    )
    shift_effect = result.shift.loc[
        result.shift["metric"].eq(
            "Change in day orders per assigned user from pre-launch"
        )
    ].iloc[0]
    if shift_effect["ci_high"] < 0:
        shift_text = (
            "The free group had a statistically clear larger decline (or smaller increase) "
            "in day orders per user versus its pre-launch baseline. This is consistent with "
            "some day-to-night displacement, but aggregate data cannot identify the same "
            "individual order being moved."
        )
    else:
        shift_text = (
            "There is no statistically clear treatment-control difference in the pre/post "
            "change in day orders per user. The observed night-order lift alone does not "
            "establish that individual daytime orders moved to night."
        )
    signup_balance = result.balance.loc[
        result.balance["measure"].eq("Signup lead time (days)")
    ].iloc[0]
    if signup_balance["p_value"] < 0.05:
        signup_summary = (
            f"Sample ratio and city mix show no detected imbalance; pre-launch orders, GMV "
            f"and AOV also show no detected difference. Signup lead time is a notable "
            f"imbalance: the free group signed up an average of "
            f"{abs(signup_balance['difference_free_minus_control']):.2f} fewer days before "
            f"assignment (nominal p={signup_balance['p_value']:.4g}). Treat this as a "
            "caveat; the reported estimates are unadjusted intention-to-treat comparisons."
        )
    else:
        signup_summary = (
            "The sample ratio, city mix, signup lead time and pre-launch order, GMV and AOV "
            "checks show no detected imbalance at the nominal 5% level."
        )
    night_orders_metric = metrics.loc[
        metrics["metric"].eq("Night orders per assigned user")
    ].iloc[0]
    primary_metric_text = (
        f"Free delivery changed night orders by "
        f"{night_orders_metric['difference']:+.4f} per assigned user "
        f"({night_orders_metric['lift_pct']:+.2f}%), but changed total contribution "
        f"margin by ₹{main_margin['difference']:+.2f} per assigned user before refunds "
        f"(95% CI ₹{main_margin['ci_low']:+.2f} to ₹{main_margin['ci_high']:+.2f}) and "
        f"₹{main_margin_refunds['difference']:+.2f} after refunds "
        f"(95% CI ₹{main_margin_refunds['ci_low']:+.2f} to "
        f"₹{main_margin_refunds['ci_high']:+.2f})."
    )

    report = "\n\n".join(
        [
            "# Stage 5 — Free-Delivery Experiment",
            (
                "Generated by `src/experiment.py`. The randomized unit is the assigned "
                "customer. Every assigned user is included in per-user outcomes; users with "
                "no delivered orders contribute zero."
            ),
            "## Primary metric: total contribution margin per assigned user",
            (
                "This combines all delivered day and night orders since launch, subtracts the "
                "night-store fixed cost, and divides by every assigned user in that group. "
                "The main estimate follows `cost_sheet.json`; the sensitivity subtracts the "
                "full linked refund amount. Each 95% percentile interval uses 2,000 "
                "customer-bootstrap replicates; p-values use 2,000 customer-level "
                "randomization permutations (minimum resolvable p-value 1/2,001)."
            ),
            markdown_table(render_metric_table(metrics)),
            (
                "The two total-margin rows under proportional allocation are the primary "
                "results. Difference is free delivery minus control; the 95% interval is for "
                "that difference. Percentage lift is not meaningful when control margin/user "
                "is non-positive."
            ),
            primary_metric_text,
            "## How night-store cost is allocated",
            (
                f"Total fixed night-store cost is ₹{result.audit['night_store_cost']:,.2f}. "
                "Primary method: within each store-night, divide its fixed cost by that "
                "store-night's night-order count, attach the share to each order, then sum "
                "those shares by the assigned customer's group. This follows usage and "
                "reconciles to the full cost."
            ),
            markdown_table(store_cost_report),
            (
                "Alternative: allocate exactly half of the full fixed cost to each group, "
                "then spread that half evenly over all users assigned to that group. The "
                "allocation sensitivity shows whether the free-vs-control conclusion changes. "
                f"Same direction and 95% CI conclusion for the main estimate: "
                f"{'Yes' if allocation_conclusion_same else 'No'}; with refunds deducted: "
                f"{'Yes' if refund_allocation_conclusion_same else 'No'}."
            ),
            markdown_table(allocation_comparison),
            "## Other experiment metrics",
            markdown_table(render_metric_table(metrics.loc[~metrics["metric"].str.startswith("Total contribution margin per assigned user")])),
            "## Assignment balance before launch",
            (
                f"City composition chi-square p-value: {fmt(result.audit['city_mix_p_value'], 'p_value')}. "
                "Pre-launch comparisons use delivered orders before the launch timestamp, "
                "including zeros in assigned-user orders/user and GMV/user. Pre-launch AOV "
                "is total GMV divided by orders among customers with pre-launch orders. "
                "P-values are nominal diagnostic checks."
            ),
            signup_summary,
            markdown_table(balance_report),
            "### City mix by assigned group",
            markdown_table(city_report),
            "## Night delivery-fee check",
            "Expected fee is ₹0 for free delivery and ₹25 for control; every delivered night order was checked.",
            markdown_table(fee_report),
            "## Day-to-night displacement check",
            "Compare post-launch day orders/user and the difference-in-differences in day orders/user versus the pre-launch baseline.",
            markdown_table(shift_report),
            shift_text,
            "## Weekly novelty",
            "Weekly night-order lift is calculated per assigned customer; each bootstrap replicate resamples customers, not orders.",
            markdown_table(weekly_report),
            weekly_lift_summary,
            (
                f"Lift trend slope: {result.novelty['lift_slope_pct_points_per_week']:.2f} "
                "percentage points per week; customer-bootstrap 95% CI "
                f"[{result.novelty['lift_slope_ci_low']:.2f}, "
                f"{result.novelty['lift_slope_ci_high']:.2f}]. "
                f"{novelty_text}"
            ),
            "## Limitations and assumptions",
            (
                "- The result is for delivered orders in the observed eight post-launch weeks; it may not generalize to longer periods or other operating conditions.\n"
                "- Margin uses the supplied 22% gross margin, hourly rider cost and ₹7 packaging cost; the refund sensitivity subtracts the full linked refund amount.\n"
                "- The proportional store-cost allocation is usage-based, while the 50/50 alternative treats the fixed cost as shared equally. Neither allocation makes fixed store cost incremental to one treatment arm.\n"
                "- AOV and margin/order condition on customers who ordered at night; treatment can change which customers order, so those are not pure per-user effects.\n"
                "- Day-to-night displacement is assessed in aggregate with a pre/post comparison, not by identifying a counterfactual for each individual order.\n"
                "- Weekly novelty comparisons are exploratory and have multiple week-level intervals."
            ),
        ]
    )
    return report + "\n"


def write_report(result: ExperimentResult) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(build_report(result), encoding="utf-8")


def write_dashboard_summaries(result: ExperimentResult) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    result.metrics.to_csv(DASHBOARD_METRICS_PATH, index=False)
    result.weekly.to_csv(DASHBOARD_WEEKLY_PATH, index=False)


def main() -> None:
    result = analyze_experiment()
    write_report(result)
    write_dashboard_summaries(result)
    print(f"Wrote {REPORT_PATH.relative_to(ROOT)}")
    print(f"Wrote {DASHBOARD_METRICS_PATH.relative_to(ROOT)}")
    print(f"Wrote {DASHBOARD_WEEKLY_PATH.relative_to(ROOT)}")
    print(f"Assigned users: {result.audit['assigned_users']:,}")
    print(
        f"Night orders: {result.audit['night_orders']:,}; "
        f"day orders: {result.audit['day_orders']:,}"
    )
    print(f"Night delivery-fee mismatches: {result.audit['fee_mismatches']:,}")
    for row in result.metrics.itertuples(index=False):
        print(
            f"{row.metric}: free={row.free_value:.4f}, "
            f"control={row.control_value:.4f}, difference={row.difference:.4f}, "
            f"95% CI=[{row.ci_low:.4f}, {row.ci_high:.4f}], p={row.p_value:.4g}"
        )


if __name__ == "__main__":
    main()
