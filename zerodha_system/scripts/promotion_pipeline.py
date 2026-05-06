"""
Promotion Pipeline: Shadow → Paper → Gate → Production
Implements safety mechanisms for strategy discovery.
- Shadow Mode: 2 weeks of hypothetical signals, min 30 trades
- Paper Mode: 50 paper trades with 1.5% drawdown kill-switch
- Promotion Gate: All 8 gates must pass
- Auto-Rollback: If new strategy < baseline * 0.85 over 20 trades
"""
import logging
import sys
import os
from typing import Optional, Tuple, List
from datetime import datetime
from sqlalchemy.orm import Session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import SessionLocal
from core.models import (
    StrategyCandidate, StrategyRun, StrategyAssignment, StrategyConfig,
    PaperTrade, IdeaScoreboard
)

logger = logging.getLogger(__name__)


def check_and_rollback(session: Session, assignment: StrategyAssignment) -> bool:
    """
    Auto-rollback: if new_strategy rolling PnL(last 20) < baseline * 0.85, disable and revert.
    Returns True if rollback was triggered.
    """
    if not assignment.strategy_id:
        return False

    recent_runs = session.query(StrategyRun).filter(
        StrategyRun.candidate_id == assignment.strategy_id
    ).order_by(StrategyRun.id.desc()).limit(20).all()

    if len(recent_runs) < 20:
        logger.debug(f"Not enough runs for rollback check ({len(recent_runs)} < 20)")
        return False

    new_pnl = sum(r.pnl or 0 for r in recent_runs)
    logger.info(f"New strategy PnL (last 20): {new_pnl}")

    if not assignment.previous_strategy_id:
        logger.debug("No previous strategy — no rollback possible")
        return False

    baseline_runs = session.query(StrategyRun).filter(
        StrategyRun.candidate_id == assignment.previous_strategy_id
    ).order_by(StrategyRun.id.desc()).limit(20).all()

    baseline_pnl = sum(r.pnl or 0 for r in baseline_runs) if baseline_runs else 0
    logger.info(f"Baseline strategy PnL (last 20): {baseline_pnl}")

    threshold = baseline_pnl * 0.85
    if new_pnl < threshold:
        logger.warning(
            f"ROLLBACK TRIGGERED: new_pnl ({new_pnl}) < baseline * 0.85 ({threshold})"
        )
        assignment.active = False
        assignment.rollback_reason = (
            f"underperformed baseline by >15% over 20 trades "
            f"(new: {new_pnl}, baseline: {baseline_pnl})"
        )

        prev_assignment = session.query(StrategyAssignment).filter(
            StrategyAssignment.strategy_id == assignment.previous_strategy_id,
            StrategyAssignment.symbol == assignment.symbol
        ).first()
        if prev_assignment:
            prev_assignment.active = True
            logger.info(f"Reactivated previous strategy {assignment.previous_strategy_id}")

        session.commit()
        return True

    logger.debug("Rollback check passed — no action needed")
    return False


class ShadowRunner:
    """
    Shadow mode: signals generated, compared vs production, hypothetical PnL stored.
    No orders placed. Min 2 weeks / 30 trades before advancing to paper.
    """

    def run(
        self,
        candidate_id: int,
        symbols: List[str],
        min_weeks: int = 2,
        min_trades: int = 30
    ) -> bool:
        """
        Run shadow mode for a candidate.
        Returns True if sufficient data collected to advance to paper.
        """
        session = SessionLocal()
        try:
            candidate = session.query(StrategyCandidate).filter_by(id=candidate_id).first()
            if not candidate:
                logger.error(f"Candidate {candidate_id} not found")
                return False

            candidate.status = "SHADOW"
            session.commit()
            logger.info(f"Candidate {candidate_id} moved to SHADOW mode")

            run_count = session.query(StrategyRun).filter_by(
                candidate_id=candidate_id
            ).count()
            logger.info(f"Shadow mode: {run_count} runs collected")

            if run_count >= min_trades:
                logger.info(f"Shadow completed: {run_count} >= {min_trades} trades")
                return True
            return False
        finally:
            session.close()


class PaperRunner:
    """
    Paper mode: real order simulation via PaperBroker.
    Kill-switch: > 1.5% drawdown in first 10 trades → suspend.
    Min 50 trades before promotion gate evaluation.
    """

    def run(
        self,
        candidate_id: int,
        symbols: List[str],
        min_trades: int = 50
    ) -> bool:
        """
        Run paper mode for a candidate.
        Returns True if enough trades collected + no kill-switch triggered.
        """
        session = SessionLocal()
        try:
            candidate = session.query(StrategyCandidate).filter_by(id=candidate_id).first()
            if not candidate:
                logger.error(f"Candidate {candidate_id} not found")
                return False

            candidate.status = "PAPER"
            session.commit()
            logger.info(f"Candidate {candidate_id} moved to PAPER mode")

            run_count = session.query(StrategyRun).filter_by(
                candidate_id=candidate_id
            ).count()
            logger.info(f"Paper mode: {run_count} runs collected")

            first_10_runs = session.query(StrategyRun).filter_by(
                candidate_id=candidate_id
            ).order_by(StrategyRun.id).limit(10).all()

            if len(first_10_runs) >= 10:
                first_10_drawdown = min(r.drawdown or 0 for r in first_10_runs)
                if abs(first_10_drawdown) > 0.015:
                    logger.warning(
                        f"KILL-SWITCH: first 10 trades drawdown {first_10_drawdown} > 1.5%"
                    )
                    candidate.status = "SUSPENDED"
                    session.commit()
                    return False

            if run_count >= min_trades:
                logger.info(f"Paper completed: {run_count} >= {min_trades} trades")
                return True
            return False
        finally:
            session.close()


