import { useCallback, useEffect, useState } from "react";
import { ArrowRightLeft, GitCompareArrows, ShieldCheck, TrendingUp, type LucideIcon } from "lucide-react";
import { fetchDiagnosis, fetchMeta } from "./api";
import { ExecutiveSummaryStrip } from "./components/ExecutiveSummaryStrip";
import { KitagawaTab } from "./components/KitagawaTab";
import { RollRateTab } from "./components/RollRateTab";
import { SanityTab } from "./components/SanityTab";
import { SqlDrawer } from "./components/SqlDrawer";
import { TopControlBar } from "./components/TopControlBar";
import { VintageTab } from "./components/VintageTab";
import type { DiagnosticResult, MetaResponse, SqlDialect, SqlReceipt, ThemeMode, WorkbenchTab } from "./types";

const TABS: Array<{
  id: WorkbenchTab;
  label: string;
  icon: LucideIcon;
}> = [
  { id: "kitagawa", label: "Mix vs. Rate Bridge", icon: GitCompareArrows },
  { id: "vintage", label: "Vintage & FPD", icon: TrendingUp },
  { id: "rollrate", label: "Roll Rates", icon: ArrowRightLeft },
  { id: "sanity", label: "Data Sanity & Zero-PII Extract", icon: ShieldCheck }
];

function getInitialTheme(): ThemeMode {
  try {
    const stored = window.localStorage.getItem("pulse_theme");
    if (stored === "dark" || stored === "light") {
      return stored;
    }
  } catch {
    return "light";
  }
  return "light";
}

export default function App() {
  const [theme, setTheme] = useState<ThemeMode>(getInitialTheme);
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [baseMonth, setBaseMonth] = useState<string>("");
  const [currMonth, setCurrMonth] = useState<string>("");
  const [dialect, setDialect] = useState<SqlDialect>("tsql");
  const [result, setResult] = useState<DiagnosticResult | null>(null);
  const [activeTab, setActiveTab] = useState<WorkbenchTab>("kitagawa");
  const [drawerReceipt, setDrawerReceipt] = useState<SqlReceipt | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (theme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    try {
      window.localStorage.setItem("pulse_theme", theme);
    } catch {
      return;
    }
  }, [theme]);

  const loadDiagnosis = useCallback(async (b: string, c: string, d: SqlDialect) => {
    setLoading(true);
    setError(null);
    try {
      const diag = await fetchDiagnosis(b, c, d);
      setResult(diag);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run diagnosis");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const m = await fetchMeta();
        if (!active) {
          return;
        }
        setMeta(m);
        setBaseMonth(m.default_base_month);
        setCurrMonth(m.default_curr_month);
        setDialect(m.default_dialect);
        if (m.default_base_month && m.default_curr_month) {
          await loadDiagnosis(m.default_base_month, m.default_curr_month, m.default_dialect);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load metadata");
          setLoading(false);
        }
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, [loadDiagnosis]);

  const handleBaseChange = (nextBase: string) => {
    setBaseMonth(nextBase);
    void loadDiagnosis(nextBase, currMonth, dialect);
  };

  const handleCurrChange = (nextCurr: string) => {
    setCurrMonth(nextCurr);
    void loadDiagnosis(baseMonth, nextCurr, dialect);
  };

  const handleDialectChange = (nextDialect: SqlDialect) => {
    setDialect(nextDialect);
    void loadDiagnosis(baseMonth, currMonth, nextDialect);
  };

  const handleToggleTheme = () => {
    setTheme((prev) => (prev === "light" ? "dark" : "light"));
  };

  if (!meta) {
    return (
      <div className="pulse-canvas flex min-h-screen items-center justify-center p-6">
        {error ? (
          <div className="pulse-badge-risk rounded-2xl px-5 py-3.5 text-sm font-medium">
            {error}
          </div>
        ) : (
          <div className="text-sm font-medium text-[var(--text-secondary)]">
            Loading Pulse workbench...
          </div>
        )}
      </div>
    );
  }

  const sanityStatus = result?.sanity.overall_status ?? "PASS";

  return (
    <div className="pulse-canvas min-h-screen text-[var(--text-primary)]">
      <TopControlBar
        meta={meta}
        baseMonth={baseMonth}
        currMonth={currMonth}
        dialect={dialect}
        sanity={result?.sanity ?? null}
        loading={loading}
        theme={theme}
        onBaseChange={handleBaseChange}
        onCurrChange={handleCurrChange}
        onDialectChange={handleDialectChange}
        onToggleTheme={handleToggleTheme}
        onJumpToSanity={setActiveTab}
      />

      <main className="mx-auto max-w-[1380px] space-y-5 px-6 py-6">
        {error && (
          <div className="pulse-badge-risk rounded-2xl px-4 py-3 text-[13px] font-medium">
            {error}
          </div>
        )}

        {result && (
          <>
            <ExecutiveSummaryStrip result={result} />

            <div>
              <nav
                className="inline-flex flex-wrap items-center gap-0.5 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-recessed)] p-1"
                aria-label="Diagnostic Views"
              >
                {TABS.map((tab) => {
                  const selected = activeTab === tab.id;
                  const Icon = tab.icon;
                  const showSanityDot = tab.id === "sanity" && sanityStatus !== "PASS";
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setActiveTab(tab.id)}
                      className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-[13px] font-medium transition-all ${
                        selected
                          ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-pill-active)]"
                          : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      <Icon
                        strokeWidth={1.5}
                        className={`h-4 w-4 ${selected ? "text-[var(--em-fg)]" : "text-[var(--text-tertiary)]"}`}
                      />
                      <span>{tab.label}</span>
                      {showSanityDot && (
                        <span
                          className={`h-2 w-2 rounded-full ${
                            sanityStatus === "FAIL" ? "bg-[#EF4444]" : "bg-[#F59E0B]"
                          }`}
                        />
                      )}
                    </button>
                  );
                })}
              </nav>
            </div>

            {activeTab === "kitagawa" && (
              <KitagawaTab
                summary={result.kitagawa}
                sourceMode={result.source_mode}
                dimensions={meta.dimensions}
                baseMonth={baseMonth}
                currMonth={currMonth}
                dialect={dialect}
                theme={theme}
                onViewSql={setDrawerReceipt}
              />
            )}

            {activeTab === "vintage" && (
              <VintageTab
                vintage={result.vintage}
                theme={theme}
                onViewSql={setDrawerReceipt}
              />
            )}

            {activeTab === "rollrate" && (
              <RollRateTab
                rollrate={result.rollrate}
                theme={theme}
                onViewSql={setDrawerReceipt}
              />
            )}

            {activeTab === "sanity" && (
              <SanityTab
                sanity={result.sanity}
                zeroPiiExtractSql={result.zero_pii_extract_sql}
                defaultDialect={dialect}
                availableDialects={meta.available_dialects}
                onViewSql={setDrawerReceipt}
              />
            )}
          </>
        )}
      </main>

      <SqlDrawer
        receipt={drawerReceipt}
        availableDialects={meta.available_dialects}
        onClose={() => setDrawerReceipt(null)}
      />
    </div>
  );
}
