from __future__ import annotations

from jinja2 import Environment

from engine.orchestrator import DiagnosticResult
from engine.rollrate import RollRateCell


def _fmt_inr_cr(amount: float) -> str:
    return f"INR {amount / 1e7:,.2f} Cr"


def _fmt_pct_share(part: float, total: float) -> str:
    if abs(total) < 1e-12:
        return "0.0%"
    return f"{(part / total) * 100.0:.1f}%"


def _fmt_bps_move(delta: float) -> str:
    if delta >= 0.0:
        return f"rose **+{delta:.1f} bps**"
    return f"fell **{abs(delta):.1f} bps**"


def _fmt_pp_move(delta: float) -> str:
    if delta >= 0.0:
        return f"rose **+{delta:.2f} pp**"
    return f"fell **{abs(delta):.2f} pp**"


def _find_worst_transition_cell(result: DiagnosticResult) -> RollRateCell | None:
    if result.rollrate is None:
        return None
    parts = [p.strip() for p in result.rollrate.worst_transition.split("->")]
    if len(parts) == 2:
        from_b, to_b = parts
        for cell in result.rollrate.cells:
            if cell.from_bucket == from_b and cell.to_bucket == to_b:
                return cell
    return result.rollrate.headline_transitions.get("forward_roll_1_30_to_31_60")


_ENV = Environment(trim_blocks=True, lstrip_blocks=True)

