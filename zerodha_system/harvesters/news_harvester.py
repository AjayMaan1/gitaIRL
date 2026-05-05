import logging
import feedparser
import re
from typing import List, Dict
from .base_harvester import BaseHarvester
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

logger = logging.getLogger(__name__)

class NewsHarvester(BaseHarvester):
    """
    Harvester for financial news via RSS feeds.
    Sources: Moneycontrol, Economic Times.
    """
    
    FEEDS = {
        "Moneycontrol": "https://www.moneycontrol.com/rss/latestnews.xml",
        "ET_Markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"
    }

    def __init__(self):
        super().__init__("NEWS_HARVESTER")
        self.analyzer = SentimentIntensityAnalyzer()
        # Simplified list of Nifty symbols to look for
        from analysis.sector_engine import sector_engine
        self.watchlist = []
        for stocks in sector_engine.SECTOR_MAP.values():
            self.watchlist.extend(stocks)
        self.watchlist = set(self.watchlist)

    def harvest(self) -> List[Dict]:
        logger.info("Harvesting News Feeds...")
        signals = []
        
        for name, url in self.FEEDS.items():
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries:
                    symbol = self._extract_symbol(entry.title)
                    if not symbol:
                        continue
                        
                    sentiment = self.analyzer.polarity_scores(entry.title)
                    score = sentiment['compound']
                    
                    # Tag as catalyst if sentiment is extreme
                    if abs(score) > 0.3:
                        signals.append(self._create_signal(
                            symbol=symbol,
                            title=entry.title,
                            details=entry.summary if hasattr(entry, 'summary') else "",
                            signal_type="NEWS",
                            confidence=0.5 + (abs(score) / 2) # Range 0.5 to 1.0
                        ))
            except Exception as e:
                logger.error(f"Error harvesting news from {name}: {e}")
                
        return signals

    def _extract_symbol(self, text: str) -> str:
        """Simple regex to find watchlist symbols in text."""
        for sym in self.watchlist:
            # Match symbol as a whole word
            if re.search(rf'\b{sym}\b', text, re.IGNORECASE):
                return sym
        return None
