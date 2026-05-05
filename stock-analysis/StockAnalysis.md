# Zerodha Intelligent Trading System — Expert Panel Master Plan
### Reviewed by: Simulated Expert Panel | 20 Years Market Experience | NSE/BSE Practitioners

> **Disclaimer:** This document is a planning framework only. Nothing here constitutes financial advice. Trading involves substantial risk of capital loss. Always consult a SEBI-registered advisor before deploying capital.

---

## 📋 Panel Verdict on the Original Document

The original prompt is architecturally sound but **dangerously oversimplified** from a practitioner's standpoint. It treats the market like a machine you can plug signals into. After 20 years, we know: **the market is a living ecosystem shaped by actors far larger than your algorithm**. The plan below corrects that blind spot.

**What was good:** Modular design, risk management framework, emphasis on backtesting.  
**What was missing:** Global macro linkages, sector rotation logic, institutional behaviour, options expiry effects, India-specific structural quirks, and the psychological/regime-awareness layer.

---

## Part 1 — Understanding the Indian Market Ecosystem First

> *"Most retail algo traders lose because they trade the chart, not the market."*

### 1.1 India's Market Structure — The Real Hierarchy

```
RBI / GOI Policy Decisions
        │
        ▼
FII (Foreign Institutional Investors) ──► ~40-45% of daily NSE cash volume
        │
        ▼
DII (Domestic Institutional Investors: MFs, LIC, Insurance)
        │
        ▼
HNI / Prop Desks / Algo Traders
        │
        ▼
Retail Traders (where most of us sit)
```

**Implication:** Your algo must be aware of institutional flows, not just candle patterns. A breakout with zero FII/DII backing will fail 7 out of 10 times.

### 1.2 Market Timing Reality (IST)

| Time Window | What Actually Happens | Strategy Implication |
|---|---|---|
| 07:00–09:00 AM | SGX Nifty / Gift Nifty live | Pre-gap direction indicator |
| 09:00–09:15 AM | Pre-open session | Order imbalance data available; exploit gap |
| 09:15–09:45 AM | Most volatile 30 minutes | Avoid unless ORB strategy |
| 09:45–11:30 AM | Trend establishment | Best intraday entries |
| 11:30 AM–1:30 PM | Sideways / choppy | Algo must detect and pause |
| 1:30–2:30 PM | FII/US pre-market driven moves | Macro sensitivity high |
| 2:30–3:15 PM | Institutional squaring + MF orders | High volume, often reversal |
| 3:00–3:15 PM | Final 15 min — DANGEROUS | Avoid new positions |
| 3:15–3:30 PM | Closing auction | Exit zone only |

---

## Part 2 — Global Market Correlations (The Missing Layer)

> *"Indian markets don't move in a vacuum. They breathe with the world."*

### 2.1 Primary Correlations — Non-Negotiable Inputs

#### 🇺🇸 US Markets (Highest Influence)
- **S&P 500 / Nasdaq 100** — ~0.65–0.75 correlation with Nifty 50
- **Dow Jones** — Less correlated; watch for sectoral signals (industrials, pharma)
- **VIX (CBOE)** — When US VIX > 25, reduce position size by 50%. When > 35, go flat
- **US Fed Funds Rate decisions** — Single biggest macro event for Indian equities
- **US CPI / PPI data** — Released monthly; causes 1–3% Nifty swings within hours
- **US Non-Farm Payrolls (NFP)** — Released first Friday of month; affects FII sentiment
- **US 10-Year Treasury Yield** — Inverse correlation with growth stocks; watch 4.5% as threshold

**Implementation:** Pull US futures data (SPX, QQQ futures) via APIs before Indian market opens.

#### 🛢️ Crude Oil (Brent / WTI)
- India imports ~85% of its crude needs — **second-most important input after US markets**
- **Brent > $95/barrel:** Negative for India Macro (CAD widens, INR weakens, inflation rises)
  - Sectors hurt: Airlines (IndiGo, SpiceJet), Paints (Asian Paints), Chemicals, Auto
  - Sectors benefited: OMCs (HPCL, BPCL) in short bursts; Oil PSUs
- **Brent < $75/barrel:** Positive macro; aviation, FMCG, logistics benefit
- OPEC+ meeting dates must be on your economic calendar
- **Correlation with India:** ~-0.45 (inverse, delayed by 2–3 weeks for full effect)

#### 💰 DXY — US Dollar Index
- **DXY rising (USD strengthening):** FIIs pull money out of EMs including India → Nifty falls
- **DXY falling:** FII inflows increase → Nifty rises
- Watch DXY at 104–106 level as the stress threshold for India
- **USD/INR pair** — If INR depreciates sharply (> 1% in a week), it signals FII selling