_CRO_TEMPLATE = _ENV.from_string(
    """# Executive Portfolio Diagnostic Brief: {{ res.project_name }}

**KPI:** {{ res.kpi_name }}
**Comparison Window:** {{ res.base_month }} vs. {{ res.curr_month }}
**Source Mode:** `{{ res.source_mode }}` | **Execution Time:** {{ "%.1f"|format(res.execution_time_ms) }} ms

---

## 1. Headline Movement & Reconciliation
- **Portfolio KPI:** {{ "%.4f"|format(k.base_rate_pct) }}% -> **{{ "%.4f"|format(k.curr_rate_pct) }}%** (**{{ "%+.2f"|format(k.headline_delta_bps) }} bps**)
- **Portfolio Exposure (POS):** {{ fmt_cr(k.base_exposure) }} ({{ "{:,.0f}".format(k.base_exposure) }}) -> **{{ fmt_cr(k.curr_exposure) }}** ({{ "{:,.0f}".format(k.curr_exposure) }})
- **Kitagawa Reconciliation Residual:** {{ "%.2f"|format(k.max_reconciliation_residual_bps) }} bps (exact `{{ "%.3e"|format(k.max_reconciliation_residual_bps) }}` bps across all 1D/2D bridges)

## 2. Mix vs. Rate Diagnosis
{% if lead_bridge %}
- **Primary Ranked Dimension (`{{ lead_bridge.dimension }}`):**
  - **Mix Effect:** **{{ "%+.2f"|format(lead_bridge.total_mix_bps) }} bps** ({{ fmt_share(lead_bridge.total_mix_bps, k.headline_delta_bps) }} of headline delta)
  - **Rate Effect:** **{{ "%+.2f"|format(lead_bridge.total_rate_bps) }} bps** ({{ fmt_share(lead_bridge.total_rate_bps, k.headline_delta_bps) }} of headline delta)
{% endif %}
{% if k.top_mix_driver %}
- **#1 Mix Driver:** `{{ k.top_mix_driver.dimension }} = {{ k.top_mix_driver.segment }}` contributing **{{ "%+.2f"|format(k.top_mix_driver.effect_bps) }} bps** (POS share {{ "%.2f"|format(k.top_mix_driver.base_share_pct) }}% -> {{ "%.2f"|format(k.top_mix_driver.curr_share_pct) }}%; segment rate {{ "%.2f"|format(k.top_mix_driver.base_rate_pct) }}% -> {{ "%.2f"|format(k.top_mix_driver.curr_rate_pct) }}%)
{% endif %}
{% if k.top_rate_driver %}
- **#1 Rate Driver:** `{{ k.top_rate_driver.dimension }} = {{ k.top_rate_driver.segment }}` contributing **{{ "%+.2f"|format(k.top_rate_driver.effect_bps) }} bps** (POS share {{ "%.2f"|format(k.top_rate_driver.base_share_pct) }}% -> {{ "%.2f"|format(k.top_rate_driver.curr_share_pct) }}%; segment rate {{ "%.2f"|format(k.top_rate_driver.base_rate_pct) }}% -> {{ "%.2f"|format(k.top_rate_driver.curr_rate_pct) }}%)
{% endif %}

## 3. Granular 2D Pocket
{% if k.bridge_2d and k.top_2d_pocket %}
- **Cross-Cut (`{{ k.bridge_2d.dimension }}`):** Top pocket **`{{ k.top_2d_pocket.segment }}`** drove **{{ "%+.2f"|format(k.top_2d_pocket.total_effect_bps) }} bps** (Mix {{ "%+.2f"|format(k.top_2d_pocket.mix_effect_bps) }} bps, Rate {{ "%+.2f"|format(k.top_2d_pocket.rate_effect_bps) }} bps; share {{ "%.2f"|format(k.top_2d_pocket.base_share_pct) }}% -> {{ "%.2f"|format(k.top_2d_pocket.curr_share_pct) }}%; rate {{ "%.2f"|format(k.top_2d_pocket.base_rate_pct) }}% -> {{ "%.2f"|format(k.top_2d_pocket.curr_rate_pct) }}%).
{% elif res.source_mode == "pre_aggregated" %}
- *Skipped in `pre_aggregated` mode (requires loan-level tape for 2D cross-cuts).*
{% else %}
- No granular 2D pocket available.
{% endif %}

## 4. Same-MOB Vintage & FPD Early Warning
{% if res.vintage %}
{% if res.vintage.alerts %}
{% for alert in res.vintage.alerts[:3] %}
- **`{{ alert.dimension }} = {{ alert.segment }}`:** MOB 2-3 `30+ DPD` {{ fmt_bps_move(alert.mob2_3_delta_bps) }} ({{ "%.2f"|format(alert.baseline_mob2_3_dpd30_pct) }}% -> {{ "%.2f"|format(alert.recent_mob2_3_dpd30_pct) }}%); FPD (`MOB 1` bounce) {{ fmt_pp_move(alert.fpd_pos_delta_pp) }} ({{ "%.2f"|format(alert.baseline_fpd_pos_pct) }}% -> {{ "%.2f"|format(alert.recent_fpd_pos_pct) }}%) across {{ "{:,}".format(alert.recent_accounts) }} recent observations (`{{ alert.recent_cohorts_window }}` vs `{{ alert.baseline_cohorts_window }}`).
{% endfor %}
{% else %}
- No material same-MOB or FPD cohort deterioration alerts detected.
{% endif %}
{% else %}
- *Skipped in `pre_aggregated` mode (requires loan-level cohort tracking).*
{% endif %}

## 5. Collections Flow Bottleneck
{% if res.rollrate %}
{% set cure1 = res.rollrate.headline_transitions["cure_1_30_to_current"] %}
- **Worst Deteriorating Transition:** **`{{ res.rollrate.worst_transition }}`**{% if worst_cell %} (Portfolio POS-weighted: {{ "%.2f"|format(worst_cell.base_pos_pct) }}% -> {{ "%.2f"|format(worst_cell.curr_pos_pct) }}%, **{{ "%+.2f"|format(worst_cell.delta_pos_pp) }} pp**; `1-30 -> Current` cure rate: {{ "%.2f"|format(cure1.base_pos_pct) }}% -> {{ "%.2f"|format(cure1.curr_pos_pct) }}%, {{ "%+.2f"|format(cure1.delta_pos_pp) }} pp){% endif %}.
{% for b in res.rollrate.bottlenecks[:5] %}
  - `{{ b.dimension }} = {{ b.segment }}`: {{ "%.2f"|format(b.base_pos_pct) }}% -> {{ "%.2f"|format(b.curr_pos_pct) }}% (**{{ "%+.2f"|format(b.delta_pos_pp) }} pp**, {{ "{:,}".format(b.curr_opening_accounts) }} opening accounts)
{% endfor %}
{% else %}
- *Skipped in `pre_aggregated` mode (requires loan-level transition history).*
{% endif %}

## 6. Data Sanity Caveats
{% if flagged_checks %}
**Overall Sanity Status:** `{{ res.sanity.overall_status }}` — review before client presentation:
{% for chk in flagged_checks %}
- **[{{ chk.status }}] {{ chk.title }}:** {{ chk.summary }}
{% endfor %}
{% else %}
- **Overall Sanity Status:** `{{ res.sanity.overall_status }}` — all data integrity checks passed cleanly.
{% endif %}
"""
)


def render_cro_narrative(result: DiagnosticResult) -> str:
    lead_bridge = result.kitagawa.bridges_1d[0] if result.kitagawa.bridges_1d else None
    flagged_checks = [c for c in result.sanity.checks if c.status in ("WARN", "FAIL")]
    worst_cell = _find_worst_transition_cell(result)
    return _CRO_TEMPLATE.render(
        res=result,
        k=result.kitagawa,
        lead_bridge=lead_bridge,
        worst_cell=worst_cell,
        flagged_checks=flagged_checks,
        fmt_cr=_fmt_inr_cr,
        fmt_share=_fmt_pct_share,
        fmt_bps_move=_fmt_bps_move,
        fmt_pp_move=_fmt_pp_move,
    ).strip() + "\n"
