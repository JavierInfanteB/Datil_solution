# Quantitative & Regulatory Methodologies

**Plataforma de Cartera de Inversión (Dátil Solutions)**

---

## 1. Valuation Engine Methodology (RF-03)

For any cut-off date $T$ and portfolio $P$ with base currency $C_{base}$:

### 1.1. Position Valuation (Mark-to-Market)
For each held instrument $i$:
$$\text{MarketValue}_i(T) = \text{Quantity}_i(T) \times \text{Price}_i(T) \times \text{FX}(C_i \to C_{base}, T) + \text{AccruedInterest}_i(T)$$

Where:
- $\text{Quantity}_i(T)$: The holding quantity derived from the settled transaction history or active position snapshot as of date $T$.
- $\text{Price}_i(T)$: The most recent closing market price on or before date $T$ within the allowable staleness limit ($\le 7$ days).
- $\text{FX}(C_i \to C_{base}, T)$: The exchange rate converting instrument currency $C_i$ to portfolio base currency $C_{base}$ resolved directly, inversely, or via currency pivot.
- $\text{AccruedInterest}_i(T)$: Accrued coupon interest for fixed-income instruments.

### 1.2. Fixed Income Accrued Interest (Act/365)
For coupon-bearing bonds with face value $F = 100$ per unit, annual coupon rate $c$, semi-annual coupon period (6 months), and last coupon date $T_{last} \le T < T_{maturity}$:
$$\text{AccruedInterest}_i(T) = \text{Quantity}_i(T) \times \left( F \times \frac{c}{100} \times \frac{T - T_{last}}{365} \right) \times \text{FX}(C_i \to C_{base}, T)$$

Instruments without coupon rate, without maturity, or past maturity date accrue $\$0.00$.

### 1.3. Total Portfolio Valuation
$$\text{TotalPortfolioValue}(T) = \sum_{i=1}^N \text{MarketValue}_i(T) + \sum_{c} \text{CashBalance}_c(T) \times \text{FX}(c \to C_{base}, T)$$

### 1.4. Asset, Sector, and Issuer Allocation Weights
$$\text{Weight}_i(T) = \frac{\text{MarketValue}_i(T)}{\text{TotalPortfolioValue}(T)} \times 100\%$$

---

## 2. Return Calculation Methodologies (RF-04)

### 2.1. Absolute Profit & Loss (P&L)
Over the period $[T_0, T_1]$:
$$\text{Total P&L}(T_0, T_1) = \text{TotalValue}(T_1) - \text{TotalValue}(T_0) - \text{NetExternalFlows}(T_0, T_1)$$

Where $\text{NetExternalFlows} = \sum \text{Deposits} - \sum \text{Withdrawals}$.

### 2.2. Time-Weighted Return (TWR)
TWR isolates pure portfolio management skill by eliminating distortions caused by client cash inflows and outflows:

1. Sub-divide the evaluation period $[T_0, T_1]$ at each external cash flow event $C_k$ occurring at time $t_k$:
   $$R_k = \frac{\text{TotalValue}(t_k) - C_k - \text{TotalValue}(t_{k-1})}{\text{TotalValue}(t_{k-1})}$$
2. Compound sub-period returns geometrically:
   $$R_{TWR}(T_0, T_1) = \prod_{k=1}^M (1 + R_k) - 1$$

Sub-periods with non-positive opening balances ($\text{TotalValue}(t_{k-1}) \le 0$) carry no valid percentage return and are skipped.

### 2.3. Money-Weighted Return (MWR / XIRR)
MWR reflects personal investor return based on the exact timing and magnitude of investor cash flows by solving the internal rate of return $r$ in the polynomial equation:
$$\sum_{k=0}^{M} C_k \cdot (1 + r)^{-\frac{t_k - t_0}{365}} = 0$$

Where:
- $C_k < 0$ for investor contributions (opening portfolio value, deposits).
- $C_k > 0$ for investor distributions (withdrawals, terminal portfolio value).
- Solution is computed via a hybrid **Newton-Raphson / Bisection** root finder bounded by $[-0.999999, 10000.0]$.

### 2.4. Annualization
For periods spanning $D \ge 365$ days:
$$R_{annualized} = (1 + R)^{\frac{365}{D}} - 1$$

---

## 3. Investor Risk Profiling Methodology (RF-05)

### 3.1. Questionnaire Scoring (0-100 Scale)
A standardized 5-question assessment evaluates client risk tolerance and capacity:

