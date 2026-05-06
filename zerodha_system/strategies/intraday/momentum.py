import logging
from datetime import datetime, date
import pandas as pd
import pytz
import yfinance as yf
from analysis.technical import TechnicalIndicators
from analysis.stock_scanner import StockScanner

logger = logging.getLogger(__name__)

IST = pytz.timezone("Asia/Kolkata")

_PARAM_CACHE: dict = {}
_PARAM_CACHE_TTL: datetime | None = None
_PARAM_CACHE_TTL_HOURS = 24
_DEFAULT_PARAMS = {"wma_fast": 9, "wma_slow": 21, "rsi_entry": 55}


def _load_all_params() -> dict:
    """Bulk-loads all SymbolParameters rows. Returns {} on any error (e.g. table not yet created)."""
    try:
        from core.database import SessionLocal
        from core.models import SymbolParameters
        db = SessionLocal()
        try:
            rows = db.query(SymbolParameters).all()
            return {r.symbol: {"wma_fast": r.wma_fast, "wma_slow": r.wma_slow, "rsi_entry": r.rsi_entry} for r in rows}
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Could not load symbol params from DB: {e}")
        return {}


def _get_symbol_params(symbol: str) -> dict:
    """
    3-tier strategy lookup (priority order):
    1. strategy_assignments → strategy_configs (promoted Idea Harvester)
    2. symbol_parameters (Parameter Harvester tuned values)
    3. _DEFAULT_PARAMS (9/21 EMA fallback)
    Uses in-memory cache refreshed every 24 hours.
    """
    global _PARAM_CACHE, _PARAM_CACHE_TTL
    now = datetime.utcnow()

    # Tier 1: Check for promoted Idea Harvester strategy
    try:
        from core.database import SessionLocal
        from core.models import StrategyAssignment, StrategyConfig
        import json

        session = SessionLocal()
        try:
            assignment = session.query(StrategyAssignment).filter_by(
                symbol=symbol, active=True
            ).first()
            if assignment:
                config = session.query(StrategyConfig).filter_by(
                    strategy_id=assignment.strategy_id
                ).order_by(StrategyConfig.id.desc()).first()
                if config:
                    strategy_config = json.loads(config.config_json or "{}")
                    logger.info(f"Using promoted strategy for {symbol}: v{config.version}")
                    return strategy_config
        finally:
            session.close()
    except Exception as e:
        logger.debug(f"Tier 1 strategy lookup failed: {e}")

    # Tier 2: Use cached Parameter Harvester results
    if _PARAM_CACHE_TTL is None or (now - _PARAM_CACHE_TTL).total_seconds() > _PARAM_CACHE_TTL_HOURS * 3600:
        _PARAM_CACHE = _load_all_params()
        _PARAM_CACHE_TTL = now

    if symbol in _PARAM_CACHE:
        logger.debug(f"Using Parameter Harvester tuned params for {symbol}")
        return _PARAM_CACHE[symbol]

    # Tier 3: Fallback to defaults
    logger.debug(f"Using default params for {symbol}")
    return _DEFAULT_PARAMS


def get_market_window() -> str:
    """
    Returns the current NSE trading window based on IST time.

    OBSERVE  09:15–09:45  Opening volatility — no new entries
    POWER_1  09:45–11:30  Best intraday setups ✅
    CHOP     11:30–13:30  Midday chop — manage open positions only
    POWER_2  13:30–15:00  Continuation / European-overlap momentum ✅
    CLOSING  15:00–15:30  Square off or trail tightly — no new entries
    CLOSED   otherwise    Market closed
    """
    now = datetime.now(IST)
    h, m = now.hour, now.minute
    t = h * 60 + m  # minutes since midnight

    if t < 9 * 60 + 15 or t >= 15 * 60 + 30:
        return "CLOSED"
    if t < 9 * 60 + 45:
        return "OBSERVE"
    if t < 11 * 60 + 30:
        return "POWER_1"
    if t < 13 * 60 + 30:
        return "CHOP"
    if t < 15 * 60:
        return "POWER_2"
    return "CLOSING"


from core.config import settings

