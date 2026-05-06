import logging
import math
from typing import List, Dict, Optional
from dataclasses import dataclass
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

TTL_BY_TYPE = {
    "EARNINGS_BEAT": 72,
    "DELIVERY_PCT": 72,
    "BULK_DEAL": 48,
    "SMART_MONEY": 48,
    "BLOCK_DEAL": 48,
    "PCR_OI": 4,
    "CORP_ACTION": 120,
    "NEWS": 2,
    "SOCIAL": 0.75,
}
DEFAULT_TTL = 4


@dataclass
class Signal:
    """Enhanced signal with quality metrics and freshness decay."""
    symbol: str
    signal_type: str
    raw_confidence: float
    source_reliability: float
    data_quality: float
    source_latency_min: int
    is_confirmed: bool = False
    title: str = ""
    details: str = ""

    @property
    def effective_confidence(self) -> float:
        """Confidence after applying all quality and freshness factors."""
        ttl_hours = TTL_BY_TYPE.get(self.signal_type, DEFAULT_TTL)
        freshness_decay = math.exp(-self.source_latency_min / (ttl_hours * 60))
        return (
            self.raw_confidence
            * self.source_reliability
            * self.data_quality
            * freshness_decay
        )


class IdeaQueue:
    """
    Central queue for managing raw signals (Ideas).
    Handles de-duplication, per-type TTL, and quality scoring.
    """

    def __init__(self, ttl_hours: int = 4):
        self.ideas = []
        self.ttl_hours = ttl_hours
        self.seen_keys = {}

    def add_signals(self, signals: List[Dict]):
        """Add signals to queue. Supports both raw dicts and Signal dataclass objects."""
        now = datetime.now()
        added_count = 0

        for s in signals:
            if isinstance(s, Signal):
                signal_type = s.signal_type
                symbol = s.symbol
                title = s.title
                key = (symbol, signal_type, title)
            else:
                key = (s.get('symbol'), s.get('signal_type'), s.get('title'))
                signal_type = s.get('signal_type')

            if key in self.seen_keys:
                if now < self.seen_keys[key]:
                    continue

            self.ideas.append(s)

            ttl = TTL_BY_TYPE.get(signal_type, DEFAULT_TTL)
            self.seen_keys[key] = now + timedelta(hours=ttl)
            added_count += 1

        self._cleanup()

        if added_count > 0:
            logger.info(f"Added {added_count} new ideas to the queue.")

    def get_ideas_for_symbol(self, symbol: str) -> List[Dict]:
        """Returns all active catalysts for a given symbol."""
        result = []
        for i in self.ideas:
            if isinstance(i, Signal):
                if i.symbol == symbol.upper():
                    result.append(i)
            else:
                if i.get('symbol') == symbol.upper():
                    result.append(i)
        return result

    def _cleanup(self):
        """Removes expired items from seen_keys."""
        now = datetime.now()
        self.seen_keys = {k: v for k, v in self.seen_keys.items() if v > now}


idea_queue = IdeaQueue()
