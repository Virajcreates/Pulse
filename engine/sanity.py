from __future__ import annotations

from typing import Any, Literal

import duckdb
from pydantic import BaseModel

from engine.schema import PulseConfig
from engine.sql_receipts import SqlReceipt, resolve_dialect, transpile_to_client_sql


class SanityCheckResult(BaseModel):
    check_id: str
    title: str
    status: Literal["PASS", "WARN", "FAIL", "SKIP"]
    summary: str
    details: dict[str, Any]
    sql_receipt: SqlReceipt


class SanityReport(BaseModel):
    overall_status: Literal["PASS", "WARN", "FAIL"]
    checks: list[SanityCheckResult]


def _pick_grouping_dimension(config: PulseConfig) -> str | None:
    preferred = ("sourcing_partner", "partner", "channel")
    dim_names = [d.name for d in config.dimensions if d.column is not None]
    for pref in preferred:
        if pref in dim_names:
            return pref
    return dim_names[0] if dim_names else None


def _run_exposure_stability(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str,
    exec_table: str = "v_portfolio",
) -> SanityCheckResult:
    if config.source.mode == "loan_tape":
        sql = f"""
        SELECT
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        """
        exec_sql = sql.replace("FROM v_portfolio", f"FROM {exec_table}")
    else:
        first_dim = config.dimensions[0].name if config.dimensions else ""
        sql = f"""
        SELECT
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure
        FROM v_pre_agg
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
          AND dimension_name = '{first_dim}'
        """
        exec_sql = sql

    row = con.execute(exec_sql).fetchone()
    base_exp = float(row[0] or 0.0) if row else 0.0
    curr_exp = float(row[1] or 0.0) if row else 0.0
    pct_change = ((curr_exp - base_exp) / base_exp * 100.0) if base_exp > 0.0 else 0.0
    threshold = config.thresholds.exposure_jump_pct

    if abs(pct_change) > threshold * 2.0:
        status: Literal["PASS", "WARN", "FAIL", "SKIP"] = "FAIL"
    elif abs(pct_change) > threshold:
        status = "WARN"
    else:
        status = "PASS"

    summary = (
        f"Total exposure changed {pct_change:+.2f}% MoM "
        f"({base_exp:,.0f} -> {curr_exp:,.0f}; threshold +/-{threshold:.1f}%)"
    )
    receipt = SqlReceipt(
        receipt_id="sanity_exposure_stability",
        title="Sanity Check: Exposure Stability MoM",
        duckdb_sql=sql.strip(),
        transpiled_sql=transpile_to_client_sql(sql, config, dialect),
        target_dialect=dialect,
    )
    return SanityCheckResult(
        check_id="exposure_stability",
        title="Exposure Stability",
        status=status,
        summary=summary,
        details={
            "base_exposure": base_exp,
            "curr_exposure": curr_exp,
            "pct_change": round(pct_change, 4),
            "threshold_pct": threshold,
        },
        sql_receipt=receipt,
    )


def _run_non_positive_exposure(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str,
    exec_table: str = "v_portfolio",
) -> SanityCheckResult:
    table_name = "v_portfolio" if config.source.mode == "loan_tape" else "v_pre_agg"
    exec_name = exec_table if config.source.mode == "loan_tape" else "v_pre_agg"
    sql = f"""
    SELECT
        SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS base_bad_rows,
        SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS curr_bad_rows
    FROM {table_name}
    WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
    """
    exec_sql = sql.replace(f"FROM {table_name}", f"FROM {exec_name}")
    row = con.execute(exec_sql).fetchone()
    base_bad = int(row[0] or 0) if row else 0
    curr_bad = int(row[1] or 0) if row else 0
    total_bad = base_bad + curr_bad
    status: Literal["PASS", "WARN", "FAIL", "SKIP"] = "WARN" if total_bad > 0 else "PASS"
    summary = (
        f"Found {total_bad} rows with exposure <= 0 "
        f"(base={base_bad}, curr={curr_bad})"
    )
    receipt = SqlReceipt(
        receipt_id="sanity_non_positive_exposure",
        title="Sanity Check: Non-Positive Exposure Rows",
        duckdb_sql=sql.strip(),
        transpiled_sql=transpile_to_client_sql(sql, config, dialect),
        target_dialect=dialect,
    )
    return SanityCheckResult(
        check_id="non_positive_exposure",
        title="Non-Positive Exposure",
        status=status,
        summary=summary,
        details={
            "base_non_positive_rows": base_bad,
            "curr_non_positive_rows": curr_bad,
            "total_non_positive_rows": total_bad,
        },
        sql_receipt=receipt,
    )


