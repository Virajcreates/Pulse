<div align="center">

<img src="web/public/favicon.svg" alt="Pulse Logo" width="56" height="56" />

# Pulse

**Local-First BFSI Portfolio Risk Diagnostic Engine**

*Turn a 3-hour CRO fire drill into a 2-second, SQL-verified diagnosis—100% offline, zero PII exposure, zero LLM hallucinations.*

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-0F172A?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![DuckDB](https://img.shields.io/badge/Engine-DuckDB-1E293B?style=flat-square&logo=duckdb&logoColor=FFD43B)](engine/schema.py)
[![SQLGlot](https://img.shields.io/badge/SQL_AST-SQLGlot-1E293B?style=flat-square)](engine/sql_receipts.py)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-0D6E52?style=flat-square&logo=fastapi&logoColor=white)](api/main.py)
[![React + ECharts](https://img.shields.io/badge/UI-React_%2B_ECharts-0D6E52?style=flat-square&logo=react&logoColor=61DAFB)](web/package.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=flat-square)](LICENSE)

</div>

---

<p align="center">
  <img src="docs/workbench-light-kitagawa.png" alt="Pulse Titanium Porcelain Light Theme — Mix vs. Rate Kitagawa Bridge & Executive Strip" width="100%" />
  <br />
  <sub><b>Titanium Porcelain (Light)</b> — Exact Symmetric Kitagawa Mix-vs-Rate Bridge, Executive KPI Strip &amp; Segment Breakdown (<code>0.00 bps</code> residual)</sub>
</p>

<br />

<p align="center">
  <img src="docs/workbench-dark-sql-drawer.png" alt="Pulse Obsidian Pro Dark Theme — Multi-Dialect SQL Receipt Inspector" width="100%" />
  <br />
  <sub><b>Obsidian Pro (Dark)</b> — Collections Roll-Rate Matrix &amp; Floating Multi-Dialect SQL Receipt Inspector (AST-transpiled T-SQL)</sub>
</p>

---

## 1. Why Pulse Exists

When a Chief Risk Officer sees **30+ DPD jump +55 bps** on a monthly Power BI dashboard and asks *"Why?"*, BFSI risk and analytics teams hit the same three walls:

1. **Ad-hoc SQL fire drills:** Business Analysts spend hours writing nested CTEs across sourcing partners, CIBIL bands, ticket sizes, states, and Months-on-Book (MOB) cohorts to separate true credit deterioration from simple portfolio mix shifts.
2. **Unreconciled spreadsheets:** Naive variance bridges leave unexplained "interaction terms" or break when new segments appear, forcing manual fudge factors before board meetings.
3. **Locked-down bank VDIs:** Raw loan tapes with account IDs and borrower attributes cannot be uploaded to cloud AI tools or external SaaS platforms.

Pulse solves this deterministically on a single laptop at **$0 runtime**:

| Capability | Typical BI Dashboard / LLM Wrapper | Pulse |
| :--- | :--- | :--- |
| **Data Residency & PII** | Cloud APIs, prompt leakage, external CDNs | **100% local & offline**, optional **Zero-PII Aggregate Mode** |
| **Mix vs. Rate Math** | Heuristic prose or unallocated interaction terms | **Mean-Centered Symmetric Kitagawa** (`< 1e-9 bps` residual) |
| **Warehouse Auditability** | No query trail or hallucinated column names | **SQLGlot AST-transpiled `sql_receipt`** per chart & check |
| **Lending Mechanics** | Generic MoM deltas only | **Same-MOB Vintages**, **FPD**, **5x5 Roll Rates**, **Sanity Gate** |
| **Client Deliverables** | Static screenshots or CSV dumps | **5-tab formula-backed Excel**, runnable `.sql` pack, offline HTML memo |

---

## 2. How It Works

```mermaid
flowchart LR
    A["Loan Tape (Parquet / CSV)<br/>or Zero-PII Aggregate CSV"] --> C["In-Memory DuckDB<br/>Canonical View (RAM)"]
    B["portfolio.yaml<br/>(Schema, KPI, Dimensions)"] --> C

    C --> D1["Data Sanity Gate<br/>(NULL Spikes & 0->90+ Jumps)"]
    C --> D2["Symmetric Kitagawa<br/>(1D Ranked + 2D Cross-Cut)"]
    C --> D3["Same-MOB Vintage & FPD<br/>(Cohort Early Warning)"]
    C --> D4["Roll-Rate Matrix<br/>(5x5 Flow & State Clogs)"]

    D1 & D2 & D3 & D4 --> E["SQLGlot AST Transpiler<br/>(T-SQL · Postgres · Snowflake · BigQuery · DuckDB)"]

    E --> F1["Interactive Workbench<br/>(FastAPI + React + ECharts)"]
    E --> F2["Boardroom Export Pack<br/>(.xlsx + .sql + .html + .md)"]
    E --> F3["Typer + Rich CLI<br/>(pulse analyze / extract-sql)"]
```

### The Four Diagnostic Engines

- **Pre-Diagnostic Data Sanity Gate (`engine/sanity.py`):** Runs before any business story is trusted. Flags abnormal MoM exposure swings, non-positive balances, sudden dimension `NULL` spikes (identifying the exact offending sourcing partner), and impossible `0 -> 90+` DPD jumps via `LAG(dpd)` over consecutive loan snapshots.
- **Mean-Centered Symmetric Kitagawa Engine (`engine/kitagawa.py`):** Decomposes portfolio KPI movement across every configured 1D dimension and automatically runs a 2D cross-cut on the top-ranked dimensions to isolate exact risk pockets. Handles appearing, disappearing, and `NULL` segments cleanly without inventing fake rate effects.
- **Same-MOB Vintage & FPD Early Warning (`engine/vintage.py`):** Compares recent origination cohorts against rolling 6-month historical baselines at identical seasoning checkpoints (`MOB 1, 2, 3, 6`) and tracks First Payment Default (`first_emi_bounce` at `MOB 1`) across segments to catch underwriting slippage months before headline delinquency peaks.
- **Collections Roll-Rate Transition Matrix (`engine/rollrate.py`):** Computes both POS-weighted and account-weighted 5x5 transitions (`Current -> 1-30 -> 31-60 -> 61-90 -> 90+`) using strict 1-month `LAG()` intervals, automatically pinpointing the worst-deteriorating forward roll and ranking the impacted states or partners.

### Exact Mathematical Reconciliation

Pulse uses **Mean-Centered Symmetric Kitagawa Decomposition** so every bridge reconciles identically from Base Rate $R_0$ to Current Rate $R_1$ with zero interaction residual:

$$\text{Rate Effect}_i = \left(\frac{w_{i,0} + w_{i,1}}{2}\right)(r_{i,1}^{\text{eff}} - r_{i,0}^{\text{eff}}) \times 10{,}000$$

$$\text{Mix Effect}_i = (w_{i,1} - w_{i,0})\left(\frac{r_{i,0}^{\text{eff}} + r_{i,1}^{\text{eff}}}{2} - \bar{R}\right) \times 10{,}000, \qquad \bar{R} = \frac{R_0 + R_1}{2}$$

Because $\sum_i (w_{i,1} - w_{i,0}) = 0$, the cross-segment sum $\sum_i (\text{Mix Effect}_i + \text{Rate Effect}_i)$ equals $(R_1 - R_0) \times 10{,}000$ identically—while naturally assigning positive (unfavorable) mix effects to expanding high-risk segments and negative (favorable) mix effects to expanding low-risk segments.

---

## 3. Real Benchmark Walkthrough (1.02M-Row Synthetic NBFC Proof)

`synthetic/generate_nbfc_data.py` simulates an Indian NBFC unsecured personal loan book (**`1,026,637` monthly snapshots** across `18` months, `2025-04-01` to `2026-09-01`) with realistic messy warehouse column names (`acct_no`, `as_of_dt`, `disb_dt`, `pos_amt`, `dpd_days`, `first_emi_bounce`) and **4 planted anomalies** in `2026-08-01 -> 2026-09-01` (**`2.9928% -> 3.5432%`**, **`+55.05 bps`**):

| Planted Anomaly | Ground Truth Scenario | What Pulse Automatically Recovers |
| :--- | :--- | :--- |
| **1. Pure Mix Shift** | Seasoned co-lending pool onboarded under high-delinquency `Partner_C` | **`Partner_C`** POS share `14.47% -> 22.79%`, driving **`+37.70 bps`** Mix Effect (`+46.34 bps` / `84.2%` on `sourcing_partner`), while `Partner_C`'s own rate stays nearly flat (`7.76% -> 7.85%`). |
| **2. Cohort & FPD Warning** | Underwriting quality slip in recent `25k-75k` originations (`2026-06` to `2026-08`) | **`ticket_band = 25k-75k`** surfaces `#1` in Same-MOB scan: MOB 2–3 `30+ DPD` **`+184.0 bps`** (`0.55% -> 2.39%`) and FPD **`+7.90 pp`** (`5.54% -> 13.44%`). |
| **3. Collections Bottleneck** | Regional forward-roll spike in `UP` and `RJ` | **`1-30 -> 31-60`** flagged as worst transition (**`+2.60 pp`** book-wide; cure rate `1-30 -> Current` down **`-3.01 pp`**), pinpointing **`UP` (`+15.11 pp`)** and **`RJ` (`+6.76 pp`)**. |
| **4. Silent Data Bugs** | ETL `NULL` drop on `Partner_B` + impossible `0 -> 90+` jumps | Sanity Gate triggers **`FAIL`**: flags **`cibil_band`** `NULL` spike on **`Partner_B`** (`0.00% -> 11.00%`, `2,469` rows) and catches exactly **`15`** `0 -> 90+` DPD jumps. |

### Engineering Benchmarks

`1,026,637` loan rows · `~1.76s` diagnosis (`~2.26s` with all 5 exports) · `1.421e-13 bps` Kitagawa residual · `5` SQL dialects (`tsql`, `postgres`, `snowflake`, `bigquery`, `duckdb`) · `11/11` `pytest` proofs · `$0` offline runtime

---

## 4. Boardroom Exports & Zero-PII Bank VDI Mode

Running `pulse analyze` emits 5 client-ready deliverables in one command:

| Artifact | Purpose |
| :--- | :--- |
| **`Pulse_Bridge_{curr}.xlsx`** | 5-tab workbook (`Executive Summary`, `Kitagawa Bridges`, `Vintage Triangle`, `Roll-Rate Matrix`, `Data Sanity`) powered by live Excel `SUM`, `SUMPRODUCT`, `IF`, and cross-sheet formulas plus a native Mix/Rate chart and directional conditional formatting. |
| **`verification_queries_{curr}.sql`** | Standalone, commented audit script transpiled via SQLGlot to the client's exact warehouse dialect (`dbo.nbfc_loan_snapshots`, `acct_no`, `pos_amt`, `dpd_days`). |
| **`diagnostic_memo_{curr}.html`** | Self-contained offline executive brief with zero external CDNs, inline SVG diverging Mix/Rate bars, and `@media print` A4 formatting. |
| **`narrative.md`** | Concise CRO diagnostic summary driven deterministically by `DiagnosticResult` (zero LLM calls). |
| **`diagnostic_result.json`** | Complete typed diagnostic payload for downstream automation or audit archiving. |

### Zero-PII Bank VDI Mode (`pre_aggregated`)

When raw loan-level data cannot leave a bank VDI or warehouse:

1. **Generate the safe aggregate query:** Run `pulse extract-sql -c configs/nbfc_demo.yaml --base 2026-08-01 --curr 2026-09-01 --dialect tsql --out ./exports/zero_pii_extract.sql`.
2. **Execute inside the bank warehouse:** The single `UNION ALL` query returns only `snapshot_month`, `dimension_name`, `segment_value`, `exposure`, `kpi_numerator`, `kpi_denominator`, and `account_count`—zero `loan_id` or borrower PII.
3. **Run Pulse locally on the tiny CSV:** Point a `mode: "pre_aggregated"` YAML config at the exported CSV; Pulse computes identical 1D Kitagawa decompositions matching loan-tape mode within `1e-6 bps`.

---

## 5. Quickstart

### Windows (PowerShell)

```powershell
# 1. Clone and install Pulse in editable mode
git clone https://github.com/Virajcreates/Pulse.git
cd Pulse
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. Build the offline React + ECharts workbench once
cd web; npm install; npm run build; cd ..

# 3. Generate the synthetic 1.02M-row Indian NBFC dataset
.\.venv\Scripts\pulse.exe generate-demo

# 4. Run CLI diagnosis + generate all 5 boardroom exports in ./exports
.\.venv\Scripts\pulse.exe analyze -c configs/nbfc_demo.yaml --base 2026-08-01 --curr 2026-09-01 --out ./exports

# 5. Launch the local workbench at http://127.0.0.1:8000
.\.venv\Scripts\pulse.exe serve -c configs/nbfc_demo.yaml --port 8000
```

### macOS / Linux (Bash)

```bash
# 1. Clone and install Pulse in editable mode
git clone https://github.com/Virajcreates/Pulse.git && cd Pulse
python3 -m venv .venv && .venv/bin/python -m pip install -e ".[dev]"

# 2. Build the offline React + ECharts workbench once
(cd web && npm install && npm run build)

# 3. Generate synthetic data, run diagnosis, and launch workbench
.venv/bin/pulse generate-demo
.venv/bin/pulse analyze -c configs/nbfc_demo.yaml --base 2026-08-01 --curr 2026-09-01 --out ./exports
.venv/bin/pulse serve -c configs/nbfc_demo.yaml --port 8000
```

<details>
<summary><strong>Map any custom client schema in 5 minutes (sample <code>portfolio.yaml</code>)</strong></summary>

```yaml
project_name: NBFC_Unsecured_PL_Review
target_sql_dialect: "tsql" # tsql | postgres | snowflake | bigquery | duckdb

source:
  mode: "loan_tape" # or "pre_aggregated"
  path: "./data/nbfc_loan_snapshots.parquet"
  client_table: "dbo.nbfc_loan_snapshots"

columns:
  loan_id: "acct_no"
  snapshot_month: "as_of_dt"
  origination_month: "disb_dt"
  exposure: "pos_amt"
  dpd: "dpd_days"
  emi_bounced: "first_emi_bounce"

metrics:
  primary_kpi:
    name: "30+ DPD Rate (POS-Weighted)"
    numerator_expr: "CASE WHEN dpd_days >= 30 THEN pos_amt ELSE 0 END"
    denominator_expr: "pos_amt"

dimensions:
  - name: "sourcing_partner"
    column: "sourcing_partner"
  - name: "mob_band"
    expr: |
      CASE
        WHEN date_diff('month', CAST(disb_dt AS DATE), CAST(as_of_dt AS DATE)) <= 3 THEN '0-3M'
        WHEN date_diff('month', CAST(disb_dt AS DATE), CAST(as_of_dt AS DATE)) <= 6 THEN '4-6M'
        ELSE '7M+'
      END

thresholds:
  min_pos_share_pct: 1.0
  materiality_bps: 5.0
  exposure_jump_pct: 15.0
  null_spike_pp: 3.0
```

</details>

---

## 6. Verification Suite & Project Structure

Run the full automated verification suite (`11` tests):

```powershell
.\.venv\Scripts\pytest.exe -v
```

- `test_kitagawa_exactness.py` — Proves `< 1e-9 bps` residual across standard, appearing, disappearing, `NULL`, and full NBFC 1D/2D bridges.
- `test_planted_anomalies.py` — Confirms all 4 planted NBFC anomalies surface accurately in `< 2.0s`.
- `test_sql_transpilation.py` — Verifies every SQL receipt transpiles cleanly across all 5 dialects with zero leaked `v_portfolio` aliases and executes end-to-end.
- `test_pre_aggregated_mode.py` — Proves Zero-PII `pre_aggregated` CSV mode matches `loan_tape` Kitagawa bridges within `1e-6 bps`.
- `test_qa_regressions.py` — Guards fail-fast date validation and accurate roll-rate/vintage narrative formatting.
- `test_exporters.py` — Inspects `.xlsx` XML `<f>` formula tags, runnable `.sql` packs, and offline `.html` memos (zero external URLs).
- `test_api.py` — Verifies FastAPI endpoints (`/api/meta`, `/api/diagnose`, `/api/kitagawa/drill`, `/api/sql/transpile`, `/api/export/*`) and built SPA serving.

```text
Pulse/
├── configs/        # YAML semantic schemas (client table, column map, KPI, dimensions)
├── engine/         # DuckDB RAM loader, SQLGlot transpiler, sanity, kitagawa, vintage, rollrate, narrative
├── exporters/      # Formula-backed Excel (.xlsx), SQL audit pack (.sql), offline HTML memo (.html)
├── api/            # FastAPI server (main.py) & Typer + Rich CLI (cli.py)
├── web/            # Offline React 18 + TypeScript + Tailwind + Apache ECharts workbench
├── synthetic/      # Vectorized NumPy + PyArrow Indian NBFC portfolio simulator
├── tests/          # 11 automated pytest proofs covering math, anomalies, SQL, exports, and API
├── LICENSE         # MIT License
├── pyproject.toml  # Package metadata & pulse CLI entrypoint
└── SPEC.md         # Non-negotiable local-first & reconciliation engineering rules
```

---

<div align="center">
Released under the <a href="LICENSE">MIT License</a> · Copyright &copy; 2026 Viraj D Naik
</div>
