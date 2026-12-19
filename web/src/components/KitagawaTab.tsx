import { useEffect, useMemo, useState } from "react";
import type * as echarts from "echarts";
import { ArrowUpDown, Code2, Play } from "lucide-react";
import { fetchKitagawaDrill } from "../api";
import type {
  DimensionMeta,
  KitagawaBridge,
  KitagawaSegment,
  KitagawaSummary,
  SqlDialect,
  SqlReceipt,
  ThemeMode
} from "../types";
import { EChartBox } from "./EChartBox";
import { SelectMenu } from "./SelectMenu";

interface KitagawaTabProps {
  summary: KitagawaSummary;
  sourceMode: "loan_tape" | "pre_aggregated";
  dimensions: DimensionMeta[];
  baseMonth: string;
  currMonth: string;
  dialect: SqlDialect;
  theme: ThemeMode;
  onViewSql: (receipt: SqlReceipt) => void;
}

type SortKey =
  | "segment"
  | "base_share_pct"
  | "curr_share_pct"
  | "base_rate_pct"
  | "curr_rate_pct"
  | "mix_effect_bps"
  | "rate_effect_bps"
  | "total_effect_bps"
  | "curr_accounts";

const TOOLTIP_STYLE = {
  backgroundColor: "rgba(20, 22, 26, 0.94)",
  borderColor: "rgba(255, 255, 255, 0.12)",
  borderWidth: 1,
  borderRadius: 12,
  padding: [10, 14],
  textStyle: { color: "#F5F5F7", fontSize: 12 },
  extraCssText:
    "backdrop-filter: blur(12px); box-shadow: 0 10px 30px rgba(0,0,0,0.28); font-variant-numeric: tabular-nums;"
};

