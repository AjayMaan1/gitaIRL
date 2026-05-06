"""
Relative Strength Scorer: identifies symbols outperforming their benchmarks.
Combines RS vs Nifty50, sector ETF, and midcap index.
"""
import logging
from typing import Optional, Dict
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


class RelativeStrengthScorer:
    """Scores relative strength and generates leader signals."""

    def __init__(self):
        self.weights = {
            "vs_nifty50": 0.4,
            "vs_sector_etf": 0.4,
            "vs_midcap": 0.2,
        }

    def compute_rs_ratio(
        self,
        symbol_returns: pd.Series,
        benchmark_returns: pd.Series
    ) -> float:
        """
        Compute RS as symbol_performance / benchmark_performance.
        Higher = outperformance.
        """
        if len(symbol_returns) < 10:
            return 1.0

        try:
            symbol_cumret = (1 + symbol_returns).cumprod().iloc[-1]
            bench_cumret = (1 + benchmark_returns).cumprod().iloc[-1]

            if bench_cumret <= 0:
                return 1.0

            return symbol_cumret / bench_cumret
        except Exception as e:
            logger.warning(f"RS ratio calculation failed: {e}")
            return 1.0

    def score(
        self,
        symbol: str,
        price_data: pd.DataFrame,
        nifty50_data: pd.DataFrame,
        sector_etf_data: pd.DataFrame,
        midcap_data: pd.DataFrame
    ) -> float:
        """
        Compute composite RS score: weighted average of 3 RS ratios.
        Returns 0.5–2.0 range (1.0 = index parity, >1.3 = strong leader).
        """
        if (len(price_data) < 10 or len(nifty50_data) < 10 or
            len(sector_etf_data) < 10 or len(midcap_data) < 10):
            return 1.0

        try:
            symbol_ret = price_data["close"].pct_change().dropna()
            nifty_ret = nifty50_data["close"].pct_change().dropna()
            sector_ret = sector_etf_data["close"].pct_change().dropna()
            midcap_ret = midcap_data["close"].pct_change().dropna()

            rs_nifty = self.compute_rs_ratio(symbol_ret, nifty_ret)
            rs_sector = self.compute_rs_ratio(symbol_ret, sector_ret)
            rs_midcap = self.compute_rs_ratio(symbol_ret, midcap_ret)

            score = (
                rs_nifty * self.weights["vs_nifty50"] +
                rs_sector * self.weights["vs_sector_etf"] +
                rs_midcap * self.weights["vs_midcap"]
            )

            return score
        except Exception as e:
            logger.warning(f"RS score calculation failed: {e}")
            return 1.0

    def get_rs_signal(
        self,
        symbol: str,
        price_data: pd.DataFrame,
        nifty50_data: pd.DataFrame,
        sector_etf_data: pd.DataFrame,
        midcap_data: pd.DataFrame
    ) -> Optional[Dict]:
        """
        Generate RS leader signal if score > 1.3 over last 10 days.
        Returns signal dict or None.
        """
        recent_window = price_data.tail(10)
        nifty_window = nifty50_data.tail(10)
        sector_window = sector_etf_data.tail(10)
        midcap_window = midcap_data.tail(10)

        score = self.score(
            symbol,
            recent_window,
            nifty_window,
            sector_window,
            midcap_window
        )

        if score <= 1.3:
            return None

        confidence = min(1.0, 0.5 + (score - 1.3) * 0.3)

        return {
            "symbol": symbol.upper(),
            "title": f"RS Leader: {score:.2f}x indices",
            "details": f"Outperforming Nifty50, sector, and midcap indices",
            "source": "RelativeStrengthScorer",
            "timestamp": pd.Timestamp.now(),
            "confidence": confidence,
            "signal_type": "RS_LEADER",
            "rs_score": score
        }
