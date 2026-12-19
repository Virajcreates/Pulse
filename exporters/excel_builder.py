from __future__ import annotations

from pathlib import Path
from typing import Any

import xlsxwriter

from engine.kitagawa import KitagawaBridge
from engine.orchestrator import DiagnosticResult
from engine.rollrate import BUCKET_ORDER, RollRateCell


def _resolve_output_file(out_path: str | Path, default_filename: str) -> Path:
    path = Path(out_path)
    if path.suffix.lower() == ".xlsx":
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    path.mkdir(parents=True, exist_ok=True)
    return path / default_filename


def _col_letter(col_idx: int) -> str:
    result = ""
    idx = col_idx
    while idx >= 0:
        result = chr(65 + (idx % 26)) + result
        idx = (idx // 26) - 1
    return result


def _write_kitagawa_table(
    ws: Any,
    start_row: int,
    bridge: KitagawaBridge,
    formats: dict[str, Any],
) -> tuple[int, int, int, int]:
    ws.write(start_row, 0, f"Dimension: {bridge.dimension}", formats["section"])
    hdr_row = start_row + 1
    headers = [
        "Segment",
        "Base POS",
        "Curr POS",
        "Base Share %",
        "Curr Share %",
        "Base Rate %",
        "Curr Rate %",
        "Mix Effect (bps)",
        "Rate Effect (bps)",
        "Total Effect (bps)",
        "Base Accts",
        "Curr Accts",
    ]
    for col_idx, header in enumerate(headers):
        ws.write(hdr_row, col_idx, header, formats["header"])
    ws.set_row(hdr_row, 26)

    n_segs = len(bridge.segments)
    first_data_row = hdr_row + 1
    first_excel = first_data_row + 1
    last_excel = first_excel + max(n_segs - 1, 0)
    tot_row = first_data_row + max(n_segs, 1)
    tot_excel = tot_row + 1
    rec_row = tot_row + 1
    rec_excel = rec_row + 1

    for offset, seg in enumerate(bridge.segments):
        r = first_data_row + offset
        r_ex = r + 1
        ws.write_string(r, 0, seg.segment, formats["text"])
        ws.write_number(r, 1, seg.base_exposure, formats["int"])
        ws.write_number(r, 2, seg.curr_exposure, formats["int"])
        ws.write_formula(r, 3, f"=IF($B${tot_excel}=0,0,B{r_ex}/$B${tot_excel})", formats["pct"])
        ws.write_formula(r, 4, f"=IF($C${tot_excel}=0,0,C{r_ex}/$C${tot_excel})", formats["pct"])
        ws.write_number(r, 5, seg.base_rate_pct / 100.0, formats["pct"])
        ws.write_number(r, 6, seg.curr_rate_pct / 100.0, formats["pct"])
        ws.write_formula(
            r,
            7,
            f"=(E{r_ex}-D{r_ex})*(((F{r_ex}+G{r_ex})/2)-(($F${tot_excel}+$G${tot_excel})/2))*10000",
            formats["bps"],
        )
        ws.write_formula(
            r,
            8,
            f"=((D{r_ex}+E{r_ex})/2)*(G{r_ex}-F{r_ex})*10000",
            formats["bps"],
        )
        ws.write_formula(r, 9, f"=H{r_ex}+I{r_ex}", formats["bps_bold"])
        ws.write_number(r, 10, seg.base_accounts, formats["int"])
        ws.write_number(r, 11, seg.curr_accounts, formats["int"])

    ws.write_string(tot_row, 0, "Total", formats["total_text"])
    ws.write_formula(tot_row, 1, f"=SUM(B{first_excel}:B{last_excel})", formats["total_int"])
    ws.write_formula(tot_row, 2, f"=SUM(C{first_excel}:C{last_excel})", formats["total_int"])
    ws.write_formula(tot_row, 3, f"=SUM(D{first_excel}:D{last_excel})", formats["total_pct"])
    ws.write_formula(tot_row, 4, f"=SUM(E{first_excel}:E{last_excel})", formats["total_pct"])
    ws.write_formula(
        tot_row,
        5,
        f"=SUMPRODUCT(D{first_excel}:D{last_excel},F{first_excel}:F{last_excel})",
        formats["total_pct"],
    )
    ws.write_formula(
        tot_row,
        6,
        f"=SUMPRODUCT(E{first_excel}:E{last_excel},G{first_excel}:G{last_excel})",
        formats["total_pct"],
    )
    ws.write_formula(tot_row, 7, f"=SUM(H{first_excel}:H{last_excel})", formats["total_bps"])
    ws.write_formula(tot_row, 8, f"=SUM(I{first_excel}:I{last_excel})", formats["total_bps"])
    ws.write_formula(tot_row, 9, f"=SUM(J{first_excel}:J{last_excel})", formats["total_bps"])
    ws.write_formula(tot_row, 10, f"=SUM(K{first_excel}:K{last_excel})", formats["total_int"])
    ws.write_formula(tot_row, 11, f"=SUM(L{first_excel}:L{last_excel})", formats["total_int"])

    ws.write_string(rec_row, 0, "Reconciliation Check", formats["rec_label"])
    ws.write_string(rec_row, 5, "Headline Delta (bps)", formats["rec_label"])
    ws.write_formula(
        rec_row,
        6,
        f"=(G{tot_excel}-F{tot_excel})*10000",
        formats["rec_bps"],
    )
    ws.write_string(rec_row, 8, "Residual (bps)", formats["rec_label"])
    ws.write_formula(
        rec_row,
        9,
        f"=J{tot_excel}-((G{tot_excel}-F{tot_excel})*10000)",
        formats["rec_residual"],
    )

    return hdr_row, first_data_row, tot_excel, rec_excel


def _write_5x5_matrix(
    ws: Any,
    start_row: int,
    start_col: int,
    title: str,
    grid: dict[tuple[str, str], float | str],
    cell_fmt: Any,
    formats: dict[str, Any],
) -> tuple[int, int]:
    ws.write_string(start_row, start_col, title, formats["section"])
    hdr_row = start_row + 1
    ws.write_string(hdr_row, start_col, "From \\ To", formats["header"])
    for c_off, to_b in enumerate(BUCKET_ORDER):
        ws.write_string(hdr_row, start_col + 1 + c_off, to_b, formats["header"])
    ws.set_row(hdr_row, 22)

    first_data_row = hdr_row + 1
    for r_off, from_b in enumerate(BUCKET_ORDER):
        r = first_data_row + r_off
        ws.write_string(r, start_col, from_b, formats["row_label"])
        for c_off, to_b in enumerate(BUCKET_ORDER):
            val = grid[(from_b, to_b)]
            c = start_col + 1 + c_off
            if isinstance(val, str):
                ws.write_formula(r, c, val, cell_fmt)
            else:
                ws.write_number(r, c, val, cell_fmt)

    return first_data_row, first_data_row + len(BUCKET_ORDER) - 1


def _apply_rollrate_delta_cf(
    ws: Any,
    first_row: int,
    first_col: int,
    formats: dict[str, Any],
) -> None:
    n = len(BUCKET_ORDER)
    for r_off in range(n):
        for c_off in range(n):
            r = first_row + r_off
            c = first_col + c_off
            is_bad_pos = c_off > r_off or (r_off == 4 and c_off == 4)
            is_good_pos = c_off < r_off or (r_off == 0 and c_off == 0)
            if is_bad_pos:
                ws.conditional_format(r, c, r, c, {"type": "cell", "criteria": ">", "value": 0.25, "format": formats["delta_bad"]})
                ws.conditional_format(r, c, r, c, {"type": "cell", "criteria": "<", "value": -0.25, "format": formats["delta_good"]})
            elif is_good_pos:
                ws.conditional_format(r, c, r, c, {"type": "cell", "criteria": ">", "value": 0.25, "format": formats["delta_good"]})
                ws.conditional_format(r, c, r, c, {"type": "cell", "criteria": "<", "value": -0.25, "format": formats["delta_bad"]})


def _find_worst_cell(result: DiagnosticResult) -> RollRateCell | None:
    if result.rollrate is None:
        return None
    parts = [p.strip() for p in result.rollrate.worst_transition.split("->")]
    if len(parts) == 2:
        fb, tb = parts
        for cell in result.rollrate.cells:
            if cell.from_bucket == fb and cell.to_bucket == tb:
                return cell
    return None


def build_excel_workbook(result: DiagnosticResult, out_path: str | Path) -> Path:
    file_path = _resolve_output_file(out_path, f"Pulse_Bridge_{result.curr_month}.xlsx")
    wb = xlsxwriter.Workbook(str(file_path))

    font_name = "Calibri"
    formats: dict[str, Any] = {
        "title": wb.add_format({"font_name": font_name, "font_size": 14, "bold": True, "font_color": "#0F172A"}),
        "subtitle": wb.add_format({"font_name": font_name, "font_size": 10, "font_color": "#475569"}),
        "section": wb.add_format({"font_name": font_name, "font_size": 11, "bold": True, "font_color": "#1E293B"}),
        "header": wb.add_format(
            {
                "font_name": font_name,
                "font_size": 10,
                "bold": True,
                "font_color": "#FFFFFF",
                "bg_color": "#1E293B",
                "border": 1,
                "border_color": "#CBD5E1",
                "text_wrap": True,
                "align": "center",
                "valign": "vcenter",
            }
        ),
        "text": wb.add_format({"font_name": font_name, "font_size": 10, "border": 1, "border_color": "#CBD5E1"}),
        "row_label": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#F8FAFC", "border": 1, "border_color": "#CBD5E1"}
        ),
        "int": wb.add_format({"font_name": font_name, "font_size": 10, "num_format": "#,##0", "border": 1, "border_color": "#CBD5E1"}),
        "pct": wb.add_format({"font_name": font_name, "font_size": 10, "num_format": "0.00%", "border": 1, "border_color": "#CBD5E1"}),
        "bps": wb.add_format({"font_name": font_name, "font_size": 10, "num_format": "+#,##0.0;-#,##0.0;0.0", "border": 1, "border_color": "#CBD5E1"}),
        "bps_bold": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "num_format": "+#,##0.0;-#,##0.0;0.0", "border": 1, "border_color": "#CBD5E1"}
        ),
        "pp": wb.add_format({"font_name": font_name, "font_size": 10, "num_format": "+0.00;-0.00;0.00", "border": 1, "border_color": "#CBD5E1"}),
        "total_text": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#F1F5F9", "border": 1, "border_color": "#CBD5E1"}
        ),
        "total_int": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#F1F5F9", "num_format": "#,##0", "border": 1, "border_color": "#CBD5E1"}
        ),
        "total_pct": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#F1F5F9", "num_format": "0.00%", "border": 1, "border_color": "#CBD5E1"}
        ),
        "total_bps": wb.add_format(
            {
                "font_name": font_name,
                "font_size": 10,
                "bold": True,
                "bg_color": "#F1F5F9",
                "num_format": "+#,##0.0;-#,##0.0;0.0",
                "border": 1,
                "border_color": "#CBD5E1",
            }
        ),
        "rec_label": wb.add_format(
            {"font_name": font_name, "font_size": 10, "italic": True, "font_color": "#334155", "bg_color": "#F8FAFC", "border": 1, "border_color": "#CBD5E1"}
        ),
        "rec_bps": wb.add_format(
            {
                "font_name": font_name,
                "font_size": 10,
                "bold": True,
                "bg_color": "#F8FAFC",
                "num_format": "+#,##0.0;-#,##0.0;0.0",
                "border": 1,
                "border_color": "#CBD5E1",
            }
        ),
        "rec_residual": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#ECFDF5", "font_color": "#065F46", "num_format": "0.0000", "border": 1, "border_color": "#CBD5E1"}
        ),
        "status_PASS": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#ECFDF5", "font_color": "#065F46", "align": "center", "border": 1, "border_color": "#CBD5E1"}
        ),
        "status_WARN": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#FEF3C7", "font_color": "#92400E", "align": "center", "border": 1, "border_color": "#CBD5E1"}
        ),
        "status_FAIL": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#FEE2E2", "font_color": "#991B1B", "align": "center", "border": 1, "border_color": "#CBD5E1"}
        ),
        "status_SKIP": wb.add_format(
            {"font_name": font_name, "font_size": 10, "bold": True, "bg_color": "#F1F5F9", "font_color": "#475569", "align": "center", "border": 1, "border_color": "#CBD5E1"}
        ),
        "delta_bad": wb.add_format({"bg_color": "#FEE2E2", "font_color": "#991B1B"}),
        "delta_good": wb.add_format({"bg_color": "#ECFDF5", "font_color": "#065F46"}),
    }

    ws_exec = wb.add_worksheet("Executive Summary")
    ws_kit = wb.add_worksheet("Kitagawa Bridges")
    ws_vin = wb.add_worksheet("Vintage Triangle")
    ws_roll = wb.add_worksheet("Roll-Rate Matrix")
    ws_san = wb.add_worksheet("Data Sanity")

    for ws in (ws_exec, ws_kit, ws_vin, ws_roll, ws_san):
        ws.hide_gridlines(2)

    ws_kit.write_string(0, 0, "Kitagawa Portfolio Decomposition Bridges", formats["title"])
    ws_kit.write_string(
        1,
        0,
        f"{result.project_name} | {result.kpi_name} | {result.base_month} -> {result.curr_month}",
        formats["subtitle"],
    )
    ws_kit.freeze_panes(4, 0)

    kit_widths = [26, 16, 16, 13, 13, 13, 13, 16, 16, 16, 13, 13]
    for col_idx, width in enumerate(kit_widths):
        ws_kit.set_column(col_idx, col_idx, width)

    all_bridges = list(result.kitagawa.bridges_1d)
    if result.kitagawa.bridge_2d is not None:
        all_bridges.append(result.kitagawa.bridge_2d)

    lead_tot_excel = 6
    lead_rec_excel = 7
    lead_hdr_0 = 4
    lead_first_0 = 5
    lead_last_0 = 5

    cur_row = 3
    for idx, bridge in enumerate(all_bridges):
        hdr_0, first_0, tot_ex, rec_ex = _write_kitagawa_table(ws_kit, cur_row, bridge, formats)
        if idx == 0:
            lead_tot_excel = tot_ex
            lead_rec_excel = rec_ex
            lead_hdr_0 = hdr_0
            lead_first_0 = first_0
            lead_last_0 = first_0 + max(len(bridge.segments) - 1, 0)
        cur_row = rec_ex + 2

    if result.kitagawa.bridges_1d:
        lead_bridge = result.kitagawa.bridges_1d[0]
        chart = wb.add_chart({"type": "bar"})
        chart.add_series(
            {
                "name": ["Kitagawa Bridges", lead_hdr_0, 7],
                "categories": ["Kitagawa Bridges", lead_first_0, 0, lead_last_0, 0],
                "values": ["Kitagawa Bridges", lead_first_0, 7, lead_last_0, 7],
                "fill": {"color": "#1E293B"},
            }
        )
        chart.add_series(
            {
                "name": ["Kitagawa Bridges", lead_hdr_0, 8],
                "categories": ["Kitagawa Bridges", lead_first_0, 0, lead_last_0, 0],
                "values": ["Kitagawa Bridges", lead_first_0, 8, lead_last_0, 8],
                "fill": {"color": "#2563EB"},
            }
        )
        chart.set_title({"name": f"Mix vs. Rate Effect (bps): {lead_bridge.dimension}"})
        chart.set_x_axis({"name": "Effect (bps)"})
        chart.set_y_axis({"reverse": True})
        chart.set_legend({"position": "bottom"})
        chart.set_size({"width": 520, "height": 340})
        ws_kit.insert_chart("N4", chart)

    ws_exec.write_string(0, 0, f"Pulse Executive Summary: {result.project_name}", formats["title"])
    ws_exec.write_string(
        1,
        0,
        f"KPI: {result.kpi_name} | Window: {result.base_month} -> {result.curr_month} | Mode: {result.source_mode}",
        formats["subtitle"],
    )
    ws_exec.write_string(2, 0, "Data Sanity Status", formats["row_label"])
    ws_exec.write_string(
        2,
        1,
        result.sanity.overall_status,
        formats[f"status_{result.sanity.overall_status}"],
    )
    ws_exec.freeze_panes(4, 0)
    for col_idx, width in enumerate([30, 22, 24, 52]):
        ws_exec.set_column(col_idx, col_idx, width)

    ws_exec.write_string(4, 0, "KPI & Kitagawa Reconciliation Summary (Live Cross-Sheet Formulas)", formats["section"])
    ws_exec.write_string(5, 0, "Metric", formats["header"])
    ws_exec.write_string(5, 1, "Value", formats["header"])
    ws_exec.write_string(5, 2, "Source", formats["header"])
    ws_exec.set_row(5, 24)

    lead_dim = result.kitagawa.bridges_1d[0].dimension if result.kitagawa.bridges_1d else "N/A"
    kpi_rows: list[tuple[str, str, Any, str]] = [
        ("Base Portfolio POS", f"='Kitagawa Bridges'!B{lead_tot_excel}", formats["int"], f"Kitagawa Bridges ({lead_dim})"),
        ("Current Portfolio POS", f"='Kitagawa Bridges'!C{lead_tot_excel}", formats["int"], f"Kitagawa Bridges ({lead_dim})"),
        ("Base KPI Rate %", f"='Kitagawa Bridges'!F{lead_tot_excel}", formats["pct"], f"Kitagawa Bridges ({lead_dim})"),
        ("Current KPI Rate %", f"='Kitagawa Bridges'!G{lead_tot_excel}", formats["pct"], f"Kitagawa Bridges ({lead_dim})"),
        ("Headline Delta (bps)", f"='Kitagawa Bridges'!G{lead_rec_excel}", formats["rec_bps"], f"Kitagawa Bridges ({lead_dim})"),
        ("Total Mix Effect (bps)", f"='Kitagawa Bridges'!H{lead_tot_excel}", formats["bps_bold"], f"Kitagawa Bridges ({lead_dim})"),
        ("Total Rate Effect (bps)", f"='Kitagawa Bridges'!I{lead_tot_excel}", formats["bps_bold"], f"Kitagawa Bridges ({lead_dim})"),
        ("Reconciliation Residual (bps)", f"='Kitagawa Bridges'!J{lead_rec_excel}", formats["rec_residual"], f"Kitagawa Bridges ({lead_dim})"),
    ]
    for offset, (label, formula, fmt, src) in enumerate(kpi_rows):
        r = 6 + offset
        ws_exec.write_string(r, 0, label, formats["row_label"])
        ws_exec.write_formula(r, 1, formula, fmt)
        ws_exec.write_string(r, 2, src, formats["text"])

    find_start = 15
    ws_exec.write_string(find_start, 0, "Executive Key Findings", formats["section"])
    for c_i, h in enumerate(["Finding Category", "Driver / Pocket", "Impact", "Diagnostic Context"]):
        ws_exec.write_string(find_start + 1, c_i, h, formats["header"])
    ws_exec.set_row(find_start + 1, 24)

    findings: list[tuple[str, str, str, str]] = []
    if result.kitagawa.top_mix_driver is not None:
        m = result.kitagawa.top_mix_driver
        findings.append(
            (
                "Lead Mix Driver",
                f"{m.dimension} = {m.segment}",
                f"{m.effect_bps:+.1f} bps",
                f"POS share {m.base_share_pct:.2f}% -> {m.curr_share_pct:.2f}% (rate {m.base_rate_pct:.2f}% -> {m.curr_rate_pct:.2f}%)",
            )
        )
    if result.kitagawa.top_rate_driver is not None:
        rt = result.kitagawa.top_rate_driver
        findings.append(
            (
                "Lead Rate Driver",
                f"{rt.dimension} = {rt.segment}",
                f"{rt.effect_bps:+.1f} bps",
                f"Rate {rt.base_rate_pct:.2f}% -> {rt.curr_rate_pct:.2f}% (share {rt.base_share_pct:.2f}% -> {rt.curr_share_pct:.2f}%)",
            )
        )
    if result.kitagawa.bridge_2d is not None and result.kitagawa.top_2d_pocket is not None:
        p2 = result.kitagawa.top_2d_pocket
        findings.append(
            (
                "Top 2D Pocket",
                f"{result.kitagawa.bridge_2d.dimension}: {p2.segment}",
                f"{p2.total_effect_bps:+.1f} bps",
                f"Mix {p2.mix_effect_bps:+.1f} bps | Rate {p2.rate_effect_bps:+.1f} bps",
            )
        )
    if result.vintage is not None and result.vintage.alerts:
        va = result.vintage.alerts[0]
        findings.append(
            (
                "Top Vintage / FPD Alert",
                f"{va.dimension} = {va.segment}",
                f"{va.mob2_3_delta_bps:+.1f} bps / {va.fpd_pos_delta_pp:+.2f} pp",
                f"MOB 2-3 {va.baseline_mob2_3_dpd30_pct:.2f}% -> {va.recent_mob2_3_dpd30_pct:.2f}%; FPD {va.baseline_fpd_pos_pct:.2f}% -> {va.recent_fpd_pos_pct:.2f}%",
            )
        )
    if result.rollrate is not None and result.rollrate.bottlenecks:
        wc = _find_worst_cell(result)
        rb = result.rollrate.bottlenecks[0]
        headline_str = (
            f"Portfolio {wc.base_pos_pct:.2f}% -> {wc.curr_pos_pct:.2f}% ({wc.delta_pos_pp:+.2f} pp)"
            if wc is not None
            else ""
        )
        findings.append(
            (
                "Top Collections Bottleneck",
                f"{result.rollrate.worst_transition} ({rb.dimension}={rb.segment})",
                f"{rb.delta_pos_pp:+.2f} pp",
                f"{rb.base_pos_pct:.2f}% -> {rb.curr_pos_pct:.2f}% ({headline_str})",
            )
        )

    for offset, (cat, drv, imp, ctx) in enumerate(findings):
        r = find_start + 2 + offset
        ws_exec.write_string(r, 0, cat, formats["row_label"])
        ws_exec.write_string(r, 1, drv, formats["text"])
        ws_exec.write_string(r, 2, imp, formats["text"])
        ws_exec.write_string(r, 3, ctx, formats["text"])

    san_start = find_start + 3 + len(findings)
    ws_exec.write_string(san_start, 0, "Data Sanity Warnings & Flags", formats["section"])
    flagged = [c for c in result.sanity.checks if c.status in ("WARN", "FAIL")]
    if flagged:
        for c_i, h in enumerate(["Check ID", "Status", "Title", "Summary"]):
            ws_exec.write_string(san_start + 1, c_i, h, formats["header"])
        ws_exec.set_row(san_start + 1, 24)
        for offset, chk in enumerate(flagged):
            r = san_start + 2 + offset
            ws_exec.write_string(r, 0, chk.check_id, formats["row_label"])
            ws_exec.write_string(r, 1, chk.status, formats[f"status_{chk.status}"])
            ws_exec.write_string(r, 2, chk.title, formats["text"])
            ws_exec.write_string(r, 3, chk.summary, formats["text"])
    else:
        ws_exec.write_string(san_start + 1, 0, "All data integrity checks passed cleanly.", formats["status_PASS"])

    ws_vin.write_string(0, 0, "Same-MOB Vintage & Early Warning Triangle", formats["title"])
    ws_vin.write_string(
        1,
        0,
        f"{result.project_name} | Window up to {result.curr_month}",
        formats["subtitle"],
    )
    ws_vin.freeze_panes(5, 3)

    if result.vintage is not None:
        vin_widths = [18, 12, 14] + [11] * 13
        for col_idx, width in enumerate(vin_widths):
            ws_vin.set_column(col_idx, col_idx, width)

        ws_vin.write_string(3, 0, "Origination Vintage Same-MOB 30+ DPD Matrix", formats["section"])
        vin_headers = ["Origination Month", "Accts", "FPD % (POS)"] + [f"MOB {m}" for m in range(13)]
        for col_idx, h in enumerate(vin_headers):
            ws_vin.write_string(4, col_idx, h, formats["header"])
        ws_vin.set_row(4, 24)

        by_cohort: dict[str, dict[int, Any]] = {}
        for cell in result.vintage.matrix_cells:
            by_cohort.setdefault(cell.origination_month, {})[cell.mob] = cell

        sorted_cohorts = sorted(by_cohort.keys())
        first_vin_row = 5
        for offset, cohort in enumerate(sorted_cohorts):
            r = first_vin_row + offset
            mob_map = by_cohort[cohort]
            earliest_mob = min(mob_map.keys())
            accts = mob_map[earliest_mob].account_count
            fpd_cell = mob_map.get(1)
            ws_vin.write_string(r, 0, cohort, formats["row_label"])
            ws_vin.write_number(r, 1, accts, formats["int"])
            if fpd_cell is not None and fpd_cell.fpd_pos_rate_pct is not None:
                ws_vin.write_number(r, 2, fpd_cell.fpd_pos_rate_pct / 100.0, formats["pct"])
            else:
                ws_vin.write_blank(r, 2, None, formats["pct"])

            for m in range(13):
                c = 3 + m
                m_cell = mob_map.get(m)
                if m_cell is not None:
                    ws_vin.write_number(r, c, m_cell.dpd30_rate_pct / 100.0, formats["pct"])
                else:
                    ws_vin.write_blank(r, c, None, formats["pct"])

        last_vin_row = first_vin_row + max(len(sorted_cohorts) - 1, 0)
        ws_vin.conditional_format(
            first_vin_row,
            3,
            last_vin_row,
            15,
            {
                "type": "3_color_scale",
                "min_color": "#ECFDF5",
                "mid_color": "#FFFFFF",
                "max_color": "#FEE2E2",
                "mid_type": "percentile",
                "mid_value": 50,
            },
        )

        bench_start = last_vin_row + 3
        ws_vin.write_string(
            bench_start,
            0,
            f"Recent ({result.vintage.recent_cohorts_window}) vs. Baseline ({result.vintage.baseline_cohorts_window}) Same-MOB Benchmarks",
            formats["section"],
        )
        bench_headers = ["MOB", "Recent %", "Baseline %", "Delta (bps)", "Recent Accts", "Baseline Accts"]
        for c_i, h in enumerate(bench_headers):
            ws_vin.write_string(bench_start + 1, c_i, h, formats["header"])
        ws_vin.set_row(bench_start + 1, 24)
        for offset, bv in enumerate(result.vintage.benchmark_variances):
            r = bench_start + 2 + offset
            r_ex = r + 1
            ws_vin.write_number(r, 0, bv.mob, formats["int"])
            ws_vin.write_number(r, 1, bv.recent_dpd30_rate_pct / 100.0, formats["pct"])
            ws_vin.write_number(r, 2, bv.baseline_dpd30_rate_pct / 100.0, formats["pct"])
            ws_vin.write_formula(r, 3, f"=(B{r_ex}-C{r_ex})*10000", formats["bps"])
            ws_vin.write_number(r, 4, bv.recent_accounts, formats["int"])
            ws_vin.write_number(r, 5, bv.baseline_accounts, formats["int"])

        alert_start = bench_start + 3 + len(result.vintage.benchmark_variances)
        ws_vin.write_string(alert_start, 0, "Top Deteriorating Segment Alerts", formats["section"])
        alert_headers = [
            "Dimension",
            "Segment",
            "Baseline MOB 2-3 %",
            "Recent MOB 2-3 %",
            "MOB 2-3 Delta (bps)",
            "Baseline FPD %",
            "Recent FPD %",
            "FPD Delta (pp)",
            "Recent Accts",
        ]
        for c_i, h in enumerate(alert_headers):
            ws_vin.write_string(alert_start + 1, c_i, h, formats["header"])
        ws_vin.set_row(alert_start + 1, 24)
        for offset, alert in enumerate(result.vintage.alerts[:15]):
            r = alert_start + 2 + offset
            r_ex = r + 1
            ws_vin.write_string(r, 0, alert.dimension, formats["row_label"])
            ws_vin.write_string(r, 1, alert.segment, formats["text"])
            ws_vin.write_number(r, 2, alert.baseline_mob2_3_dpd30_pct / 100.0, formats["pct"])
            ws_vin.write_number(r, 3, alert.recent_mob2_3_dpd30_pct / 100.0, formats["pct"])
            ws_vin.write_formula(r, 4, f"=(D{r_ex}-C{r_ex})*10000", formats["bps_bold"])
            ws_vin.write_number(r, 5, alert.baseline_fpd_pos_pct / 100.0, formats["pct"])
            ws_vin.write_number(r, 6, alert.recent_fpd_pos_pct / 100.0, formats["pct"])
            ws_vin.write_formula(r, 7, f"=(G{r_ex}-F{r_ex})*100", formats["pp"])
            ws_vin.write_number(r, 8, alert.recent_accounts, formats["int"])
    else:
        ws_vin.set_column(0, 0, 72)
        ws_vin.write_string(
            3,
            0,
            "Vintage Triangle requires loan_tape mode and is skipped in pre_aggregated mode.",
            formats["subtitle"],
        )

    ws_roll.write_string(0, 0, "Collections Roll-Rate Transition Matrices", formats["title"])
    ws_roll.write_string(
        1,
        0,
        f"{result.project_name} | {result.base_month} vs. {result.curr_month}",
        formats["subtitle"],
    )
    ws_roll.freeze_panes(4, 0)

    if result.rollrate is not None:
        for col_idx in range(20):
            ws_roll.set_column(col_idx, col_idx, 14 if col_idx not in (0, 7, 14) else 16)

        pos_curr = {(c.from_bucket, c.to_bucket): c.curr_pos_pct / 100.0 for c in result.rollrate.cells}
        pos_base = {(c.from_bucket, c.to_bucket): c.base_pos_pct / 100.0 for c in result.rollrate.cells}
        acct_curr = {(c.from_bucket, c.to_bucket): c.curr_acct_pct / 100.0 for c in result.rollrate.cells}
        acct_base = {(c.from_bucket, c.to_bucket): c.base_acct_pct / 100.0 for c in result.rollrate.cells}

        pos_curr_r0, pos_curr_r1 = _write_5x5_matrix(
            ws_roll, 3, 0, f"POS-Weighted Current ({result.curr_month})", pos_curr, formats["pct"], formats
        )
        _write_5x5_matrix(
            ws_roll, 3, 7, f"POS-Weighted Base ({result.base_month})", pos_base, formats["pct"], formats
        )
        pos_delta_grid: dict[tuple[str, str], float | str] = {}
        for r_off, fb in enumerate(BUCKET_ORDER):
            r_ex = pos_curr_r0 + r_off + 1
            for c_off, tb in enumerate(BUCKET_ORDER):
                c_curr = _col_letter(1 + c_off)
                c_base = _col_letter(8 + c_off)
                pos_delta_grid[(fb, tb)] = f"=({c_curr}{r_ex}-{c_base}{r_ex})*100"
        pos_del_r0, _pos_del_r1 = _write_5x5_matrix(
            ws_roll, 3, 14, "POS-Weighted MoM Delta (pp)", pos_delta_grid, formats["pp"], formats
        )
        _apply_rollrate_delta_cf(ws_roll, pos_del_r0, 15, formats)

        acct_start = pos_curr_r1 + 3
        acct_curr_r0, acct_curr_r1 = _write_5x5_matrix(
            ws_roll, acct_start, 0, f"Account-Weighted Current ({result.curr_month})", acct_curr, formats["pct"], formats
        )
        _write_5x5_matrix(
            ws_roll, acct_start, 7, f"Account-Weighted Base ({result.base_month})", acct_base, formats["pct"], formats
        )
        acct_delta_grid: dict[tuple[str, str], float | str] = {}
        for r_off, fb in enumerate(BUCKET_ORDER):
            r_ex = acct_curr_r0 + r_off + 1
            for c_off, tb in enumerate(BUCKET_ORDER):
                c_curr = _col_letter(1 + c_off)
                c_base = _col_letter(8 + c_off)
                acct_delta_grid[(fb, tb)] = f"=({c_curr}{r_ex}-{c_base}{r_ex})*100"
        acct_del_r0, _acct_del_r1 = _write_5x5_matrix(
            ws_roll, acct_start, 14, "Account-Weighted MoM Delta (pp)", acct_delta_grid, formats["pp"], formats
        )
        _apply_rollrate_delta_cf(ws_roll, acct_del_r0, 15, formats)

        bot_start = acct_curr_r1 + 3
        ws_roll.write_string(
            bot_start,
            0,
            f"Top Collections Bottleneck Drill-Down ({result.rollrate.worst_transition})",
            formats["section"],
        )
        bot_headers = [
            "Dimension",
            "Segment",
            "Transition",
            "Base Roll %",
            "Curr Roll %",
            "Delta (pp)",
            "Base Acct %",
            "Curr Acct %",
            "Base Open Accts",
            "Curr Open Accts",
            "Curr Rolled POS",
        ]
        for c_i, h in enumerate(bot_headers):
            ws_roll.write_string(bot_start + 1, c_i, h, formats["header"])
        ws_roll.set_row(bot_start + 1, 24)
        for offset, b in enumerate(result.rollrate.bottlenecks[:20]):
            r = bot_start + 2 + offset
            r_ex = r + 1
            ws_roll.write_string(r, 0, b.dimension, formats["row_label"])
            ws_roll.write_string(r, 1, b.segment, formats["text"])
            ws_roll.write_string(r, 2, b.transition, formats["text"])
            ws_roll.write_number(r, 3, b.base_pos_pct / 100.0, formats["pct"])
            ws_roll.write_number(r, 4, b.curr_pos_pct / 100.0, formats["pct"])
            ws_roll.write_formula(r, 5, f"=(E{r_ex}-D{r_ex})*100", formats["pp"])
            ws_roll.write_number(r, 6, b.base_acct_pct / 100.0, formats["pct"])
            ws_roll.write_number(r, 7, b.curr_acct_pct / 100.0, formats["pct"])
            ws_roll.write_number(r, 8, b.base_opening_accounts, formats["int"])
            ws_roll.write_number(r, 9, b.curr_opening_accounts, formats["int"])
            ws_roll.write_number(r, 10, b.curr_rolled_pos, formats["int"])
    else:
        ws_roll.set_column(0, 0, 72)
        ws_roll.write_string(
            3,
            0,
            "Roll-Rate Matrix requires loan_tape mode and is skipped in pre_aggregated mode.",
            formats["subtitle"],
        )

    ws_san.write_string(0, 0, "Data Sanity & Integrity Audit", formats["title"])
    ws_san.write_string(
        1,
        0,
        f"{result.project_name} | Overall Status: {result.sanity.overall_status} | SQL Verification Pack: verification_queries_{result.curr_month}.sql",
        formats["subtitle"],
    )
    ws_san.freeze_panes(4, 0)
    for col_idx, width in enumerate([26, 30, 14, 78]):
        ws_san.set_column(col_idx, col_idx, width)

    for c_i, h in enumerate(["Check ID", "Title", "Status", "Summary"]):
        ws_san.write_string(3, c_i, h, formats["header"])
    ws_san.set_row(3, 24)
    for offset, chk in enumerate(result.sanity.checks):
        r = 4 + offset
        ws_san.write_string(r, 0, chk.check_id, formats["row_label"])
        ws_san.write_string(r, 1, chk.title, formats["text"])
        ws_san.write_string(r, 2, chk.status, formats[f"status_{chk.status}"])
        ws_san.write_string(r, 3, chk.summary, formats["text"])

    null_chk = next((c for c in result.sanity.checks if c.check_id == "dimension_null_spike"), None)
    spikes = null_chk.details.get("spikes", []) if null_chk else []
    if spikes:
        sp_row = 4 + len(result.sanity.checks) + 2
        ws_san.write_string(sp_row, 0, "Dimension NULL Spike Breakdown", formats["section"])
        sp_headers = ["Dimension", "Offending Segment", "Base NULL %", "Curr NULL %", "Delta (pp)", "Curr NULL Rows"]
        for c_i, h in enumerate(sp_headers):
            ws_san.write_string(sp_row + 1, c_i, h, formats["header"])
        ws_san.set_row(sp_row + 1, 24)
        for col_idx, width in enumerate([26, 22, 14, 14, 14, 16]):
            if col_idx >= 4:
                ws_san.set_column(col_idx, col_idx, width)
        for offset, sp in enumerate(spikes):
            r = sp_row + 2 + offset
            ws_san.write_string(r, 0, str(sp.get("dimension", "")), formats["row_label"])
            ws_san.write_string(r, 1, str(sp.get("offending_segment", "")), formats["text"])
            ws_san.write_number(r, 2, float(sp.get("base_null_pct", 0.0)) / 100.0, formats["pct"])
            ws_san.write_number(r, 3, float(sp.get("curr_null_pct", 0.0)) / 100.0, formats["pct"])
            ws_san.write_number(r, 4, float(sp.get("delta_pp", 0.0)), formats["pp"])
            ws_san.write_number(r, 5, int(sp.get("curr_null_rows", 0)), formats["int"])

    wb.close()
    return file_path
