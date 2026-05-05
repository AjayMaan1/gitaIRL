import json
import logging
from typing import Dict, List

logger = logging.getLogger(__name__)

class StrategyValidator:
    """
    Validates backtest results against predefined threshold criteria.
    Produces a PASS/FAIL report.
    """
    
    THRESHOLDS = {
        "total_return_pct": 20.0,    # > 20% annual absolute gain (simplified check)
        "max_drawdown_pct": -15.0,   # < 15% drawdown
        "sharpe_ratio": 1.5,
        "win_rate_pct": 45.0,
        "profit_factor": 1.5,
        "total_trades": 30           # Statistical significance
    }

    def validate(self, results: Dict) -> Dict:
        """
        results: dict containing keys matching THRESHOLDS.
        Returns a PASS/FAIL report.
        """
        report = {
            "status": "PASS",
            "metrics": {},
            "failures": []
        }

        for metric, threshold in self.THRESHOLDS.items():
            val = results.get(metric)
            if val is None:
                continue
                
            report["metrics"][metric] = {
                "value": round(val, 2),
                "threshold": threshold,
                "passed": val >= threshold if metric != "max_drawdown_pct" else val >= threshold
            }
            
            if not report["metrics"][metric]["passed"]:
                report["status"] = "FAIL"
                report["failures"].append(metric)

        return report

validator = StrategyValidator()