def _run_dimension_null_spike(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str,
    exec_table: str = "v_portfolio",
) -> SanityCheckResult:
    threshold_pp = config.thresholds.null_spike_pp
    if config.source.mode == "pre_aggregated":
        sql = f"""
        SELECT
            dimension_name,
            100.0 * SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND segment_value = 'MISSING/NULL' THEN account_count ELSE 0 END)
                / NULLIF(SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN account_count ELSE 0 END), 0) AS base_null_pct,
            100.0 * SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND segment_value = 'MISSING/NULL' THEN account_count ELSE 0 END)
                / NULLIF(SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN account_count ELSE 0 END), 0) AS curr_null_pct
        FROM v_pre_agg
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        GROUP BY dimension_name
        ORDER BY (COALESCE(curr_null_pct, 0.0) - COALESCE(base_null_pct, 0.0)) DESC
        """
        rows = con.execute(sql).fetchall()
        spikes = []
        for dim_name, base_pct, curr_pct in rows:
            b = float(base_pct or 0.0)
            c = float(curr_pct or 0.0)
            delta = c - b
            if delta >= threshold_pp:
                spikes.append(
                    {
                        "dimension": dim_name,
                        "scope": "portfolio",
                        "base_null_pct": round(b, 3),
                        "curr_null_pct": round(c, 3),
                        "delta_pp": round(delta, 3),
                    }
                )
        status: Literal["PASS", "WARN", "FAIL", "SKIP"] = "WARN" if spikes else "PASS"
        summary = (
            f"Detected {len(spikes)} dimension NULL spike(s) >= {threshold_pp:.1f} pp"
            if spikes
            else f"No dimension NULL spikes >= {threshold_pp:.1f} pp"
        )
        receipt = SqlReceipt(
            receipt_id="sanity_dimension_null_spike",
            title="Sanity Check: Dimension NULL Spike",
            duckdb_sql=sql.strip(),
            transpiled_sql=transpile_to_client_sql(sql, config, dialect),
            target_dialect=dialect,
        )
        return SanityCheckResult(
            check_id="dimension_null_spike",
            title="Dimension NULL Spike",
            status=status,
            summary=summary,
            details={"spikes": spikes, "threshold_pp": threshold_pp},
            sql_receipt=receipt,
        )

    grouping_col = _pick_grouping_dimension(config)
    dim_cols = [d.name for d in config.dimensions]
    null_aggs: list[str] = []
    for dim_name in dim_cols:
        null_aggs.append(
            f"SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND {dim_name} IS NULL THEN 1 ELSE 0 END) AS base_null_{dim_name}"
        )
        null_aggs.append(
            f"SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND {dim_name} IS NULL THEN 1 ELSE 0 END) AS curr_null_{dim_name}"
        )
    null_aggs_sql = ",\n        ".join(null_aggs)

    if grouping_col is not None:
        full_sql = f"""
        SELECT
            CASE WHEN GROUPING({grouping_col}) = 1 THEN 'PORTFOLIO'
                 ELSE COALESCE(CAST({grouping_col} AS VARCHAR), 'MISSING/NULL') END AS group_key,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_total_rows,
            {null_aggs_sql}
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        GROUP BY GROUPING SETS ((), ({grouping_col}))
        """
    else:
        full_sql = f"""
        SELECT
            'PORTFOLIO' AS group_key,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_total_rows,
            {null_aggs_sql}
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        """

    exec_sql = full_sql.replace("FROM v_portfolio", f"FROM {exec_table}")
    rows = con.execute(exec_sql).fetchall()

    spikes: list[dict[str, Any]] = []
    for row in rows:
        group_key = str(row[0])
        base_total = int(row[1] or 0)
        curr_total = int(row[2] or 0)
        if group_key != "PORTFOLIO" and curr_total < 50:
            continue
        for idx, dim_name in enumerate(dim_cols):
            if group_key != "PORTFOLIO" and dim_name == grouping_col:
                continue
            b_null = int(row[3 + idx * 2] or 0)
            c_null = int(row[3 + idx * 2 + 1] or 0)
            b_pct = (100.0 * b_null / base_total) if base_total > 0 else 0.0
            c_pct = (100.0 * c_null / curr_total) if curr_total > 0 else 0.0
            delta_pp = c_pct - b_pct
            if delta_pp >= threshold_pp:
                spikes.append(
                    {
                        "dimension": dim_name,
                        "grouping_column": grouping_col or "PORTFOLIO",
                        "offending_segment": group_key,
                        "base_null_pct": round(b_pct, 3),
                        "curr_null_pct": round(c_pct, 3),
                        "delta_pp": round(delta_pp, 3),
                        "curr_null_rows": c_null,
                        "curr_total_rows": curr_total,
                    }
                )
    spikes.sort(key=lambda s: (s["delta_pp"], s["curr_null_rows"]), reverse=True)

    status = "WARN" if spikes else "PASS"
    if spikes:
        top = spikes[0]
        summary = (
            f"NULL spike detected in '{top['dimension']}' "
            f"({top['grouping_column']}={top['offending_segment']}: "
            f"{top['base_null_pct']:.2f}% -> {top['curr_null_pct']:.2f}%, "
            f"{top['delta_pp']:+.2f} pp, {top['curr_null_rows']:,} rows)"
        )
    else:
        summary = f"No dimension NULL spikes >= {threshold_pp:.1f} pp"

    receipt = SqlReceipt(
        receipt_id="sanity_dimension_null_spike",
        title="Sanity Check: Dimension NULL Spike & Offender Attribution",
        duckdb_sql=full_sql.strip(),
        transpiled_sql=transpile_to_client_sql(full_sql, config, dialect),
        target_dialect=dialect,
    )
    return SanityCheckResult(
        check_id="dimension_null_spike",
        title="Dimension NULL Spike",
        status=status,
        summary=summary,
        details={
            "grouping_column": grouping_col,
            "threshold_pp": threshold_pp,
            "spikes": spikes,
        },
        sql_receipt=receipt,
    )


