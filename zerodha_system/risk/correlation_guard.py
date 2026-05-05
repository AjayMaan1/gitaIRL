import logging
import pandas as pd
import numpy as np
import yfinance as yf
from typing import List, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class CorrelationGuard:
    """
    Layer 4.1: Correlation-based entry blocker.
    Replaces simple sector counting with rolling 20-day return correlation checks.
    Threshold: 0.65 (Expert Review).
    """

    CORRELATION_THRESHOLD = 0.65
    LOOKBACK_DAYS = 30 # Fetch enough for 20-day returns

    def is_highly_correlated(self, symbol: str, active_trades: List) -> tuple[bool, float]:
        """
        Checks if the new symbol has a high return correlation with the current portfolio.
        Returns (is_blocked, max_correlation).
        """
        if not active_trades:
            return False, 0.0

        active_symbols = [t.symbol for t in active_trades if t.is_active]
        all_syms = active_symbols + [symbol]
        
        try:
            # 1. Fetch historical data for correlation matrix
            # Note: In a production system, this would be pre-calculated or cached.
            data = {}
            for s in all_syms:
                yf_sym = f"{s}.NS" if not s.endswith(".NS") else s
                df = yf.download(yf_sym, period="1mo", interval="1d", progress=False)
                if not df.empty:
                    data[s] = df['Close'].pct_change()
            
            if len(data) < 2:
                return False, 0.0
                
            returns_df = pd.DataFrame(data).dropna().tail(20)
            if returns_df.empty:
                return False, 0.0

            # 2. Compute correlation matrix
            corr_matrix = returns_df.corr()
            
            # 3. Check correlation of new symbol vs existing ones
            symbol_corrs = corr_matrix[symbol].drop(symbol)
            max_corr = symbol_corrs.max()
            
            if max_corr > self.CORRELATION_THRESHOLD:
                logger.warning(f"Correlation Guard: {symbol} blocked. Max correlation {max_corr:.2f} > {self.CORRELATION_THRESHOLD}")
                return True, max_corr
            
            return False, max_corr

        except Exception as e:
            logger.error(f"Correlation Guard failed: {e}")
            # Fail safe: allow trade if math fails, but log error
            return False, 0.0

correlation_guard = CorrelationGuard()
