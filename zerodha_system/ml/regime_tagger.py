import pytz
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

IST = pytz.timezone("Asia/Kolkata")

class RegimeTagger:
    """
    Classifies the market environment for research attribution.
    Focuses on tagging, not gating.
    """

    def classify_session(self) -> str:
        """Categorizes the time of day."""
        now = datetime.now(IST)
        h, m = now.hour, now.minute
        t = h * 60 + m  # minutes since midnight

        if t < 9 * 60 + 15 or t >= 15 * 60 + 30:
            return "closed"
        if t < 9 * 60 + 45:
            return "opening_drive"
        if t < 11 * 60 + 30:
            return "morning_momentum"
        if t < 13 * 60 + 30:
            return "midday_chop"
        if t < 15 * 60:
            return "afternoon_move"
        return "closing_bell"

    def bucket_vix(self, vix: float) -> str:
        """Buckets volatility into comparative ranges."""
        if vix < 13: return "low"
        if vix < 18: return "medium"
        if vix < 24: return "high"
        return "extreme"

    def classify_market_phase(self, nifty_df) -> str:
        """
        Classify market phase using Nifty 20/50/200 EMAs.
        Falls back gracefully if insufficient data.
        """
        import pandas as pd

        if nifty_df is None or nifty_df.empty:
            return "unknown"

        last = nifty_df.iloc[-1]
        close = last.get('close', 0)

        # Get EMA values, handling NaN gracefully
        ema20 = last.get('ema_20')
        ema50 = last.get('ema_50')
        ema200 = last.get('ema_200')

        # Check for NaN values
        has_ema20 = pd.notna(ema20) and ema20 > 0
        has_ema50 = pd.notna(ema50) and ema50 > 0
        has_ema200 = pd.notna(ema200) and ema200 > 0

        # If we have enough data to classify
        if has_ema20 and has_ema50:
            # Strong uptrend: price > EMA20 > EMA50
            if close > ema20 > ema50:
                if has_ema200 and ema50 > ema200:
                    return "trending_up"
                else:
                    return "trending_up"  # fallback if no EMA200

            # Strong downtrend: price < EMA20 < EMA50
            if close < ema20 < ema50:
                if has_ema200 and ema50 < ema200:
                    return "trending_down"
                else:
                    return "trending_down"  # fallback if no EMA200

            # Check for EMA contraction (sideways/consolidation)
            ema_spread = abs(ema20 - ema50) / ema50
            if ema_spread < 0.005:  # Less than 0.5% spread
                if has_ema200:
                    return "accumulation" if close > ema200 else "distribution"
                else:
                    return "accumulation" if close > ema50 else "distribution"

            # Mixed trend (pullback in uptrend or bounce in downtrend)
            return "ranging"

        # Fallback if we don't have enough data
        return "unknown"

    def get_full_context(self, vix: float, nifty_df=None, sector_trend: str = "flat", sector_stress: bool = False) -> dict:
        """Returns the full JSON-serializable regime dictionary."""
        return {
            "session": self.classify_session(),
            "vix_value": vix,
            "vix_bucket": self.bucket_vix(vix),
            "market_phase": self.classify_market_phase(nifty_df),
            "sector_trend": sector_trend,
            "sector_under_stress": sector_stress,
            "timestamp": datetime.now(IST).isoformat()
        }

regime_tagger = RegimeTagger()
