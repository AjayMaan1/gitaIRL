"""
Candidate store for strategy discovery.
Enforces separation: Idea Harvester writes only to strategy_candidates, never to symbol_parameters.
"""
import logging
import traceback
import json
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from core.database import SessionLocal
from core.models import StrategyCandidate, StrategyConfig

logger = logging.getLogger(__name__)


def _assert_not_symbol_parameters_write(caller_context: str = ""):
    """
    Guard: raises RuntimeError if invoked from idea_harvester path attempting symbol_parameters write.
    Called before any write operation from the harvester pipeline.
    """
    stack_trace = traceback.format_stack()
    stack_str = ''.join(stack_trace)

    if 'idea_harvester' in stack_str.lower() and 'symbol_parameters' in stack_str.lower():
        logger.error("VIOLATION: Idea Harvester attempted to write to symbol_parameters")
        raise RuntimeError(
            "Idea Harvester must not write to symbol_parameters. "
            "Candidates go to strategy_candidates table only. " + caller_context
        )


class CandidateStore:
    """Manages strategy candidate persistence and retrieval."""

    def __init__(self, session: Optional[Session] = None):
        self.session = session or SessionLocal()
        self._owns_session = session is None

    def save_candidate(self, candidate_dict: Dict[str, Any]) -> int:
        """
        Save a strategy candidate.
        Returns: candidate_id
        """
        _assert_not_symbol_parameters_write("save_candidate")

        try:
            candidate = StrategyCandidate(
                strategy_name=candidate_dict.get("strategy_name"),
                strategy_json=candidate_dict.get("strategy_json"),
                archetype_cluster=candidate_dict.get("archetype_cluster"),
                allowed_regimes=candidate_dict.get("allowed_regimes"),
                blocked_regimes=candidate_dict.get("blocked_regimes"),
                status=candidate_dict.get("status", "PENDING"),
                in_sample_sharpe=candidate_dict.get("in_sample_sharpe"),
                oos_sharpe=candidate_dict.get("oos_sharpe"),
                robustness_score=candidate_dict.get("robustness_score"),
                max_drawdown=candidate_dict.get("max_drawdown"),
                trade_count=candidate_dict.get("trade_count"),
                profit_factor=candidate_dict.get("profit_factor"),
                promoted=candidate_dict.get("promoted", False)
            )
            self.session.add(candidate)
            self.session.commit()
            logger.info(f"Saved candidate {candidate.strategy_name} (id={candidate.id})")
            return candidate.id
        except Exception as e:
            self.session.rollback()
            logger.error(f"Failed to save candidate: {e}")
            raise

    def update_status(self, candidate_id: int, new_status: str) -> bool:
        """Update candidate status. Returns True on success."""
        try:
            candidate = self.session.query(StrategyCandidate).filter_by(id=candidate_id).first()
            if not candidate:
                logger.warning(f"Candidate {candidate_id} not found")
                return False
            candidate.status = new_status
            self.session.commit()
            logger.info(f"Updated candidate {candidate_id} status to {new_status}")
            return True
        except Exception as e:
            self.session.rollback()
            logger.error(f"Failed to update status: {e}")
            raise

    def save_config(self, candidate_id: int, config_dict: Dict[str, Any], version: str) -> int:
        """Save strategy configuration for a candidate. Returns config_id."""
        try:
            config = StrategyConfig(
                strategy_id=candidate_id,
                config_json=json.dumps(config_dict),
                version=version
            )
            self.session.add(config)
            self.session.commit()
            logger.info(f"Saved config for candidate {candidate_id} (version={version})")
            return config.id
        except Exception as e:
            self.session.rollback()
            logger.error(f"Failed to save config: {e}")
            raise

    def get_pending(self) -> List[StrategyCandidate]:
        """Get all pending candidates."""
        return self.session.query(StrategyCandidate).filter_by(status="PENDING").all()

    def get_promoted(self) -> List[StrategyCandidate]:
        """Get all promoted candidates."""
        return self.session.query(StrategyCandidate).filter_by(promoted=True).all()

    def get_candidate(self, candidate_id: int) -> Optional[StrategyCandidate]:
        """Get a candidate by ID."""
        return self.session.query(StrategyCandidate).filter_by(id=candidate_id).first()

    def get_by_name(self, strategy_name: str) -> Optional[StrategyCandidate]:
        """Get a candidate by strategy name."""
        return self.session.query(StrategyCandidate).filter_by(strategy_name=strategy_name).first()

    def close(self):
        """Close session if we created it."""
        if self._owns_session and self.session:
            self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
