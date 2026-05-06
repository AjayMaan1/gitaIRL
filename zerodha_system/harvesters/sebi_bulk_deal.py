import logging
from typing import List, Dict
from .base_harvester import BaseHarvester
from data.nse_utils import fetch_nse_json

logger = logging.getLogger(__name__)

class NSEBulkDealHarvester(BaseHarvester):
    """
    Harvester for NSE Bulk and Block Deals.
    Source: https://www.nseindia.com/api/bulk-deals
    """
    
    BULK_URL = "https://www.nseindia.com/api/bulk-deals"
    BLOCK_URL = "https://www.nseindia.com/api/block-deals"

    def __init__(self):
        super().__init__("NSE_DEALS")

    def harvest(self) -> List[Dict]:
        logger.info("Harvesting NSE Bulk/Block Deals...")
        signals = []
        
        # 1. Bulk Deals
        bulk_data = fetch_nse_json(self.BULK_URL)
        if bulk_data and isinstance(bulk_data.get('data'), list):
            for entry in bulk_data['data']:
                signals.append(self._process_deal(entry, "BULK"))

        # 2. Block Deals
        block_data = fetch_nse_json(self.BLOCK_URL)
        if block_data and isinstance(block_data.get('data'), list):
            for entry in block_data['data']:
                signals.append(self._process_deal(entry, "BLOCK"))
                
        return [s for s in signals if s]

    def _compute_deal_confidence(
        self,
        deal: dict,
        symbol_avg_turnover: float = 1000000.0
    ) -> tuple:
        """
        Compute directional confidence scores: long_confidence and short_confidence
        Separation allows strategies to trade long/short independently.
        Returns: (long_confidence, short_confidence)
        """
        num_deals_5d = deal.get("num_deals_5d", 1)
        avg_deals_30d = deal.get("avg_deals_30d", 1)
        buy_value = deal.get("buy_value", 0)
        sell_value = deal.get("sell_value", 0)
        total_value = buy_value + sell_value

        deal_velocity = num_deals_5d / max(avg_deals_30d, 1)
        deal_direction = (buy_value - sell_value) / max(total_value, 1)
        deal_size_score = total_value / max(symbol_avg_turnover, 1)

        base_score = deal_velocity * deal_size_score

        long_confidence = max(0.0, deal_direction) * base_score
        short_confidence = max(0.0, -deal_direction) * base_score

        long_confidence = min(1.0, max(0.0, long_confidence))
        short_confidence = min(1.0, max(0.0, short_confidence))

        return long_confidence, short_confidence

    def _process_deal(self, entry: dict, deal_type: str) -> Dict:
        try:
            symbol = entry.get("symbol")
            client = entry.get("clientName", "Unknown Client")
            buy_sell = entry.get("type", "").upper()
            qty = entry.get("quantity", 0)
            price = entry.get("avgPrice", 0)

            deal_dict = {
                "num_deals_5d": entry.get("num_deals_5d", 1),
                "avg_deals_30d": entry.get("avg_deals_30d", 1),
                "buy_value": entry.get("buy_value", 0) if buy_sell == "BUY" else 0,
                "sell_value": entry.get("sell_value", 0) if buy_sell == "SELL" else 0,
            }
            avg_turnover = entry.get("avg_daily_turnover", 1000000.0)

            long_conf, short_conf = self._compute_deal_confidence(deal_dict, avg_turnover)

            signals = []
            if long_conf > 0.2:
                title = f"{deal_type} Long: {client}"
                details = f"{qty} shares @ ₹{price} (buy pressure)"
                signals.append(self._create_signal(
                    symbol=symbol,
                    title=title,
                    details=details,
                    signal_type="SMART_MONEY_LONG",
                    confidence=long_conf
                ))

            if short_conf > 0.2:
                title = f"{deal_type} Short: {client}"
                details = f"{qty} shares @ ₹{price} (sell pressure)"
                signals.append(self._create_signal(
                    symbol=symbol,
                    title=title,
                    details=details,
                    signal_type="SMART_MONEY_SHORT",
                    confidence=short_conf
                ))

            return signals[0] if signals else None
        except Exception as e:
            logger.error(f"Error parsing deal entry: {e}")
            return None
