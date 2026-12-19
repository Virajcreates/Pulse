from __future__ import annotations

from typing import Any, Literal

import duckdb
from pydantic import BaseModel

from engine.schema import PulseConfig
from engine.sql_receipts import (
    ReconciliationMeta,
    SqlReceipt,
    resolve_dialect,
    transpile_to_client_sql,
)


class KitagawaSegment(BaseModel):
    segment: str
    base_exposure: float
    curr_exposure: float
    base_share_pct: float
    curr_share_pct: float
    base_rate_pct: float
    curr_rate_pct: float
    mix_effect_bps: float
    rate_effect_bps: float
    total_effect_bps: float
    base_accounts: int
    curr_accounts: int


class KitagawaBridge(BaseModel):
    dimension: str
    base_month: str
    curr_month: str
    base_exposure: float
    curr_exposure: float
    base_rate_pct: float
    curr_rate_pct: float
    headline_delta_bps: float
    total_mix_bps: float
    total_rate_bps: float
    reconciliation_residual_bps: float
    explanatory_power_score: float
    segments: list[KitagawaSegment]
    sql_receipt: SqlReceipt


class KitagawaDriver(BaseModel):
    dimension: str
    segment: str
    effect_type: Literal["mix", "rate"]
    effect_bps: float
    base_share_pct: float
    curr_share_pct: float
    base_rate_pct: float
    curr_rate_pct: float


class KitagawaSummary(BaseModel):
    base_month: str
    curr_month: str
    base_exposure: float
    curr_exposure: float
    base_rate_pct: float
    curr_rate_pct: float
    headline_delta_bps: float
    max_reconciliation_residual_bps: float
    bridges_1d: list[KitagawaBridge]
    top_mix_driver: KitagawaDriver | None
    top_rate_driver: KitagawaDriver | None
    bridge_2d: KitagawaBridge | None
    top_2d_pocket: KitagawaSegment | None


def _build_kitagawa_sql(
    config: PulseConfig,
    segment_expr: str,
    base_month: str,
    curr_month: str,
    pre_agg_dimension: str | None = None,
) -> str:
    if config.source.mode == "pre_aggregated":
        assert pre_agg_dimension is not None
        seg_cte = f"""
        SELECT
            COALESCE(CAST(segment_value AS VARCHAR), 'MISSING/NULL') AS segment,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN kpi_numerator ELSE 0.0 END) AS base_num,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN kpi_numerator ELSE 0.0 END) AS curr_num,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN kpi_denominator ELSE 0.0 END) AS base_den,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN kpi_denominator ELSE 0.0 END) AS curr_den,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN account_count ELSE 0 END) AS base_accounts,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN account_count ELSE 0 END) AS curr_accounts
        FROM v_pre_agg
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
          AND dimension_name = '{pre_agg_dimension}'
        GROUP BY COALESCE(CAST(segment_value AS VARCHAR), 'MISSING/NULL')
        """
    else:
        seg_cte = f"""
        SELECT
            {segment_expr} AS segment,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN kpi_numerator ELSE 0.0 END) AS base_num,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN kpi_numerator ELSE 0.0 END) AS curr_num,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN kpi_denominator ELSE 0.0 END) AS base_den,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN kpi_denominator ELSE 0.0 END) AS curr_den,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_accounts,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_accounts
        FROM v_portfolio
        WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        GROUP BY {segment_expr}
        """

    return f"""
    WITH seg_agg AS (
        {seg_cte}
    ),
    totals AS (
        SELECT
            SUM(base_den) AS total_base_den,
            SUM(curr_den) AS total_curr_den,
            SUM(base_num) / NULLIF(SUM(base_den), 0.0) AS r_0,
            SUM(curr_num) / NULLIF(SUM(curr_den), 0.0) AS r_1
        FROM seg_agg
    ),
    rates AS (
        SELECT
            s.*,
            t.r_0,
            t.r_1,
            (t.r_0 + t.r_1) / 2.0 AS r_bar,
            s.base_den / NULLIF(t.total_base_den, 0.0) AS w_0,
            s.curr_den / NULLIF(t.total_curr_den, 0.0) AS w_1,
            CASE WHEN s.base_den > 0.0 THEN s.base_num / s.base_den ELSE NULL END AS raw_r0,
            CASE WHEN s.curr_den > 0.0 THEN s.curr_num / s.curr_den ELSE NULL END AS raw_r1
        FROM seg_agg s
        CROSS JOIN totals t
    ),
    eff AS (
        SELECT
            *,
            COALESCE(raw_r0, raw_r1, 0.0) AS r_0_eff,
            COALESCE(raw_r1, raw_r0, 0.0) AS r_1_eff
        FROM rates
    )
    SELECT
        segment,
        base_exposure,
        curr_exposure,
        w_0 * 100.0 AS base_share_pct,
        w_1 * 100.0 AS curr_share_pct,
        r_0_eff * 100.0 AS base_rate_pct,
        r_1_eff * 100.0 AS curr_rate_pct,
        (w_1 - w_0) * (((r_0_eff + r_1_eff) / 2.0) - r_bar) * 10000.0 AS mix_effect_bps,
        ((w_0 + w_1) / 2.0) * (r_1_eff - r_0_eff) * 10000.0 AS rate_effect_bps,
        (
            ((w_1 - w_0) * (((r_0_eff + r_1_eff) / 2.0) - r_bar))
            + (((w_0 + w_1) / 2.0) * (r_1_eff - r_0_eff))
        ) * 10000.0 AS total_effect_bps,
        base_accounts,
        curr_accounts,
        r_0 * 100.0 AS headline_base_rate_pct,
        r_1 * 100.0 AS headline_curr_rate_pct
    FROM eff
    ORDER BY ABS(total_effect_bps) DESC
    """.strip()


