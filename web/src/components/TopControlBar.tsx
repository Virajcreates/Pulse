import { useEffect, useRef, useState } from "react";
import { ArrowRight, ChevronDown, Download, FileSpreadsheet, FileText, Moon, Sun, Terminal } from "lucide-react";
import { exportDownloadUrl } from "../api";
import type { MetaResponse, SanityReport, SqlDialect, ThemeMode, WorkbenchTab } from "../types";
import { PulseLogo } from "./PulseLogo";
import { SelectMenu } from "./SelectMenu";

interface TopControlBarProps {
  meta: MetaResponse;
  baseMonth: string;
  currMonth: string;
  dialect: SqlDialect;
  sanity: SanityReport | null;
  loading: boolean;
  theme: ThemeMode;
  onBaseChange: (month: string) => void;
  onCurrChange: (month: string) => void;
  onDialectChange: (dialect: SqlDialect) => void;
  onToggleTheme: () => void;
  onJumpToSanity: (tab: WorkbenchTab) => void;
}

const DIALECT_NAMES: Record<SqlDialect, string> = {
  tsql: "T-SQL",
  postgres: "Postgres",
  snowflake: "Snowflake",
  bigquery: "BigQuery",
  duckdb: "DuckDB"
};

export function TopControlBar({
  meta,
  baseMonth,
  currMonth,
  dialect,
  sanity,
  loading,
  theme,
  onBaseChange,
  onCurrChange,
  onDialectChange,
  onToggleTheme,
  onJumpToSanity
}: TopControlBarProps) {
  const [exportOpen, setExportOpen] = useState<boolean>(false);
  const exportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!exportOpen) {
      return;
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (exportRef.current && !exportRef.current.contains(event.target as Node)) {
        setExportOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setExportOpen(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [exportOpen]);

  const status = sanity?.overall_status ?? "PASS";
  const badgeClasses =
    status === "FAIL"
      ? "pulse-badge-risk"
      : status === "WARN"
        ? "pulse-badge-warn"
        : "pulse-badge-em";

  const dotColor =
    status === "FAIL"
      ? "bg-[#EF4444] animate-pulse"
      : status === "WARN"
        ? "bg-[#F59E0B]"
        : "bg-[#10B981]";

  const baseOptions = meta.available_months.map((m) => ({
    value: m,
    label: m,
    disabled: m === currMonth
  }));

  const currOptions = meta.available_months.map((m) => ({
    value: m,
    label: m,
    disabled: m === baseMonth
  }));

  const dialectOptions = meta.available_dialects.map((d) => ({
    value: d,
    label: DIALECT_NAMES[d]
  }));

  return (
    <header className="pulse-topbar sticky top-0 z-40">
      <div className="mx-auto flex min-h-16 max-w-[1380px] flex-wrap items-center justify-between gap-3 px-6 py-2">
        <div className="flex items-center gap-3.5">
          <PulseLogo />
          <span className="h-5 w-px bg-[var(--border-card)]" />
          <div className="flex items-center gap-2">
            <span className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">
              {meta.project_name}
            </span>
            <span className="rounded-full border border-[var(--border-subtle)] bg-[var(--bg-recessed)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--text-secondary)]">
              {meta.source_mode === "loan_tape" ? "Loan Tape" : "Zero-PII Aggregate"}
            </span>
            {loading && (
              <span className="pulse-badge-sap inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
                Updating
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 rounded-full border border-[var(--border-card)] bg-[var(--bg-card)] px-1.5 py-1 shadow-[0_1px_2px_rgba(0,0,0,0.04)]">
            <SelectMenu
              ariaLabel="Base Month"
              value={baseMonth}
              options={baseOptions}
              onChange={onBaseChange}
              variant="ghost"
            />
            <ArrowRight strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--text-tertiary)]" />
            <SelectMenu
              ariaLabel="Current Month"
              value={currMonth}
              options={currOptions}
              onChange={onCurrChange}
              variant="ghost"
            />
          </div>

          <SelectMenu
            ariaLabel="Global SQL Dialect"
            value={dialect}
            options={dialectOptions}
            onChange={onDialectChange}
            align="right"
            variant="pill"
          />

          {sanity && (
            <button
              type="button"
              onClick={() => onJumpToSanity("sanity")}
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] font-medium transition-all hover:opacity-90 active:scale-[0.98] ${badgeClasses}`}
            >
              <span className={`h-2 w-2 rounded-full ${dotColor}`} />
              Sanity: {status}
            </button>
          )}

          <button
            type="button"
            aria-label={theme === "light" ? "Switch to Obsidian Pro dark theme" : "Switch to Titanium Porcelain light theme"}
            onClick={onToggleTheme}
            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-[var(--border-card)] bg-[var(--bg-card)] text-[var(--text-secondary)] shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-[var(--border-strong)] hover:text-[var(--text-primary)] active:scale-[0.96]"
          >
            {theme === "light" ? (
              <Moon strokeWidth={1.75} className="h-3.5 w-3.5" />
            ) : (
              <Sun strokeWidth={1.75} className="h-3.5 w-3.5 text-[#FBBF24]" />
            )}
          </button>

          <div ref={exportRef} className="relative">
            <button
              type="button"
              aria-expanded={exportOpen}
              onClick={() => setExportOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--btn-primary-bg)] px-4 py-1.5 text-[12px] font-medium text-[var(--btn-primary-fg)] shadow-[0_1px_3px_rgba(0,0,0,0.12)] transition-all hover:bg-[var(--btn-primary-hover)] active:scale-[0.98]"
            >
              <Download strokeWidth={1.75} className="h-3.5 w-3.5 text-[#10B981]" />
              Export Pack
              <ChevronDown
                strokeWidth={1.75}
                className={`h-3.5 w-3.5 opacity-60 transition-transform duration-150 ${
                  exportOpen ? "rotate-180" : ""
                }`}
              />
            </button>

            {exportOpen && (
              <div className="pulse-popover absolute right-0 z-50 mt-2 w-60 rounded-2xl p-1.5">
                <a
                  href={exportDownloadUrl("excel", baseMonth, currMonth, dialect)}
                  onClick={() => setExportOpen(false)}
                  className="group flex items-center gap-3 rounded-xl px-3 py-2 text-[13px] transition-colors hover:bg-[var(--action-bg)] hover:text-white"
                >
                  <FileSpreadsheet strokeWidth={1.5} className="h-4 w-4 text-[var(--em-fg)] group-hover:text-white" />
                  <div>
                    <div className="font-medium text-[var(--text-primary)] group-hover:text-white">
                      Excel Bridge (.xlsx)
                    </div>
                    <div className="text-[11px] text-[var(--text-tertiary)] group-hover:text-white/80">
                      5-tab live formula workbook
                    </div>
                  </div>
                </a>
                <a
                  href={exportDownloadUrl("sql", baseMonth, currMonth, dialect)}
                  onClick={() => setExportOpen(false)}
                  className="group flex items-center gap-3 rounded-xl px-3 py-2 text-[13px] transition-colors hover:bg-[var(--action-bg)] hover:text-white"
                >
                  <Terminal strokeWidth={1.5} className="h-4 w-4 text-[var(--sap-fg)] group-hover:text-white" />
                  <div>
                    <div className="font-medium text-[var(--text-primary)] group-hover:text-white">
                      SQL Audit Pack (.sql)
                    </div>
                    <div className="text-[11px] text-[var(--text-tertiary)] group-hover:text-white/80">
                      Warehouse verification script
                    </div>
                  </div>
                </a>
                <a
                  href={exportDownloadUrl("memo", baseMonth, currMonth, dialect)}
                  onClick={() => setExportOpen(false)}
                  className="group flex items-center gap-3 rounded-xl px-3 py-2 text-[13px] transition-colors hover:bg-[var(--action-bg)] hover:text-white"
                >
                  <FileText strokeWidth={1.5} className="h-4 w-4 text-[var(--text-secondary)] group-hover:text-white" />
                  <div>
                    <div className="font-medium text-[var(--text-primary)] group-hover:text-white">
                      Executive Memo (.html)
                    </div>
                    <div className="text-[11px] text-[var(--text-tertiary)] group-hover:text-white/80">
                      Print-ready A4 offline brief
                    </div>
                  </div>
                </a>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
