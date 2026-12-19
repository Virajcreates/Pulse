import { useEffect, useState } from "react";
import { Database, X } from "lucide-react";
import { transpileSql } from "../api";
import type { SqlDialect, SqlReceipt } from "../types";
import { SelectMenu } from "./SelectMenu";
import { SqlCodeBlock } from "./SqlCodeBlock";

interface SqlDrawerProps {
  receipt: SqlReceipt | null;
  availableDialects: SqlDialect[];
  onClose: () => void;
}

const DIALECT_LABELS: Record<SqlDialect, string> = {
  tsql: "T-SQL (SQL Server)",
  postgres: "PostgreSQL",
  snowflake: "Snowflake",
  bigquery: "BigQuery",
  duckdb: "DuckDB"
};

function fmtInrCr(val: number): string {
  return `INR ${(val / 1e7).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Cr`;
}

export function SqlDrawer({ receipt, availableDialects, onClose }: SqlDrawerProps) {
  const [selectedDialect, setSelectedDialect] = useState<SqlDialect>("tsql");
  const [sqlText, setSqlText] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!receipt) {
      return;
    }
    setSelectedDialect(receipt.target_dialect);
    setSqlText(receipt.transpiled_sql);
    setError(null);
  }, [receipt]);

  useEffect(() => {
    if (!receipt) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [receipt, onClose]);

  if (!receipt) {
    return null;
  }

  const handleDialectChange = async (dialect: SqlDialect) => {
    setSelectedDialect(dialect);
    if (dialect === receipt.target_dialect) {
      setSqlText(receipt.transpiled_sql);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await transpileSql(receipt.duckdb_sql, dialect);
      setSqlText(res.transpiled_sql);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to transpile SQL");
    } finally {
      setLoading(false);
    }
  };

  const rec = receipt.reconciliation;
  const dialectOptions = availableDialects.map((d) => ({
    value: d,
    label: DIALECT_LABELS[d]
  }));

  return (
    <div
      className="fixed inset-0 z-50 bg-black/30 backdrop-blur-[3px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="pulse-popover fixed bottom-3 right-3 top-3 flex w-[calc(100%-1.5rem)] max-w-[660px] flex-col overflow-hidden rounded-[22px]">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-6 py-4">
          <div className="flex items-center gap-3">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[var(--bg-recessed)]">
              <Database strokeWidth={1.5} className="h-4 w-4 text-[var(--em-fg)]" />
            </span>
            <div>
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                {receipt.title}
              </h3>
              <p className="font-mono text-[11px] text-[var(--text-tertiary)]">{receipt.receipt_id}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full bg-[var(--bg-recessed)] p-1.5 text-[var(--text-secondary)] transition-all hover:text-[var(--text-primary)] active:scale-[0.96]"
          >
            <X strokeWidth={1.75} className="h-4 w-4" />
          </button>
        </div>

        {rec && (
          <div className="grid grid-cols-2 gap-2.5 border-b border-[var(--border-subtle)] px-6 py-3.5 sm:grid-cols-4">
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-recessed-soft)] px-3 py-2">
              <div className="text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                Rows
              </div>
              <div className="tabular-nums mt-0.5 text-[13px] font-semibold text-[var(--text-primary)]">
                {rec.row_count.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-recessed-soft)] px-3 py-2">
              <div className="text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                Base POS
              </div>
              <div className="tabular-nums mt-0.5 text-[13px] font-semibold text-[var(--text-primary)]">
                {fmtInrCr(rec.base_exposure)}
              </div>
            </div>
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-recessed-soft)] px-3 py-2">
              <div className="text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                Curr POS
              </div>
              <div className="tabular-nums mt-0.5 text-[13px] font-semibold text-[var(--text-primary)]">
                {fmtInrCr(rec.curr_exposure)}
              </div>
            </div>
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-recessed-soft)] px-3 py-2">
              <div className="text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--text-tertiary)]">
                Headline Delta
              </div>
              <div className="tabular-nums mt-0.5 text-[13px] font-semibold text-[var(--text-primary)]">
                {rec.headline_delta_bps >= 0 ? "+" : ""}
                {rec.headline_delta_bps.toFixed(2)} bps
              </div>
            </div>
          </div>
        )}

        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-6 py-3">
          <div className="flex items-center gap-3">
            <span className="text-[12px] font-medium text-[var(--text-secondary)]">
              Target Warehouse Dialect
            </span>
            <SelectMenu
              ariaLabel="Target Warehouse Dialect"
              value={selectedDialect}
              options={dialectOptions}
              onChange={(d) => void handleDialectChange(d)}
              variant="pill"
            />
            {loading && <span className="text-[12px] text-[var(--sap-fg)]">Transpiling...</span>}
          </div>
        </div>

        <div className="flex min-h-0 flex-1 flex-col bg-[var(--bg-recessed-soft)] p-4">
          {error ? (
            <div className="pulse-badge-risk rounded-2xl p-3.5 text-xs font-medium">
              {error}
            </div>
          ) : (
            <SqlCodeBlock
              sql={sqlText}
              dialect={selectedDialect}
              containerClassName="min-h-0 flex-1"
            />
          )}
        </div>
      </div>
    </div>
  );
}
