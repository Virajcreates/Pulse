from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from engine.narrative import render_cro_narrative
from engine.orchestrator import run_full_diagnosis
from engine.schema import load_config
from engine.sql_receipts import generate_zero_pii_extract_sql
from exporters.excel_builder import build_excel_workbook
from exporters.memo_builder import build_html_memo
from exporters.sql_pack import build_sql_pack
from synthetic.generate_nbfc_data import generate_nbfc_dataset

app = typer.Typer(help="Pulse: Local-first portfolio risk & Kitagawa diagnostic engine")
console = Console()


def _status_badge(status: str) -> str:
    if status == "PASS":
        return "[bold green]PASS[/bold green]"
    if status == "WARN":
        return "[bold yellow]WARN[/bold yellow]"
    if status == "FAIL":
        return "[bold red]FAIL[/bold red]"
    return f"[dim]{status}[/dim]"


@app.command("analyze")
def analyze_cmd(
    config: Path = typer.Option(..., "--config", "-c", help="Path to portfolio YAML config"),
    base: str = typer.Option(..., "--base", help="Base snapshot month (YYYY-MM-DD)"),
    curr: str = typer.Option(..., "--curr", help="Current snapshot month (YYYY-MM-DD)"),
    dialect: Optional[str] = typer.Option(
        None,
        "--dialect",
        help="Target SQL dialect override (duckdb|postgres|tsql|snowflake|bigquery)",
    ),
    out: Path = typer.Option(Path("./exports"), "--out", "-o", help="Output directory for artifacts"),
) -> None:
    t_start = time.perf_counter()
    try:
        result = run_full_diagnosis(config, base, curr, dialect)
    except (ValueError, FileNotFoundError) as exc:
        console.print(Panel(f"[bold red]{exc}[/bold red]", title="Pulse Error", border_style="red"))
        raise typer.Exit(code=1)
    narrative = render_cro_narrative(result)

    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "diagnostic_result.json"
    md_path = out / "narrative.md"
    json_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(narrative, encoding="utf-8")
    xlsx_path = build_excel_workbook(result, out)
    sql_path = build_sql_pack(result, out)
    html_path = build_html_memo(result, out)
    total_e2e_ms = (time.perf_counter() - t_start) * 1000.0

    k = result.kitagawa
    lead = k.bridges_1d[0] if k.bridges_1d else None

    headline_lines = [
        f"[bold]{result.project_name}[/bold]  |  KPI: [cyan]{result.kpi_name}[/cyan]  |  Window: {base} -> {curr}",
        (
            f"KPI Movement: [bold]{k.base_rate_pct:.4f}%[/bold] -> [bold]{k.curr_rate_pct:.4f}%[/bold] "
            f"([bold yellow]{k.headline_delta_bps:+.2f} bps[/bold yellow])  |  "
            f"Reconciliation Residual: [green]{k.max_reconciliation_residual_bps:.2e} bps[/green]"
        ),
        (
            f"Exposure (POS): INR {k.base_exposure / 1e7:,.2f} Cr -> INR {k.curr_exposure / 1e7:,.2f} Cr  |  "
            f"Runtime: [bold cyan]{result.execution_time_ms:.1f} ms[/bold cyan]"
        ),
    ]
    if lead is not None:
        headline_lines.append(
            f"Lead Dimension ([bold]{lead.dimension}[/bold]): "
            f"Mix [magenta]{lead.total_mix_bps:+.2f} bps[/magenta]  |  "
            f"Rate [blue]{lead.total_rate_bps:+.2f} bps[/blue]"
        )
    if k.top_mix_driver is not None:
        headline_lines.append(
            f"Top Mix Driver: [bold]{k.top_mix_driver.dimension}={k.top_mix_driver.segment}[/bold] "
            f"({k.top_mix_driver.effect_bps:+.2f} bps)"
        )
    if k.top_rate_driver is not None:
        headline_lines.append(
            f"Top Rate Driver: [bold]{k.top_rate_driver.dimension}={k.top_rate_driver.segment}[/bold] "
            f"({k.top_rate_driver.effect_bps:+.2f} bps)"
        )
    if k.bridge_2d is not None and k.top_2d_pocket is not None:
        headline_lines.append(
            f"Top 2D Pocket ({k.bridge_2d.dimension}): [bold]{k.top_2d_pocket.segment}[/bold] "
            f"({k.top_2d_pocket.total_effect_bps:+.2f} bps; Mix {k.top_2d_pocket.mix_effect_bps:+.2f}, "
            f"Rate {k.top_2d_pocket.rate_effect_bps:+.2f})"
        )

    console.print(Panel("\n".join(headline_lines), title="Pulse Executive Summary", border_style="cyan"))

    sanity_table = Table(title=f"Data Sanity Checks (Overall: {result.sanity.overall_status})")
    sanity_table.add_column("Check")
    sanity_table.add_column("Status", justify="center")
    sanity_table.add_column("Summary")
    for chk in result.sanity.checks:
        sanity_table.add_row(chk.check_id, _status_badge(chk.status), chk.summary)
    console.print(sanity_table)

    if lead is not None:
        kit_table = Table(title=f"Primary Kitagawa Decomposition: {lead.dimension}")
        kit_table.add_column("Segment")
        kit_table.add_column("Base Share", justify="right")
        kit_table.add_column("Curr Share", justify="right")
        kit_table.add_column("Base Rate", justify="right")
        kit_table.add_column("Curr Rate", justify="right")
        kit_table.add_column("Mix bps", justify="right")
        kit_table.add_column("Rate bps", justify="right")
        kit_table.add_column("Total bps", justify="right")
        for seg in lead.segments[:10]:
            kit_table.add_row(
                seg.segment,
                f"{seg.base_share_pct:.2f}%",
                f"{seg.curr_share_pct:.2f}%",
                f"{seg.base_rate_pct:.2f}%",
                f"{seg.curr_rate_pct:.2f}%",
                f"{seg.mix_effect_bps:+.2f}",
                f"{seg.rate_effect_bps:+.2f}",
                f"{seg.total_effect_bps:+.2f}",
            )
        console.print(kit_table)

    if result.vintage is not None and result.vintage.alerts:
        v_table = Table(title="Top Same-MOB Vintage & FPD Alerts")
        v_table.add_column("Dimension")
        v_table.add_column("Segment")
        v_table.add_column("MOB 2-3 Delta", justify="right")
        v_table.add_column("FPD Delta (POS)", justify="right")
        v_table.add_column("Recent Accts", justify="right")
        for alert in result.vintage.alerts[:5]:
            v_table.add_row(
                alert.dimension,
                alert.segment,
                f"{alert.mob2_3_delta_bps:+.1f} bps",
                f"{alert.fpd_pos_delta_pp:+.2f} pp",
                f"{alert.recent_accounts:,}",
            )
        console.print(v_table)

    if result.rollrate is not None and result.rollrate.bottlenecks:
        r_table = Table(title=f"Top Collections Flow Bottlenecks ({result.rollrate.worst_transition})")
        r_table.add_column("Dimension")
        r_table.add_column("Segment")
        r_table.add_column("Base Roll %", justify="right")
        r_table.add_column("Curr Roll %", justify="right")
        r_table.add_column("Delta (pp)", justify="right")
        r_table.add_column("Open Accts", justify="right")
        for b in result.rollrate.bottlenecks[:6]:
            r_table.add_row(
                b.dimension,
                b.segment,
                f"{b.base_pos_pct:.2f}%",
                f"{b.curr_pos_pct:.2f}%",
                f"{b.delta_pos_pp:+.2f} pp",
                f"{b.curr_opening_accounts:,}",
            )
        console.print(r_table)

    artifacts = [xlsx_path, sql_path, html_path, md_path, json_path]
    art_table = Table(title=f"Generated Export Artifacts (Total End-to-End Runtime: {total_e2e_ms:.1f} ms)")
    art_table.add_column("Artifact")
    art_table.add_column("Size (bytes)", justify="right")
    for art in artifacts:
        art_table.add_row(str(art), f"{art.stat().st_size:,}")
    console.print(art_table)


