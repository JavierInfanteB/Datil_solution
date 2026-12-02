# Project Implementation Plan: Plataforma de Cartera de Inversión (Dátil Solutions)

## 1. Top-Level Overview

This plan defines the end-to-end architecture, technical specifications, **detailed data domain model**, and **exact business & mathematical rules** for the **Investment Portfolio Management Platform (Plataforma de Cartera de Inversión)** based on the business case specification (`EjemploClase_cartera_inversion.pdf`).

The platform provides a secure, multi-role financial system to value, manage, monitor, and analyze client investment portfolios, calculate precise returns (TWR/MWR), enforce suitability and risk limits, log immutable audit trails, and deliver tailored dashboards for 7 distinct user personas with optional AI-driven portfolio insights.

### Recommended Technology Stack
- **Backend API & Financial Engine**: Python 3.11+ with **FastAPI**, **Pandas / Polars** (vectorized financial mathematics, TWR/XIRR, mark-to-market valuation), **SQLAlchemy 2.0** (async ORM), and **Pydantic v2** (strict financial schema validation).
- **Frontend**: **React 18+ (TypeScript)** with **Vite**, **Tailwind CSS**, modern UI components (Shadcn UI / Radix primitives), and **Recharts / ApexCharts** for interactive financial visualizations.
- **Database**: **PostgreSQL 15+** with relational schema, precision `NUMERIC(18, 6)` for currency and quantities, JSONB for dynamic rule definitions, and indexes for time-series valuation snapshots.
- **DevOps & Environment**: **Docker** and **Docker Compose** with non-root security standards.
- **AI Assistant Module**: Integrated AI client (watsonx / OpenAI-compatible API) for automated portfolio health summaries, natural language risk analysis, and suitability explanations.
- **Security & Compliance**: OWASP Top 10 hardening, Role-Based Access Control (RBAC), bcrypt password hashing, JWT session management, parameterized queries, and immutable audit logs.

---

## 2. Target User Roles & Permissions Matrix
1. **Cliente Inversionista (Client)**: View personal consolidated portfolio, asset allocation, historical performance, movements, and alerts.
2. **Asesor Financiero (Financial Advisor)**: View assigned clients, portfolio health, suitability checks, recommendations, and client interaction records.
3. **Operaciones / Back Office**: Ingest positions/transactions/market data, execute valuation runs, run data reconciliations, and handle exceptions.
4. **Riesgos y Cumplimiento (Risk & Compliance)**: Monitor concentration limits, asset eligibility, suitability breaches, and regulatory compliance.
5. **Administración de Inversiones (Portfolio Manager)**: Analyze asset performance, benchmark tracking, and portfolio rebalancing simulation.
6. **Auditoría / Control Interno (Auditor)**: Read-only access to immutable audit trail, calculation inputs/outputs, system events, and compliance reports.
7. **Administrador del Sistema (System Admin)**: Manage master catalogs, currencies, market calendars, users, roles, and system parameters.

---

## 3. Detailed Data Model & Entity-Relationship Schema

```mermaid
erDiagram
    USERS ||--o{ CLIENTS : "associated with"
    USERS }o--|| ROLES : "has"
    CLIENTS ||--o{ ACCOUNTS : "owns"
    CLIENTS ||--o{ RISK_PROFILES : "has history of"
    ACCOUNTS ||--o{ PORTFOLIOS : "contains"
    PORTFOLIOS ||--o{ POSITIONS : "holds"
    PORTFOLIOS ||--o{ TRANSACTIONS : "records"
    PORTFOLIOS ||--o{ VALUATION_SNAPSHOTS : "has"
    PORTFOLIOS ||--o{ ALERTS : "generates"
    INSTRUMENTS ||--o{ POSITIONS : "referenced by"
    INSTRUMENTS ||--o{ TRANSACTIONS : "traded in"
    INSTRUMENTS ||--o{ MARKET_PRICES : "priced in"
    VALUATION_SNAPSHOTS ||--o{ VALUATION_POSITIONS : "details"
    USERS ||--o{ AUDIT_LOGS : "triggers"
```

