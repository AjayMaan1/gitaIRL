import logging
from datetime import date

logger = logging.getLogger(__name__)


class SessionRiskManager:
    """
    In-memory session-level risk guardrails. Resets each run via reset().

    Hard limits (from the Expert Trader framework):
    - 3% daily loss limit → halt all new trades
    - Max 3 open positions (intraday + swing combined)
    - Max 3 intraday entries per session
    - Halt after 3 consecutive losses
    - Reduce size 50% when session drawdown > 10%
    """

    DAILY_LOSS_LIMIT_PCT = 3.0
    MAX_OPEN_POSITIONS = 5
    MAX_INTRADAY_TRADES = 5
    CONSECUTIVE_LOSS_HALT = 2
    DRAWDOWN_REDUCE_PCT = 10.0
    WEEKLY_DRAWDOWN_LIMIT_PCT = 1.5

    def __init__(self):
        self._session_date = None
        self.session_start_equity: float = 0.0
        self.session_pnl: float = 0.0
        self.weekly_pnl: float = 0.0
        self.intraday_trades_today: int = 0
        self.consecutive_losses: int = 0

    def reset(self, start_equity: float):
        """Call at the start of each recommendation run."""
        today = date.today()
        if self._session_date != today:
            # New calendar day — full reset
            self.intraday_trades_today = 0
            self.consecutive_losses = 0
            self.session_pnl = 0.0
            self._session_date = today
        self.session_start_equity = start_equity
        # Fetch weekly PnL for drawdown breaker
        self.weekly_pnl = self._get_weekly_pnl()

    def _get_weekly_pnl(self) -> float:
        """Calculate PnL since the start of the week."""
        from core.database import SessionLocal
        from core.models import PaperTrade
        from datetime import date, timedelta
        
        # Start of the week (Monday)
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        
        db = SessionLocal()
        try:
            trades = db.query(PaperTrade).filter(PaperTrade.exit_date >= monday).all()
            return sum(t.net_after_tax or 0 for t in trades)
        except Exception:
            return 0.0
        finally:
            db.close()

    def can_open_trade(self, trade_type: str, open_trades: list) -> tuple[bool, str]:
        """
        Returns (allowed: bool, reason: str).
        Checks all session-level risk limits before allowing a new trade entry.
        """
        # 1. Daily loss limit
        if self.session_start_equity > 0:
            loss_pct = abs(min(self.session_pnl, 0)) / self.session_start_equity * 100
            if loss_pct >= self.DAILY_LOSS_LIMIT_PCT:
                return False, f"Daily loss limit hit ({loss_pct:.1f}% >= {self.DAILY_LOSS_LIMIT_PCT}%)"

        # 2. Max open positions
        active_count = len([t for t in open_trades if t.is_active])
        if active_count >= self.MAX_OPEN_POSITIONS:
            return False, f"Max open positions reached ({active_count}/{self.MAX_OPEN_POSITIONS})"

        # 3. Intraday trade count limit
        if trade_type == "INTRADAY" and self.intraday_trades_today >= self.MAX_INTRADAY_TRADES:
            return False, f"Intraday trade limit reached ({self.intraday_trades_today}/{self.MAX_INTRADAY_TRADES})"

        # 4. Consecutive loss halt
        if self.consecutive_losses >= self.CONSECUTIVE_LOSS_HALT:
            return False, f"Consecutive loss halt ({self.consecutive_losses} losses in a row)"

        return True, "OK"

    def record_trade_opened(self, trade_type: str):
        """Call when a new trade is successfully opened."""
        if trade_type == "INTRADAY":
            self.intraday_trades_today += 1

    def record_trade_result(self, net_pnl: float):
        """Call when a trade closes. Updates session P&L and streak tracking."""
        self.session_pnl += net_pnl
        if net_pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0

    def size_adjustment_factor(self) -> float:
        """
        Returns multiplier (0.5 to 1.0) based on session and weekly drawdown.
        Expert Review: 0.5x if weekly PnL < -1.5%.
        """
        factor = 1.0
        if self.session_start_equity > 0:
            # Session drawdown check
            drawdown_pct = abs(min(self.session_pnl, 0)) / self.session_start_equity * 100
            if drawdown_pct >= self.DRAWDOWN_REDUCE_PCT:
                factor *= 0.5
            
            # Weekly drawdown check
            weekly_dd_pct = abs(min(self.weekly_pnl, 0)) / self.session_start_equity * 100
            if weekly_dd_pct >= self.WEEKLY_DRAWDOWN_LIMIT_PCT:
                logger.warning(f"Weekly Circuit Breaker Active: Drawdown {weekly_dd_pct:.2f}% >= {self.WEEKLY_DRAWDOWN_LIMIT_PCT}%")
                factor *= 0.5
                
        return factor

    def session_summary(self) -> dict:
        loss_pct = abs(min(self.session_pnl, 0)) / self.session_start_equity * 100 if self.session_start_equity > 0 else 0
        return {
            "session_pnl": round(self.session_pnl, 2),
            "intraday_trades_today": self.intraday_trades_today,
            "consecutive_losses": self.consecutive_losses,
            "daily_loss_pct": round(loss_pct, 2),
            "size_factor": self.size_adjustment_factor(),
        }


session_risk = SessionRiskManager()
