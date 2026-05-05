import logging
import pandas as pd
import yfinance as yf
from typing import List, Dict, Optional
from analysis.technical import TechnicalIndicators

logger = logging.getLogger(__name__)

class StockScanner:
    """
    Layer 3: Screens stocks within sectors for technical setups.
    Supports Mode-Splitting: Intraday (Technicals/Liquidity) vs Swing (Technicals/Fundamentals).
    """

    def __init__(self):
        self.ti = TechnicalIndicators()

    def fetch_data_yf(self, symbol: str, period="3mo", interval="1d") -> pd.DataFrame:
        """Fetch historical data from Yahoo Finance."""
        try:
            yf_sym = f"{symbol}.NS" if not symbol.endswith(".NS") else symbol
            ticker = yf.Ticker(yf_sym)
            df = ticker.history(period=period, interval=interval)
            if df.empty:
                return pd.DataFrame()
            df.columns = [col.lower() for col in df.columns]
            return df
        except Exception as e:
            logger.error(f"Error fetching data for {symbol}: {e}")
            return pd.DataFrame()

    def get_fundamentals(self, symbol: str) -> Dict:
        """Fetch fundamental data using yfinance."""
        try:
            yf_sym = f"{symbol}.NS" if not symbol.endswith(".NS") else symbol
            ticker = yf.Ticker(yf_sym)
            info = ticker.info
            return {
                "debt_to_equity": (info.get("debtToEquity", 0) or 0) / 100, 
                "roe": (info.get("returnOnEquity", 0) or 0) * 100,
                "profit_margin": (info.get("profitMargins", 0) or 0) * 100,
                "market_cap": info.get("marketCap", 0),
                "pledged_pct": info.get("pledgedPercentage", 0) # Added for governance filter
            }
        except Exception:
            return {}

    def get_fundamentals_extended(self, symbol: str) -> Dict:
        """Fetch extended fundamental data using yfinance."""
        try:
            yf_sym = f"{symbol}.NS" if not symbol.endswith(".NS") else symbol
            ticker = yf.Ticker(yf_sym)
            info = ticker.info
            
            # Extract relevant fields for the swing analyzer
            return {
                "debt_to_equity": (info.get("debtToEquity", 0) or 0) / 100, 
                "roe": (info.get("returnOnEquity", 0) or 0) * 100,
                "profit_margin": (info.get("profitMargins", 0) or 0) * 100,
                "market_cap": info.get("marketCap", 0),
                "pledged_pct": info.get("pledgedPercentage", 0),
                "earnings_growth": info.get("earningsGrowth"),
                "revenue_growth": info.get("revenueGrowth"),
                "next_earnings_date": info.get("nextEarningsDate"),
                "pe_ratio": info.get("trailingPE"),
            }
        except Exception:
            return {}

    def scan_stock(self, symbol: str, mode: str = "INTRADAY") -> Optional[Dict]:
        """
        Analyze a single stock for technical and fundamental signals based on mode.
        """
        # Fetch appropriate timeframe
        period = "5d" if mode == "INTRADAY" else "1y"
        interval = "15m" if mode == "INTRADAY" else "1d"
        
        df = self.fetch_data_yf(symbol, period=period, interval=interval)
        if df.empty or len(df) < 20:
            return None
            
        # Add technical indicators
        df = self.ti.compute_all_primary(df)
        df = self.ti.add_atr(df)
        df = self.ti.add_supertrend(df)
        
        last_row = df.iloc[-1]
        
        # --- 1. Governance & Liquidity Filter ---
        avg_volume = df['volume'].tail(20).mean()
        avg_price = df['close'].tail(20).mean()
        daily_turnover_cr = (avg_volume * avg_price) / 10_000_000
        
        # Minimum liquidity gate (e.g., 50Cr daily turnover for intraday)
        if mode == "INTRADAY" and daily_turnover_cr < 50:
            return None

        # Promoter Pledging Governance Gate (Expert Review)
        # Block if pledged percentage > 20%
        fundamentals = self.get_fundamentals(symbol)
        if fundamentals.get("pledged_pct", 0) > 20:
            # logger.warning(f"Blocking {symbol}: High promoter pledging ({fundamentals['pledged_pct']}%)")
            return None

        signals = []
        technical_score = 0
        
        # --- 2. Technical Layer ---
        # Trend: Price vs EMA 50 (or 200 for Swing)
        trend_ema = 'ema_50' if mode == "INTRADAY" else 'ema_200' # Placeholder: need to add ema_200 in technical.py if used
        if 'ema_50' in last_row: # Using ema_50 as fallback if 200 not computed
            if last_row['close'] > last_row['ema_50']:
                technical_score += 1
                signals.append("Bullish Trend (>EMA 50)")

        # Momentum: RSI
        if last_row['rsi'] >= 60:
            technical_score += 1
            signals.append(f"Bullish RSI ({round(last_row['rsi'], 1)})")
        elif last_row['rsi'] <= 40:
            technical_score -= 1
            signals.append(f"Bearish RSI ({round(last_row['rsi'], 1)})")

        # Supertrend
        if last_row.get('supertrend_green'):
            technical_score += 1
            signals.append("Supertrend Green")

        # --- 3. Mode-Specific Scoring ---
        fundamental_score = 0
        if mode == "SWING":
            fundamentals = self.get_fundamentals(symbol)
            if fundamentals:
                if fundamentals.get("roe", 0) > 15:
                    fundamental_score += 2
                    signals.append(f"High ROE ({round(fundamentals['roe'], 1)}%)")
                if fundamentals.get("debt_to_equity", 99) < 1.0:
                    fundamental_score += 1
                    signals.append("Low Debt")
                if fundamentals.get("profit_margin", 0) > 10:
                    fundamental_score += 1
                    signals.append("Healthy Margins")
        else:
            # Intraday specific: VWAP alignment
            if 'vwap' in last_row and last_row['close'] > last_row['vwap']:
                technical_score += 1
                signals.append("Price > VWAP")

        # --- 4. Target & SL Calculation ---
        cmp = last_row['close']
        atr = last_row['atr']
        
        if mode == "INTRADAY":
            # 1 ATR Target, 0.5 ATR SL for high-prob scalps
            target = cmp + (1.5 * atr)
            stop_loss = cmp - (0.75 * atr)
        else:
            # Swing: 3 ATR Target, 1.5 ATR SL
            target = cmp + (3 * atr)
            stop_loss = cmp - (1.5 * atr)

        # Risk/Reward Calculation
        risk = cmp - stop_loss
        reward = target - cmp
        rr = round(reward / risk, 2) if risk > 0 else 0

        return {
            "symbol": symbol,
            "mode": mode,
            "technical_score": technical_score,
            "fundamental_score": fundamental_score,
            "total_score": technical_score + fundamental_score,
            "signals": signals,
            "cmp": round(cmp, 2),
            "target": round(target, 2),
            "stop_loss": round(stop_loss, 2),
            "risk_reward": rr,
            "atr": round(atr, 2),
            "liquidity_cr": round(daily_turnover_cr, 1),
            "rel_vol_pct": last_row.get('rel_vol_pct', 50.0)
        }

    def scan_list(self, stocks: List[str], mode: str = "INTRADAY") -> List[Dict]:
        """Scans a list of stocks and ranks them by total score."""
        results = []
        for stock in stocks:
            analysis = self.scan_stock(stock, mode=mode)
            if analysis:
                results.append(analysis)
        
        return sorted(results, key=lambda x: x['total_score'], reverse=True)

stock_scanner = StockScanner()