#### 🏦 US Bond Yields (10-Year)
- Rising US yields = US bonds become attractive = money flows OUT of Indian equities
- Rule of thumb: For every 25bps rise in US 10Y, expect 1–1.5% Nifty headwind

### 2.2 Secondary Correlations — Important but Delayed

#### 🇨🇳 China Markets (Shanghai / Hang Seng)
- Correlation: ~0.35–0.45, but spikes during EM-wide risk events
- **Relevant for:** Metals (steel, aluminium), chemicals, shipping
- **China slowdown signal:** When Hang Seng falls > 5% in a week, metals sector in India corrects
- Watch: Caixin PMI, China Property sector news

#### 🇪🇺 European Markets (DAX / FTSE / Euro Stoxx)
- Correlation with India: ~0.40–0.50
- Relevant during: Euro zone banking stress, ECB rate decisions
- **DAX weakness** signals global risk-off → India IT and exports under pressure

#### 🇯🇵 Japan (Nikkei / Yen)
- Yen carry trade: When Yen strengthens sharply, it unwinds carry trades → EMs sell off
- **July 2024 yen spike** caused a 5%+ Nifty correction in 3 days — a live example
- Watch: Bank of Japan policy statements

#### 🥇 Gold
- Gold rising sharply (>$50 in a week) = Risk-off signal globally
- BUT in India, gold is culturally different — tracks international price + INR
- Gold ETF inflows can indicate retail moving away from equities

### 2.3 Real-Time Data Inputs Required Before Market Open

```
Daily Pre-Market Checklist (7:30–9:00 AM IST):
├── Gift Nifty / SGX Nifty futures price
├── S&P 500 & Nasdaq futures (overnight change %)
├── Brent Crude price & overnight change
├── DXY level & overnight change
├── USD/INR rate
├── US 10-Year yield
├── Gold price
├── FII provisional data (NSE publishes by 8 AM)
├── DII provisional data
├── VIX India (Nifty VIX) — previous close
└── Any overnight global news events
```

---

## Part 3 — Sectoral Analysis Framework

> *"The best traders don't trade stocks. They trade sectors, then find the best stock in that sector."*

### 3.1 India's Key Sectors and Their Specific Drivers

#### 🏦 Banking & Financial Services (Weightage: ~35% of Nifty)
**Critical for any Indian trading system — this IS the market.**

| Driver | Bullish Signal | Bearish Signal |
|---|---|---|
| RBI Repo Rate | Rate cut cycle | Rate hike cycle |
| Credit growth | > 14% YoY | < 10% YoY |
| NPA (Bad loans) | Declining trend | Rising trend |
| Net Interest Margin | Stable/rising | Compressing |
| INR stability | Strong INR | Weak INR |
| US Fed policy | Fed pausing/cutting | Fed hiking |

**Key stocks to track:** HDFC Bank, ICICI Bank, Kotak Bank, Axis Bank, SBI, IndusInd Bank  
**Correlation proxy:** When Bank Nifty moves > 1.5× Nifty, sector is leading  
**Sector ETF:** BANKBEES, ITBEES  
**Leading indicators:** RBI MPC dates, NBFC stress indicators, credit card default rates

#### 💻 Information Technology (Weightage: ~12–15% of Nifty)
**Driven almost entirely by the US economy.**

| Driver | Bullish | Bearish |
|---|---|---|
| US GDP growth | Strong | Recession fears |
| USD/INR | INR weakens (export gain) | INR strengthens |
| US tech spending (NASSCOM data) | Rising | Cuts/layoffs |
| Deal wins (TCS, Infy results) | Large deals | Deal delays |
| Nasdaq performance | Nasdaq up | Nasdaq down |

**Critical rule:** Indian IT stocks are a **leveraged play on Nasdaq + USD/INR**.  
**Leading indicator:** Accenture quarterly results (releases before Indian IT) — trade Infosys/TCS accordingly.  
**Risk:** US client discretionary spending = biggest swing factor.

#### 💊 Pharmaceuticals
**Defensive sector — often counter-cyclical.**

| Driver | Bullish | Bearish |
|---|---|---|
| USFDA approvals | New approvals | Warning letters |
| USD/INR | INR weak | INR strong |
| Generic drug pricing (US market) | Stable | Pricing erosion |
| Domestic formulation growth | >12% | <8% |
| API China availability | Stable supply | Disruption (opportunity) |

**Special pattern:** USFDA import alerts on specific plants cause -15% to -30% single-day drops.  
**Algo must track:** USFDA 483 observations, warning letters database.

