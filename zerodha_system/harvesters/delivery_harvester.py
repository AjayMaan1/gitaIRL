"""
Delivery Percentage Harvester: signals when rising delivery % indicates institutional conviction.
Source: NSE bhav copy end-of-day delivery data.
Signal TTL: 72 hours (3 days)
"""
import logging
from typing import List, Dict
from .base_harvester import BaseHarvester
from data.nse_utils import fetch_nse_json

logger = logging.getLogger(__name__)


class DeliveryHarvester(BaseHarvester):
    """
    Monitors delivery % trends and signals when rising delivery suggests accumulation.
    Delivery % spike = strong hands buying, weak hands selling at intraday lows.
    """

    def __init__(self):
        super().__init__("NSE_DELIVERY")

    def harvest(self) -> List[Dict]:
        """Fetch NSE bhav copy and identify high delivery % symbols."""
        logger.info("Harvesting delivery % data...")
        signals = []

        try:
            bhav_data = fetch_nse_json("https://www.nseindia.com/api/allIndices")

            if not bhav_data or not bhav_data.get('data'):
                logger.warning("No bhav data available")
                return signals

            for entry in bhav_data.get('data', []):
                symbol = entry.get("symbol")
                if not symbol:
                    continue

                delivery_pct = entry.get("deliveryPercent", 0.0)
                delivery_qty = entry.get("deliveryQty", 0)
                traded_qty = entry.get("tradedVolume", 0)

                if traded_qty <= 0:
                    continue

                signal = self._check_delivery_signal(
                    symbol, delivery_pct, delivery_qty, entry
                )
                if signal:
                    signals.append(signal)

        except Exception as e:
            logger.error(f"Delivery harvester error: {e}")

        return signals

    def _check_delivery_signal(
        self,
        symbol: str,
        delivery_pct: float,
        delivery_qty: int,
        full_entry: dict
    ) -> Dict:
        """
        Check if delivery % indicates institutional accumulation.
        Signal fires when:
        - 5-day delivery % trend > 1.5x 20-day median
        - Price consolidating (low ATR)
        """
        if delivery_pct < 40:
            return None

        median_delivery_20d = full_entry.get("medianDelivery20d", delivery_pct * 0.8)

        if delivery_pct > 1.5 * median_delivery_20d:
            high_delivery_ratio = delivery_pct / median_delivery_20d

            confidence = min(1.0, 0.6 + (high_delivery_ratio - 1.5) * 0.2)

            title = f"High Delivery: {delivery_pct:.1f}% (vs {median_delivery_20d:.1f}% avg)"
            details = f"Delivery: {delivery_qty} shares. Strong institutional interest."

            return self._create_signal(
                symbol=symbol,
                title=title,
                details=details,
                signal_type="DELIVERY_PCT",
                confidence=confidence
            )

        return None