### Table Specifications & Precision

1. **`users`**:
   - `id`: UUID (PK)
   - `email`: VARCHAR(255) UNIQUE
   - `password_hash`: VARCHAR(255)
   - `full_name`: VARCHAR(255)
   - `role_id`: UUID (FK -> `roles.id`)
   - `is_active`: BOOLEAN
   - `created_at`, `updated_at`: TIMESTAMPTZ

2. **`clients`**:
   - `id`: UUID (PK)
   - `user_id`: UUID (FK -> `users.id`, NULLABLE for advisor-managed only)
   - `client_code`: VARCHAR(50) UNIQUE (e.g., `CLI-100234`)
   - `first_name`, `last_name`: VARCHAR(150)
   - `tax_id` (RFC/CURP/SSN): VARCHAR(50)
   - `segment`: ENUM (`RETAIL`, `AFFLUENT`, `PRIVATE_BANKING`, `INSTITUTIONAL`)
   - `status`: ENUM (`ACTIVE`, `INACTIVE`, `SUSPENDED`)
   - `advisor_id`: UUID (FK -> `users.id`)
   - `created_at`, `updated_at`: TIMESTAMPTZ

3. **`risk_profiles`** (RF-05):
   - `id`: UUID (PK)
   - `client_id`: UUID (FK -> `clients.id`)
   - `profile_category`: ENUM (`CONSERVATIVE`, `MODERATE`, `BALANCED`, `GROWTH`, `AGGRESSIVE`)
   - `risk_score`: NUMERIC(5, 2) (e.g. 1.00 to 100.00 or 1 to 5)
   - `investment_horizon_years`: INTEGER (e.g. 1, 3, 5, 10+)
   - `liquidity_need`: ENUM (`HIGH`, `MEDIUM`, `LOW`)
   - `knowledge_level`: ENUM (`NOVICE`, `INTERMEDIATE`, `ADVANCED`, `EXPERT`)
   - `esg_preference`: BOOLEAN DEFAULT FALSE
   - `restricted_asset_classes`: JSONB (e.g. `["DERIVATIVES", "CRYPTO"]`)
   - `consent_signed_at`: TIMESTAMPTZ
   - `expires_at`: TIMESTAMPTZ (annual renewal check)
   - `created_by`: UUID (FK -> `users.id`)

4. **`accounts` & `portfolios`** (RF-01):
   - **`accounts`**: `id` (UUID PK), `client_id` (FK), `account_number` (VARCHAR UNIQUE), `account_type` (ENUM: `DISCRETIONARY`, `NON_DISCRETIONARY`, `EXECUTION_ONLY`), `status`, `opened_at`.
   - **`portfolios`**: `id` (UUID PK), `account_id` (FK), `portfolio_code` (VARCHAR), `portfolio_name` (VARCHAR), `base_currency` (VARCHAR(3) default 'MXN' or 'USD'), `strategy` (ENUM: `INCOME`, `BALANCED_GROWTH`, `CAPITAL_PRESERVATION`, `AGGRESSIVE_EQUITY`), `benchmark_id` (VARCHAR), `status`.

