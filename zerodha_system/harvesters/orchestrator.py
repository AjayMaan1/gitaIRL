import logging
import os
from typing import List, Dict
from concurrent.futures import ThreadPoolExecutor
from .nse_announcement import NSEAnnouncementHarvester
from .sebi_bulk_deal import NSEBulkDealHarvester
from .delivery_harvester import DeliveryHarvester
from .fno_harvester import FnOHarvester
from .news_harvester import NewsHarvester
from .twitter_harvester import TwitterHarvester
from .reddit_harvester import RedditHarvester
from .idea_queue import idea_queue

logger = logging.getLogger(__name__)

class AlphaHarvester:
    """
    Orchestrates all trade idea harvesters.
    """
    
    def __init__(self):
        self.harvesters = [
            NSEAnnouncementHarvester(),
            NSEBulkDealHarvester(),
            DeliveryHarvester(),
            FnOHarvester(),
            NewsHarvester(),
            TwitterHarvester(),
            RedditHarvester()
        ]

    def run_all(self):
        """Runs all harvesters in parallel and updates the IdeaQueue."""
        enabled = os.getenv("HARVESTER_ENABLED", "true").lower() == "true"
        if not enabled:
            logger.info("Harvester module is disabled.")
            return

        logger.info("Starting Alpha Intelligence Harvester...")
        
        all_signals = []
        with ThreadPoolExecutor(max_workers=len(self.harvesters)) as executor:
            futures = [executor.submit(h.harvest) for h in self.harvesters]
            for future in futures:
                try:
                    signals = future.result()
                    all_signals.extend(signals)
                except Exception as e:
                    logger.error(f"Harvester execution failed: {e}")
                    
        idea_queue.add_signals(all_signals)
        logger.info(f"Alpha Intelligence Scan Complete ({len(self.harvesters)} harvesters). Total active ideas: {len(idea_queue.ideas)}")

alpha_harvester = AlphaHarvester()
