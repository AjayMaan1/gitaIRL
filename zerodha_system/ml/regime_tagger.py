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
        Crude classification of market phase using Nifty 20/50/200 EMAs.
        """
        if nifty_df is None or nifty_df.empty:
            return "unknown"
        
        last = nifty_df.iloc[-1]
        close = last['close']
        ema20 = last.get('ema_20')
        ema50 = last.get('ema_50')
        ema200 = last.get('ema_200')

        if not ema20 or not ema50 or not ema200:
            return "trending" # default

        if close > ema20 > ema50 > ema200:
            return "trending_up"
        if close < ema20 < ema50 < ema200:
            return "trending_down"
        
        # Check for EMA contraction (sideways)
        ema_spread = (max(ema20, ema50) - min(ema20, ema50)) / ema50
        if ema_spread < 0.005:
            return "accumulation" if close > ema200 else "distribution"
            
        return "ranging"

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
