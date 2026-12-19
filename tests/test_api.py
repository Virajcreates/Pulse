from __future__ import annotations

import zipfile
from io import BytesIO

import sqlglot
from fastapi.testclient import TestClient

from api.main import create_app


def test_pulse_api_endpoints_and_spa() -> None:
    app = create_app("configs/nbfc_demo.yaml")
    with TestClient(app) as client:
        meta_res = client.get("/api/meta")
        assert meta_res.status_code == 200
        meta = meta_res.json()
        assert meta["project_name"] == "NBFC_Unsecured_PL_Review"
        assert len(meta["available_months"]) == 18
        dim_names = [d["name"] for d in meta["dimensions"]]
        assert dim_names == ["sourcing_partner", "cibil_band", "ticket_band", "state", "mob_band"]

        diag_res = client.get("/api/diagnose?base=2026-08-01&curr=2026-09-01&dialect=tsql")
        assert diag_res.status_code == 200
        diag = diag_res.json()
        assert abs(diag["kitagawa"]["headline_delta_bps"] - 55.05) < 0.02
        assert abs(diag["kitagawa"]["max_reconciliation_residual_bps"]) < 1e-9
        assert "narrative_markdown" in diag
        assert "NBFC_Unsecured_PL_Review" in diag["narrative_markdown"]

        bad_res = client.get("/api/diagnose?base=2024-01-01&curr=2024-02-01")
        assert bad_res.status_code == 400
        assert "2024-01-01" in bad_res.json()["detail"]

        drill_res = client.get(
            "/api/kitagawa/drill?base=2026-08-01&curr=2026-09-01&dim1=sourcing_partner&dim2=ticket_band&dialect=postgres"
        )
        assert drill_res.status_code == 200
        drill = drill_res.json()
        assert drill["dimension"] == "sourcing_partner x ticket_band"
        assert abs(drill["reconciliation_residual_bps"]) < 1e-9
        pg_sql = drill["sql_receipt"]["transpiled_sql"]
        assert "dbo.nbfc_loan_snapshots" in pg_sql
        assert "v_portfolio" not in pg_sql
        assert sqlglot.parse_one(pg_sql, read="postgres") is not None

        duckdb_sql = drill["sql_receipt"]["duckdb_sql"]
        transpile_res = client.post(
            "/api/sql/transpile",
            json={"duckdb_sql": duckdb_sql, "dialect": "snowflake"},
        )
        assert transpile_res.status_code == 200
        sf_payload = transpile_res.json()
        assert sf_payload["dialect"] == "snowflake"
        assert "dbo.nbfc_loan_snapshots" in sf_payload["transpiled_sql"]
        assert sqlglot.parse_one(sf_payload["transpiled_sql"], read="snowflake") is not None

        xlsx_res = client.get("/api/export/excel?base=2026-08-01&curr=2026-09-01&dialect=tsql")
        assert xlsx_res.status_code == 200
        assert "spreadsheetml" in xlsx_res.headers["content-type"]
        assert "Pulse_Bridge_2026-09-01.xlsx" in xlsx_res.headers["content-disposition"]
        assert len(xlsx_res.content) > 10_000
        with zipfile.ZipFile(BytesIO(xlsx_res.content), "r") as zf:
            assert "xl/workbook.xml" in zf.namelist()

        sql_res = client.get("/api/export/sql?base=2026-08-01&curr=2026-09-01&dialect=tsql")
        assert sql_res.status_code == 200
        assert "verification_queries_2026-09-01.sql" in sql_res.headers["content-disposition"]
        assert "dbo.nbfc_loan_snapshots" in sql_res.text

        memo_res = client.get("/api/export/memo?base=2026-08-01&curr=2026-09-01&dialect=tsql")
        assert memo_res.status_code == 200
        assert "text/html" in memo_res.headers["content-type"]
        assert "diagnostic_memo_2026-09-01.html" in memo_res.headers["content-disposition"]
        assert "<svg" in memo_res.text

        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "text/html" in root_res.headers["content-type"]
        assert "<div id=\"root\"></div>" in root_res.text