function buildWaterfallOption(
  bridge: KitagawaBridge,
  zoomedAxis: boolean,
  theme: ThemeMode
): echarts.EChartsOption {
  const ranked = [...bridge.segments].sort(
    (a, b) => Math.abs(b.total_effect_bps) - Math.abs(a.total_effect_bps)
  );
  const topSegs = ranked.slice(0, 5);
  const tailSegs = ranked.slice(5);

  const steps: KitagawaSegment[] = [...topSegs];
  if (tailSegs.length > 0) {
    const baseExp = tailSegs.reduce((acc, s) => acc + s.base_exposure, 0);
    const currExp = tailSegs.reduce((acc, s) => acc + s.curr_exposure, 0);
    const baseShare = tailSegs.reduce((acc, s) => acc + s.base_share_pct, 0);
    const currShare = tailSegs.reduce((acc, s) => acc + s.curr_share_pct, 0);
    const baseRate = baseExp > 0 ? tailSegs.reduce((acc, s) => acc + s.base_rate_pct * s.base_exposure, 0) / baseExp : 0;
    const currRate = currExp > 0 ? tailSegs.reduce((acc, s) => acc + s.curr_rate_pct * s.curr_exposure, 0) / currExp : 0;
    const mixSum = tailSegs.reduce((acc, s) => acc + s.mix_effect_bps, 0);
    const rateSum = tailSegs.reduce((acc, s) => acc + s.rate_effect_bps, 0);
    steps.push({
      segment: `Other (${tailSegs.length})`,
      base_exposure: baseExp,
      curr_exposure: currExp,
      base_share_pct: baseShare,
      curr_share_pct: currShare,
      base_rate_pct: baseRate,
      curr_rate_pct: currRate,
      mix_effect_bps: mixSum,
      rate_effect_bps: rateSum,
      total_effect_bps: mixSum + rateSum,
      base_accounts: tailSegs.reduce((acc, s) => acc + s.base_accounts, 0),
      curr_accounts: tailSegs.reduce((acc, s) => acc + s.curr_accounts, 0)
    });
  }

  const labels: string[] = [`Base\n(${bridge.base_rate_pct.toFixed(2)}%)`];
  const helper: number[] = [0];
  const mixPos: (number | string)[] = ["-"];
  const mixNeg: (number | string)[] = ["-"];
  const ratePos: (number | string)[] = ["-"];
  const rateNeg: (number | string)[] = ["-"];
  const anchorSeries: (number | string)[] = [Number((bridge.base_rate_pct * 100).toFixed(2))];
  const metaRows: Array<{
    kind: string;
    seg?: KitagawaSegment;
    bps: number;
  }> = [{ kind: "base", bps: bridge.base_rate_pct * 100 }];

  let running = bridge.base_rate_pct * 100;
  const extentValues: number[] = [running];

  for (const seg of steps) {
    const shortName = seg.segment.length > 11 ? `${seg.segment.slice(0, 9)}..` : seg.segment;
    const mixVal = seg.mix_effect_bps;
    labels.push(`${shortName}\nMix`);
    if (mixVal >= 0) {
      helper.push(running);
      mixPos.push(Number(mixVal.toFixed(2)));
      mixNeg.push("-");
    } else {
      helper.push(running + mixVal);
      mixPos.push("-");
      mixNeg.push(Number(Math.abs(mixVal).toFixed(2)));
    }
    ratePos.push("-");
    rateNeg.push("-");
    anchorSeries.push("-");
    running += mixVal;
    extentValues.push(running);
    metaRows.push({ kind: "mix", seg, bps: mixVal });

    const rateVal = seg.rate_effect_bps;
    labels.push(`${shortName}\nRate`);
    if (rateVal >= 0) {
      helper.push(running);
      ratePos.push(Number(rateVal.toFixed(2)));
      rateNeg.push("-");
    } else {
      helper.push(running + rateVal);
      ratePos.push("-");
      rateNeg.push(Number(Math.abs(rateVal).toFixed(2)));
    }
    mixPos.push("-");
    mixNeg.push("-");
    anchorSeries.push("-");
    running += rateVal;
    extentValues.push(running);
    metaRows.push({ kind: "rate", seg, bps: rateVal });
  }

  labels.push(`Current\n(${bridge.curr_rate_pct.toFixed(2)}%)`);
  helper.push(0);
  mixPos.push("-");
  mixNeg.push("-");
  ratePos.push("-");
  rateNeg.push("-");
  const currBpsTotal = Number((bridge.curr_rate_pct * 100).toFixed(2));
  anchorSeries.push(currBpsTotal);
  extentValues.push(currBpsTotal);
  metaRows.push({ kind: "curr", bps: bridge.curr_rate_pct * 100 });

  const minExtent = Math.min(...extentValues);
  const maxExtent = Math.max(...extentValues);
  const span = Math.max(maxExtent - minExtent, 10);
  const pad = Math.max(span * 0.25, 4);
  const yMin = zoomedAxis ? Math.max(0, Math.floor((minExtent - pad) * 10) / 10) : 0;
  const yMax = zoomedAxis ? Math.ceil((maxExtent + pad) * 10) / 10 : undefined;

  const isDark = theme === "dark";
  const anchorColor = isDark ? "#E5E7EB" : "#1E222B";
  const mixPosColor = isDark ? "#9CA3AF" : "#4B5563";
  const mixNegColor = isDark ? "#34D399" : "#0D6E52";
  const ratePosColor = isDark ? "#F87171" : "#C9362C";
  const rateNegColor = isDark ? "#60A5FA" : "#27477A";
  const axisText = isDark ? "#8E8E98" : "#85848C";
  const axisLine = isDark ? "rgba(255,255,255,0.12)" : "rgba(20,20,22,0.12)";
  const splitLine = isDark ? "rgba(255,255,255,0.06)" : "rgba(20,20,22,0.06)";
  const legendText = isDark ? "#A1A1AA" : "#57565D";

  return {
    grid: { left: 58, right: 16, top: 36, bottom: 48 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      ...TOOLTIP_STYLE,
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const first = list[0] as { dataIndex?: number };
        const idx = first?.dataIndex ?? 0;
        const m = metaRows[idx];
        if (!m) {
          return "";
        }
        if (m.kind === "base") {
          return `<strong>Base KPI Rate</strong><br/>${bridge.base_rate_pct.toFixed(4)}%`;
        }
        if (m.kind === "curr") {
          return `<strong>Current KPI Rate</strong><br/>${bridge.curr_rate_pct.toFixed(4)}% (${bridge.headline_delta_bps >= 0 ? "+" : ""}${bridge.headline_delta_bps.toFixed(2)} bps)`;
        }
        if (!m.seg) {
          return "";
        }
        const s = m.seg;
        const label = m.kind === "mix" ? "Mix Effect" : "Rate Effect";
        return [
          `<strong>${s.segment} · ${label}</strong>`,
          `Contribution: <strong>${m.bps >= 0 ? "+" : ""}${m.bps.toFixed(2)} bps</strong>`,
          `POS Share: ${s.base_share_pct.toFixed(2)}% → ${s.curr_share_pct.toFixed(2)}%`,
          `Segment Rate: ${s.base_rate_pct.toFixed(2)}% → ${s.curr_rate_pct.toFixed(2)}%`
        ].join("<br/>");
      }
    },
    legend: {
      top: 0,
      itemWidth: 10,
      itemHeight: 8,
      textStyle: { fontSize: 11, color: legendText },
      data: ["Mix (+)", "Mix (-)", "Rate (+)", "Rate (-)"]
    },
    xAxis: {
      type: "category",
      data: labels,
      axisLabel: { fontSize: 10, color: axisText, interval: 0 },
      axisLine: { lineStyle: { color: axisLine } },
      axisTick: { show: false }
    },
    yAxis: {
      type: "value",
      min: yMin,
      ...(yMax !== undefined ? { max: yMax } : {}),
      axisLabel: {
        fontSize: 10,
        color: axisText,
        formatter: (v: number) => `${(v / 100).toFixed(2)}%`
      },
      splitLine: { lineStyle: { color: splitLine, type: "dashed" } }
    },
    series: [
      {
        name: "Helper",
        type: "bar",
        stack: "wf",
        itemStyle: { borderColor: "transparent", color: "transparent" },
        emphasis: { itemStyle: { borderColor: "transparent", color: "transparent" } },
        data: helper,
        tooltip: { show: false }
      },
      {
        name: "Anchor",
        type: "bar",
        stack: "wf",
        itemStyle: { color: anchorColor, borderRadius: [6, 6, 0, 0] },
        data: anchorSeries
      },
      {
        name: "Mix (+)",
        type: "bar",
        stack: "wf",
        itemStyle: { color: mixPosColor, borderRadius: [6, 6, 0, 0] },
        data: mixPos
      },
      {
        name: "Mix (-)",
        type: "bar",
        stack: "wf",
        itemStyle: { color: mixNegColor, borderRadius: [6, 6, 0, 0] },
        data: mixNeg
      },
      {
        name: "Rate (+)",
        type: "bar",
        stack: "wf",
        itemStyle: { color: ratePosColor, borderRadius: [6, 6, 0, 0] },
        data: ratePos
      },
      {
        name: "Rate (-)",
        type: "bar",
        stack: "wf",
        itemStyle: { color: rateNegColor, borderRadius: [6, 6, 0, 0] },
        data: rateNeg
      }
    ]
  };
}

