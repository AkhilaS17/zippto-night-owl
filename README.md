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

The project has only completed Stage 0 (setup). Analysis and the dashboard
will be added in their respective approved stages.
