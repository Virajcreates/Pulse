export type SqlDialect = "tsql" | "postgres" | "snowflake" | "bigquery" | "duckdb";

export interface DimensionMeta {
  name: string;
  label: string;
}

export interface MetaResponse {
  project_name: string;
  kpi_name: string;
  source_mode: "loan_tape" | "pre_aggregated";
  default_dialect: SqlDialect;
  available_dialects: SqlDialect[];
  available_months: string[];
  default_base_month: string;
  default_curr_month: string;
  dimensions: DimensionMeta[];
}

export interface ReconciliationMeta {
  row_count: number;
  base_exposure: number;
  curr_exposure: number;
  base_rate_pct: number;
  curr_rate_pct: number;
  headline_delta_bps: number;
}

export interface SqlReceipt {
  receipt_id: string;
  title: string;
  duckdb_sql: string;
  transpiled_sql: string;
  target_dialect: SqlDialect;
  reconciliation: ReconciliationMeta | null;
}

export interface SanityCheckResult {
  check_id: string;
  title: string;
  status: "PASS" | "WARN" | "FAIL" | "SKIP";
  summary: string;
  details: Record<string, unknown>;
  sql_receipt: SqlReceipt;
}

export interface SanityReport {
  overall_status: "PASS" | "WARN" | "FAIL";
  checks: SanityCheckResult[];
}

export interface KitagawaSegment {
  segment: string;
  base_exposure: number;
  curr_exposure: number;
  base_share_pct: number;
  curr_share_pct: number;
  base_rate_pct: number;
  curr_rate_pct: number;
  mix_effect_bps: number;
  rate_effect_bps: number;
  total_effect_bps: number;
  base_accounts: number;
  curr_accounts: number;
}

export interface KitagawaBridge {
  dimension: string;
  base_month: string;
  curr_month: string;
  base_exposure: number;
  curr_exposure: number;
  base_rate_pct: number;
  curr_rate_pct: number;
  headline_delta_bps: number;
  total_mix_bps: number;
  total_rate_bps: number;
  reconciliation_residual_bps: number;
  explanatory_power_score: number;
  segments: KitagawaSegment[];
  sql_receipt: SqlReceipt;
}

export interface KitagawaDriver {
  dimension: string;
  segment: string;
  effect_type: "mix" | "rate";
  effect_bps: number;
  base_share_pct: number;
  curr_share_pct: number;
  base_rate_pct: number;
  curr_rate_pct: number;
}

export interface KitagawaSummary {
  base_month: string;
  curr_month: string;
  base_exposure: number;
  curr_exposure: number;
  base_rate_pct: number;
  curr_rate_pct: number;
  headline_delta_bps: number;
  max_reconciliation_residual_bps: number;
  bridges_1d: KitagawaBridge[];
  top_mix_driver: KitagawaDriver | null;
  top_rate_driver: KitagawaDriver | null;
  bridge_2d: KitagawaBridge | null;
  top_2d_pocket: KitagawaSegment | null;
}

export interface VintageCell {
  origination_month: string;
  mob: number;
  exposure: number;
  account_count: number;
  dpd30_rate_pct: number;
  fpd_pos_rate_pct: number | null;
  fpd_acct_rate_pct: number | null;
}

export interface VintageBenchmarkVariance {
  mob: number;
  recent_dpd30_rate_pct: number;
  baseline_dpd30_rate_pct: number;
  delta_bps: number;
  recent_fpd_pos_rate_pct: number | null;
  baseline_fpd_pos_rate_pct: number | null;
  fpd_pos_delta_pp: number | null;
  recent_accounts: number;
  baseline_accounts: number;
}

export interface VintageAlert {
  dimension: string;
  segment: string;
  recent_cohorts_window: string;
  baseline_cohorts_window: string;
  recent_mob2_3_dpd30_pct: number;
  baseline_mob2_3_dpd30_pct: number;
  mob2_3_delta_bps: number;
  recent_fpd_pos_pct: number;
  baseline_fpd_pos_pct: number;
  fpd_pos_delta_pp: number;
  recent_fpd_acct_pct: number;
  baseline_fpd_acct_pct: number;
  fpd_acct_delta_pp: number;
  recent_accounts: number;
  severity_score: number;
}

export interface VintageReport {
  curr_month: string;
  recent_cohorts_window: string;
  baseline_cohorts_window: string;
  matrix_cells: VintageCell[];
  benchmark_variances: VintageBenchmarkVariance[];
  alerts: VintageAlert[];
  sql_receipt: SqlReceipt;
}

export interface RollRateCell {
  from_bucket: string;
  to_bucket: string;
  base_pos_pct: number;
  curr_pos_pct: number;
  delta_pos_pp: number;
  base_acct_pct: number;
  curr_acct_pct: number;
  delta_acct_pp: number;
  base_opening_pos: number;
  curr_opening_pos: number;
  base_opening_accounts: number;
  curr_opening_accounts: number;
}

export interface BottleneckSegment {
  dimension: string;
  segment: string;
  transition: string;
  base_pos_pct: number;
  curr_pos_pct: number;
  delta_pos_pp: number;
  base_acct_pct: number;
  curr_acct_pct: number;
  delta_acct_pp: number;
  base_opening_accounts: number;
  curr_opening_accounts: number;
  curr_rolled_pos: number;
}

export interface RollRateReport {
  base_month: string;
  curr_month: string;
  cells: RollRateCell[];
  headline_transitions: Record<string, RollRateCell>;
  worst_transition: string;
  bottlenecks: BottleneckSegment[];
  sql_receipt: SqlReceipt;
}

export interface DiagnosticResult {
  project_name: string;
  kpi_name: string;
  source_mode: "loan_tape" | "pre_aggregated";
  base_month: string;
  curr_month: string;
  target_dialect: SqlDialect;
  execution_time_ms: number;
  sanity: SanityReport;
  kitagawa: KitagawaSummary;
  vintage: VintageReport | null;
  rollrate: RollRateReport | null;
  zero_pii_extract_sql: string;
  narrative_markdown: string;
}

export type ThemeMode = "light" | "dark";

export type WorkbenchTab = "kitagawa" | "vintage" | "rollrate" | "sanity";