def vix_regime(india_vix: float) -> str:
    """
    Classify India VIX into actionable regime.
    IDEAL    < 14  → full position size, trend trades work well
    CAUTIOUS 14–20 → half position size, be selective
    AVOID    20–25 → no new entries (Relaxed in LEARNING_MODE)
    DANGER   ≥ 25  → no new positions
    """
    if india_vix < 14:
        return "IDEAL"
    if india_vix < 20:
        return "CAUTIOUS"
    if india_vix < 25:
        if settings.LEARNING_MODE:
            return "CAUTIOUS"
        return "AVOID"
    return "DANGER"


from ml.regime_tagger import regime_tagger

class IntradayAnalyzer:
    """
    Expert intraday recommendation engine.
    Optimized for the 60-day Learning Phase.
    Prioritizes data density over protection.
    """

    def __init__(self):
        self.ti = TechnicalIndicators()
        self.scanner = StockScanner()
        self._nifty_daily = None

    def _get_nifty_daily(self) -> pd.DataFrame:
        if self._nifty_daily is None:
            df = yf.Ticker("^NSEI").history(period="3mo", interval="1d")
            df.columns = [c.lower() for c in df.columns]
            df = self.ti.add_emas(df, [20, 50, 200])
            self._nifty_daily = df
        return self._nifty_daily

    def fetch_intraday_data(self, symbol: str) -> pd.DataFrame:
        try:
            yf_sym = f"{symbol}.NS" if not symbol.endswith(".NS") else symbol
            df = yf.Ticker(yf_sym).history(period="1d", interval="15m")
            if df.empty:
                return pd.DataFrame()
            df.columns = [c.lower() for c in df.columns]
            return df
        except Exception as e:
            logger.error(f"Intraday data fetch failed for {symbol}: {e}")
            return pd.DataFrame()

    def compute_orb(self, df_15m: pd.DataFrame) -> dict:
        """Opening Range Breakout from first two 15-min candles."""
        if df_15m.empty or len(df_15m) < 3:
            return {"orb_high": None, "orb_low": None, "orb_breakout": "PRE-MARKET"}

        last_date = df_15m.index[-1].date() if hasattr(df_15m.index[-1], 'date') else None
        if last_date != date.today():
            return {"orb_high": None, "orb_low": None, "orb_breakout": "PRE-MARKET"}

        orb_high = df_15m['high'].iloc[:2].max()
        orb_low = df_15m['low'].iloc[:2].min()
        current_price = df_15m['close'].iloc[-1]

        if current_price > orb_high:
            status = "UP"
        elif current_price < orb_low:
            status = "DOWN"
        else:
            status = "INSIDE"

        return {
            "orb_high": round(orb_high, 2),
            "orb_low": round(orb_low, 2),
            "orb_breakout": status,
        }

    def score_intraday(self, symbol: str, india_vix: float, sector_info: dict = None) -> dict | None:
        """
        Score a stock for intraday. 
        In Learning Mode, only blocks if CLOSED or insufficient data.
        """
        window = get_market_window()
        if window == "CLOSED":
            return None

        # Fetch data
        df_daily = self.scanner.fetch_data_yf(symbol, period="3mo", interval="1d")
        if df_daily.empty or len(df_daily) < 20:
            return None

        df_15m = self.fetch_intraday_data(symbol)
        has_intraday = not df_15m.empty and len(df_15m) >= 3

        # Regime Tagging (No gating in learning mode)
        nifty_df = self._get_nifty_daily()
        regime_context = regime_tagger.get_full_context(
            vix=india_vix, 
            nifty_df=nifty_df,
            sector_trend=sector_info.get('trend', 'flat') if sector_info else 'flat',
            sector_stress=sector_info.get('under_stress', False) if sector_info else False
        )

        # Look up per-symbol optimized WMA params; fall back to defaults gracefully.
        sym_params = _get_symbol_params(symbol)
        fast_period = sym_params["wma_fast"]
        slow_period = sym_params["wma_slow"]
        rsi_threshold = sym_params["rsi_entry"]

        # ── Daily indicators ──
        df_daily = self.ti.add_emas(df_daily, [fast_period, slow_period, 50])
        df_daily = self.ti.add_rsi(df_daily)
        df_daily = self.ti.add_atr(df_daily)
        df_daily = self.ti.add_camarilla_pivots(df_daily)
        df_daily = self.ti.add_supertrend(df_daily)
        df_daily = self.ti.add_obv(df_daily)
        df_daily = self.ti.add_stochastic_rsi(df_daily)

        last = df_daily.iloc[-1]
        prev = df_daily.iloc[-2]
        cmp = last['close']

        # ── 15-min indicators ──
        if has_intraday:
            df_15m = self.ti.add_emas(df_15m, [9, 21])
            df_15m = self.ti.add_vwap_bands(df_15m)

        orb = self.compute_orb(df_15m) if has_intraday else {"orb_breakout": "PRE-MARKET", "orb_high": None, "orb_low": None}

        # Derive VWAP info from vwap_bands
        vwap_val = None
        vwap_upper = None
        vwap_lower = None
        if has_intraday and 'vwap' in df_15m.columns:
            v = df_15m['vwap'].iloc[-1]
            vwap_val = round(v, 2) if not pd.isna(v) else None
            vu = df_15m['vwap_upper'].iloc[-1]
            vl = df_15m['vwap_lower'].iloc[-1]
            vwap_upper = round(vu, 2) if not pd.isna(vu) else None
            vwap_lower = round(vl, 2) if not pd.isna(vl) else None

        signals = []
        score = 0

        # ── 15-min signals ──
        if has_intraday:
            last_15m = df_15m.iloc[-1]
            avg_15m_vol = df_15m['volume'].mean()

            ema9_15m = last_15m.get('ema_9', float('nan'))
            ema21_15m = last_15m.get('ema_21', float('nan'))
            if not pd.isna(ema9_15m) and not pd.isna(ema21_15m):
                if ema9_15m > ema21_15m:
                    score += 2
                    signals.append("15m EMA 9>21 aligned (momentum)")
                else:
                    score -= 2
                    signals.append("15m EMA bearish — avoid long")

            if orb['orb_breakout'] == "UP":
                score += 2
                signals.append(f"ORB breakout UP (high ₹{orb['orb_high']})")
            elif orb['orb_breakout'] == "DOWN":
                score -= 1
                signals.append("ORB breakdown — bearish bias")

            if last_15m['volume'] > avg_15m_vol * 2:
                score += 2
                signals.append("Volume surge 2x+ on last candle")

            if vwap_val and cmp > vwap_val:
                score += 1
                signals.append(f"Price above intraday VWAP (₹{vwap_val})")

            # VWAP band signals
            if vwap_upper and cmp > vwap_upper:
                score -= 1
                signals.append(f"Price above VWAP upper band ₹{vwap_upper} — extended, avoid chasing")
            elif vwap_lower and abs(cmp - vwap_lower) / vwap_lower < 0.003:
                score += 1
                signals.append(f"Price near VWAP lower band ₹{vwap_lower} — VWAP retest entry")

        # ── Daily signals ──
        ema9 = last.get(f'ema_{fast_period}', float('nan'))
        ema21 = last.get(f'ema_{slow_period}', float('nan'))
        if not pd.isna(ema9) and not pd.isna(ema21) and ema9 > ema21:
            score += 1
            signals.append("Daily EMA 9>21 aligned")

        # Supertrend (daily): +2 if green, skip entirely if red
        st_green = last.get('supertrend_green', None)
        if st_green is True:
            score += 2
            signals.append(f"Supertrend green — trend confirmed long")
        elif st_green is False:
            score -= 2
            signals.append("Supertrend red — avoid longs")

        # OBV: rising 5-period slope = volume backing the move
        obv_slope = last.get('obv_slope', float('nan'))
        if not pd.isna(obv_slope) and obv_slope > 0:
            score += 1
            signals.append("OBV rising — volume confirms momentum")

        # StochRSI: %K crossing %D from below 20 = oversold bounce
        k = last.get('stochrsi_k', float('nan'))
        d = last.get('stochrsi_d', float('nan'))
        prev_k = prev.get('stochrsi_k', float('nan'))
        prev_d = prev.get('stochrsi_d', float('nan'))
        if not any(pd.isna(v) for v in [k, d, prev_k, prev_d]):
            if prev_k < prev_d and k > d and k < 20:
                score += 1
                signals.append(f"StochRSI %K crossed %D from below 20 — oversold bounce")

        # Camarilla (context only, not primary gate)
        cam_h3 = last.get('cam_h3', float('nan'))
        cam_l3 = last.get('cam_l3', float('nan'))
        cam_h4 = last.get('cam_h4', float('nan'))
        if not pd.isna(cam_h3):
            if cmp > cam_h3:
                score += 1
                signals.append(f"Above Cam H3 ₹{round(cam_h3, 2)} — bullish bias")
            elif not pd.isna(cam_l3) and cmp < cam_l3:
                score -= 1
                signals.append(f"Below Cam L3 ₹{round(cam_l3, 2)} — bearish zone")

        rsi_val = last.get('rsi', float('nan'))
        if not pd.isna(rsi_val):
            if rsi_val > rsi_threshold:
                score += 1
                signals.append(f"RSI momentum bullish ({round(rsi_val, 1)} > {rsi_threshold})")
            elif rsi_val < 40:
                score -= 1
                signals.append(f"RSI weak ({round(rsi_val, 1)})")

        if prev['close'] > 0 and last['open'] > prev['close'] * 1.005:
            score += 1
            signals.append("Gap-up open >0.5%")

        if regime == "IDEAL":
            score += 1
            signals.append(f"VIX {india_vix} — Ideal (< 14)")

        # ── SL and Target ──
        atr_val = last.get('atr', float('nan'))
        atr = atr_val if not pd.isna(atr_val) else cmp * 0.01

        sl_cam = cam_l3 if not pd.isna(cam_l3) else cmp - 1.0 * atr
        sl = max(sl_cam, cmp - 1.0 * atr)

        t1_level = cam_h4 if (not pd.isna(cam_h3) and cmp >= cam_h3 and not pd.isna(cam_h4)) else (cam_h3 if not pd.isna(cam_h3) else cmp * 1.003)
        risk = cmp - sl
        if risk <= 0:
            return None

        t2 = cmp + 2.5 * risk
        rr = round((t1_level - cmp) / risk, 2)
        if rr < 2.5:
            t1_level = cmp + 2.5 * risk
            rr = 2.5

        entry_trigger = (
            f"Buy above ORB high ₹{orb['orb_high']}" if orb['orb_breakout'] == "UP" and orb['orb_high']
            else f"Buy on VWAP reclaim above ₹{vwap_val}" if vwap_val
            else f"Buy above ₹{round(cmp, 2)} with 15m candle confirmation"
        )

        fundamentals = self.scanner.get_fundamentals_extended(symbol)

        return {
            "symbol": symbol,
            "strategy_id": "momentum_v3",
            "strategy_family": "momentum",
            "strategy_variant": "ema_volume_breakout",
            "score": score,
            "signals": signals,
            "cmp": round(cmp, 2),
            "entry_trigger": entry_trigger,
            "target_1": round(t1_level, 2),
            "target_2": round(t2, 2),
            "stop_loss": round(sl, 2),
            "risk_reward": rr,
            "atr": round(atr, 2),
            "vwap": vwap_val,
            "vwap_upper": vwap_upper,
            "vwap_lower": vwap_lower,
            "orb_high": orb['orb_high'],
            "orb_low": orb['orb_low'],
            "orb_status": orb['orb_breakout'],
            "supertrend_green": st_green,
            "rsi": round(rsi_val, 1) if not pd.isna(rsi_val) else None,
            "ema9": round(ema9, 2) if not pd.isna(ema9) else None,   # fast EMA (period varies per symbol)
            "ema21": round(ema21, 2) if not pd.isna(ema21) else None,  # slow EMA (period varies per symbol)
            "squareoff": "3:15 PM IST (Intraday)",
            "fundamentals": fundamentals,
            "regime_context": regime_context,
            "learning_metadata": {
                "params": sym_params,
                "window": window,
                "vix": india_vix
            }
        }

    def scan_intraday(self, stocks: list, india_vix: float) -> list:
        """Scan a list of stocks and return top 5 intraday setups. Min score raised to 3."""
        results = []
        for symbol in stocks:
            try:
                result = self.score_intraday(symbol, india_vix)
                if result and result['score'] >= 3:
                    results.append(result)
            except Exception as e:
                logger.warning(f"Intraday scan failed for {symbol}: {e}")
        return sorted(results, key=lambda x: x['score'], reverse=True)[:5]


intraday_analyzer = IntradayAnalyzer()
