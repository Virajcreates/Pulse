from __future__ import annotations

from engine.orchestrator import run_full_diagnosis


def test_all_four_planted_anomalies_and_latency() -> None:
    result = run_full_diagnosis("configs/nbfc_demo.yaml", "2026-08-01", "2026-09-01")

    assert result.execution_time_ms < 2000.0
    assert result.kitagawa.max_reconciliation_residual_bps < 1e-9

    partner_bridge = next(
        b for b in result.kitagawa.bridges_1d if b.dimension == "sourcing_partner"
    )
    top_partner_mix = max(partner_bridge.segments, key=lambda s: s.mix_effect_bps)
    assert top_partner_mix.segment == "Partner_C"
    assert top_partner_mix.mix_effect_bps > 25.0
    assert result.kitagawa.top_mix_driver is not None
    assert result.kitagawa.top_mix_driver.segment == "Partner_C"

    assert result.vintage is not None
    assert len(result.vintage.alerts) > 0
    top_alert = result.vintage.alerts[0]
    assert top_alert.dimension == "ticket_band"
    assert top_alert.segment == "25k-75k"
    assert top_alert.mob2_3_delta_bps >= 150.0
    assert top_alert.fpd_pos_delta_pp >= 6.0

    assert result.rollrate is not None
    assert result.rollrate.worst_transition == "1-30 -> 31-60"
    state_bottlenecks = [
        b.segment for b in result.rollrate.bottlenecks if b.dimension == "state"
    ]
    assert "UP" in state_bottlenecks[:3]
    assert "RJ" in state_bottlenecks[:4]

    assert result.sanity.overall_status == "FAIL"
    checks = {c.check_id: c for c in result.sanity.checks}
    assert checks["dimension_null_spike"].status == "WARN"
    spikes = checks["dimension_null_spike"].details["spikes"]
    assert any(
        s["dimension"] == "cibil_band" and s["offending_segment"] == "Partner_B"
        for s in spikes
    )
    assert checks["impossible_dpd_jump"].status == "FAIL"
    assert checks["impossible_dpd_jump"].details["jump_count"] == 15
