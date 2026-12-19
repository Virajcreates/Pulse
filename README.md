# Pulse

Local-first portfolio risk & Kitagawa diagnostic workbench for BFSI credit and collections teams. Runs 100% offline at `$0` runtime with vectorized DuckDB SQL, exact mathematical reconciliation, and AST-verified multi-dialect SQL receipts.

## What Pulse Solves

- **Mix vs. Rate Decomposition (Symmetric Kitagawa):** Separates portfolio KPI movement (`30+ DPD Rate`) into exposure Mix shifts vs. underlying Rate deterioration across all 1D dimensions and interactive 2D cross-cuts, reconciling identically (`< 1e-9 bps` residual).
- **Same-MOB Vintage & FPD Early Warning:** Evaluates recent origination cohorts against rolling historical same-MOB baselines (`MOB 1, 2, 3, 6`) and First Payment Default (`first_emi_bounce`) to surface emerging underwriting degradation before headline delinquency moves.
- **Collections Roll-Rate Bottlenecks:** Computes POS-weighted and account-weighted 5x5 bucket transitions (`Current -> 1-30 -> 31-60 -> 61-90 -> 90+`) and ranks states, partners, and bands driving forward-roll deterioration.
- **Pre-Diagnostic Data Sanity Gate:** Flags MoM exposure jumps, non-positive balances, dimension NULL spikes with offending-partner attribution, and impossible `0 -> 90+` DPD jumps before client review.
- **Zero-PII Bank VDI Mode:** Generates a single non-PII `UNION ALL` aggregate SQL extract for locked-down bank environments and runs full Kitagawa diagnostics directly in `pre_aggregated` mode.
- **Verifiable SQL Receipts:** Every chart, sanity check, and drill-down carries an AST-transpiled `sql_receipt` (`tsql`, `postgres`, `snowflake`, `bigquery`, `duckdb`) mapped back to raw client tables and column names via SQLGlot.

## Verified Benchmark Results (`configs/nbfc_demo.yaml`)

- **Scale & Speed:** `1,026,637` monthly loan snapshot rows across `18` reporting months (`2025-04-01` to `2026-09-01`); full diagnosis in `~1.7s` (`~2.26s` end-to-end including all 5 export artifacts).
- **Exact Reconciliation:** Max Kitagawa residual `~1.42e-13 bps` (`< 1e-9 bps`) across all 1D and 2D bridges (`+55.05 bps` MoM move from `2.9928%` to `3.5432%`).
- **4/4 Planted Anomalies Recovered:**
  1. **Pure Mix Shift:** `Partner_C` flagged as #1 positive Mix driver (`+37.70 bps`, POS share `14.47% -> 22.79%`).
  2. **Cohort & FPD Early Warning:** `ticket_band = 25k-75k` surfaced as top Vintage/FPD alert (`+184.0 bps` MOB 2–3, `+7.90 pp` FPD).
  3. **Collections Flow Bottleneck:** `1-30 -> 31-60` flagged with `UP` (`+15.11 pp`) and `RJ` (`+6.76 pp`) among top state bottlenecks.
  4. **Silent Data Bugs:** Sanity gate (`FAIL`) catches `cibil_band` NULL spike on `Partner_B` (`0.00% -> 11.00%`, `2,469` rows) and exactly `15` impossible `0 -> 90+` DPD jumps.
- **Boardroom Export Pack:**
  - `Pulse_Bridge_{curr}.xlsx`: 5-tab workbook with live Excel formulas (`SUM`, `SUMPRODUCT`, `IF`, cross-sheet `'Kitagawa Bridges'!`, live Reconciliation Check row) and clustered Mix/Rate bar chart.
  - `verification_queries_{curr}.sql`: Runnable warehouse audit script in the target SQL dialect.
  - `diagnostic_memo_{curr}.html`: Self-contained offline HTML executive memo with inline SVG charts and `@media print` A4 formatting.
  - `narrative.md` & `diagnostic_result.json`.

## Quickstart (Windows PowerShell)

```powershell
# 1. Clone the repository and enter the project directory
git clone https://github.com/Virajcreates/Pulse.git
cd Pulse

# 2. Create virtual environment and install Pulse in editable mode
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 3. Generate the synthetic 1.02M-row Indian NBFC loan snapshot Parquet dataset
.\.venv\Scripts\pulse.exe generate-demo

# 4. Run the CLI diagnostic & generate all 5 boardroom exports in ./exports
.\.venv\Scripts\pulse.exe analyze -c configs/nbfc_demo.yaml --base 2026-08-01 --curr 2026-09-01 --out ./exports

# 5. Launch the local FastAPI + React/ECharts workbench (build web/ once first if needed)
.\.venv\Scripts\pulse.exe serve -c configs/nbfc_demo.yaml --port 8000
```

## Zero-PII Bank VDI Workflow

When loan-level tapes cannot leave a client warehouse:

```powershell
.\.venv\Scripts\pulse.exe extract-sql -c configs/nbfc_demo.yaml --base 2026-08-01 --curr 2026-09-01 --dialect tsql --out ./exports/zero_pii_extract.sql
```

Execute the generated `UNION ALL` query inside the bank VDI, export the non-PII aggregated CSV, and point a `mode: "pre_aggregated"` YAML config at that CSV to run identical Kitagawa decompositions locally.

## Architecture

- `configs/` — YAML semantic mappings (table, columns, KPI formula, dimensions, thresholds).
- `engine/` — DuckDB `TEMP TABLE` loader (`schema.py`), SQLGlot AST transpiler (`sql_receipts.py`), `sanity.py`, `kitagawa.py`, `vintage.py`, `rollrate.py`, `orchestrator.py`, and Jinja2 `narrative.py`.
- `exporters/` — `excel_builder.py`, `sql_pack.py`, and `memo_builder.py`.
- `api/` — FastAPI server (`main.py`) and Typer + Rich CLI (`cli.py`).
- `web/` — Offline React 18 + TypeScript + Tailwind + Apache ECharts workbench.
- `synthetic/` — Vectorized NumPy + PyArrow NBFC portfolio simulator (`generate_nbfc_data.py`).

## Verification

```powershell
cd web
npm install
npm run build
cd ..
.\.venv\Scripts\pytest.exe -v
```