@app.command("extract-sql")
def extract_sql_cmd(
    config: Path = typer.Option(..., "--config", "-c", help="Path to portfolio YAML config"),
    base: str = typer.Option(..., "--base", help="Base snapshot month (YYYY-MM-DD)"),
    curr: str = typer.Option(..., "--curr", help="Current snapshot month (YYYY-MM-DD)"),
    dialect: Optional[str] = typer.Option(
        None,
        "--dialect",
        help="Target SQL dialect (duckdb|postgres|tsql|snowflake|bigquery)",
    ),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Optional output SQL file path"),
) -> None:
    cfg = load_config(config)
    sql = generate_zero_pii_extract_sql(cfg, base, curr, dialect)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(sql + "\n", encoding="utf-8")
        console.print(f"[green]Wrote Zero-PII extract SQL to[/green] {out}")
    else:
        console.print(Syntax(sql, "sql", theme="monokai", word_wrap=False))


@app.command("generate-demo")
def generate_demo_cmd(
    loans: int = typer.Option(80000, "--loans", help="Number of base loans to simulate"),
    seed: int = typer.Option(42, "--seed", help="Random seed"),
    out: Path = typer.Option(
        Path("./data/nbfc_loan_snapshots.parquet"),
        "--out",
        help="Output Parquet path",
    ),
) -> None:
    rows, elapsed = generate_nbfc_dataset(loans=loans, seed=seed, out=out)
    console.print(f"Generated [bold]{rows:,}[/bold] rows in [cyan]{elapsed:.2f}s[/cyan] -> {out}")


@app.command("serve")
def serve_cmd(
    config: Path = typer.Option(
        Path("configs/nbfc_demo.yaml"),
        "--config",
        "-c",
        help="Path to portfolio YAML config",
    ),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
    port: int = typer.Option(8000, "--port", "-p", help="Bind port"),
) -> None:
    from api.main import create_app

    fastapi_app = create_app(config)
    url = f"http://{host}:{port}"
    console.print(
        Panel(
            f"[bold]Pulse Local Workbench[/bold]\nConfig: [cyan]{config}[/cyan]\nURL: [bold green]{url}[/bold green]",
            title="Pulse Server",
            border_style="cyan",
        )
    )
    uvicorn.run(fastapi_app, host=host, port=port, log_level="info")