def _run_impossible_dpd_jump(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str,
    exec_table: str = "v_portfolio",
) -> SanityCheckResult:
    if config.source.mode == "pre_aggregated":
        placeholder_sql = (
            f"SELECT COUNT(*) AS impossible_jumps FROM v_pre_agg "
            f"WHERE snapshot_month = DATE '{curr_month}'"
        )
        return SanityCheckResult(
            check_id="impossible_dpd_jump",
            title="Impossible DPD Jump (0 -> 90+)",
            status="SKIP",
            summary="Skipped loan-level 0 -> 90+ DPD jump check in pre_aggregated mode",
            details={"skipped": True, "reason": "pre_aggregated mode"},
            sql_receipt=SqlReceipt(
                receipt_id="sanity_impossible_dpd_jump",
                title="Sanity Check: Impossible DPD Jump (Skipped)",
                duckdb_sql=placeholder_sql,
                transpiled_sql=transpile_to_client_sql(placeholder_sql, config, dialect),
                target_dialect=dialect,
            ),
        )

    clean_sql = f"""
    WITH ordered AS (
        SELECT
            loan_id,
            snapshot_month,
            dpd,
            exposure,
            LAG(dpd) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_dpd,
            LAG(snapshot_month) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_month
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
    )
    SELECT
        COUNT(*) AS jump_count,
        COALESCE(SUM(exposure), 0.0) AS jump_exposure
    FROM ordered
    WHERE snapshot_month = DATE '{curr_month}'
      AND prev_month = DATE '{base_month}'
      AND date_diff('month', prev_month, snapshot_month) = 1
      AND prev_dpd = 0
      AND dpd >= 90
    """
    exec_sql = clean_sql.replace("FROM v_portfolio", f"FROM {exec_table}")
    row = con.execute(exec_sql).fetchone()
    jump_count = int(row[0] or 0) if row else 0
    jump_exposure = float(row[1] or 0.0) if row else 0.0
    status: Literal["PASS", "WARN", "FAIL", "SKIP"] = "FAIL" if jump_count > 0 else "PASS"
    summary = (
        f"Detected {jump_count} account(s) jumping directly from 0 DPD in {base_month} "
        f"to 90+ DPD in {curr_month} (exposure={jump_exposure:,.0f})"
    )
    receipt = SqlReceipt(
        receipt_id="sanity_impossible_dpd_jump",
        title="Sanity Check: Impossible 0 -> 90+ DPD Jumps",
        duckdb_sql=clean_sql.strip(),
        transpiled_sql=transpile_to_client_sql(clean_sql, config, dialect),
        target_dialect=dialect,
    )
    return SanityCheckResult(
        check_id="impossible_dpd_jump",
        title="Impossible DPD Jump (0 -> 90+)",
        status=status,
        summary=summary,
        details={
            "jump_count": jump_count,
            "jump_exposure": jump_exposure,
        },
        sql_receipt=receipt,
    )


