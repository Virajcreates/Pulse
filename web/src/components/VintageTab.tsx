import { useMemo } from "react";
import type * as echarts from "echarts";
import { Code2 } from "lucide-react";
import type { SqlReceipt, ThemeMode, VintageReport } from "../types";
import { EChartBox } from "./EChartBox";

interface VintageTabProps {
  vintage: VintageReport | null;
  theme: ThemeMode;
  onViewSql: (receipt: SqlReceipt) => void;
}

const COHORT_COLORS_LIGHT = ["#C9362C", "#B45309", "#27477A", "#0D6E52"];
const COHORT_COLORS_DARK = ["#F87171", "#FBBF24", "#60A5FA", "#34D399"];

function heatmapBg(rate: number, maxRate: number, theme: ThemeMode): string {
  if (maxRate <= 0) {
    return "transparent";
  }
  const ratio = Math.min(Math.max(rate / maxRate, 0), 1);
  if (theme === "dark") {
    if (ratio < 0.25) {
      return "rgba(16, 185, 129, 0.14)";
    }
    if (ratio < 0.5) {
      return "rgba(255, 255, 255, 0.03)";
    }
    if (ratio < 0.75) {
      return "rgba(245, 158, 11, 0.16)";
    }
    return "rgba(239, 68, 68, 0.18)";
  }
  if (ratio < 0.25) {
    return "#EBF7F2";
  }
  if (ratio < 0.5) {
    return "#F6F5F2";
  }
  if (ratio < 0.75) {
    return "#FFFBEB";
  }
  return "#FEF2F2";
}