#### ⚡ Energy & Power
**Driven by oil, gas, and government policy.**

| Sub-sector | Key Driver |
|---|---|
| Upstream (ONGC, Oil India) | Brent crude price |
| Downstream/OMCs (HPCL, BPCL) | Inverse crude (margin expansion when crude falls) |
| Renewable energy | Government capex policy, MNRE targets |
| Power generation | Monsoon (hydro), Coal prices |

**Key insight:** OMCs are counter-intuitive — they RISE when crude falls and FALL when crude rises.

#### 🚗 Automobile
**Leads/lags the economic cycle.**

| Driver | Bullish | Bearish |
|---|---|---|
| Rural income | Good monsoon, MSP hikes | Drought, low MSP |
| Fuel prices | Low fuel | High fuel |
| Interest rates | Low EMI | High EMI |
| Festive season (Oct–Nov) | Sales spike | |
| Monthly sales data | Released 1st of each month — major catalyst |

**Leading indicators:** Monthly auto retail sales (FADA data), channel inventory levels.  
**Risk sector:** EV transition disruption; watch Tata Motors & Ola Electric as disruptors.

#### 🏗️ Infrastructure / Capital Goods / Metals
**Driven by government capex and global commodity prices.**

| Driver | Bullish | Bearish |
|---|---|---|
| Union Budget capex allocation | High allocation | Budget cuts |
| China infrastructure demand | High | Slowdown |
| Iron ore / coal prices | Rising | Falling |
| Order book (L&T, BHEL) | Strong | Weak |

**Key pattern:** Pre-budget rally (Dec–Jan) in infra/capex stocks is a consistent seasonal trade.  
**Metals correlation:** Steel/aluminium prices track Shanghai metal exchange closely.

#### 🌾 FMCG / Consumer Staples
**Defensive. Tracks rural consumption and input costs.**

| Driver | Bullish | Bearish |
|---|---|---|
| Monsoon (June–Sept) | Normal/above normal | Below normal / El Niño |
| Rural wage growth (MGNREGA) | Rising | Stagnant |
| Palm oil / crude prices (input) | Low | High |
| Inflation (CPI) | Low | High |

**Key seasonal pattern:** Q2 results (Oct) reflect monsoon impact on rural demand.

#### 🏠 Real Estate
**Most sensitive to interest rates and regulatory changes.**

- Tracks home loan rates closely
- RERA implementation affects specific markets
- Watch: Housing starts data, cement dispatches as proxy

---

### 3.2 Sector Rotation Model

This is how smart money moves through sectors based on the economic cycle:

```
Economic Cycle → Sector Rotation Map:

EARLY RECOVERY:      Financials → Cyclicals → Materials
EXPANSION:           IT → Industrials → Consumer Discretionary
LATE CYCLE/PEAK:     Energy → Utilities → FMCG (defensives)
CONTRACTION:         Pharma → FMCG → Gold (safe havens)
```

**Implementation:** The system must classify current macro regime and tilt sector exposure accordingly. This is the single most high-alpha addition to the original plan.

---

## Part 4 — India-Specific Market Structural Factors

> *"These are the nuances that kill retail algos and make institutional money."*

### 4.1 Derivatives / Options Expiry Effects

- **Weekly Expiry:** Every Thursday (Nifty, Bank Nifty, SENSEX options)
- **Monthly Expiry:** Last Thursday of month
- **Effect on spot markets:**
  - Tuesday–Wednesday: Max pain games; high IV, unpredictable moves
  - Thursday morning: Pin-to-max-pain observed frequently
  - Thursday afternoon: Post-expiry relief rally OR sharp directional move
- **Rule:** Reduce intraday position size by 30% on expiry Thursdays

### 4.2 FII / DII Flow Patterns

- FII data released by NSE at ~8 AM (provisional) and ~6:30 PM (final)
- **FII buying > ₹2,000 Cr in cash:** Bullish signal; fade shorts
- **FII selling > ₹3,000 Cr:** Bearish; reduce longs
- **DII buying on FII selling days:** Markets hold; DII acts as buffer

**Important:** FIIs dominate Nifty futures. Cash market FII flows ≠ Derivative FII flows. Track BOTH.

### 4.3 RBI and SEBI Policy Events

| Event | Frequency | Market Impact |
|---|---|---|
| MPC (RBI Rate Decision) | Bi-monthly (6 times/year) | ±2-4% on decision day |
| RBI Monetary Policy Statement | Same | Sector rotation trigger |
| SEBI Board Meeting | Quarterly | Regulatory changes, F&O margin |
| Union Budget | Annual (Feb 1) | Biggest annual catalyst |
| GST Council Meeting | As needed | Sector-specific impact |
| Advance Tax data | Quarterly | Earnings preview signal |

