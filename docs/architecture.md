# System Architecture & Technical Specifications

**Plataforma de Cartera de Inversión (Dátil Solutions)**

---

## 1. High-Level Architectural Overview

The platform is designed following a **Layered Clean Architecture** pattern ensuring complete decoupling between presentation, business rules, quantitative financial engines, and persistence layers.

```mermaid
graph TD
    ClientApp[Frontend Web App - React 18 / TypeScript / Vite]
    APIGateway[FastAPI REST API Gateway & Routing]
    
    subgraph Core Services & Middleware
        AuthModule[JWT Auth & RBAC Security Layer]
        AuditInterceptor[Immutable Audit Logging Interceptor]
        SecHeaders[Security Headers Middleware]
    end
    
    subgraph Business Logic & Financial Engines
        ValuationEngine[Mark-to-Market Valuation Engine]
        PerformanceService[TWR & XIRR / MWR Performance Engine]
        SuitabilityEngine[Suitability & Risk Profiling Engine]
        RiskMonitoring[Concentration & Drawdown Monitor]
        IngestionService[Batch Ingestion & Reconciliation Service]
        AIService[AI Portfolio Insight Generator]
    end
    
    subgraph Data & Storage Layer
        PostgresDB[(PostgreSQL 15 Relational Database)]
    end

    ClientApp -->|HTTPS / REST API| APIGateway
    APIGateway --> SecHeaders
    SecHeaders --> AuthModule
    AuthModule --> ValuationEngine
    AuthModule --> PerformanceService
    AuthModule --> SuitabilityEngine
    AuthModule --> RiskMonitoring
    AuthModule --> IngestionService
    AuthModule --> AIService
    
    ValuationEngine --> AuditInterceptor
    PerformanceService --> AuditInterceptor
    SuitabilityEngine --> AuditInterceptor
    RiskMonitoring --> AuditInterceptor
    IngestionService --> AuditInterceptor
    
    AuditInterceptor --> PostgresDB
    ValuationEngine --> PostgresDB
    PerformanceService --> PostgresDB
    SuitabilityEngine --> PostgresDB
    RiskMonitoring --> PostgresDB
    IngestionService --> PostgresDB
```

---