export function VintageTab({ vintage, theme, onViewSql }: VintageTabProps) {
  const { cohorts, byCohort, maxRate, chartOption } = useMemo(() => {
    if (!vintage) {
      return {
        cohorts: [] as string[],
        byCohort: new Map<string, Map<number, { rate: number; accts: number; fpd: number | null }>>(),
        maxRate: 1,
        chartOption: {} as echarts.EChartsOption
      };
    }

    const map = new Map<string, Map<number, { rate: number; accts: number; fpd: number | null }>>();
    let highest = 0.5;
    for (const cell of vintage.matrix_cells) {
      let inner = map.get(cell.origination_month);
      if (!inner) {
        inner = new Map();
        map.set(cell.origination_month, inner);
      }
      inner.set(cell.mob, {
        rate: cell.dpd30_rate_pct,
        accts: cell.account_count,
        fpd: cell.fpd_pos_rate_pct
      });
      if (cell.dpd30_rate_pct > highest) {
        highest = cell.dpd30_rate_pct;
      }
    }

    const sortedCohorts = Array.from(map.keys()).sort();
    const recentCohorts = sortedCohorts.slice(-4);
    const recentSet = new Set(recentCohorts);
    const mobs = Array.from({ length: 13 }, (_, i) => i);

    const baselineSeriesData = mobs.map((m) => {
      let num = 0;
      let den = 0;
      for (const c of sortedCohorts) {
        if (recentSet.has(c)) {
          continue;
        }
        const cell = map.get(c)?.get(m);
        if (cell) {
          num += cell.rate * cell.accts;
          den += cell.accts;
        }
      }
      return den > 0 ? Number((num / den).toFixed(3)) : null;
    });

    const isDark = theme === "dark";
    const cohortPalette = isDark ? COHORT_COLORS_DARK : COHORT_COLORS_LIGHT;
    const baselineColor = isDark ? "#A1A1AA" : "#57565D";
    const axisText = isDark ? "#8E8E98" : "#85848C";
    const axisLine = isDark ? "rgba(255,255,255,0.12)" : "rgba(20,20,22,0.12)";
    const splitLine = isDark ? "rgba(255,255,255,0.06)" : "rgba(20,20,22,0.06)";
    const legendText = isDark ? "#A1A1AA" : "#57565D";

    const series: echarts.SeriesOption[] = [
      {
        name: "Historical Baseline",
        type: "line",
        smooth: false,
        symbol: "circle",
        symbolSize: 5,
        lineStyle: { width: 2.5, type: "dashed", color: baselineColor },
        itemStyle: { color: baselineColor },
        data: baselineSeriesData
      },
      ...recentCohorts.map((cohort, idx) => ({
        name: cohort,
        type: "line" as const,
        smooth: false,
        symbol: "circle",
        symbolSize: 6,
        lineStyle: { width: 2.25, color: cohortPalette[idx % cohortPalette.length] },
        itemStyle: { color: cohortPalette[idx % cohortPalette.length] },
        data: mobs.map((m) => {
          const val = map.get(cohort)?.get(m)?.rate;
          return val !== undefined ? Number(val.toFixed(3)) : null;
        })
      }))
    ];

    const option: echarts.EChartsOption = {
      grid: { left: 48, right: 20, top: 38, bottom: 32 },
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(20, 22, 26, 0.94)",
        borderColor: "rgba(255, 255, 255, 0.12)",
        borderWidth: 1,
        borderRadius: 12,
        padding: [10, 14],
        textStyle: { color: "#F5F5F7", fontSize: 12 },
        extraCssText:
          "backdrop-filter: blur(12px); box-shadow: 0 10px 30px rgba(0,0,0,0.28); font-variant-numeric: tabular-nums;",
        valueFormatter: (val) => (val === null || val === undefined ? "-" : `${Number(val).toFixed(2)}%`)
      },
      legend: {
        top: 0,
        textStyle: { fontSize: 11, color: legendText }
      },
      xAxis: {
        type: "category",
        data: mobs.map((m) => `MOB ${m}`),
        axisLabel: { fontSize: 11, color: axisText },
        axisLine: { lineStyle: { color: axisLine } },
        axisTick: { show: false }
      },
      yAxis: {
        type: "value",
        axisLabel: { fontSize: 11, color: axisText, formatter: "{value}%" },
        splitLine: { lineStyle: { color: splitLine, type: "dashed" } }
      },
      series
    };

    return {
      cohorts: sortedCohorts,
      byCohort: map,
      maxRate: highest,
      chartOption: option
    };
  }, [vintage, theme]);

  if (!vintage) {
    return (
      <div className="pulse-card p-6 text-[13px] text-[var(--text-secondary)]">
        Same-MOB Vintage &amp; FPD analysis requires <span className="font-semibold text-[var(--text-primary)]">loan_tape</span> mode and is unavailable in <span className="font-semibold text-[var(--text-primary)]">pre_aggregated</span> mode.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="pulse-card p-6">
        <div className="mb-3 flex items-start justify-between gap-2">
          <div>
            <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
              Same-MOB Seasoning Curves (Last 4 Cohorts vs. Historical Baseline)
            </h3>
            <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
              Recent window: {vintage.recent_cohorts_window} · Baseline window: {vintage.baseline_cohorts_window}
            </p>
          </div>
          <button
            type="button"
            onClick={() => onViewSql(vintage.sql_receipt)}
            className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition-all hover:border-[var(--border-strong)] active:scale-[0.98]"
          >
            <Code2 strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--sap-fg)]" />
            View SQL
          </button>
        </div>
        <EChartBox option={chartOption} height={315} />
      </div>

      <div className="pulse-card p-6">
        <div className="mb-3">
          <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
            Same-MOB Vintage Heatmap (30+ DPD Rate %)
          </h3>
          <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
            Cohort progression by Months-on-Book (M0 through M12) and First Payment Default
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                <th className="px-2.5 py-2.5 text-left">Origination</th>
                <th className="px-2.5 py-2.5 text-right">Accts</th>
                <th className="px-2.5 py-2.5 text-right">FPD %</th>
                {Array.from({ length: 13 }, (_, m) => (
                  <th key={m} className="px-2 py-2.5 text-right">
                    M{m}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {cohorts.map((cohort) => {
                const mobMap = byCohort.get(cohort);
                const firstMob = mobMap ? Math.min(...Array.from(mobMap.keys())) : 0;
                const accts = mobMap?.get(firstMob)?.accts ?? 0;
                const fpd = mobMap?.get(1)?.fpd ?? null;
                return (
                  <tr key={cohort}>
                    <td className="tabular-nums px-2.5 py-2 font-semibold text-[var(--text-primary)]">{cohort}</td>
                    <td className="tabular-nums px-2.5 py-2 text-right text-[var(--text-secondary)]">
                      {accts.toLocaleString()}
                    </td>
                    <td className="tabular-nums px-2.5 py-2 text-right font-medium text-[var(--text-primary)]">
                      {fpd !== null ? `${fpd.toFixed(2)}%` : "-"}
                    </td>
                    {Array.from({ length: 13 }, (_, m) => {
                      const cell = mobMap?.get(m);
                      if (!cell) {
                        return (
                          <td key={m} className="px-2 py-2 text-right text-[var(--text-tertiary)] opacity-40">
                            -
                          </td>
                        );
                      }
                      return (
                        <td
                          key={m}
                          style={{ backgroundColor: heatmapBg(cell.rate, maxRate, theme) }}
                          className="tabular-nums px-2 py-2 text-right text-[var(--text-primary)]"
                        >
                          {cell.rate.toFixed(2)}%
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="pulse-card p-6">
        <div className="mb-3">
          <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
            Early Warning Deterioration Alerts (MOB 2-3 &amp; FPD)
          </h3>
          <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
            Segments where recent originations diverge from historical same-MOB and bounce baselines
          </p>
        </div>
        {vintage.alerts.length === 0 ? (
          <p className="text-[13px] text-[var(--text-secondary)]">No material same-MOB or FPD deterioration alerts detected.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                  <th className="px-2.5 py-2.5 text-left">Dimension</th>
                  <th className="px-2.5 py-2.5 text-left">Segment</th>
                  <th className="px-2.5 py-2.5 text-right">Baseline MOB 2-3</th>
                  <th className="px-2.5 py-2.5 text-right">Recent MOB 2-3</th>
                  <th className="px-2.5 py-2.5 text-right">MOB 2-3 Move</th>
                  <th className="px-2.5 py-2.5 text-right">Baseline FPD</th>
                  <th className="px-2.5 py-2.5 text-right">Recent FPD</th>
                  <th className="px-2.5 py-2.5 text-right">FPD Move</th>
                  <th className="px-2.5 py-2.5 text-right">Recent Accts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {vintage.alerts.map((alert) => (
                  <tr key={`${alert.dimension}:${alert.segment}`} className="transition-colors hover:bg-[var(--bg-recessed-soft)]">
                    <td className="px-2.5 py-2.5 font-medium text-[var(--text-secondary)]">{alert.dimension}</td>
                    <td className="px-2.5 py-2.5 font-semibold text-[var(--text-primary)]">{alert.segment}</td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                      {alert.baseline_mob2_3_dpd30_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                      {alert.recent_mob2_3_dpd30_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right">
                      <span
                        className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          alert.mob2_3_delta_bps >= 0 ? "pulse-badge-risk" : "pulse-badge-em"
                        }`}
                      >
                        {alert.mob2_3_delta_bps >= 0 ? "+" : ""}
                        {alert.mob2_3_delta_bps.toFixed(1)} bps
                      </span>
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                      {alert.baseline_fpd_pos_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                      {alert.recent_fpd_pos_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right">
                      <span
                        className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          alert.fpd_pos_delta_pp >= 0 ? "pulse-badge-risk" : "pulse-badge-em"
                        }`}
                      >
                        {alert.fpd_pos_delta_pp >= 0 ? "+" : ""}
                        {alert.fpd_pos_delta_pp.toFixed(2)} pp
                      </span>
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                      {alert.recent_accounts.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
