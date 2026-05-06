import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from analysis.macro_scanner import risk_scanner
from analysis.sector_engine import sector_engine
from analysis.stock_scanner import stock_scanner

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

_ANALYTICS_ADJUSTMENTS: dict = {}
_ANALYTICS_LOADED_DATE: str = ""


def _load_analytics_adjustments(trade_type: str = "SWING", regime: str = "NEUTRAL") -> dict:
    """
    Loads trade analytics and implements Hierarchical Bayesian Shrinkage.
    Metric: Expectancy per unit risk (Avg R-Multiple).
    Hierarchy: Global -> Mode -> Regime -> Window.
    """
    global _ANALYTICS_ADJUSTMENTS, _ANALYTICS_LOADED_DATE
    today_str = date.today().isoformat()
    # Cache key includes type and regime
    cache_key = f"{today_str}:{trade_type}:{regime}"
    if _ANALYTICS_LOADED_DATE == cache_key:
        return _ANALYTICS_ADJUSTMENTS

    try:
        from core.database import SessionLocal
        from core.models import TradeAnalytics
        cutoff = (date.today() - timedelta(days=60)).isoformat() # Extended lookback
        db = SessionLocal()
        try:
            rows = (
                db.query(TradeAnalytics)
                .filter(TradeAnalytics.date >= cutoff)
                .all()
            )
        finally:
            db.close()
    except Exception as e:
        logger.debug(f"Could not load trade analytics: {e}")
        return {}

    # Aggregate stats by segment
    stats = defaultdict(lambda: {"trade_count": 0, "total_r": 0.0})
    for row in rows:
        key = (row.segment_type, row.segment_value)
        stats[key]["trade_count"] += row.trade_count
        stats[key]["total_r"] += row.total_r

    def get_expectancy(seg_type, seg_val, prior_expectancy=0.0):
        s = stats.get((seg_type, seg_val))
        # Expert Review: Require a minimum of 50 closed trades in a window before any adjustment.
        if not s or s["trade_count"] < 50:
            return prior_expectancy
        
        raw_expectancy = s["total_r"] / s["trade_count"]
        # Simple Shrinkage: weight raw by count, pull towards prior
        # C=30 is a "strength" parameter (requires 30 trades beyond 50 to be 50% confident in raw)
        C = 30 
        weight = (s["trade_count"] - 50) / (s["trade_count"] - 50 + C)
        return (weight * raw_expectancy) + ((1 - weight) * prior_expectancy)

    # 1. Global Expectancy
    e_global = get_expectancy("GLOBAL", "ALL", prior_expectancy=0.0)
    
    # 2. Mode Expectancy (Swing vs Intraday)
    e_mode = get_expectancy("MODE", trade_type, prior_expectancy=e_global)
    
    # 3. Regime Expectancy
    e_regime = get_expectancy("REGIME", regime, prior_expectancy=e_mode)
    
    # 4. Window Expectancy (The most granular)
    windows = ["POWER_1", "CHOP", "POWER_2", "OBSERVE", "CLOSING"]
    adjustments = {}
    for win in windows:
        e_win = get_expectancy("TIME_WINDOW", win, prior_expectancy=e_regime)
        
        # Convert Expectancy to Confluence Score Adjustment
        # Expectancy > 0.5R is strong (+1), < -0.2R is weak (-1)
        if e_win > 0.4:
            adjustments[win] = 1
        elif e_win < -0.1:
            adjustments[win] = -1
        else:
            adjustments[win] = 0

    _ANALYTICS_ADJUSTMENTS = adjustments
    _ANALYTICS_LOADED_DATE = cache_key
    return adjustments


def _get_catalyst_for_symbol(symbol: str) -> str | None:
    """
    Returns catalyst with staleness timer (Professional Taxonomy).
    Expert Review: Use bulk/block deals as catalyst inputs with decay.
    """
    from harvesters.idea_queue import idea_queue
    ideas = idea_queue.get_ideas_for_symbol(symbol)
    from datetime import datetime as dt
    now = dt.utcnow()
    
    for idea in ideas:
        # Calculate staleness
        ts = idea.get("timestamp")
        if not ts: continue
        days_old = (now - ts).days
        
        signal_type = idea.get("signal_type", "")
        
        # Block/Bulk deals are high-conviction catalysts
        if signal_type in ("BLOCK_DEAL", "BULK_DEAL", "SMART_MONEY"):
            if days_old <= 2:
                return f"{signal_type} (Fresh)"
            elif days_old <= 5:
                return f"{signal_type} (Stale)"
        
        if signal_type == "CORP_ACTION" and days_old <= 5:
            return "CORP_ACTION (Fresh)"

    return None