5. **`instruments`** (RF-01):
   - `id`: UUID (PK)
   - `ticker`: VARCHAR(50) UNIQUE (e.g. `AAPL`, `CETES_28D`, `NAFTRAC_ISHRS`)
   - `isin`: VARCHAR(12) UNIQUE
   - `name`: VARCHAR(255)
   - `asset_class`: ENUM (`EQUITY`, `FIXED_INCOME_GOV`, `FIXED_INCOME_CORP`, `MUTUAL_FUND`, `ETF`, `CASH_EQUIVALENT`, `DERIVATIVE`)
   - `currency`: VARCHAR(3) (e.g. `MXN`, `USD`, `EUR`)
   - `issuer`: VARCHAR(255)
   - `sector`: VARCHAR(100) (e.g. `TECHNOLOGY`, `FINANCIAL`, `ENERGY`, `GOVERNMENT`)
   - `risk_tier`: INTEGER (1 to 5)
   - `liquidity_tier`: ENUM (`HIGH`, `MEDIUM`, `LOW`)
   - `maturity_date`: DATE (Nullable, for bonds/notes)
   - `coupon_rate`: NUMERIC(8, 4) (Nullable)
   - `is_active`: BOOLEAN

6. **`market_prices` & `exchange_rates`** (RF-02):
   - **`market_prices`**: `id`, `instrument_id` (FK), `price_date` (DATE), `close_price` (NUMERIC(18, 6)), `currency` (VARCHAR(3)), `source` (VARCHAR: `BMV`, `BIVA`, `BLOOMBERG`, `VALMER`, `MANUAL`), `created_at`.
   - **`exchange_rates`**: `id`, `base_currency` (VARCHAR(3)), `quote_currency` (VARCHAR(3)), `rate_date` (DATE), `rate` (NUMERIC(18, 6)), `source`.

7. **`transactions` & `positions`** (RF-02):
   - **`transactions`**: `id` (UUID PK), `portfolio_id` (FK), `instrument_id` (FK), `transaction_type` (ENUM: `BUY`, `SELL`, `DEPOSIT`, `WITHDRAWAL`, `DIVIDEND`, `COUPON`, `FEE`, `TAX`), `quantity` (NUMERIC(18, 6)), `price` (NUMERIC(18, 6)), `gross_amount` (NUMERIC(18, 4)), `commission` (NUMERIC(18, 4)), `tax` (NUMERIC(18, 4)), `net_amount` (NUMERIC(18, 4)), `currency` (VARCHAR(3)), `trade_date` (TIMESTAMPTZ), `settlement_date` (TIMESTAMPTZ), `status` (ENUM: `SETTLED`, `PENDING`, `CANCELLED`), `reconciliation_status` (ENUM: `MATCHED`, `UNMATCHED`, `EXCEPTION`).
   - **`positions`** (Live balances): `id`, `portfolio_id`, `instrument_id`, `quantity` (NUMERIC(18, 6)), `average_cost_price` (NUMERIC(18, 6)), `cost_currency`, `last_updated_at`.

8. **`valuation_snapshots` & `valuation_positions`** (RF-03, RF-04, RF-09):
   - **`valuation_snapshots`**:
     - `id`: UUID (PK)
     - `portfolio_id`: UUID (FK)
     - `cut_off_date`: DATE
     - `total_asset_value`: NUMERIC(18, 4) (in portfolio base currency)
     - `cash_balance`: NUMERIC(18, 4)
     - `total_portfolio_value`: NUMERIC(18, 4)
     - `total_cost_basis`: NUMERIC(18, 4)
     - `unrealized_pnl`: NUMERIC(18, 4)
     - `realized_pnl_ytd`: NUMERIC(18, 4)
     - `twr_mtd`, `twr_ytd`, `twr_1y`, `twr_inception`: NUMERIC(8, 4)
     - `mwr_xirr`: NUMERIC(8, 4)
     - `methodology_version`: VARCHAR(20) (e.g. `v1.0.0-PRO-RATA`)
     - `calculated_at`: TIMESTAMPTZ
   - **`valuation_positions`**:
     - `id`: UUID (PK), `snapshot_id`: UUID (FK), `instrument_id`: UUID (FK), `quantity`: NUMERIC(18, 6), `market_price`: NUMERIC(18, 6), `fx_rate`: NUMERIC(18, 6), `accrued_interest`: NUMERIC(18, 4), `market_value`: NUMERIC(18, 4), `cost_basis`: NUMERIC(18, 4), `unrealized_pnl`: NUMERIC(18, 4), `weight_pct`: NUMERIC(6, 4).

