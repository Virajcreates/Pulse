from __future__ import annotations

from pathlib import Path

from engine.orchestrator import DiagnosticResult
from engine.sql_receipts import SqlReceipt


def _resolve_sql_file(out_path: str | Path, default_filename: str) -> Path:
    path = Path(out_path)
    if path.suffix.lower() == ".sql":
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    path.mkdir(parents=True, exist_ok=True)
    return path / default_filename


def _ensure_semicolon(sql: str) -> str:
    stripped = sql.strip()
    if not stripped.endswith(";"):
        return f"{stripped};"
    return stripped


def _format_receipt_block(receipt: SqlReceipt) -> list[str]:
    lines = [
        f"-- Receipt ID : {receipt.receipt_id}",
        f"-- Title      : {receipt.title}",
        f"-- Dialect    : {receipt.target_dialect}",
    ]
    if receipt.reconciliation is not None:
        rec = receipt.reconciliation
        lines.extend(
            [
                f"-- Rows       : {rec.row_count}",
                f"-- Base POS   : {rec.base_exposure:,.2f} | Curr POS: {rec.curr_exposure:,.2f}",
                (
                    f"-- Base Rate  : {rec.base_rate_pct:.4f}% | Curr Rate: {rec.curr_rate_pct:.4f}% "
                    f"| Headline Delta: {rec.headline_delta_bps:+.2f} bps"
                ),
            ]
        )
    lines.append(_ensure_semicolon(receipt.transpiled_sql))
    lines.append("")
    return lines


def build_sql_pack(result: DiagnosticResult, out_path: str | Path) -> Path:
    file_path = _resolve_sql_file(out_path, f"verification_queries_{result.curr_month}.sql")
    k = result.kitagawa
    sep = "-- ====================================================================="

    lines: list[str] = [
        sep,
        f"-- PULSE VERIFICATION SQL PACK: {result.project_name}",
        f"-- KPI             : {result.kpi_name}",
        f"-- Window          : {result.base_month} -> {result.curr_month}",
        f"-- Target Dialect  : {result.target_dialect}",
        f"-- Base POS        : {k.base_exposure:,.2f} | Curr POS: {k.curr_exposure:,.2f}",
        (
            f"-- Base Rate       : {k.base_rate_pct:.4f}% | Curr Rate: {k.curr_rate_pct:.4f}% "
            f"| Headline Delta: {k.headline_delta_bps:+.2f} bps"
        ),
        f"-- Max Residual    : {k.max_reconciliation_residual_bps:.3e} bps",
        sep,
        "",
        sep,
        "-- SECTION 1: DATA SANITY CHECKS",
        f"-- Overall Sanity Status: {result.sanity.overall_status}",
        sep,
        "",
    ]

    for chk in result.sanity.checks:
        lines.append(f"-- Check [{chk.status}]: {chk.title} ({chk.summary})")
        lines.extend(_format_receipt_block(chk.sql_receipt))

    lines.extend(
        [
            sep,
            "-- SECTION 2: KITAGAWA 1D & 2D DECOMPOSITION BRIDGES",
            (
                f"-- Expected Headline Reconciliation: Base {k.base_rate_pct:.4f}% -> "
                f"Curr {k.curr_rate_pct:.4f}% ({k.headline_delta_bps:+.2f} bps)"
            ),
            sep,
            "",
        ]
    )

    for bridge in k.bridges_1d:
        lines.append(
            f"-- Dimension: {bridge.dimension} | Mix={bridge.total_mix_bps:+.2f} bps | "
            f"Rate={bridge.total_rate_bps:+.2f} bps | Residual={bridge.reconciliation_residual_bps:.3e} bps"
        )
        lines.extend(_format_receipt_block(bridge.sql_receipt))

    if k.bridge_2d is not None:
        b2 = k.bridge_2d
        lines.append(
            f"-- 2D Cross-Cut: {b2.dimension} | Mix={b2.total_mix_bps:+.2f} bps | "
            f"Rate={b2.total_rate_bps:+.2f} bps | Residual={b2.reconciliation_residual_bps:.3e} bps"
        )
        lines.extend(_format_receipt_block(b2.sql_receipt))

    if result.vintage is not None:
        lines.extend(
            [
                sep,
                "-- SECTION 3: VINTAGE SAME-MOB & EARLY WARNING FPD SCAN",
                (
                    f"-- Recent Window: {result.vintage.recent_cohorts_window} | "
                    f"Baseline Window: {result.vintage.baseline_cohorts_window}"
                ),
                sep,
                "",
            ]
        )
        lines.extend(_format_receipt_block(result.vintage.sql_receipt))

    if result.rollrate is not None:
        lines.extend(
            [
                sep,
                "-- SECTION 4: ROLL-RATE TRANSITION & COLLECTIONS BOTTLENECK DRILL-DOWN",
                f"-- Worst Deteriorating Transition: {result.rollrate.worst_transition}",
                sep,
                "",
            ]
        )
        lines.extend(_format_receipt_block(result.rollrate.sql_receipt))

    lines.extend(
        [
            sep,
            "-- SECTION 5: ZERO-PII AGGREGATE EXTRACT QUERY (BANK VDI SAFE)",
            f"-- Emits aggregated dimension slices for {result.base_month} and {result.curr_month} with zero loan IDs",
            sep,
            "",
            _ensure_semicolon(result.zero_pii_extract_sql),
            "",
        ]
    )

    file_path.write_text("\n".join(lines), encoding="utf-8")
    return file_path
