"""
Tournament Runner: orchestrates virtual trading sessions.
Reads signals from idea_queue, fires all candidates, refreshes scoreboard.
Can be run standalone or called from main.py.
"""
import logging
import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import SessionLocal
from tournament.virtual_engine import VirtualTradeEngine
from tournament.scoreboard import TournamentScoreboard
from harvesters.idea_queue import idea_queue

logger = logging.getLogger(__name__)


class TournamentRunner:
    """Orchestrates virtual tournament sessions."""

    def __init__(self):
        self.virtual_engine = VirtualTradeEngine()
        self.scoreboard = TournamentScoreboard()

    def run_session(self, symbols: list, features_by_symbol: dict, regime: str):
        """
        Run one tournament session: fire all candidates for all triggered symbols.
        """
        for symbol in symbols:
            features = features_by_symbol.get(symbol, {})
            if not features:
                logger.debug(f"No features for {symbol}, skipping tournament fire")
                continue

            entry_price = features.get("close", 0)
            if not entry_price:
                logger.debug(f"No entry price for {symbol}, skipping")
                continue

            stop_loss = entry_price * 0.99  # 1% stop
            target = entry_price * 1.02     # 2% target

            signals = idea_queue.get_ideas_for_symbol(symbol)
            if not signals:
                logger.debug(f"No signals for {symbol}")
                continue

            primary_signal = signals[0].get("signal_type") if signals else "ema_cross"
            supporting = [s.get("signal_type") for s in signals[1:]]
            weights = [0.6] + [0.4 / len(supporting)] * len(supporting) if supporting else [1.0]

            results = self.virtual_engine.fire_all_candidates(
                symbol=symbol,
                features=features,
                regime=regime,
                entry_price=entry_price,
                stop_loss=stop_loss,
                target=target,
                primary_signal=primary_signal,
                supporting_signals=supporting,
                signal_weights=weights
            )

            opened_count = len([r for r in results.values() if r == "OPENED"])
            logger.info(
                f"Tournament fired for {symbol}: {opened_count} candidates opened, "
                f"{len(results) - opened_count} skipped"
            )

    def refresh_scoreboard(self):
        """Refresh tournament scoreboard and report promotion ready candidates."""
        session = SessionLocal()
        try:
            self.scoreboard.refresh_all(session)
            ready = self.scoreboard.get_promotion_ready(session)
            logger.info(f"Scoreboard refresh: {len(ready)} candidates ready for shadow promotion")
            for candidate in ready:
                logger.info(
                    f"  Candidate {candidate.candidate_id}: score={candidate.normalized_score:.1f}, "
                    f"trades={candidate.total_trades}, win_rate={candidate.win_rate:.2%}"
                )
        except Exception as e:
            logger.error(f"Scoreboard refresh error: {e}", exc_info=True)
        finally:
            session.close()

    def close_all_trades_for_symbol(self, symbol: str, exit_price: float, reason: str):
        """Close all open virtual trades for a symbol (e.g., on signal reversal or stop-loss)."""
        self.virtual_engine.close_virtual_trades(symbol, exit_price, reason)
        logger.info(f"Closed all virtual trades for {symbol} (reason: {reason})")


def run_tournament_session(symbols: list, features_by_symbol: dict, regime: str):
    """Standalone entry point for tournament session."""
    runner = TournamentRunner()
    runner.run_session(symbols, features_by_symbol, regime)


def run_tournament_refresh():
    """Standalone entry point for scoreboard refresh."""
    runner = TournamentRunner()
    runner.refresh_scoreboard()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler("tournament_runner.log"),
            logging.StreamHandler()
        ]
    )
    logger.info("Tournament runner module loaded")
