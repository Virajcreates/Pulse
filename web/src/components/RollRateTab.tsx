import { useMemo, useState } from "react";
import { Code2 } from "lucide-react";
import type { RollRateCell, RollRateReport, SqlReceipt, ThemeMode } from "../types";

interface RollRateTabProps {
  rollrate: RollRateReport | null;
  theme: ThemeMode;
  onViewSql: (receipt: SqlReceipt) => void;
}

const BUCKETS = ["Current", "1-30", "31-60", "61-90", "90+"] as const;
const BUCKET_IDX: Record<string, number> = {
  Current: 0,
  "1-30": 1,
  "31-60": 2,
  "61-90": 3,
  "90+": 4
};

function deltaBadgeStyle(fromB: string, toB: string, delta: number): string {
  const fromRank = BUCKET_IDX[fromB] ?? 0;
  const toRank = BUCKET_IDX[toB] ?? 0;
  if (Math.abs(delta) < 0.25) {
    return "pulse-badge-mix";
  }
  const isBadPositive = toRank > fromRank || (fromRank === 4 && toRank === 4);
  const isGoodPositive = toRank < fromRank || (fromRank === 0 && toRank === 0);
  if (isBadPositive) {
    return delta > 0 ? "pulse-badge-risk" : "pulse-badge-em";
  }
  if (isGoodPositive) {
    return delta > 0 ? "pulse-badge-em" : "pulse-badge-risk";
  }
  return "pulse-badge-mix";
}

export function RollRateTab({ rollrate, theme: _theme, onViewSql }: RollRateTabProps) {
  const [weightMode, setWeightMode] = useState<"pos" | "acct">("pos");

  const cellMap = useMemo(() => {
    const map = new Map<string, RollRateCell>();
    if (!rollrate) {
      return map;
    }
    for (const c of rollrate.cells) {
      map.set(`${c.from_bucket}->${c.to_bucket}`, c);
    }
    return map;
  }, [rollrate]);

  if (!rollrate) {
    return (
      <div className="pulse-card p-6 text-[13px] text-[var(--text-secondary)]">
        Roll-Rate transition analysis requires <span className="font-semibold text-[var(--text-primary)]">loan_tape</span> mode and is unavailable in <span className="font-semibold text-[var(--text-primary)]">pre_aggregated</span> mode.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="pulse-card p-6">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
              5×5 Roll-Rate Transition Matrix ({rollrate.base_month} vs. {rollrate.curr_month})
            </h3>
            <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
              Worst deteriorating forward roll:{" "}
              <span className="font-semibold text-[var(--risk-fg)]">{rollrate.worst_transition}</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-recessed)] p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setWeightMode("pos")}
                className={`rounded-lg px-3 py-1 font-medium transition-all ${
                  weightMode === "pos"
                    ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-pill-active)]"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                POS-Weighted
              </button>
              <button
                type="button"
                onClick={() => setWeightMode("acct")}
                className={`rounded-lg px-3 py-1 font-medium transition-all ${
                  weightMode === "acct"
                    ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-pill-active)]"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Account-Weighted
              </button>
            </div>
            <button
              type="button"
              onClick={() => onViewSql(rollrate.sql_receipt)}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition-all hover:border-[var(--border-strong)] active:scale-[0.98]"
            >
              <Code2 strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--sap-fg)]" />
              View SQL
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                <th className="px-3 py-2.5 text-left">From \ To</th>
                {BUCKETS.map((tb) => (
                  <th key={tb} className="px-3 py-2.5 text-right">
                    {tb}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {BUCKETS.map((fb) => (
                <tr key={fb}>
                  <td className="bg-[var(--bg-recessed-soft)] px-3 py-3 font-semibold text-[var(--text-primary)]">
                    {fb}
                  </td>
                  {BUCKETS.map((tb) => {
                    const cell = cellMap.get(`${fb}->${tb}`);
                    const currVal = weightMode === "pos" ? (cell?.curr_pos_pct ?? 0) : (cell?.curr_acct_pct ?? 0);
                    const baseVal = weightMode === "pos" ? (cell?.base_pos_pct ?? 0) : (cell?.base_acct_pct ?? 0);
                    const deltaVal = weightMode === "pos" ? (cell?.delta_pos_pp ?? 0) : (cell?.delta_acct_pp ?? 0);
                    const badgeClass = deltaBadgeStyle(fb, tb, deltaVal);
                    return (
                      <td key={tb} className="px-3 py-3 text-right transition-colors hover:bg-[var(--bg-recessed-soft)]">
                        <div className="tabular-nums text-[13px] font-semibold text-[var(--text-primary)]">
                          {currVal.toFixed(2)}%
                        </div>
                        <div className="mt-1 flex items-center justify-end gap-1.5">
                          <span className="tabular-nums text-[10px] text-[var(--text-tertiary)]">
                            base {baseVal.toFixed(2)}%
                          </span>
                          <span className={`tabular-nums rounded-full px-2 py-0.5 text-[10px] font-semibold ${badgeClass}`}>
                            {deltaVal >= 0 ? "+" : ""}
                            {deltaVal.toFixed(2)} pp
                          </span>
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="pulse-card p-6">
        <div className="mb-3">
          <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
            Collections Bottleneck Drill-Down ({rollrate.worst_transition})
          </h3>
          <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
            Geographies, partners, and bands driving forward-roll congestion
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                <th className="px-2.5 py-2.5 text-left">Dimension</th>
                <th className="px-2.5 py-2.5 text-left">Segment</th>
                <th className="px-2.5 py-2.5 text-right">Base Roll %</th>
                <th className="px-2.5 py-2.5 text-right">Curr Roll %</th>
                <th className="px-2.5 py-2.5 text-right">Delta (pp)</th>
                <th className="px-2.5 py-2.5 text-right">Acct Delta (pp)</th>
                <th className="px-2.5 py-2.5 text-right">Curr Open Accts</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {rollrate.bottlenecks.slice(0, 15).map((b) => (
                <tr key={`${b.dimension}:${b.segment}`} className="transition-colors hover:bg-[var(--bg-recessed-soft)]">
                  <td className="px-2.5 py-2.5 font-medium text-[var(--text-secondary)]">{b.dimension}</td>
                  <td className="px-2.5 py-2.5 font-semibold text-[var(--text-primary)]">{b.segment}</td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                    {b.base_pos_pct.toFixed(2)}%
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                    {b.curr_pos_pct.toFixed(2)}%
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">
                    <span
                      className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        b.delta_pos_pp > 0 ? "pulse-badge-risk" : "pulse-badge-em"
                      }`}
                    >
                      {b.delta_pos_pp >= 0 ? "+" : ""}
                      {b.delta_pos_pp.toFixed(2)} pp
                    </span>
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                    {b.delta_acct_pp >= 0 ? "+" : ""}
                    {b.delta_acct_pp.toFixed(2)} pp
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                    {b.curr_opening_accounts.toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