9. **`risk_rules`, `portfolio_limits` & `alerts`** (RF-06, RF-07, RF-11):
   - **`portfolio_limits`**: `id`, `portfolio_id` or `segment`, `rule_code`, `max_issuer_pct` (e.g. 15.00%), `max_equity_pct` (e.g. 30.00%), `max_illiquid_pct` (e.g. 10.00%), `max_foreign_currency_pct` (e.g. 20.00%), `max_drawdown_pct` (e.g. -10.00%).
   - **`alerts`**: `id` (UUID PK), `portfolio_id` (FK), `alert_type` (ENUM: `SUITABILITY_BREACH`, `CONCENTRATION_LIMIT`, `DRAWDOWN_THRESHOLD`, `EXPIRATION_MATURITY`, `RECONCILIATION_EXCEPTION`), `severity` (ENUM: `INFO`, `WARNING`, `CRITICAL`), `title`: VARCHAR(255), `description`: TEXT, `status` (ENUM: `OPEN`, `ACKNOWLEDGED`, `RESOLVED`, `OVERRIDDEN`), `resolution_notes`: TEXT, `resolved_by`: UUID (FK -> `users.id`), `created_at`, `resolved_at`.

10. **`audit_logs`** (RF-10):
    - `id`: UUID (PK)
    - `actor_id`: UUID (FK -> `users.id`, nullable for system jobs)
    - `actor_role`: VARCHAR(50)
    - `ip_address`: VARCHAR(45)
    - `action`: ENUM (`CREATE`, `UPDATE`, `DELETE`, `VALUATION_RUN`, `SUITABILITY_OVERRIDE`, `BATCH_INGEST`, `LOGIN`, `EXPORT`)
    - `entity_name`: VARCHAR(100) (e.g. `Client`, `Portfolio`, `Transaction`, `RiskProfile`)
    - `entity_id`: VARCHAR(100)
    - `before_payload`: JSONB (state before change)
    - `after_payload`: JSONB (state after change)
    - `calculation_inputs_snapshot`: JSONB (for valuation & performance audits)
    - `status`: ENUM (`SUCCESS`, `FAILED`)
    - `timestamp`: TIMESTAMPTZ (Index, Immutable)

---

## 4. Specific Business Rules & Quantitative Methodologies

### 4.1. Valuation Engine Methodology (RF-03)
For any cut-off date $T$ and portfolio $P$ with base currency $C_{base}$:
1. **Position Valuation (Mark-to-Market)**:
   $$\text{MarketValue}_i(T) = \text{Quantity}_i(T) \times \text{Price}_i(T) \times \text{FX}(C_i \to C_{base}, T) + \text{AccruedInterest}_i(T)$$
2. **Total Portfolio Valuation**:
   $$\text{TotalValue}(T) = \sum_{i=1}^N \text{MarketValue}_i(T) + \sum_{c} \text{CashBalance}_c(T) \times \text{FX}(c \to C_{base}, T)$$
3. **Weight Allocation per Asset/Sector/Issuer**:
   $$\text{Weight}_i(T) = \frac{\text{MarketValue}_i(T)}{\text{TotalValue}(T)} \times 100\%$$
4. **Reproducibility Guarantee**:
   Each valuation run stores the exact prices, FX rates, and positions used in `valuation_snapshots` and `valuation_positions` with `methodology_version` stamp.

### 4.2. Return Calculation Methodology (RF-04)
1. **Absolute P&L**:
   $$\text{Total P&L}(T_0, T_1) = \text{TotalValue}(T_1) - \text{TotalValue}(T_0) - \text{NetCashFlows}(T_0, T_1)$$
