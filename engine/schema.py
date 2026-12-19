from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import duckdb
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _quote_ident(identifier: str) -> str:
    escaped = identifier.replace('"', '""')
    return f'"{escaped}"'


def _quote_literal(value: str) -> str:
    escaped = value.replace("'", "''")
    return f"'{escaped}'"


class SourceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["loan_tape", "pre_aggregated"]
    path: str
    client_table: str = "portfolio_snapshots"

    @field_validator("path", "client_table")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Source string fields must not be empty")
        return stripped


class ColumnsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    loan_id: str | None = None
    snapshot_month: str | None = None
    origination_month: str | None = None
    exposure: str | None = None
    dpd: str | None = None
    emi_bounced: str | None = None
    dimension_name: str | None = None
    segment_value: str | None = None
    kpi_numerator: str | None = None
    kpi_denominator: str | None = None
    account_count: str | None = None


class MetricConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    numerator_expr: str
    denominator_expr: str

    @field_validator("name", "numerator_expr", "denominator_expr")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Metric definition fields must not be empty")
        return stripped


class MetricsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_kpi: MetricConfig


class DimensionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    column: str | None = None
    expr: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _coerce_string_or_dict(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"name": data, "column": data}
        return data

    @model_validator(mode="after")
    def _validate_mapping(self) -> DimensionConfig:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Dimension name must not be empty")
        if self.column is not None and self.expr is not None:
            raise ValueError(f"Dimension '{self.name}' cannot specify both 'column' and 'expr'")
        if self.column is None and self.expr is None:
            self.column = self.name
        if self.column is not None and not self.column.strip():
            raise ValueError(f"Dimension '{self.name}' has an empty column name")
        if self.expr is not None and not self.expr.strip():
            raise ValueError(f"Dimension '{self.name}' has an empty expression")
        return self


class ThresholdsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_pos_share_pct: float = Field(default=1.0, ge=0.0)
    materiality_bps: float = Field(default=5.0, ge=0.0)
    exposure_jump_pct: float = Field(default=15.0, ge=0.0)
    null_spike_pp: float = Field(default=3.0, ge=0.0)


class PulseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_name: str
    target_sql_dialect: str = "tsql"
    source: SourceConfig
    columns: ColumnsConfig
    metrics: MetricsConfig
    dimensions: list[DimensionConfig]
    thresholds: ThresholdsConfig = Field(default_factory=ThresholdsConfig)

    @field_validator("project_name", "target_sql_dialect")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Configuration string fields must not be empty")
        return stripped

    @model_validator(mode="after")
    def _validate_mode_columns_and_dimensions(self) -> PulseConfig:
        if self.source.mode == "loan_tape":
            required = (
                "loan_id",
                "snapshot_month",
                "origination_month",
                "exposure",
                "dpd",
                "emi_bounced",
            )
        else:
            required = (
                "snapshot_month",
                "dimension_name",
                "segment_value",
                "exposure",
                "kpi_numerator",
                "kpi_denominator",
                "account_count",
            )

        missing = [
            field
            for field in required
            if not getattr(self.columns, field) or not str(getattr(self.columns, field)).strip()
        ]
        if missing:
            raise ValueError(
                f"Missing required column mappings for {self.source.mode} mode: {', '.join(missing)}"
            )

        seen_dims: set[str] = set()
        for dim in self.dimensions:
            if dim.name in seen_dims:
                raise ValueError(f"Duplicate dimension name in config: '{dim.name}'")
            seen_dims.add(dim.name)

        return self


def load_config(config_path: str | Path) -> PulseConfig:
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    raw_data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        raise ValueError(f"Configuration file must parse to a YAML mapping: {path}")
    return PulseConfig.model_validate(raw_data)


def _resolve_source_path(source_path: str, config_file: Path) -> Path:
    raw = Path(source_path)
    if raw.is_absolute():
        return raw
    cwd_candidate = Path.cwd() / raw
    if cwd_candidate.exists():
        return cwd_candidate
    config_rel = config_file.resolve().parent / raw
    if config_rel.exists():
        return config_rel
    project_rel = config_file.resolve().parent.parent / raw
    if project_rel.exists():
        return project_rel
    return cwd_candidate


