# Zippto Night Owl

A data-analysis project exploring the profitability of Zippto orders placed
between midnight and 4 AM IST.

## Project layout

- `data/raw/` contains the supplied, unchanged source files.
- `data/processed/` is for generated analysis outputs.
- `src/`, `sql/`, `tests/`, `app/`, and `reports/` hold analysis code and outputs.
- `1797833337810-zippto_night_owl_v1.1/` is the original supplied data folder; it
  is kept intact.

The raw `questions.md` and `cost_sheet.json` were read before setup. Their
refund description is compatible with the project workflow: raw refund rows
remain separate, and cleaning links them to their parent order.

## Setup

From the project root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Stages 0–5 are complete: the raw files have been profiled and cleaned, unit
economics calculated, all 12 business questions answered, and the delivery
experiment analyzed.
The cleaned delivered-order table is written to
`data/processed/orders_clean.parquet` and the audit is written to
`reports/data_quality.md`. Processed data is regenerated locally from the
unchanged raw inputs.

## Rebuild and verify Stages 2–5

From the project root in PowerShell:

```powershell
python src\profile_raw.py
python src\cleaning.py
python src\unit_economics.py
python src\answers.py
python src\experiment.py
python -m pytest tests -q
```

The cleaning script refuses conflicting duplicate order rows, unknown cities,
orphan refunds, and invalid timestamp/status values. Stage 3 writes
`reports/unit_economics.md`; Stage 4 runs each query in `sql/`, cross-checks it
against pandas, and writes `reports/answers.md`. Stage 5 writes the customer-level
experiment analysis, confidence intervals, allocation sensitivity and weekly
novelty results to `reports/experiment.md`.
