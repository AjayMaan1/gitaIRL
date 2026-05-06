"""Return populator: fills multi-horizon returns on idea_trades as time elapses."""
import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from core.database import SessionLocal
from core.models import IdeaTrade

logger = logging.getLogger(__name__)


class ReturnPopulator:
    """Background job: populates return_1h/1d/3d/5d/10d as time elapses."""

    HORIZONS = {
        "return_1h":  timedelta(hours=1),
        "return_1d":  timedelta(days=1),
        "return_3d":  timedelta(days=3),
        "return_5d":  timedelta(days=5),
        "return_10d": timedelta(days=10),
    }

    def populate(self, price_fetcher):
        """Find trades with missing returns, fetch current price, populate."""
        session = SessionLocal()
        try:
            trades = session.query(IdeaTrade).filter(
                IdeaTrade.return_10d == None,
                IdeaTrade.entry_time != None,
                IdeaTrade.status.in_(["OPEN", "CLOSED"])
            ).all()

            now = datetime.utcnow()
            updated = 0

            for trade in trades:
                current_price = price_fetcher(trade.symbol)
                if not current_price:
                    continue

                elapsed = now - trade.entry_time
                for col, horizon in self.HORIZONS.items():
                    if elapsed >= horizon and getattr(trade, col) is None:
                        ret = (current_price - trade.entry_price) / trade.entry_price
                        setattr(trade, col, ret)
                        updated += 1

            session.commit()
            logger.info(f"ReturnPopulator: updated {updated} return fields")
        except Exception as e:
            logger.error(f"ReturnPopulator error: {e}")
            session.rollback()
        finally:
            session.close()
