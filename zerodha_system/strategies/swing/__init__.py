import logging
from datetime import date, datetime
import pandas as pd
import yfinance as yf
from analysis.technical import TechnicalIndicators
from analysis.stock_scanner import StockScanner

logger = logging.getLogger(__name__)


class SwingAnalyzer:
    """
    Expert swing trade recommendation engine.
    Multi-timeframe: weekly trend + daily entry signals.
    Hold period: 3-10 trading days.
    """

    def __init__(self):
        self.ti = TechnicalIndicators()
        self.scanner = StockScanner()
        self._nifty_daily = None

    def _get_nifty_daily(self) -> pd.DataFrame:
        if self._nifty_daily is None:
            df = yf.Ticker("^NSEI").history(period="1y", interval="1d")
            df.columns = [c.lower() for c in df.columns]
            self._nifty_daily = df
        return self._nifty_daily

    def _days_to_earnings(self, next_earnings_date: str) -> int:
        """Return number of calendar days until next earnings, or 999 if unknown."""
        if not next_earnings_date:
            return 999
        try:
            ed = datetime.strptime(str(next_earnings_date)[:10], "%Y-%m-%d").date()
            delta = (ed - date.today()).days
            return max(delta, 0)
        except Exception:
            return 999

    def score_swing(self, symbol: str) -> dict:
        """Score a stock for swing trade. Returns None if data insufficient."""
        df_daily = self.scanner.fetch_data_yf(symbol, period="1y", interval="1d")
        if df_daily.empty or len(df_daily) < 30:
            return None

        df_weekly = self.scanner.fetch_data_yf(symbol, period="2y", interval="1wk")
        df_weekly = df_weekly[df_weekly['close'].notna()]  # drop current incomplete week
        if df_weekly.empty or len(df_weekly) < 10:
            return None

        nifty_daily = self._get_nifty_daily()

        # ── Indicators on daily ──
        df_daily = self.ti.add_emas(df_daily, [9, 21, 50])
        df_daily = self.ti.add_rsi(df_daily)
        df_daily = self.ti.add_atr(df_daily)
        df_daily = self.ti.add_macd_extended(df_daily)
        df_daily = self.ti.add_dma(df_daily, [20, 50, 200])
        df_daily = self.ti.add_supertrend(df_daily)
        df_daily = self.ti.add_obv(df_daily)
        df_daily = self.ti.add_stochastic_rsi(df_daily)
        if len(nifty_daily) >= 20:
            df_daily = self.ti.add_relative_strength(df_daily, nifty_daily, period=20)

        # ── Indicators on weekly ──
        df_weekly = self.ti.add_rsi(df_weekly)

        last = df_daily.iloc[-1]
        cmp = last['close']

        signals = []
        score = 0

        # ── Trend signals (daily) ──
        sma_200 = last.get('sma_200', float('nan'))
        sma_50 = last.get('sma_50', float('nan'))
        sma_20 = last.get('sma_20', float('nan'))

        if not pd.isna(sma_200):
            if cmp > sma_200:
                score += 2
                signals.append(f"Above 200-DMA ₹{round(sma_200, 2)} — long-term uptrend")
            else:
                score -= 2
                signals.append(f"Below 200-DMA ₹{round(sma_200, 2)} — avoid swing long")

        if not pd.isna(sma_50):
            if cmp > sma_50:
                score += 1
                signals.append(f"Above 50-DMA ₹{round(sma_50, 2)} — medium-term trend intact")

        if not pd.isna(sma_20):
            if cmp > sma_20:
                score += 1
                signals.append(f"Above 20-DMA ₹{round(sma_20, 2)} — short-term bullish")

        ema_9 = last.get('ema_9', float('nan'))
        ema_21 = last.get('ema_21', float('nan'))
        if not pd.isna(ema_9) and not pd.isna(ema_21):
            if ema_9 > ema_21:
                score += 1
                signals.append("Daily EMA 9/21 bullish alignment")

        # ── Weekly RSI (sweet zone) ──
        weekly_rsi = None
        if 'rsi' in df_weekly.columns and len(df_weekly) > 0:
            w_rsi = df_weekly['rsi'].iloc[-1]
            if not pd.isna(w_rsi):
                weekly_rsi = round(w_rsi, 2)
                if 45 < w_rsi < 65:
                    score += 2
                    signals.append(f"Weekly RSI {weekly_rsi} in sweet zone — room to run")
                elif w_rsi > 70:
                    score -= 1
                    signals.append(f"Weekly RSI overbought ({weekly_rsi})")
                elif w_rsi < 35:
                    score -= 1
                    signals.append(f"Weekly RSI oversold ({weekly_rsi})")

        # ── MACD momentum shift ──
        macd_flag = last.get('macd_hist_positive', False)
        if macd_flag:
            score += 2
            signals.append("MACD histogram turning positive — momentum shift")

        # ── Volume breakout ──
        avg_vol_20 = df_daily['volume'].tail(20).mean()
        if last['volume'] > avg_vol_20 * 1.5:
            score += 2
            signals.append("Volume breakout 1.5x avg — institutional interest")

        # ── Relative strength vs Nifty ──
        rel_strength = None
        if 'rel_strength' in df_daily.columns:
            rs = last.get('rel_strength', float('nan'))
            if not pd.isna(rs):
                rel_strength = round(rs, 4)
                if rs > 0:
                    score += 1
                    signals.append(f"Outperforming Nifty50 by {round(rs * 100, 2)}%")
                elif rs < -0.05:
                    score -= 1
                    signals.append(f"Underperforming Nifty50 ({round(rs * 100, 2)}%)")

        # ── Consolidation breakout candidate ──
        high_20d = df_daily['high'].tail(20).max()
        if not pd.isna(high_20d) and high_20d > 0 and abs(cmp - high_20d) / high_20d < 0.02:
            score += 1
            signals.append(f"Near 20-day high ₹{round(high_20d, 2)} — breakout candidate")

        # ── Fundamentals (economist layer) ──
        fundamentals = self.scanner.get_fundamentals_extended(symbol)
        roe = fundamentals.get('roe', 0) or 0
        de = fundamentals.get('debt_to_equity', 0) or 0
        eg = fundamentals.get('earnings_growth')
        rg = fundamentals.get('revenue_growth')
        next_earnings = fundamentals.get('next_earnings_date')

        if roe > 15:
            score += 1
            signals.append(f"ROE {round(roe, 1)}% — quality earnings")
        elif roe < 10:
            score -= 1
            signals.append(f"Low ROE {round(roe, 1)}% — capital inefficient")

        if de > 2.0:
            score -= 1
            signals.append(f"High leverage risk (D/E {round(de, 2)})")
        elif de > 0 and de < 1.0:
            signals.append(f"Clean balance sheet (D/E {round(de, 2)})")

        if eg and eg > 0.1:
            score += 1
            signals.append(f"Earnings growing {round(eg * 100, 1)}%")

        if rg and rg > 0.08:
            score += 1
            signals.append(f"Revenue growing {round(rg * 100, 1)}%")

        earnings_flag = None
        days_to_e = self._days_to_earnings(next_earnings)
        if days_to_e < 10:
            earnings_flag = f"EARNINGS EVENT in {days_to_e} days — reduce position size"

        # ── Supertrend (daily) ──
        st_green = last.get('supertrend_green', None)
        if st_green is True:
            score += 2
            signals.append("Supertrend green — daily trend confirmed long")
        elif st_green is False:
            score -= 2
            signals.append("Supertrend red — avoid swing long")

        # ── OBV trend (20-period slope) ──
        obv_slope_20 = None
        if 'obv' in df_daily.columns and len(df_daily) >= 20:
            obv_series = df_daily['obv'].dropna()
            if len(obv_series) >= 20:
                obv_slope_20 = obv_series.iloc[-1] - obv_series.iloc[-20]
        if obv_slope_20 is not None and obv_slope_20 > 0:
            score += 1
            signals.append("OBV rising (20-period) — smart money accumulating")

        # ── Setup B: breakout-with-retest ──
        # Price tested resistance 2+ times, broke above, and is now retesting from above.
        high_20d = df_daily['high'].tail(20)
        resistance_touches = (high_20d > high_20d.max() * 0.995).sum()
        if resistance_touches >= 2 and cmp > high_20d.max() * 0.998:
            score += 2
            signals.append(f"Breakout-retest setup: resistance ₹{round(high_20d.max(), 2)} tested {resistance_touches}x — holding above")

        # ── StochRSI: not overbought = room to run ──
        stoch_k = last.get('stochrsi_k', float('nan'))
        if not pd.isna(stoch_k) and stoch_k < 80:
            score += 1
            signals.append(f"StochRSI %K {round(stoch_k, 1)} < 80 — not overbought, room to extend")

        # ── SL and Target (ATR-based) ──
        atr_val = last.get('atr', float('nan'))
        atr = atr_val if not pd.isna(atr_val) else cmp * 0.015

        sl = cmp - 1.5 * atr
        t1 = cmp + 1.5 * atr
        t2 = cmp + 2.5 * atr

        risk = cmp - sl
        if risk <= 0:
            return None

        entry_zone = f"₹{round(cmp * 0.99, 2)} – ₹{round(cmp * 1.005, 2)}"

        rsi_val = last.get('rsi', float('nan'))
        return {
            "symbol": symbol,
            "score": score,
            "signals": signals,
            "cmp": round(cmp, 2),
            "entry_zone": entry_zone,
            "target_1": round(t1, 2),
            "target_2": round(t2, 2),
            "stop_loss": round(sl, 2),
            "atr": round(atr, 2),
            "risk_reward_t1": round((t1 - cmp) / risk, 2),
            "risk_reward_t2": round((t2 - cmp) / risk, 2),
            "hold_period": "3-10 trading days",
            "weekly_rsi": weekly_rsi,
            "rel_strength_pct": round(rel_strength * 100, 2) if rel_strength is not None else None,
            "supertrend_green": st_green,
            "stochrsi_k": round(stoch_k, 1) if not pd.isna(stoch_k) else None,
            "rsi": round(rsi_val, 1) if not pd.isna(rsi_val) else None,
            "ema9": round(last.get('ema_9', float('nan')), 2) if not pd.isna(last.get('ema_9', float('nan'))) else None,
            "ema21": round(last.get('ema_21', float('nan')), 2) if not pd.isna(last.get('ema_21', float('nan'))) else None,
            "fundamentals": fundamentals,
            "earnings_flag": earnings_flag,
        }

    def scan_swing(self, stocks: list) -> list:
        """Scan a list of stocks and return top 5 swing setups. Min score raised to 4."""
        results = []
        for symbol in stocks:
            try:
                result = self.score_swing(symbol)
                if result and result['score'] >= 4:
                    results.append(result)
            except Exception as e:
                logger.warning(f"Swing scan failed for {symbol}: {e}")
        return sorted(results, key=lambda x: x['score'], reverse=True)[:5]


swing_analyzer = SwingAnalyzer()
