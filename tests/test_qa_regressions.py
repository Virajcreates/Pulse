from __future__ import annotations

import pytest

from engine.narrative import render_cro_narrative
from engine.orchestrator import run_full_diagnosis


def test_missing_snapshot_months_fail_fast_with_available_range() -> None:
    with pytest.raises(ValueError) as exc_info:
        run_full_diagnosis("configs/nbfc_demo.yaml", "2024-01-01", "2024-02-01")
    msg = str(exc_info.value)
    assert "2024-01-01" in msg
    assert "2024-02-01" in msg
    assert "2025-04-01 to 2026-09-01" in msg
    assert "18 months" in msg


def test_identical_snapshot_months_fail_fast() -> None:
    with pytest.raises(ValueError) as exc_info:
        run_full_diagnosis("configs/nbfc_demo.yaml", "2026-08-01", "2026-08-01")
    assert "2025-04-01 to 2026-09-01" in str(exc_info.value)


def test_quiet_month_narrative_rollrate_lookup_and_directional_wording() -> None:
    res = run_full_diagnosis("configs/nbfc_demo.yaml", "2026-06-01", "2026-07-01")
    md = render_cro_narrative(res)

    assert "rose -" not in md
    assert "fell -" not in md
    assert "\n\n\n" not in md

    assert res.rollrate is not None
    assert res.rollrate.worst_transition == "61-90 -> 90+"
    section5 = md.split("## 5. Collections Flow Bottleneck")[1].split("## 6. Data Sanity Caveats")[0]
    assert "61-90 -> 90+" in section5
    assert "47.71% -> 53.93%" in section5
    assert "12.99%" not in section5
