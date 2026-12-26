"""Calculate and report order-level unit economics from the cleaned data."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORT_PATH = ROOT / "reports" / "unit_economics.md"
LAUNCH_DATE = pd.Timestamp("2026-09-28").date()
TIMEZONE = "Asia/Kolkata"
HOUR_BANDS = ["00-04", "04-12", "12-17", "17-22", "22-24"]


@dataclass
class EconomicsResult:
    orders: pd.DataFrame
    store_nights: pd.DataFrame
    summary: pd.DataFrame
    by_hour: pd.DataFrame
    by_city: pd.DataFrame
    by_week: pd.DataFrame
    samples: pd.DataFrame
    audit: dict[str, float | int]
    cost_sheet: dict[str, float | str]


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    orders = pd.read_parquet(PROCESSED_DIR / "orders_clean.parquet")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    rider_costs = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    return orders, stores, rider_costs, cost_sheet


def build_economics() -> EconomicsResult:
    orders, stores, rider_costs, cost_sheet = load_inputs()

    stores["night_enabled"] = (
        stores["night_enabled"].astype(str).str.strip().str.casefold().map(
            {"true": True, "false": False}
        )
    )
    if stores["night_enabled"].isna().any():
        raise ValueError("stores.csv contains an unrecognized night_enabled value")

    rider_cost_by_hour = rider_costs.set_index("hour")["rider_cost_per_order"]
    orders = orders.copy()
    orders["hour"] = orders["created_at_ist"].dt.hour
    orders["order_date"] = orders["created_at_ist"].dt.date
    orders["is_night"] = orders["hour"].lt(4)
    orders["since_launch"] = orders["order_date"].ge(LAUNCH_DATE)
    orders["rider_cost"] = orders["hour"].map(rider_cost_by_hour)
    if orders["rider_cost"].isna().any():
        raise ValueError("No rider cost was found for one or more order hours")
    orders["hour_band"] = pd.cut(
        orders["hour"],
        bins=[0, 4, 12, 17, 22, 24],
        labels=HOUR_BANDS,
        right=False,
        include_lowest=True,
    )
    orders["week_start"] = (
        orders["created_at_ist"].dt.normalize()
        - pd.to_timedelta(orders["created_at_ist"].dt.day_of_week, unit="D")
    ).dt.date

    launch_orders = orders.loc[orders["since_launch"]]
    if launch_orders.empty:
        raise ValueError("No delivered orders exist on or after the launch date")
    calendar = pd.date_range(
        start=LAUNCH_DATE,
        end=orders["order_date"].max(),
        freq="D",
    ).date
    night_stores = stores.loc[
        stores["night_enabled"], ["store_id", "city"]
    ].copy()
    if night_stores.empty:
        raise ValueError("No night-enabled stores were found")

    night_order_mask = orders["since_launch"] & orders["is_night"]
    night_orders = orders.loc[night_order_mask, ["store_id", "order_date"]]
    order_counts = night_orders.groupby(["store_id", "order_date"]).size()
    store_night_index = pd.MultiIndex.from_product(
        [night_stores["store_id"], calendar], names=["store_id", "order_date"]
    )
    store_nights = store_night_index.to_frame(index=False)
    store_nights["night_order_count"] = order_counts.reindex(
        store_night_index, fill_value=0
    ).to_numpy()
    night_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    store_nights["store_night_cost"] = night_cost
    store_nights["empty_cost"] = store_nights["night_order_count"].eq(0).map(
        {True: night_cost, False: 0.0}
    )
    store_nights["cost_share_per_order"] = (
        night_cost / store_nights["night_order_count"].replace(0, pd.NA)
    ).fillna(0.0)
    store_nights = store_nights.merge(
        night_stores, on="store_id", how="left", validate="many_to_one"
    )
    store_nights["week_start"] = pd.to_datetime(
        store_nights["order_date"]
    ).dt.to_period("W-SUN").dt.start_time.dt.date

    orders["night_store_cost_share"] = 0.0
    cost_shares = store_nights.set_index(
        ["store_id", "order_date"]
    )["cost_share_per_order"]
    night_order_keys = pd.MultiIndex.from_frame(
        orders.loc[night_order_mask, ["store_id", "order_date"]]
    )
    orders.loc[night_order_mask, "night_store_cost_share"] = night_order_keys.map(
        cost_shares
    ).to_numpy()

    margin_rate = float(cost_sheet["gross_margin_on_goods"])
    packaging_cost = float(cost_sheet["packaging_cost_per_order"])
    orders["core_margin"] = (
        margin_rate * (orders["gmv"] - orders["discount"])
        + orders["delivery_fee"]
        - orders["rider_cost"]
        - packaging_cost
    )
    orders["margin_before_refunds"] = (
        orders["core_margin"] - orders["night_store_cost_share"]
    )
    orders["margin_after_refunds"] = (
        orders["margin_before_refunds"] - orders["refund_amount"]
    )

    cells_total = float(store_nights["store_night_cost"].sum())
    allocated_cost = float(
        (store_nights["cost_share_per_order"] * store_nights["night_order_count"]).sum()
    )
    empty_cost = float(store_nights["empty_cost"].sum())
    expected_total = len(night_stores) * len(calendar) * night_cost
    if abs(cells_total - expected_total) > 1e-8:
        raise AssertionError("Store-night cost does not equal stores × nights × unit cost")
    if abs(allocated_cost + empty_cost - expected_total) > 1e-8:
        raise AssertionError("Allocated plus empty-store cost does not reconcile")
    if abs(allocated_cost - expected_total) > 1e-8 and empty_cost == 0:
        raise AssertionError("Allocated store cost does not equal total store-night cost")

    summary = summarize_segments(launch_orders=orders.loc[orders["since_launch"]], total_cost=expected_total)
    by_hour = summarize_by_hour(orders.loc[orders["since_launch"]])
    by_city = summarize_by_city(
        orders.loc[orders["since_launch"]],
        store_nights,
    )
    by_week = summarize_by_week(orders.loc[orders["since_launch"]], store_nights)
    samples = make_samples(orders.loc[night_order_mask])
    audit = {
        "night_enabled_stores": int(len(night_stores)),
        "calendar_nights": int(len(calendar)),
        "night_orders_since_launch": int(night_order_mask.sum()),
        "occupied_store_nights": int(store_nights["night_order_count"].gt(0).sum()),
        "empty_store_nights": int(store_nights["night_order_count"].eq(0).sum()),
        "allocated_store_cost": allocated_cost,
        "empty_store_night_cost": empty_cost,
        "total_night_store_cost": expected_total,
    }

    return EconomicsResult(
        orders=orders,
        store_nights=store_nights,
        summary=summary,
        by_hour=by_hour,
        by_city=by_city,
        by_week=by_week,
        samples=samples,
        audit=audit,
        cost_sheet=cost_sheet,
    )


def summarize_segments(launch_orders: pd.DataFrame, total_cost: float) -> pd.DataFrame:
    rows = []
    for label, night in (("Night", True), ("Day", False)):
        segment = launch_orders.loc[launch_orders["is_night"].eq(night)]
        if segment.empty:
            raise ValueError(f"No {label.lower()} orders exist since launch")
        store_cost = total_cost if night else 0.0
        main_total = float(segment["core_margin"].sum() - store_cost)
        refund_total = float(
            segment["core_margin"].sum()
            - segment["refund_amount"].sum()
            - store_cost
        )
        rows.append(
            {
                "period": label,
                "orders": int(len(segment)),
                "gmv": float(segment["gmv"].sum()),
                "refunds": float(segment["refund_amount"].sum()),
                "store_cost": store_cost,
                "contribution_total_no_refunds": main_total,
                "margin_per_order_no_refunds": main_total / len(segment),
                "contribution_total_with_refunds": refund_total,
                "margin_per_order_with_refunds": refund_total / len(segment),
            }
        )
    return pd.DataFrame(rows)


def summarize_by_hour(launch_orders: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for band, group in launch_orders.groupby("hour_band", observed=True, sort=True):
        order_count = len(group)
        main_total = float(
            group["core_margin"].sum() - group["night_store_cost_share"].sum()
        )
        refund_total = main_total - float(group["refund_amount"].sum())
        rows.append(
            {
                "hour_band": str(band),
                "orders": order_count,
                "gmv": float(group["gmv"].sum()),
                "allocated_store_cost": float(group["night_store_cost_share"].sum()),
                "margin_per_order_no_refunds": main_total / order_count,
                "margin_per_order_with_refunds": refund_total / order_count,
            }
        )
    return pd.DataFrame(rows)


def summarize_by_city(
    launch_orders: pd.DataFrame,
    store_nights: pd.DataFrame,
) -> pd.DataFrame:
    rows = []
    city_costs = (
        store_nights.groupby("city")["store_night_cost"].sum().to_dict()
    )
    for city, city_orders in launch_orders.groupby("city", sort=True):
        for label, night in (("Night", True), ("Day", False)):
            group = city_orders.loc[city_orders["is_night"].eq(night)]
            if group.empty:
                continue
            store_cost = float(city_costs.get(city, 0.0)) if night else 0.0
            main_total = float(group["core_margin"].sum() - store_cost)
            refund_total = main_total - float(group["refund_amount"].sum())
            rows.append(
                {
                    "city": city,
                    "period": label,
                    "orders": int(len(group)),
                    "store_cost": store_cost,
                    "margin_per_order_no_refunds": main_total / len(group),
                    "margin_per_order_with_refunds": refund_total / len(group),
                }
            )
    result = pd.DataFrame(rows)
    return result.sort_values(["period", "city"]).reset_index(drop=True)


def summarize_by_week(
    launch_orders: pd.DataFrame,
    store_nights: pd.DataFrame,
) -> pd.DataFrame:
    weekly_cost = store_nights.groupby("week_start")["store_night_cost"].sum()
    rows = []
    for week_start, group in launch_orders.groupby("week_start", sort=True):
        store_cost = float(weekly_cost.get(week_start, 0.0))
        main_total = float(
            group["core_margin"].sum() - group["night_store_cost_share"].sum()
        )
        # Empty store-nights remain an expense even though no order can carry their share.
        empty_cost = float(
            store_nights.loc[
                store_nights["week_start"].eq(week_start), "empty_cost"
            ].sum()
        )
        main_total -= empty_cost
        refund_total = main_total - float(group["refund_amount"].sum())
        rows.append(
            {
                "week_start": week_start,
                "orders": int(len(group)),
                "gmv": float(group["gmv"].sum()),
                "store_cost": store_cost,
                "margin_per_order_no_refunds": main_total / len(group),
                "margin_per_order_with_refunds": refund_total / len(group),
            }
        )
    return pd.DataFrame(rows)


def make_samples(night_orders: pd.DataFrame) -> pd.DataFrame:
    sample_orders = (
        night_orders.sort_values(["created_at_ist", "order_id"])
        .drop_duplicates("hour")
        .head(3)
    )
    if len(sample_orders) < 3:
        raise ValueError("Could not select three distinct-hour night-order samples")
    samples = sample_orders[
        [
            "order_id",
            "created_at_ist",
            "city",
            "hour",
            "gmv",
            "discount",
            "delivery_fee",
            "rider_cost",
            "night_store_cost_share",
            "refund_amount",
            "margin_before_refunds",
            "margin_after_refunds",
        ]
    ].copy()
    return samples.reset_index(drop=True)


def markdown_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No rows._"

    def show(value: object) -> str:
        if pd.isna(value):
            return "—"
        if isinstance(value, int) or type(value).__name__.startswith("int"):
            return f"{value:,}"
        if isinstance(value, float) or type(value).__name__.startswith("float"):
            return f"{value:,.2f}"
        return str(value).replace("|", r"\|").replace("\n", " ")

    headers = [str(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(show(value) for value in row) + " |")
    return "\n".join(lines)


def write_report(result: EconomicsResult) -> None:
    audit = result.audit
    summary = result.summary
    night_orders = result.orders.loc[
        result.orders["since_launch"] & result.orders["is_night"]
    ]
    night_margin_before_store = float(night_orders["core_margin"].mean())
    night_margin_before_store_after_refunds = float(
        (night_orders["core_margin"] - night_orders["refund_amount"]).mean()
    )
    store_night_cost = float(
        result.cost_sheet["night_store_cost_per_store_per_night_inr"]
    )

    def break_even_orders(order_margin: float) -> str:
        if order_margin <= 0:
            return "not attainable at a non-positive pre-store margin"
        exact = store_night_cost / order_margin
        return (
            f"{exact:,.2f} orders by calculation; "
            f"{math.ceil(exact):,} whole orders to break even"
        )

    night_main = float(
        summary.loc[summary["period"].eq("Night"), "margin_per_order_no_refunds"].iloc[0]
    )
    night_refund = float(
        summary.loc[
            summary["period"].eq("Night"), "margin_per_order_with_refunds"
        ].iloc[0]
    )
    day_main = float(
        summary.loc[summary["period"].eq("Day"), "margin_per_order_no_refunds"].iloc[0]
    )
    day_refund = float(
        summary.loc[
            summary["period"].eq("Day"), "margin_per_order_with_refunds"
        ].iloc[0]
    )
    verdict_changes = (
        (night_main >= 0) != (night_refund >= 0)
        or (day_main >= 0) != (day_refund >= 0)
    )
    cost = result.cost_sheet
    sample_rows = []
    for row in result.samples.itertuples(index=False):
        sample_rows.append(
            {
                "order_id": row.order_id,
                "time_IST": row.created_at_ist,
                "calculation_before_refunds": (
                    f"{cost['gross_margin_on_goods']:.2f} × "
                    f"({row.gmv:.2f} − {row.discount:.2f}) + "
                    f"{row.delivery_fee:.2f} − {row.rider_cost:.2f} − "
                    f"{cost['packaging_cost_per_order']:.2f} − "
                    f"{row.night_store_cost_share:.2f} = "
                    f"₹{row.margin_before_refunds:.2f}"
                ),
                "refund_amount": f"₹{row.refund_amount:.2f}",
                "margin_after_refunds": f"₹{row.margin_after_refunds:.2f}",
            }
        )

    report = "\n\n".join(
        [
            "# Stage 3 — Unit Economics",
            "Generated by `src/unit_economics.py` from the cleaned Parquet and raw cost files.",
            "## Night store cost",
            (
                f"There are {audit['night_enabled_stores']:,} night-enabled stores and "
                f"{audit['calendar_nights']:,} calendar nights from launch through the "
                "last order date. The full fixed cost is "
                f"₹{audit['total_night_store_cost']:,.2f}. "
                f"₹{audit['allocated_store_cost']:,.2f} is allocated to active "
                f"store-nights; ₹{audit['empty_store_night_cost']:,.2f} is retained "
                "for empty store-nights."
            ),
            "## Night margin before store cost and break-even",
            (
                f"Average night contribution before the fixed store cost is "
                f"₹{night_margin_before_store:,.2f} per order before refunds and "
                f"₹{night_margin_before_store_after_refunds:,.2f} after refunds. "
                f"At ₹{store_night_cost:,.2f} per store-night, break-even requires "
                f"{break_even_orders(night_margin_before_store)} before refunds; "
                f"with the refund sensitivity, {break_even_orders(night_margin_before_store_after_refunds)}."
            ),
            "## Night and day contribution margin",
            (
                "The main result follows `cost_sheet.json`: gross-margin revenue after "
                "discount, delivery fee, rider cost, packaging, and store cost. The "
                "sensitivity subtracts each parent's full linked refund amount from "
                "contribution margin. Day orders have no night-store charge."
            ),
            markdown_table(
                summary[
                    [
                        "period",
                        "orders",
                        "gmv",
                        "refunds",
                        "store_cost",
                        "margin_per_order_no_refunds",
                        "margin_per_order_with_refunds",
                    ]
                ]
            ),
            (
                "Does subtracting refunds change the night/day profit-or-loss conclusion? "
                f"{'Yes' if verdict_changes else 'No'}. "
                f"Night remains {'profitable' if night_refund >= 0 else 'loss-making'}; "
                f"day remains {'profitable' if day_refund >= 0 else 'loss-making'}."
            ),
            "## Breakdown since launch",
            "Hour-band margins allocate store-night costs to the orders in each active store-night. "
            "Any empty store-night expense is retained in the overall total and shown separately above.",
            "### Hour band",
            markdown_table(result.by_hour),
            "### City and period",
            markdown_table(result.by_city),
            "### Week (Monday start)",
            markdown_table(result.by_week),
            "## Three worked order examples",
            "Values are drawn from cleaned night orders. Each arithmetic line applies the stated cost-sheet formula.",
            markdown_table(pd.DataFrame(sample_rows)),
        ]
    )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report + "\n", encoding="utf-8")


def main() -> None:
    result = build_economics()
    write_report(result)
    print(f"Wrote {REPORT_PATH.relative_to(ROOT)}")
    for key, value in result.audit.items():
        if isinstance(value, float):
            print(f"{key}: INR {value:,.2f}")
        else:
            print(f"{key}: {value:,}")
    print(result.summary.to_string(index=False))


if __name__ == "__main__":
    main()
