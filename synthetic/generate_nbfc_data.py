from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import typer

REPORT_START_IDX = 3
NUM_CALENDAR_MONTHS = 21
DPD_VALUES = np.array([0, 15, 45, 75, 105], dtype=np.int32)
PARTNERS = ("Partner_A", "Partner_B", "Partner_C", "Direct_Web")
CIBIL_BANDS = ("<650", "650-700", "700-750", "750+")
TICKET_BANDS = ("25k-75k", "75k-2L", "2L-5L")
STATES = ("MH", "KA", "TN", "DL", "GJ", "UP", "RJ", "WB", "TS", "KL")


def _month_dates(start_year: int, start_month: int, count: int) -> list[dt.date]:
    dates: list[dt.date] = []
    year = start_year
    month = start_month
    for _ in range(count):
        dates.append(dt.date(year, month, 1))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return dates


def _compute_amortized_pos(
    principal: np.ndarray,
    tenure: np.ndarray,
    mob: np.ndarray,
    monthly_rate: float = 0.14 / 12.0,
) -> np.ndarray:
    growth_t = np.power(1.0 + monthly_rate, tenure)
    growth_m = np.power(1.0 + monthly_rate, mob)
    pos = principal * (growth_t - growth_m) / (growth_t - 1.0)
    return np.maximum(pos, 1000.0).astype(np.float64)


def _draw_principals(
    rng: np.random.Generator,
    ticket_idx: np.ndarray,
) -> np.ndarray:
    n = ticket_idx.shape[0]
    u = rng.random(n)
    low = np.where(ticket_idx == 0, 25000.0, np.where(ticket_idx == 1, 75000.0, 200000.0))
    high = np.where(ticket_idx == 0, 75000.0, np.where(ticket_idx == 1, 200000.0, 500000.0))
    return (low + u * (high - low)).astype(np.float64)