def _build_bridge_from_kitagawa_rows(
    config: PulseConfig,
    dimension_label: str,
    sql: str,
    rows: list[tuple[Any, ...]],
    base_month: str,
    curr_month: str,
    dialect: str,
    receipt_id: str,
    title: str,
) -> KitagawaBridge:
    segments: list[KitagawaSegment] = []
    base_exposure = 0.0
    curr_exposure = 0.0
    total_mix_bps = 0.0
    total_rate_bps = 0.0
    base_rate_pct = 0.0
    curr_rate_pct = 0.0

    for idx, row in enumerate(rows):
        seg = KitagawaSegment(
            segment=str(row[0]),
            base_exposure=float(row[1] or 0.0),
            curr_exposure=float(row[2] or 0.0),
            base_share_pct=float(row[3] or 0.0),
            curr_share_pct=float(row[4] or 0.0),
            base_rate_pct=float(row[5] or 0.0),
            curr_rate_pct=float(row[6] or 0.0),
            mix_effect_bps=float(row[7] or 0.0),
            rate_effect_bps=float(row[8] or 0.0),
            total_effect_bps=float(row[9] or 0.0),
            base_accounts=int(row[10] or 0),
            curr_accounts=int(row[11] or 0),
        )
        segments.append(seg)
        base_exposure += seg.base_exposure
        curr_exposure += seg.curr_exposure
        total_mix_bps += seg.mix_effect_bps
        total_rate_bps += seg.rate_effect_bps
        if idx == 0:
            base_rate_pct = float(row[12] or 0.0)
            curr_rate_pct = float(row[13] or 0.0)

    headline_delta_bps = (curr_rate_pct - base_rate_pct) * 100.0
    residual_bps = abs((total_mix_bps + total_rate_bps) - headline_delta_bps)

    ranked_by_total = sorted(
        segments,
        key=lambda s: abs(s.total_effect_bps),
        reverse=True,
    )
    top1_bps = abs(ranked_by_total[0].total_effect_bps) if ranked_by_total else 0.0
    top2_bps = sum(abs(s.total_effect_bps) for s in ranked_by_total[:2])
    explanatory_power_score = top2_bps + 0.5 * abs(total_mix_bps) + 0.5 * top1_bps

    receipt = SqlReceipt(
        receipt_id=receipt_id,
        title=title,
        duckdb_sql=sql,
        transpiled_sql=transpile_to_client_sql(sql, config, dialect),
        target_dialect=dialect,
        reconciliation=ReconciliationMeta(
            row_count=len(segments),
            base_exposure=base_exposure,
            curr_exposure=curr_exposure,
            base_rate_pct=base_rate_pct,
            curr_rate_pct=curr_rate_pct,
            headline_delta_bps=headline_delta_bps,
        ),
    )

    return KitagawaBridge(
        dimension=dimension_label,
        base_month=base_month,
        curr_month=curr_month,
        base_exposure=base_exposure,
        curr_exposure=curr_exposure,
        base_rate_pct=base_rate_pct,
        curr_rate_pct=curr_rate_pct,
        headline_delta_bps=headline_delta_bps,
        total_mix_bps=total_mix_bps,
        total_rate_bps=total_rate_bps,
        reconciliation_residual_bps=residual_bps,
        explanatory_power_score=explanatory_power_score,
        segments=segments,
        sql_receipt=receipt,
    )


