"""
Tournament Trigger: Calls tournament runner when signals are generated.
This integrates ZITS v2.0 into the trading loop.
"""
import logging
from scripts.tournament_runner import TournamentRunner
from harvesters.idea_queue import IdeaQueue

logger = logging.getLogger(__name__)


class TournamentTrigger:
    """Fire tournament when signals come in."""

    def __init__(self):
        self.runner = TournamentRunner()
        self.queue = IdeaQueue()

    def fire_if_signals(self, regime: str, features_by_symbol: dict) -> dict:
        """
        Check if there are signals; if yes, fire tournament.
        Called from main.py after signal generation.
        
        Args:
            regime: current market regime (RISK_ON, NEUTRAL, RISK_OFF, etc.)
            features_by_symbol: {symbol: {close, volume, ...}}
        
        Returns:
            results dict from tournament engine
        """
        symbols = list(features_by_symbol.keys())
        if not symbols:
            logger.debug("No symbols to fire tournament for")
            return {}

        logger.info(f"🎯 TOURNAMENT FIRING: {len(symbols)} symbols in {regime}")
        self.runner.run_session(symbols, features_by_symbol, regime)
        return {"fired": True, "symbols": len(symbols), "regime": regime}

    def refresh_if_needed(self):
        """Refresh scoreboard (call from scheduler post-market)."""
        self.runner.refresh_scoreboard()


# Singleton
tournament_trigger = TournamentTrigger()
