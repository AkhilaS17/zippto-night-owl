"""Profile supplied raw files without changing or cleaning them."""

import json
import re
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
REPORT_PATH = ROOT / "reports" / "raw_profile.md"
CANONICAL_CITIES = {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
PRIMARY_KEYS = {
    "orders.csv": ("order_id",),
    "customers.csv": ("customer_id",),
    "experiment_assignment.csv": ("customer_id",),
    "riders.csv": ("rider_id",),
    "stores.csv": ("store_id",),
    "cost_rider_by_hour.csv": ("hour",),
}
DATE_PATTERNS = [
    ("ISO-8601 UTC timestamp", re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")),
    ("YYYY-MM-DD HH:MM:SS", re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")),
    ("YYYY-MM-DD", re.compile(r"^\d{4}-\d{2}-\d{2}$")),
    ("DD-MM-YYYY HH.MM", re.compile(r"^\d{2}-\d{2}-\d{4}\s+\d{1,2}\.\d{2}$")),
    ("DD-MM-YYYY", re.compile(r"^\d{2}-\d{2}-\d{4}$")),
]


def markdown_cell(value: object) -> str:
    """Keep values readable inside Markdown tables."""
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def value_examples(series: pd.Series, limit: int = 8) -> str:
    values = [str(value) for value in pd.unique(series.dropna())]
    if not values:
        return "—"
    if len(values) <= limit:
        return ", ".join(markdown_cell(value) for value in values)
    sample = values[:3] + ["…"] + values[-2:]
    return ", ".join(markdown_cell(value) for value in sample)


def date_format_summary(series: pd.Series) -> str:
    values = series.dropna().astype(str)
    if values.empty:
        return "No non-null values"

    remaining = values.copy()
    found = []
    for label, pattern in DATE_PATTERNS:
        matches = remaining.str.fullmatch(pattern)
        count = int(matches.sum())
        if count:
            found.append(f"{label}: {count:,}")
            remaining = remaining.loc[~matches]
    if not remaining.empty:
        examples = ", ".join(
            markdown_cell(value) for value in remaining.drop_duplicates().head(3)
        )
        found.append(f"Other format: {len(remaining):,} (examples: {examples})")
    return "; ".join(found)


def csv_suspicious_notes(name: str, frame: pd.DataFrame) -> list[str]:
    notes = []
    null_counts = frame.isna().sum()
    missing = {column: int(count) for column, count in null_counts.items() if count}
    if missing:
        notes.append(f"Missing values: {missing}")

    exact_duplicates = int(frame.duplicated().sum())
    if exact_duplicates:
        notes.append(f"Exact repeated rows after first occurrence: {exact_duplicates:,}")

    for column in PRIMARY_KEYS.get(name, ()):
        if column in frame.columns:
            duplicate_mask = frame[column].duplicated(keep=False)
            repeated_groups = int(frame.loc[duplicate_mask, column].nunique())
            extra_rows = int(frame[column].duplicated().sum())
            if extra_rows:
                notes.append(
                    f"Repeated {column}: {repeated_groups:,} key groups, "
                    f"{extra_rows:,} extra rows (not removed)"
                )

    for column in ("created_at", "signup_date", "assigned_at"):
        if column in frame.columns:
            notes.append(f"{column} formats: {date_format_summary(frame[column])}")

    if "city" in frame.columns:
        cities = set(frame["city"].dropna().astype(str).unique())
        noncanonical = sorted(cities - CANONICAL_CITIES)
        if noncanonical:
            notes.append(f"Non-canonical city spellings/values: {noncanonical}")

    if name == "orders.csv":
        if "source_system" in frame.columns and "created_at" in frame.columns:
            utc_rows = int(
                frame["created_at"].astype("string").str.endswith("Z", na=False).sum()
            )
            notes.append(
                f"Rows with timestamps ending in Z: {utc_rows:,}; "
                "timestamps are mixed with non-Z formats"
            )
        if "status" in frame.columns:
            refunds = int(frame["status"].astype("string").str.upper().eq("REFUNDED").sum())
            notes.append(f"Rows with REFUNDED status: {refunds:,}")
        if "order_id" in frame.columns:
            refund_ids = int(frame["order_id"].astype("string").str.endswith("-R", na=False).sum())
            notes.append(f"Order IDs ending in -R: {refund_ids:,}")
        if "is_test" in frame.columns:
            test_rows = int(
                frame["is_test"].astype("string").str.strip().str.lower().isin(
                    {"true", "1", "yes", "y"}
                ).sum()
            )
            notes.append(f"Rows marked as test: {test_rows:,}")
        for column in ("gmv", "discount", "delivery_fee"):
            if column in frame.columns:
                values = pd.to_numeric(frame[column], errors="coerce")
                negatives = int(values.lt(0).sum())
                if negatives:
                    notes.append(
                        f"Negative {column} values: {negatives:,} "
                        "(may represent refund rows; not changed)"
                    )

    if name == "cost_rider_by_hour.csv" and "hour" in frame.columns:
        hours = pd.to_numeric(frame["hour"], errors="coerce")
        observed = set(hours.dropna().astype(int))
        missing_hours = sorted(set(range(24)) - observed)
        if missing_hours:
            notes.append(f"Missing hours from 0 through 23: {missing_hours}")

    return notes or ["No suspicious values detected by the checks above."]


def profile_csv(path: Path) -> tuple[int, int, str]:
    frame = pd.read_csv(path)
    lines = [
        f"### `{path.name}`",
        "",
        f"- **Rows / columns:** {len(frame):,} / {len(frame.columns)}",
        f"- **Exact repeated rows:** {int(frame.duplicated().sum()):,} extra rows",
        "- **Suspicious values / observations:**",
    ]
    lines.extend(f"  - {markdown_cell(note)}" for note in csv_suspicious_notes(path.name, frame))
    lines.extend(
        [
            "",
            "| Column | Inferred pandas type | Nulls | Distinct non-null | Distinct values / examples |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for column in frame.columns:
        series = frame[column]
        lines.append(
            "| "
            + " | ".join(
                [
                    markdown_cell(column),
                    markdown_cell(series.dtype),
                    f"{int(series.isna().sum()):,}",
                    f"{int(series.nunique(dropna=True)):,}",
                    value_examples(series),
                ]
            )
            + " |"
        )
    lines.append("")
    return len(frame), len(frame.columns), "\n".join(lines)


def profile_json(path: Path) -> tuple[str, str]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        return (
            "n/a",
            f"### `{path.name}`\n\n"
            f"- **Rows / columns:** n/a (JSON {type(value).__name__})\n"
            "- **Nulls / distinct values / date formats:** see JSON value; "
            "not a tabular file.\n"
            "- **Suspicious values:** no schema-specific checks applied.\n",
        )

    lines = [
        f"### `{path.name}`",
        "",
        f"- **Rows / columns:** n/a (JSON object with {len(value)} keys)",
        "- **Nulls:** reported per key below.",
        "- **Date formats:** no date-valued keys identified.",
        "- **Suspicious values:**",
    ]
    suspicious = []
    for key, item in value.items():
        if isinstance(item, (int, float)) and not isinstance(item, bool) and item < 0:
            suspicious.append(f"Negative numeric value for `{key}`: {item}")
    lines.extend(
        f"  - {markdown_cell(note)}"
        for note in suspicious or ["No negative numeric values detected."]
    )
    lines.extend(
        [
            "",
            "| Key | Value type | Null | Distinct values | Value |",
            "|---|---|---:|---:|---|",
        ]
    )
    for key, item in value.items():
        is_null = item is None
        lines.append(
            f"| {markdown_cell(key)} | {type(item).__name__} | "
            f"{int(is_null)} | {int(not is_null)} | {markdown_cell(item)} |"
        )
    lines.append("")
    return str(len(value)), "\n".join(lines)


def profile_markdown(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    date_tokens = re.findall(
        r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4})\b", text
    )
    tokens = ", ".join(markdown_cell(value) for value in dict.fromkeys(date_tokens))
    date_note = f"Date-like text tokens: {tokens}" if tokens else "No date-like text tokens found."
    section = (
        f"### `{path.name}`\n\n"
        "- **Rows / columns:** n/a (prose document)\n"
        "- **Type:** UTF-8 Markdown text\n"
        "- **Nulls / distinct values:** not applicable to prose\n"
        f"- **Date formats:** {date_note}\n"
        "- **Suspicious values:** no tabular values to validate.\n"
        f"- **Document size:** {len(text.splitlines()):,} lines, {len(text):,} characters\n"
    )
    return f"{len(text.splitlines()):,} lines", section


def main() -> None:
    if not RAW_DIR.is_dir():
        raise FileNotFoundError(f"Raw data directory not found: {RAW_DIR}")

    files = sorted(path for path in RAW_DIR.iterdir() if path.is_file())
    summaries = []
    sections = []
    for path in files:
        if path.suffix.lower() == ".csv":
            rows, columns, section = profile_csv(path)
            summaries.append(f"| `{path.name}` | CSV | {rows:,} | {columns} |")
        elif path.suffix.lower() == ".json":
            keys, section = profile_json(path)
            summaries.append(f"| `{path.name}` | JSON | n/a | {keys} keys |")
        elif path.suffix.lower() == ".md":
            rows, section = profile_markdown(path)
            summaries.append(f"| `{path.name}` | Markdown | {rows} | n/a |")
        else:
            summaries.append(f"| `{path.name}` | Unsupported | n/a | n/a |")
            section = (
                f"### `{path.name}`\n\n"
                "- **Suspicious values:** unsupported file type; not parsed.\n"
            )
        sections.append(section)

    report = [
        "# Raw Data Profile",
        "",
        "Generated by `src/profile_raw.py` from `data/raw/`. No cleaning, "
        "normalization, or row removal is performed.",
        "",
        "For CSVs, pandas types are inferred on read; null counts are reported "
        "without dropping rows. Distinct counts exclude nulls. Small-value columns "
        "show all values; high-cardinality columns show representative examples. "
        "Date formats are classified from the original string patterns.",
        "",
        "## File summary",
        "",
        "| File | Format | Rows / size | Columns / keys |",
        "|---|---|---:|---:|",
        *summaries,
        "",
        "## File details",
        "",
        *sections,
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report), encoding="utf-8")
    print(f"Wrote {REPORT_PATH.relative_to(ROOT)}")
    print(f"Profiled {len(files)} raw files.")
    for summary in summaries:
        print(summary)


if __name__ == "__main__":
    main()
