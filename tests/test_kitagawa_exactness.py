from __future__ import annotations

import duckdb

from engine.kitagawa import run_all_kitagawa, run_kitagawa_1d
from engine.schema import (
    ColumnsConfig,
    DimensionConfig,
    MetricConfig,
    MetricsConfig,
    PulseConfig,
    SourceConfig,
    ThresholdsConfig,
    load_portfolio_connection,
)


def _make_unit_config() -> PulseConfig:
    return PulseConfig(
        project_name="UnitTest",
        target_sql_dialect="duckdb",
        source=SourceConfig(mode="loan_tape", path="dummy.parquet", client_table="raw_tbl"),
        columns=ColumnsConfig(
            loan_id="acct",
            snapshot_month="dt",
            origination_month="orig",
            exposure="bal",
            dpd="dpd",
            emi_bounced="bounce",
        ),
        metrics=MetricsConfig(
            primary_kpi=MetricConfig(
                name="30+ DPD",
                numerator_expr="CASE WHEN dpd >= 30 THEN bal ELSE 0 END",
                denominator_expr="bal",
            )
        ),
        dimensions=[DimensionConfig(name="channel", column="channel")],
        thresholds=ThresholdsConfig(),
    )


def _setup_in_memory_view(rows: list[tuple[str, str, str, float, int, int, str | None]]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TEMP TABLE raw_loans (
            acct VARCHAR,
            dt DATE,
            orig DATE,
            bal DOUBLE,
            dpd INTEGER,
            bounce INTEGER,
            channel VARCHAR
        )
        """
    )
    con.executemany("INSERT INTO raw_loans VALUES (?, CAST(? AS DATE), CAST(? AS DATE), ?, ?, ?, ?)", rows)
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE v_portfolio AS
        SELECT
            acct AS loan_id,
            dt AS snapshot_month,
            orig AS origination_month,
            bal AS exposure,
            dpd AS dpd,
            bounce AS emi_bounced,
            date_diff('month', orig, dt) AS mob,
            CASE
                WHEN dpd = 0 THEN 'Current'
                WHEN dpd <= 30 THEN '1-30'
                WHEN dpd <= 60 THEN '31-60'
                WHEN dpd <= 90 THEN '61-90'
                ELSE '90+'
            END AS dpd_bucket,
            CAST(CASE WHEN dpd >= 30 THEN bal ELSE 0 END AS DOUBLE) AS kpi_numerator,
            CAST(bal AS DOUBLE) AS kpi_denominator,
            channel
        FROM raw_loans
        """
    )
    return con


def test_kitagawa_standard_appearing_disappearing_and_null_segments() -> None:
    cfg = _make_unit_config()
    rows: list[tuple[str, str, str, float, int, int, str | None]] = [
        ("L1", "2026-08-01", "2026-01-01", 100.0, 0, 0, "Alpha"),
        ("L2", "2026-08-01", "2026-01-01", 100.0, 45, 0, "Alpha"),
        ("L3", "2026-08-01", "2026-01-01", 200.0, 0, 0, "Beta"),
        ("L4", "2026-08-01", "2026-01-01", 100.0, 45, 0, "Disappearing"),
        ("L1", "2026-09-01", "2026-01-01", 150.0, 0, 0, "Alpha"),
        ("L2", "2026-09-01", "2026-01-01", 150.0, 45, 0, "Alpha"),
        ("L3", "2026-09-01", "2026-01-01", 100.0, 45, 0, "Beta"),
        ("L5", "2026-09-01", "2026-09-01", 120.0, 45, 0, "NewEntrant"),
        ("L6", "2026-09-01", "2026-09-01", 80.0, 0, 0, None),
    ]
    con = _setup_in_memory_view(rows)
    try:
        bridge = run_kitagawa_1d(con, cfg, "channel", "2026-08-01", "2026-09-01", "duckdb")
        assert abs((bridge.total_rate_bps + bridge.total_mix_bps) - bridge.headline_delta_bps) < 1e-9
        assert abs(bridge.reconciliation_residual_bps) < 1e-9

        by_seg = {s.segment: s for s in bridge.segments}
        assert abs(by_seg["NewEntrant"].rate_effect_bps) < 1e-12
        assert abs(by_seg["Disappearing"].rate_effect_bps) < 1e-12
        assert abs(by_seg["MISSING/NULL"].rate_effect_bps) < 1e-12
        assert by_seg["MISSING/NULL"].base_share_pct == 0.0
        assert by_seg["MISSING/NULL"].curr_share_pct > 0.0
    finally:
        con.close()


def test_kitagawa_exact_reconciliation_on_full_nbfc_dataset() -> None:
    con, cfg = load_portfolio_connection("configs/nbfc_demo.yaml")
    try:
        summary = run_all_kitagawa(con, cfg, "2026-08-01", "2026-09-01")
        assert abs(summary.max_reconciliation_residual_bps) < 1e-9
        for bridge in summary.bridges_1d:
            assert abs((bridge.total_rate_bps + bridge.total_mix_bps) - bridge.headline_delta_bps) < 1e-9
            assert abs(bridge.reconciliation_residual_bps) < 1e-9
        assert summary.bridge_2d is not None
        b2 = summary.bridge_2d
        assert abs((b2.total_rate_bps + b2.total_mix_bps) - b2.headline_delta_bps) < 1e-9
        assert abs(b2.reconciliation_residual_bps) < 1e-9
    finally:
        con.close()
