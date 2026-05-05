import logging
from typing import List, Dict
from .base_harvester import BaseHarvester
from data.nse_utils import fetch_nse_json

logger = logging.getLogger(__name__)

class NSEAnnouncementHarvester(BaseHarvester):
    """
    Harvester for NSE Corporate Announcements.
    Source: https://www.nseindia.com/api/corp-info
    """
    
    URL = "https://www.nseindia.com/api/corporate-announcements"

    def __init__(self):
        super().__init__("NSE_ANN")

    def harvest(self) -> List[Dict]:
        logger.info("Harvesting NSE Announcements...")
        data = fetch_nse_json(self.URL)
        if not data:
            return []

        signals = []
        for entry in data:
            try:
                symbol = entry.get("symbol")
                title = entry.get("desc", "No Title")
                details = entry.get("subject", "")
                cat = entry.get("cat", "OTHER")
                
                # Assign confidence based on category
                confidence = 0.6
                if "Results" in cat or "Dividend" in cat:
                    confidence = 0.8
                elif "Board Meeting" in cat:
                    confidence = 0.7

                signals.append(self._create_signal(
                    symbol=symbol,
                    title=f"[{cat}] {title}",
                    details=details,
                    signal_type="CORP_ACTION",
                    confidence=confidence
                ))
            except Exception as e:
                logger.error(f"Error parsing NSE announcement entry: {e}")
                
        return signals
