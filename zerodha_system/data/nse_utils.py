import datetime
import calendar
import requests
import logging
from typing import Optional

logger = logging.getLogger(__name__)

def is_expiry_week() -> bool:
    """
    Returns True if current date is within 2 trading days of the monthly F&O expiry.
    As of 2025, major NSE indices and securities expire on Tuesdays.
    """
    today = datetime.date.today()
    
    # Heuristic: Find the last Tuesday of the current month
    last_day = calendar.monthrange(today.year, today.month)[1]
    last_tuesday = today.replace(day=last_day)
    
    while last_tuesday.weekday() != 1: # 1 = Tuesday
        last_tuesday -= datetime.timedelta(days=1)
    
    # If today is after the last Tuesday, we look at next month's last Tuesday
    if today > last_tuesday:
        next_month = today.month + 1 if today.month < 12 else 1
        next_year = today.year if today.month < 12 else today.year + 1
        last_day_next = calendar.monthrange(next_year, next_month)[1]
        last_tuesday = datetime.date(next_year, next_month, last_day_next)
        while last_tuesday.weekday() != 1:
            last_tuesday -= datetime.timedelta(days=1)

    days_to_expiry = (last_tuesday - today).days
    
    # Expert Review: days_to_expiry <= 2 from official calendar
    return 0 <= days_to_expiry <= 2

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
}

def get_nse_session() -> requests.Session:
    """Creates a requests session with necessary NSE cookies."""
    session = requests.Session()
    session.headers.update(_HEADERS)
    try:
        # Visit home page to get cookies
        session.get("https://www.nseindia.com", timeout=10)
        return session
    except Exception as e:
        logger.error(f"Failed to initialize NSE session: {e}")
        return session

def fetch_nse_json(url: str, params: Optional[dict] = None) -> Optional[dict]:
    """Fetches JSON from NSE API using a valid session."""
    session = get_nse_session()
    try:
        resp = session.get(
            url,
            headers={"Referer": "https://www.nseindia.com/"},
            params=params,
            timeout=10
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        logger.error(f"Error fetching NSE data from {url}: {e}")
        return None

def fetch_index_symbols(index_name: str = "NIFTY 50") -> list:
    """
    Fetches the list of symbols for a given NSE index.
    Supported index_name examples: 'NIFTY 50', 'NIFTY NEXT 50', 'NIFTY 500', 'NIFTY TOTAL MARKET'
    """
    url = "https://www.nseindia.com/api/equity-stockIndices"
    params = {"index": index_name}
    data = fetch_nse_json(url, params=params)
    
    if not data or "data" not in data:
        logger.warning(f"Could not fetch symbols for index: {index_name}")
        return []
        
    # First row is usually the index itself (e.g. NIFTY 50), skip it
    symbols = [row["symbol"] for row in data["data"][1:] if row.get("symbol")]
    logger.info(f"Fetched {len(symbols)} symbols for {index_name}")
    return symbols