def _score_confluence(pick: dict, trade_type: str, macro_state: dict, sector_rank: int) -> tuple[float, list]:
    """
    Weighted, Bucket-based Confluence Scoring Model.
    Max Score: 12.0
    
    Buckets:
    1. Market Regime (2.0)
    2. Sector Strength (2.0)
    3. Trend Structure (2.0)
    4. Momentum (1.5)
    5. Volume/Liquidity (1.5)
    6. Catalyst (1.0)
    7. Risk/Reward (2.0)
    """
    score = 0.0
    met = []

    # --- 1. Market Regime (Max 2.0) ---
    regime = macro_state.get('regime', 'NEUTRAL')
    m_score = macro_state.get('score', 5)
    if regime == "RISK_ON":
        score += 2.0
        met.append("Market Regime: RISK_ON (+2.0)")
    elif regime == "NEUTRAL":
        score += 1.0
        met.append("Market Regime: NEUTRAL (+1.0)")
    
    # --- 2. Sector Strength (Max 2.0) ---
    if sector_rank == 1:
        score += 2.0
        met.append("Sector Rank: #1 (+2.0)")
    elif sector_rank <= 3:
        score += 1.0
        met.append("Sector Rank: Top 3 (+1.0)")

    # --- 3. Trend Structure (Max 2.0) ---
    # Aligned with StockScanner logic (EMA 50 for Intraday, EMA 200 for Swing)
    if pick.get('technical_score', 0) >= 1: # Basic trend check from scanner
        score += 1.0
        met.append("Trend Alignment (+1.0)")
    
    # Expert Review: EMA Fanning is a shape condition, not a primary alpha.
    ema9 = pick.get('ema9', 0)
    ema21 = pick.get('ema21', 0)
    cmp = pick.get('cmp', 0)
    if cmp > ema9 > ema21 and ema21 > 0:
        score += 0.5
        met.append("EMA Fanning (Shape Condition) (+0.5)")

    # Orthogonal Feature: Relative Volume Percentile (Harder to crowd)
    rv_pct = pick.get('rel_vol_pct', 50.0)
    if rv_pct >= 90:
        score += 1.5
        met.append(f"High RVOL ({rv_pct}th pct) (+1.5)")
    elif rv_pct >= 70:
        score += 0.5
        met.append(f"Elevated RVOL ({rv_pct}th pct) (+0.5)")

    # --- 4. Momentum (Max 1.0) ---
    rsi = pick.get('rsi', 0)
    if rsi >= 65:
        score += 1.0
        met.append(f"Strong Momentum (RSI {rsi}) (+1.0)")

    # --- 5. Volume/Liquidity (Max 1.5) ---
    # Note: StockScanner already filters for 50Cr+ turnover for Intraday
    liq = pick.get('liquidity_cr', 0)
    if liq > 200:
        score += 1.5
        met.append(f"High Liquidity ({liq} Cr) (+1.5)")
    elif liq > 100:
        score += 0.75
        met.append(f"Good Liquidity ({liq} Cr) (+0.75)")

    # --- 6. Catalyst (Max 1.0) ---
    catalyst = _get_catalyst_for_symbol(pick['symbol'])
    if catalyst:
        score += 1.0
        met.append(f"Catalyst: {catalyst} (+1.0)")

    # --- 7. Risk/Reward (Max 2.0) ---
    rr = pick.get('risk_reward', 0)
    if rr >= 3.0:
        score += 2.0
        met.append(f"Excellent R:R ({rr}:1) (+2.0)")
    elif rr >= 2.0:
        score += 1.0
        met.append(f"Good R:R ({rr}:1) (+1.0)")

    # Analytics Adjustment (Historical Feedback)
    market_window = pick.get('market_window', 'POWER_1')
    adj = _load_analytics_adjustments(trade_type, regime).get(market_window, 0)
    if adj != 0:
        score = max(0.0, min(12.0, score + adj))
        dir_label = "PROFITABLE WINDOW" if adj > 0 else "LOSS-PRONE WINDOW"
        met.append(f"Feedback Adj: {adj} ({dir_label})")

    return round(score, 1), met