function build2DBarOption(bridge: KitagawaBridge, theme: ThemeMode): echarts.EChartsOption {
  const topSegs = [...bridge.segments].slice(0, 10).reverse();
  const isDark = theme === "dark";
  const mixColor = isDark ? "#9CA3AF" : "#4B5563";
  const rateColor = isDark ? "#60A5FA" : "#27477A";
  const axisText = isDark ? "#8E8E98" : "#85848C";
  const catText = isDark ? "#F5F5F7" : "#141416";
  const axisLine = isDark ? "rgba(255,255,255,0.12)" : "rgba(20,20,22,0.12)";
  const splitLine = isDark ? "rgba(255,255,255,0.06)" : "rgba(20,20,22,0.06)";
  const legendText = isDark ? "#A1A1AA" : "#57565D";

  return {
    grid: { left: 165, right: 24, top: 32, bottom: 24 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      ...TOOLTIP_STYLE
    },
    legend: {
      top: 0,
      itemWidth: 10,
      itemHeight: 8,
      textStyle: { fontSize: 11, color: legendText },
      data: ["Mix (bps)", "Rate (bps)"]
    },
    xAxis: {
      type: "value",
      axisLabel: { fontSize: 10, color: axisText },
      splitLine: { lineStyle: { color: splitLine, type: "dashed" } }
    },
    yAxis: {
      type: "category",
      data: topSegs.map((s) => s.segment),
      axisLabel: { fontSize: 11, color: catText },
      axisLine: { lineStyle: { color: axisLine } },
      axisTick: { show: false }
    },
    series: [
      {
        name: "Mix (bps)",
        type: "bar",
        stack: "2d",
        itemStyle: { color: mixColor, borderRadius: 6 },
        data: topSegs.map((s) => Number(s.mix_effect_bps.toFixed(2)))
      },
      {
        name: "Rate (bps)",
        type: "bar",
        stack: "2d",
        itemStyle: { color: rateColor, borderRadius: 6 },
        data: topSegs.map((s) => Number(s.rate_effect_bps.toFixed(2)))
      }
    ]
  };
}

