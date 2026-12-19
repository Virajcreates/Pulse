from __future__ import annotations

from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

from engine.orchestrator import run_full_diagnosis
from engine.schema import load_config
from engine.sql_receipts import SUPPORTED_DIALECTS, transpile_to_client_sql


def _assert_no_unresolved_canonicals(transpiled_sql: str, dialect: str) -> None:
    tree = sqlglot.parse_one(transpiled_sql, read=dialect)
    cte_aliases = {
        alias.alias.lower()
        for alias in tree.find_all(exp.Alias)
    }
    for col in tree.find_all(exp.Column):
        name_lower = col.name.lower()
        if name_lower in {"kpi_numerator", "kpi_denominator", "emi_bounced"}:
            assert name_lower in cte_aliases


def test_all_sql_receipts_transpile_cleanly_across_all_dialects() -> None:
    cfg = load_config("configs/nbfc_demo.yaml")
    res = run_full_diagnosis("configs/nbfc_demo.yaml", "2026-08-01", "2026-09-01")

    receipts = [chk.sql_receipt for chk in res.sanity.checks]
    receipts.extend(b.sql_receipt for b in res.kitagawa.bridges_1d)
    if res.kitagawa.bridge_2d is not None:
        receipts.append(res.kitagawa.bridge_2d.sql_receipt)
    if res.vintage is not None:
        receipts.append(res.vintage.sql_receipt)
    if res.rollrate is not None:
        receipts.append(res.rollrate.sql_receipt)

    assert len(receipts) >= 10

    parquet_path = Path("data/nbfc_loan_snapshots.parquet").resolve()
    raw_con = duckdb.connect(":memory:")
    try:
        raw_con.execute("CREATE SCHEMA dbo")
        raw_con.execute(
            f"CREATE VIEW dbo.nbfc_loan_snapshots AS SELECT * FROM read_parquet('{parquet_path.as_posix()}')"
        )

        for receipt in receipts:
            assert "v_portfolio" not in receipt.transpiled_sql
            assert "dbo.nbfc_loan_snapshots" in receipt.transpiled_sql
            _assert_no_unresolved_canonicals(receipt.transpiled_sql, receipt.target_dialect)

            for dialect in SUPPORTED_DIALECTS:
                transpiled = transpile_to_client_sql(receipt.duckdb_sql, cfg, dialect)
                assert "v_portfolio" not in transpiled
                assert "dbo.nbfc_loan_snapshots" in transpiled
                _assert_no_unresolved_canonicals(transpiled, dialect)
                parsed = sqlglot.parse_one(transpiled, read=dialect)
                assert parsed is not None
                if dialect == "duckdb":
                    rows = raw_con.execute(transpiled).fetchall()
                    assert isinstance(rows, list)
    finally:
        raw_con.close()

    vintage_receipt = res.vintage.sql_receipt if res.vintage is not None else None
    assert vintage_receipt is not None
    assert "first_emi_bounce" in vintage_receipt.transpiled_sql
    assert "dpd_days" in vintage_receipt.transpiled_sql
    assert "pos_amt" in vintage_receipt.transpiled_sql
    assert "DATEDIFF" in vintage_receipt.transpiled_sql

    jump_receipt = next(
        c.sql_receipt for c in res.sanity.checks if c.check_id == "impossible_dpd_jump"
    )
    assert "acct_no" in jump_receipt.transpiled_sql
    assert "pos_amt" in jump_receipt.transpiled_sql
    assert "dpd_days" in jump_receipt.transpiled_sql
    assert "dbo.nbfc_loan_snapshots" in jump_receipt.transpiled_sql
