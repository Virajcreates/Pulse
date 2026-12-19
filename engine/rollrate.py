from __future__ import annotations

import datetime as dt

import duckdb
from pydantic import BaseModel

from engine.schema import PulseConfig
from engine.sql_receipts import SqlReceipt, resolve_dialect, transpile_to_client_sql

BUCKET_ORDER = ("Current", "1-30", "31-60", "61-90", "90+")
BUCKET_RANK = {name: idx for idx, name in enumerate(BUCKET_ORDER)}


class RollRateCell(BaseModel):
    from_bucket: str
    to_bucket: str
    base_pos_pct: float
    curr_pos_pct: float
    delta_pos_pp: float
    base_acct_pct: float
    curr_acct_pct: float
    delta_acct_pp: float
    base_opening_pos: float
    curr_opening_pos: float
    base_opening_accounts: int
    curr_opening_accounts: int


class BottleneckSegment(BaseModel):
    dimension: str
    segment: str
    transition: str
    base_pos_pct: float
    curr_pos_pct: float
    delta_pos_pp: float
    base_acct_pct: float
    curr_acct_pct: float
    delta_acct_pp: float
    base_opening_accounts: int
    curr_opening_accounts: int
    curr_rolled_pos: float


class RollRateReport(BaseModel):
    base_month: str
    curr_month: str
    cells: list[RollRateCell]
    headline_transitions: dict[str, RollRateCell]
    worst_transition: str
    bottlenecks: list[BottleneckSegment]
    sql_receipt: SqlReceipt


def _shift_month(iso_date: str, months_delta: int) -> str:
    parsed = dt.date.fromisoformat(iso_date)
    total_months = parsed.year * 12 + (parsed.month - 1) + months_delta
    year = total_months // 12
    month = (total_months % 12) + 1
    return dt.date(year, month, 1).isoformat()


