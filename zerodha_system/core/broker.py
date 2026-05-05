import logging
from kiteconnect import KiteConnect
from .config import settings

logger = logging.getLogger(__name__)

class ZerodhaBroker:
    """Wrapper around KiteConnect for easy access and fail-safes."""

    def __init__(self):
        self.kite = KiteConnect(api_key=settings.KITE_API_KEY)
        if settings.KITE_ACCESS_TOKEN:
            self.kite.set_access_token(settings.KITE_ACCESS_TOKEN)
        else:
            logger.warning("No Kite access token found. Please generate one.")
    
    def get_login_url(self):
        return self.kite.login_url()

    def generate_session(self, request_token: str, api_secret: str):
        try:
            data = self.kite.generate_session(request_token, api_secret=api_secret)
            self.kite.set_access_token(data["access_token"])
            logger.info("Session generated successfully.")
            return data["access_token"]
        except Exception as e:
            logger.error(f"Error generating session: {e}")
            raise e

    def get_profile(self):
        try:
            return self.kite.profile()
        except Exception as e:
            logger.error(f"Error fetching profile: {e}")
            return None

    def get_historical_data(self, instrument_token, from_date, to_date, interval, continuous=False, oi=False):
        """Fetch historical data."""
        try:
            return self.kite.historical_data(
                instrument_token=instrument_token,
                from_date=from_date,
                to_date=to_date,
                interval=interval,
                continuous=continuous,
                oi=oi
            )
        except Exception as e:
            logger.error(f"Error fetching historical data: {e}")
            return []

    # Wrapper methods for orders can be added here
    def place_order(self, variety, exchange, tradingsymbol, transaction_type, quantity, product, order_type, price=None, validity=None, disclosed_quantity=None, trigger_price=None, squareoff=None, stoploss=None, trailing_stoploss=None, tag=None):
        try:
            order_id = self.kite.place_order(
                variety=variety,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                transaction_type=transaction_type,
                quantity=quantity,
                product=product,
                order_type=order_type,
                price=price,
                validity=validity,
                disclosed_quantity=disclosed_quantity,
                trigger_price=trigger_price,
                squareoff=squareoff,
                stoploss=stoploss,
                trailing_stoploss=trailing_stoploss,
                tag=tag
            )
            logger.info(f"Order placed successfully. ID: {order_id}")
            return order_id
        except Exception as e:
            logger.error(f"Error placing order: {e}")
            raise e

broker = ZerodhaBroker()
