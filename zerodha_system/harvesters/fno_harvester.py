"""
F&O Harvester: detects options flow catalysts (PCR trends, OI buildup, IV skew).
Source: NSE F&O data.
Signal TTL: 4 hours (expires when options session ends)
"""
import logging
from typing import List, Dict
from .base_harvester import BaseHarvester
from data.nse_utils import fetch_nse_json

logger = logging.getLogger(__name__)


class FnOHarvester(BaseHarvester):
    """
    Monitors F&O market microstructure for leading indicators.
    Signals:
    - PCR trending up (put-call ratio rising) = bearish hedge demand
    - Unusual OI buildup in ATM strikes = catalyst priced in
    - IV skew: OTM puts >> OTM calls = fear/hedging
    """

    def __init__(self):
        super().__init__("NSE_FNO")

    def harvest(self) -> List[Dict]:
        """Fetch NSE F&O data and identify option flow signals."""
        logger.info("Harvesting F&O option flow data...")
        signals = []

        try:
            fno_data = fetch_nse_json("https://www.nseindia.com/api/option-chain-data")

            if not fno_data or not fno_data.get('data'):
                logger.warning("No F&O data available")
                return signals

            for symbol_data in fno_data.get('data', []):
                symbol = symbol_data.get("symbol")
                if not symbol:
                    continue

                pcr_signal = self._check_pcr_trend(symbol, symbol_data)
                if pcr_signal:
                    signals.append(pcr_signal)

                oi_signal = self._check_unusual_oi(symbol, symbol_data)
                if oi_signal:
                    signals.append(oi_signal)

                iv_signal = self._check_iv_skew(symbol, symbol_data)
                if iv_signal:
                    signals.append(iv_signal)

        except Exception as e:
            logger.error(f"F&O harvester error: {e}")

        return signals

    def _check_pcr_trend(self, symbol: str, symbol_data: dict) -> Dict:
        """
        PCR 5-day trend: if rising, hedging demand up = bearish sentiment = AVOID NEW LONGS.
        Returns bearish avoid filter, not bullish signal.
        """
        pcr_current = symbol_data.get("pcr_current", 0)
        pcr_5d_avg = symbol_data.get("pcr_5d_avg", 0)

        if pcr_current <= 0 or pcr_5d_avg <= 0:
            return None

        if pcr_current > pcr_5d_avg * 1.2:
            confidence = min(1.0, 0.5 + (pcr_current / pcr_5d_avg - 1.0) * 0.3)

            title = f"PCR Rising: {pcr_current:.2f} (vs {pcr_5d_avg:.2f} 5d avg)"
            details = "Hedging demand elevated. Avoid new longs. Institutional hedging active."

            return self._create_signal(
                symbol=symbol,
                title=title,
                details=details,
                signal_type="PCR_BEARISH_FILTER",
                confidence=confidence
            )

        return None

    def _check_unusual_oi(self, symbol: str, symbol_data: dict) -> Dict:
        """
        Unusual OI: ATM strike OI > 2x 10-day avg = catalyst may be priced in.
        Avoid filter (avoid trading into concentrated OI).
        """
        atm_oi = symbol_data.get("atm_strike_oi", 0)
        atm_oi_10d_avg = symbol_data.get("atm_oi_10d_avg", 1)

        if atm_oi <= atm_oi_10d_avg * 2:
            return None

        oi_multiplier = atm_oi / atm_oi_10d_avg
        confidence = min(1.0, 0.4 + (oi_multiplier - 2.0) * 0.2)

        title = f"Unusual OI Buildup: {oi_multiplier:.1f}x normal"
        details = "ATM option concentration detected. Avoid trading into event risk."

        return self._create_signal(
            symbol=symbol,
            title=title,
            details=details,
            signal_type="OI_CONCENTRATION_FILTER",
            confidence=confidence
        )

    def _check_iv_skew(self, symbol: str, symbol_data: dict) -> Dict:
        """
        IV Skew: OTM puts significantly higher IV than OTM calls = fear/hedging = avoid new longs.
        """
        otm_put_iv = symbol_data.get("otm_put_iv", 0)
        otm_call_iv = symbol_data.get("otm_call_iv", 0)

        if otm_call_iv <= 0:
            return None

        skew_ratio = otm_put_iv / otm_call_iv

        if skew_ratio > 1.3:
            confidence = min(1.0, 0.5 + (skew_ratio - 1.3) * 0.2)

            title = f"IV Skew High: {skew_ratio:.2f}x (puts >> calls)"
            details = "Hedging demand elevated. Avoid new longs. Downside protection sought."

            return self._create_signal(
                symbol=symbol,
                title=title,
                details=details,
                signal_type="IV_SKEW_BEARISH_FILTER",
                confidence=confidence
            )

        return None