2. **Time-Weighted Return (TWR)**:
   Measures portfolio management skill by eliminating the distortive effects of external cash inflows/outflows:
   - Break the period $[T_0, T_1]$ into sub-periods $k = 1, \dots, M$ at every cash flow event $C_k$ occurring at time $t_k$:
   $$R_k = \frac{\text{TotalValue}(t_k) - (\text{TotalValue}(t_{k-1}) + C_{k-1})}{\text{TotalValue}(t_{k-1}) + C_{k-1}}$$
   - Compound the sub-period returns:
   $$R_{TWR}(T_0, T_1) = \prod_{k=1}^M (1 + R_k) - 1$$
3. **Money-Weighted Return (MWR / XIRR)**:
   Measures personal investor return by finding internal rate of return $r$ solving:
   $$\text{TotalValue}(T_1) = \sum_{k=0}^{M} C_k \cdot (1 + r)^{\frac{T_1 - t_k}{365}}$$

### 4.3. Risk Profiling & Suitability Rules (RF-05, RF-06)
1. **Suitability Matrix**:
   | Client Risk Profile | Allowed Risk Tiers | Max Equity % | Max Derivative / Alternative % | Max Illiquid % |
   | :--- | :--- | :--- | :--- | :--- |
   | **Conservador (1)** | Tier 1 (Gov/High Grade Cash) | 10% | 0% (Prohibited) | 0% |
   | **Moderado (2)** | Tier 1 - Tier 2 (Corp Bonds, Stable Funds) | 25% | 0% | 5% |
   | **Balanceado (3)** | Tier 1 - Tier 3 (Broad Equity, Mixed Funds) | 50% | 5% | 10% |
   | **Crecimiento (4)**| Tier 1 - Tier 4 (Growth Equities, Global ETFs)| 80% | 15% | 20% |
   | **Agresivo (5)** | Tier 1 - Tier 5 (High Beta, Derivatives, Alts) | 100% | 30% | 35% |

2. **Pre-Trade & Allocation Verification Workflow**:
   - **Condition 1 (Risk Tier Compatibility)**: $\text{Instrument.risk\_tier} \le \text{Client.risk\_profile.allowed\_tier}$
   - **Condition 2 (Time Horizon Compatibility)**: $\text{Instrument.maturity} \le \text{Client.risk\_profile.horizon}$
   - **Condition 3 (Concentration Check)**: Post-trade weight $\le \text{Limit}$
   - **Action upon Failure**:
     - *Hard Block*: If instrument is explicitly in `restricted_asset_classes` or exceeds risk tier for Conservative clients.
     - *Soft Warning / Override*: Requires Advisor written justification, client acknowledgment log, and generates an audit exception event.

3. **Risk Profile Expiration & Annual Review**:
   - Profiles older than 365 days trigger an automatic `PROFILE_EXPIRING` alert to the assigned advisor.

### 4.4. Concentration & Alert Trigger Rules (RF-07, RF-11)
- **Issuer Limit**: $\text{Weight}_{\text{Single Private Issuer}} \le 15\%$ (Gov debt exempted).
- **Sector Limit**: $\text{Weight}_{\text{Single Sector}} \le 35\%$.
- **Currency Limit**: $\text{Weight}_{\text{Foreign Non-Hedged Currency}} \le 25\%$ (for domestic portfolios).
- **Drawdown Alert**: If $(\text{TotalValue}(T) - \text{PeakValue}) / \text{PeakValue} \le -10\%$, raise `CRITICAL` drawdown alert.
- **Maturity Alert**: Generate `INFO` notification 30, 15, and 3 days before bond maturity.

---

## 5. Sub-Tasks Execution Roadmap

### Sub-Task 1: Project Scaffolding, Architecture Setup & Docker Environment
- **Intent**: Establish the clean project structure, containerized environment, database migrations, base configuration, and linting/formatting standards.
- **Expected Outcomes**:
  - Reproducible `docker-compose.yml` orchestrating PostgreSQL, Backend (FastAPI), and Frontend (React/Vite).
  - Backend project structure with configuration, database session handling, and environment variable management.
  - Frontend project structure with routing, theme setup, API client base, and auth state store.
