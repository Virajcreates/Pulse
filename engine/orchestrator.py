from __future__ import annotations

import time
from pathlib import Path

import duckdb
from pydantic import BaseModel

from engine.kitagawa import KitagawaSummary, run_all_kitagawa
from engine.rollrate import RollRateReport, run_rollrate_analysis
from engine.sanity import SanityReport, run_sanity_checks
from engine.schema import PulseConfig, load_portfolio_connection
from engine.sql_receipts import generate_zero_pii_extract_sql, resolve_dialect
from engine.vintage import VintageReport, run_vintage_analysis


class DiagnosticResult(BaseModel):
    project_name: str
    kpi_name: str
    source_mode: str
    base_month: str
    curr_month: str
    target_dialect: str
    execution_time_ms: float
    sanity: SanityReport
    kitagawa: KitagawaSummary
    vintage: VintageReport | None = None
    rollrate: RollRateReport | None = None
    zero_pii_extract_sql: str


def get_available_months(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
) -> list[str]:
    table_name = "v_portfolio" if config.source.mode == "loan_tape" else "v_pre_agg"
    rows = con.execute(
        f"SELECT DISTINCT CAST(snapshot_month AS VARCHAR) AS m FROM {table_name} ORDER BY m"
    ).fetchall()
    return [str(r[0]) for r in rows if r[0] is not None]


def validate_snapshot_window(
    available_months: list[str],
    base_month: str,
    curr_month: str,
    source_path: str = "",
) -> None:
    if not available_months:
        raise ValueError(f"Dataset '{source_path}' contains no snapshot_month rows.")

    available_set = set(available_months)
    missing = [m for m in (base_month, curr_month) if m not in available_set]
    if missing:
        raise ValueError(
            f"Snapshot month(s) not found in dataset: {', '.join(missing)}. "
            f"Available snapshot_month range: {available_months[0]} to {available_months[-1]} "
            f"({len(available_months)} months)."
        )
    if base_month == curr_month:
        raise ValueError(
            f"base_month and curr_month must be different (got {base_month}). "
            f"Available snapshot_month range: {available_months[0]} to {available_months[-1]} "
            f"({len(available_months)} months)."
        )


def run_full_diagnosis_with_con(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
    available_months: list[str] | None = None,
) -> DiagnosticResult:
    t0 = time.perf_counter()
    months = available_months if available_months is not None else get_available_months(con, config)
    validate_snapshot_window(months, base_month, curr_month, config.source.path)

    resolved_dialect = resolve_dialect(config, dialect)
    shared_win: str | None = None
    if config.source.mode == "loan_tape":
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE _pulse_win_2m AS
            SELECT * FROM v_portfolio
            WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
            """
        )
        shared_win = "_pulse_win_2m"

    try:
        sanity = run_sanity_checks(con, config, base_month, curr_month, resolved_dialect, shared_win)
        kitagawa = run_all_kitagawa(con, config, base_month, curr_month, resolved_dialect, shared_win)
    finally:
        if shared_win is not None:
            con.execute("DROP TABLE IF EXISTS _pulse_win_2m")

    vintage: VintageReport | None = None
    rollrate: RollRateReport | None = None
    if config.source.mode == "loan_tape":
        vintage = run_vintage_analysis(con, config, curr_month, resolved_dialect)
        rollrate = run_rollrate_analysis(con, config, base_month, curr_month, resolved_dialect)

    extract_sql = generate_zero_pii_extract_sql(
        config, base_month, curr_month, resolved_dialect
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return DiagnosticResult(
        project_name=config.project_name,
        kpi_name=config.metrics.primary_kpi.name,
        source_mode=config.source.mode,
        base_month=base_month,
        curr_month=curr_month,
        target_dialect=resolved_dialect,
        execution_time_ms=round(elapsed_ms, 2),
        sanity=sanity,
        kitagawa=kitagawa,
        vintage=vintage,
        rollrate=rollrate,
        zero_pii_extract_sql=extract_sql,
    )


def run_full_diagnosis(
    config_path: str | Path,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
) -> DiagnosticResult:
    t0 = time.perf_counter()
    con, config = load_portfolio_connection(config_path)
    try:
        result = run_full_diagnosis_with_con(con, config, base_month, curr_month, dialect)
        total_ms = (time.perf_counter() - t0) * 1000.0
        return result.model_copy(update={"execution_time_ms": round(total_ms, 2)})
    finally:
        con.close()