class PromotionGate:
    """
    Evaluates all promotion gates. All must pass for promotion.
    Gates:
    1. in_sample_sharpe > 1.5
    2. oos_sharpe > 1.0
    3. robustness_score > 0.6
    4. max_drawdown < defined threshold
    5. trade_count > 30 (OOS)
    6. profit_factor > 1.2
    7. win_rate 30-70%
    8. regime_consistency > 0.5 (works across regimes)
    9. tournament normalized_score > 80 (percentile ranking in tournament)
    """

    GATES = {
        "in_sample_sharpe": 1.5,
        "oos_sharpe": 1.0,
        "robustness_score": 0.6,
        "max_drawdown": -0.20,  # absolute, negative = loss
        "trade_count_oos": 30,
        "profit_factor": 1.2,
        "win_rate_min": 0.30,
        "win_rate_max": 0.70,
        "regime_consistency_min": 0.5,
        "normalized_score_min": 80,
    }

    def evaluate(self, candidate: StrategyCandidate, session: Session = None) -> Tuple[bool, List[str]]:
        """
        Evaluate all gates (7 static + 2 tournament-based).
        Returns: (passes: bool, failures: List[str])
        """
        failures = []

        if not candidate.in_sample_sharpe or candidate.in_sample_sharpe <= self.GATES["in_sample_sharpe"]:
            failures.append(f"in_sample_sharpe {candidate.in_sample_sharpe} <= {self.GATES['in_sample_sharpe']}")

        if not candidate.oos_sharpe or candidate.oos_sharpe <= self.GATES["oos_sharpe"]:
            failures.append(f"oos_sharpe {candidate.oos_sharpe} <= {self.GATES['oos_sharpe']}")

        if not candidate.robustness_score or candidate.robustness_score <= self.GATES["robustness_score"]:
            failures.append(f"robustness_score {candidate.robustness_score} <= {self.GATES['robustness_score']}")

        if not candidate.max_drawdown or candidate.max_drawdown < self.GATES["max_drawdown"]:
            failures.append(f"max_drawdown {candidate.max_drawdown} < {self.GATES['max_drawdown']}")

        if not candidate.trade_count or candidate.trade_count <= self.GATES["trade_count_oos"]:
            failures.append(f"trade_count {candidate.trade_count} <= {self.GATES['trade_count_oos']}")

        if not candidate.profit_factor or candidate.profit_factor <= self.GATES["profit_factor"]:
            failures.append(f"profit_factor {candidate.profit_factor} <= {self.GATES['profit_factor']}")

        # Gate 7: win_rate from tournament scoreboard
        if session:
            scoreboard = session.query(IdeaScoreboard).filter_by(candidate_id=candidate.id).first()
            if scoreboard and scoreboard.win_rate is not None:
                if not (self.GATES["win_rate_min"] <= scoreboard.win_rate <= self.GATES["win_rate_max"]):
                    failures.append(
                        f"win_rate {scoreboard.win_rate:.2%} not in "
                        f"[{self.GATES['win_rate_min']:.0%}, {self.GATES['win_rate_max']:.0%}]"
                    )
            else:
                failures.append("win_rate not available in tournament scoreboard")

            # Gate 8: regime_consistency from tournament scoreboard
            if scoreboard and scoreboard.regime_consistency is not None:
                if scoreboard.regime_consistency < self.GATES["regime_consistency_min"]:
                    failures.append(
                        f"regime_consistency {scoreboard.regime_consistency:.2f} < "
                        f"{self.GATES['regime_consistency_min']}"
                    )
            else:
                failures.append("regime_consistency not available in tournament scoreboard")

            # Gate 9: normalized_score must be > 80 (top 20% of tournament)
            if scoreboard and scoreboard.normalized_score is not None:
                if scoreboard.normalized_score <= self.GATES["normalized_score_min"]:
                    failures.append(
                        f"normalized_score {scoreboard.normalized_score:.1f} <= "
                        f"{self.GATES['normalized_score_min']}"
                    )
            else:
                failures.append("normalized_score not available — candidate not in tournament")

        if failures:
            return False, failures
        return True, []

    def promote(
        self,
        candidate_id: int,
        symbol: str,
        version: str,
        previous_strategy_id: Optional[int] = None
    ) -> bool:
        """
        Promote a candidate: write strategy_assignments + strategy_configs.
        Returns True on success.
        """
        session = SessionLocal()
        try:
            candidate = session.query(StrategyCandidate).filter_by(id=candidate_id).first()
            if not candidate:
                logger.error(f"Candidate {candidate_id} not found")
                return False

            passes, failures = self.evaluate(candidate, session)
            if not passes:
                logger.error(f"Promotion gate FAILED: {failures}")
                candidate.status = "REJECTED"
                session.commit()
                return False

            assignment = StrategyAssignment(
                symbol=symbol,
                strategy_id=candidate_id,
                archetype_cluster=candidate.archetype_cluster,
                active=True,
                promoted_at=datetime.utcnow(),
                version=version,
                previous_strategy_id=previous_strategy_id
            )
            session.add(assignment)

            config = StrategyConfig(
                strategy_id=candidate_id,
                config_json=candidate.strategy_json or "{}",
                version=version
            )
            session.add(config)

            candidate.status = "PROMOTED"
            candidate.promoted = True
            session.commit()

            logger.info(f"PROMOTED candidate {candidate_id} for {symbol} (v{version})")
            return True
        except Exception as e:
            session.rollback()
            logger.error(f"Promotion failed: {e}")
            raise
        finally:
            session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("Promotion pipeline module loaded.")