### 4.4 Monsoon Season (June–September)

**This is uniquely Indian and missed by most algo frameworks.**

- **IMD Forecast (April):** Sets initial sentiment
- **Actual monsoon progress (June–Sept):** Weekly updates
- **Sectors affected:** FMCG, Auto (2-wheelers), Fertilizers, Agro-chemicals, Rural financiers (MFIs, Small Finance Banks)
- **Signal:** Below 95% of Long Period Average (LPA) = rural distress = sell rural consumption stocks

### 4.5 Earnings Season Calendar

| Period | Results Season | Key Watchers |
|---|---|---|
| Mid-April to Mid-May | Q4 results | Largest catalyst window |
| Mid-July to Mid-August | Q1 results | Monsoon + Q1 preview |
| Mid-October to Mid-November | Q2 results | Festive demand read |
| Mid-January to Mid-February | Q3 results | Holiday season, rural demand |

**Strategy:** Build a calendar alert system for top 50 Nifty stocks. Pre-result positioning and post-result momentum plays are high-probability trades.

### 4.6 India VIX — The Fear Gauge

| India VIX Level | Market Interpretation | Strategy |
|---|---|---|
| < 12 | Extreme complacency | Reduce leverage; potential reversal |
| 12–17 | Normal market | Full strategy deployment |
| 17–22 | Elevated anxiety | Tighten stops; reduce size 25% |
| 22–28 | High fear | Only high-conviction trades; 50% size |
| > 28 | Panic / crisis | Stop intraday trading; swing mode only |

---

## Part 5 — Complete System Architecture Plan

### 5.1 Intelligence Layers (5 Layers)

```
┌─────────────────────────────────────────────────────────────────┐
│  LAYER 5: DECISION LAYER                                        │
│  Final trade recommendation + position sizing + execution       │
├─────────────────────────────────────────────────────────────────┤
│  LAYER 4: RISK REGIME FILTER                                    │
│  Market regime classifier + VIX check + global risk-off check   │
├─────────────────────────────────────────────────────────────────┤
│  LAYER 3: SIGNAL AGGREGATION                                    │
│  Score from technical + fundamental + sentiment + sector         │
├─────────────────────────────────────────────────────────────────┤
│  LAYER 2: SECTOR INTELLIGENCE                                   │
│  Sector rotation model + sector strength ranking                │
├─────────────────────────────────────────────────────────────────┤
│  LAYER 1: GLOBAL MACRO SCANNER                                  │
│  US futures, crude, DXY, VIX, bond yields, FII data            │
└─────────────────────────────────────────────────────────────────┘
```

**Critical rule:** If Layer 1 or Layer 4 shows high risk, Layers 2–5 are bypassed. No trade.

---

### 5.2 Pre-Market Engine (7:00 AM – 9:14 AM IST)

```
Step 1: Global Macro Scan (7:00–7:30 AM)
├── Pull overnight US market performance
├── Crude oil price + overnight change
├── DXY + US 10Y yield
├── Gift Nifty indication
└── Generate: Global Risk Score (0–10)

Step 2: FII/DII Flow Analysis (8:00–8:30 AM)
├── Download provisional FII/DII data from NSE
├── Compare with 20-day average
└── Generate: Institutional Flow Signal (Bullish/Neutral/Bearish)

Step 3: Sector Rotation Assessment (8:30–8:45 AM)
├── Map global signals to sector implications
├── Rank top 3 sectors for the day
└── Filter watchlist to top 2 sectors only

Step 4: Stock Screening (8:45–9:10 AM)
├── Within top sectors only
├── Apply: Volume filters, technical screens, gap analysis
├── News catalyst check for each candidate
└── Generate: Top 3–5 Stock Candidates with scores

Step 5: Risk Parameters Set (9:10–9:14 AM)
├── If Global Risk Score > 7 → Paper trade mode only
├── Set day's max loss limit
├── Set individual trade size based on VIX
└── Load parameters to execution engine
```

---

### 5.3 Intraday Strategy Decision Tree

