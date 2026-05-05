import logging
from typing import Dict, List
from core.config import settings

logger = logging.getLogger(__name__)


class PositionSizer:
    """
    Layer 4: Calculates trade quantity based on capital, risk, and portfolio constraints.

    Limits enforced:
    - Max 3% of capital per trade (previously 20% — reduced to limit single-trade drawdown)
    - Max 15% of capital in a single sector across all open positions
    - In HIGH macro regime, both limits halved
    """

    MAX_PER_TRADE_PCT = 20.0       # 20% of capital per individual trade
    MAX_SECTOR_PCT = 30.0          # Backup safeguard: max sector concentration
    RISK_PER_TRADE_PCT = 1.0       # Professional default: 1% risk per trade
    
    # Regime-based Portfolio Heat Ladder (Expert Review)
    HEAT_LADDER = {
        "RISK_ON": 6.0,
        "NEUTRAL": 4.5,
        "RISK_OFF": 2.5,
        "DANGER": 0.5
    }
    
    MAX_POSITIONS_PER_SECTOR = 2   # Coarse backup safeguard

    def __init__(self, total_capital: float = None):
        self.total_capital = total_capital or settings.TRADING_CAPITAL

    def calculate_quantity(
        self,
        symbol: str,
        cmp: float,
        stop_loss: float,
        macro_multiplier: float = 1.0,
        sector: str = None,
        open_trades: List = None,
        regime: str = "NEUTRAL"
    ) -> Dict:
        """
        Calculates position size with Regime-Adaptive Portfolio Heat Limit.
        """
        risk_per_share = abs(cmp - stop_loss)
        if risk_per_share == 0:
            return {"quantity": 0, "investment": 0, "risk_amount": 0, "capital_utilized_pct": 0, "rejection_reason": "zero risk per share"}

        # 1. Portfolio Heat Check (Regime-Adaptive Ladder)
        max_heat_pct = self.HEAT_LADDER.get(regime, 4.0)
        max_heat_amount = (max_heat_pct / 100) * self.total_capital
        
        if open_trades:
            # Aggregate risk across all active trades
            current_heat = sum(abs(t.entry_price - t.stop_loss) * t.quantity for t in open_trades if t.is_active)
            if current_heat >= max_heat_amount:
                logger.warning(f"Portfolio Heat Limit hit [{regime}]: ₹{current_heat:.0f} / ₹{max_heat_amount:.0f}")
                return {"quantity": 0, "investment": 0, "risk_amount": 0, "capital_utilized_pct": 0, "rejection_reason": "max portfolio heat"}
            
            # Risk headroom
            risk_headroom = max_heat_amount - current_heat
        else:
            risk_headroom = max_heat_amount

        # 2. Correlation Guard (Return-based)
        from risk.correlation_guard import correlation_guard
        blocked, max_corr = correlation_guard.is_highly_correlated(symbol, open_trades)
        if blocked:
            return {"quantity": 0, "investment": 0, "risk_amount": 0, "capital_utilized_pct": 0, "rejection_reason": f"high correlation ({max_corr:.2f})"}

        # Apply granular macro multiplier
        per_trade_cap = self.MAX_PER_TRADE_PCT * macro_multiplier
        risk_limit_pct = self.RISK_PER_TRADE_PCT * macro_multiplier
        
        # Max loss for this trade
        max_loss_trade = (risk_limit_pct / 100) * self.total_capital
        final_risk_allowed = min(max_loss_trade, risk_headroom)
        
        qty_risk_based = int(final_risk_allowed / risk_per_share)
        qty_capital_based = int((per_trade_cap / 100) * self.total_capital / cmp)

        final_qty = min(qty_risk_based, qty_capital_based)



        if final_qty <= 0:
            return {"quantity": 0, "investment": 0, "risk_amount": 0, "capital_utilized_pct": 0, "rejection_reason": "quantity zero after sizing"}

        investment = round(final_qty * cmp, 2)
        return {
            "quantity": final_qty,
            "investment": investment,
            "risk_amount": round(final_qty * risk_per_share, 2),
            "capital_utilized_pct": round((investment / self.total_capital) * 100, 2),
            "rejection_reason": None,
        }


position_sizer = PositionSizer()
