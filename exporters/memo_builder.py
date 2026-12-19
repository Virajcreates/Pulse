from __future__ import annotations

import html
from pathlib import Path

from engine.orchestrator import DiagnosticResult
from engine.rollrate import RollRateCell


def _resolve_html_file(out_path: str | Path, default_filename: str) -> Path:
    path = Path(out_path)
    if path.suffix.lower() == ".html":
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    path.mkdir(parents=True, exist_ok=True)
    return path / default_filename


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _fmt_inr_cr(amount: float) -> str:
    return f"INR {amount / 1e7:,.2f} Cr"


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


def _build_kitagawa_svg(result: DiagnosticResult) -> str:
    if not result.kitagawa.bridges_1d:
        return ""
    bridge = result.kitagawa.bridges_1d[0]
    segs = bridge.segments[:10]
    if not segs:
        return ""

    max_abs = max(
        max(abs(s.mix_effect_bps), abs(s.rate_effect_bps), abs(s.total_effect_bps), 1.0)
        for s in segs
    )
    width = 760
    left_label_w = 155
    right_val_w = 135
    plot_w = width - left_label_w - right_val_w
    zero_x = left_label_w + plot_w / 2.0
    half_w = plot_w / 2.0
    row_h = 34
    top_pad = 36
    bottom_pad = 24
    height = top_pad + len(segs) * row_h + bottom_pad

    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Kitagawa Mix vs Rate Chart">',
        '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF" rx="6" />',
        f'<line x1="{zero_x:.1f}" y1="{top_pad - 6}" x2="{zero_x:.1f}" y2="{height - bottom_pad}" stroke="#94A3B8" stroke-width="1.2" stroke-dasharray="3,3" />',
        f'<text x="{left_label_w}" y="20" font-size="11" font-weight="600" fill="#1E293B">Segment ({_esc(bridge.dimension)})</text>',
        f'<rect x="{width - 250}" y="10" width="10" height="10" fill="#1E293B" rx="2" />',
        f'<text x="{width - 236}" y="19" font-size="11" fill="#334155">Mix bps</text>',
        f'<rect x="{width - 175}" y="10" width="10" height="10" fill="#2563EB" rx="2" />',
        f'<text x="{width - 161}" y="19" font-size="11" fill="#334155">Rate bps</text>',
    ]

    for idx, seg in enumerate(segs):
        y0 = top_pad + idx * row_h
        mix_w = (abs(seg.mix_effect_bps) / max_abs) * (half_w * 0.90)
        mix_x = zero_x if seg.mix_effect_bps >= 0 else zero_x - mix_w
        rate_w = (abs(seg.rate_effect_bps) / max_abs) * (half_w * 0.90)
        rate_x = zero_x if seg.rate_effect_bps >= 0 else zero_x - rate_w

        label = seg.segment if len(seg.segment) <= 20 else seg.segment[:18] + ".."
        parts.append(
            f'<text x="{left_label_w - 10}" y="{y0 + 18}" text-anchor="end" font-size="11" font-weight="600" fill="#0F172A">{_esc(label)}</text>'
        )
        parts.append(
            f'<rect x="{mix_x:.1f}" y="{y0 + 4}" width="{max(mix_w, 1.5):.1f}" height="10" fill="#1E293B" rx="2" />'
        )
        parts.append(
            f'<rect x="{rate_x:.1f}" y="{y0 + 16}" width="{max(rate_w, 1.5):.1f}" height="10" fill="#2563EB" rx="2" />'
        )
        parts.append(
            f'<text x="{width - 8}" y="{y0 + 18}" text-anchor="end" font-size="11" font-variant-numeric="tabular-nums" fill="#334155">'
            f'M {seg.mix_effect_bps:+.1f} | R {seg.rate_effect_bps:+.1f}</text>'
        )
        parts.append(
            f'<line x1="0" y1="{y0 + row_h}" x2="{width}" y2="{y0 + row_h}" stroke="#F1F5F9" stroke-width="1" />'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _build_vintage_svg(result: DiagnosticResult) -> str:
    if result.vintage is None or not result.vintage.benchmark_variances:
        return ""
    bvs = result.vintage.benchmark_variances
    max_rate = max(
        max(b.recent_dpd30_rate_pct, b.baseline_dpd30_rate_pct, 0.5)
        for b in bvs
    )
    width = 760
    row_h = 34
    top_pad = 32
    height = top_pad + len(bvs) * row_h + 12
    bar_left = 100
    bar_max_w = 480

    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Same-MOB Vintage Benchmark Comparison">',
        '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF" rx="6" />',
        f'<rect x="{width - 250}" y="8" width="10" height="10" fill="#94A3B8" rx="2" />',
        f'<text x="{width - 236}" y="17" font-size="11" fill="#334155">Baseline 30+ DPD %</text>',
        f'<rect x="{width - 125}" y="8" width="10" height="10" fill="#DC2626" rx="2" />',
        f'<text x="{width - 111}" y="17" font-size="11" fill="#334155">Recent 30+ DPD %</text>',
    ]
    for idx, b in enumerate(bvs):
        y0 = top_pad + idx * row_h
        base_w = (b.baseline_dpd30_rate_pct / max_rate) * bar_max_w
        rec_w = (b.recent_dpd30_rate_pct / max_rate) * bar_max_w
        parts.append(
            f'<text x="88" y="{y0 + 18}" text-anchor="end" font-size="11" font-weight="600" fill="#0F172A">MOB {b.mob}</text>'
        )
        parts.append(
            f'<rect x="{bar_left}" y="{y0 + 4}" width="{max(base_w, 2.0):.1f}" height="10" fill="#94A3B8" rx="2" />'
        )
        parts.append(
            f'<rect x="{bar_left}" y="{y0 + 16}" width="{max(rec_w, 2.0):.1f}" height="10" fill="#DC2626" rx="2" />'
        )
        parts.append(
            f'<text x="{width - 8}" y="{y0 + 18}" text-anchor="end" font-size="11" font-variant-numeric="tabular-nums" fill="#334155">'
            f'{b.baseline_dpd30_rate_pct:.2f}% -&gt; {b.recent_dpd30_rate_pct:.2f}% ({b.delta_bps:+.1f} bps)</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def build_html_memo(result: DiagnosticResult, out_path: str | Path) -> Path:
    file_path = _resolve_html_file(out_path, f"diagnostic_memo_{result.curr_month}.html")
    k = result.kitagawa
    lead = k.bridges_1d[0] if k.bridges_1d else None

    status = result.sanity.overall_status
    badge_bg = {"PASS": "#ECFDF5", "WARN": "#FEF3C7", "FAIL": "#FEE2E2"}.get(status, "#F1F5F9")
    badge_fg = {"PASS": "#065F46", "WARN": "#92400E", "FAIL": "#991B1B"}.get(status, "#334155")

    kit_svg = _build_kitagawa_svg(result)
    vin_svg = _build_vintage_svg(result)

    kit_rows_html = ""
    if lead is not None:
        rows = []
        for seg in lead.segments:
            rows.append(
                f"<tr>"
                f"<td class='seg'>{_esc(seg.segment)}</td>"
                f"<td class='num'>{_fmt_inr_cr(seg.base_exposure)}</td>"
                f"<td class='num'>{_fmt_inr_cr(seg.curr_exposure)}</td>"
                f"<td class='num'>{seg.base_share_pct:.2f}%</td>"
                f"<td class='num'>{seg.curr_share_pct:.2f}%</td>"
                f"<td class='num'>{seg.base_rate_pct:.2f}%</td>"
                f"<td class='num'>{seg.curr_rate_pct:.2f}%</td>"
                f"<td class='num'>{seg.mix_effect_bps:+.1f}</td>"
                f"<td class='num'>{seg.rate_effect_bps:+.1f}</td>"
                f"<td class='num bold'>{seg.total_effect_bps:+.1f}</td>"
                f"</tr>"
            )
        rows.append(
            f"<tr class='total-row'>"
            f"<td>Total ({_esc(lead.dimension)})</td>"
            f"<td class='num'>{_fmt_inr_cr(lead.base_exposure)}</td>"
            f"<td class='num'>{_fmt_inr_cr(lead.curr_exposure)}</td>"
            f"<td class='num'>100.00%</td>"
            f"<td class='num'>100.00%</td>"
            f"<td class='num'>{lead.base_rate_pct:.2f}%</td>"
            f"<td class='num'>{lead.curr_rate_pct:.2f}%</td>"
            f"<td class='num'>{lead.total_mix_bps:+.1f}</td>"
            f"<td class='num'>{lead.total_rate_bps:+.1f}</td>"
            f"<td class='num bold'>{lead.headline_delta_bps:+.1f}</td>"
            f"</tr>"
        )
        kit_rows_html = "\n".join(rows)

    pocket_html = "<p class='muted'>No granular 2D pocket available.</p>"
    if k.bridge_2d is not None and k.top_2d_pocket is not None:
        p2 = k.top_2d_pocket
        pocket_html = (
            f"<div class='callout'>"
            f"<strong>Cross-Cut ({_esc(k.bridge_2d.dimension)}):</strong> "
            f"Top pocket <strong>{_esc(p2.segment)}</strong> drove "
            f"<strong>{p2.total_effect_bps:+.1f} bps</strong> "
            f"(Mix {p2.mix_effect_bps:+.1f} bps, Rate {p2.rate_effect_bps:+.1f} bps; "
            f"POS share {p2.base_share_pct:.2f}% -&gt; {p2.curr_share_pct:.2f}%; "
            f"rate {p2.base_rate_pct:.2f}% -&gt; {p2.curr_rate_pct:.2f}%)."
            f"</div>"
        )
    elif result.source_mode == "pre_aggregated":
        pocket_html = "<p class='muted'>Skipped in pre_aggregated mode (requires loan-level tape).</p>"

    vintage_html = "<p class='muted'>Skipped in pre_aggregated mode (requires loan-level tape).</p>"
    if result.vintage is not None:
        if result.vintage.alerts:
            v_rows = []
            for a in result.vintage.alerts[:6]:
                mob_move = f"rose +{a.mob2_3_delta_bps:.1f} bps" if a.mob2_3_delta_bps >= 0 else f"fell {abs(a.mob2_3_delta_bps):.1f} bps"
                fpd_move = f"rose +{a.fpd_pos_delta_pp:.2f} pp" if a.fpd_pos_delta_pp >= 0 else f"fell {abs(a.fpd_pos_delta_pp):.2f} pp"
                v_rows.append(
                    f"<tr>"
                    f"<td class='seg'>{_esc(a.dimension)}</td>"
                    f"<td>{_esc(a.segment)}</td>"
                    f"<td class='num'>{a.baseline_mob2_3_dpd30_pct:.2f}% -&gt; {a.recent_mob2_3_dpd30_pct:.2f}%</td>"
                    f"<td class='num'>{_esc(mob_move)}</td>"
                    f"<td class='num'>{a.baseline_fpd_pos_pct:.2f}% -&gt; {a.recent_fpd_pos_pct:.2f}%</td>"
                    f"<td class='num'>{_esc(fpd_move)}</td>"
                    f"<td class='num'>{a.recent_accounts:,}</td>"
                    f"</tr>"
                )
            vintage_html = (
                f"{vin_svg}"
                f"<table><thead><tr>"
                f"<th>Dimension</th><th>Segment</th><th>MOB 2-3 Rate</th><th>MOB 2-3 Move</th>"
                f"<th>FPD Rate</th><th>FPD Move</th><th>Recent Accts</th>"
                f"</tr></thead><tbody>{''.join(v_rows)}</tbody></table>"
            )
        else:
            vintage_html = f"{vin_svg}<p class='muted'>No material same-MOB or FPD cohort alerts detected.</p>"

    roll_html = "<p class='muted'>Skipped in pre_aggregated mode (requires loan-level tape).</p>"
    if result.rollrate is not None:
        wc = _find_worst_cell(result)
        cure1 = result.rollrate.headline_transitions["cure_1_30_to_current"]
        wc_text = (
            f"{wc.base_pos_pct:.2f}% -&gt; {wc.curr_pos_pct:.2f}% ({wc.delta_pos_pp:+.2f} pp)"
            if wc is not None
            else "N/A"
        )
        r_rows = []
        for b in result.rollrate.bottlenecks[:8]:
            r_rows.append(
                f"<tr>"
                f"<td class='seg'>{_esc(b.dimension)}</td>"
                f"<td>{_esc(b.segment)}</td>"
                f"<td class='num'>{b.base_pos_pct:.2f}%</td>"
                f"<td class='num'>{b.curr_pos_pct:.2f}%</td>"
                f"<td class='num bold'>{b.delta_pos_pp:+.2f} pp</td>"
                f"<td class='num'>{b.curr_opening_accounts:,}</td>"
                f"</tr>"
            )
        roll_html = (
            f"<p><strong>Worst Deteriorating Transition:</strong> {_esc(result.rollrate.worst_transition)} "
            f"(Portfolio POS-weighted: {wc_text}; 1-30 -&gt; Current cure: "
            f"{cure1.base_pos_pct:.2f}% -&gt; {cure1.curr_pos_pct:.2f}%, {cure1.delta_pos_pp:+.2f} pp).</p>"
            f"<table><thead><tr>"
            f"<th>Dimension</th><th>Segment</th><th>Base Roll %</th><th>Curr Roll %</th><th>Delta (pp)</th><th>Open Accts</th>"
            f"</tr></thead><tbody>{''.join(r_rows)}</tbody></table>"
        )

    san_rows = []
    for chk in result.sanity.checks:
        s_bg = {"PASS": "#ECFDF5", "WARN": "#FEF3C7", "FAIL": "#FEE2E2"}.get(chk.status, "#F1F5F9")
        s_fg = {"PASS": "#065F46", "WARN": "#92400E", "FAIL": "#991B1B"}.get(chk.status, "#334155")
        san_rows.append(
            f"<tr>"
            f"<td class='seg'>{_esc(chk.check_id)}</td>"
            f"<td>{_esc(chk.title)}</td>"
            f"<td><span class='badge' style='background:{s_bg};color:{s_fg};'>{_esc(chk.status)}</span></td>"
            f"<td>{_esc(chk.summary)}</td>"
            f"</tr>"
        )

    mix_bps_str = f"{lead.total_mix_bps:+.1f} bps" if lead else "0.0 bps"
    rate_bps_str = f"{lead.total_rate_bps:+.1f} bps" if lead else "0.0 bps"
    mix_sub = (
        f"{_esc(k.top_mix_driver.dimension)} = {_esc(k.top_mix_driver.segment)} ({k.top_mix_driver.effect_bps:+.1f} bps)"
        if k.top_mix_driver
        else "No mix driver"
    )
    rate_sub = (
        f"{_esc(k.top_rate_driver.dimension)} = {_esc(k.top_rate_driver.segment)} ({k.top_rate_driver.effect_bps:+.1f} bps)"
        if k.top_rate_driver
        else "No rate driver"
    )
    lead_narrative = (
        f"Portfolio {_esc(result.kpi_name)} moved from <strong>{k.base_rate_pct:.2f}%</strong> to "
        f"<strong>{k.curr_rate_pct:.2f}%</strong> (<strong>{k.headline_delta_bps:+.2f} bps</strong>) "
        f"across {_fmt_inr_cr(k.base_exposure)} -&gt; {_fmt_inr_cr(k.curr_exposure)}. "
    )
    if lead is not None:
        lead_narrative += (
            f"On the primary ranked dimension (<strong>{_esc(lead.dimension)}</strong>), "
            f"Mix Effect accounted for <strong>{lead.total_mix_bps:+.1f} bps</strong> and "
            f"Rate Effect accounted for <strong>{lead.total_rate_bps:+.1f} bps</strong> "
            f"(reconciliation residual {k.max_reconciliation_residual_bps:.2e} bps)."
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Pulse Diagnostic Memo - {_esc(result.project_name)} ({_esc(result.curr_month)})</title>
<style>
  :root {{
    --navy: #1E293B;
    --ink: #0F172A;
    --muted: #475569;
    --border: #CBD5E1;
    --bg: #F4F6F9;
    --card: #FFFFFF;
    --accent: #2563EB;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 13px;
    line-height: 1.5;
  }}
  .page {{
    max-width: 1040px;
    margin: 0 auto;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 28px 32px;
  }}
  header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    border-bottom: 2px solid var(--navy);
    padding-bottom: 14px;
    margin-bottom: 20px;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .brand-tag {{
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #64748B;
    margin-bottom: 2px;
  }}
  h1 {{ margin: 0 0 4px 0; font-size: 20px; color: var(--ink); }}
  .meta {{ color: var(--muted); font-size: 12px; }}
  .badge {{
    display: inline-block;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.04em;
  }}
  .tiles {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 22px;
  }}
  .tile {{
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 12px 14px;
    background: #FFFFFF;
  }}
  .tile-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 600; }}
  .tile-val {{ font-size: 18px; font-weight: 700; margin: 4px 0; font-variant-numeric: tabular-nums; }}
  .tile-sub {{ font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }}
  section {{ margin-bottom: 22px; break-inside: avoid; }}
  h2 {{
    font-size: 14px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--navy);
    border-bottom: 1px solid var(--border);
    padding-bottom: 5px;
    margin: 0 0 10px 0;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin-top: 8px;
    font-size: 12px;
  }}
  th {{
    background: var(--navy);
    color: #FFFFFF;
    text-align: left;
    padding: 7px 9px;
    font-weight: 600;
    border: 1px solid var(--border);
  }}
  td {{
    padding: 6px 9px;
    border: 1px solid var(--border);
  }}
  td.seg {{ font-weight: 600; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  td.bold {{ font-weight: 700; }}
  tr.total-row {{ background: #F1F5F9; font-weight: 700; }}
  .callout {{
    background: #EFF6FF;
    border-left: 4px solid var(--accent);
    padding: 10px 14px;
    border-radius: 4px;
  }}
  .sanity-box {{
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 12px 14px;
    background: #F8FAFC;
  }}
  .muted {{ color: var(--muted); }}
  @media print {{
    @page {{ size: A4; margin: 12mm; }}
    body {{ padding: 0; background: #FFFFFF; }}
    .page {{ border: none; padding: 0; max-width: 100%; }}
  }}
</style>
</head>
<body>
  <div class="page">
    <header>
      <div class="brand-row">
        <svg viewBox="0 0 32 32" width="34" height="34" role="img" aria-label="Pulse Logo" style="flex-shrink:0;">
          <rect x="0.5" y="0.5" width="31" height="31" rx="7" fill="#0F172A" stroke="rgba(255,255,255,0.12)" stroke-width="1" />
          <path d="M6 20 H10.5 L13.5 13 L16.5 22 L19.5 15.5 H21.5" fill="none" stroke="#F8FAFC" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M21.5 15.5 L25.5 10.5" fill="none" stroke="#10B981" stroke-width="2.2" stroke-linecap="round" />
          <circle cx="25.5" cy="10.5" r="2.2" fill="#10B981" />
        </svg>
        <div>
          <div class="brand-tag">Pulse Risk Diagnostics</div>
          <h1>Portfolio Risk Diagnostic Memo: {_esc(result.project_name)}</h1>
          <div class="meta">
            <strong>KPI:</strong> {_esc(result.kpi_name)} &nbsp;|&nbsp;
            <strong>Window:</strong> {_esc(result.base_month)} -&gt; {_esc(result.curr_month)} &nbsp;|&nbsp;
            <strong>Mode:</strong> {_esc(result.source_mode)} &nbsp;|&nbsp;
            <strong>Runtime:</strong> {result.execution_time_ms:.1f} ms
          </div>
        </div>
      </div>
      <div>
        <span class="badge" style="background:{badge_bg};color:{badge_fg};">SANITY: {_esc(status)}</span>
      </div>
    </header>

    <div class="tiles">
      <div class="tile">
        <div class="tile-label">Headline KPI</div>
        <div class="tile-val">{k.headline_delta_bps:+.2f} bps</div>
        <div class="tile-sub">{k.base_rate_pct:.2f}% -&gt; {k.curr_rate_pct:.2f}% | {_fmt_inr_cr(k.base_exposure)} -&gt; {_fmt_inr_cr(k.curr_exposure)}</div>
      </div>
      <div class="tile">
        <div class="tile-label">Mix Effect</div>
        <div class="tile-val">{_esc(mix_bps_str)}</div>
        <div class="tile-sub">{mix_sub}</div>
      </div>
      <div class="tile">
        <div class="tile-label">Rate Effect</div>
        <div class="tile-val">{_esc(rate_bps_str)}</div>
        <div class="tile-sub">{rate_sub}</div>
      </div>
      <div class="tile">
        <div class="tile-label">Reconciliation Residual</div>
        <div class="tile-val">{k.max_reconciliation_residual_bps:.2e} bps</div>
        <div class="tile-sub">Exact symmetric Kitagawa identity</div>
      </div>
    </div>

    <section>
      <h2>Executive Brief</h2>
      <div class="callout">{lead_narrative}</div>
    </section>

    <section>
      <h2>1. Kitagawa Decomposition ({_esc(lead.dimension if lead else "N/A")})</h2>
      {kit_svg}
      <table>
        <thead>
          <tr>
            <th>Segment</th>
            <th>Base POS</th>
            <th>Curr POS</th>
            <th>Base Share</th>
            <th>Curr Share</th>
            <th>Base Rate</th>
            <th>Curr Rate</th>
            <th>Mix (bps)</th>
            <th>Rate (bps)</th>
            <th>Total (bps)</th>
          </tr>
        </thead>
        <tbody>
          {kit_rows_html}
        </tbody>
      </table>
    </section>

    <section>
      <h2>2. Granular 2D Pocket</h2>
      {pocket_html}
    </section>

    <section>
      <h2>3. Same-MOB Vintage &amp; FPD Early Warning</h2>
      {vintage_html}
    </section>

    <section>
      <h2>4. Collections Flow Bottleneck</h2>
      {roll_html}
    </section>

    <section class="sanity-box">
      <h2>5. Data Sanity Audit &amp; Caveats</h2>
      <table>
        <thead>
          <tr>
            <th>Check ID</th>
            <th>Title</th>
            <th>Status</th>
            <th>Summary</th>
          </tr>
        </thead>
        <tbody>
          {"".join(san_rows)}
        </tbody>
      </table>
    </section>
  </div>
</body>
</html>
"""
    file_path.write_text(html_doc, encoding="utf-8")
    return file_path
