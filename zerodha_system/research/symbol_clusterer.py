"""
Symbol Clusterer: classifies symbols into behavioral archetypes.
Runs monthly to identify which strategy templates best fit each symbol.
Archetypes: trending, mean_reverting, event_driven, defensive
"""
import logging
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans

logger = logging.getLogger(__name__)


class SymbolClusterer:
    """Identifies symbol archetypes for targeted strategy application."""

    ARCHETYPES = ["trending", "mean_reverting", "event_driven", "defensive"]

    # Thresholds for archetype classification
    BETA_HIGH = 1.3
    ADX_TREND = 25
    ADX_RANGE = 20
    EARNINGS_VOL_THRESHOLD = 0.05  # 5% expected move

    def __init__(self):
        self.last_cluster_date = None
        self.symbol_archetypes = {}

    def classify(
        self,
        symbol: str,
        price_data: pd.DataFrame,
        earnings_vol: Optional[float] = None
    ) -> str:
        """
        Classify a single symbol into one of 4 archetypes.
        Uses beta (vs Nifty50), ADX (trend strength), earnings vol.
        """
        beta = self._compute_beta(price_data)
        adx = self._compute_adx(price_data)

        if beta > self.BETA_HIGH and adx > self.ADX_TREND:
            return "trending"
        elif adx < self.ADX_RANGE:
            return "mean_reverting"
        elif earnings_vol and earnings_vol > self.EARNINGS_VOL_THRESHOLD:
            return "event_driven"
        else:
            return "defensive"

    def _compute_beta(self, price_data: pd.DataFrame) -> float:
        """Compute beta vs Nifty50 (simplified: use stock vol / market vol ratio)."""
        if "close" not in price_data.columns or len(price_data) < 20:
            return 1.0

        try:
            returns = price_data["close"].pct_change().dropna()
            vol = returns.std()
            market_vol = 0.015  # typical market daily vol ~1.5%

            if market_vol <= 0:
                return 1.0

            return vol / market_vol
        except Exception as e:
            logger.warning(f"Beta calculation failed: {e}")
            return 1.0

    def _compute_adx(self, price_data: pd.DataFrame, period: int = 14) -> float:
        """Compute Average Directional Index (simplified version)."""
        if len(price_data) < period * 2:
            return 20.0

        try:
            high = price_data.get("high", price_data.get("close"))
            low = price_data.get("low", price_data.get("close"))

            up_moves = high.diff()
            down_moves = -low.diff()

            up_moves[up_moves < 0] = 0
            down_moves[down_moves < 0] = 0

            up_avg = up_moves.rolling(period).mean()
            down_avg = down_moves.rolling(period).mean()

            di_plus = 100 * (up_avg / (up_avg + down_avg))
            di_minus = 100 * (down_avg / (up_avg + down_avg))

            adx = abs(di_plus - di_minus).rolling(period).mean()
            return adx.iloc[-1] if len(adx) > 0 else 20.0
        except Exception as e:
            logger.warning(f"ADX calculation failed: {e}")
            return 20.0

    def _compute_earnings_vol(self, symbol: str) -> float:
        """Get expected earnings vol from event calendar (mock: return 0)."""
        return 0.0

    def cluster_universe(
        self,
        symbols: List[str],
        symbol_data: Dict[str, pd.DataFrame],
        force_recluster: bool = False
    ) -> Dict[str, str]:
        """
        Cluster all symbols. Re-run only monthly unless forced.
        Returns {symbol: archetype}
        """
        now = datetime.utcnow()

        if (self.last_cluster_date and not force_recluster and
            (now - self.last_cluster_date).days < 30):
            logger.debug("Using cached archetype assignments (re-cluster in <30d)")
            return self.symbol_archetypes

        logger.info(f"Re-clustering {len(symbols)} symbols...")

        archetypes = {}
        for symbol in symbols:
            if symbol not in symbol_data:
                archetypes[symbol] = "defensive"
                continue

            data = symbol_data[symbol]
            earnings_vol = self._compute_earnings_vol(symbol)
            archetype = self.classify(symbol, data, earnings_vol)
            archetypes[symbol] = archetype

        self.symbol_archetypes = archetypes
        self.last_cluster_date = now

        histogram = {}
        for arch in self.ARCHETYPES:
            count = sum(1 for a in archetypes.values() if a == arch)
            histogram[arch] = count

        logger.info(f"Clustering complete. Distribution: {histogram}")
        return archetypes

    def get_archetype(self, symbol: str) -> str:
        """Get cached archetype for a symbol."""
        return self.symbol_archetypes.get(symbol, "defensive")