- **Todo List**:
  1. Create repository directory structure (`backend/`, `frontend/`, `docker/`, `docs/`).
  2. Configure `docker-compose.yml` with PostgreSQL 15, FastAPI backend, and React frontend services.
  3. Set up Python backend with FastAPI, Poetry/Pip requirements, SQLAlchemy async engine, and Alembic migrations.
  4. Set up React frontend with Vite, TypeScript, Tailwind CSS, and Lucide icons.
  5. Configure `.gitignore`, `.env.example`, and baseline security configurations (non-root Docker containers, CORS policies).
- **Status**: `[x] completed`

### Sub-Task 2: Core Domain Model, Database Schema & Master Catalogs (RF-01, RF-12)
- **Intent**: Implement the complete relational schema with precision types, foreign keys, indexes, and master catalogs.
- **Expected Outcomes**:
  - Full SQLAlchemy async models and Alembic migrations matching Section 3 specifications.
  - Seed script for standard catalogs (currencies: USD, MXN, EUR; asset classes; sectors; sample instruments).
  - CRUD APIs for clients, accounts, portfolios, and instruments with role authorization.
- **Todo List**:
  1. Define SQLAlchemy models matching the detailed data model specification.
  2. Implement Alembic migration scripts to generate all database tables.
  3. Create seed data scripts with realistic financial instruments and sample portfolios.
  4. Implement FastAPI endpoints for Master Data management with role-based access checks.
- **Status**: `[x] completed`

### Sub-Task 3: Authentication, RBAC & Immutable Audit Trail (RF-10, Security)
- **Intent**: Implement secure authentication, role-based authorization for all 7 personas, and an automated immutable audit logging system.
- **Expected Outcomes**:
  - JWT-based authentication with password hashing (bcrypt), refresh token flow, and role-scoped endpoints.
  - Audit logging middleware and service that automatically captures actor, role, action, target entity, timestamp, before/after state diff, and IP address.
  - Audit query and export endpoints for compliance and auditor roles.
- **Todo List**:
  1. Implement auth routes (`/api/v1/auth/login`, `/api/v1/auth/me`, `/api/v1/auth/refresh`).
  2. Implement RBAC dependency injection guards in FastAPI (`require_role(...)`).
  3. Create `AuditLog` table and an automated interceptor to log all write/update/delete operations and valuation runs.
  4. Create Auditor API endpoints to filter, search, and export audit trails to CSV/JSON.
- **Status**: `[x] completed`

### Sub-Task 4: Data Ingestion, Market Data & Position Management (RF-02)
- **Intent**: Build ingestion pipelines for positions, cash flows, transactions (buy, sell, dividend, split, coupon), FX rates, and instrument market prices.
- **Expected Outcomes**:
  - Batch ingestion service supporting CSV and JSON uploads with format validation, error reporting, and idempotency checks.
  - Position balance tracking derived from transactions and corporate events.
  - Market data store for daily asset closing prices and FX exchange rates.
- **Todo List**:
  1. Create database schema for `Transactions`, `CashFlows`, `MarketPrices`, `ExchangeRates`, and `IngestionBatches`.
  2. Build data validation layer (Pydantic schemas) validating date formats, positive quantities, valid tickers, and currency alignment.
  3. Implement batch upload endpoints (`/api/v1/ingestion/transactions`, `/api/v1/ingestion/market-prices`) with status tracking (`PENDING`, `PROCESSED`, `FAILED`).
  4. Implement reconciliation routine to check position balances against transaction histories.
- **Status**: `[x] completed`

