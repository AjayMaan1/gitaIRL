"""Angel One Data Harvester for ZITS - Real market data collection."""
import os
import sys
import logging
import time
from datetime import datetime
from typing import Dict, List

sys.path.insert(0, "/Users/amaan/IdeaProjects/gitaIRL")
sys.path.insert(0, "/Users/amaan/projects/ZITS")

from angel_one_client import AngelOneDataClient
from paper_broker import PaperBroker

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Verified NSE symbols (tokens validated with Angel One)
NSE_VERIFIED_SYMBOLS = [
    ("SBIN-EQ", "3045"),       # ✅ Working
    ("RELIANCE-EQ", "9917"),   # ✅ Working
    ("HDFC BANK-EQ", "1333"),  # ✅ Working
    ("ICICI BANK-EQ", "4963"), # ✅ Working
    # Add more after verifying tokens in Angel One console
]


class AngelOneHarvester:
    """Harvest real market data from Angel One for ZITS signals."""

    def __init__(self):
        self.client = AngelOneDataClient()
        self.broker = PaperBroker()
        self.signals = []

    def connect(self) -> bool:
        """Connect to Angel One."""
        if not self.client.login():
            logger.error("Failed to connect to Angel One")
            return False
        logger.info("✅ Connected to Angel One")
        return True

    def harvest_market_data(self) -> List[Dict]:
        """Harvest LTP and generate signals from Angel One."""
        logger.info(f"📊 Harvesting {len(NSE_VERIFIED_SYMBOLS)} verified symbols from Angel One...")
        self.signals = []

        for symbol, token in NSE_VERIFIED_SYMBOLS:
            try:
                ltp = self.client.get_ltp("NSE", symbol, token)
                if ltp:
                    signal = {
                        "timestamp": datetime.now().isoformat(),
                        "symbol": symbol,
                        "ltp": ltp,
                        "source": "ANGEL_ONE",
                        "confidence": 0.6,
                    }

                    # Simple signal logic: trends based on price levels
                    if ltp > 3000:
                        signal["signal"] = "HOLD"  # High price, lower velocity
                        signal["confidence"] = 0.4
                    elif ltp > 1000:
                        signal["signal"] = "BUY"  # Sweet spot
                        signal["confidence"] = 0.7
                    else:
                        signal["signal"] = "ACCUMULATE"  # Low price, high upside
                        signal["confidence"] = 0.5

                    self.signals.append(signal)
                    logger.info(f"   {symbol:20} LTP: ₹{ltp:8.2f} → {signal['signal']}")

                time.sleep(0.1)  # Rate limiting

            except Exception as e:
                logger.warning(f"   {symbol}: Error - {e}")

        logger.info(f"✅ Harvested {len(self.signals)} signals")
        return self.signals

    def execute_signals(self):
        """Execute paper trades based on signals."""
        logger.info(f"\n💾 Executing {len(self.signals)} signals as paper trades...")
        executed = 0

        for signal in self.signals:
            if signal["signal"] in ["BUY", "ACCUMULATE"]:
                try:
                    result = self.broker.place_order(
                        symbol=signal["symbol"],
                        side="BUY",
                        qty=1,
                        price=signal["ltp"]
                    )
                    if result.get("status") == "PAPER_FILLED":
                        logger.info(f"   ✅ {signal['symbol']}: BUY @ ₹{signal['ltp']:.2f}")
                        executed += 1
                except Exception as e:
                    logger.error(f"   ❌ {signal['symbol']}: {e}")

        logger.info(f"✅ Executed {executed} paper trades")

    def report_pnl(self):
        """Report P&L from all trades."""
        pnl = self.broker.get_pnl()
        logger.info(f"\n💰 Portfolio P&L:")
        logger.info(f"   Total Realized: ₹{pnl['total_realized_pnl']:.2f}")

        for symbol, data in pnl["by_symbol"].items():
            if data["realized_pnl"] != 0:
                logger.info(f"   {symbol:20} P&L: ₹{data['realized_pnl']:.2f}")

    def run_cycle(self):
        """Run one harvest + trade cycle."""
        logger.info("\n" + "=" * 80)
        logger.info(f"🔄 Harvest Cycle at {datetime.now().isoformat()}")
        logger.info("=" * 80)

        # Harvest
        self.harvest_market_data()

        # Execute
        self.execute_signals()

        # Report
        self.report_pnl()

    def run_daemon(self, interval_minutes: int = 30):
        """Run harvester daemon continuously."""
        logger.info("\n" + "=" * 80)
        logger.info("🌾 ANGEL ONE HARVESTER DAEMON")
        logger.info("=" * 80)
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


if __name__ == "__main__":
    harvester = AngelOneHarvester()

    if harvester.connect():
        # Run as daemon (every 30 minutes)
        harvester.run_daemon(interval_minutes=30)
    else:
        logger.error("Failed to start harvester")
        sys.exit(1)
