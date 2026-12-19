import { useEffect, useState } from "react";
import { Code2, Shield } from "lucide-react";
import { transpileSql } from "../api";
import type { SanityReport, SqlDialect, SqlReceipt } from "../types";
import { SelectMenu } from "./SelectMenu";
import { SqlCodeBlock } from "./SqlCodeBlock";

interface SanityTabProps {
  sanity: SanityReport;
  zeroPiiExtractSql: string;
  defaultDialect: SqlDialect;
  availableDialects: SqlDialect[];
  onViewSql: (receipt: SqlReceipt) => void;
}

interface NullSpikeItem {
  dimension: string;
  offending_segment: string;
  base_null_pct: number;
  curr_null_pct: number;
  delta_pp: number;
  curr_null_rows: number;
}

const DIALECT_LABELS: Record<SqlDialect, string> = {
  tsql: "T-SQL",
  postgres: "PostgreSQL",
  snowflake: "Snowflake",
  bigquery: "BigQuery",
  duckdb: "DuckDB"
};

function statusPill(status: string): string {
  if (status === "PASS") {
    return "pulse-badge-em";
  }
  if (status === "WARN") {
    return "pulse-badge-warn";
  }
  if (status === "FAIL") {
    return "pulse-badge-risk";
  }
  return "pulse-badge-mix";
}

export function SanityTab({
  sanity,
  zeroPiiExtractSql,
  defaultDialect,
  availableDialects,
  onViewSql
}: SanityTabProps) {
  const [extractDialect, setExtractDialect] = useState<SqlDialect>(defaultDialect);
  const [extractSql, setExtractSql] = useState<string>(zeroPiiExtractSql);
  const [loadingSql, setLoadingSql] = useState<boolean>(false);

  useEffect(() => {
    setExtractDialect(defaultDialect);
    setExtractSql(zeroPiiExtractSql);
  }, [defaultDialect, zeroPiiExtractSql]);

  const handleExtractDialectChange = async (dialect: SqlDialect) => {
    setExtractDialect(dialect);
    if (dialect === defaultDialect) {
      setExtractSql(zeroPiiExtractSql);
      return;
    }
    setLoadingSql(true);
    try {
      const res = await transpileSql(zeroPiiExtractSql, dialect);
      setExtractSql(res.transpiled_sql);
    } finally {
      setLoadingSql(false);
    }
  };

  const nullCheck = sanity.checks.find((c) => c.check_id === "dimension_null_spike");
  const spikes = (nullCheck?.details?.spikes as NullSpikeItem[] | undefined) ?? [];
  const dialectOptions = availableDialects.map((d) => ({
    value: d,
    label: DIALECT_LABELS[d]
  }));

  return (
    <div className="space-y-5">
      <div className="pulse-card p-6">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
              Pre-Diagnostic Data Integrity Checks
            </h3>
            <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
              Inspect silent schema drift, NULL spikes, and impossible DPD transitions before client review
            </p>
          </div>
          <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusPill(sanity.overall_status)}`}>
            Overall: {sanity.overall_status}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                <th className="px-3 py-2.5 text-left">Check ID</th>
                <th className="px-3 py-2.5 text-left">Title</th>
                <th className="px-3 py-2.5 text-center">Status</th>
                <th className="px-3 py-2.5 text-left">Summary</th>
                <th className="px-3 py-2.5 text-right">SQL Audit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {sanity.checks.map((chk) => (
                <tr key={chk.check_id} className="transition-colors hover:bg-[var(--bg-recessed-soft)]">
                  <td className="px-3 py-3 font-mono font-semibold text-[var(--text-primary)]">{chk.check_id}</td>
                  <td className="px-3 py-3 font-medium text-[var(--text-primary)]">{chk.title}</td>
                  <td className="px-3 py-3 text-center">
                    <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${statusPill(chk.status)}`}>
                      {chk.status}
                    </span>
                  </td>
                  <td className="px-3 py-3 text-[var(--text-secondary)]">{chk.summary}</td>
                  <td className="px-3 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => onViewSql(chk.sql_receipt)}
                      className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition-all hover:border-[var(--border-strong)] active:scale-[0.98]"
                    >
                      <Code2 strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--sap-fg)]" />
                      View SQL
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {spikes.length > 0 && (
        <div className="pulse-card p-6">
          <div className="mb-3">
            <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
              Dimension NULL Spike Attribution
            </h3>
            <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
              Top segments driving missingness shifts between base and current snapshots
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                  <th className="px-3 py-2.5 text-left">Dimension</th>
                  <th className="px-3 py-2.5 text-left">Offending Segment</th>
                  <th className="px-3 py-2.5 text-right">Base NULL %</th>
                  <th className="px-3 py-2.5 text-right">Curr NULL %</th>
                  <th className="px-3 py-2.5 text-right">Delta (pp)</th>
                  <th className="px-3 py-2.5 text-right">Curr NULL Rows</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {spikes.map((sp, idx) => (
                  <tr key={`${sp.dimension}:${sp.offending_segment}:${idx}`} className="transition-colors hover:bg-[var(--bg-recessed-soft)]">
                    <td className="px-3 py-2.5 font-semibold text-[var(--text-primary)]">{sp.dimension}</td>
                    <td className="px-3 py-2.5 text-[var(--text-secondary)]">{sp.offending_segment}</td>
                    <td className="tabular-nums px-3 py-2.5 text-right text-[var(--text-secondary)]">
                      {sp.base_null_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-3 py-2.5 text-right font-semibold text-[var(--warn-fg)]">
                      {sp.curr_null_pct.toFixed(2)}%
                    </td>
                    <td className="tabular-nums px-3 py-2.5 text-right">
                      <span className="pulse-badge-warn inline-block rounded-full px-2 py-0.5 text-[11px] font-semibold">
                        +{sp.delta_pp.toFixed(2)} pp
                      </span>
                    </td>
                    <td className="tabular-nums px-3 py-2.5 text-right text-[var(--text-secondary)]">
                      {sp.curr_null_rows.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="pulse-card p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <span className="pulse-badge-em flex h-9 w-9 items-center justify-center rounded-xl">
              <Shield strokeWidth={1.75} className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-[16px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                Bank VDI Zero-PII Aggregate Extract SQL
              </h3>
              <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
                Aggregates all dimensions with zero customer IDs or PII — ready to feed into pre_aggregated mode
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            {loadingSql && <span className="text-xs text-[var(--sap-fg)]">Updating...</span>}
            <SelectMenu
              ariaLabel="Zero-PII Extract Dialect"
              value={extractDialect}
              options={dialectOptions}
              onChange={(d) => void handleExtractDialectChange(d)}
              align="right"
              variant="pill"
            />
          </div>
        </div>
        <SqlCodeBlock
          sql={extractSql}
          dialect={extractDialect}
          containerClassName="max-h-96"
        />
      </div>
    </div>
  );
}
