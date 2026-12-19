from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import yaml

from engine.orchestrator import run_full_diagnosis
from engine.schema import load_config
from engine.sql_receipts import generate_zero_pii_extract_sql


def test_pre_aggregated_mode_matches_loan_tape_kitagawa_exactly(tmp_path: Path) -> None:
    cfg = load_config("configs/nbfc_demo.yaml")
    loan_tape_result = run_full_diagnosis("configs/nbfc_demo.yaml", "2026-08-01", "2026-09-01")

    extract_sql = generate_zero_pii_extract_sql(cfg, "2026-08-01", "2026-09-01", "duckdb")
    parquet_path = Path("data/nbfc_loan_snapshots.parquet").resolve()

    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE SCHEMA dbo")
        con.execute(
            f"CREATE VIEW dbo.nbfc_loan_snapshots AS SELECT * FROM read_parquet('{parquet_path.as_posix()}')"
        )
        rel = con.execute(extract_sql)
        cols = [desc[0] for desc in rel.description]
        rows = rel.fetchall()
    finally:
        con.close()

    csv_path = tmp_path / "zero_pii_agg.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(cols)
        writer.writerows(rows)

    pre_agg_cfg = {
        "project_name": "NBFC_Zero_PII_Aggregated",
        "target_sql_dialect": "tsql",
        "source": {
            "mode": "pre_aggregated",
            "path": str(csv_path),
            "client_table": "dbo.zero_pii_agg",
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
                "name": "30+ DPD Rate (POS-Weighted)",
                "numerator_expr": "kpi_numerator",
                "denominator_expr": "kpi_denominator",
            }
        },
        "dimensions": [{"name": d.name, "column": d.name} for d in cfg.dimensions],
        "thresholds": {
            "min_pos_share_pct": cfg.thresholds.min_pos_share_pct,
            "materiality_bps": cfg.thresholds.materiality_bps,
            "exposure_jump_pct": cfg.thresholds.exposure_jump_pct,
            "null_spike_pp": cfg.thresholds.null_spike_pp,
        },
    }
    pre_cfg_path = tmp_path / "pre_agg.yaml"
    pre_cfg_path.write_text(yaml.safe_dump(pre_agg_cfg), encoding="utf-8")

    pre_result = run_full_diagnosis(pre_cfg_path, "2026-08-01", "2026-09-01")
    assert pre_result.vintage is None
    assert pre_result.rollrate is None
    assert pre_result.kitagawa.bridge_2d is None

    tape_bridges = {b.dimension: b for b in loan_tape_result.kitagawa.bridges_1d}
    pre_bridges = {b.dimension: b for b in pre_result.kitagawa.bridges_1d}
    assert set(tape_bridges.keys()) == set(pre_bridges.keys())

    for dim_name, b_tape in tape_bridges.items():
        b_pre = pre_bridges[dim_name]
        assert abs(b_pre.headline_delta_bps - b_tape.headline_delta_bps) < 1e-6
        assert abs(b_pre.total_mix_bps - b_tape.total_mix_bps) < 1e-6
        assert abs(b_pre.total_rate_bps - b_tape.total_rate_bps) < 1e-6

        tape_segs = {s.segment: s for s in b_tape.segments}
        pre_segs = {s.segment: s for s in b_pre.segments}
        assert set(tape_segs.keys()) == set(pre_segs.keys())
        for seg_name, s_tape in tape_segs.items():
            s_pre = pre_segs[seg_name]
            assert abs(s_pre.mix_effect_bps - s_tape.mix_effect_bps) < 1e-6
            assert abs(s_pre.rate_effect_bps - s_tape.rate_effect_bps) < 1e-6
            assert abs(s_pre.total_effect_bps - s_tape.total_effect_bps) < 1e-6
