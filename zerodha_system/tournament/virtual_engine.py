"""Virtual trade engine: fires all candidates independently per signal."""
import logging
import json
from datetime import datetime
from typing import Dict
from sqlalchemy.orm import Session
from core.database import SessionLocal
from core.models import StrategyCandidate, IdeaTrade, IdeaScoreboard, TradeDecision
from tournament.position_limits import PositionLimitManager

logger = logging.getLogger(__name__)


class VirtualTradeEngine:
    """Layer 4: Fire all active candidates independently for every signal."""

    def __init__(self):
        self.position_limits = PositionLimitManager()

    def fire_all_candidates(
        self,
        symbol: str,
        features: dict,
        regime: str,
        entry_price: float,
        stop_loss: float,
        target: float,
        primary_signal: str,
        supporting_signals: list,
        signal_weights: list
    ) -> Dict[int, str]:
        """Fire all active candidates. Returns {candidate_id: "OPENED"|"SKIPPED_*"}"""
        session = SessionLocal()
        results = {}
        rejected = []

        try:
            active_candidates = session.query(StrategyCandidate).filter(
                StrategyCandidate.status.in_(["PENDING", "SHADOW"]),
                StrategyCandidate.promoted == False
            ).all()

            selected_id = None

            for candidate in active_candidates:
                sb = session.query(IdeaScoreboard).filter_by(
                    candidate_id=candidate.id
                ).first()
                if sb and sb.cooldown_until and sb.cooldown_until > datetime.utcnow():
                    results[candidate.id] = "SKIPPED_COOLDOWN"
                    rejected.append(candidate.id)
                    continue

                allowed = json.loads(candidate.allowed_regimes or "[]")
                if allowed and regime not in allowed:
                    results[candidate.id] = "SKIPPED_REGIME"
                    rejected.append(candidate.id)
                    continue

                allowed_trade, reason = self.position_limits.check_limits(
                    candidate.id, symbol, session
                )
                if not allowed_trade:
                    results[candidate.id] = f"SKIPPED_LIMIT"
                    rejected.append(candidate.id)
                    continue

                idea_trade = IdeaTrade(
                    candidate_id=candidate.id,
                    symbol=symbol,
                    entry_time=datetime.utcnow(),
                    entry_price=entry_price,
                    stop_loss=stop_loss,
                    target=target,
                    regime=regime,
                    status="OPEN",
                    primary_signal=primary_signal,
                    supporting_signals=json.dumps(supporting_signals),
                    signal_weights=json.dumps(signal_weights),
                    features_json=json.dumps(features),
                    virtual_capital_used=self.position_limits.VIRTUAL_CAPITAL * 0.05
                )
                session.add(idea_trade)
                results[candidate.id] = "OPENED"
                selected_id = candidate.id

            self._log_decision(
                session, symbol, "VIRTUAL", selected_id, rejected,
                "BUY", {"reason": "signal triggered"}, features, regime
            )

            session.commit()
        except Exception as e:
            session.rollback()
            logger.error(f"Virtual engine error: {e}")
        finally:
            session.close()

        return results

    def close_virtual_trades(self, symbol: str, exit_price: float, reason: str):
        """Close all open virtual trades for symbol."""
        session = SessionLocal()
        try:
            open_trades = session.query(IdeaTrade).filter_by(
                symbol=symbol, status="OPEN"
            ).all()
            for trade in open_trades:
                trade.exit_time = datetime.utcnow()
                trade.exit_price = exit_price
                trade.pnl = (exit_price - trade.entry_price) * (trade.virtual_capital_used or 50000) / trade.entry_price
                trade.pnl_pct = (exit_price - trade.entry_price) / trade.entry_price
                trade.status = "CLOSED" if reason != "STOP_LOSS" else "STOPPED"
            session.commit()
        except Exception as e:
            session.rollback()
            logger.error(f"Close virtual trades error: {e}")
        finally:
            session.close()

    def _log_decision(self, session, symbol, mode, selected_id, rejected_ids, decision, reason, features, regime):
        decision_row = TradeDecision(
            timestamp=datetime.utcnow(),
            symbol=symbol,
            mode=mode,
            selected_candidate_id=selected_id,
            rejected_candidate_ids=json.dumps(rejected_ids),
            decision=decision,
            reason_json=json.dumps(reason),
            features_json=json.dumps(features),
            regime=regime
        )
        session.add(decision_row)
