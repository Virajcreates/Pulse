import { Fragment, useState, type ReactNode } from "react";
import { ChevronDown, FileText } from "lucide-react";
import type { DiagnosticResult } from "../types";

interface ExecutiveSummaryStripProps {
  result: DiagnosticResult;
}

function fmtInrCr(amount: number): string {
  return `INR ${(amount / 1e7).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Cr`;
}

function fmtSharePct(part: number, total: number): string {
  if (Math.abs(total) < 1e-12) {
    return "0.0%";
  }
  return `${((part / total) * 100).toFixed(1)}%`;
}

function renderCodeTokens(text: string, keyPrefix: string): ReactNode[] {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={`${keyPrefix}-c-${idx}`}
          className="tabular-nums rounded-md border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-1.5 py-0.5 font-mono text-[11px] font-medium text-[var(--text-primary)]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={`${keyPrefix}-t-${idx}`}>{part}</Fragment>;
  });
}

function renderInlineMarkdown(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      const inner = part.slice(2, -2);
      return (
        <strong key={`b-${idx}`} className="font-semibold text-[var(--text-primary)]">
          {renderCodeTokens(inner, `b-${idx}`)}
        </strong>
      );
    }
    return <Fragment key={`p-${idx}`}>{renderCodeTokens(part, `p-${idx}`)}</Fragment>;
  });
}

function NarrativeMarkdown({ markdown }: { markdown: string }) {
  const lines = markdown.split(/\r?\n/);
  const nodes: ReactNode[] = [];
  let bulletBuffer: Array<{ indent: boolean; text: string }> = [];

  const flushBullets = (keyPrefix: string) => {
    if (bulletBuffer.length === 0) {
      return;
    }
    nodes.push(
      <ul key={`${keyPrefix}-ul`} className="my-1.5 space-y-1.5 text-[13px] leading-relaxed text-[var(--text-secondary)]">
        {bulletBuffer.map((item, idx) => (
          <li
            key={idx}
            className={`flex items-start gap-2.5 ${item.indent ? "pl-5" : "pl-1"}`}
          >
            <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--text-tertiary)] opacity-65" />
            <span>{renderInlineMarkdown(item.text)}</span>
          </li>
        ))}
      </ul>
    );
    bulletBuffer = [];
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trimEnd();
    const trimmed = line.trim();

    if (!trimmed) {
      flushBullets(`empty-${idx}`);
      return;
    }

    if (trimmed === "---") {
      flushBullets(`hr-${idx}`);
      nodes.push(<hr key={`hr-${idx}`} className="my-3 border-[var(--border-subtle)]" />);
      return;
    }

    if (trimmed.startsWith("# ")) {
      flushBullets(`h1-${idx}`);
      nodes.push(
        <h4 key={`h1-${idx}`} className="text-[15px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
          {renderInlineMarkdown(trimmed.slice(2))}
        </h4>
      );
      return;
    }

    if (trimmed.startsWith("## ")) {
      flushBullets(`h2-${idx}`);
      nodes.push(
        <h5
          key={`h2-${idx}`}
          className="mt-4 border-b border-[var(--border-subtle)] pb-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--text-tertiary)]"
        >
          {renderInlineMarkdown(trimmed.slice(3))}
        </h5>
      );
      return;
    }

    if (line.startsWith("  - ") || line.startsWith("- ")) {
      bulletBuffer.push({
        indent: line.startsWith("  - "),
        text: trimmed.slice(2)
      });
      return;
    }

    flushBullets(`p-${idx}`);
    nodes.push(
      <p key={`p-${idx}`} className="text-[13px] leading-relaxed text-[var(--text-secondary)]">
        {renderInlineMarkdown(trimmed)}
      </p>
    );
  });

  flushBullets("end");

  return <div className="space-y-1.5">{nodes}</div>;
}

