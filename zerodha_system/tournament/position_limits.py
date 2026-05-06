"""Position limit manager for virtual tournament trading."""
import logging
from typing import Tuple
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from core.database import SessionLocal
from core.models import IdeaTrade

logger = logging.getLogger(__name__)


class PositionLimitManager:
    MAX_OPEN_TRADES = 10
    MAX_EXPOSURE_PER_SYMBOL = 0.10
    MAX_SECTOR_EXPOSURE = 0.30
    MAX_DAILY_NEW_TRADES = 5
    VIRTUAL_CAPITAL = 1_000_000

    def check_limits(self, candidate_id: int, symbol: str, session: Session) -> Tuple[bool, str]:
        """Check if candidate can open new trade. Returns (allowed, rejection_reason)."""
        open_count = session.query(IdeaTrade).filter_by(
            candidate_id=candidate_id, status="OPEN"
        ).count()
        if open_count >= self.MAX_OPEN_TRADES:
            return False, f"max open trades ({self.MAX_OPEN_TRADES}) reached"

        symbol_open = session.query(IdeaTrade).filter_by(
            candidate_id=candidate_id, symbol=symbol, status="OPEN"
        ).count()
        if symbol_open > 0:
            return False, f"already exposed to {symbol}"

        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_count = session.query(IdeaTrade).filter(
            IdeaTrade.candidate_id == candidate_id,
            IdeaTrade.entry_time >= today_start
        ).count()
        if today_count >= self.MAX_DAILY_NEW_TRADES:
            return False, f"daily trade limit ({self.MAX_DAILY_NEW_TRADES}) reached"

        return True, ""
