import os
import pandas as pd
import yfinance as yf
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class DataFetcher:
    """Downloads and caches OHLCV data as Parquet files."""
    
    def __init__(self, cache_dir: str = "data/cache"):
        self.cache_dir = cache_dir
        if not os.path.exists(self.cache_dir):
            os.makedirs(self.cache_dir)

    def _get_cache_path(self, symbol: str, interval: str) -> str:
        return os.path.join(self.cache_dir, f"{symbol}_{interval}.parquet")

    def fetch_data(self, symbol: str, interval: str = "1d", force_refresh: bool = False) -> pd.DataFrame:
        """
        Fetches historical data for a symbol.
        Defaults to 2 years of daily data.
        """
        cache_path = self._get_cache_path(symbol, interval)
        
        # Check cache validity (max 7 days old)
        if not force_refresh and os.path.exists(cache_path):
            file_age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_path))
            if file_age.days < 7:
                logger.info(f"Loading {symbol} from cache.")
                return pd.read_parquet(cache_path)

        logger.info(f"Fetching {symbol} from Yahoo Finance...")
        # Adjust symbol for NSE if needed
        yf_sym = f"{symbol}.NS" if not symbol.endswith(".NS") else symbol
        
        try:
            # For backtesting, we typically need a long history
            period = "2y" if interval == "1d" else "60d"
            df = yf.download(yf_sym, period=period, interval=interval)
            
            if df.empty:
                logger.warning(f"No data found for {symbol}")
                return pd.DataFrame()
            
            # Flatten MultiIndex if present (yfinance >= 0.2.0)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            
            # Ensure column names are lowercase for Backtrader
            df.columns = [col.lower() for col in df.columns]
            
            # Save to cache
            df.to_parquet(cache_path)
            return df
        except Exception as e:
            logger.error(f"Failed to fetch data for {symbol}: {e}")
            return pd.DataFrame()

data_fetcher = DataFetcher()