def _regime_blocks_swing(risk_level: str, nifty_below_20dma: bool) -> bool:
    """
    Hard stop: block all new swing LONG entries when both conditions are true:
    - India VIX regime is HIGH (score >= 7)
    - Nifty is below its 20-DMA (broader market in downtrend)
    Restricts the system to INTRADAY only in bear-trending conditions.
    """
    return risk_level == "HIGH" and nifty_below_20dma


def _nifty_below_20dma() -> bool:
    """Check if Nifty 50 spot is below its 20-day moving average."""
    try:
        import yfinance as yf
        import pandas as pd
        df = yf.Ticker("^NSEI").history(period="2mo", interval="1d")
        if df.empty or len(df) < 20:
            return False
        close = df['Close']
        return float(close.iloc[-1]) < float(close.rolling(20).mean().iloc[-1])
    except Exception:
        return False


def _panel_scalper(pick: dict) -> str:
    """Execution-focused read: ORB, VWAP, and precise entry instruction."""
    orb = pick.get('orb_status', 'PRE-MARKET')
    vwap = pick.get('vwap')
    cmp = pick.get('cmp', 0)
    atr_pct = round((pick.get('atr', 0) / cmp) * 100, 2) if cmp else 0

    if orb == "UP":
        exec_note = f"entry valid — buy above ORB high ₹{pick.get('orb_high')}, not on open"
    elif orb == "INSIDE":
        if vwap and cmp > vwap:
            exec_note = f"holding VWAP ₹{vwap} — wait for ORB break or 15m close above ₹{pick.get('orb_high')}"
        else:
            exec_note = "price inside ORB and below VWAP — no entry yet, watch for breakout"
    elif orb == "DOWN":
        exec_note = "ORB breakdown — avoid long, potential short below ORB low"
    else:
        exec_note = "pre-market scan only — confirm entry after 9:30 AM candle closes"

    regime = "VIX below 17, tight scalps viable" if pick.get('vix_regime') == "SCALP-FRIENDLY" else "VIX elevated, trade only with clear directional confirmation"
    return f"{exec_note}. ATR {atr_pct}% of price. {regime}."


def _panel_risk_manager(pick: dict, is_swing: bool = False) -> str:
    """Position sizing and risk context from ATR and R:R."""
    cmp = pick.get('cmp', 0)
    sl = pick.get('stop_loss', 0)
    atr = pick.get('atr', 0)
    risk_per_share = round(cmp - sl, 2)
    atr_pct = round((atr / cmp) * 100, 2) if cmp else 0

    if is_swing:
        rr_t1 = pick.get('risk_reward_t1', 0)
        rr_t2 = pick.get('risk_reward_t2', 0)
        rr_note = f"T1 R:R {rr_t1}:1, T2 R:R {rr_t2}:1"
        hold = "3-10 days"
    else:
        rr = pick.get('risk_reward', 0)
        rr_note = f"R:R {rr}:1"
        hold = "intraday (square-off 3:15 PM)"

    lots_500 = int(500 / risk_per_share) if risk_per_share > 0 else 0
    return (
        f"Risk ₹{risk_per_share}/share ({atr_pct}% of price). "
        f"For ₹500 risk budget: ~{lots_500} shares. "
        f"{rr_note}. Hold: {hold}."
    )


def _panel_trend_analyst(pick: dict) -> str:
    """Multi-timeframe trend read: 200-DMA, weekly RSI, relative strength."""
    signals = pick.get('signals', [])
    weekly_rsi = pick.get('weekly_rsi')
    rs_pct = pick.get('rel_strength_pct')

    above_200 = any("200-DMA" in s and "long-term uptrend" in s for s in signals)
    below_200 = any("Below 200-DMA" in s for s in signals)
    above_50 = any("50-DMA" in s for s in signals)

    if below_200:
        trend_read = "below 200-DMA — trading against the primary trend, high failure rate for swing longs"
    elif above_200 and above_50:
        trend_read = "above both 200-DMA and 50-DMA — trend fully aligned, pullback entries preferred"
    elif above_200:
        trend_read = "above 200-DMA but below 50-DMA — recovering, wait for 50-DMA reclaim as entry trigger"
    else:
        trend_read = "trend data unavailable"

    rsi_note = ""
    if weekly_rsi:
        if 45 < weekly_rsi < 65:
            rsi_note = f" Weekly RSI {weekly_rsi} in ideal zone — momentum healthy, room to extend."
        elif weekly_rsi >= 65:
            rsi_note = f" Weekly RSI {weekly_rsi} — extended, reduce position size or skip."
        else:
            rsi_note = f" Weekly RSI {weekly_rsi} — weak weekly momentum."

    rs_note = ""
    if rs_pct is not None:
        rs_note = f" RS vs Nifty: {'+' if rs_pct >= 0 else ''}{rs_pct}% — {'leader' if rs_pct > 0 else 'laggard'}."

    return f"{trend_read}.{rsi_note}{rs_note}"


