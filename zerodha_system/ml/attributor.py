import logging
from typing import Dict, Any, List, DefaultDict
import json
from collections import defaultdict

logger = logging.getLogger(__name__)

class Attributor:
    """
    Post-trade attribution engine.
    Assigns quality labels, detects failure reasons, and performs weighted signal attribution.
    """

    def __init__(self):
        self.signal_pnl_log = defaultdict(list)
        self.signal_pnl_attribution = defaultdict(lambda: {"weighted_pnl": 0.0, "count": 0})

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

    def run_counterfactuals(self, trade_data: Dict[str, Any], regime_context: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Simulates alternative scenarios for a closed trade.
        Implements regime-based counterfactuals (no data replay needed).
        """
        import pandas as pd
        from datetime import timedelta

        if not trade_data or trade_data.get('exit_reason') != "STOP_LOSS":
            # No counterfactuals for winning trades or normal exits
            return {}

        regime_context = regime_context or {}
        exit_reason = trade_data.get('exit_reason')
        hold_duration_min = trade_data.get('hold_duration_min', 0)
        entry_price = trade_data.get('entry_price', 0)
        exit_price = trade_data.get('exit_price', 0)
        stop_loss = trade_data.get('stop_loss', 0)
        actual_loss = exit_price - entry_price if entry_price > 0 else 0

        counterfactuals = {}

        # 1. Regime-based: What if we avoided this session?
        session = regime_context.get('session', '')
        if session == "midday_chop":
            counterfactuals['avoided_midday_chop'] = {
                'reason': 'midday_chop is historically loss-prone',
                'would_avoid_trade': True,
                'potential_saving': abs(actual_loss) if actual_loss < 0 else 0
            }

        # 2. Regime-based: What if we avoided high VIX?
        vix_bucket = regime_context.get('vix_bucket', '')
        if vix_bucket in ['high', 'extreme']:
            counterfactuals['avoided_high_vix'] = {
                'reason': f'VIX in {vix_bucket} regime - higher stop hits',
                'would_avoid_trade': True,
                'potential_saving': abs(actual_loss) if actual_loss < 0 else 0
            }

        # 3. Regime-based: Sector stress?
        if regime_context.get('sector_under_stress'):
            counterfactuals['avoided_sector_stress'] = {
                'reason': 'sector under stress - increased volatility',
                'would_avoid_trade': True,
                'potential_saving': abs(actual_loss) if actual_loss < 0 else 0
            }

        # 4. Time-based: Exit after 30 minutes?
        if hold_duration_min > 30:
            # Approximate: if it hit SL after 30 min, it would have also hit in first 30
            # But if it took longer, tighter exit would have helped
            counterfactuals['if_exit_at_30min'] = {
                'reason': 'Time-based exit after 30 minutes holding',
                'likely_outcome': 'partial loss reduction (would hit SL faster with less time)',
                'estimated_reduction': '10-20%'
            }

        # 5. Stop-based: What if SL was tighter?
        if stop_loss > 0 and entry_price > 0:
            risk = entry_price - stop_loss
            tighter_stop = entry_price - (0.5 * risk)  # 0.5R instead of 1.0R
            counterfactuals['if_tighter_stop_0_5r'] = {
                'reason': 'Tighter stop at 0.5R instead of 1.0R',
                'original_sl': round(stop_loss, 2),
                'tighter_sl': round(tighter_stop, 2),
                'outcome': 'Higher probability of getting stopped, but smaller loss',
                'estimated_loss_reduction': '40-50%'
            }

        # 6. Entry timing: Was it a signal failure?
        entry_quality = trade_data.get('entry_quality', 'unknown')
        if entry_quality in ['weak', 'questionable']:
            counterfactuals['if_stronger_entry_confirmation'] = {
                'reason': f'Entry signal was {entry_quality}',
                'would_skip_trade': True,
                'potential_saving': abs(actual_loss) if actual_loss < 0 else 0
            }

        # Add metadata
        if counterfactuals:
            counterfactuals['_metadata'] = {
                'simulated_at': 'regime_based_counterfactuals_v2',
                'actual_loss': round(actual_loss, 2),
                'hold_duration_min': hold_duration_min,
                'session': session,
                'vix_bucket': vix_bucket
            }

        return counterfactuals

    def attribute_trade_signals(self, trade: Any) -> None:
        """
        Weighted signal attribution: distribute trade PnL across all entry signals.
        Not winner-takes-all. Requires 30 prior signals per type before updating weights.
        """
        try:
            entry_signals_json = getattr(trade, 'entry_signals', None) or "{}"
            signals = json.loads(entry_signals_json) if entry_signals_json else []

            if len(signals) < 2:
                return

            pnl = getattr(trade, 'pnl', 0) or 0

            weights = self._compute_signal_weights(signals)

            for signal, weight in zip(signals, weights):
                signal_type = signal.get("signal_type") if isinstance(signal, dict) else str(signal)

                self.signal_pnl_log[signal_type].append(pnl)

                if len(self.signal_pnl_log[signal_type]) >= 30:
                    self.signal_pnl_attribution[signal_type]["weighted_pnl"] += pnl * weight
                    self.signal_pnl_attribution[signal_type]["count"] += 1

                    logger.debug(
                        f"Signal attribution: {signal_type} += {pnl * weight:.2f} "
                        f"(weight={weight:.2f})"
                    )
        except Exception as e:
            logger.warning(f"Signal attribution failed: {e}")

    def _compute_signal_weights(self, signals: List[Any]) -> List[float]:
        """Compute equal weights across all signals (can be enhanced with learned weights)."""
        n = len(signals)
        if n == 0:
            return []
        return [1.0 / n] * n

    def get_signal_expectancy(self, signal_type: str) -> float:
        """
        Get expected value (avg PnL per trade) for a signal type.
        Returns 0 if insufficient data (<30 trades).
        """
        if signal_type not in self.signal_pnl_log:
            return 0.0

        if len(self.signal_pnl_log[signal_type]) < 30:
            return 0.0

        attr = self.signal_pnl_attribution[signal_type]
        count = attr["count"] if attr["count"] > 0 else 1
        return attr["weighted_pnl"] / count


attributor = Attributor()