```
Market Opens (9:15 AM)
        │
        ├── India VIX > 22? ──YES──► Reduce size 50%, no scalping
        │
        ▼ NO
        │
        ├── Gap-up > 1.5%?
        │     ├── YES → Check Gift Nifty context
        │     │         ├── Gift Nifty supported gap? → Long ORB with stop below gap
        │     │         └── Gift Nifty faded overnight? → Fade gap strategy
        │     └── NO → Continue normal flow
        │
        ├── First 15-min candle analysis (9:15–9:30)
        │     ├── ORB High/Low established
        │     └── Volume vs 20-day average at 9:30
        │
        ├── Trade Entry Window: 9:45 AM – 1:30 PM only
        │     ├── Signal from pre-market candidate list?
        │     │     ├── YES + Volume confirmation → ENTER
        │     │     └── NO → Pass
        │     └── New breakout opportunity?
        │           ├── In pre-scanned sector? → Valid signal
        │           └── Outside sector? → Skip (no context)
        │
        ├── Review at 1:30 PM
        │     ├── Near target → Trail stop
        │     ├── Running loss > 1.5% → Evaluate exit
        │     └── Sideways → Exit by 2:30 PM latest
        │
        └── Mandatory Exit: 3:00 PM (30 mins before close)
```

---

### 5.4 Technical Indicators Stack (What to Actually Use)

**Primary (must have — high signal-to-noise):**
- VWAP — anchor for institutional price; trades above/below VWAP are meaningful
- EMA 9/21/50 crossovers — trend identification
- RSI (14) with divergence detection — momentum confirmation
- Volume Weighted RSI — superior to standard RSI for intraday

**Secondary (confirming signals only):**
- MACD (12,26,9) — trend strength, not entry timing
- Supertrend (10,3) — trend filter on 15-min chart
- Bollinger Bands (20,2) — volatility state identification

**Price Action (non-negotiable):**
- Day's high/low
- Previous day high/low/close
- Weekly high/low (for swing trades)
- Round number levels (psychological S/R)

**Avoid over-engineering with:**
- Stochastic + RSI + MACD simultaneously = over-fit, noise amplified
- Any indicator with > 3 parameters tuned to historical data = curve-fitting

---

### 5.5 Risk Management Rules (Hardcoded — Never Bypass)

#### Per-Trade Rules
```
Max capital per trade       = 5% of total capital
Stop loss                   = Mandatory; defined BEFORE entry
Risk-Reward minimum         = 1:2 (risk ₹1 to make ₹2 minimum)
Max slippage tolerance      = 0.3% from intended entry
```

#### Daily Rules
```
Max daily loss limit        = 2% of total capital → kill switch
Max 3 concurrent positions  = Concentration prevents full wipeout
No revenge trading          = After 2 consecutive losses, stop for 2 hours
No FOMO chasing             = If price moved > 1% from ideal entry, skip
```

#### Weekly/Monthly Rules
```
Weekly max drawdown         = 5% → reduce size to 50% next week
Monthly max drawdown        = 8% → paper trade for 5 days, review
Winning rate target         = Not 80% wins, but positive expectancy:
                              (Win% × Avg Win) > (Loss% × Avg Loss)
```

#### Market Regime Rules (MOST IMPORTANT)
```
If US VIX > 25              → No fresh positions
If RBI MPC day              → No positions until 2 PM
If Union Budget day         → No positions until after speech
If Nifty falls > 2.5% open → No longs; only cash or short hedges
If India VIX spikes > 20%   → System goes to alert mode, no new trades
```

---

### 5.6 Swing Trading Module

#### When to Switch from Intraday to Swing

| Condition | Action |
|---|---|
| Intraday confidence score < 50 | Switch to swing mode |
| High global uncertainty (VIX > 22) | Swing mode (wider stops, less leverage) |
| Post-results momentum visible | Swing entry on pullback |
| Sector rotation clearly identified | Swing the sector leader |

#### Swing Trade Framework
```
Holding period:   3–15 trading days
Position size:    Max 10% per swing trade, max 3 concurrent
Entry trigger:    Breakout confirmation (with volume > 150% of avg)
Stop loss:        Below swing low (not a % stop — price-structure based)
Target:           Next major resistance or 1.5–2× the risk

Fundamental filter (minimum):
  ├── Positive operating cash flow
  ├── Debt/Equity < 1.5
  ├── ROE > 12%
  └── Earnings growth trend (2+ quarters)
```

---

### 5.7 AI/ML Intelligence Plan (Realistic, Not Buzzword)

> *"Use ML where it genuinely adds alpha, not to look sophisticated."*

#### Where ML Actually Helps (Proven)

| Use Case | Model Type | Alpha Source |
|---|---|---|
| News sentiment scoring | Transformer (FinBERT) | Pre-result drift detection |
| Pattern recognition (breakouts) | CNN on OHLCV images | Reduces false breakouts by ~15% |
| Regime classification | Hidden Markov Model | Switch strategies by market state |
| Anomalous volume detection | Isolation Forest | Detects institutional accumulation |
| Earnings surprise prediction | Gradient Boosting | Pre-result positioning |

#### Where ML Fails (Do Not Waste Resources)