export function KitagawaTab({
  summary,
  sourceMode,
  dimensions,
  baseMonth,
  currMonth,
  dialect,
  theme,
  onViewSql
}: KitagawaTabProps) {
  const [selectedDim, setSelectedDim] = useState<string>(
    summary.bridges_1d[0]?.dimension ?? ""
  );
  const [sortKey, setSortKey] = useState<SortKey>("total_effect_bps");
  const [sortDesc, setSortDesc] = useState<boolean>(true);
  const [zoomedAxis, setZoomedAxis] = useState<boolean>(true);

  const defaultDim1 = summary.bridges_1d[0]?.dimension ?? dimensions[0]?.name ?? "";
  const defaultDim2 = summary.bridges_1d[1]?.dimension ?? dimensions[1]?.name ?? "";
  const [dim1, setDim1] = useState<string>(defaultDim1);
  const [dim2, setDim2] = useState<string>(defaultDim2);
  const [drillBridge, setDrillBridge] = useState<KitagawaBridge | null>(summary.bridge_2d);
  const [drillLoading, setDrillLoading] = useState<boolean>(false);
  const [drillError, setDrillError] = useState<string | null>(null);

  useEffect(() => {
    if (!summary.bridges_1d.some((b) => b.dimension === selectedDim)) {
      setSelectedDim(summary.bridges_1d[0]?.dimension ?? "");
    }
    setDrillBridge(summary.bridge_2d);
  }, [summary, selectedDim]);

  const activeBridge =
    summary.bridges_1d.find((b) => b.dimension === selectedDim) ??
    summary.bridges_1d[0] ??
    null;

  const sortedSegments = useMemo(() => {
    if (!activeBridge) {
      return [];
    }
    const copy = [...activeBridge.segments];
    copy.sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (typeof av === "string" && typeof bv === "string") {
        return sortDesc ? bv.localeCompare(av) : av.localeCompare(bv);
      }
      const na = Number(av);
      const nb = Number(bv);
      return sortDesc ? Math.abs(nb) - Math.abs(na) : Math.abs(na) - Math.abs(nb);
    });
    return copy;
  }, [activeBridge, sortKey, sortDesc]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDesc((prev) => !prev);
    } else {
      setSortKey(key);
      setSortDesc(true);
    }
  };

  const handleRunDrill = async () => {
    if (dim1 === dim2) {
      setDrillError("Select two distinct dimensions for 2D cross-cut.");
      return;
    }
    setDrillLoading(true);
    setDrillError(null);
    try {
      const res = await fetchKitagawaDrill(baseMonth, currMonth, dim1, dim2, dialect);
      setDrillBridge(res);
    } catch (err) {
      setDrillError(err instanceof Error ? err.message : "Failed to run 2D drill");
    } finally {
      setDrillLoading(false);
    }
  };

  if (!activeBridge) {
    return null;
  }

  const dim1Options = dimensions.map((d) => ({ value: d.name, label: d.name }));
  const dim2Options = dimensions.map((d) => ({ value: d.name, label: d.name }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        {summary.bridges_1d.map((b) => {
          const active = b.dimension === activeBridge.dimension;
          return (
            <button
              key={b.dimension}
              type="button"
              onClick={() => setSelectedDim(b.dimension)}
              className={`rounded-full border px-4 py-2 text-left transition-all active:scale-[0.98] ${
                active
                  ? "border-[var(--btn-primary-bg)] bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)] shadow-[0_2px_8px_rgba(0,0,0,0.12)]"
                  : "border-[var(--border-card)] bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[0_1px_2px_rgba(0,0,0,0.03)] hover:bg-[var(--bg-recessed)]"
              }`}
            >
              <div className="text-[12px] font-semibold tracking-[-0.01em]">{b.dimension}</div>
              <div className={`tabular-nums text-[10px] ${active ? "opacity-75" : "text-[var(--text-tertiary)]"}`}>
                Mix {b.total_mix_bps >= 0 ? "+" : ""}
                {b.total_mix_bps.toFixed(1)} · Rate {b.total_rate_bps >= 0 ? "+" : ""}
                {b.total_rate_bps.toFixed(1)} bps
              </div>
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <div className="pulse-card p-6 xl:col-span-5">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                Kitagawa Waterfall ({activeBridge.dimension})
              </h3>
              <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
                Base Rate % → Top 5{activeBridge.segments.length > 5 ? " + Other" : ""} Mix &amp; Rate → Current Rate %
              </p>
            </div>
            <div className="flex items-center gap-2">
              <div className="inline-flex rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-recessed)] p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setZoomedAxis(true)}
                  className={`rounded-lg px-2.5 py-1 font-medium transition-all ${
                    zoomedAxis
                      ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-pill-active)]"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  Zoomed Axis
                </button>
                <button
                  type="button"
                  onClick={() => setZoomedAxis(false)}
                  className={`rounded-lg px-2.5 py-1 font-medium transition-all ${
                    !zoomedAxis
                      ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-pill-active)]"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  0% Baseline
                </button>
              </div>
              <button
                type="button"
                onClick={() => onViewSql(activeBridge.sql_receipt)}
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition-all hover:border-[var(--border-strong)] active:scale-[0.98]"
              >
                <Code2 strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--sap-fg)]" />
                View SQL
              </button>
            </div>
          </div>
          <EChartBox option={buildWaterfallOption(activeBridge, zoomedAxis, theme)} height={345} />
        </div>

        <div className="pulse-card p-6 xl:col-span-7">
          <div className="mb-3 flex items-baseline justify-between">
            <div>
              <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                Segment Breakdown ({activeBridge.dimension})
              </h3>
              <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
                Exact symmetric Kitagawa decomposition across all segments
              </p>
            </div>
            <span className="pulse-badge-em tabular-nums rounded-full px-2.5 py-1 text-[11px] font-semibold">
              Residual {activeBridge.reconciliation_residual_bps.toExponential(2)} bps
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                  {(
                    [
                      ["segment", "Segment", "left"],
                      ["base_share_pct", "Base Share", "right"],
                      ["curr_share_pct", "Curr Share", "right"],
                      ["base_rate_pct", "Base Rate", "right"],
                      ["curr_rate_pct", "Curr Rate", "right"],
                      ["mix_effect_bps", "Mix bps", "right"],
                      ["rate_effect_bps", "Rate bps", "right"],
                      ["total_effect_bps", "Total bps", "right"],
                      ["curr_accounts", "Curr Accts", "right"]
                    ] as Array<[SortKey, string, "left" | "right"]>
                  ).map(([key, label, align]) => (
                    <th
                      key={key}
                      className={`px-2.5 py-2.5 ${align === "right" ? "text-right" : "text-left"}`}
                    >
                      <button
                        type="button"
                        onClick={() => toggleSort(key)}
                        className="inline-flex items-center gap-1 hover:text-[var(--text-primary)]"
                      >
                        {label}
                        <ArrowUpDown strokeWidth={1.5} className="h-3 w-3" />
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {sortedSegments.map((seg) => (
                  <tr key={seg.segment} className="transition-colors hover:bg-[var(--bg-recessed-soft)]">
                    <td className="px-2.5 py-2.5 font-semibold text-[var(--text-primary)]">{seg.segment}</td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                      {seg.base_share_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                      {seg.curr_share_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                      {seg.base_rate_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                      {seg.curr_rate_pct.toFixed(2)}%
                    </td>
                    <td
                      className={`tabular-nums px-2.5 py-2.5 text-right font-medium ${
                        seg.mix_effect_bps > 0
                          ? "text-[var(--risk-fg)]"
                          : seg.mix_effect_bps < 0
                            ? "text-[var(--em-fg)]"
                            : "text-[var(--text-secondary)]"
                      }`}
                    >
                      {seg.mix_effect_bps >= 0 ? "+" : ""}
                      {seg.mix_effect_bps.toFixed(2)}
                    </td>
                    <td
                      className={`tabular-nums px-2.5 py-2.5 text-right font-medium ${
                        seg.rate_effect_bps > 0
                          ? "text-[var(--risk-fg)]"
                          : seg.rate_effect_bps < 0
                            ? "text-[var(--em-fg)]"
                            : "text-[var(--text-secondary)]"
                      }`}
                    >
                      {seg.rate_effect_bps >= 0 ? "+" : ""}
                      {seg.rate_effect_bps.toFixed(2)}
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right font-semibold text-[var(--text-primary)]">
                      {seg.total_effect_bps >= 0 ? "+" : ""}
                      {seg.total_effect_bps.toFixed(2)}
                    </td>
                    <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                      {seg.curr_accounts.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t border-[var(--border-card)] bg-[var(--bg-recessed-soft)] font-semibold text-[var(--text-primary)]">
                  <td className="px-2.5 py-2.5">Total / Reconciled</td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">100.00%</td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">100.00%</td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">{activeBridge.base_rate_pct.toFixed(2)}%</td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">{activeBridge.curr_rate_pct.toFixed(2)}%</td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">
                    {activeBridge.total_mix_bps >= 0 ? "+" : ""}
                    {activeBridge.total_mix_bps.toFixed(2)}
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">
                    {activeBridge.total_rate_bps >= 0 ? "+" : ""}
                    {activeBridge.total_rate_bps.toFixed(2)}
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right">
                    {activeBridge.headline_delta_bps >= 0 ? "+" : ""}
                    {activeBridge.headline_delta_bps.toFixed(2)}
                  </td>
                  <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--em-fg)]">
                    Res {activeBridge.reconciliation_residual_bps.toFixed(2)}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      </div>

      {sourceMode === "loan_tape" && dimensions.length >= 2 && (
        <div className="pulse-card p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                Interactive 2D Cross-Cut Drill-Down
              </h3>
              <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
                Slice any two dimensions on demand to isolate granular mix and rate pockets
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <SelectMenu
                ariaLabel="Dimension 1"
                value={dim1}
                options={dim1Options}
                onChange={setDim1}
                variant="pill"
              />
              <span className="text-xs font-medium text-[var(--text-tertiary)]">×</span>
              <SelectMenu
                ariaLabel="Dimension 2"
                value={dim2}
                options={dim2Options}
                onChange={setDim2}
                variant="pill"
              />
              <button
                type="button"
                disabled={drillLoading}
                onClick={() => void handleRunDrill()}
                className="inline-flex items-center gap-1.5 rounded-full bg-[var(--action-bg)] px-4 py-1.5 text-xs font-medium text-[var(--action-fg)] shadow-[0_1px_3px_rgba(0,0,0,0.16)] transition-all hover:bg-[var(--action-hover)] active:scale-[0.98] disabled:opacity-50"
              >
                <Play strokeWidth={1.75} className="h-3 w-3" />
                {drillLoading ? "Running..." : "Run Drill"}
              </button>
              {drillBridge && (
                <button
                  type="button"
                  onClick={() => onViewSql(drillBridge.sql_receipt)}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition-all hover:border-[var(--border-strong)] active:scale-[0.98]"
                >
                  <Code2 strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--sap-fg)]" />
                  View SQL
                </button>
              )}
            </div>
          </div>

          {drillError && (
            <div className="pulse-badge-risk mb-4 rounded-2xl px-4 py-2.5 text-xs font-medium">
              {drillError}
            </div>
          )}

          {drillBridge && (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
              <div className="lg:col-span-5">
                <EChartBox option={build2DBarOption(drillBridge, theme)} height={315} />
              </div>
              <div className="overflow-x-auto lg:col-span-7">
                <table className="w-full border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                      <th className="px-2.5 py-2.5 text-left">2D Pocket ({drillBridge.dimension})</th>
                      <th className="px-2.5 py-2.5 text-right">Base Share</th>
                      <th className="px-2.5 py-2.5 text-right">Curr Share</th>
                      <th className="px-2.5 py-2.5 text-right">Base Rate</th>
                      <th className="px-2.5 py-2.5 text-right">Curr Rate</th>
                      <th className="px-2.5 py-2.5 text-right">Mix bps</th>
                      <th className="px-2.5 py-2.5 text-right">Rate bps</th>
                      <th className="px-2.5 py-2.5 text-right">Total bps</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {drillBridge.segments.slice(0, 12).map((seg) => (
                      <tr key={seg.segment} className="transition-colors hover:bg-[var(--bg-recessed-soft)]">
                        <td className="px-2.5 py-2.5 font-semibold text-[var(--text-primary)]">{seg.segment}</td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                          {seg.base_share_pct.toFixed(2)}%
                        </td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                          {seg.curr_share_pct.toFixed(2)}%
                        </td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-secondary)]">
                          {seg.base_rate_pct.toFixed(2)}%
                        </td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right text-[var(--text-primary)]">
                          {seg.curr_rate_pct.toFixed(2)}%
                        </td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right font-medium text-[var(--mix-fg)]">
                          {seg.mix_effect_bps >= 0 ? "+" : ""}
                          {seg.mix_effect_bps.toFixed(2)}
                        </td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right font-medium text-[var(--sap-fg)]">
                          {seg.rate_effect_bps >= 0 ? "+" : ""}
                          {seg.rate_effect_bps.toFixed(2)}
                        </td>
                        <td className="tabular-nums px-2.5 py-2.5 text-right font-semibold text-[var(--text-primary)]">
                          {seg.total_effect_bps >= 0 ? "+" : ""}
                          {seg.total_effect_bps.toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