def _run_loan_tape_combined_checks(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str,
    exec_table: str,
) -> list[SanityCheckResult]:
    grouping_col = _pick_grouping_dimension(config)
    dim_cols = [d.name for d in config.dimensions]
    null_aggs: list[str] = []
    for dim_name in dim_cols:
        null_aggs.append(
            f"SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND {dim_name} IS NULL THEN 1 ELSE 0 END) AS base_null_{dim_name}"
        )
        null_aggs.append(
            f"SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND {dim_name} IS NULL THEN 1 ELSE 0 END) AS curr_null_{dim_name}"
        )
    null_aggs_sql = ",\n        ".join(null_aggs)

    exp_sql = f"""
        SELECT
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        """.strip()

    nonpos_sql = f"""
    SELECT
        SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS base_bad_rows,
        SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS curr_bad_rows
    FROM v_portfolio
    WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
    """.strip()

    if grouping_col is not None:
        null_sql = f"""
        SELECT
            CASE WHEN GROUPING({grouping_col}) = 1 THEN 'PORTFOLIO'
                 ELSE COALESCE(CAST({grouping_col} AS VARCHAR), 'MISSING/NULL') END AS group_key,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_total_rows,
            {null_aggs_sql}
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        GROUP BY GROUPING SETS ((), ({grouping_col}))
        """.strip()
        combined_exec = f"""
        SELECT
            CASE WHEN GROUPING({grouping_col}) = 1 THEN 'PORTFOLIO'
                 ELSE COALESCE(CAST({grouping_col} AS VARCHAR), 'MISSING/NULL') END AS group_key,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS base_bad_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS curr_bad_rows,
            {null_aggs_sql}
        FROM {exec_table}
        GROUP BY GROUPING SETS ((), ({grouping_col}))
        """
    else:
        null_sql = f"""
        SELECT
            'PORTFOLIO' AS group_key,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_total_rows,
            {null_aggs_sql}
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        """.strip()
        combined_exec = f"""
        SELECT
            'PORTFOLIO' AS group_key,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_total_rows,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS base_bad_rows,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND exposure <= 0 THEN 1 ELSE 0 END) AS curr_bad_rows,
            {null_aggs_sql}
        FROM {exec_table}
        """

    rows = con.execute(combined_exec).fetchall()
    base_exp = 0.0
    curr_exp = 0.0
    base_bad = 0
    curr_bad = 0
    threshold_pp = config.thresholds.null_spike_pp
    spikes: list[dict[str, Any]] = []

    for row in rows:
        group_key = str(row[0])
        base_total = int(row[1] or 0)
        curr_total = int(row[2] or 0)
        if group_key == "PORTFOLIO":
            base_exp = float(row[3] or 0.0)
            curr_exp = float(row[4] or 0.0)
            base_bad = int(row[5] or 0)
            curr_bad = int(row[6] or 0)
        if group_key != "PORTFOLIO" and curr_total < 50:
            continue
        for idx, dim_name in enumerate(dim_cols):
            if group_key != "PORTFOLIO" and dim_name == grouping_col:
                continue
            b_null = int(row[7 + idx * 2] or 0)
            c_null = int(row[7 + idx * 2 + 1] or 0)
            b_pct = (100.0 * b_null / base_total) if base_total > 0 else 0.0
            c_pct = (100.0 * c_null / curr_total) if curr_total > 0 else 0.0
            delta_pp = c_pct - b_pct
            if delta_pp >= threshold_pp:
                spikes.append(
                    {
                        "dimension": dim_name,
                        "grouping_column": grouping_col or "PORTFOLIO",
                        "offending_segment": group_key,
                        "base_null_pct": round(b_pct, 3),
                        "curr_null_pct": round(c_pct, 3),
                        "delta_pp": round(delta_pp, 3),
                        "curr_null_rows": c_null,
                        "curr_total_rows": curr_total,
                    }
                )
    spikes.sort(key=lambda s: (s["delta_pp"], s["curr_null_rows"]), reverse=True)

    pct_change = ((curr_exp - base_exp) / base_exp * 100.0) if base_exp > 0.0 else 0.0
    threshold = config.thresholds.exposure_jump_pct
    if abs(pct_change) > threshold * 2.0:
        exp_status: Literal["PASS", "WARN", "FAIL", "SKIP"] = "FAIL"
    elif abs(pct_change) > threshold:
        exp_status = "WARN"
    else:
        exp_status = "PASS"

    exp_check = SanityCheckResult(
        check_id="exposure_stability",
        title="Exposure Stability",
        status=exp_status,
        summary=(
            f"Total exposure changed {pct_change:+.2f}% MoM "
            f"({base_exp:,.0f} -> {curr_exp:,.0f}; threshold +/-{threshold:.1f}%)"
        ),
        details={
            "base_exposure": base_exp,
            "curr_exposure": curr_exp,
            "pct_change": round(pct_change, 4),
            "threshold_pct": threshold,
        },
        sql_receipt=SqlReceipt(
            receipt_id="sanity_exposure_stability",
            title="Sanity Check: Exposure Stability MoM",
            duckdb_sql=exp_sql,
            transpiled_sql=transpile_to_client_sql(exp_sql, config, dialect),
            target_dialect=dialect,
        ),
    )

    total_bad = base_bad + curr_bad
    nonpos_check = SanityCheckResult(
        check_id="non_positive_exposure",
        title="Non-Positive Exposure",
        status="WARN" if total_bad > 0 else "PASS",
        summary=f"Found {total_bad} rows with exposure <= 0 (base={base_bad}, curr={curr_bad})",
        details={
            "base_non_positive_rows": base_bad,
            "curr_non_positive_rows": curr_bad,
            "total_non_positive_rows": total_bad,
        },
        sql_receipt=SqlReceipt(
            receipt_id="sanity_non_positive_exposure",
            title="Sanity Check: Non-Positive Exposure Rows",
            duckdb_sql=nonpos_sql,
            transpiled_sql=transpile_to_client_sql(nonpos_sql, config, dialect),
            target_dialect=dialect,
        ),
    )

    if spikes:
        top = spikes[0]
        null_summary = (
            f"NULL spike detected in '{top['dimension']}' "
            f"({top['grouping_column']}={top['offending_segment']}: "
            f"{top['base_null_pct']:.2f}% -> {top['curr_null_pct']:.2f}%, "
            f"{top['delta_pp']:+.2f} pp, {top['curr_null_rows']:,} rows)"
        )
    else:
        null_summary = f"No dimension NULL spikes >= {threshold_pp:.1f} pp"

    null_check = SanityCheckResult(
        check_id="dimension_null_spike",
        title="Dimension NULL Spike",
        status="WARN" if spikes else "PASS",
        summary=null_summary,
        details={
            "grouping_column": grouping_col,
            "threshold_pp": threshold_pp,
            "spikes": spikes,
        },
        sql_receipt=SqlReceipt(
            receipt_id="sanity_dimension_null_spike",
            title="Sanity Check: Dimension NULL Spike & Offender Attribution",
            duckdb_sql=null_sql,
            transpiled_sql=transpile_to_client_sql(null_sql, config, dialect),
            target_dialect=dialect,
        ),
    )

    jump_check = _run_impossible_dpd_jump(con, config, base_month, curr_month, dialect, exec_table)
    return [exp_check, nonpos_check, null_check, jump_check]


