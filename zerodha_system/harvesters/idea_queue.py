import logging
from typing import List, Dict
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class IdeaQueue:
    """
    Central queue for managing raw signals (Ideas).
    Handles de-duplication and aging out of old signals.
    """
    
    def __init__(self, ttl_hours: int = 4):
        self.ideas = [] # List of raw signal dicts
        self.ttl_hours = ttl_hours
        self.seen_keys = {} # (symbol, signal_type, title) -> expiry_time

    def add_signals(self, signals: List[Dict]):
        now = datetime.now()
        added_count = 0
        
        for s in signals:
            key = (s['symbol'], s['signal_type'], s['title'])
            
            # De-duplication check
            if key in self.seen_keys:
                if now < self.seen_keys[key]:
                    continue
            
            # Add to queue
            self.ideas.append(s)
            self.seen_keys[key] = now + timedelta(hours=self.ttl_hours)
            added_count += 1
            
        # Cleanup old signals
        self._cleanup()
        
        if added_count > 0:
            logger.info(f"Added {added_count} new ideas to the queue.")

    def get_ideas_for_symbol(self, symbol: str) -> List[Dict]:
        """Returns all active catalysts for a given symbol."""
        return [i for i in self.ideas if i['symbol'] == symbol.upper()]

    def _cleanup(self):
        """Removes expired items from seen_keys."""
        now = datetime.now()
        self.seen_keys = {k: v for k, v in self.seen_keys.items() if v > now}
        # Note: We keep the full list in self.ideas for the session, 
        # but in a real app we'd purge this too.

idea_queue = IdeaQueue()
