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

    def _process_deal(self, entry: dict, deal_type: str) -> Dict:
        try:
            symbol = entry.get("symbol")
            client = entry.get("clientName", "Unknown Client")
            buy_sell = entry.get("type", "").upper()
            qty = entry.get("quantity", 0)
            price = entry.get("avgPrice", 0)
            
            title = f"{deal_type} {buy_sell}: {client}"
            details = f"{qty} shares @ ₹{price}"
            
            # Conviction signal: Large buys by institutional names
            confidence = 0.7 if buy_sell == "BUY" else 0.4
            
            return self._create_signal(
                symbol=symbol,
                title=title,
                details=details,
                signal_type="SMART_MONEY",
                confidence=confidence
            )
        except Exception as e:
            logger.error(f"Error parsing deal entry: {e}")
            return None