def _panel_fundamental_analyst(pick: dict) -> str:
    """Valuation and quality read: P/E, ROE, D/E, growth, event risk."""
    f = pick.get('fundamentals', {})
    roe = f.get('roe') or 0
    de = f.get('debt_to_equity') or 0
    pe = f.get('pe_ratio')
    eg = f.get('earnings_growth')
    rg = f.get('revenue_growth')
    earnings_flag = pick.get('earnings_flag')

    parts = []

    if roe > 15:
        parts.append(f"ROE {round(roe, 1)}% — strong capital efficiency")
    elif roe > 8:
        parts.append(f"ROE {round(roe, 1)}% — adequate")
    elif roe > 0:
        parts.append(f"ROE {round(roe, 1)}% — below par, prefer higher quality names")

    if de > 0:
        if de < 0.5:
            parts.append(f"D/E {round(de, 2)} — virtually debt-free")
        elif de < 1.0:
            parts.append(f"D/E {round(de, 2)} — manageable leverage")
        else:
            parts.append(f"D/E {round(de, 2)} — elevated leverage, factor into downside risk")

    if pe:
        if pe < 15:
            parts.append(f"P/E {round(pe, 1)} — value zone")
        elif pe < 30:
            parts.append(f"P/E {round(pe, 1)} — fair valued")
        else:
            parts.append(f"P/E {round(pe, 1)} — priced for perfection, no margin of safety")

    if eg is not None and eg > 0:
        parts.append(f"EPS growing {round(eg * 100, 1)}%")
    if rg is not None and rg > 0:
        parts.append(f"revenue growing {round(rg * 100, 1)}%")

    if earnings_flag:
        parts.append(f"*** {earnings_flag} ***")

    return ". ".join(parts) if parts else "Fundamental data unavailable for this symbol."


