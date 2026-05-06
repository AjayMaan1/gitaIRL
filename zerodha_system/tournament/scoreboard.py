"""Tournament scoreboard: normalized scoring and promotion readiness."""
import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from core.database import SessionLocal
from core.models import IdeaTrade, IdeaScoreboard

logger = logging.getLogger(__name__)


class TournamentScoreboard:
    """Computes metrics, normalizes scores 0-100, applies thresholds and cooldown."""

    SCORE_WEIGHTS = {
        "expectancy": 0.30,
        "profit_factor": 0.20,
        "sharpe": 0.20,
        "win_rate_stability": 0.15,
        "regime_consistency": 0.10,
    }
    DRAWDOWN_PENALTY_WEIGHT = 0.05

    THRESHOLDS = {
        "promote_to_shadow": 80,
        "observe": 60,
        "mutate": 40,
    }
    COOLDOWN_DAYS = 10
    MIN_TRADES_TO_SCORE = 30

    def compute_metrics_for_candidate(self, candidate_id: int, session: Session) -> dict:
        """Compute all metrics from idea_trades."""
        trades = session.query(IdeaTrade).filter(
            IdeaTrade.candidate_id == candidate_id,
            IdeaTrade.status.in_(["CLOSED", "STOPPED"])
        ).all()

        if not trades:
            return {}

        pnls = [t.pnl_pct or 0 for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]

        win_rate = len(wins) / len(pnls) if pnls else 0
        avg_win = sum(wins) / len(wins) if wins else 0
        avg_loss = sum(losses) / len(losses) if losses else 0
        expectancy = (win_rate * avg_win) - ((1 - win_rate) * abs(avg_loss))
        profit_factor = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else 1.0

        rolling_rates = []
        for i in range(10, len(pnls) + 1):
            window = pnls[i-10:i]
            rolling_rates.append(sum(1 for p in window if p > 0) / 10)
        win_rate_stability = (sum((r - win_rate)**2 for r in rolling_rates) / len(rolling_rates))**0.5 if rolling_rates else 0

        regime_pnls = {}
        for t in trades:
            if t.regime:
                regime_pnls.setdefault(t.regime, []).append(t.pnl_pct or 0)
        regime_means = [sum(v)/len(v) for v in regime_pnls.values() if v]
        regime_consistency = min(regime_means) / max(regime_means) if len(regime_means) > 1 and max(regime_means) > 0 else 0

        mean_r = sum(pnls) / len(pnls) if pnls else 0
        std_r = (sum((p - mean_r)**2 for p in pnls) / len(pnls))**0.5 if pnls else 1
        sharpe = mean_r / std_r if std_r > 0 else 0

        cumulative, peak, max_dd = 0, 0, 0
        for p in pnls:
            cumulative += p
            peak = max(peak, cumulative)
            max_dd = min(max_dd, cumulative - peak)

        return {
            "total_trades": len(pnls),
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "expectancy": expectancy,
            "profit_factor": profit_factor,
            "sharpe": sharpe,
            "max_drawdown": max_dd,
            "win_rate_stability": win_rate_stability,
            "regime_consistency": regime_consistency,
        }

    def compute_raw_score(self, metrics: dict) -> float:
        """Compute raw score before normalization."""
        raw = (
            self.SCORE_WEIGHTS["expectancy"] * metrics.get("expectancy", 0) +
            self.SCORE_WEIGHTS["profit_factor"] * metrics.get("profit_factor", 1.0) +
            self.SCORE_WEIGHTS["sharpe"] * metrics.get("sharpe", 0) +
            self.SCORE_WEIGHTS["win_rate_stability"] * (1 - metrics.get("win_rate_stability", 0)) +
            self.SCORE_WEIGHTS["regime_consistency"] * metrics.get("regime_consistency", 0)
        )
        raw -= self.DRAWDOWN_PENALTY_WEIGHT * abs(metrics.get("max_drawdown", 0))
        return raw

    def normalize_scores(self, session: Session) -> dict:
        """Compute percentile rank 0-100 for all active candidates."""
        scoreboards = session.query(IdeaScoreboard).filter_by(status="ACTIVE").all()
        if not scoreboards:
            return {}

        raw_scores = {}
        for sb in scoreboards:
            metrics = self.compute_metrics_for_candidate(sb.candidate_id, session)
            if metrics.get("total_trades", 0) >= self.MIN_TRADES_TO_SCORE:
                raw_scores[sb.candidate_id] = self.compute_raw_score(metrics)

        if not raw_scores:
            return {}

        sorted_ids = sorted(raw_scores, key=raw_scores.get)
        n = len(sorted_ids)
        percentile_map = {cid: (rank / n) * 100 for rank, cid in enumerate(sorted_ids)}
        return percentile_map

    def refresh_all(self, session: Session):
        """Recompute all scoreboard entries and apply thresholds."""
        percentile_map = self.normalize_scores(session)

        for candidate_id, normalized_score in percentile_map.items():
            metrics = self.compute_metrics_for_candidate(candidate_id, session)
            sb = session.query(IdeaScoreboard).filter_by(candidate_id=candidate_id).first()
            if not sb:
                sb = IdeaScoreboard(candidate_id=candidate_id)
                session.add(sb)

            sb.total_trades = metrics.get("total_trades", 0)
            sb.win_rate = metrics.get("win_rate")
            sb.avg_win = metrics.get("avg_win")
            sb.avg_loss = metrics.get("avg_loss")
            sb.expectancy = metrics.get("expectancy")
            sb.profit_factor = metrics.get("profit_factor")
            sb.sharpe = metrics.get("sharpe")
            sb.max_drawdown = metrics.get("max_drawdown")
            sb.win_rate_stability = metrics.get("win_rate_stability")
            sb.regime_consistency = metrics.get("regime_consistency")
            sb.normalized_score = normalized_score
            sb.last_updated = datetime.utcnow()

            if normalized_score > self.THRESHOLDS["mutate"]:
                sb.status = "ACTIVE"
            else:
                if sb.status != "PAUSED":
                    sb.status = "PAUSED"
                    sb.cooldown_until = datetime.utcnow() + timedelta(days=self.COOLDOWN_DAYS)
                    logger.info(f"Candidate {candidate_id} paused until {sb.cooldown_until}")

        session.commit()

    def get_promotion_ready(self, session: Session) -> list:
        """Return candidates with normalized_score > 80 and >= 50 trades."""
        return session.query(IdeaScoreboard).filter(
            IdeaScoreboard.normalized_score > self.THRESHOLDS["promote_to_shadow"],
            IdeaScoreboard.total_trades >= 50,
            IdeaScoreboard.status == "ACTIVE"
        ).all()