def run_rollrate_analysis(
    con: duckdb.DuckDBPyConnection,
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
) -> RollRateReport:
    if config.source.mode == "pre_aggregated":
        raise ValueError("Roll-rate transition analysis requires loan_tape mode")

    resolved_dialect = resolve_dialect(config, dialect)
    prev_base = _shift_month(base_month, -1)
    prev_curr = _shift_month(curr_month, -1)
    needed_months = sorted({prev_base, base_month, prev_curr, curr_month})
    months_in_sql = ", ".join(f"DATE '{m}'" for m in needed_months)

    matrix_sql = f"""
    WITH lagged AS (
        SELECT
            snapshot_month,
            dpd_bucket AS to_bucket,
            LAG(dpd_bucket) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS from_bucket,
            LAG(exposure) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_exposure,
            LAG(snapshot_month) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_month
        FROM v_portfolio
        WHERE snapshot_month IN ({months_in_sql})
    ),
    valid_trans AS (
        SELECT
            snapshot_month,
            from_bucket,
            to_bucket,
            prev_exposure
        FROM lagged
        WHERE prev_month IS NOT NULL
          AND date_diff('month', prev_month, snapshot_month) = 1
          AND snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
    ),
    opening_totals AS (
        SELECT
            from_bucket,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN prev_exposure ELSE 0.0 END) AS base_open_pos,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN prev_exposure ELSE 0.0 END) AS curr_open_pos,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_open_acct,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_open_acct
        FROM valid_trans
        GROUP BY from_bucket
    ),
    pair_agg AS (
        SELECT
            from_bucket,
            to_bucket,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN prev_exposure ELSE 0.0 END) AS base_pair_pos,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN prev_exposure ELSE 0.0 END) AS curr_pair_pos,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_pair_acct,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_pair_acct
        FROM valid_trans
        GROUP BY from_bucket, to_bucket
    )
    SELECT
        o.from_bucket,
        p.to_bucket,
        100.0 * COALESCE(p.base_pair_pos, 0.0) / NULLIF(o.base_open_pos, 0.0) AS base_pos_pct,
        100.0 * COALESCE(p.curr_pair_pos, 0.0) / NULLIF(o.curr_open_pos, 0.0) AS curr_pos_pct,
        100.0 * COALESCE(p.base_pair_acct, 0) / NULLIF(o.base_open_acct, 0) AS base_acct_pct,
        100.0 * COALESCE(p.curr_pair_acct, 0) / NULLIF(o.curr_open_acct, 0) AS curr_acct_pct,
        o.base_open_pos,
        o.curr_open_pos,
        o.base_open_acct,
        o.curr_open_acct
    FROM pair_agg p
    JOIN opening_totals o ON p.from_bucket = o.from_bucket
    """.strip()

    dim_selects = ", ".join(
        f"COALESCE(CAST({d.name} AS VARCHAR), 'MISSING/NULL') AS {d.name}"
        for d in config.dimensions
    )
    dim_select_clause = f", {dim_selects}" if dim_selects else ""

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _pulse_roll_trans AS
        WITH lagged AS (
            SELECT
                snapshot_month,
                dpd_bucket AS to_bucket,
                LAG(dpd_bucket) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS from_bucket,
                LAG(exposure) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_exposure,
                LAG(snapshot_month) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_month{dim_select_clause}
            FROM v_portfolio
            WHERE snapshot_month IN ({months_in_sql})
        )
        SELECT *
        FROM lagged
        WHERE prev_month IS NOT NULL
          AND date_diff('month', prev_month, snapshot_month) = 1
          AND snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
        """
    )

    fast_matrix_sql = f"""
    WITH opening_totals AS (
        SELECT
            from_bucket,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN prev_exposure ELSE 0.0 END) AS base_open_pos,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN prev_exposure ELSE 0.0 END) AS curr_open_pos,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_open_acct,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_open_acct
        FROM _pulse_roll_trans
        GROUP BY from_bucket
    ),
    pair_agg AS (
        SELECT
            from_bucket,
            to_bucket,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN prev_exposure ELSE 0.0 END) AS base_pair_pos,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN prev_exposure ELSE 0.0 END) AS curr_pair_pos,
            SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_pair_acct,
            SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_pair_acct
        FROM _pulse_roll_trans
        GROUP BY from_bucket, to_bucket
    )
    SELECT
        o.from_bucket,
        p.to_bucket,
        100.0 * COALESCE(p.base_pair_pos, 0.0) / NULLIF(o.base_open_pos, 0.0) AS base_pos_pct,
        100.0 * COALESCE(p.curr_pair_pos, 0.0) / NULLIF(o.curr_open_pos, 0.0) AS curr_pos_pct,
        100.0 * COALESCE(p.base_pair_acct, 0) / NULLIF(o.base_open_acct, 0) AS base_acct_pct,
        100.0 * COALESCE(p.curr_pair_acct, 0) / NULLIF(o.curr_open_acct, 0) AS curr_acct_pct,
        o.base_open_pos,
        o.curr_open_pos,
        o.base_open_acct,
        o.curr_open_acct
    FROM pair_agg p
    JOIN opening_totals o ON p.from_bucket = o.from_bucket
    """.strip()

    raw_rows = con.execute(fast_matrix_sql).fetchall()
    cell_lookup: dict[tuple[str, str], RollRateCell] = {}
    opening_stats: dict[str, tuple[float, float, int, int]] = {}

    for row in raw_rows:
        fb = str(row[0])
        tb = str(row[1])
        base_pos = float(row[2] or 0.0)
        curr_pos = float(row[3] or 0.0)
        base_acct = float(row[4] or 0.0)
        curr_acct = float(row[5] or 0.0)
        b_open_pos = float(row[6] or 0.0)
        c_open_pos = float(row[7] or 0.0)
        b_open_acct = int(row[8] or 0)
        c_open_acct = int(row[9] or 0)
        opening_stats[fb] = (b_open_pos, c_open_pos, b_open_acct, c_open_acct)
        cell_lookup[(fb, tb)] = RollRateCell(
            from_bucket=fb,
            to_bucket=tb,
            base_pos_pct=base_pos,
            curr_pos_pct=curr_pos,
            delta_pos_pp=curr_pos - base_pos,
            base_acct_pct=base_acct,
            curr_acct_pct=curr_acct,
            delta_acct_pp=curr_acct - base_acct,
            base_opening_pos=b_open_pos,
            curr_opening_pos=c_open_pos,
            base_opening_accounts=b_open_acct,
            curr_opening_accounts=c_open_acct,
        )

    cells: list[RollRateCell] = []
    for fb in BUCKET_ORDER:
        b_op, c_op, b_oa, c_oa = opening_stats.get(fb, (0.0, 0.0, 0, 0))
        for tb in BUCKET_ORDER:
            cell = cell_lookup.get((fb, tb))
            if cell is None:
                cell = RollRateCell(
                    from_bucket=fb,
                    to_bucket=tb,
                    base_pos_pct=0.0,
                    curr_pos_pct=0.0,
                    delta_pos_pp=0.0,
                    base_acct_pct=0.0,
                    curr_acct_pct=0.0,
                    delta_acct_pp=0.0,
                    base_opening_pos=b_op,
                    curr_opening_pos=c_op,
                    base_opening_accounts=b_oa,
                    curr_opening_accounts=c_oa,
                )
            cells.append(cell)

    headline_transitions = {
        "forward_roll_1_30_to_31_60": next(
            c for c in cells if c.from_bucket == "1-30" and c.to_bucket == "31-60"
        ),
        "forward_roll_31_60_to_61_90": next(
            c for c in cells if c.from_bucket == "31-60" and c.to_bucket == "61-90"
        ),
        "cure_1_30_to_current": next(
            c for c in cells if c.from_bucket == "1-30" and c.to_bucket == "Current"
        ),
    }

    forward_candidates = [
        c
        for c in cells
        if BUCKET_RANK[c.to_bucket] > BUCKET_RANK[c.from_bucket]
        and c.from_bucket in ("1-30", "31-60", "61-90")
        and c.curr_opening_accounts >= 20
        and c.base_opening_accounts >= 20
    ]
    if not forward_candidates:
        forward_candidates = [
            c for c in cells if BUCKET_RANK[c.to_bucket] > BUCKET_RANK[c.from_bucket]
        ]

    worst_cell = max(forward_candidates, key=lambda c: c.delta_pos_pp)
    worst_from = worst_cell.from_bucket
    worst_to = worst_cell.to_bucket
    worst_transition = f"{worst_from} -> {worst_to}"

    dim_branches: list[str] = []
    for dim in config.dimensions:
        dim_branches.append(
            f"""
            SELECT
                '{dim.name}' AS dimension_name,
                {dim.name} AS segment_value,
                100.0 * SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND to_bucket = '{worst_to}' THEN prev_exposure ELSE 0.0 END)
                    / NULLIF(SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN prev_exposure ELSE 0.0 END), 0.0) AS base_pos_pct,
                100.0 * SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND to_bucket = '{worst_to}' THEN prev_exposure ELSE 0.0 END)
                    / NULLIF(SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN prev_exposure ELSE 0.0 END), 0.0) AS curr_pos_pct,
                100.0 * SUM(CASE WHEN snapshot_month = DATE '{base_month}' AND to_bucket = '{worst_to}' THEN 1 ELSE 0 END)
                    / NULLIF(SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END), 0) AS base_acct_pct,
                100.0 * SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND to_bucket = '{worst_to}' THEN 1 ELSE 0 END)
                    / NULLIF(SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END), 0) AS curr_acct_pct,
                SUM(CASE WHEN snapshot_month = DATE '{base_month}' THEN 1 ELSE 0 END) AS base_open_acct,
                SUM(CASE WHEN snapshot_month = DATE '{curr_month}' THEN 1 ELSE 0 END) AS curr_open_acct,
                SUM(CASE WHEN snapshot_month = DATE '{curr_month}' AND to_bucket = '{worst_to}' THEN prev_exposure ELSE 0.0 END) AS curr_rolled_pos
            FROM valid_from
            GROUP BY {dim.name}
            """
        )

    bottlenecks: list[BottleneckSegment] = []
    drill_sql = matrix_sql
    try:
        if dim_branches:
            union_sql = "\nUNION ALL\n".join(dim_branches)
            drill_sql = f"""
            WITH lagged AS (
                SELECT
                    snapshot_month,
                    dpd_bucket AS to_bucket,
                    LAG(dpd_bucket) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS from_bucket,
                    LAG(exposure) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_exposure,
                    LAG(snapshot_month) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS prev_month{dim_select_clause}
                FROM v_portfolio
                WHERE snapshot_month IN ({months_in_sql})
            ),
            valid_from AS (
                SELECT *
                FROM lagged
                WHERE prev_month IS NOT NULL
                  AND date_diff('month', prev_month, snapshot_month) = 1
                  AND snapshot_month IN (DATE '{base_month}', DATE '{curr_month}')
                  AND from_bucket = '{worst_from}'
            ),
            sliced AS (
                {union_sql}
            )
            SELECT
                dimension_name,
                segment_value,
                COALESCE(base_pos_pct, 0.0) AS base_pos_pct,
                COALESCE(curr_pos_pct, 0.0) AS curr_pos_pct,
                COALESCE(curr_pos_pct, 0.0) - COALESCE(base_pos_pct, 0.0) AS delta_pos_pp,
                COALESCE(base_acct_pct, 0.0) AS base_acct_pct,
                COALESCE(curr_acct_pct, 0.0) AS curr_acct_pct,
                COALESCE(curr_acct_pct, 0.0) - COALESCE(base_acct_pct, 0.0) AS delta_acct_pp,
                base_open_acct,
                curr_open_acct,
                curr_rolled_pos
            FROM sliced
            WHERE base_open_acct >= 20 AND curr_open_acct >= 20
            ORDER BY delta_pos_pp DESC, curr_rolled_pos DESC
            """.strip()

            fast_drill_sql = f"""
            WITH valid_from AS (
                SELECT * FROM _pulse_roll_trans
                WHERE from_bucket = '{worst_from}'
            ),
            sliced AS (
                {union_sql}
            )
            SELECT
                dimension_name,
                segment_value,
                COALESCE(base_pos_pct, 0.0) AS base_pos_pct,
                COALESCE(curr_pos_pct, 0.0) AS curr_pos_pct,
                COALESCE(curr_pos_pct, 0.0) - COALESCE(base_pos_pct, 0.0) AS delta_pos_pp,
                COALESCE(base_acct_pct, 0.0) AS base_acct_pct,
                COALESCE(curr_acct_pct, 0.0) AS curr_acct_pct,
                COALESCE(curr_acct_pct, 0.0) - COALESCE(base_acct_pct, 0.0) AS delta_acct_pp,
                base_open_acct,
                curr_open_acct,
                curr_rolled_pos
            FROM sliced
            WHERE base_open_acct >= 20 AND curr_open_acct >= 20
            ORDER BY delta_pos_pp DESC, curr_rolled_pos DESC
            """.strip()

            for row in con.execute(fast_drill_sql).fetchall():
                bottlenecks.append(
                    BottleneckSegment(
                        dimension=str(row[0]),
                        segment=str(row[1]),
                        transition=worst_transition,
                        base_pos_pct=float(row[2] or 0.0),
                        curr_pos_pct=float(row[3] or 0.0),
                        delta_pos_pp=float(row[4] or 0.0),
                        base_acct_pct=float(row[5] or 0.0),
                        curr_acct_pct=float(row[6] or 0.0),
                        delta_acct_pp=float(row[7] or 0.0),
                        base_opening_accounts=int(row[8] or 0),
                        curr_opening_accounts=int(row[9] or 0),
                        curr_rolled_pos=float(row[10] or 0.0),
                    )
                )
    finally:
        con.execute("DROP TABLE IF EXISTS _pulse_roll_trans")

    receipt = SqlReceipt(
        receipt_id="rollrate_bottleneck_drilldown",
        title=f"Roll-Rate Transition & Bottleneck Drill-Down ({worst_transition})",
        duckdb_sql=drill_sql,
        transpiled_sql=transpile_to_client_sql(drill_sql, config, resolved_dialect),
        target_dialect=resolved_dialect,
    )

    return RollRateReport(
        base_month=base_month,
        curr_month=curr_month,
        cells=cells,
        headline_transitions=headline_transitions,
        worst_transition=worst_transition,
        bottlenecks=bottlenecks,
        sql_receipt=receipt,
    )