## 2. Data Domain Model & Entity-Relationship Diagram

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
    PORTFOLIOS ||--o{ PORTFOLIO_LIMITS : "governed by"
    INSTRUMENTS ||--o{ POSITIONS : "referenced by"
    INSTRUMENTS ||--o{ TRANSACTIONS : "traded in"
    INSTRUMENTS ||--o{ MARKET_PRICES : "priced in"
    VALUATION_SNAPSHOTS ||--o{ VALUATION_POSITIONS : "details"
    USERS ||--o{ AUDIT_LOGS : "triggers"
    INGESTION_BATCHES ||--o{ TRANSACTIONS : "source of"
```

### Table Specifications & Numerical Precisions

| Table | Primary Key | Key Columns & Types | Precision Rationale |
| :--- | :--- | :--- | :--- |
| **`users`** | UUID | `email` VARCHAR(255) UNIQUE, `password_hash` VARCHAR(255), `role_id` UUID FK, `is_active` BOOLEAN | Salted bcrypt hash storage and account state. |
| **`clients`** | UUID | `client_code` VARCHAR(50) UNIQUE, `user_id` UUID FK (nullable), `advisor_id` UUID FK, `segment` ENUM | Entity isolation and advisor scoping. |
| **`risk_profiles`** | UUID | `client_id` UUID FK, `profile_category` ENUM, `risk_score` NUMERIC(5,2), `restricted_asset_classes` JSONB | Append-only history; 365-day validity check. |
| **`accounts`** | UUID | `client_id` UUID FK, `account_number` VARCHAR(50) UNIQUE, `account_type` ENUM | Legal account wrapper. |
| **`portfolios`** | UUID | `account_id` UUID FK, `portfolio_code` VARCHAR(50) UNIQUE, `base_currency` VARCHAR(3), `strategy` ENUM | Multi-currency base denomination (`MXN`, `USD`, `EUR`). |
| **`instruments`** | UUID | `ticker` VARCHAR(50) UNIQUE, `isin` VARCHAR(12), `asset_class` ENUM, `risk_tier` INT, `liquidity_tier` ENUM | Risk tiers (1 to 5), maturity dates, and coupon rates. |
| **`market_prices`** | UUID | `instrument_id` UUID FK, `price_date` DATE, `close_price` NUMERIC(18,6), `source` VARCHAR | Temporal daily asset price records. |
| **`exchange_rates`** | UUID | `base_currency` VARCHAR(3), `quote_currency` VARCHAR(3), `rate_date` DATE, `rate` NUMERIC(18,6) | Direct and inverse FX quotation matrix. |
| **`transactions`** | UUID | `portfolio_id` UUID FK, `quantity` NUMERIC(18,6), `price` NUMERIC(18,6), `gross/net_amount` NUMERIC(18,4) | Immutable record of settled movements and cash flows. |
| **`positions`** | UUID | `portfolio_id` UUID FK, `instrument_id` UUID FK, `quantity` NUMERIC(18,6), `average_cost_price` NUMERIC(18,6) | Live weighted average cost position balances. |
| **`valuation_snapshots`** | UUID | `portfolio_id` UUID FK, `cut_off_date` DATE, `total_portfolio_value` NUMERIC(18,4), `twr_mtd/ytd/1y` NUMERIC(8,4), `mwr_xirr` NUMERIC(8,4) | Immutable time-stamped valuation ledger. |
| **`valuation_positions`** | UUID | `snapshot_id` UUID FK, `instrument_id` UUID FK, `market_value` NUMERIC(18,4), `weight_pct` NUMERIC(10,4) | Granular mark-to-market position line items. |
| **`alerts`** | UUID | `portfolio_id` UUID FK, `alert_type` ENUM, `severity` ENUM, `status` ENUM, `resolved_by` UUID FK | Lifecycle management (OPEN, ACKNOWLEDGED, RESOLVED, OVERRIDDEN). |
| **`audit_logs`** | UUID | `actor_id` UUID FK, `action` ENUM, `entity_name` VARCHAR, `before_payload` JSONB, `after_payload` JSONB, `calculation_inputs_snapshot` JSONB | Complete state diffs and reproducibility inputs. |

---

## 3. Security Architecture & Threat Mitigation

### Cryptographic Protections
- **Password Storage**: Passwords are salted and hashed using `bcrypt` with cost factor 12. Inputs exceeding 72 bytes are rejected prior to processing.
- **Timing Attack Mitigation**: When authentication fails due to a non-existent email, a dummy bcrypt verification is executed in constant time to prevent user enumeration.
- **Session Tokens**: JWT access tokens (15-minute lifetime) and refresh tokens (7-day lifetime) are signed with HMAC-SHA256 (`HS256`) and validate subject (`sub`), role (`role`), token type (`typ`), issued-at (`iat`), and expiration (`exp`).

### Network & Container Hardening
- **Loopback Binding**: Services bind strictly to internal container network IPs and host loopback (`127.0.0.1`), never exposing endpoints to `0.0.0.0`.
- **Non-Root Execution**: Docker containers drop all Linux capabilities (`cap_drop: ALL`) and enforce `no-new-privileges: true`.
- **HTTP Security Headers**: Enforced via `SecurityHeadersMiddleware`:
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: no-referrer`
  - `Cache-Control: no-store`
  - `Strict-Transport-Security: max-age=63072000; includeSubDomains`

---

## 4. Role-Based Access Control (RBAC) Matrix

| Endpoint Area | CLIENT | ADVISOR | OPERATIONS | RISK_COMPLIANCE | PORTFOLIO_MANAGER | AUDITOR | SYSTEM_ADMIN |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Client Portal (`/api/v1/portal/*`)** | Own Only | Assigned Only | Full | Full | Full | Read-Only | Full |
| **Valuation Execution (`/api/v1/valuation/run`)** | ✗ | ✗ | ✓ | ✗ | ✓ | ✗ | ✓ |
| **Performance Analytics (`/api/v1/performance/*`)** | Own Only | Assigned Only | ✓ | ✓ | ✓ | Read-Only | ✓ |
| **Batch Ingestion (`/api/v1/ingestion/*`)** | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✓ |
| **Reconciliation Engine (`/api/v1/reconciliation/*`)**| ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✓ |
| **Risk Questionnaire (`/api/v1/risk/clients/*`)** | ✗ | ✓ | ✗ | ✓ | ✗ | Read-Only | ✓ |
| **Suitability Overrides (`/api/v1/risk/suitability/override`)** | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✓ |
| **Alert Management (`/api/v1/alerts/*`)** | Read-Only | Acknowledge/Resolve | ✗ | Resolve/Acknowledge | ✗ | Read-Only | Full |
| **Audit Logs (`/api/v1/audit/logs`)** | ✗ | ✗ | ✗ | ✗ | ✗ | Read/Export | Read/Export |
| **Master Catalogs & Users (`/api/v1/admin/*`)** | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | Full |
