from __future__ import annotations

from functools import lru_cache
from typing import Literal

import sqlglot
from pydantic import BaseModel
from sqlglot import exp

from engine.schema import PulseConfig, get_canonical_to_raw_map

SUPPORTED_DIALECTS = ("duckdb", "postgres", "tsql", "snowflake", "bigquery")


@lru_cache(maxsize=256)
def _parse_duckdb_expr_cached(expr_sql: str) -> exp.Expression:
    return sqlglot.parse_one(expr_sql, read="duckdb")


class ReconciliationMeta(BaseModel):
    row_count: int
    base_exposure: float
    curr_exposure: float
    base_rate_pct: float
    curr_rate_pct: float
    headline_delta_bps: float


class SqlReceipt(BaseModel):
    receipt_id: str
    title: str
    duckdb_sql: str
    transpiled_sql: str
    target_dialect: str
    reconciliation: ReconciliationMeta | None = None


def resolve_dialect(config: PulseConfig, target_dialect: str | None = None) -> Literal["duckdb", "postgres", "tsql", "snowflake", "bigquery"]:
    dialect = (target_dialect or config.target_sql_dialect or "tsql").strip().lower()
    if dialect not in SUPPORTED_DIALECTS:
        raise ValueError(f"Unsupported SQL dialect '{dialect}'. Supported: {', '.join(SUPPORTED_DIALECTS)}")
    return dialect  # type: ignore[return-value]


def _build_computed_expr_map(config: PulseConfig) -> dict[str, str]:
    if config.source.mode != "loan_tape":
        return {}
    cols = config.columns
    assert cols.origination_month is not None
    assert cols.snapshot_month is not None
    assert cols.dpd is not None

    orig_col = cols.origination_month
    snap_col = cols.snapshot_month
    dpd_col = cols.dpd

    expr_map: dict[str, str] = {
        "mob": f"DATE_DIFF('month', CAST({orig_col} AS DATE), CAST({snap_col} AS DATE))",
        "dpd_bucket": (
            f"CASE "
            f"WHEN CAST({dpd_col} AS INTEGER) = 0 THEN 'Current' "
            f"WHEN CAST({dpd_col} AS INTEGER) <= 30 THEN '1-30' "
            f"WHEN CAST({dpd_col} AS INTEGER) <= 60 THEN '31-60' "
            f"WHEN CAST({dpd_col} AS INTEGER) <= 90 THEN '61-90' "
            f"ELSE '90+' END"
        ),
        "kpi_numerator": config.metrics.primary_kpi.numerator_expr,
        "kpi_denominator": config.metrics.primary_kpi.denominator_expr,
    }
    for dim in config.dimensions:
        if dim.expr is not None:
            expr_map[dim.name] = dim.expr.strip()
    return expr_map


def _qualify_columns(node: exp.Expression, table_ref: exp.Identifier) -> exp.Expression:
    def _qual(child: exp.Expression) -> exp.Expression:
        if isinstance(child, exp.Column) and not child.table:
            cloned = child.copy()
            cloned.set("table", table_ref.copy())
            return cloned
        return child

    return node.transform(_qual)


def _rewrite_select_scope(
    select: exp.Select,
    col_map: dict[str, str],
    expr_map: dict[str, str],
    client_table_name: str,
) -> None:
    target_aliases: set[str] = set()
    has_other_sources = False

    sources: list[exp.Expression] = []
    from_clause = select.args.get("from_")
    if isinstance(from_clause, exp.From) and from_clause.this is not None:
        sources.append(from_clause.this)
    for join_clause in select.args.get("joins") or []:
        if isinstance(join_clause, exp.Join) and join_clause.this is not None:
            sources.append(join_clause.this)

    for src in sources:
        if isinstance(src, exp.Table) and src.name.lower() in {"v_portfolio", "v_pre_agg"}:
            alias = src.alias
            target_aliases.add(alias.lower() if alias else src.name.lower())
        else:
            has_other_sources = True

    if not target_aliases:
        return

    unqualified_target = not has_other_sources
    is_nested_scope = isinstance(select.parent, (exp.CTE, exp.Subquery))

    def _rewrite_expr(node: exp.Expression, keep_alias: bool) -> exp.Expression:
        if isinstance(node, exp.Select):
            return node
        if isinstance(node, exp.Subquery):
            return node
        if isinstance(node, exp.Column):
            tbl = node.table
            tbl_lower = tbl.lower() if tbl else ""
            belongs_to_target = (tbl_lower in target_aliases) or (not tbl and unqualified_target)
            if not belongs_to_target:
                return node

            col_name = node.name
            new_table: exp.Identifier | None = None
            if tbl:
                if tbl_lower in {"v_portfolio", "v_pre_agg"}:
                    new_table = exp.to_identifier(client_table_name)
                else:
                    new_table = exp.to_identifier(tbl)

            if col_name in col_map:
                replacement: exp.Expression = exp.Column(
                    this=exp.to_identifier(col_map[col_name]),
                    table=new_table,
                )
            elif col_name in expr_map:
                parsed_expr = _parse_duckdb_expr_cached(expr_map[col_name]).copy()
                if new_table is not None:
                    parsed_expr = _qualify_columns(parsed_expr, new_table)
                replacement = parsed_expr
            else:
                return node

            if keep_alias and isinstance(node.parent, exp.Select):
                return exp.Alias(this=replacement, alias=exp.to_identifier(col_name))
            return replacement
        return node

    new_projections: list[exp.Expression] = []
    for proj in select.expressions:
        if isinstance(proj, exp.Column):
            new_projections.append(_rewrite_expr(proj, keep_alias=is_nested_scope))
        else:
            new_projections.append(proj.transform(lambda n: _rewrite_expr(n, keep_alias=False)))
    select.set("expressions", new_projections)

    for arg_key in ("where", "group", "having", "qualify", "order"):
        clause = select.args.get(arg_key)
        if isinstance(clause, exp.Expression):
            select.set(arg_key, clause.transform(lambda n: _rewrite_expr(n, keep_alias=False)))

    for join_clause in select.args.get("joins") or []:
        if isinstance(join_clause, exp.Join):
            on_clause = join_clause.args.get("on")
            if isinstance(on_clause, exp.Expression):
                join_clause.set("on", on_clause.transform(lambda n: _rewrite_expr(n, keep_alias=False)))


