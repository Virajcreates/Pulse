from __future__ import annotations

import datetime as dt

import duckdb
from pydantic import BaseModel

from engine.schema import PulseConfig
from engine.sql_receipts import SqlReceipt, resolve_dialect, transpile_to_client_sql


class VintageCell(BaseModel):
    origination_month: str
    mob: int
    exposure: float
    account_count: int
    dpd30_rate_pct: float
    fpd_pos_rate_pct: float | None = None
    fpd_acct_rate_pct: float | None = None


class VintageBenchmarkVariance(BaseModel):
    mob: int
    recent_dpd30_rate_pct: float
    baseline_dpd30_rate_pct: float
    delta_bps: float
    recent_fpd_pos_rate_pct: float | None = None
    baseline_fpd_pos_rate_pct: float | None = None
    fpd_pos_delta_pp: float | None = None
    recent_accounts: int
    baseline_accounts: int


class VintageAlert(BaseModel):
    dimension: str
    segment: str
    recent_cohorts_window: str
    baseline_cohorts_window: str
    recent_mob2_3_dpd30_pct: float
    baseline_mob2_3_dpd30_pct: float
    mob2_3_delta_bps: float
    recent_fpd_pos_pct: float
    baseline_fpd_pos_pct: float
    fpd_pos_delta_pp: float
    recent_fpd_acct_pct: float
    baseline_fpd_acct_pct: float
    fpd_acct_delta_pp: float
    recent_accounts: int
    severity_score: float


class VintageReport(BaseModel):
    curr_month: str
    recent_cohorts_window: str
    baseline_cohorts_window: str
    matrix_cells: list[VintageCell]
    benchmark_variances: list[VintageBenchmarkVariance]
    alerts: list[VintageAlert]
    sql_receipt: SqlReceipt


def _shift_month(iso_date: str, months_delta: int) -> str:
    parsed = dt.date.fromisoformat(iso_date)
    total_months = parsed.year * 12 + (parsed.month - 1) + months_delta
    year = total_months // 12
    month = (total_months % 12) + 1
    return dt.date(year, month, 1).isoformat()