| Component | Weight | Score Formula per Item ($a \in \{1, \dots, 5\}$) |
| :--- | :---: | :--- |
| **1. Investment Objective** | 25% | $25 \times \frac{a - 1}{4}$ |
| **2. Loss Tolerance** | 25% | $25 \times \frac{a - 1}{4}$ |
| **3. Market Drop Reaction** | 20% | $20 \times \frac{a - 1}{4}$ |
| **4. Income Stability** | 15% | $15 \times \frac{a - 1}{4}$ |
| **5. Investment Experience** | 15% | $15 \times \frac{a - 1}{4}$ |

Total Score:
$$\text{Score} = \sum_{j=1}^5 \text{ComponentScore}_j \in [0.00, 100.00]$$

### 3.2. Implied Category Mapping
- **Conservador (Conservative)**: $\text{Score} \le 20.00$
- **Moderado (Moderate)**: $20.00 < \text{Score} \le 40.00$
- **Balanceado (Balanced)**: $40.00 < \text{Score} \le 60.00$
- **Crecimiento (Growth)**: $60.00 < \text{Score} \le 80.00$
- **Agresivo (Aggressive)**: $80.00 < \text{Score} \le 100.00$

### 3.3. Prudential Caps
Regardless of declared appetite, the assigned category is capped if constraints dictate:
1. **Investment Horizon $< 3$ years**: Profile is capped at **MODERATE** (`HORIZON_UNDER_3_YEARS`).
2. **High Liquidity Need**: Profile is capped at **BALANCED** (`HIGH_LIQUIDITY_NEED`).
3. **Novice Knowledge Level**: Profile is capped at **BALANCED** (`NOVICE_KNOWLEDGE`).

---

## 4. Pre-Trade Suitability Matrix & Governance (RF-06)

| Profile Category | Allowed Risk Tiers | Max Equity % | Max Derivative / Alt % | Max Illiquid % |
| :--- | :--- | :---: | :---: | :---: |
| **Conservador (1)** | Tier 1 (Gov / High-Grade Cash) | 10% | 0% (Prohibited) | 0% |
| **Moderado (2)** | Tier 1 - Tier 2 (Corp Bonds, Stable Funds) | 25% | 0% | 5% |
| **Balanceado (3)** | Tier 1 - Tier 3 (Broad Equity, Mixed Funds) | 50% | 5% | 10% |
| **Crecimiento (4)**| Tier 1 - Tier 4 (Growth Equities, Global ETFs)| 80% | 15% | 20% |
| **Agresivo (5)** | Tier 1 - Tier 5 (High Beta, Derivatives, Alts) | 100% | 30% | 35% |

### 4.1. Verification Checks
1. **Asset Restrictions**: Instrument must not belong to `restricted_asset_classes`.
2. **Risk Tier**: Instrument risk tier $\le$ client profile tier ceiling.
3. **Horizon / Maturity**: Bond maturity date $\le$ client investment horizon.
4. **Liquidity**: High liquidity clients cannot purchase low liquidity instruments.
5. **Concentration**: Simulated post-trade asset weights must not exceed portfolio limits.

### 4.2. Action Upon Failure
- **HARD_BLOCK** (Cannot be overridden): Restricted asset class, derivative for conservative client, risk tier exceeding tier 1 for conservative client, inactive instrument or client.
- **WARNING** (Advisor Override Permitted): Risk tier mismatch for non-conservative profiles, horizon mismatch, or concentration breach. Requires advisor written justification and logged client consent; recorded in immutable audit log as `SUITABILITY_OVERRIDE`.

---

## 5. Concentration Limits & Alert Triggers (RF-07, RF-11)

- **Single Private Issuer Limit**: $\text{Weight}_{\text{Private Issuer}} \le 15.00\%$ (Sovereign government debt exempted).
- **Single Sector Limit**: $\text{Weight}_{\text{Sector}} \le 35.00\%$.
- **Foreign Currency Exposure Limit**: $\text{Weight}_{\text{Foreign Currency}} \le 25.00\%$ (for domestic portfolios).
- **Peak Drawdown Threshold**: If $\frac{\text{CurrentValue}(T) - \text{PeakHistoricalValue}}{\text{PeakHistoricalValue}} \le -10.00\%$, raise `CRITICAL` drawdown alert.
- **Bond Maturity Milestones**: Generate `INFO` notification 30, 15, and 3 days prior to maturity.
- **Profile Renewal Alert**: Generate `WARNING` notification when client risk profile is within 30 days of annual expiry.
