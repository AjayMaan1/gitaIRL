import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)

class LiquidityManager:
    """
    Manages symbol-specific liquidity priors using NSE-style Impact Cost categories.
    Used to refine slippage estimates and filter for trade size eligibility.
    """

    # Estimated Impact Cost (bps) for a ₹10 Lakhs trade
    # Based on NSE rolling liquidity categorization
    LIQUIDITY_MAP = {
        "RELIANCE": 3.0,
        "HDFCBANK": 3.0,
        "ICICIBANK": 3.5,
        "INFY": 3.5,
        "TCS": 4.0,
        "SBIN": 4.0,
        "BHARTIARTL": 4.5,
        "ITC": 4.5,
        "LT": 5.0,
        "AXISBANK": 5.0,
    }

    DEFAULT_IMPACT_COST = 8.0 # 8 bps for non-indexed/mid-caps

    def get_impact_cost_bps(self, symbol: str) -> float:
        """Returns the estimated impact cost in basis points (bps)."""
        clean_sym = symbol.replace(".NS", "").upper()
        return self.LIQUIDITY_MAP.get(clean_sym, self.DEFAULT_IMPACT_COST)

    def get_slippage_prior(self, symbol: str) -> float:
        """Returns impact cost as a decimal (e.g., 5 bps -> 0.0005)."""
        return self.get_impact_cost_bps(symbol) / 10000

liquidity_manager = LiquidityManager()
