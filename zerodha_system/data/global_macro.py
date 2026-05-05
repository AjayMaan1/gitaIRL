import yfinance as yf
import pandas as pd
import logging

logger = logging.getLogger(__name__)

class GlobalMacroFetcher:
    """Fetches global macro data required for Layer 1 Risk Regime filter."""

    # Ticker symbols in Yahoo Finance
    SYMBOLS = {
        "S&P_500": "^GSPC",
        "NASDAQ_100": "^NDX",
        "DXY": "DX-Y.NYB",
        "BRENT_CRUDE": "BZ=F", # Brent Crude Oil Last Day Financ
        "US_10Y_YIELD": "^TNX",
        "GOLD": "GC=F",
        "INDIA_VIX": "^INDIAVIX", # If available, otherwise NSE scraper needed
        "USD_INR": "INR=X"
    }

    def fetch_current_macro_state(self) -> dict:
        """Fetches the latest close price and daily change for macro indicators."""
        state = {}
        for name, ticker_sym in self.SYMBOLS.items():
            try:
                ticker = yf.Ticker(ticker_sym)
                # Fast historical pull of last 2 days to calculate change
                hist = ticker.history(period="5d")
                if len(hist) >= 2:
                    last_close = hist['Close'].iloc[-1]
                    prev_close = hist['Close'].iloc[-2]
                    change_pct = ((last_close - prev_close) / prev_close) * 100
                    state[name] = {
                        "value": round(last_close, 4),
                        "change_pct": round(change_pct, 2)
                    }
                else:
                    logger.warning(f"Not enough data for {name} ({ticker_sym})")
                    state[name] = None
            except Exception as e:
                logger.error(f"Error fetching {name}: {e}")
                state[name] = None
                
        return state

    def get_historical_macro(self, symbol_name: str, period: str = "1y") -> pd.DataFrame:
        """Fetch historical macro data for backtesting."""
        if symbol_name not in self.SYMBOLS:
            raise ValueError(f"Unknown symbol: {symbol_name}")
            
        ticker = yf.Ticker(self.SYMBOLS[symbol_name])
        return ticker.history(period=period)

macro_fetcher = GlobalMacroFetcher()

if __name__ == "__main__":
    print(macro_fetcher.fetch_current_macro_state())
