"""
Regime Classifier: explicit rule-based market regime detection with hysteresis.
Regimes: RISK_ON, NEUTRAL, RISK_OFF, DANGER
Hysteresis prevents whipsaw by requiring 2-4 consecutive readings for downgrades.
"""
import logging
from typing import Dict, List
from collections import deque
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class MacroData:
    """Market regime input data."""
    nifty50_above_50dma: bool
    nifty50_above_200dma: bool
    india_vix_level: float
    india_vix_5d_trend: float
    advance_decline_ratio: float
    fii_net_5d: float
    global_circuit_breaker: bool


class RegimeClassifier:
    """
    Explicit rule-based regime classification with hysteresis.
    - RISK_ON: Growth mode, risk appetite on
    - NEUTRAL: Choppy, no clear direction
    - RISK_OFF: Caution, protective positioning
    - DANGER: Emergency, circuit breakers active
    """

    HYSTERESIS = {
        ("RISK_ON", "NEUTRAL"): 2,      # 2 consecutive downgrade signals
        ("NEUTRAL", "RISK_OFF"): 2,
        ("RISK_OFF", "NEUTRAL"): 4,    # 4 consecutive upgrade signals (sticky)
        ("RISK_OFF", "DANGER"): 1,     # immediate drop
    }

    VIX_THRESHOLD_RISK_OFF = 20.0
    VIX_MULTIPLIER = 1.5  # rise of 1.5x 20-day avg

    def __init__(self, history_length: int = 5):
        self.current_regime = "NEUTRAL"
        self.reading_history = deque(maxlen=history_length)

    def classify(self, data: MacroData) -> str:
        """
        Single reading regime classification (no hysteresis).
        Returns one of: RISK_ON, NEUTRAL, RISK_OFF, DANGER
        """
        if data.global_circuit_breaker:
            return "DANGER"

        risk_off_conditions = (
            (not data.nifty50_above_50dma) or
            (data.india_vix_level > self.VIX_THRESHOLD_RISK_OFF) or
            (data.advance_decline_ratio < 0.7) or
            (data.fii_net_5d < 0)
        )

        risk_on_conditions = (
            data.nifty50_above_50dma and
            data.india_vix_5d_trend < 0 and
            data.advance_decline_ratio > 1.2 and
            data.fii_net_5d > 0
        )

        danger_conditions = (
            data.india_vix_level > 28 or
            (not data.nifty50_above_200dma and data.advance_decline_ratio < 0.5) or
            data.global_circuit_breaker
        )

        if danger_conditions:
            return "DANGER"
        if risk_off_conditions:
            return "RISK_OFF"
        if risk_on_conditions:
            return "RISK_ON"
        return "NEUTRAL"

    def classify_with_hysteresis(self, data: MacroData) -> str:
        """
        Regime classification with hysteresis to prevent whipsaw.
        Requires consecutive readings for regime transitions.
        """
        raw_reading = self.classify(data)
        self.reading_history.append(raw_reading)

        if len(self.reading_history) == 0:
            self.current_regime = raw_reading
            return self.current_regime

        if raw_reading == self.current_regime:
            return self.current_regime

        hysteresis_requirement = self.HYSTERESIS.get(
            (self.current_regime, raw_reading), 1
        )

        recent_readings = list(self.reading_history)
        recent_same_as_reading = sum(1 for r in recent_readings if r == raw_reading)

        if recent_same_as_reading >= hysteresis_requirement:
            self.current_regime = raw_reading
            logger.info(
                f"Regime transition: {list(self.reading_history)[-hysteresis_requirement:]} "
                f"→ {raw_reading}"
            )

        return self.current_regime

    def get_current_regime(self) -> str:
        """Return current regime."""
        return self.current_regime

    def reset(self):
        """Reset classifier state."""
        self.current_regime = "NEUTRAL"
        self.reading_history.clear()