- Price prediction for next day (too noisy; coin-flip territory)
- "Deep learning" price forecasting without regime awareness
- Social media sentiment alone as trading signal (too much noise)
- Overfit backtested neural networks (they never generalize)

#### ML Implementation Priority
1. **Phase 1:** Rule-based system first. Get it profitable.
2. **Phase 2:** Add FinBERT for news sentiment.
3. **Phase 3:** Regime classifier (HMM or Random Forest on macro features).
4. **Phase 4:** Phase 4: Pattern recognition layer.

---

## Part 6 — Data Architecture Plan

### 6.1 Data Sources and Feeds

| Data Type | Source | Frequency | Priority |
|---|---|---|---|
| Live market data | Zerodha Kite WebSocket | Real-time tick | Critical |
| Historical OHLCV | Zerodha Historical API | Daily pull | Critical |
| FII/DII flows | NSE website scraper | Daily 8 AM | High |
| India VIX | NSE website | Every 15 min | High |
| Global indices futures | Yahoo Finance / Investing.com API | Every 15 min | High |
| Crude oil price | EIA / Investing.com | Every 15 min | High |
| DXY, US bonds | FRED API (free) | Daily | High |
| News headlines | NewsAPI / ET Markets / Moneycontrol RSS | Real-time | Medium |
| Earnings calendar | NSE corporate actions | Weekly pull | High |
| Economic calendar | Investing.com API | Weekly pull | High |
| Monsoon data | IMD website | Weekly | Seasonal |
| Auto sales data | FADA website | Monthly (1st) | Monthly |

### 6.2 Data Storage Architecture

```
Raw Layer (Bronze):
├── Raw tick data → Time-series DB (TimescaleDB or InfluxDB)
├── News articles → Document store (MongoDB)
└── Macro data → PostgreSQL (structured)

Processed Layer (Silver):
├── OHLCV candles (1min, 5min, 15min, daily)
├── Computed indicators
└── Sentiment scores

Signal Layer (Gold):
├── Trade signals with reasoning
├── Backtest results
└── Trade journal entries
```

---

## Part 7 — Backtesting Framework (Do It Right)

> *"A backtest that makes money always makes money. A live system rarely does — unless you did this right."*

### 7.1 The Right Backtesting Methodology

**Common mistakes to avoid:**
1. **Look-ahead bias** — Using data that wasn't available at trade time (e.g., using the day's close to decide morning entry)
2. **Survivorship bias** — Testing on current Nifty 50 composition; stocks that got delisted are excluded
3. **Ignoring transaction costs** — Zerodha charges: brokerage + STT + exchange fees + GST + SEBI charges ≈ 0.05–0.10% per side
4. **Ignoring slippage** — For ₹5Cr+ strategies, slippage on illiquid stocks can kill alpha
5. **In-sample overfitting** — If you tune your strategy to the last 5 years, it will fail

**Correct approach:**
```
Full Data:          2015–2024 (10 years including COVID crash)

Split:
├── Training:       2015–2021 (strategy development)
├── Validation:     2022–2023 (parameter tuning)
└── Test (OOS):     2024–present (untouched until final evaluation)

Walk-forward Testing:
├── Train on 3 years → test on next 6 months → roll forward
└── Minimum 8 rolling windows required
```

### 7.2 Minimum Performance Metrics to Proceed to Live

| Metric | Minimum Threshold | Target |
|---|---|---|
| Win rate | > 45% | 50–55% |
| Profit factor | > 1.5 | > 2.0 |
| Max drawdown | < 20% | < 12% |
| Sharpe Ratio | > 1.0 | > 1.5 |
| Calmar Ratio | > 1.0 | > 1.5 |
| Consecutive losses (max) | < 8 | < 5 |
| OOS performance vs IS | > 70% of IS | > 85% |

**If OOS performance < 70% of in-sample → The strategy is overfit. Do not go live.**

### 7.3 Paper Trading Requirement

- Minimum **60 trading days** of paper trading before live deployment
- Paper trade must simulate real slippage and costs
- Track: Did the paper system behave as backtested? Divergence > 20% → investigate before going live

---

## Part 8 — Technology Stack Plan

### 8.1 Recommended Stack (Production-Grade)