def _execute_kitagawa_query(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    dimension_label: str,
    sql: str,
    base_month: str,
    curr_month: str,
    dialect: str,
    receipt_id: str,
    title: str,
    exec_table: str | None = None,
) -> KitagawaBridge:
    exec_sql = sql.replace("FROM v_portfolio", f"FROM {exec_table}") if exec_table else sql
    rows = con.execute(exec_sql).fetchall()
    return _build_bridge_from_kitagawa_rows(
        config=config,
        dimension_label=dimension_label,
        sql=sql,
        rows=rows,
        base_month=base_month,
        curr_month=curr_month,
        dialect=dialect,
        receipt_id=receipt_id,
        title=title,
    )


def run_kitagawa_1d(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    dimension: str,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
    exec_table: str | None = None,
) -> KitagawaBridge:
    resolved_dialect = resolve_dialect(config, dialect)
    seg_expr = f"COALESCE(CAST({dimension} AS VARCHAR), 'MISSING/NULL')"
    sql = _build_kitagawa_sql(
        config=config,
        segment_expr=seg_expr,
        base_month=base_month,
        curr_month=curr_month,
        pre_agg_dimension=dimension if config.source.mode == "pre_aggregated" else None,
    )
    return _execute_kitagawa_query(
        con=con,
        config=config,
        dimension_label=dimension,
        sql=sql,
        base_month=base_month,
        curr_month=curr_month,
        dialect=resolved_dialect,
        receipt_id=f"kitagawa_1d_{dimension}",
        title=f"Kitagawa 1D Decomposition: {dimension}",
        exec_table=exec_table,
    )


def run_kitagawa_2d(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    dim1: str,
    dim2: str,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
    exec_table: str | None = None,
) -> KitagawaBridge:
    if config.source.mode == "pre_aggregated":
        raise ValueError("2D Kitagawa cross-cut requires loan_tape mode")
    resolved_dialect = resolve_dialect(config, dialect)
    seg_expr = (
        f"COALESCE(CAST({dim1} AS VARCHAR), 'MISSING/NULL') "
        f"|| ' x ' || COALESCE(CAST({dim2} AS VARCHAR), 'MISSING/NULL')"
    )
    sql = _build_kitagawa_sql(
        config=config,
        segment_expr=seg_expr,
        base_month=base_month,
        curr_month=curr_month,
    )
    return _execute_kitagawa_query(
        con=con,
        config=config,
        dimension_label=f"{dim1} x {dim2}",
        sql=sql,
        base_month=base_month,
        curr_month=curr_month,
        dialect=resolved_dialect,
        receipt_id=f"kitagawa_2d_{dim1}_{dim2}",
        title=f"Kitagawa 2D Cross-Cut: {dim1} x {dim2}",
        exec_table=exec_table,
    )


