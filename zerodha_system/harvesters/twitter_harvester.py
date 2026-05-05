import logging
import os
import tweepy
from typing import List, Dict
from .base_harvester import BaseHarvester
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

logger = logging.getLogger(__name__)

class TwitterHarvester(BaseHarvester):
    """
    Harvester for Twitter/X sentiment tracking.
    Uses Twitter API v2.
    """
    
    def __init__(self):
        super().__init__("TWITTER")
        self.bearer_token = os.getenv("TWITTER_BEARER_TOKEN")
        self.analyzer = SentimentIntensityAnalyzer()
        self.client = None
        if self.bearer_token:
            try:
                self.client = tweepy.Client(bearer_token=self.bearer_token)
            except Exception as e:
                logger.error(f"Failed to initialize Twitter client: {e}")

    def harvest(self) -> List[Dict]:
        if not self.client:
            return []
            
        logger.info("Harvesting Twitter Sentiment...")
        query = "(#Nifty OR #BANKNIFTY) lang:en -is:retweet"
        signals = []
        
        try:
            tweets = self.client.search_recent_tweets(query=query, max_results=20, tweet_fields=['text'])
            if tweets.data:
                for tweet in tweets.data:
                    sentiment = self.analyzer.polarity_scores(tweet.text)
                    score = sentiment['compound']
                    
                    if abs(score) > 0.5:
                        signals.append(self._create_signal(
                            symbol=None, # Macro sentiment
                            title="Twitter Sentiment Spike",
                            details=tweet.text[:200],
                            signal_type="SENTIMENT",
                            confidence=0.5 + (abs(score) / 2)
                        ))
        except Exception as e:
            logger.error(f"Twitter harvest failed: {e}")
            
        return signals
