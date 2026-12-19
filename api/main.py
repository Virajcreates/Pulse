from __future__ import annotations

import tempfile
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine.kitagawa import run_kitagawa_2d
from engine.narrative import render_cro_narrative
from engine.orchestrator import (
    DiagnosticResult,
    get_available_months,
    run_full_diagnosis_with_con,
    validate_snapshot_window,
)
from engine.schema import load_portfolio_connection
from engine.sql_receipts import resolve_dialect, transpile_to_client_sql
from exporters.excel_builder import build_excel_workbook
from exporters.memo_builder import build_html_memo
from exporters.sql_pack import build_sql_pack


class TranspileRequest(BaseModel):
    duckdb_sql: str
    dialect: str


def create_app(config_path: str | Path) -> FastAPI:
    con, config = load_portfolio_connection(config_path)
    available_months = get_available_months(con, config)
    db_lock = threading.Lock()
    result_cache: dict[tuple[str, str, str], DiagnosticResult] = {}
    payload_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
    dimension_names = {d.name for d in config.dimensions}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            with db_lock:
                con.close()

    app = FastAPI(
        title=f"Pulse API - {config.project_name}",
        version="0.1.0",
        lifespan=lifespan,
    )

    def _get_or_compute_diagnosis(
        base: str,
        curr: str,
        dialect: str | None,
    ) -> tuple[DiagnosticResult, dict[str, Any]]:
        try:
            resolved_dialect = resolve_dialect(config, dialect)
            validate_snapshot_window(available_months, base, curr, config.source.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        key = (base, curr, resolved_dialect)
        cached_result = result_cache.get(key)
        cached_payload = payload_cache.get(key)
        if cached_result is not None and cached_payload is not None:
            return cached_result, cached_payload

        with db_lock:
            cached_result = result_cache.get(key)
            cached_payload = payload_cache.get(key)
            if cached_result is not None and cached_payload is not None:
                return cached_result, cached_payload
            result = run_full_diagnosis_with_con(
                con=con,
                config=config,
                base_month=base,
                curr_month=curr,
                dialect=resolved_dialect,
                available_months=available_months,
            )
            narrative_md = render_cro_narrative(result)
            payload = result.model_dump()
            payload["narrative_markdown"] = narrative_md
            result_cache[key] = result
            payload_cache[key] = payload
            return result, payload

    @app.get("/api/meta")
    def get_meta() -> dict[str, Any]:
        default_curr = available_months[-1] if available_months else ""
        default_base = (
            available_months[-2]
            if len(available_months) >= 2
            else (available_months[0] if available_months else "")
        )
        return {
            "project_name": config.project_name,
            "kpi_name": config.metrics.primary_kpi.name,
            "source_mode": config.source.mode,
            "default_dialect": resolve_dialect(config, None),
            "available_dialects": ["tsql", "postgres", "snowflake", "bigquery", "duckdb"],
            "available_months": available_months,
            "default_base_month": default_base,
            "default_curr_month": default_curr,
            "dimensions": [
                {"name": d.name, "label": d.name.replace("_", " ").title()}
                for d in config.dimensions
            ],
        }

    @app.get("/api/diagnose")
    def get_diagnose(
        base: str = Query(...),
        curr: str = Query(...),
        dialect: str | None = Query(default=None),
    ) -> dict[str, Any]:
        _, payload = _get_or_compute_diagnosis(base, curr, dialect)
        return payload

    @app.get("/api/kitagawa/drill")
    def get_kitagawa_drill(
        base: str = Query(...),
        curr: str = Query(...),
        dim1: str = Query(...),
        dim2: str = Query(...),
        dialect: str | None = Query(default=None),
    ) -> dict[str, Any]:
        if config.source.mode != "loan_tape":
            raise HTTPException(
                status_code=400,
                detail="2D Kitagawa drill-down requires loan_tape mode.",
            )
        if dim1 not in dimension_names or dim2 not in dimension_names:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid dimension(s): {dim1}, {dim2}. Configured: {', '.join(sorted(dimension_names))}",
            )
        if dim1 == dim2:
            raise HTTPException(
                status_code=400,
                detail="dim1 and dim2 must be distinct dimensions.",
            )
        try:
            resolved_dialect = resolve_dialect(config, dialect)
            validate_snapshot_window(available_months, base, curr, config.source.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        with db_lock:
            bridge = run_kitagawa_2d(
                con=con,
                config=config,
                dim1=dim1,
                dim2=dim2,
                base_month=base,
                curr_month=curr,
                dialect=resolved_dialect,
            )
        return bridge.model_dump()

    @app.post("/api/sql/transpile")
    def post_sql_transpile(req: TranspileRequest) -> dict[str, str]:
        try:
            resolved_dialect = resolve_dialect(config, req.dialect)
            transpiled = transpile_to_client_sql(req.duckdb_sql, config, resolved_dialect)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "dialect": resolved_dialect,
            "transpiled_sql": transpiled,
        }

    @app.get("/api/export/{kind}")
    def get_export(
        kind: str,
        base: str = Query(...),
        curr: str = Query(...),
        dialect: str | None = Query(default=None),
    ) -> Response:
        if kind not in ("excel", "sql", "memo"):
            raise HTTPException(status_code=404, detail=f"Unknown export kind: {kind}")

        result, _ = _get_or_compute_diagnosis(base, curr, dialect)
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            if kind == "excel":
                out_file = build_excel_workbook(result, tmp_path)
                media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            elif kind == "sql":
                out_file = build_sql_pack(result, tmp_path)
                media_type = "application/sql; charset=utf-8"
            else:
                out_file = build_html_memo(result, tmp_path)
                media_type = "text/html; charset=utf-8"

            content = out_file.read_bytes()
            filename = out_file.name

        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    web_dist = Path(__file__).resolve().parent.parent / "web" / "dist"
    assets_dir = web_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    def serve_root() -> Response:
        index_file = web_dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return Response(
            content="Pulse API is running. Build frontend assets in web/ to serve the UI.",
            media_type="text/plain",
        )

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        if web_dist.is_dir():
            candidate = (web_dist / full_path).resolve()
            if candidate.is_file() and web_dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            index_file = web_dist / "index.html"
            if index_file.is_file():
                return FileResponse(index_file)
        raise HTTPException(status_code=404, detail="Not found")

    return app
