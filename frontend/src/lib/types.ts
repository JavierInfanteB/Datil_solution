/** API contracts (mirror the backend Pydantic schemas). Decimals travel as strings. */

export type Dec = string;

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type AssetClass =
  | "EQUITY"
  | "FIXED_INCOME_GOV"
  | "FIXED_INCOME_CORP"
  | "MUTUAL_FUND"
  | "ETF"
  | "CASH_EQUIVALENT"
  | "DERIVATIVE";

export type AlertSeverity = "INFO" | "WARNING" | "CRITICAL";
export type AlertStatus = "OPEN" | "ACKNOWLEDGED" | "RESOLVED" | "OVERRIDDEN";
export type AlertType =
  | "SUITABILITY_BREACH"
  | "CONCENTRATION_LIMIT"
  | "DRAWDOWN_THRESHOLD"
  | "EXPIRATION_MATURITY"
  | "RECONCILIATION_EXCEPTION"
  | "PROFILE_EXPIRING";

export interface Alert {
  id: string;
  portfolio_id: string;
  alert_type: AlertType;
  severity: AlertSeverity;
  title: string;
  description: string | null;
  status: AlertStatus;
  resolution_notes: string | null;
  resolved_by: string | null;
  created_at: string;
  resolved_at: string | null;
  sla_due_at: string;
  sla_breached: boolean;
}

export interface AlertSummary {
  total: number;
  active: number;
  by_status: Partial<Record<AlertStatus, number>>;
  by_severity: Partial<Record<AlertSeverity, number>>;
  by_type: Partial<Record<AlertType, number>>;
  sla_breached: number;
}

export interface ScopedPortfolio {
  id: string;
  account_id: string;
  portfolio_code: string;
  portfolio_name: string;
  base_currency: string;
  strategy: string;
  benchmark_id: string | null;
  status: string;
  client_id: string;
  client_code: string;
  client_name: string;
}

export interface ClientSummary {
  id: string;
  client_code: string;
  first_name: string;
  last_name: string;
  segment: string;
  status: string;
  advisor_id: string | null;
}

export interface ValuationSummary {
  id: string;
  portfolio_id: string;
  cut_off_date: string;
  base_currency: string;
  total_asset_value: Dec;
  cash_balance: Dec;
  total_portfolio_value: Dec;
  total_cost_basis: Dec;
  unrealized_pnl: Dec;
  realized_pnl_ytd: Dec;
  twr_mtd: Dec | null;
  twr_ytd: Dec | null;
  twr_1y: Dec | null;
  twr_inception: Dec | null;
  mwr_xirr: Dec | null;
  methodology_version: string;
  calculated_at: string;
}

export interface ValuedPosition {
  instrument_id: string;
  ticker: string;
  name: string;
  asset_class: AssetClass;
  currency: string;
  quantity: Dec;
  market_price: Dec;
  fx_rate: Dec;
  accrued_interest: Dec;
  market_value: Dec;
  cost_basis: Dec;
  unrealized_pnl: Dec;
  weight_pct: Dec;
}

export interface ValuationPositions {
  snapshot_id: string;
  portfolio_id: string;
  cut_off_date: string;
  base_currency: string;
  cash_balance: Dec;
  total_portfolio_value: Dec;
  methodology_version: string;
  positions: ValuedPosition[];
}

export interface ValuationHistoryPoint {
  cut_off_date: string;
  total_portfolio_value: Dec;
  cash_balance: Dec;
  unrealized_pnl: Dec;
  twr_ytd: Dec | null;
  twr_inception: Dec | null;
}

export interface Transaction {
  id: string;
  portfolio_id: string;
  instrument_id: string | null;
  ticker: string | null;
  transaction_type: string;
  quantity: Dec;
  price: Dec;
  gross_amount: Dec;
  commission: Dec;
  tax: Dec;
  net_amount: Dec;
  currency: string;
  trade_date: string;
  settlement_date: string | null;
  status: string;
  reconciliation_status: string;
}

export type PerformancePeriod = "MTD" | "YTD" | "1Y" | "INCEPTION" | "CUSTOM";

export interface PerformanceMetrics {
  portfolio_id: string;
  period: PerformancePeriod;
  start_date: string;
  end_date: string;
  days: number;
  base_currency: string;
  start_value: Dec;
  end_value: Dec;
  net_cash_flows: Dec;
  absolute_pnl: Dec;
  realized_pnl: Dec;
  income: Dec;
  fees_and_taxes: Dec;
  unrealized_pnl_change: Dec;
  twr_pct: Dec | null;
  twr_annualized_pct: Dec | null;
  mwr_xirr_pct: Dec | null;
  benchmark_id: string | null;
  benchmark_return_pct: Dec | null;
  excess_return_pct: Dec | null;
  methodology_version: string;
}

export interface AllocationShift {
  bucket: string;
  value_a: Dec;
  value_b: Dec;
  weight_a_pct: Dec;
  weight_b_pct: Dec;
  weight_change_pp: Dec;
}

export interface Contributor {
  instrument_id: string;
  ticker: string;
  name: string;
  asset_class: AssetClass;
  value_a: Dec;
  value_b: Dec;
  value_change: Dec;
  net_cash_flow: Dec;
  contribution: Dec;
}

export interface PortfolioComparison {
  portfolio_id: string;
  base_currency: string;
  date_a: string;
  date_b: string;
  value_a: Dec;
  value_b: Dec;
  value_delta: Dec;
  value_delta_pct: Dec | null;
  net_external_cash_flows: Dec;
  absolute_pnl: Dec;
  cash_a: Dec;
  cash_b: Dec;
  allocation_shifts: AllocationShift[];
  top_contributors: Contributor[];
  top_detractors: Contributor[];
}

