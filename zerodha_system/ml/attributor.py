import logging
from typing import Dict, Any, List
import json

logger = logging.getLogger(__name__)

class Attributor:
    """
    Post-trade attribution engine.
    Assigns quality labels and detects failure reasons.
    """

    def classify_trade_quality(self, pnl: float, entry_quality: str = "acceptable") -> str:
        """Categorizes trade outcome vs decision quality."""
        if pnl > 0:
            return "GOOD_TRADE_GOOD_OUTCOME" if entry_quality == "acceptable" else "BAD_TRADE_GOOD_OUTCOME"
        else:
            return "GOOD_TRADE_BAD_OUTCOME" if entry_quality == "acceptable" else "BAD_TRADE_BAD_OUTCOME"

    def detect_failure_reason(self, trade_data: Dict[str, Any], regime_context: Dict[str, Any]) -> str:
        """
        Heuristic to identify why a trade hit stop loss.
        """
        if trade_data.get('exit_reason') != "STOP_LOSS":
            return "NORMAL_EXIT"

        # Check regime-based reasons
        if regime_context.get('session') == "midday_chop":
            return "MIDDAY_CHOP_FAILURE"
        if regime_context.get('vix_bucket') == "extreme":
            return "HIGH_VIX_FAILURE"
        if regime_context.get('sector_under_stress'):
            return "SECTOR_WEAKNESS"

        # Check movement-based reasons (simplified)
        mfe = trade_data.get('mfe', 0)
        risk = trade_data.get('entry_price', 0) - trade_data.get('stop_loss', 0)
        
        if risk > 0 and mfe > 0.8 * risk:
            return "EXIT_TOO_LATE" # Almost reached 1R but reversed
        
        return "ENTRY_SIGNAL_FAILED"

    def run_counterfactuals(self, trade_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulates alternative scenarios for a closed trade.
        """
        # Placeholder for real path analysis
        # In a real system, this would use tick/1m data to re-simulate
        return {
            "if_exit_at_30min": None,
            "if_trailing_stop": None,
            "if_tighter_stop": None,
            "simulated_at": "learning_engine_v1"
        }

attributor = Attributor()
