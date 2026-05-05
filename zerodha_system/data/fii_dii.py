import requests
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
}

class FIIDIIDataFetcher:
    """Fetches FII and DII cash market flow data from NSE."""

    def fetch_latest_flows(self) -> dict:
        """
        Fetches the latest provisional FII/DII data from NSE.
        Returns dict with FII_net_cr and DII_net_cr in Crores, or None on failure.
        """
        result = self._fetch_from_nse_api()
        if result:
            return result
        logger.warning("NSE API failed, trying static CSV fallback")
        return self._fetch_from_nse_csv()

    def _fetch_from_nse_api(self) -> dict:
        try:
            session = requests.Session()
            session.headers.update(_HEADERS)
            # Plant cookies — NSE rejects direct API calls without a prior visit
            session.get("https://www.nseindia.com", timeout=10)
            resp = session.get(
                "https://www.nseindia.com/api/fiidiiTradeReact",
                headers={"Referer": "https://www.nseindia.com/"},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()

            fii_net = dii_net = None
            trade_date = datetime.now().strftime("%Y-%m-%d")
            for entry in data:
                cat = entry.get("category", "").upper()
                net = float(entry.get("netValue", 0) or 0)
                date_str = entry.get("date", "")
                if date_str:
                    try:
                        trade_date = datetime.strptime(date_str, "%d-%b-%Y").strftime("%Y-%m-%d")
                    except ValueError:
                        pass
                if "FII" in cat:
                    fii_net = net
                elif "DII" in cat:
                    dii_net = net

            if fii_net is None or dii_net is None:
                logger.warning("Could not parse FII/DII values from NSE API response")
                return None

            logger.info(f"FII/DII fetched from NSE API: FII={fii_net}, DII={dii_net}")
            return {"date": trade_date, "FII_net_cr": fii_net, "DII_net_cr": dii_net}
        except Exception as e:
            logger.error(f"NSE API fetch failed: {e}")
            return None

    def _fetch_from_nse_csv(self) -> dict:
        try:
            resp = requests.get(
                "https://archives.nseindia.com/content/fo/fii_dii_activity_NSE.csv",
                headers=_HEADERS,
                timeout=10,
            )
            resp.raise_for_status()
            lines = [l.strip() for l in resp.text.strip().splitlines() if l.strip()]
            # Last non-empty row is the most recent date
            last = lines[-1].split(",")
            # CSV columns: Date, FII Buy, FII Sell, FII Net, DII Buy, DII Sell, DII Net
            if len(last) < 7:
                logger.warning("Unexpected CSV format from NSE archive")
                return None
            trade_date = last[0].strip()
            fii_net = float(last[3].replace(",", "").strip())
            dii_net = float(last[6].replace(",", "").strip())
            logger.info(f"FII/DII fetched from NSE CSV: FII={fii_net}, DII={dii_net}")
            return {"date": trade_date, "FII_net_cr": fii_net, "DII_net_cr": dii_net}
        except Exception as e:
            logger.error(f"NSE CSV fallback failed: {e}")
            return None


fii_dii_fetcher = FIIDIIDataFetcher()
