import logging
import os
import praw
from typing import List, Dict
from .base_harvester import BaseHarvester
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

logger = logging.getLogger(__name__)

class RedditHarvester(BaseHarvester):
    """
    Harvester for Reddit sentiment (r/IndianStreetBets, r/IndiaInvestments).
    Uses PRAW.
    """
    
    def __init__(self):
        super().__init__("REDDIT")
        self.client_id = os.getenv("REDDIT_CLIENT_ID")
        self.client_secret = os.getenv("REDDIT_CLIENT_SECRET")
        self.user_agent = "ZITS Alpha Harvester v2.0"
        self.analyzer = SentimentIntensityAnalyzer()
        self.reddit = None
        
        if self.client_id and self.client_secret:
            try:
                self.reddit = praw.Reddit(
                    client_id=self.client_id,
                    client_secret=self.client_secret,
                    user_agent=self.user_agent
                )
            except Exception as e:
                logger.error(f"Failed to initialize Reddit client: {e}")

    def harvest(self) -> List[Dict]:
        if not self.reddit:
            return []
            
        logger.info("Harvesting Reddit Sentiment...")
        subreddits = ["IndianStreetBets", "IndiaInvestments"]
        signals = []
        
        for sub_name in subreddits:
            try:
                subreddit = self.reddit.subreddit(sub_name)
                for post in subreddit.hot(limit=10):
                    sentiment = self.analyzer.polarity_scores(post.title)
                    score = sentiment['compound']
                    
                    # Higher threshold for Reddit as it's noisier
                    if abs(score) > 0.6:
                        signals.append(self._create_signal(
                            symbol=None,
                            title=f"Reddit Trend: r/{sub_name}",
                            details=post.title,
                            signal_type="SENTIMENT",
                            confidence=0.5 + (abs(score) / 2)
                        ))
            except Exception as e:
                logger.error(f"Reddit harvest failed for r/{sub_name}: {e}")
                
        return signals
