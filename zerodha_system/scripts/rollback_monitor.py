"""
Rollback Monitor: scheduled service that checks if new strategy underperforms baseline.
Runs every 30 min during market hours (9:30-15:30 IST, Mon-Fri).
If new_pnl < baseline * 0.85 over 20 trades → auto-disable and revert to previous_strategy_id.
"""
import logging
import sys
import os
from datetime import datetime
from sqlalchemy.orm import Session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import SessionLocal
from core.models import StrategyRun, StrategyAssignment

logger = logging.getLogger(__name__)


def _get_current_regime() -> str:
    """Get current market regime from MacroRiskScanner."""
    try:
        from analysis.macro_scanner import MacroRiskScanner
        scanner = MacroRiskScanner()
        result = scanner.evaluate_risk()
        score = result.get("score", 5)
        if score >= 8:
            return "RISK_ON"
        if score >= 5:
            return "NEUTRAL"
        if score >= 3:
            return "RISK_OFF"
        return "DANGER"
    except Exception as e:
        logger.warning(f"Could not fetch regime: {e}")
        return "UNKNOWN"


def _check_single_rollback(session: Session, assignment: StrategyAssignment) -> bool:
    """
    Check if a single assignment needs rollback.
    Returns True if rollback was triggered.
    """
    if not assignment.strategy_id:
        return False

    # Fetch last 20 runs for new strategy
    new_runs = session.query(StrategyRun).filter(
        StrategyRun.candidate_id == assignment.strategy_id
    ).order_by(StrategyRun.id.desc()).limit(20).all()

    if len(new_runs) < 20:
        logger.debug(
            f"Assignment {assignment.symbol} (candidate {assignment.strategy_id}): "
            f"only {len(new_runs)} runs, need 20 for rollback check"
        )
        return False

    new_pnl = sum(r.pnl or 0 for r in new_runs)

    # If no previous strategy, can't compare baseline
    if not assignment.previous_strategy_id:
        logger.debug(
            f"Assignment {assignment.symbol} (candidate {assignment.strategy_id}): "
            f"no previous strategy to compare against"
        )
        return False

    # Fetch last 20 runs for baseline strategy
    baseline_runs = session.query(StrategyRun).filter(
        StrategyRun.candidate_id == assignment.previous_strategy_id
    ).order_by(StrategyRun.id.desc()).limit(20).all()

    baseline_pnl = sum(r.pnl or 0 for r in baseline_runs) if baseline_runs else 0

    threshold = baseline_pnl * 0.85
    if new_pnl < threshold and baseline_pnl > 0:
        regime = _get_current_regime()
        logger.warning(
            f"ROLLBACK TRIGGERED: {assignment.symbol} "
            f"(candidate {assignment.strategy_id} vs baseline {assignment.previous_strategy_id}). "
            f"New PnL: {new_pnl:.2f}, Baseline PnL: {baseline_pnl:.2f}, Threshold: {threshold:.2f}. "
            f"Regime: {regime}"
        )

        assignment.active = False
        assignment.rollback_reason = (
            f"underperformed baseline by >15% over 20 trades "
            f"(new: {new_pnl:.2f}, baseline: {baseline_pnl:.2f}, threshold: {threshold:.2f}). "
            f"Regime at rollback: {regime}"
        )

        # Reactivate previous strategy
        prev_assignment = session.query(StrategyAssignment).filter(
            StrategyAssignment.strategy_id == assignment.previous_strategy_id,
            StrategyAssignment.symbol == assignment.symbol
        ).first()
        if prev_assignment:
            prev_assignment.active = True
            logger.info(
                f"Reactivated previous strategy {assignment.previous_strategy_id} "
                f"for {assignment.symbol}"
            )
        else:
            logger.warning(
                f"Could not find previous assignment for strategy "
                f"{assignment.previous_strategy_id}, symbol {assignment.symbol}"
            )

        return True

    logger.debug(
        f"Assignment {assignment.symbol} (candidate {assignment.strategy_id}): "
        f"passed rollback check (new_pnl: {new_pnl:.2f}, baseline_pnl: {baseline_pnl:.2f}, "
        f"threshold: {threshold:.2f})"
    )
    return False


def check_all_rollbacks():
    """Check rollback conditions for all active assignments."""
    session = SessionLocal()
    try:
        active = session.query(StrategyAssignment).filter_by(active=True).all()
        rolled_back = 0

        for assignment in active:
            if _check_single_rollback(session, assignment):
                rolled_back += 1

        session.commit()
        logger.info(f"Rollback check completed: {rolled_back} rollbacks triggered out of {len(active)} active")
    except Exception as e:
        session.rollback()
        logger.error(f"Rollback monitor error: {e}", exc_info=True)
    finally:
        session.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler("rollback_monitor.log"),
            logging.StreamHandler()
        ]
    )
    check_all_rollbacks()
