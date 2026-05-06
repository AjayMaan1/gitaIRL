"""NSE India API Harvester - Reliable market data collection."""
import os
import sys
import logging
import time
import json
from datetime import datetime
from typing import Dict, List, Optional

sys.path.insert(0, "/Users/amaan/IdeaProjects/gitaIRL")

from paper_broker import PaperBroker

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

try:
    from nse import NSE
    NSE_AVAILABLE = True
except ImportError:
    NSE_AVAILABLE = False
    logger.warning("nse library not installed. Run: pip install nse[local]")

import requests


class NSEHarvester:
    """Harvest stock data from NSE India using multiple sources."""

    def __init__(self):
        self.broker = PaperBroker()
        self.signals = []
        self.nse = None

        if NSE_AVAILABLE:
            try:
                self.nse = NSE(download_folder='/tmp', server=False)
                logger.info("✅ NSE India API initialized")
            except Exception as e:
                logger.warning(f"NSE initialization failed: {e}")

    def fetch_from_rest_api(self, symbols: List[str]) -> Dict[str, float]:
        """Fetch data from free REST API (0xramm/Indian-Stock-Market-API)."""
        logger.info(f"📡 Fetching {len(symbols)} symbols from REST API...")
        prices = {}

        base_url = "http://65.0.104.9"

        for symbol in symbols:
            try:
                # Try NSE symbol (default)
                resp = requests.get(f"{base_url}/stock?symbol={symbol}&res=num", timeout=5)

                if resp.status_code == 200:
                    data = resp.json()
                    if data and "ltp" in data:
                        ltp = float(data["ltp"])
                        prices[symbol] = ltp
                        logger.info(f"   {symbol:20} LTP: ₹{ltp:8.2f}")
                    else:
                        logger.debug(f"   {symbol}: No LTP in response")
                else:
                    logger.debug(f"   {symbol}: HTTP {resp.status_code}")

                time.sleep(0.5)  # Rate limiting (3 req/sec)

            except Exception as e:
                logger.warning(f"   {symbol}: {e}")

        return prices

    def fetch_top_gainers(self) -> List[str]:
        """Fetch top gainers/losers list from NSE (if available)."""
        if not self.nse:
            logger.info("NSE API not available, using manual symbol list")
            return [
                "SBIN",
                "RELIANCE",
                "HDFC BANK",
                "ICICI BANK",
                "INFY",
                "TCS",
                "WIPRO",
            ]

        try:
            logger.info("📊 Fetching NSE top gainers...")
            # This would fetch from NSE if available
            # For now, return manual list
            return [
                "SBIN",
                "RELIANCE",
                "HDFC BANK",
                "ICICI BANK",
                "INFY",
                "TCS",
                "WIPRO",
            ]
        except Exception as e:
            logger.warning(f"NSE fetch failed: {e}")
            return []

    def generate_signals(self, prices: Dict[str, float]) -> List[Dict]:
        """Generate trading signals based on prices."""
        logger.info(f"\n📈 Generating signals for {len(prices)} symbols...")
        self.signals = []

        for symbol, ltp in prices.items():
            signal = {
                "timestamp": datetime.now().isoformat(),
                "symbol": symbol,
                "ltp": ltp,
                "source": "NSE_REST_API",
                "confidence": 0.6,
            }

            # Signal logic: price-based
            if ltp > 3000:
                signal["signal"] = "HOLD"
                signal["reason"] = "High price (>3000)"
                signal["confidence"] = 0.4
            elif ltp > 1000:
                signal["signal"] = "BUY"
                signal["reason"] = "Sweet spot (1000-3000)"
                signal["confidence"] = 0.7
            else:
                signal["signal"] = "ACCUMULATE"
                signal["reason"] = "Low price (<1000)"
                signal["confidence"] = 0.6

            self.signals.append(signal)
            logger.info(f"   {symbol:20} ₹{ltp:8.2f} → {signal['signal']}")

        return self.signals

    def execute_signals(self) -> int:
        """Execute paper trades based on signals."""
        logger.info(f"\n💾 Executing {len(self.signals)} signals as paper trades...")
        executed = 0

        for signal in self.signals:
            if signal["signal"] in ["BUY", "ACCUMULATE"]:
                try:
                    # Add -EQ suffix for NSE symbols
                    symbol_with_suffix = f"{signal['symbol']}-EQ" if "-" not in signal['symbol'] else signal['symbol']

                    result = self.broker.place_order(
                        symbol=symbol_with_suffix,
                        side="BUY",
                        qty=1,
                        price=signal["ltp"]
                    )

                    if result.get("status") == "PAPER_FILLED":
                        logger.info(f"   ✅ {signal['symbol']:20} BUY @ ₹{signal['ltp']:.2f}")
                        executed += 1
                    else:
                        logger.warning(f"   ⚠️  {signal['symbol']}: {result.get('message')}")

                except Exception as e:
                    logger.error(f"   ❌ {signal['symbol']}: {e}")

            time.sleep(0.1)

        logger.info(f"✅ Executed {executed}/{len(self.signals)} trades")
        return executed

    def report_pnl(self):
        """Report P&L."""
        pnl = self.broker.get_pnl()
        logger.info(f"\n💰 Portfolio P&L:")
        logger.info(f"   Total Realized: ₹{pnl['total_realized_pnl']:.2f}")

        if pnl["by_symbol"]:
            for symbol, data in pnl["by_symbol"].items():
                logger.info(f"   {symbol:20} P&L: ₹{data['realized_pnl']:8.2f}")
        else:
            logger.info("   (No realized P&L yet)")

    def run_cycle(self):
        """Run one harvest + signal + execute cycle."""
        logger.info("\n" + "=" * 80)
        logger.info(f"🔄 Harvest Cycle at {datetime.now().isoformat()}")
        logger.info("=" * 80)

        # Step 1: Fetch symbols
        symbols = self.fetch_top_gainers()
        logger.info(f"✅ Fetched {len(symbols)} symbols to monitor")

        # Step 2: Fetch prices
        prices = self.fetch_from_rest_api(symbols)

        if not prices:
            logger.warning("No prices fetched, skipping cycle")
            return

        # Step 3: Generate signals
        self.generate_signals(prices)

        # Step 4: Execute trades
        self.execute_signals()

        # Step 5: Report P&L
        self.report_pnl()

    def run_daemon(self, interval_minutes: int = 30):
        """Run harvester continuously."""
        logger.info("\n" + "=" * 80)
        logger.info("🌾 NSE HARVESTER DAEMON")
        logger.info("=" * 80)
        logger.info(f"Data Source: NSE REST API (0xramm)")
        logger.info(f"Harvest interval: every {interval_minutes} minutes")
        logger.info("")

        cycle_count = 0
        try:
            while True:
                cycle_count += 1
                self.run_cycle()

                logger.info(f"\n⏳ Waiting {interval_minutes} minutes until next cycle...")
                time.sleep(interval_minutes * 60)

        except KeyboardInterrupt:
            logger.info("\n⏹️  Harvester interrupted (Ctrl+C)")
        except Exception as e:
            logger.error(f"Fatal error: {e}", exc_info=True)
        finally:
            if self.nse:
                try:
                    self.nse.exit()
                except:
                    pass


if __name__ == "__main__":
    harvester = NSEHarvester()
    harvester.run_daemon(interval_minutes=30)