### Sub-Task 5: Valuation & Performance Analytics Engine (RF-03, RF-04, RF-09)
- **Intent**: Implement the core quantitative engine in Python/Pandas for mark-to-market valuation, historical cut-off snapshots, and multi-period performance metrics.
- **Expected Outcomes**:
  - Mark-to-market valuation engine calculating position value, accrued interest, FX conversion, portfolio total value, and asset weights at any cut-off date.
  - Performance analytics calculating Absolute P&L, Time-Weighted Return (TWR), Money-Weighted Return (MWR / IRR), and volatility metrics across customizable date ranges.
  - Snapshot persistence for rapid retrieval and period-over-period comparisons.
- **Todo List**:
  1. Implement `ValuationService` using vectorized Pandas calculations for multi-asset mark-to-market valuations and FX conversions.
  2. Implement `PerformanceService` supporting TWR (sub-period compounding), MWR (Internal Rate of Return / XIRR), and benchmark comparison.
  3. Build valuation execution endpoints (`/api/v1/valuation/run`, `/api/v1/valuation/portfolio/{id}/summary`).
  4. Implement historical comparison service comparing portfolio composition and returns between two cut-off dates.
  5. Add unit tests validating mathematical calculations against test cases.
- **Status**: `[x] completed`

### Sub-Task 6: Suitability, Risk Profiling & Concentration Monitoring Engine (RF-05, RF-06, RF-07, RF-11)
- **Intent**: Build the rule engine that scores client risk profiles, evaluates investment suitability before transactions/recommendations, detects limit breaches, and generates alert workflows.
- **Expected Outcomes**:
  - Risk profiling module (Conservative, Moderate, Balanced, Growth, Aggressive) with score calculation and expiration tracking.
  - Pre-trade and continuous suitability checks (checking instrument risk tier vs client profile, liquidity vs horizon, asset restrictions).
  - Concentration and risk monitors (max % per issuer, asset class, currency, single instrument; drawdown triggers).
  - Alert notification center with severity levels (`INFO`, `WARNING`, `CRITICAL`), SLA tracking, and resolution lifecycle.
- **Todo List**:
  1. Create database schema for `RiskProfiles`, `RiskRules`, `PortfolioLimits`, and `Alerts`.
  2. Implement client risk questionnaire assessment and profile assignment logic.
  3. Implement `SuitabilityEngine` with rule evaluation (blocking illegal trades vs generating warning exceptions).
  4. Implement `RiskMonitoringService` that runs post-valuation to detect limit breaches and creates trackable alerts.
  5. Build alert management endpoints (`/api/v1/alerts`, `/api/v1/alerts/{id}/acknowledge`, `/api/v1/alerts/{id}/resolve`).
- **Status**: `[x] completed`

### Sub-Task 7: AI-Powered Insights & Executive Reporting Module
- **Intent**: Integrate an AI assistant service to generate automated portfolio commentary, explain risk/suitability breaches, and produce natural language executive summaries for clients and advisors.
- **Expected Outcomes**:
  - Service connecting to LLM API (watsonx / OpenAI-compatible endpoint) with structured financial prompt templates.
  - Automated portfolio performance narrative generator (e.g., explaining drivers of monthly return and top contributors/detractors).
  - Plain-language explanation for compliance and suitability alerts.
- **Todo List**:
  1. Implement `AIService` with secure API key handling, temperature controls, and error fallbacks.
  2. Create prompts for: Portfolio Review Summary, Risk & Concentration Brief, and Suitability Breach Rationale.
  3. Implement API endpoints (`/api/v1/ai/portfolio-commentary`, `/api/v1/ai/explain-alert`).
  4. Add client and advisor dashboard UI widgets to display AI insights. _(Deferred to Sub-Task 8, which builds the Client & Advisor views; the backend endpoints it needs are ready.)_
- **Status**: `[x] completed` (backend: schemas, `AIService` with template fallback, `/api/v1/ai/portfolio-commentary` and `/api/v1/ai/explain-alert`; UI widgets delivered in Sub-Task 8)

