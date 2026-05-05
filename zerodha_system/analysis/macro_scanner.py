import logging
from data.global_macro import macro_fetcher

logger = logging.getLogger(__name__)

class MacroRiskScanner:
    """
    Layer 1: Global Risk Regime Classification.
    Computes a risk score (0-10) and classifies the market into a regime.
    """
    
    REGIMES = {
        "RISK_ON":  {"score_range": (0, 3), "multiplier": 1.0, "description": "Favorable environment. Full position sizing allowed."},
        "NEUTRAL":  {"score_range": (4, 5), "multiplier": 0.7, "description": "Mixed signals. Reduce size, wait for high-conviction setups."},
        "RISK_OFF": {"score_range": (6, 7), "multiplier": 0.4, "description": "Defensive posture. Minimal exposure, prioritize capital preservation."},
        "DANGER":   {"score_range": (8, 10), "multiplier": 0.0, "description": "High volatility/crash risk. No new entries, tighten all stops."}
    }

    def __init__(self):
        self.fetcher = macro_fetcher

    def evaluate_risk(self) -> dict:
        """
        Evaluates global macro conditions and returns a comprehensive risk state.
        """
        import pytz
        from datetime import datetime as dt
        ist = pytz.timezone("Asia/Kolkata")
        now_ist = dt.now(ist)
        
        macro_state = self.fetcher.fetch_current_macro_state()
        score = 0
        details = []

        if not macro_state:
            logger.warning("Could not fetch macro state. Defaulting to high risk.")
            return {
                "score": 8,
                "regime": "DANGER",
                "multiplier": 0.0,
                "details": ["Missing data"],
                "allowed_direction": "NONE"
            }

        # 1. India VIX (The "Fear" Index)
        # Expert Review: 09:00 pre-market run should not treat same-day live India VIX as a full-confidence input.
        # Stabilization window: only promote to live after 09:20.
        india_vix = macro_state.get("INDIA_VIX")
        if india_vix and india_vix["value"]:
            v = india_vix["value"]
            vix_is_live = True
            
            if now_ist.hour == 9 and now_ist.minute < 20:
                # Before 09:20, live VIX is noisy/unconfirmed.
                # Use prior close if change is suspiciously large, or mark as unconfirmed.
                change = india_vix.get("change_pct", 0)
                if abs(change) > 10: # Suspect noise
                    details.append(f"India VIX {v} (UNCONFIRMED - Stabilization Window)")
                    vix_is_live = False
                else:
                    details.append(f"India VIX {v} (Pre-stabilization)")
            
            if vix_is_live:
                if v > 24:
                    score += 4
                    details.append(f"India VIX {v} > 24 (Extreme Fear)")
                elif v > 19:
                    score += 2
                    details.append(f"India VIX {v} > 19 (Elevated Volatility)")
                elif v < 14:
                    score -= 1
                    details.append(f"India VIX {v} < 14 (Complacency)")

        # 2. US 10Y Yield (Interest Rate Pressure)
        us_10y = macro_state.get("US_10Y_YIELD")
        if us_10y and us_10y["value"]:
            v = us_10y["value"]
            if v > 4.6:
                score += 2
                details.append(f"US 10Y Yield {v}% > 4.6% (Tightening pressure)")
            elif v > 4.3:
                score += 1
                details.append(f"US 10Y Yield {v}% > 4.3%")

        # 3. Brent Crude (Inflation & Fiscal pressure for India)
        crude = macro_state.get("BRENT_CRUDE")
        if crude and crude["value"]:
            v = crude["value"]
            if v > 95:
                score += 2
                details.append(f"Brent Crude ${v} > $95 (Inflation risk)")
            elif v > 88:
                score += 1
                details.append(f"Brent Crude ${v} > $88")

        # 4. DXY (Dollar Index - FII exit pressure)
        dxy = macro_state.get("DXY")
        if dxy and dxy["value"]:
            v = dxy["value"]
            if v > 106.5:
                score += 2
                details.append(f"DXY {v} > 106.5 (Strong USD, FII selling pressure)")
            elif v > 104.5:
                score += 1
                details.append(f"DXY {v} > 104.5")

        # 5. Overnight US Markets (S&P 500 Momentum)
        sp500 = macro_state.get("S&P_500")
        if sp500 and sp500["change_pct"] is not None:
            v = sp500["change_pct"]
            if v < -2.0:
                score += 3
                details.append(f"S&P 500 dropped {v}% (US Sell-off)")
            elif v < -0.8:
                score += 1
                details.append(f"S&P 500 weak ({v}%)")
            elif v > 1.0:
                score -= 1
                details.append(f"S&P 500 strong (+{v}%)")

        # 6. USD/INR (Currency Stability)
        usd_inr = macro_state.get("USD_INR")
        if usd_inr and usd_inr["change_pct"] is not None:
            v = usd_inr["change_pct"]
            if v > 0.5:
                score += 1
                details.append(f"Rupee weakening (USD/INR up {v}%)")

        # Cap score between 0 and 10
        score = max(0, min(score, 10))

        # Determine Regime
        current_regime = "NEUTRAL"
        for regime, config in self.REGIMES.items():
            low, high = config["score_range"]
            if low <= score <= high:
                current_regime = regime
                break

        # Determine Allowed Direction
        if current_regime == "DANGER":
            allowed_direction = "NONE"
        elif current_regime == "RISK_OFF":
            allowed_direction = "DEFENSIVE_LONG" # Only extremely high quality or shorts
        else:
            allowed_direction = "BOTH"

        return {
            "score": score,
            "regime": current_regime,
            "multiplier": self.REGIMES[current_regime]["multiplier"],
            "allowed_direction": allowed_direction,
            "details": details,
            "description": self.REGIMES[current_regime]["description"],
            "raw_data": macro_state
        }

risk_scanner = MacroRiskScanner()
