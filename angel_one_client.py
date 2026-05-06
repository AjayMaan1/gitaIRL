"""Angel One SmartAPI data client - read-only data, no live orders."""
import os
import pyotp
from datetime import datetime
from typing import Optional, Dict, Any
from SmartApi import SmartConnect
from logzero import logger
from dotenv import load_dotenv

load_dotenv()


class AngelOneDataClient:
    """Connects to Angel One SmartAPI for market data only."""

    def __init__(self):
        self.api_key = os.getenv("ANGEL_API_KEY")
        self.client_code = os.getenv("ANGEL_CLIENT_CODE")
        self.password = os.getenv("ANGEL_PASSWORD")
        self.totp_secret = os.getenv("ANGEL_TOTP_SECRET")
        self.conn = None
        self.authenticated = False

    def login(self) -> bool:
        """Authenticate with Angel One SmartAPI."""
        if not all([self.api_key, self.client_code, self.password, self.totp_secret]):
            logger.error("Missing Angel One credentials in .env")
            return False

        try:
            self.conn = SmartConnect(api_key=self.api_key)
            totp = pyotp.TOTP(self.totp_secret).now()
            session = self.conn.generateSession(self.client_code, self.password, totp)

            if session and session.get("status"):
                logger.info(f"Angel One login successful: {self.client_code}")
                self.authenticated = True
                return True
            else:
                logger.error(f"Angel One login failed: {session}")
                return False
        except Exception as e:
            logger.error(f"Angel One login error: {e}")
            return False

    def get_ltp(self, exchange: str, symbol: str, token: str) -> Optional[float]:
        """Fetch Last Traded Price."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.ltpData(exchange=exchange, tradingsymbol=symbol, symboltoken=token)
            if data and data.get("status"):
                ltp = float(data["data"]["ltp"])
                logger.info(f"{symbol}: LTP = {ltp}")
                return ltp
            else:
                logger.warning(f"LTP fetch failed for {symbol}: {data}")
                return None
        except Exception as e:
            logger.error(f"LTP error for {symbol}: {e}")
            return None

    def get_candles(
        self,
        exchange: str,
        symbol: str,
        token: str,
        interval: str,
        from_date: str,
        to_date: str
    ) -> Optional[list]:
        """
        Fetch historical candle data.

        interval: ONE_MINUTE, FIVE_MINUTE, FIFTEEN_MINUTE, THIRTY_MINUTE, HOURLY, DAILY
        from_date/to_date format: "2026-05-01 09:15"
        """
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            params = {
                "exchange": exchange,
                "symboltoken": token,
                "interval": interval,
                "fromdate": from_date,
                "todate": to_date
            }
            data = self.conn.getCandleData(params)
            if data and data.get("status"):
                candles = data.get("data", [])
                logger.info(f"Fetched {len(candles)} candles for {symbol}")
                return candles
            else:
                logger.warning(f"Candle fetch failed: {data}")
                return None
        except Exception as e:
            logger.error(f"Candle error: {e}")
            return None

    def get_profile(self) -> Optional[Dict[str, Any]]:
        """Fetch user profile and account info."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            profile = self.conn.getProfile()
            if profile and profile.get("status"):
                logger.info(f"Profile: {profile['data']}")
                return profile.get("data")
            else:
                logger.warning(f"Profile fetch failed: {profile}")
                return None
        except Exception as e:
            logger.error(f"Profile error: {e}")
            return None

    def get_quote(self, exchange: str, symbol: str, token: str) -> Optional[Dict[str, Any]]:
        """Fetch detailed quote data (LTP, high, low, volume, etc.)."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.ltpData(exchange=exchange, tradingsymbol=symbol, symboltoken=token)
            if data and data.get("status"):
                quote = data.get("data", {})
                return {
                    "symbol": symbol,
                    "ltp": float(quote.get("ltp", 0)),
                    "open": float(quote.get("open", 0)),
                    "high": float(quote.get("high", 0)),
                    "low": float(quote.get("low", 0)),
                    "close": float(quote.get("close", 0)),
                    "volume": int(quote.get("volume", 0)),
                    "oi": int(quote.get("oi", 0)),
                }
            return None
        except Exception as e:
            logger.error(f"Quote error for {symbol}: {e}")
            return None

    def get_option_chain(
        self,
        exchange: str,
        token: str,
        strike_range: int = 100
    ) -> Optional[list]:
        """
        Fetch option chain data for derivatives analysis.

        Args:
            exchange: NSE or NFO
            token: Symbol token
            strike_range: Strike range in points
        """
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            params = {
                "exchange": exchange,
                "symboltoken": token,
                "strikeprice": 0,
            }
            data = self.conn.getOptionChain(params)
            if data and data.get("status"):
                options = data.get("data", [])
                logger.info(f"Fetched {len(options)} option chain records")
                return options
            return None
        except Exception as e:
            logger.warning(f"Option chain error: {e}")
            return None

    def get_market_depth(
        self,
        exchange: str,
        symbol: str,
        token: str
    ) -> Optional[Dict[str, Any]]:
        """
        Fetch market depth (bid-ask spread, order book).
        Shows liquidity and sentiment.
        """
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.ltpData(exchange=exchange, tradingsymbol=symbol, symboltoken=token)
            if data and data.get("status"):
                depth = data.get("data", {})
                return {
                    "symbol": symbol,
                    "bid": {
                        "price": float(depth.get("bidprice", 0)),
                        "volume": int(depth.get("bidvolume", 0)),
                    },
                    "ask": {
                        "price": float(depth.get("askprice", 0)),
                        "volume": int(depth.get("askvolume", 0)),
                    },
                    "spread": float(depth.get("askprice", 0)) - float(depth.get("bidprice", 0)),
                }
            return None
        except Exception as e:
            logger.error(f"Depth error for {symbol}: {e}")
            return None

    def get_holdings(self) -> Optional[list]:
        """Fetch user holdings (portfolio positions)."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.getHolding()
            if data and data.get("status"):
                holdings = data.get("data", [])
                logger.info(f"Fetched {len(holdings)} holdings")
                return holdings
            return None
        except Exception as e:
            logger.warning(f"Holdings fetch error: {e}")
            return None

    def get_positions(self) -> Optional[list]:
        """Fetch current positions (intraday + multi-day)."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.getPosition()
            if data and data.get("status"):
                positions = data.get("data", [])
                logger.info(f"Fetched {len(positions)} positions")
                return positions
            return None
        except Exception as e:
            logger.warning(f"Positions fetch error: {e}")
            return None

    def get_orders(self) -> Optional[list]:
        """Fetch all orders (placed, pending, completed)."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.orderBook()
            if data and data.get("status"):
                orders = data.get("data", [])
                logger.info(f"Fetched {len(orders)} orders")
                return orders
            return None
        except Exception as e:
            logger.warning(f"Orders fetch error: {e}")
            return None

    def get_trades(self) -> Optional[list]:
        """Fetch all executed trades."""
        if not self.authenticated:
            logger.warning("Not authenticated. Call login() first.")
            return None

        try:
            data = self.conn.tradeBook()
            if data and data.get("status"):
                trades = data.get("data", [])
                logger.info(f"Fetched {len(trades)} trades")
                return trades
            return None
        except Exception as e:
            logger.warning(f"Trades fetch error: {e}")
            return None


if __name__ == "__main__":
    client = AngelOneDataClient()

    if client.login():
        # Example: Fetch SBIN-EQ LTP
        # Token mapping varies; this is example only
        ltp = client.get_ltp("NSE", "SBIN-EQ", "3045")

        # Example: Fetch 5-min candles for today
        candles = client.get_candles(
            exchange="NSE",
            symbol="SBIN-EQ",
            token="3045",
            interval="FIVE_MINUTE",
            from_date="2026-05-01 09:15",
            to_date="2026-05-01 15:30"
        )

        # Fetch profile
        profile = client.get_profile()
    else:
        logger.error("Failed to authenticate with Angel One")
