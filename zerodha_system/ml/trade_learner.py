import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any
from core.database import SessionLocal
from core.models import PaperTrade
from core.config import settings
from sqlalchemy import desc

logger = logging.getLogger(__name__)

class TradeLearner:
    """
    Analyzes recent trades to provide feedback to the scoring engine.
    Implements a fast-feedback loop (shorter lookback than TradeAnalytics).
    """

    def __init__(self, lookback_trades: int = 20):
        self.lookback_trades = lookback_trades

    def get_recent_performance(self) -> Dict[str, Any]:
        """
        Returns stats for the last N closed trades.
        Used for Dynamic Thresholding.
        """
        db = SessionLocal()
        try:
            trades = (
                db.query(PaperTrade)
                .filter(PaperTrade.is_active == False)
                .order_by(desc(PaperTrade.exit_date))
                .limit(self.lookback_trades)
                .all()
            )
        finally:
            db.close()

        if not trades:
            return {"win_rate": 0.5, "avg_r": 0.0, "count": 0}

        wins = sum(1 for t in trades if (t.pnl or 0) > 0)
        total_r = sum(t.r_multiple or 0.0 for t in trades)
        
        return {
            "win_rate": wins / len(trades),
            "avg_r": total_r / len(trades),
            "count": len(trades)
        }

    def get_failure_patterns(self) -> List[Dict]:
        """
        Analyzes the last 10 'STOP_LOSS' trades to find commonalities.
        """
        db = SessionLocal()
        try:
            failed_trades = (
                db.query(PaperTrade)
                .filter(PaperTrade.exit_reason == "STOP_LOSS")
                .order_by(desc(PaperTrade.exit_date))
                .limit(10)
                .all()
            )
        finally:
            db.close()

        # This is a placeholder for more complex logic (e.g. symbol clusters, regime clusters)
        patterns = []
        if not failed_trades:
            return patterns

        # Count sectors that are failing
        sector_fails = {}
        for t in failed_trades:
            if t.sector:
                sector_fails[t.sector] = sector_fails.get(t.sector, 0) + 1
        
        for sector, count in sector_fails.items():
            if count >= 3:
                patterns.append({"type": "SECTOR_FAILURE", "value": sector, "penalty": 1.0})

        return patterns

    def adjust_threshold(self, base_threshold: float) -> float:
        """
        Adjusts the trade threshold based on recent performance.
        If winning (>60%), lower threshold to be more aggressive.
        If losing (<40%), raise threshold to be more selective.
        """
        if not settings.DYNAMIC_THRESHOLD:
            return base_threshold

        perf = self.get_recent_performance()
        if perf['count'] < 5:
            return base_threshold

        wr = perf['win_rate']
        if wr > 0.6:
            # Doing well, take more risks
            return max(5.5, base_threshold - 1.0)
        elif wr < 0.4:
            # Doing poorly, tighten up
            return min(11.0, base_threshold + 1.5)
        
        return base_threshold

trade_learner = TradeLearner()