def _run_all_1d_grouping_sets(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str,
    exec_table: str,
) -> list[KitagawaBridge]:
    dims = [d.name for d in config.dimensions]
    dim_cast_cols = ", ".join(
        f"COALESCE(CAST({d} AS VARCHAR), 'MISSING/NULL') AS _dim_{idx}"
        for idx, d in enumerate(dims)
    )
    dim_aliases = [f"_dim_{idx}" for idx in range(len(dims))]
    grouping_flags = ", ".join(f"GROUPING({a}) AS _g_{idx}" for idx, a in enumerate(dim_aliases))
    grouping_sets = ", ".join(f"({a})" for a in dim_aliases)

    grouped_sql = f"""
    WITH pre AS (
        SELECT
            snapshot_month,
            exposure,
            kpi_numerator,
            kpi_denominator,
            {dim_cast_cols}
        FROM {exec_table}
    )
    SELECT
        {grouping_flags},
        {", ".join(dim_aliases)},
        SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN exposure ELSE 0.0 END) AS base_exposure,
        SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN exposure ELSE 0.0 END) AS curr_exposure,
        SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN kpi_numerator ELSE 0.0 END) AS base_num,
        SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN kpi_numerator ELSE 0.0 END) AS curr_num,
        SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN kpi_denominator ELSE 0.0 END) AS base_den,
        SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN kpi_denominator ELSE 0.0 END) AS curr_den,
        SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_accounts,
        SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_accounts
    FROM pre
    GROUP BY GROUPING SETS ({grouping_sets})
    """

    raw_rows = con.execute(grouped_sql).fetchall()
    n_dims = len(dims)
    grouped_by_dim: dict[str, list[tuple[str, float, float, float, float, float, float, int, int]]] = {
        d: [] for d in dims
    }
    for row in raw_rows:
        active_idx = next(idx for idx in range(n_dims) if int(row[idx]) == 0)
        seg_name = str(row[n_dims + active_idx])
        offset = 2 * n_dims
        grouped_by_dim[dims[active_idx]].append(
            (
                seg_name,
                float(row[offset] or 0.0),
                float(row[offset + 1] or 0.0),
                float(row[offset + 2] or 0.0),
                float(row[offset + 3] or 0.0),
                float(row[offset + 4] or 0.0),
                float(row[offset + 5] or 0.0),
                int(row[offset + 6] or 0),
                int(row[offset + 7] or 0),
            )
        )

    bridges: list[KitagawaBridge] = []
    for dim_name in dims:
        seg_rows = grouped_by_dim[dim_name]
        tot_base_den = sum(r[5] for r in seg_rows)
        tot_curr_den = sum(r[6] for r in seg_rows)
        tot_base_num = sum(r[3] for r in seg_rows)
        tot_curr_num = sum(r[4] for r in seg_rows)
        r_0 = (tot_base_num / tot_base_den) if tot_base_den != 0.0 else 0.0
        r_1 = (tot_curr_num / tot_curr_den) if tot_curr_den != 0.0 else 0.0
        r_bar = (r_0 + r_1) / 2.0

        computed_rows: list[tuple[Any, ...]] = []
        for seg_name, b_exp, c_exp, b_num, c_num, b_den, c_den, b_accts, c_accts in seg_rows:
            w_0 = (b_den / tot_base_den) if tot_base_den != 0.0 else 0.0
            w_1 = (c_den / tot_curr_den) if tot_curr_den != 0.0 else 0.0
            raw_r0 = (b_num / b_den) if b_den > 0.0 else None
            raw_r1 = (c_num / c_den) if c_den > 0.0 else None
            r0_eff = raw_r0 if raw_r0 is not None else (raw_r1 if raw_r1 is not None else 0.0)
            r1_eff = raw_r1 if raw_r1 is not None else (raw_r0 if raw_r0 is not None else 0.0)
            mix_bps = (w_1 - w_0) * (((r0_eff + r1_eff) / 2.0) - r_bar) * 10000.0
            rate_bps = ((w_0 + w_1) / 2.0) * (r1_eff - r0_eff) * 10000.0
            tot_bps = mix_bps + rate_bps
            computed_rows.append(
                (
                    seg_name,
                    b_exp,
                    c_exp,
                    w_0 * 100.0,
                    w_1 * 100.0,
                    r0_eff * 100.0,
                    r1_eff * 100.0,
                    mix_bps,
                    rate_bps,
                    tot_bps,
                    b_accts,
                    c_accts,
                    r_0 * 100.0,
                    r_1 * 100.0,
                )
            )
        computed_rows.sort(key=lambda r: abs(float(r[9])), reverse=True)
        seg_expr = f"COALESCE(CAST({dim_name} AS VARCHAR), 'MISSING/NULL')"
        sql = _build_kitagawa_sql(
            config=config,
            segment_expr=seg_expr,
            base_month=base_month,
            curr_month=curr_month,
        )
        bridges.append(
            _build_bridge_from_kitagawa_rows(
                config=config,
                dimension_label=dim_name,
                sql=sql,
                rows=computed_rows,
                base_month=base_month,
                curr_month=curr_month,
                dialect=dialect,
                receipt_id=f"kitagawa_1d_{dim_name}",
                title=f"Kitagawa 1D Decomposition: {dim_name}",
            )
        )

    return bridges


