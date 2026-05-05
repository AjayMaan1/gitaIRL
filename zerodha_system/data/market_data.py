import logging
import pandas as pd
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from core.broker import broker

logger = logging.getLogger(__name__)

class MarketDataFetcher:
    def __init__(self):
        self.broker = broker
        self.instruments_cache = []

    def get_instruments(self, exchange: str = "NSE") -> List[Dict]:
        """Fetch all instruments for an exchange and cache them."""
        if not self.instruments_cache:
            try:
                self.instruments_cache = self.broker.kite.instruments(exchange)
                logger.info(f"Fetched {len(self.instruments_cache)} instruments from {exchange}.")
            except Exception as e:
                logger.error(f"Error fetching instruments: {e}")
                return []
        
        # Filter for the requested exchange if cached items include multiple
        return [inst for inst in self.instruments_cache if inst['exchange'] == exchange]

    def get_instrument_token(self, tradingsymbol: str, exchange: str = "NSE") -> Optional[int]:
        """Resolve tradingsymbol to instrument token."""
        instruments = self.get_instruments(exchange)
        for inst in instruments:
            if inst['tradingsymbol'] == tradingsymbol:
                return inst['instrument_token']
        logger.warning(f"Instrument token not found for {tradingsymbol}")
        return None

    def fetch_historical_data(
        self, 
        tradingsymbol: str, 
        exchange: str, 
        from_date: datetime, 
        to_date: datetime, 
        interval: str,
        continuous: bool = False,
        oi: bool = False
    ) -> pd.DataFrame:
        """
        Fetch historical data and return as a Pandas DataFrame.
        """
        token = self.get_instrument_token(tradingsymbol, exchange)
        if not token:
            return pd.DataFrame()

        data = self.broker.get_historical_data(
            instrument_token=token,
            from_date=from_date,
            to_date=to_date,
            interval=interval,
            continuous=continuous,
            oi=oi
        )

        if not data:
            return pd.DataFrame()

        df = pd.DataFrame(data)
        df['date'] = pd.to_datetime(df['date'])
        df.set_index('date', inplace=True)
        return df

market_data = MarketDataFetcher()