def run_vintage_analysis(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    curr_month: str,
    dialect: str | None = None,
) -> VintageReport:
    if config.source.mode == "pre_aggregated":
        raise ValueError("Vintage same-MOB analysis requires loan_tape mode")

    resolved_dialect = resolve_dialect(config, dialect)
    recent_start = _shift_month(curr_month, -3)
    hist_end = _shift_month(curr_month, -4)
    hist_start = _shift_month(curr_month, -9)

    matrix_sql = f"""
    SELECT
        CAST(origination_month AS VARCHAR) AS origination_month,
        mob,
        SUM(exposure) AS exposure,
        COUNT(*) AS account_count,
        100.0 * SUM(kpi_numerator) / NULLIF(SUM(kpi_denominator), 0.0) AS dpd30_rate_pct,
        CASE
            WHEN mob = 1 THEN 100.0 * SUM(CASE WHEN emi_bounced = 1 THEN exposure ELSE 0.0 END) / NULLIF(SUM(exposure), 0.0)
            ELSE NULL
        END AS fpd_pos_rate_pct,
        CASE
            WHEN mob = 1 THEN 100.0 * AVG(CAST(emi_bounced AS DOUBLE))
            ELSE NULL
        END AS fpd_acct_rate_pct
    FROM v_portfolio
    WHERE snapshot_month <= DATE '{curr_month}'
      AND mob BETWEEN 0 AND 12
    GROUP BY origination_month, mob
    ORDER BY origination_month, mob
    """
    matrix_rows = con.execute(matrix_sql).fetchall()
    matrix_cells = [
        VintageCell(
            origination_month=str(r[0]),
            mob=int(r[1]),
            exposure=float(r[2] or 0.0),
            account_count=int(r[3] or 0),
            dpd30_rate_pct=float(r[4] or 0.0),
            fpd_pos_rate_pct=float(r[5]) if r[5] is not None else None,
            fpd_acct_rate_pct=float(r[6]) if r[6] is not None else None,
        )
        for r in matrix_rows
    ]

    bench_sql = f"""
    WITH tagged AS (
        SELECT
            mob,
            CASE
                WHEN origination_month BETWEEN DATE '{recent_start}' AND DATE '{curr_month}' THEN 'recent'
                WHEN origination_month BETWEEN DATE '{hist_start}' AND DATE '{hist_end}' THEN 'baseline'
                ELSE 'other'
            END AS cohort_group,
            exposure,
            kpi_numerator,
            kpi_denominator,
            emi_bounced
        FROM v_portfolio
        WHERE snapshot_month <= DATE '{curr_month}'
          AND mob IN (1, 2, 3, 6)
    )
    SELECT
        mob,
        100.0 * SUM(CASE WHEN cohort_group = 'recent' THEN kpi_numerator ELSE 0.0 END)
            / NULLIF(SUM(CASE WHEN cohort_group = 'recent' THEN kpi_denominator ELSE 0.0 END), 0.0) AS recent_rate_pct,
        100.0 * SUM(CASE WHEN cohort_group = 'baseline' THEN kpi_numerator ELSE 0.0 END)
            / NULLIF(SUM(CASE WHEN cohort_group = 'baseline' THEN kpi_denominator ELSE 0.0 END), 0.0) AS baseline_rate_pct,
        100.0 * SUM(CASE WHEN cohort_group = 'recent' AND emi_bounced = 1 THEN exposure ELSE 0.0 END)
            / NULLIF(SUM(CASE WHEN cohort_group = 'recent' THEN exposure ELSE 0.0 END), 0.0) AS recent_fpd_pos_pct,
        100.0 * SUM(CASE WHEN cohort_group = 'baseline' AND emi_bounced = 1 THEN exposure ELSE 0.0 END)
            / NULLIF(SUM(CASE WHEN cohort_group = 'baseline' THEN exposure ELSE 0.0 END), 0.0) AS baseline_fpd_pos_pct,
        SUM(CASE WHEN cohort_group = 'recent' THEN 1 ELSE 0 END) AS recent_accounts,
        SUM(CASE WHEN cohort_group = 'baseline' THEN 1 ELSE 0 END) AS baseline_accounts
    FROM tagged
    WHERE cohort_group IN ('recent', 'baseline')
    GROUP BY mob
    ORDER BY mob
    """
    scan_dims = [d.name for d in config.dimensions if d.name != "mob_band"]
    dim_cols_sql = ", ".join(scan_dims)
    vin_cols = (
        f"origination_month, snapshot_month, mob, exposure, kpi_numerator, kpi_denominator, emi_bounced"
        + (f", {dim_cols_sql}" if dim_cols_sql else "")
    )
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _pulse_vin_mob AS
        SELECT {vin_cols}
        FROM v_portfolio
        WHERE snapshot_month <= DATE '{curr_month}'
          AND mob IN (1, 2, 3, 6)
        """
    )
    bench_rows = con.execute(bench_sql.replace("FROM v_portfolio", "FROM _pulse_vin_mob")).fetchall()
    benchmark_variances: list[VintageBenchmarkVariance] = []
    for mob_val, rec_r, base_r, rec_fpd, base_fpd, rec_cnt, base_cnt in bench_rows:
        if int(rec_cnt or 0) == 0 or int(base_cnt or 0) == 0:
            continue
        r_pct = float(rec_r or 0.0)
        b_pct = float(base_r or 0.0)
        fpd_rec = float(rec_fpd) if int(mob_val) == 1 and rec_fpd is not None else None
        fpd_base = float(base_fpd) if int(mob_val) == 1 and base_fpd is not None else None
        fpd_delta = (fpd_rec - fpd_base) if (fpd_rec is not None and fpd_base is not None) else None
        benchmark_variances.append(
            VintageBenchmarkVariance(
                mob=int(mob_val),
                recent_dpd30_rate_pct=r_pct,
                baseline_dpd30_rate_pct=b_pct,
                delta_bps=(r_pct - b_pct) * 100.0,
                recent_fpd_pos_rate_pct=fpd_rec,
                baseline_fpd_pos_rate_pct=fpd_base,
                fpd_pos_delta_pp=fpd_delta,
                recent_accounts=int(rec_cnt),
                baseline_accounts=int(base_cnt),
            )
        )

    dim_branches: list[str] = []
    for dim_name in scan_dims:
        dim_branches.append(
            f"""
            SELECT
                '{dim_name}' AS dimension_name,
                COALESCE(CAST({dim_name} AS VARCHAR), 'MISSING/NULL') AS segment_value,
                100.0 * SUM(CASE WHEN cohort_group = 'recent' AND mob IN (2, 3) THEN kpi_numerator ELSE 0.0 END)
                    / NULLIF(SUM(CASE WHEN cohort_group = 'recent' AND mob IN (2, 3) THEN kpi_denominator ELSE 0.0 END), 0.0) AS rec_mob23_pct,
                100.0 * SUM(CASE WHEN cohort_group = 'baseline' AND mob IN (2, 3) THEN kpi_numerator ELSE 0.0 END)
                    / NULLIF(SUM(CASE WHEN cohort_group = 'baseline' AND mob IN (2, 3) THEN kpi_denominator ELSE 0.0 END), 0.0) AS base_mob23_pct,
                100.0 * SUM(CASE WHEN cohort_group = 'recent' AND mob = 1 AND emi_bounced = 1 THEN exposure ELSE 0.0 END)
                    / NULLIF(SUM(CASE WHEN cohort_group = 'recent' AND mob = 1 THEN exposure ELSE 0.0 END), 0.0) AS rec_fpd_pos_pct,
                100.0 * SUM(CASE WHEN cohort_group = 'baseline' AND mob = 1 AND emi_bounced = 1 THEN exposure ELSE 0.0 END)
                    / NULLIF(SUM(CASE WHEN cohort_group = 'baseline' AND mob = 1 THEN exposure ELSE 0.0 END), 0.0) AS base_fpd_pos_pct,
                100.0 * SUM(CASE WHEN cohort_group = 'recent' AND mob = 1 AND emi_bounced = 1 THEN 1 ELSE 0 END)
                    / NULLIF(SUM(CASE WHEN cohort_group = 'recent' AND mob = 1 THEN 1 ELSE 0 END), 0.0) AS rec_fpd_acct_pct,
                100.0 * SUM(CASE WHEN cohort_group = 'baseline' AND mob = 1 AND emi_bounced = 1 THEN 1 ELSE 0 END)
                    / NULLIF(SUM(CASE WHEN cohort_group = 'baseline' AND mob = 1 THEN 1 ELSE 0 END), 0.0) AS base_fpd_acct_pct,
                SUM(CASE WHEN cohort_group = 'recent' AND mob IN (1, 2, 3) THEN 1 ELSE 0 END) AS recent_accounts,
                SUM(CASE WHEN cohort_group = 'baseline' AND mob IN (1, 2, 3) THEN 1 ELSE 0 END) AS baseline_accounts
            FROM base_tagged
            GROUP BY COALESCE(CAST({dim_name} AS VARCHAR), 'MISSING/NULL')
            """
        )

    alerts: list[VintageAlert] = []
    scan_sql = matrix_sql.strip()
    if dim_branches:
        union_scan = "\nUNION ALL\n".join(dim_branches)
        dim_select_cols = ",\n                ".join(scan_dims)
        scan_sql = f"""
        WITH base_tagged AS (
            SELECT
                origination_month,
                snapshot_month,
                mob,
                exposure,
                kpi_numerator,
                kpi_denominator,
                emi_bounced,
                {dim_select_cols},
                CASE
                    WHEN origination_month BETWEEN DATE '{recent_start}' AND DATE '{curr_month}' THEN 'recent'
                    WHEN origination_month BETWEEN DATE '{hist_start}' AND DATE '{hist_end}' THEN 'baseline'
                    ELSE 'other'
                END AS cohort_group
            FROM v_portfolio
            WHERE snapshot_month <= DATE '{curr_month}'
              AND mob IN (1, 2, 3)
        ),
        seg_scan AS (
            {union_scan}
        )
        SELECT
            dimension_name,
            segment_value,
            COALESCE(rec_mob23_pct, 0.0) AS rec_mob23_pct,
            COALESCE(base_mob23_pct, 0.0) AS base_mob23_pct,
            (COALESCE(rec_mob23_pct, 0.0) - COALESCE(base_mob23_pct, 0.0)) * 100.0 AS mob2_3_delta_bps,
            COALESCE(rec_fpd_pos_pct, 0.0) AS rec_fpd_pos_pct,
            COALESCE(base_fpd_pos_pct, 0.0) AS base_fpd_pos_pct,
            COALESCE(rec_fpd_pos_pct, 0.0) - COALESCE(base_fpd_pos_pct, 0.0) AS fpd_pos_delta_pp,
            COALESCE(rec_fpd_acct_pct, 0.0) AS rec_fpd_acct_pct,
            COALESCE(base_fpd_acct_pct, 0.0) AS base_fpd_acct_pct,
            COALESCE(rec_fpd_acct_pct, 0.0) - COALESCE(base_fpd_acct_pct, 0.0) AS fpd_acct_delta_pp,
            recent_accounts
        FROM seg_scan
        WHERE recent_accounts >= 30 AND baseline_accounts >= 30
        ORDER BY GREATEST((COALESCE(rec_mob23_pct, 0.0) - COALESCE(base_mob23_pct, 0.0)) * 100.0, (COALESCE(rec_fpd_pos_pct, 0.0) - COALESCE(base_fpd_pos_pct, 0.0)) * 100.0) DESC
        """.strip()

        recent_window_str = f"{recent_start}..{curr_month}"
        baseline_window_str = f"{hist_start}..{hist_end}"
        try:
            scan_rows = con.execute(scan_sql.replace("FROM v_portfolio", "FROM _pulse_vin_mob")).fetchall()
        finally:
            con.execute("DROP TABLE IF EXISTS _pulse_vin_mob")
        for row in scan_rows:
            mob23_delta = float(row[4] or 0.0)
            fpd_pos_delta = float(row[7] or 0.0)
            fpd_acct_delta = float(row[10] or 0.0)
            severity = max(mob23_delta, fpd_pos_delta * 100.0, fpd_acct_delta * 100.0)
            if mob23_delta >= config.thresholds.materiality_bps or fpd_pos_delta >= 1.0:
                alerts.append(
                    VintageAlert(
                        dimension=str(row[0]),
                        segment=str(row[1]),
                        recent_cohorts_window=recent_window_str,
                        baseline_cohorts_window=baseline_window_str,
                        recent_mob2_3_dpd30_pct=float(row[2] or 0.0),
                        baseline_mob2_3_dpd30_pct=float(row[3] or 0.0),
                        mob2_3_delta_bps=mob23_delta,
                        recent_fpd_pos_pct=float(row[5] or 0.0),
                        baseline_fpd_pos_pct=float(row[6] or 0.0),
                        fpd_pos_delta_pp=fpd_pos_delta,
                        recent_fpd_acct_pct=float(row[8] or 0.0),
                        baseline_fpd_acct_pct=float(row[9] or 0.0),
                        fpd_acct_delta_pp=fpd_acct_delta,
                        recent_accounts=int(row[11] or 0),
                        severity_score=severity,
                    )
                )
    else:
        con.execute("DROP TABLE IF EXISTS _pulse_vin_mob")
        recent_window_str = f"{recent_start}..{curr_month}"
        baseline_window_str = f"{hist_start}..{hist_end}"

    receipt = SqlReceipt(
        receipt_id="vintage_same_mob_scan",
        title="Vintage Same-MOB & Early Warning FPD Scan",
        duckdb_sql=scan_sql,
        transpiled_sql=transpile_to_client_sql(scan_sql, config, resolved_dialect),
        target_dialect=resolved_dialect,
    )

    return VintageReport(
        curr_month=curr_month,
        recent_cohorts_window=recent_window_str,
        baseline_cohorts_window=baseline_window_str,
        matrix_cells=matrix_cells,
        benchmark_variances=benchmark_variances,
        alerts=alerts,
        sql_receipt=receipt,
    )
