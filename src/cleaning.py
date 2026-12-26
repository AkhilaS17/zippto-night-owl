"""Clean raw order data and write the delivered-order analysis table."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
PARQUET_PATH = PROCESSED_DIR / "orders_clean.parquet"
QUALITY_PATH = ROOT / "reports" / "data_quality.md"
TIMEZONE = "Asia/Kolkata"
LAUNCH_TIME = pd.Timestamp("2026-09-28 00:00:00", tz=TIMEZONE)
CITY_ALIASES = {
    "blr": "Bengaluru",
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "bombay": "Mumbai",
    "mumbai": "Mumbai",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "hyd": "Hyderabad",
    "hyderabad": "Hyderabad",
}
EXCLUDED_DUPLICATE_FIELDS = {"order_id", "source_system", "created_at"}
VALID_STATUSES = {"DELIVERED", "REFUNDED", "CANCELLED"}


@dataclass
class CleaningResult:
    orders: pd.DataFrame
    audit: dict[str, int]
    duplicate_samples: pd.DataFrame
    refund_samples: pd.DataFrame


def read_raw_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def standardize_city(values: pd.Series, label: str) -> pd.Series:
    normalized = values.str.strip().str.casefold()
    standardized = normalized.map(CITY_ALIASES)
    if standardized.isna().any():
        unmapped = sorted(normalized.loc[standardized.isna()].unique())
        raise ValueError(f"Unmapped city values in {label}: {unmapped}")
    return standardized


def parse_order_times(orders: pd.DataFrame) -> pd.Series:
    known_systems = {"app", "legacy_pos"}
    unknown_systems = sorted(set(orders["source_system"]) - known_systems)
    if unknown_systems:
        raise ValueError(f"Unknown source_system values: {unknown_systems}")

    legacy = orders["source_system"].eq("legacy_pos")
    app = orders["source_system"].eq("app")
    times = pd.Series(
        pd.NaT,
        index=orders.index,
        dtype=pd.DatetimeTZDtype(unit="ns", tz=TIMEZONE),
    )
    times.loc[legacy] = (
        pd.to_datetime(
            orders.loc[legacy, "created_at"],
            format="%Y-%m-%dT%H:%M:%SZ",
            utc=True,
            errors="raise",
        )
        .dt.tz_convert(TIMEZONE)
        .array
    )
    times.loc[app] = (
        pd.to_datetime(
            orders.loc[app, "created_at"],
            format="%Y-%m-%d %H:%M:%S",
            errors="raise",
        )
        .dt.tz_localize(TIMEZONE)
        .array
    )
    if times.isna().any():
        raise ValueError(f"Could not parse {int(times.isna().sum()):,} order timestamps")
    return times


def assert_duplicate_rows_match(orders: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    duplicate_rows = orders.loc[orders["order_id"].duplicated(keep=False)]
    compare_columns = [
        column
        for column in orders.columns
        if column not in EXCLUDED_DUPLICATE_FIELDS
    ]
    grouped = duplicate_rows.groupby("order_id", sort=False)[compare_columns].nunique(
        dropna=False
    )
    conflicts = grouped.gt(1).any(axis=1)
    if conflicts.any():
        conflicting_fields = (
            grouped.loc[conflicts]
            .gt(1)
            .sum()
            .loc[lambda values: values.gt(0)]
            .to_dict()
        )
        examples = list(conflicts.loc[conflicts].index[:5])
        raise ValueError(
            "Repeated order_id rows disagree after timestamp/city normalization. "
            f"Conflicting fields: {conflicting_fields}; example IDs: {examples}"
        )

    duplicate_count = int(orders["order_id"].duplicated().sum())
    return duplicate_rows, duplicate_count


def make_duplicate_samples(
    duplicate_rows: pd.DataFrame,
    raw_cities: pd.Series,
) -> pd.DataFrame:
    samples = []
    for order_id in sorted(duplicate_rows["order_id"].unique())[:5]:
        pair = duplicate_rows.loc[duplicate_rows["order_id"].eq(order_id)]
        if len(pair) < 2:
            continue
        first, second = pair.iloc[0], pair.iloc[1]
        samples.append(
            {
                "order_id": order_id,
                "row_1_source": first["source_system"],
                "row_1_created_at_raw": first["created_at"],
                "row_1_city_raw": raw_cities.loc[first.name],
                "row_1_created_at_ist": first["created_at_ist"],
                "row_2_source": second["source_system"],
                "row_2_created_at_raw": second["created_at"],
                "row_2_city_raw": raw_cities.loc[second.name],
                "row_2_created_at_ist": second["created_at_ist"],
                "standardized_city": first["city"],
                "other_fields_match": True,
            }
        )
    return pd.DataFrame(samples)


def parse_test_flags(orders: pd.DataFrame) -> pd.Series:
    values = orders["is_test"].str.strip().str.casefold()
    flags = values.map({"true": True, "false": False})
    if flags.isna().any():
        unexpected = sorted(values.loc[flags.isna()].unique())
        raise ValueError(f"Unexpected is_test values: {unexpected}")
    return flags


def clean_orders(raw_dir: Path = RAW_DIR) -> CleaningResult:
    orders_path = raw_dir / "orders.csv"
    orders = read_raw_csv(orders_path)
    raw_rows = len(orders)

    raw_cities = orders["city"].copy()
    orders["created_at_ist"] = parse_order_times(orders)
    legacy_timestamp_rows = int(orders["source_system"].eq("legacy_pos").sum())

    orders["city"] = standardize_city(orders["city"], "orders.csv")
    city_rows_standardized = int(raw_cities.ne(orders["city"]).sum())

    dimension_city_changes = {}
    for name in ("customers.csv", "stores.csv", "riders.csv"):
        dimension = read_raw_csv(raw_dir / name)
        if "city" not in dimension.columns:
            raise ValueError(f"Missing city column in {name}")
        standardized = standardize_city(dimension["city"], name)
        dimension_city_changes[name] = int(dimension["city"].ne(standardized).sum())

    statuses = set(orders["status"])
    unexpected_statuses = sorted(statuses - VALID_STATUSES)
    if unexpected_statuses:
        raise ValueError(f"Unexpected order statuses: {unexpected_statuses}")

    duplicate_rows, duplicate_count = assert_duplicate_rows_match(orders)
    duplicate_samples = make_duplicate_samples(duplicate_rows, raw_cities)
    deduplicated = orders.drop_duplicates("order_id", keep="first").copy()

    deduplicated["is_test"] = parse_test_flags(deduplicated)
    test_rows_removed = int(deduplicated["is_test"].sum())
    non_test = deduplicated.loc[~deduplicated["is_test"]].copy()

    refund_mask = non_test["order_id"].str.endswith("-R")
    status_refund_mask = non_test["status"].eq("REFUNDED")
    if not refund_mask.equals(status_refund_mask):
        raise ValueError("Refund IDs ending in -R do not match REFUNDED status rows")
    refunds = non_test.loc[refund_mask].copy()
    parents = non_test.loc[~refund_mask].copy()

    refunds["parent_order_id"] = refunds["order_id"].str.slice(stop=-2)
    parent_ids = set(parents["order_id"])
    orphan_mask = ~refunds["parent_order_id"].isin(parent_ids)
    orphan_count = int(orphan_mask.sum())
    if orphan_count:
        orphans = refunds.loc[orphan_mask, "order_id"].head(10).tolist()
        raise ValueError(f"Refund rows have missing parents ({orphan_count}): {orphans}")

    refund_values = pd.to_numeric(refunds["gmv"], errors="raise")
    if refund_values.ge(0).any():
        raise ValueError("Refund rows must have negative GMV before linking")
    refunds["refund_amount"] = -refund_values
    refund_amount_by_parent = refunds.groupby("parent_order_id")["refund_amount"].sum()
    parents["refund_amount"] = (
        parents["order_id"].map(refund_amount_by_parent).fillna(0.0).astype(float)
    )

    parent_lookup = parents.set_index("order_id")
    refund_samples = []
    for _, refund in refunds.sort_values("order_id").head(5).iterrows():
        parent = parent_lookup.loc[refund["parent_order_id"]]
        refund_samples.append(
            {
                "refund_id": refund["order_id"],
                "parent_order_id": refund["parent_order_id"],
                "refund_row_gmv": float(refund["gmv"]),
                "refund_amount": float(refund["refund_amount"]),
                "parent_refund_amount": float(parent["refund_amount"]),
                "parent_created_at_ist": parent["created_at_ist"],
                "parent_city": parent["city"],
                "refund_city_raw": raw_cities.loc[refund.name],
            }
        )
    refund_samples = pd.DataFrame(refund_samples)

    stores = read_raw_csv(raw_dir / "stores.csv")
    stores["city"] = standardize_city(stores["city"], "stores.csv")
    if stores["store_id"].duplicated().any():
        raise ValueError("stores.csv contains duplicate store_id values")
    night_enabled = stores["night_enabled"].str.strip().str.casefold().map(
        {"true": True, "false": False}
    )
    if night_enabled.isna().any():
        raise ValueError("stores.csv contains an unrecognized night_enabled value")
    night_enabled_by_store = dict(zip(stores["store_id"], night_enabled))
    parents["store_night_enabled"] = parents["store_id"].map(night_enabled_by_store)
    if parents["store_night_enabled"].isna().any():
        missing_stores = sorted(
            parents.loc[parents["store_night_enabled"].isna(), "store_id"].unique()
        )
        raise ValueError(f"Orders refer to unknown stores: {missing_stores}")
    parents["store_night_enabled"] = parents["store_night_enabled"].astype(bool)

    refunds_removed = len(refunds)
    after_refunds = parents
    delivered = after_refunds.loc[after_refunds["status"].eq("DELIVERED")].copy()
    non_delivered_removed = len(after_refunds) - len(delivered)

    for column in (
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "delivered_minutes",
    ):
        delivered[column] = pd.to_numeric(
            delivered[column].replace("", pd.NA),
            errors="raise",
        )

    delivered["refund_amount"] = pd.to_numeric(
        delivered["refund_amount"], errors="raise"
    )
    reconciliation_total = (
        duplicate_count
        + test_rows_removed
        + refunds_removed
        + non_delivered_removed
        + len(delivered)
    )
    if reconciliation_total != raw_rows:
        raise ValueError(
            "Order row counts do not reconcile: "
            f"raw={raw_rows}, accounted={reconciliation_total}"
        )

    night = delivered["created_at_ist"].dt.hour.lt(4)
    before_launch_night = night & delivered["created_at_ist"].lt(LAUNCH_TIME)
    if before_launch_night.any():
        raise ValueError(
            f"Found {int(before_launch_night.sum()):,} night orders before launch"
        )
    at_non_night_store = night & ~delivered["store_night_enabled"]
    if at_non_night_store.any():
        raise ValueError(
            f"Found {int(at_non_night_store.sum()):,} night orders at non-night stores"
        )

    night_since_launch = night & delivered["created_at_ist"].ge(LAUNCH_TIME)
    nights_since_launch = delivered.loc[
        night_since_launch, "created_at_ist"
    ].dt.date.nunique()
    audit = {
        "raw_rows": raw_rows,
        "legacy_timestamp_rows": legacy_timestamp_rows,
        "city_rows_standardized": city_rows_standardized,
        "customer_city_rows_standardized": dimension_city_changes["customers.csv"],
        "store_city_rows_standardized": dimension_city_changes["stores.csv"],
        "rider_city_rows_standardized": dimension_city_changes["riders.csv"],
        "duplicate_rows_removed": duplicate_count,
        "rows_after_deduplication": len(deduplicated),
        "test_rows_removed": test_rows_removed,
        "rows_after_test_removal": len(non_test),
        "refund_rows_linked": refunds_removed,
        "refund_orphan_rows": orphan_count,
        "rows_after_refund_linking": len(after_refunds),
        "non_delivered_rows_removed": non_delivered_removed,
        "final_delivered_rows": len(delivered),
        "night_delivered_since_launch": int(night_since_launch.sum()),
        "nights_with_deliveries_since_launch": int(nights_since_launch),
    }

    return CleaningResult(
        orders=delivered.reset_index(drop=True),
        audit=audit,
        duplicate_samples=duplicate_samples,
        refund_samples=refund_samples,
    )


def validate_cleaned_orders(result: CleaningResult) -> None:
    orders = result.orders
    if orders["order_id"].duplicated().any():
        raise AssertionError("Cleaned order_id values are not unique")
    if set(orders["city"]) != {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}:
        raise AssertionError("Cleaned orders do not contain exactly the four cities")
    if orders["is_test"].any():
        raise AssertionError("Test orders remain in the cleaned table")
    if set(orders["status"]) != {"DELIVERED"}:
        raise AssertionError("Non-delivered orders remain in the cleaned table")
    if orders["created_at_ist"].isna().any():
        raise AssertionError("Cleaned orders contain null IST timestamps")
    night = orders["created_at_ist"].dt.hour.lt(4)
    if (night & orders["created_at_ist"].lt(LAUNCH_TIME)).any():
        raise AssertionError("Night orders exist before launch")
    if (night & ~orders["store_night_enabled"]).any():
        raise AssertionError("Night orders exist at non-night-enabled stores")


def markdown_value(value: object) -> str:
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def format_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No rows._"
    headers = list(frame.columns)
    lines = [
        "| " + " | ".join(markdown_value(name) for name in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for _, row in frame.iterrows():
        values = [markdown_value(value) for value in row]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def write_quality_report(result: CleaningResult) -> None:
    audit = result.audit
    steps = [
        (
            "Legacy timestamps",
            audit["legacy_timestamp_rows"],
            "Convert `legacy_pos` UTC timestamps to Asia/Kolkata; keep app local timestamps.",
            audit["raw_rows"],
            audit["raw_rows"],
        ),
        (
            "City names",
            audit["city_rows_standardized"],
            "Map known order-city variants to the four canonical cities; fail on unknown values.",
            audit["raw_rows"],
            audit["raw_rows"],
        ),
        (
            "Duplicate order IDs",
            audit["duplicate_rows_removed"],
            "Remove repeated IDs only after exact agreement checks on all required fields.",
            audit["raw_rows"],
            audit["rows_after_deduplication"],
        ),
        (
            "Test orders",
            audit["test_rows_removed"],
            "Remove rows marked `is_test` after deduplication.",
            audit["rows_after_deduplication"],
            audit["rows_after_test_removal"],
        ),
        (
            "Refund rows",
            audit["refund_rows_linked"],
            "Attach each negative refund GMV as a positive amount to its parent, then remove the refund row.",
            audit["rows_after_test_removal"],
            audit["rows_after_refund_linking"],
        ),
        (
            "Non-delivered rows",
            audit["non_delivered_rows_removed"],
            "Keep only DELIVERED orders in the final table.",
            audit["rows_after_refund_linking"],
            audit["final_delivered_rows"],
        ),
    ]
    quality_rows = [
        {
            "Issue": issue,
            "Rows affected": f"{affected:,}",
            "Fix": fix,
            "Rows before": f"{before:,}",
            "Rows after": f"{after:,}",
        }
        for issue, affected, fix, before, after in steps
    ]
    dimensions = pd.DataFrame(
        [
            {"File": "orders.csv", "City rows standardized": audit["city_rows_standardized"]},
            {
                "File": "customers.csv",
                "City rows standardized": audit["customer_city_rows_standardized"],
            },
            {
                "File": "stores.csv",
                "City rows standardized": audit["store_city_rows_standardized"],
            },
            {
                "File": "riders.csv",
                "City rows standardized": audit["rider_city_rows_standardized"],
            },
        ]
    )
    reconciliation = (
        f"{audit['raw_rows']:,} = {audit['final_delivered_rows']:,} final delivered "
        f"+ {audit['duplicate_rows_removed']:,} duplicate rows "
        f"+ {audit['test_rows_removed']:,} test rows "
        f"+ {audit['refund_rows_linked']:,} refund rows linked and removed "
        f"+ {audit['non_delivered_rows_removed']:,} other non-delivered rows"
    )
    summary = pd.DataFrame(
        [
            {"Measure": "Unique refunds linked", "Count": f"{audit['refund_rows_linked']:,}"},
            {"Measure": "Orphan refund rows", "Count": f"{audit['refund_orphan_rows']:,}"},
            {
                "Measure": "Night delivered orders since launch",
                "Count": f"{audit['night_delivered_since_launch']:,}",
            },
            {
                "Measure": "Nights with night deliveries since launch",
                "Count": f"{audit['nights_with_deliveries_since_launch']:,}",
            },
        ]
    )
    report = "\n\n".join(
        [
            "# Data Quality",
            "Generated by `src/cleaning.py` from `data/raw/`. Raw files are never modified.",
            "## Issues and fixes",
            format_table(pd.DataFrame(quality_rows)),
            "## City standardization",
            format_table(dimensions),
            "## Refund and night checks",
            format_table(summary),
            "## Row-count reconciliation",
            f"`{reconciliation}`",
            "## Five duplicate pairs",
            "The pair check excludes only `order_id`, `source_system`, and raw `created_at`; "
            "IST timestamps are compared to the second.",
            format_table(result.duplicate_samples),
            "## Five refund links",
            "Refund amounts shown are positive; parent city and IST time come from the parent order.",
            format_table(result.refund_samples),
        ]
    )
    QUALITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUALITY_PATH.write_text(report + "\n", encoding="utf-8")


def main() -> None:
    result = clean_orders()
    validate_cleaned_orders(result)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    result.orders.to_parquet(PARQUET_PATH, index=False)
    write_quality_report(result)
    print(f"Wrote {PARQUET_PATH.relative_to(ROOT)}")
    print(f"Wrote {QUALITY_PATH.relative_to(ROOT)}")
    for key, value in result.audit.items():
        print(f"{key}: {value:,}")


if __name__ == "__main__":
    main()