export type InsightSource = "LLM" | "FALLBACK";

export interface PortfolioCommentary {
  portfolio_id: string;
  as_of: string;
  period: PerformancePeriod;
  review_summary: string;
  performance_narrative: string;
  risk_and_concentration_brief: string;
  key_points: string[];
  source: InsightSource;
  model: string | null;
  generated_at: string;
  disclaimer: string;
}

export interface AlertExplanation {
  alert_id: string;
  explanation: string;
  why_it_matters: string;
  recommended_actions: string[];
  source: InsightSource;
  model: string | null;
  generated_at: string;
  disclaimer: string;
}

export type RiskProfileCategory = "CONSERVATIVE" | "MODERATE" | "BALANCED" | "GROWTH" | "AGGRESSIVE";

export interface RiskProfile {
  id: string;
  client_id: string;
  profile_category: RiskProfileCategory;
  risk_score: Dec;
  investment_horizon_years: number;
  liquidity_need: string;
  knowledge_level: string;
  esg_preference: boolean;
  restricted_asset_classes: string[];
  consent_signed_at: string | null;
  expires_at: string | null;
  created_at: string;
  is_expired: boolean;
  days_to_expiry: number | null;
}

export interface RiskProfileHistory {
  current: RiskProfile;
  history: RiskProfile[];
}

export interface RiskScoring {
  risk_score: Dec;
  score_category: RiskProfileCategory;
  profile_category: RiskProfileCategory;
  caps_applied: string[];
  component_scores: Record<string, Dec>;
}

export interface RiskProfileCreated {
  profile: RiskProfile;
  scoring: RiskScoring;
}

export interface LimitCheck {
  rule: string;
  subject: string | null;
  limit_pct: Dec;
  actual_pct: Dec;
  status: "OK" | "BREACH";
  headroom_pct: Dec;
}

export interface DrawdownCheck {
  peak_value: Dec;
  peak_date: string;
  current_value: Dec;
  current_date: string;
  drawdown_pct: Dec;
  threshold_pct: Dec;
  status: "OK" | "BREACH";
}

export interface MaturityItem {
  instrument_id: string;
  ticker: string;
  maturity_date: string;
  days_to_maturity: number;
  market_value: Dec;
  milestone_days: number | null;
}

export interface RiskEvaluation {
  portfolio_id: string;
  as_of: string;
  snapshot_id: string;
  total_portfolio_value: Dec;
  base_currency: string;
  profile_category: RiskProfileCategory | null;
  limits: LimitCheck[];
  drawdown: DrawdownCheck | null;
  maturities: MaturityItem[];
  breaches: number;
  alerts_created: Alert[];
  alerts_updated: Alert[];
  alerts_closed: number;
}

export interface SuitabilityFinding {
  code: string;
  severity: "HARD_BLOCK" | "WARNING";
  message: string;
}

export interface SuitabilityCheck {
  passed: boolean;
  hard_block: boolean;
  requires_override: boolean;
  blocks: SuitabilityFinding[];
  warnings: SuitabilityFinding[];
}

export type IngestionBatchType = "TRANSACTIONS" | "MARKET_PRICES" | "EXCHANGE_RATES";
export type IngestionStatus = "PENDING" | "PROCESSED" | "FAILED";

export interface IngestionBatch {
  id: string;
  batch_type: IngestionBatchType;
  source_format: "CSV" | "JSON";
  file_hash: string;
  status: IngestionStatus;
  total_rows: number;
  accepted_rows: number;
  rejected_rows: number;
  duplicate_rows: number;
  submitted_by: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface RowError {
  row: number;
  field: string | null;
  message: string;
}

export interface IngestionBatchDetail extends IngestionBatch {
  errors: RowError[];
}

export interface ReconciliationException {
  portfolio_id: string;
  instrument_id: string;
  ticker: string;
  kind: string;
  severity: AlertSeverity;
  expected_quantity: Dec;
  stored_quantity: Dec;
  expected_average_cost: Dec;
  stored_average_cost: Dec;
  message: string;
}

export interface ReconciliationRun {
  portfolios_checked: number;
  positions_checked: number;
  matched_positions: number;
  exception_count: number;
  transactions_matched: number;
  transactions_flagged: number;
  alerts_created: number;
  alerts_updated: number;
  alerts_resolved: number;
  exceptions: ReconciliationException[];
}

export interface AuditLog {
  id: string;
  timestamp: string;
  actor_id: string | null;
  actor_role: string | null;
  ip_address: string | null;
  action: string;
  entity_name: string;
  entity_id: string | null;
  before_payload: Record<string, unknown> | null;
  after_payload: Record<string, unknown> | null;
  calculation_inputs_snapshot: Record<string, unknown> | null;
  status: "SUCCESS" | "FAILED";
}

export interface Currency {
  code: string;
  name: string;
  symbol: string | null;
  decimals: number;
  is_active: boolean;
  created_at: string;
}

export interface Sector {
  code: string;
  name: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}

export interface AssetClassCatalog {
  code: string;
  name: string;
  description: string | null;
  default_risk_tier: number;
  is_active: boolean;
  created_at: string;
}

export interface Instrument {
  id: string;
  ticker: string;
  isin: string | null;
  name: string;
  asset_class: AssetClass;
  currency: string;
  issuer: string | null;
  sector: string | null;
  risk_tier: number;
  liquidity_tier: string;
  maturity_date: string | null;
  coupon_rate: Dec | null;
  is_active: boolean;
}

export interface ExchangeRate {
  id: string;
  base_currency: string;
  quote_currency: string;
  rate_date: string;
  rate: Dec;
  source: string;
}