export function ExecutiveSummaryStrip({ result }: ExecutiveSummaryStripProps) {
  const [briefOpen, setBriefOpen] = useState<boolean>(false);

  const k = result.kitagawa;
  const lead = k.bridges_1d[0] ?? null;

  const leadTopMix =
    lead && lead.segments.length > 0
      ? [...lead.segments].sort((a, b) => Math.abs(b.mix_effect_bps) - Math.abs(a.mix_effect_bps))[0]
      : null;

  const leadTopRate =
    lead && lead.segments.length > 0
      ? [...lead.segments].sort((a, b) => Math.abs(b.rate_effect_bps) - Math.abs(a.rate_effect_bps))[0]
      : null;

  const globalRateDifferent =
    k.top_rate_driver && lead && k.top_rate_driver.dimension !== lead.dimension
      ? k.top_rate_driver
      : null;

  const deltaPillClass =
    k.headline_delta_bps > 0
      ? "pulse-badge-risk"
      : k.headline_delta_bps < 0
        ? "pulse-badge-em"
        : "pulse-badge-mix";

  const mixBps = lead?.total_mix_bps ?? 0;
  const rateBps = lead?.total_rate_bps ?? 0;

  return (
    <section className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="pulse-card-interactive p-5">
          <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
            Headline KPI · {result.kpi_name}
          </div>
          <div className="mt-2 flex items-center gap-2.5">
            <span className="tabular-nums text-[28px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)]">
              {k.curr_rate_pct.toFixed(2)}%
            </span>
            <span className={`tabular-nums rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${deltaPillClass}`}>
              {k.headline_delta_bps >= 0 ? "+" : ""}
              {k.headline_delta_bps.toFixed(2)} bps
            </span>
          </div>
          <div className="tabular-nums mt-2.5 text-[12px] text-[var(--text-secondary)]">
            {k.base_rate_pct.toFixed(2)}% → {k.curr_rate_pct.toFixed(2)}%
          </div>
          <div className="tabular-nums mt-0.5 text-[11px] text-[var(--text-tertiary)]">
            POS {fmtInrCr(k.base_exposure)} → {fmtInrCr(k.curr_exposure)}
          </div>
        </div>

        <div className="pulse-card-interactive p-5">
          <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
            Mix Effect · {lead?.dimension ?? "N/A"}
          </div>
          <div className="mt-2 flex items-center gap-2.5">
            <span className="tabular-nums text-[28px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)]">
              {mixBps >= 0 ? "+" : ""}
              {mixBps.toFixed(2)}
            </span>
            <span className="pulse-badge-mix tabular-nums rounded-full px-2.5 py-0.5 text-[12px] font-semibold">
              bps · {fmtSharePct(mixBps, k.headline_delta_bps)}
            </span>
          </div>
          <div className="tabular-nums mt-2.5 truncate text-[12px] text-[var(--text-secondary)]">
            {leadTopMix
              ? `Lead segment: ${leadTopMix.segment}`
              : "No mix segments"}
          </div>
          <div className="tabular-nums mt-0.5 text-[11px] text-[var(--text-tertiary)]">
            {leadTopMix
              ? `Contribution: ${leadTopMix.mix_effect_bps >= 0 ? "+" : ""}${leadTopMix.mix_effect_bps.toFixed(1)} bps`
              : "—"}
          </div>
        </div>

        <div className="pulse-card-interactive p-5">
          <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
            Rate Effect · {lead?.dimension ?? "N/A"}
          </div>
          <div className="mt-2 flex items-center gap-2.5">
            <span className="tabular-nums text-[28px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)]">
              {rateBps >= 0 ? "+" : ""}
              {rateBps.toFixed(2)}
            </span>
            <span className="pulse-badge-sap tabular-nums rounded-full px-2.5 py-0.5 text-[12px] font-semibold">
              bps · {fmtSharePct(rateBps, k.headline_delta_bps)}
            </span>
          </div>
          <div className="tabular-nums mt-2.5 truncate text-[12px] text-[var(--text-secondary)]">
            {leadTopRate
              ? `Lead segment: ${leadTopRate.segment} (${leadTopRate.rate_effect_bps >= 0 ? "+" : ""}${leadTopRate.rate_effect_bps.toFixed(1)} bps)`
              : "No rate segments"}
          </div>
          <div className="tabular-nums mt-0.5 truncate text-[11px] text-[var(--text-tertiary)]">
            {globalRateDifferent
              ? `Global #1: ${globalRateDifferent.dimension}=${globalRateDifferent.segment} (${globalRateDifferent.effect_bps >= 0 ? "+" : ""}${globalRateDifferent.effect_bps.toFixed(1)} bps)`
              : "Within primary ranked dimension"}
          </div>
        </div>

        <div className="pulse-card-interactive p-5">
          <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
            Reconciliation Check
          </div>
          <div className="mt-2 flex items-center gap-2.5">
            <span className="tabular-nums text-[28px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)]">
              {k.max_reconciliation_residual_bps.toFixed(2)} bps
            </span>
            <span className="pulse-badge-em rounded-full px-2.5 py-0.5 text-[11px] font-semibold">
              Verified
            </span>
          </div>
          <div className="tabular-nums mt-2.5 text-[12px] text-[var(--text-secondary)]">
            Exact residual: {k.max_reconciliation_residual_bps.toExponential(2)} bps
          </div>
          <div className="tabular-nums mt-0.5 text-[11px] text-[var(--text-tertiary)]">
            Engine runtime: {result.execution_time_ms.toFixed(1)} ms
          </div>
        </div>
      </div>

      <div className="pulse-card overflow-hidden">
        <button
          type="button"
          onClick={() => setBriefOpen((prev) => !prev)}
          className="flex w-full items-center justify-between px-5 py-3.5 text-left transition-colors hover:bg-[var(--bg-recessed-soft)]"
        >
          <span className="flex items-center gap-3">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[var(--bg-recessed)]">
              <FileText strokeWidth={1.5} className="h-4 w-4 text-[var(--em-fg)]" />
            </span>
            <div>
              <div className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">
                CRO Executive Brief
              </div>
              <div className="text-[12px] text-[var(--text-tertiary)]">
                Deterministic boardroom synthesis · {result.base_month} vs {result.curr_month}
              </div>
            </div>
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-3 py-1 text-[12px] font-medium text-[var(--text-primary)]">
            <span>{briefOpen ? "Hide" : "Read Brief"}</span>
            <ChevronDown
              strokeWidth={1.75}
              className={`h-3.5 w-3.5 text-[var(--text-tertiary)] transition-transform duration-200 ${
                briefOpen ? "rotate-180" : ""
              }`}
            />
          </span>
        </button>
        {briefOpen && (
          <div className="border-t border-[var(--border-subtle)] px-6 py-5">
            <NarrativeMarkdown markdown={result.narrative_markdown} />
          </div>
        )}
      </div>
    </section>
  );
}