def _source_relation_sql(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    quoted = _quote_literal(str(file_path))
    if suffix == ".parquet":
        return f"read_parquet({quoted})"
    if suffix == ".csv":
        return f"read_csv_auto({quoted}, HEADER=TRUE)"
    raise ValueError(f"Unsupported data file extension '{suffix}' for {file_path}; expected .parquet or .csv")


def load_portfolio_connection(config_path: str | Path) -> tuple[duckdb.DuckDBPyConnection, PulseConfig]:
    cfg_path = Path(config_path)
    config = load_config(cfg_path)
    data_path = _resolve_source_path(config.source.path, cfg_path)
    if not data_path.exists():
        raise FileNotFoundError(f"Portfolio source file not found: {data_path}")

    relation_sql = _source_relation_sql(data_path)
    con = duckdb.connect(database=":memory:")
    con.execute("SET preserve_insertion_order = false")

    if config.source.mode == "loan_tape":
        cols = config.columns
        assert cols.loan_id is not None
        assert cols.snapshot_month is not None
        assert cols.origination_month is not None
        assert cols.exposure is not None
        assert cols.dpd is not None
        assert cols.emi_bounced is not None

        q_loan = _quote_ident(cols.loan_id)
        q_snap = _quote_ident(cols.snapshot_month)
        q_orig = _quote_ident(cols.origination_month)
        q_exp = _quote_ident(cols.exposure)
        q_dpd = _quote_ident(cols.dpd)
        q_bounce = _quote_ident(cols.emi_bounced)

        dim_projections: list[str] = []
        for dim in config.dimensions:
            if dim.expr is not None:
                dim_projections.append(f"({dim.expr.strip()}) AS {_quote_ident(dim.name)}")
            else:
                assert dim.column is not None
                dim_projections.append(f"{_quote_ident(dim.column)} AS {_quote_ident(dim.name)}")

        dim_sql = ",\n        ".join(dim_projections)
        dim_clause = f",\n        {dim_sql}" if dim_sql else ""

        view_sql = f"""
        CREATE OR REPLACE TEMP TABLE v_portfolio AS
        SELECT
            CAST({q_loan} AS VARCHAR) AS loan_id,
            CAST({q_snap} AS DATE) AS snapshot_month,
            CAST({q_orig} AS DATE) AS origination_month,
            CAST({q_exp} AS DOUBLE) AS exposure,
            CAST({q_dpd} AS INTEGER) AS dpd,
            CAST({q_bounce} AS INTEGER) AS emi_bounced,
            date_diff('month', CAST({q_orig} AS DATE), CAST({q_snap} AS DATE)) AS mob,
            CASE
                WHEN CAST({q_dpd} AS INTEGER) = 0 THEN 'Current'
                WHEN CAST({q_dpd} AS INTEGER) <= 30 THEN '1-30'
                WHEN CAST({q_dpd} AS INTEGER) <= 60 THEN '31-60'
                WHEN CAST({q_dpd} AS INTEGER) <= 90 THEN '61-90'
                ELSE '90+'
            END AS dpd_bucket,
            CAST(({config.metrics.primary_kpi.numerator_expr}) AS DOUBLE) AS kpi_numerator,
            CAST(({config.metrics.primary_kpi.denominator_expr}) AS DOUBLE) AS kpi_denominator{dim_clause}
        FROM {relation_sql}
        """
        con.execute(view_sql)
    else:
        cols = config.columns
        assert cols.snapshot_month is not None
        assert cols.dimension_name is not None
        assert cols.segment_value is not None
        assert cols.exposure is not None
        assert cols.kpi_numerator is not None
        assert cols.kpi_denominator is not None
        assert cols.account_count is not None

        view_sql = f"""
        CREATE OR REPLACE TEMP TABLE v_pre_agg AS
        SELECT
            CAST({_quote_ident(cols.snapshot_month)} AS DATE) AS snapshot_month,
            CAST({_quote_ident(cols.dimension_name)} AS VARCHAR) AS dimension_name,
            CAST({_quote_ident(cols.segment_value)} AS VARCHAR) AS segment_value,
            CAST({_quote_ident(cols.exposure)} AS DOUBLE) AS exposure,
            CAST({_quote_ident(cols.kpi_numerator)} AS DOUBLE) AS kpi_numerator,
            CAST({_quote_ident(cols.kpi_denominator)} AS DOUBLE) AS kpi_denominator,
            CAST({_quote_ident(cols.account_count)} AS BIGINT) AS account_count
        FROM {relation_sql}
        """
        con.execute(view_sql)

    return con, config


def get_canonical_to_raw_map(config: PulseConfig) -> dict[str, str]:
    mapping: dict[str, str] = {}
    cols = config.columns
    if config.source.mode == "loan_tape":
        core_fields = (
            "loan_id",
            "snapshot_month",
            "origination_month",
            "exposure",
            "dpd",
            "emi_bounced",
        )
    else:
        core_fields = (
            "snapshot_month",
            "dimension_name",
            "segment_value",
            "exposure",
            "kpi_numerator",
            "kpi_denominator",
            "account_count",
        )

    for field in core_fields:
        raw_name = getattr(cols, field)
        if raw_name:
            mapping[field] = raw_name

    for dim in config.dimensions:
        if dim.column is not None:
            mapping[dim.name] = dim.column

    return mapping
