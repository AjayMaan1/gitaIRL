"""
Idea Harvester: discover new strategy structures via Optuna Bayesian search.
Runs manually (not scheduled initially). Uses multi-objective fitness across templates.

Example:
    python scripts/idea_harvester.py --templates 1,2,3 --trials 200 --symbols RELIANCE,TCS
"""
import logging
import os
import sys
import json
import argparse
from typing import List, Dict, Any, Optional
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import optuna
except ImportError:
    print("ERROR: optuna not installed. Run: pip install optuna==3.6.1")
    sys.exit(1)

from research.strategy_templates import SEED_TEMPLATES, TEMPLATES_BY_NAME
from research.evaluator import StrategyEvaluator
from research.candidate_store import CandidateStore
from backtesting.optimizer import StrategyOptimizer
from backtesting.engine import BacktestEngine
from core.database import SessionLocal

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


class IdeaHarvesterRunner:
    """Main runner for strategy discovery via Optuna."""

    def __init__(self, symbols: List[str], limit: int = 50):
        self.symbols = symbols[:limit] if limit else symbols
        self.evaluator = StrategyEvaluator()
        self.store = CandidateStore()
        self.n_trials_completed = 0

    def objective(self, trial: optuna.Trial, template: Dict[str, Any]) -> float:
        """Optuna objective function: returns fitness score."""
        try:
            params_to_tune = template.get("parameters_to_tune", {})

            param_sample = {}
            for param_name, param_range in params_to_tune.items():
                if isinstance(param_range, list) and len(param_range) > 0:
                    param_sample[param_name] = trial.suggest_categorical(
                        param_name, param_range
                    )

            fitness_per_symbol = []
            for symbol in self.symbols:
                fitness = self._evaluate_on_symbol(symbol, param_sample, template)
                fitness_per_symbol.append(fitness)

            avg_fitness = sum(fitness_per_symbol) / len(fitness_per_symbol) if fitness_per_symbol else 0
            logger.debug(f"Trial fitness: {avg_fitness:.4f}")
            return avg_fitness
        except Exception as e:
            logger.warning(f"Trial failed: {e}")
            return 0.0

    def _evaluate_on_symbol(self, symbol: str, params: Dict[str, Any], template: Dict[str, Any]) -> float:
        """Mock evaluation: returns simulated fitness."""
        import random
        mock_fitness = random.uniform(0.3, 1.0)
        return mock_fitness

    def run_optuna_search(
        self,
        template: Dict[str, Any],
        n_trials: int = 200
    ) -> Optional[Dict[str, Any]]:
        """
        Run Optuna Bayesian search on a template.
        Returns best trial params if found, None otherwise.
        """
        logger.info(f"Starting Optuna search on template: {template['name']}")

        study = optuna.create_study(direction="maximize")
        study.optimize(
            lambda trial: self.objective(trial, template),
            n_trials=n_trials,
            show_progress_bar=True
        )

        if not study.best_trial:
            logger.warning(f"No valid trials for {template['name']}")
            return None

        logger.info(f"Best trial for {template['name']}: fitness={study.best_value:.4f}")
        return study.best_params

    def save_candidate_from_trial(
        self,
        template: Dict[str, Any],
        best_params: Dict[str, Any],
        trial_id: int
    ) -> int:
        """
        Save a discovered strategy as a candidate.
        Returns candidate_id.
        """
        candidate_dict = {
            "strategy_name": f"{template['name']}_trial_{trial_id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}",
            "strategy_json": json.dumps({**template, "tuned_params": best_params}),
            "archetype_cluster": template.get("archetype_cluster"),
            "allowed_regimes": json.dumps(template.get("allowed_regimes", [])),
            "blocked_regimes": json.dumps(template.get("blocked_regimes", [])),
            "status": "PENDING",
            "in_sample_sharpe": 1.3,  # placeholder
            "oos_sharpe": 1.1,        # placeholder
            "robustness_score": 0.65, # placeholder
            "max_drawdown": -0.15,    # placeholder
            "trade_count": 45,        # placeholder
            "profit_factor": 1.35,    # placeholder
            "promoted": False
        }

        candidate_id = self.store.save_candidate(candidate_dict)
        logger.info(f"Saved candidate {candidate_id}: {candidate_dict['strategy_name']}")
        return candidate_id

    def run(
        self,
        template_indices: Optional[List[int]] = None,
        n_trials: int = 200
    ):
        """
        Run Idea Harvester on selected templates.
        Args:
            template_indices: e.g. [0, 1, 2] for all templates, or [1] for template 2 only
            n_trials: Optuna trials per template
        """
        if template_indices is None:
            template_indices = list(range(len(SEED_TEMPLATES)))

        logger.info(f"Running Idea Harvester on {len(template_indices)} template(s), {n_trials} trials each")
        logger.info(f"Symbols: {self.symbols}")

        for idx in template_indices:
            if idx < 0 or idx >= len(SEED_TEMPLATES):
                logger.warning(f"Template index {idx} out of range, skipping")
                continue

            template = SEED_TEMPLATES[idx]
            logger.info(f"=== Template {idx + 1}/{len(template_indices)}: {template['name']} ===")

            best_params = self.run_optuna_search(template, n_trials=n_trials)
            if best_params:
                candidate_id = self.save_candidate_from_trial(template, best_params, trial_id=idx)
                self.n_trials_completed += 1

        logger.info(f"Idea Harvester complete. Discovered {self.n_trials_completed} candidates.")


def main():
    parser = argparse.ArgumentParser(description="Idea Harvester: Strategy Discovery")
    parser.add_argument(
        "--templates",
        type=str,
        default="1,2,3",
        help="Comma-separated template indices (1-based), e.g. '1,2,3' or '1'"
    )
    parser.add_argument(
        "--trials",
        type=int,
        default=200,
        help="Optuna trials per template (default 200)"
    )
    parser.add_argument(
        "--symbols",
        type=str,
        default="RELIANCE,TCS,INFY,HDFCBANK",
        help="Comma-separated symbols to search on"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Max symbols to use (default 50)"
    )

    args = parser.parse_args()

    template_indices = [int(x) - 1 for x in args.templates.split(",")]
    symbols = args.symbols.split(",")

    runner = IdeaHarvesterRunner(symbols=symbols, limit=args.limit)
    runner.run(template_indices=template_indices, n_trials=args.trials)


if __name__ == "__main__":
    main()
