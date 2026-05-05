import logging
import time
from typing import List, Dict
from data.nse_utils import fetch_index_symbols

logger = logging.getLogger(__name__)

class UniverseManager:
    """Manages dynamic stock universes (e.g. Nifty Total Market)."""
    
    def __init__(self, cache_expiry_hours: int = 24):
        self._universe = []
        self._last_fetch = 0
        self._expiry = cache_expiry_hours * 3600

    def get_total_market(self) -> List[str]:
        """Returns the list of symbols in Nifty Total Market (top 750)."""
        now = time.time()
        if not self._universe or (now - self._last_fetch) > self._expiry:
            logger.info("Refreshing Total Market universe...")
            symbols = fetch_index_symbols("NIFTY TOTAL MARKET")
            if symbols:
                self._universe = symbols
                self._last_fetch = now
            else:
                logger.warning("Failed to refresh universe, using previous or empty.")
        return self._universe

universe_manager = UniverseManager()

class SectorEngine:
    """Layer 2: Maps macro signals to sectors and ranks them."""
    
    # Primary sectors for rotation
    SECTORS = ["BANKING", "IT", "AUTO", "PHARMA", "ENERGY", "METAL", "FMCG"]

    # Mapping keywords for dynamic categorization
    # This helps classify any symbol from the Total Market into a core sector.
    _SECTOR_KEYWORDS = {
        "BANKING": ["BANK", "FINANCE", "CHOLA", "MUTHOOT", "HDFC", "ICICI", "SBI", "PNB"],
        "IT": ["TECH", "SOFTWARE", "SYSTEMS", "INFY", "TCS", "WIPRO", "HCL", "COFORGE", "LTIM"],
        "AUTO": ["MOTOR", "TYRE", "MARUTI", "MAHINDRA", "BAJAJ", "HERO", "EICHER", "TVS"],
        "PHARMA": ["PHARMA", "DRREDDY", "CIPLA", "SUN", "LABS", "HEALTH", "HOSPITAL", "LUPIN"],
        "ENERGY": ["POWER", "GAS", "OIL", "PETRO", "RELIANCE", "ONGC", "BPCL", "NTPC", "ADANI"],
        "METAL": ["STEEL", "METAL", "IRON", "ALUMINIUM", "HINDALCO", "VEDL", "JSW", "TATASTEEL"],
        "FMCG": ["FMCG", "CONSUMER", "HUL", "ITC", "NESTLE", "BRITANNIA", "DABUR", "MARICO"]
    }

    # Static Fallback (Old Map) for critical reliability
    SECTOR_MAP = {
        "BANKING": ["HDFCBANK", "ICICIBANK", "KOTAKBANK", "AXISBANK", "SBIN", "INDUSINDBK", "FEDERALBNK", "IDFCFIRSTB", "AUBANK", "BANDHANBNK"],
        "IT": ["TCS", "INFY", "WIPRO", "HCLTECH", "TECHM", "LTTS", "MPHASIS", "COFORGE", "PERSISTENT", "KPITTECH"],
        "AUTO": ["TATAMOTORS", "M&M", "MARUTI", "BAJAJ-AUTO", "HEROMOTOCO", "EICHERMOT", "TVSMOTOR", "ASHOKLEY", "BHARATFORG", "BALKRISIND"],
        "PHARMA": ["SUNPHARMA", "DRREDDY", "CIPLA", "APOLLOHOSP", "DIVISLAB", "TORNTPHARM", "MANKIND", "AUROPHARMA", "LUPIN", "ZYDUSLIFE"],
        "ENERGY": ["RELIANCE", "ONGC", "BPCL", "POWERGRID", "NTPC", "IOC", "GAIL", "ADANIGREEN", "ADANIENSOL", "TATAPOWER"],
        "METAL": ["TATASTEEL", "JINDALSTEL", "HINDALCO", "JSWSTEEL", "COALINDIA", "VEDL", "NMDC", "SAIL", "NATIONALUM", "ZINCINDIA"],
        "FMCG": ["HUL", "ITC", "NESTLEIND", "BRITANNIA", "TATACONSUM", "VBL", "GODREJCP", "DABUR", "MARICO", "COLPAL"]
    }

    def get_symbols_for_sector(self, sector: str, limit: int = 15) -> List[str]:
        """
        Dynamically filters the Total Market for symbols belonging to a sector.
        Falls back to static map if dynamic filtering fails.
        """
        universe = universe_manager.get_total_market()
        if not universe:
            return self.SECTOR_MAP.get(sector, [])[:limit]

        keywords = self._SECTOR_KEYWORDS.get(sector, [])
        dynamic_symbols = []
        
        # 1. Start with static leaders (highest reliability)
        static_leaders = self.SECTOR_MAP.get(sector, [])
        for sym in static_leaders:
            if sym in universe:
                dynamic_symbols.append(sym)

        # 2. Augment with other symbols from universe that match keywords
        for sym in universe:
            if sym in dynamic_symbols: continue
            if any(kw in sym for kw in keywords):
                dynamic_symbols.append(sym)
            if len(dynamic_symbols) >= limit:
                break
                
        return dynamic_symbols[:limit]

    def get_sector_sentiment(self, macro_score: int, macro_details: List[str], fii_dii_data: Dict = None) -> Dict[str, float]:
        """
        Determines sentiment scores (-1 to 1) for each sector based on macro inputs.
        Compresses scores during expiry week to reduce rollover noise.
        """
        from data.nse_utils import is_expiry_week
        expiry_compression = 0.5 if is_expiry_week() else 1.0
        
        sector_scores = {sector: 0.0 for sector in self.SECTORS}
        
        # 1. Institutional Flow Influence
        if fii_dii_data:
            fii_net = fii_dii_data.get("FII_net_cr", 0)
            if fii_net > 2000:
                sector_scores["BANKING"] += 0.4 * expiry_compression # FIIs love banks
                sector_scores["IT"] += 0.3 * expiry_compression
            elif fii_net < -2000:
                sector_scores["BANKING"] -= 0.5 * expiry_compression
                sector_scores["IT"] -= 0.4 * expiry_compression

        # 2. Crude Oil Effect
        if any("Brent Crude > $95" in d for d in macro_details):
            sector_scores["AUTO"] -= 0.5 * expiry_compression
            sector_scores["ENERGY"] += 0.3 * expiry_compression # Upstream benefit
            sector_scores["FMCG"] -= 0.3 * expiry_compression # Input cost (packaging, transport)
        elif any("Brent Crude > $85" in d for d in macro_details):
            sector_scores["AUTO"] -= 0.2 * expiry_compression
            
        # 3. DXY / USDINR Effect (IT & Pharma benefit from weak INR)
        if any("DXY > 104" in d for d in macro_details):
            sector_scores["IT"] += 0.4 * expiry_compression
            sector_scores["PHARMA"] += 0.3 * expiry_compression
            sector_scores["METAL"] -= 0.3 * expiry_compression # Commodities under pressure
            
        # 4. Interest Rates (Banking sensitivity)
        if any("US 10Y Yield > 4.5" in d for d in macro_details):
            sector_scores["BANKING"] -= 0.4 * expiry_compression
            sector_scores["AUTO"] -= 0.3 * expiry_compression # EMI sensitive
            
        # 5. Global Growth (IT & Metal)
        if any("S&P 500 weak" in d for d in macro_details):
            sector_scores["IT"] -= 0.3 * expiry_compression
            sector_scores["METAL"] -= 0.4 * expiry_compression
            
        # 6. Risk-Off Defensives
        if macro_score >= 7:
            sector_scores["FMCG"] += 0.5 * expiry_compression
            sector_scores["PHARMA"] += 0.4 * expiry_compression
            sector_scores["BANKING"] -= 0.5 * expiry_compression
            sector_scores["AUTO"] -= 0.5 * expiry_compression

        return sector_scores

    def rank_sectors(self, sector_scores: Dict[str, float]) -> List[Dict]:
        """Ranks sectors by score."""
        ranked = []
        for sector, score in sector_scores.items():
            ranked.append({"sector": sector, "score": round(score, 2)})
        return sorted(ranked, key=lambda x: x['score'], reverse=True)

    def get_sector_for_symbol(self, symbol: str) -> str | None:
        """Return the sector name for a given symbol, or None if not in the map."""
        # Check dynamic keywords first
        for sector, keywords in self._SECTOR_KEYWORDS.items():
            if any(kw in symbol for kw in keywords):
                return sector
        # Fallback to static map
        for sector, symbols in self.SECTOR_MAP.items():
            if symbol in symbols:
                return sector
        return None

sector_engine = SectorEngine()
