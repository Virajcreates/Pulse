from __future__ import annotations

import csv
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import yaml

from engine.orchestrator import run_full_diagnosis
from exporters.excel_builder import build_excel_workbook
from exporters.memo_builder import build_html_memo
from exporters.sql_pack import build_sql_pack


def _inspect_xlsx_xml(xlsx_path: Path) -> tuple[list[str], list[str]]:
    sheet_names: list[str] = []
    formulas: list[str] = []
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        for elem in wb_xml.iter():
            if elem.tag.endswith("}sheet") or elem.tag == "sheet":
                name = elem.attrib.get("name")
                if name:
                    sheet_names.append(name)

        for member in zf.namelist():
            if member.startswith("xl/worksheets/sheet") and member.endswith(".xml"):
                ws_xml = ET.fromstring(zf.read(member))
                for elem in ws_xml.iter():
                    if (elem.tag.endswith("}f") or elem.tag == "f") and elem.text:
                        formulas.append(elem.text)

    return sheet_names, formulas


def test_exporters_loan_tape_mode(tmp_path: Path) -> None:
    result = run_full_diagnosis("configs/nbfc_demo.yaml", "2026-08-01", "2026-09-01")

    xlsx_path = build_excel_workbook(result, tmp_path)
    sql_path = build_sql_pack(result, tmp_path)
    html_path = build_html_memo(result, tmp_path)

    assert xlsx_path.name == "Pulse_Bridge_2026-09-01.xlsx"
    assert sql_path.name == "verification_queries_2026-09-01.sql"
    assert html_path.name == "diagnostic_memo_2026-09-01.html"
    assert xlsx_path.stat().st_size > 10_000
    assert sql_path.stat().st_size > 2_000
    assert html_path.stat().st_size > 5_000

    sheet_names, formulas = _inspect_xlsx_xml(xlsx_path)
    assert sheet_names == [
        "Executive Summary",
        "Kitagawa Bridges",
        "Vintage Triangle",
        "Roll-Rate Matrix",
        "Data Sanity",
    ]
    joined_formulas = "\n".join(formulas)
    assert "SUMPRODUCT(" in joined_formulas
    assert "SUM(" in joined_formulas
    assert "IF(" in joined_formulas
    assert "'Kitagawa Bridges'!" in joined_formulas

    sql_text = sql_path.read_text(encoding="utf-8")
    assert "v_portfolio" not in sql_text
    assert "dbo.nbfc_loan_snapshots" in sql_text
    assert "pos_amt" in sql_text
    assert "dpd_days" in sql_text

    html_text = html_path.read_text(encoding="utf-8")
    assert "<svg" in html_text
    assert "http://" not in html_text
    assert "https://" not in html_text


def test_exporters_pre_aggregated_mode(tmp_path: Path) -> None:
    csv_path = tmp_path / "pre_agg.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "snapshot_month",
                "dimension_name",
                "segment_value",
                "exposure",
                "kpi_numerator",
                "kpi_denominator",
                "account_count",
            ]
        )
        writer.writerows(
            [
                ["2026-08-01", "sourcing_partner", "Partner_A", 800000.0, 16000.0, 800000.0, 8],
                ["2026-08-01", "sourcing_partner", "Partner_C", 200000.0, 16000.0, 200000.0, 2],
                ["2026-09-01", "sourcing_partner", "Partner_A", 700000.0, 14000.0, 700000.0, 7],
                ["2026-09-01", "sourcing_partner", "Partner_C", 300000.0, 24000.0, 300000.0, 3],
            ]
        )

    cfg_path = tmp_path / "pre_agg.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "project_name": "PreAgg_Test",
                "target_sql_dialect": "postgres",
                "source": {
                    "mode": "pre_aggregated",
                    "path": str(csv_path),
                    "client_table": "analytics.pre_agg_tbl",
                },
                "columns": {
                    "snapshot_month": "snapshot_month",
                    "dimension_name": "dimension_name",
                    "segment_value": "segment_value",
                    "exposure": "exposure",
                    "kpi_numerator": "kpi_numerator",
                    "kpi_denominator": "kpi_denominator",
                    "account_count": "account_count",
                },
                "metrics": {
                    "primary_kpi": {
                        "name": "30+ DPD Rate",
                        "numerator_expr": "kpi_numerator",
                        "denominator_expr": "kpi_denominator",
                    }
                },
                "dimensions": [{"name": "sourcing_partner", "column": "sourcing_partner"}],
            }
        ),
        encoding="utf-8",
    )

    result = run_full_diagnosis(cfg_path, "2026-08-01", "2026-09-01")
    out_dir = tmp_path / "out"
    xlsx_path = build_excel_workbook(result, out_dir)
    sql_path = build_sql_pack(result, out_dir)
    html_path = build_html_memo(result, out_dir)

    sheet_names, formulas = _inspect_xlsx_xml(xlsx_path)
    assert len(sheet_names) == 5
    assert any("'Kitagawa Bridges'!" in f for f in formulas)
    assert "analytics.pre_agg_tbl" in sql_path.read_text(encoding="utf-8")
    html_text = html_path.read_text(encoding="utf-8")
    assert "<svg" in html_text
    assert "http://" not in html_text
    assert "https://" not in html_text