def run_all_kitagawa(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
    shared_win_table: str | None = None,
) -> KitagawaSummary:
    resolved_dialect = resolve_dialect(config, dialect)
    exec_table: str | None = shared_win_table
    created_temp = False
    if config.source.mode == "loan_tape" and shared_win_table is None:
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE _pulse_kit_win AS
            SELECT * FROM v_portfolio
            WHERE snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
            """
        )
        exec_table = "_pulse_kit_win"
        created_temp = True

    try:
        if config.source.mode == "loan_tape" and len(config.dimensions) > 1 and exec_table is not None:
            bridges = _run_all_1d_grouping_sets(
                con, config, base_month, curr_month, resolved_dialect, exec_table
            )
        else:
            bridges = [
                run_kitagawa_1d(con, config, dim.name, base_month, curr_month, resolved_dialect, exec_table)
                for dim in config.dimensions
            ]
        bridges.sort(key=lambda b: b.explanatory_power_score, reverse=True)

        min_share = config.thresholds.min_pos_share_pct
        top_mix: KitagawaDriver | None = None
        top_rate: KitagawaDriver | None = None

        for bridge in bridges:
            for seg in bridge.segments:
                if max(seg.base_share_pct, seg.curr_share_pct) < min_share:
                    continue
                if top_mix is None or abs(seg.mix_effect_bps) > abs(top_mix.effect_bps):
                    top_mix = KitagawaDriver(
                        dimension=bridge.dimension,
                        segment=seg.segment,
                        effect_type="mix",
                        effect_bps=seg.mix_effect_bps,
                        base_share_pct=seg.base_share_pct,
                        curr_share_pct=seg.curr_share_pct,
                        base_rate_pct=seg.base_rate_pct,
                        curr_rate_pct=seg.curr_rate_pct,
                    )
                if top_rate is None or abs(seg.rate_effect_bps) > abs(top_rate.effect_bps):
                    top_rate = KitagawaDriver(
                        dimension=bridge.dimension,
                        segment=seg.segment,
                        effect_type="rate",
                        effect_bps=seg.rate_effect_bps,
                        base_share_pct=seg.base_share_pct,
                        curr_share_pct=seg.curr_share_pct,
                        base_rate_pct=seg.base_rate_pct,
                        curr_rate_pct=seg.curr_rate_pct,
                    )

        bridge_2d: KitagawaBridge | None = None
        top_2d_pocket: KitagawaSegment | None = None
        if config.source.mode == "loan_tape" and len(bridges) >= 2:
            bridge_2d = run_kitagawa_2d(
                con,
                config,
                bridges[0].dimension,
                bridges[1].dimension,
                base_month,
                curr_month,
                resolved_dialect,
                exec_table,
            )
            eligible_2d = [
                seg
                for seg in bridge_2d.segments
                if max(seg.base_share_pct, seg.curr_share_pct) >= min_share
            ]
            if eligible_2d:
                top_2d_pocket = max(eligible_2d, key=lambda s: abs(s.total_effect_bps))
            elif bridge_2d.segments:
                top_2d_pocket = bridge_2d.segments[0]
    finally:
        if created_temp:
            con.execute("DROP TABLE IF EXISTS _pulse_kit_win")

    residuals = [b.reconciliation_residual_bps for b in bridges]
    if bridge_2d is not None:
        residuals.append(bridge_2d.reconciliation_residual_bps)

    lead = bridges[0] if bridges else None
    return KitagawaSummary(
        base_month=base_month,
        curr_month=curr_month,
        base_exposure=lead.base_exposure if lead else 0.0,
        curr_exposure=lead.curr_exposure if lead else 0.0,
        base_rate_pct=lead.base_rate_pct if lead else 0.0,
        curr_rate_pct=lead.curr_rate_pct if lead else 0.0,
        headline_delta_bps=lead.headline_delta_bps if lead else 0.0,
        max_reconciliation_residual_bps=max(residuals) if residuals else 0.0,
        bridges_1d=bridges,
        top_mix_driver=top_mix,
        top_rate_driver=top_rate,
        bridge_2d=bridge_2d,
        top_2d_pocket=top_2d_pocket,
    )