def generate_nbfc_dataset(
    loans: int = 80000,
    seed: int = 42,
    out: Path = Path("./data/nbfc_loan_snapshots.parquet"),
) -> tuple[int, float]:
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)

    orig_weights = np.array(
        [
            0.15, 0.15, 0.15,
            0.026, 0.026, 0.026, 0.026, 0.026, 0.026, 0.026,
            0.026, 0.026, 0.026, 0.026, 0.026, 0.029, 0.029,
            0.045, 0.045, 0.045, 0.045,
        ],
        dtype=np.float64,
    )
    orig_weights /= orig_weights.sum()
    orig_idx = rng.choice(NUM_CALENDAR_MONTHS, size=loans, p=orig_weights).astype(np.int32)

    partner_idx = rng.choice(4, size=loans, p=[0.35, 0.28, 0.145, 0.225]).astype(np.int8)
    cibil_idx = rng.choice(4, size=loans, p=[0.12, 0.28, 0.36, 0.24]).astype(np.int8)
    ticket_idx = rng.choice(3, size=loans, p=[0.38, 0.40, 0.22]).astype(np.int8)
    state_idx = rng.choice(10, size=loans, p=[0.16, 0.12, 0.11, 0.10, 0.09, 0.12, 0.10, 0.08, 0.07, 0.05]).astype(np.int8)
    tenure = rng.choice(np.array([36, 48], dtype=np.int32), size=loans, p=[0.55, 0.45])
    principal = _draw_principals(rng, ticket_idx)

    is_partner_c = partner_idx == 2
    is_small_recent = (ticket_idx == 0) & np.isin(orig_idx, [17, 18, 19])
    is_up_rj = np.isin(state_idx, [5, 6])

    cibil_bounce_adj = np.array([0.045, 0.015, -0.010, -0.025], dtype=np.float64)[cibil_idx]
    partner_bounce_adj = np.where(is_partner_c, 0.040, 0.0)
    ticket_bounce_base = np.where(ticket_idx == 0, 0.055, np.where(ticket_idx == 1, 0.042, 0.032))
    bounce_prob = np.clip(ticket_bounce_base + cibil_bounce_adj + partner_bounce_adj, 0.01, 0.45)
    bounce_prob = np.where(is_small_recent, bounce_prob + 0.070, bounce_prob)
    first_emi_bounce = (rng.random(loans) < bounce_prob).astype(np.int8)

    cibil_risk_mult = np.array([1.35, 1.10, 0.90, 0.72], dtype=np.float64)[cibil_idx]
    base_p01 = np.where(is_partner_c, 0.043, 0.0235) * cibil_risk_mult
    base_p10 = np.where(is_partner_c, 0.44, 0.58)
    base_p12 = np.where(is_partner_c, 0.22, 0.14)
    base_p20 = np.where(is_partner_c, 0.15, 0.20)
    base_p23 = np.where(is_partner_c, 0.43, 0.38)
    base_p30 = np.where(is_partner_c, 0.07, 0.09)
    base_p34 = np.where(is_partner_c, 0.54, 0.50)
    base_p40 = np.where(is_partner_c, 0.03, 0.04)

    dpd_state = np.zeros((loans, NUM_CALENDAR_MONTHS), dtype=np.int8)

    for t in range(1, NUM_CALENDAR_MONTHS):
        active = orig_idx < t
        prev = dpd_state[:, t - 1]
        mob = t - orig_idx
        u = rng.random(loans)
        nxt = prev.copy()

        p01 = base_p01.copy()
        mob1_mask = active & (mob == 1)
        p01 = np.where(mob1_mask & (first_emi_bounce == 1), np.where(is_partner_c, 0.42, 0.30), p01)
        p01 = np.where(mob1_mask & (first_emi_bounce == 0), np.where(is_partner_c, 0.032, 0.015), p01)
        p01 = np.where(is_small_recent & (mob == 1), p01 + 0.022, p01)
        p01 = np.where(is_small_recent & (mob == 2), p01 + 0.018, p01)
        p01 = np.clip(p01, 0.002, 0.85)

        p10 = base_p10.copy()
        p12 = base_p12.copy()
        p12 = np.where(is_small_recent & (mob == 2), p12 + 0.15, p12)
        p10 = np.where(is_small_recent & (mob == 2), np.maximum(0.15, p10 - 0.15), p10)
        p12 = np.where(is_small_recent & (mob == 3), p12 + 0.11, p12)
        p10 = np.where(is_small_recent & (mob == 3), np.maximum(0.15, p10 - 0.11), p10)

        if t == 20:
            bottleneck = active & is_up_rj & (prev == 1)
            p12 = np.where(bottleneck, p12 + 0.074, p12)
            p10 = np.where(bottleneck, p10 - 0.074, p10)

        s0 = active & (prev == 0)
        nxt = np.where(s0, np.where(u < p01, 1, 0), nxt)

        s1 = active & (prev == 1)
        nxt = np.where(s1, np.where(u < p10, 0, np.where(u < p10 + p12, 2, 1)), nxt)

        s2 = active & (prev == 2)
        nxt = np.where(s2, np.where(u < base_p20, 0, np.where(u < base_p20 + base_p23, 3, 2)), nxt)

        s3 = active & (prev == 3)
        nxt = np.where(s3, np.where(u < base_p30, 0, np.where(u < base_p30 + base_p34, 4, 3)), nxt)

        s4 = active & (prev == 4)
        nxt = np.where(s4, np.where(u < base_p40, 0, 4), nxt)

        dpd_state[:, t] = np.where(active, nxt, 0)

    jump_candidates = np.where(
        (orig_idx <= 19)
        & (dpd_state[:, 19] == 0)
        & (~is_up_rj)
        & (~is_small_recent)
        & (~is_partner_c)
    )[0]
    jump_chosen = rng.choice(jump_candidates, size=15, replace=False)
    dpd_state[jump_chosen, 20] = 4

    pos_matrix = np.zeros((loans, NUM_CALENDAR_MONTHS), dtype=np.float64)
    for t in range(REPORT_START_IDX, NUM_CALENDAR_MONTHS):
        mob_t = np.maximum(t - orig_idx, 0)
        pos_matrix[:, t] = _compute_amortized_pos(principal, tenure, mob_t)

    aug_c_mask = (orig_idx <= 19) & is_partner_c
    aug_c_pos = pos_matrix[aug_c_mask, 19]
    aug_c_30_pos = np.sum(aug_c_pos[dpd_state[aug_c_mask, 19] >= 2])
    aug_c_rate = float(aug_c_30_pos / np.sum(aug_c_pos))

    sep_base_mask = np.ones(loans, dtype=bool)
    sep_total_pos = float(np.sum(pos_matrix[sep_base_mask, 20]))
    sep_c_pos = float(np.sum(pos_matrix[is_partner_c, 20]))
    sep_c_30_pos = float(np.sum(pos_matrix[is_partner_c & (dpd_state[:, 20] >= 2), 20]))
    target_c_share = 0.225
    needed_pool_pos = max((target_c_share * sep_total_pos - sep_c_pos) / (1.0 - target_c_share), 0.0)

    pool_ticket_weights = np.array([0.38, 0.40, 0.22], dtype=np.float64)
    avg_pool_principal = 0.38 * 50000.0 + 0.40 * 137500.0 + 0.22 * 350000.0
    avg_pool_pos = avg_pool_principal * 0.88
    n_pool = max(int(round(needed_pool_pos / avg_pool_pos)), 1)

    pool_orig_idx = rng.choice(np.array([14, 15, 16], dtype=np.int32), size=n_pool)
    pool_ticket_idx = rng.choice(3, size=n_pool, p=pool_ticket_weights).astype(np.int8)
    pool_cibil_idx = rng.choice(4, size=n_pool, p=[0.12, 0.28, 0.36, 0.24]).astype(np.int8)
    pool_state_idx = rng.choice(10, size=n_pool, p=[0.16, 0.12, 0.11, 0.10, 0.09, 0.12, 0.10, 0.08, 0.07, 0.05]).astype(np.int8)
    pool_tenure = rng.choice(np.array([36, 48], dtype=np.int32), size=n_pool, p=[0.55, 0.45])
    pool_principal = _draw_principals(rng, pool_ticket_idx)
    pool_pos = _compute_amortized_pos(pool_principal, pool_tenure, 20 - pool_orig_idx)
    pool_total_pos = float(np.sum(pool_pos))

    desired_total_c_30 = aug_c_rate * (sep_c_pos + pool_total_pos)
    needed_pool_30_prob = float(np.clip((desired_total_c_30 - sep_c_30_pos) / pool_total_pos, 0.03, 0.15))

    pool_u = rng.random(n_pool)
    pool_dpd_state = np.where(
        pool_u < 1.0 - needed_pool_30_prob - 0.06,
        0,
        np.where(
            pool_u < 1.0 - needed_pool_30_prob,
            1,
            np.where(
                pool_u < 1.0 - needed_pool_30_prob * 0.55,
                2,
                np.where(pool_u < 1.0 - needed_pool_30_prob * 0.25, 3, 4),
            ),
        ),
    ).astype(np.int8)
    pool_bounce = (rng.random(n_pool) < 0.085).astype(np.int8)

    report_orig = orig_idx[:, None] <= np.arange(REPORT_START_IDX, NUM_CALENDAR_MONTHS, dtype=np.int32)[None, :]
    base_loan_grid, base_month_offset = np.nonzero(report_orig)
    base_month_idx = (base_month_offset + REPORT_START_IDX).astype(np.int32)
    base_loan_idx = base_loan_grid.astype(np.int32)

    base_as_of_idx = base_month_idx
    base_disb_idx = orig_idx[base_loan_idx]
    base_pos = pos_matrix[base_loan_idx, base_month_idx]
    base_dpd = DPD_VALUES[dpd_state[base_loan_idx, base_month_idx]]
    base_bounce = first_emi_bounce[base_loan_idx]
    base_partner = partner_idx[base_loan_idx]
    base_cibil = cibil_idx[base_loan_idx]
    base_ticket = ticket_idx[base_loan_idx]
    base_state = state_idx[base_loan_idx]

    pool_loan_idx = np.arange(loans, loans + n_pool, dtype=np.int32)
    pool_as_of_idx = np.full(n_pool, 20, dtype=np.int32)
    pool_partner = np.full(n_pool, 2, dtype=np.int8)
    pool_dpd = DPD_VALUES[pool_dpd_state]

    all_loan_idx = np.concatenate([base_loan_idx, pool_loan_idx])
    all_as_of_idx = np.concatenate([base_as_of_idx, pool_as_of_idx])
    all_disb_idx = np.concatenate([base_disb_idx, pool_orig_idx])
    all_pos = np.concatenate([base_pos, pool_pos])
    all_dpd = np.concatenate([base_dpd, pool_dpd])
    all_bounce = np.concatenate([base_bounce, pool_bounce])
    all_partner = np.concatenate([base_partner, pool_partner])
    all_cibil = np.concatenate([base_cibil, pool_cibil_idx])
    all_ticket = np.concatenate([base_ticket, pool_ticket_idx])
    all_state = np.concatenate([base_state, pool_state_idx])

    pb_sep_indices = np.where((all_as_of_idx == 20) & (all_partner == 1))[0]
    null_count = int(round(0.11 * pb_sep_indices.shape[0]))
    null_chosen = rng.choice(pb_sep_indices, size=null_count, replace=False)
    cibil_null_mask = np.zeros(all_cibil.shape[0], dtype=bool)
    cibil_null_mask[null_chosen] = True

    total_unique_loans = loans + n_pool
    acct_dict = pa.array([f"LN{i:07d}" for i in range(1, total_unique_loans + 1)], type=pa.string())
    date_dict = pa.array(_month_dates(2025, 1, NUM_CALENDAR_MONTHS), type=pa.date32())
    partner_dict = pa.array(PARTNERS, type=pa.string())
    cibil_dict = pa.array(CIBIL_BANDS, type=pa.string())
    ticket_dict = pa.array(TICKET_BANDS, type=pa.string())
    state_dict = pa.array(STATES, type=pa.string())

    table = pa.table(
        {
            "acct_no": pc.take(acct_dict, pa.array(all_loan_idx, type=pa.int32())),
            "as_of_dt": pc.take(date_dict, pa.array(all_as_of_idx, type=pa.int32())),
            "disb_dt": pc.take(date_dict, pa.array(all_disb_idx, type=pa.int32())),
            "pos_amt": pa.array(all_pos, type=pa.float64()),
            "dpd_days": pa.array(all_dpd, type=pa.int32()),
            "first_emi_bounce": pa.array(all_bounce, type=pa.int8()),
            "sourcing_partner": pc.take(partner_dict, pa.array(all_partner, type=pa.int8())),
            "cibil_band": pc.take(cibil_dict, pa.array(all_cibil, type=pa.int8(), mask=cibil_null_mask)),
            "ticket_band": pc.take(ticket_dict, pa.array(all_ticket, type=pa.int8())),
            "state": pc.take(state_dict, pa.array(all_state, type=pa.int8())),
        }
    )

    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out, compression="zstd")
    elapsed = time.perf_counter() - t0
    return table.num_rows, elapsed


def main(
    loans: int = typer.Option(80000, "--loans"),
    seed: int = typer.Option(42, "--seed"),
    out: Path = typer.Option(Path("./data/nbfc_loan_snapshots.parquet"), "--out"),
) -> None:
    rows, elapsed = generate_nbfc_dataset(loans=loans, seed=seed, out=out)
    typer.echo(f"Generated {rows:,} rows in {elapsed:.2f}s -> {out}")


if __name__ == "__main__":
    typer.run(main)