def generate_recommendations(execute_paper_trades=False):
    print("\n" + "="*60)
    print("      ZERODHA RESEARCH ENGINE - 60-DAY LEARNING PHASE")
    print("="*60)

    from execution.paper_broker import paper_broker
    from core.config import settings
    from ml.trade_learner import trade_learner
    import pytz
    ist = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist)

    # 1. Minimum Validity Check (System Integrity Only)
    is_blackout = (now_ist.hour == 9 and 15 <= now_ist.minute <= 25)
    
    logger.info("Updating Research Portfolio...")

    # ── Session Risk Init (Simplified for Learning) ──────────────────────────
    summary = paper_broker.get_portfolio_summary()
    print(f"\n[RESEARCH] Closed Trades: {summary['closed_trades']} | Active: {summary['active_trades']}")

    # ── Layer 1: Global Macro Risk (Tagging Only) ──────────────────────────
    logger.info("Running Layer 1: Global Macro Risk Scan...")
    risk_env = risk_scanner.evaluate_risk()
    risk_regime = risk_env['regime']

    print(f"\n[LAYER 1] Market Sentiment: {risk_regime} ({risk_env['description']})")
    
    # ── Flat Entry Threshold (Exploration-First) ─────────────────────────────
    trade_threshold = settings.FLAT_ENTRY_THRESHOLD
    print(f"\n[LEARNING] Exploration Mode: ACTIVE | Flat Threshold: {trade_threshold}")

    # ── Shadow Models (Logged but not enforced) ──────────────────────────────
    shadow_threshold = trade_learner.adjust_threshold(8.5) # What a production system would do
    shadow_blocked_sectors = [p['value'] for p in trade_learner.get_failure_patterns() if p['type'] == 'SECTOR_FAILURE']

    # ── Layer 2: Sector Rotation ─────────────────────────────────────────────
    logger.info("Running Layer 2: Sector Rotation Engine...")
    sector_scores = sector_engine.get_sector_sentiment(risk_env['score'], risk_env['details'], None)
    ranked_sectors = sector_engine.rank_sectors(sector_scores)

    # ── INTRADAY PICKS ───────────────────────────────────────────────────────
    from strategies.intraday.momentum import IntradayAnalyzer
    intraday_analyzer = IntradayAnalyzer()
    
    # Generate broad universe from top sectors
    all_stocks = []
    seen_syms = set()
    for sec_info in ranked_sectors[:5]: # Wider scan for learning
        sector = sec_info['sector']
        sector_syms = sector_engine.get_symbols_for_sector(sector, limit=20)
        for sym in sector_syms:
            if sym not in seen_syms:
                all_stocks.append(sym)
                seen_syms.add(sym)

    print(f"\n{'─'*70}\n  INTRADAY CANDIDATES\n{'─'*70}")
    
    # Execute all valid candidates meeting flat threshold
    intraday_picks = intraday_analyzer.scan_intraday(all_stocks, risk_env['raw_data'].get('INDIA_VIX', {}).get('value', 18.0))

    for pick in intraday_picks:
        score = pick['score']
        symbol = pick['symbol']
        
        # Validity Check
        if score < trade_threshold:
            continue
            
        # Shadow Analytics
        shadow_data = {
            "would_be_blocked_by_shadow_threshold": score < shadow_threshold,
            "would_be_blocked_by_sector_penalty": symbol in shadow_blocked_sectors,
            "shadow_threshold_value": shadow_threshold
        }

        print(f"  [CANDIDATE] {symbol:<12} | Score: {score:>4} | Status: VALID")
        
        if execute_paper_trades and not paper_broker.is_symbol_active(symbol):
            # Learning Position Sizing: Capped at ₹500 risk
            risk_per_share = pick['cmp'] - pick['stop_loss']
            qty = int(settings.MAX_LOSS_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0

            if qty > 0:
                # Limit size to notional cap (1% of 2L = 2000)
                max_qty_notional = int(2000 / pick['cmp'])
                qty = min(qty, max_qty_notional)

                paper_broker.execute_virtual_buy(
                    symbol=symbol,
                    price=pick['cmp'],
                    quantity=qty,
                    target=pick['target_1'],
                    sl=pick['stop_loss'],
                    strategy_id=pick['strategy_id'],
                    strategy_family=pick['strategy_family'],
                    strategy_variant=pick['strategy_variant'],
                    score=score,
                    signals=pick['signals'],
                    regime_context=pick['regime_context'],
                    sector=None, # Could fetch from mapper
                    trade_type="INTRADAY",
                    shadow_data=shadow_data,
                    learning_metadata=pick.get('learning_metadata', {}),
                    market_window_at_entry=pick.get('learning_metadata', {}).get('window'),
                )

    paper_broker.print_portfolio()

    # Wire tournament into signal flow
    try:
        from tournament_trigger import tournament_trigger
        features_by_symbol = {
            pick['symbol']: {"close": pick['cmp'], "volume": pick.get('volume', 0)}
            for pick in intraday_picks
            if pick['score'] >= trade_threshold
        }
        if features_by_symbol:
            logger.info(f"🎯 Firing tournament for {len(features_by_symbol)} symbols ({risk_regime})")
            tournament_trigger.fire_if_signals(risk_regime, features_by_symbol)
    except Exception as e:
        logger.error(f"Tournament trigger error: {e}", exc_info=True)

    print("\n" + "="*60)
    print("Disclaimer: Not financial advice. For educational purposes only.")
    print("="*60 + "\n")


if __name__ == "__main__":
    import sys
    if "--eod" in sys.argv:
        from execution.paper_broker import paper_broker
        print("Running EOD portfolio update...")
        paper_broker.eod_update()
    elif "--serve" in sys.argv or "--dashboard" in sys.argv:
        import uvicorn
        print("Starting dashboard at http://localhost:8000  (Ctrl+C to stop)")
        uvicorn.run("dashboard.app:app", host="0.0.0.0", port=8000, reload=False)
    else:
        paper_mode = "--paper" in sys.argv
        generate_recommendations(execute_paper_trades=paper_mode)