@lru_cache(maxsize=256)
def _transpile_cached(
    duckdb_sql: str,
    dialect: str,
    client_table: str,
    col_items: tuple[tuple[str, str], ...],
    expr_items: tuple[tuple[str, str], ...],
) -> str:
    tree = sqlglot.parse_one(duckdb_sql, read="duckdb")
    col_map = dict(col_items)
    expr_map = dict(expr_items)
    client_table_expr = exp.to_table(client_table, dialect=dialect)

    for select in tree.find_all(exp.Select):
        _rewrite_select_scope(select, col_map, expr_map, client_table_expr.name)

    def _replace_table(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Table) and node.name.lower() in {"v_portfolio", "v_pre_agg"}:
            replacement = client_table_expr.copy()
            if node.args.get("alias") is not None:
                replacement.set("alias", node.args["alias"].copy())
            return replacement
        return node

    transformed = tree.transform(_replace_table)
    return transformed.sql(dialect=dialect, pretty=True)


def transpile_to_client_sql(
    duckdb_sql: str,
    config: PulseConfig,
    target_dialect: str | None = None,
) -> str:
    dialect = resolve_dialect(config, target_dialect)
    col_map = get_canonical_to_raw_map(config)
    expr_map = _build_computed_expr_map(config)
    return _transpile_cached(
        duckdb_sql,
        dialect,
        config.source.client_table,
        tuple(sorted(col_map.items())),
        tuple(sorted(expr_map.items())),
    )


def generate_zero_pii_extract_sql(
    config: PulseConfig,
    base_month: str,
    curr_month: str,
    dialect: str | None = None,
) -> str:
    resolved_dialect = resolve_dialect(config, dialect)
    if config.source.mode == "pre_aggregated":
        cols = config.columns
        assert cols.snapshot_month is not None
        assert cols.dimension_name is not None
        assert cols.segment_value is not None
        assert cols.exposure is not None
        assert cols.kpi_numerator is not None
        assert cols.kpi_denominator is not None
        assert cols.account_count is not None
        raw_sql = (
            f"SELECT "
            f"CAST({cols.snapshot_month} AS DATE) AS snapshot_month, "
            f"CAST({cols.dimension_name} AS VARCHAR) AS dimension_name, "
            f"COALESCE(CAST({cols.segment_value} AS VARCHAR), 'MISSING/NULL') AS segment_value, "
            f"SUM(CAST({cols.exposure} AS DOUBLE)) AS exposure, "
            f"SUM(CAST({cols.kpi_numerator} AS DOUBLE)) AS kpi_numerator, "
            f"SUM(CAST({cols.kpi_denominator} AS DOUBLE)) AS kpi_denominator, "
            f"SUM(CAST({cols.account_count} AS BIGINT)) AS account_count "
            f"FROM {config.source.client_table} "
            f"WHERE CAST({cols.snapshot_month} AS DATE) IN (DATE '{base_month}', DATE '{curr_month}') "
            f"GROUP BY CAST({cols.snapshot_month} AS DATE), CAST({cols.dimension_name} AS VARCHAR), "
            f"COALESCE(CAST({cols.segment_value} AS VARCHAR), 'MISSING/NULL')"
        )
        return sqlglot.parse_one(raw_sql, read="duckdb").sql(dialect=resolved_dialect, pretty=True)

    cols = config.columns
    assert cols.snapshot_month is not None
    assert cols.exposure is not None
    snap_col = cols.snapshot_month
    exp_col = cols.exposure
    num_expr = config.metrics.primary_kpi.numerator_expr
    den_expr = config.metrics.primary_kpi.denominator_expr

    branches: list[str] = []
    for dim in config.dimensions:
        dim_expr = dim.expr.strip() if dim.expr is not None else str(dim.column)
        branch = (
            f"SELECT "
            f"CAST({snap_col} AS DATE) AS snapshot_month, "
            f"'{dim.name}' AS dimension_name, "
            f"COALESCE(CAST(({dim_expr}) AS VARCHAR), 'MISSING/NULL') AS segment_value, "
            f"SUM(CAST({exp_col} AS DOUBLE)) AS exposure, "
            f"SUM(CAST(({num_expr}) AS DOUBLE)) AS kpi_numerator, "
            f"SUM(CAST(({den_expr}) AS DOUBLE)) AS kpi_denominator, "
            f"COUNT(*) AS account_count "
            f"FROM {config.source.client_table} "
            f"WHERE CAST({snap_col} AS DATE) IN (DATE '{base_month}', DATE '{curr_month}') "
            f"GROUP BY CAST({snap_col} AS DATE), COALESCE(CAST(({dim_expr}) AS VARCHAR), 'MISSING/NULL')"
        )
        branches.append(branch)

    union_sql = "\nUNION ALL\n".join(branches)
    parsed = sqlglot.parse_one(union_sql, read="duckdb")
    return parsed.sql(dialect=resolved_dialect, pretty=True)