def run_sanity_checks(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
    shared_win_table: str | None = None,
) -> SanityReport:
    resolved_dialect = resolve_dialect(config, dialect)
    exec_table = shared_win_table or "v_portfolio"
    created_temp = False
    if config.source.mode == "loan_tape" and shared_win_table is None:
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE _pulse_sanity_win AS
            SELECT * FROM v_portfolio
            WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
            """
        )
        exec_table = "_pulse_sanity_win"
        created_temp = True

    try:
        if config.source.mode == "loan_tape":
            checks = _run_loan_tape_combined_checks(
                con, config, base_month, curr_month, resolved_dialect, exec_table
            )
        else:
            checks = [
                _run_exposure_stability(con, config, base_month, curr_month, resolved_dialect, exec_table),
                _run_non_positive_exposure(con, config, base_month, curr_month, resolved_dialect, exec_table),
                _run_dimension_null_spike(con, config, base_month, curr_month, resolved_dialect, exec_table),
                _run_impossible_dpd_jump(con, config, base_month, curr_month, resolved_dialect, exec_table),
            ]
    finally:
        if created_temp:
            con.execute("DROP TABLE IF EXISTS _pulse_sanity_win")

    if any(c.status == "FAIL" for c in checks):
        overall: Literal["PASS", "WARN", "FAIL"] = "FAIL"
    elif any(c.status == "WARN" for c in checks):
        overall = "WARN"
    else:
        overall = "PASS"

    return SanityReport(overall_status=overall, checks=checks)