```
Data Layer:
├── TimescaleDB (time-series market data)
├── PostgreSQL (trades, users, config)
└── Redis (real-time cache, tick data buffer)

Backend Engine:
├── Python 3.11+ (core trading logic)
├── FastAPI (REST API + WebSocket)
├── Celery + Redis (async task queue for pre-market jobs)
└── APScheduler (cron-like scheduling)

Trading Libraries:
├── kiteconnect (official Zerodha SDK)
├── pandas + numpy (data manipulation)
├── ta-lib (technical indicators)
├── scikit-learn (ML models)
└── transformers / FinBERT (NLP)

Frontend Dashboard:
├── React + TypeScript
├── TradingView Lightweight Charts (charting)
├── Recharts (analytics dashboards)
└── WebSocket client (live P&L)

Infrastructure:
├── Option A (Personal): Local machine + VPS for redundancy
└── Option B (Scale): AWS EC2 (Mumbai region — lowest latency to NSE)
                       + RDS + ElastiCache
```

### 8.2 Module Structure

```
zerodha_system/
├── core/
│   ├── config.py              # Environment variables, API keys (encrypted)
│   ├── broker.py              # Zerodha Kite wrapper
│   └── database.py            # DB connections
│
├── data/
│   ├── market_data.py         # Live + historical data fetchers
│   ├── global_macro.py        # US futures, crude, DXY fetchers
│   ├── fii_dii.py             # NSE FII/DII flow scraper
│   └── news_feed.py           # News + earnings calendar
│
├── analysis/
│   ├── macro_scanner.py       # Global risk score computation
│   ├── sector_engine.py       # Sector rotation + strength ranking
│   ├── technical.py           # All indicator computations
│   ├── sentiment.py           # NLP on news headlines
│   └── regime_classifier.py   # Market regime (bull/bear/chop)
│
├── strategies/
│   ├── intraday/
│   │   ├── orb.py             # Opening Range Breakout
│   │   ├── vwap_reversion.py  # VWAP mean reversion
│   │   └── momentum.py        # Trend following
│   └── swing/
│       ├── breakout.py        # Swing breakout
│       └── earnings.py        # Pre/post earnings plays
│
├── risk/
│   ├── position_sizer.py      # Kelly criterion + fixed fractional
│   ├── portfolio_risk.py      # Correlation-adjusted risk
│   └── kill_switch.py         # Emergency stop logic
│
├── execution/
│   ├── order_manager.py       # Order placement + modification
│   ├── slippage_manager.py    # Smart order routing
│   └── trade_logger.py        # Trade journal
│
├── ml/
│   ├── pattern_recognizer.py  # CNN on candle patterns
│   ├── sentiment_model.py     # FinBERT inference
│   └── regime_model.py        # HMM regime classifier
│
├── backtesting/
│   ├── engine.py              # Event-driven backtest engine
│   ├── metrics.py             # Performance metrics
│   └── walk_forward.py        # Walk-forward testing
│
├── scheduler/
│   ├── premarket_job.py       # 7 AM daily pre-market run
│   ├── intraday_job.py        # Market hours runner
│   └── eod_job.py             # End-of-day reconciliation
│
├── dashboard/                 # React frontend
│   ├── components/
│   │   ├── LivePnL.tsx
│   │   ├── TradeSignals.tsx
│   │   ├── MacroPanel.tsx
│   │   └── RiskMetrics.tsx
│   └── pages/
│
└── alerts/
    ├── telegram_bot.py        # Telegram signal alerts
    ├── email_alerts.py        # Email notifications
    └── mobile_push.py         # Firebase push (optional)
```

---

## Part 9 — Security Plan

### 9.1 API Key Security
- Store Zerodha API key + secret in `.env` only; NEVER in code
- Use `python-dotenv` + `cryptography` for encryption at rest
- Rotate access tokens daily (Zerodha tokens expire daily — automate refresh)
- Never log the access token to files

### 9.2 System Security
- Run on dedicated machine; no shared credentials
- VPN for remote access to dashboard
- Two-factor authentication on all admin interfaces
- Database access: local only or SSH tunnel; never open port 5432 to internet

### 9.3 Fail-Safe Mechanisms

| Failure Type | Response |
|---|---|
| API connection lost | Pause all entries; close open positions via market order |
| Daily loss limit hit | Kill switch: flat all positions, email + telegram alert |
| Unusual order (10× normal size) | Reject + alert; manual review required |
| VIX spike > 35% in 30 mins | Emergency exit all positions |
| Zerodha system outage | Pre-defined exit plan; phone backup for key positions |
| Server crash | Positions remain open (already placed); reconcile on restart |

---

## Part 10 — Implementation Roadmap

### Phase 1: Foundation (Weeks 1–6)
- [ ] Set up local development environment
- [ ] Zerodha Kite API integration (paper trading mode)
- [ ] Build data fetchers: market data, FII/DII, macro feeds
- [ ] Implement technical indicators module
- [ ] Build basic pre-market scanner
- [ ] Build backtesting engine (no ML yet)
- [ ] Test 2 strategies on 5-year historical data

