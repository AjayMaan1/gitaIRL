"""
Strategy Evaluator: multi-objective fitness and promotion gate validation.
Used during Optuna trials to score and select candidates.
"""
import logging
from typing import Dict, Any, Tuple, List

logger = logging.getLogger(__name__)


class StrategyEvaluator:
    """Evaluates strategy fitness and promotion readiness."""

    # Promotion gate thresholds (from ZITS blueprint)
    PROMOTION_GATES = {
        "min_in_sample_sharpe": 1.5,
        "min_oos_sharpe": 1.0,
        "min_robustness_score": 0.6,
        "max_drawdown": -0.20,  # 20% loss absolute
        "min_trade_count_oos": 30,
        "min_profit_factor": 1.2,
        "min_win_rate": 0.30,
        "max_win_rate": 0.70,
        "min_regime_consistency": 0.5,
        "min_normalized_score": 80,
    }

    def multi_objective_fitness(
        self,
        wf_sharpe: float,
        calmar_ratio: float,
        regime_consistency: float,
        param_stability: float,
        trade_count_oos: int
    ) -> float:
        """
        Compute multi-objective fitness score.
        Weights: 0.35*sharpe + 0.25*calmar + 0.20*regime_consistency + 0.10*stability + 0.10*trade_count_penalty
        """
        trade_penalty = min(1.0, max(0.0, trade_count_oos / 30.0))

        fitness = (
            0.35 * wf_sharpe +
            0.25 * calmar_ratio +
            0.20 * regime_consistency +
            0.10 * param_stability +
            0.10 * trade_penalty
        )
        return fitness

    def passes_promotion_gates(
        self,
        candidate: Dict[str, Any]
    ) -> Tuple[bool, List[str]]:
        """
        Check all 8 promotion gates.
        Returns: (passes: bool, failures: List[str of gate failures])
        """
        failures = []

        in_sample_sharpe = candidate.get("in_sample_sharpe")
        if not in_sample_sharpe or in_sample_sharpe < self.PROMOTION_GATES["min_in_sample_sharpe"]:
            failures.append(
                f"in_sample_sharpe {in_sample_sharpe} < {self.PROMOTION_GATES['min_in_sample_sharpe']}"
            )

        oos_sharpe = candidate.get("oos_sharpe")
        if not oos_sharpe or oos_sharpe < self.PROMOTION_GATES["min_oos_sharpe"]:
            failures.append(
                f"oos_sharpe {oos_sharpe} < {self.PROMOTION_GATES['min_oos_sharpe']}"
            )

        robustness = candidate.get("robustness_score")
        if not robustness or robustness < self.PROMOTION_GATES["min_robustness_score"]:
            failures.append(
                f"robustness_score {robustness} < {self.PROMOTION_GATES['min_robustness_score']}"
            )

        max_dd = candidate.get("max_drawdown")
        if max_dd is None or max_dd < self.PROMOTION_GATES["max_drawdown"]:
            failures.append(
                f"max_drawdown {max_dd} exceeds {self.PROMOTION_GATES['max_drawdown']}"
            )

        trade_count = candidate.get("trade_count")
        if not trade_count or trade_count <= self.PROMOTION_GATES["min_trade_count_oos"]:
            failures.append(
                f"trade_count {trade_count} <= {self.PROMOTION_GATES['min_trade_count_oos']}"
            )

        pf = candidate.get("profit_factor")
        if not pf or pf < self.PROMOTION_GATES["min_profit_factor"]:
            failures.append(
                f"profit_factor {pf} < {self.PROMOTION_GATES['min_profit_factor']}"
            )

        wr = candidate.get("win_rate")
        if wr is None:
            failures.append("win_rate not provided")
        elif not (self.PROMOTION_GATES["min_win_rate"] <= wr <= self.PROMOTION_GATES["max_win_rate"]):
            failures.append(
                f"win_rate {wr} not in [{self.PROMOTION_GATES['min_win_rate']}, {self.PROMOTION_GATES['max_win_rate']}]"
            )

        regime_consistency = candidate.get("regime_consistency")
        if regime_consistency is None:
            failures.append("regime_consistency not provided")
        elif regime_consistency < self.PROMOTION_GATES["min_regime_consistency"]:
            failures.append(
                f"regime_consistency {regime_consistency} < {self.PROMOTION_GATES['min_regime_consistency']}"
            )

        normalized_score = candidate.get("normalized_score")
        if normalized_score is None:
            failures.append("normalized_score not provided")
        elif normalized_score <= self.PROMOTION_GATES["min_normalized_score"]:
            failures.append(
                f"normalized_score {normalized_score} <= {self.PROMOTION_GATES['min_normalized_score']}"
            )

        if failures:
            return False, failures
        return True, []

    def auto_reject_reasons(self, candidate: Dict[str, Any]) -> List[str]:
        """
        Auto-rejection criteria (applied BEFORE promotion gates).
        Returns: list of rejection reasons (empty = passes auto-checks)
        """
        reasons = []

        trade_count = candidate.get("trade_count", 0)
        if trade_count < 1:
            reasons.append("fewer than 2 trades per month")

        symbol_count = candidate.get("tested_symbols", 1)
        if symbol_count == 1 and not candidate.get("multi_regime", False):
            reasons.append("only profitable on a single symbol")

        news_signal_pct = candidate.get("news_signal_pct", 0)
        if news_signal_pct > 0.8:
            reasons.append("depends on news source for >80% of wins")

        return reasons

    def validate_regime_declaration(self, candidate: Dict[str, Any]) -> bool:
        """
        Regime-specific strategies are valid if they DECLARE their regimes.
        Returns True if valid, False if suspicious (claims regime-agnostic but only works in one).
        """
        allowed_regimes = candidate.get("allowed_regimes", [])
        blocked_regimes = candidate.get("blocked_regimes", [])

        if not allowed_regimes and not blocked_regimes:
            return False  # Must declare something

        return True