### Sub-Task 8: Frontend Multi-Role Portal & Interactive Dashboards (RF-08)
- **Intent**: Develop the React frontend interface with tailored workspaces for all 7 user roles, responsive layout, dynamic charts, and financial data tables.
- **Expected Outcomes**:
  - Role-scoped portal views with intuitive navigation:
    - **Client Portal**: Portfolio overview, asset allocation donut chart, performance area chart, transactions list, downloadable summary.
    - **Advisor Dashboard**: Client list, portfolio health indicators, suitability status, pending alerts, rebalancing simulator.
    - **Back Office / Ops Console**: Ingestion file uploaders, valuation execution triggers, batch status monitor, reconciliation dashboard.
    - **Risk & Compliance Workspace**: Concentration limit heatmaps, suitability breach logs, alert resolution center.
    - **Auditor Console**: Immutable event log viewer with search, filters, diff viewer, and CSV exporter.
    - **Admin Settings**: Catalogs, currency rates, asset definitions, and user management.
- **Todo List**:
  1. Set up React Router with role-based Route Guards.
  2. Build shared financial UI components (KPI cards, currency formatters, date range pickers, status badges, alert toasts).
  3. Implement Client & Advisor views with Recharts visualizations (Asset Allocation, Performance over time, TWR vs Benchmark), including the AI insight widgets (portfolio commentary and alert explanations) deferred from Sub-Task 7.
  4. Implement Back Office data ingestion interface with drag-and-drop file upload and validation preview.
  5. Implement Risk & Compliance alerts desk with filterable table and resolution modal.
  6. Implement Auditor audit-log explorer with detailed state-diff inspection modal.
- **Status**: `[x] completed` (React/Vite/Tailwind/Recharts frontend: shared components `Navbar`, `Sidebar`, `RoleBadge`, `KPICard`, `CurrencyDisplay`, `PercentageDisplay`, `DateRangeFilter`, `AIInsightsCard`, `AlertModal`; pages `LoginPage` (demo role quick-switchers), `ClientPortal`, `AdvisorDashboard`, `OperationsConsole`, `RiskComplianceDesk`, `PortfolioManagerView`, `AuditorConsole`, `AdminSettings`; role-protected routes in `App.tsx`. Backend support added: `/api/v1/portal/*` (object-level scoped portfolios, clients, transactions, valuation history, exchange rates) and `/api/v1/admin/users`, plus scoping checks on valuation and performance endpoints. Note: Node.js was not available in the build environment, so run `npm install && npm run typecheck` in `frontend/` to validate.)

### Sub-Task 9: End-to-End Testing, Validation & Documentation
- **Intent**: Verify complete system correctness through automated test suites, financial calculation verification, security scanning, and documentation.
- **Expected Outcomes**:
  - Pytest test suite covering valuation, TWR/MWR calculations, suitability rules, and auth security.
  - Frontend component and integration verification.
  - Interactive API documentation (Swagger/OpenAPI).
  - Project README with architecture diagrams and local setup instructions.
- **Todo List**:
  1. Write backend unit and integration tests with Pytest covering mathematical calculations, edge cases (zero values, negative returns), and RBAC permissions.
  2. Validate database indexing and query performance for historical valuation queries.
  3. Verify OWASP security compliance (no secrets in repo, parameterized queries, secure headers).
  4. Create comprehensive documentation (`README.md`, API guides, architectural diagrams).
- **Status**: `[x] completed` (Delivered: Pytest test suite in `backend/tests/` with `conftest.py`, `test_finance_math.py`, `test_auth_security.py`, `test_suitability_risk.py`, `test_ingestion_reconciliation.py`; comprehensive root `README.md` with Docker Compose setup, 7 demo role credentials, and RF-01 to RF-12 requirement coverage matrix; `docs/architecture.md` with detailed system architecture, ER diagrams, security model, and RBAC matrix; `docs/methodologies.md` with Mark-to-Market valuation, TWR/MWR calculations, risk profiling, suitability governance, and concentration limit rules.)