### Phase 2: Intelligence Layer (Weeks 7–12)
- [ ] Build sector rotation engine
- [ ] Build macro risk scorer
- [ ] Add news sentiment (FinBERT)
- [ ] Add India VIX + regime classifier
- [ ] Walk-forward backtest all strategies
- [ ] Build dashboard (basic P&L + signals)

### Phase 3: Paper Trading (Weeks 13–22 — 60 days minimum)
- [ ] Full paper trade execution (Zerodha paper mode)
- [ ] Compare to backtest expectations
- [ ] Fine-tune risk parameters based on paper performance
- [ ] Build Telegram alert bot
- [ ] Stress-test kill switch and fail-safes

### Phase 4: Live Trading (Week 23+)
- [ ] Start with 10–20% of planned capital
- [ ] One strategy only (best performer from paper)
- [ ] Daily reconciliation for first 30 days
- [ ] Scale up only after 2 consecutive profitable months

### Phase 5: Enhancement (Month 6+)
- [ ] Add ML pattern recognition
- [ ] Multi-strategy portfolio
- [ ] Mobile dashboard
- [ ] Performance analytics and trade journaling AI

---

## Part 11 — Compliance and Legal

### SEBI Regulations to Follow
- Algo trading requires **SEBI-approved broker API** — Zerodha Kite qualifies
- For personal use: no additional SEBI registration required
- For **commercial/multi-user** use: requires registration as a Portfolio Manager (PMS) or Investment Advisor (IA) with SEBI
- SEBI circular on algo trading (Nov 2021) — all algos must route through broker API; direct exchange API is not permitted for non-member entities

### Tax Implications (India)
- Intraday trading profits: **Speculative Business Income** (taxed at slab rate)
- Delivery / swing trades held < 1 year: **Short-term capital gains (STCG)** at 20%
- Delivery held > 1 year: **Long-term capital gains (LTCG)** above ₹1.25 lakh at 12.5%
- Futures & Options profits: **Non-speculative Business Income** (can offset against other business losses)
- **Mandatory:** Maintain trade logs; your CA will need them for ITR-3 or ITR-4 filing

---

## Appendix A — Economic Calendar — Key Annual Events

| Month | Event | Sectors Impacted |
|---|---|---|
| January | Q3 earnings season begins | All |
| February 1 | Union Budget | All — single biggest annual event |
| March–April | Advance tax data | Earnings preview signal |
| April–May | Q4 earnings season | All |
| June | Monsoon onset | FMCG, Auto, Agri, Rural Finance |
| June | RBI MPC (bi-monthly) | Banking, NBFC, Rate-sensitives |
| July–August | Q1 earnings season | All |
| August | Independence Day policy announcements | Infrastructure, Defence |
| Sept–Oct | Q2 earnings season | All |
| October | Festive season begins (Navratri, Diwali) | Auto, FMCG, Consumer Durables |
| November | Diwali — Muhurat trading | Sentiment event; often bullish |
| December | Pre-budget positioning begins | Infra, capex stocks |

---

## Appendix B — Critical Ratios and Thresholds Quick Reference

| Indicator | Safe Zone | Caution | Danger |
|---|---|---|---|
| India VIX | < 17 | 17–22 | > 22 |
| US VIX (CBOE) | < 20 | 20–28 | > 28 |
| Brent Crude | < $85 | $85–$100 | > $100 |
| DXY | < 103 | 103–106 | > 106 |
| INR vs USD | < ₹84 | ₹84–₹87 | > ₹87 |
| US 10Y Yield | < 4.2% | 4.2–4.8% | > 4.8% |
| FII Daily Flow | > +₹1,000 Cr | -₹1,000 to +₹1,000 Cr | < -₹2,000 Cr |

---

## Final Words from the Panel

After 20 years, here is what we know with certainty:

1. **No system wins every day.** The goal is positive expectancy over 200+ trades, not winning tomorrow.

2. **The global macro environment will override your best technical setup.** Always check Layer 1 first.

3. **Sector timing matters more than stock picking.** Being in the right sector with a mediocre stock beats being in the wrong sector with the best stock.

4. **The market you backtested on is not the market you will trade.** New regimes (rate cycles, geopolitical shifts, new technologies) require strategy adaptation.

5. **The kill switch is not a failure. It is the feature that saves you.** Traders who last 20 years are the ones who walked away when they should have.

6. **Start small. Scale only what works.** The entire Phase 1–4 roadmap uses real money only in Phase 4, and only 10–20% of capital. This is intentional.

7. **Your edge is not the algorithm. Your edge is the discipline to follow it.**

---

*Document Version: 1.0 | For Planning Purposes Only | Consult SEBI-registered advisor before trading*