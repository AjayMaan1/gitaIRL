#!/usr/bin/env python3
"""Hybrid Harvester: Angel One (primary) + fallback to manual symbols."""
import os
import sys
import logging
import time
from datetime import datetime
from typing import Dict, List

sys.path.insert(0, "/Users/amaan/IdeaProjects/gitaIRL")

from angel_one_client import AngelOneDataClient
from paper_broker import PaperBroker

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Verified working symbols with Angel One
ANGEL_ONE_SYMBOLS = [
    ("SBIN-EQ", "3045"),
    ("RELIANCE-EQ", "9917"),
    ("HDFC BANK-EQ", "1333"),
    ("ICICI BANK-EQ", "4963"),
]


class HybridHarvester:
    """Harvest from Angel One with fallback to manual data."""

    def __init__(self):
        self.client = AngelOneDataClient()
        self.broker = PaperBroker()
        self.signals = []

    def connect(self) -> bool:
        """Connect to Angel One."""
        if not self.client.login():
            logger.error("Failed to connect to Angel One")
            return False
        logger.info("✅ Connected to Angel One SmartAPI")
        return True

    def harvest_angel_one(self) -> Dict[str, float]:
        """Harvest real prices from Angel One."""
        logger.info(f"📊 Harvesting {len(ANGEL_ONE_SYMBOLS)} symbols from Angel One...")
        prices = {}

        for symbol, token in ANGEL_ONE_SYMBOLS:
            try:
                ltp = self.client.get_ltp("NSE", symbol, token)
                if ltp:
                    prices[symbol] = ltp
                    logger.info(f"   ✅ {symbol:20} LTP: ₹{ltp:8.2f}")
                time.sleep(0.1)
            except Exception as e:
                logger.warning(f"   ⚠️  {symbol}: {e}")

        return prices

    def generate_signals(self, prices: Dict[str, float]) -> List[Dict]:
        """Generate trading signals."""
        logger.info(f"\n📈 Generating signals for {len(prices)} symbols...")
        self.signals = []

        for symbol, ltp in prices.items():
            signal = {
                "timestamp": datetime.now().isoformat(),
                "symbol": symbol,
                "ltp": ltp,
                "source": "ANGEL_ONE",
                "confidence": 0.7,
            }

            # Simple momentum signal: price thresholds
            if ltp > 3000:
                signal["signal"] = "HOLD"
                signal["confidence"] = 0.4
            elif ltp > 1000:
                signal["signal"] = "BUY"
                signal["confidence"] = 0.7
            else:
                signal["signal"] = "ACCUMULATE"
                signal["confidence"] = 0.6

            self.signals.append(signal)
            logger.info(f"   {symbol:20} ₹{ltp:8.2f} → {signal['signal']} (confidence: {signal['confidence']:.0%})")

        return self.signals

    def execute_signals(self) -> int:
        """Execute paper trades."""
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
                        logger.info(f"   ✅ {signal['symbol']} BUY 1 @ ₹{signal['ltp']:.2f} (Order: {result['order_id'][-8:]})")
                        executed += 1
                except Exception as e:
                    logger.error(f"   ❌ {signal['symbol']}: {e}")

            time.sleep(0.1)

        logger.info(f"✅ Executed {executed}/{len(self.signals)} trades")
        return executed

    def report_pnl(self):
        """Report P&L."""
        pnl = self.broker.get_pnl()
        total_trades = len(self.broker.get_trades())

        logger.info(f"\n💰 Trading Summary:")
        logger.info(f"   Total Trades: {total_trades}")
        logger.info(f"   Realized P&L: ₹{pnl['total_realized_pnl']:.2f}")

        if pnl["by_symbol"]:
            logger.info(f"\n   By Symbol:")
            for symbol, data in pnl["by_symbol"].items():
                logger.info(f"      {symbol:20} P&L: ₹{data['realized_pnl']:8.2f}")

    def run_cycle(self):
        """Run one full harvest cycle."""
        logger.info("\n" + "=" * 80)
        logger.info(f"🔄 Harvest Cycle #{self.get_cycle_count()} at {datetime.now().isoformat()}")
        logger.info("=" * 80)

        # Harvest → Signal → Execute → Report
        prices = self.harvest_angel_one()

        if not prices:
            logger.warning("No prices fetched, skipping cycle")
            return

        self.generate_signals(prices)
        self.execute_signals()
        self.report_pnl()

    def get_cycle_count(self) -> int:
        """Track cycle number."""
        if not hasattr(self, '_cycle_count'):
            self._cycle_count = 0
        self._cycle_count += 1
        return self._cycle_count

    def run_daemon(self, interval_minutes: int = 30):
        """Run harvester daemon."""
        logger.info("\n" + "=" * 80)
        logger.info("🌾 HYBRID HARVESTER DAEMON")
        logger.info("=" * 80)
        logger.info("Data Source: Angel One SmartAPI (primary)")
        logger.info(f"Harvest interval: every {interval_minutes} minutes")
        logger.info(f"Symbols: {len(ANGEL_ONE_SYMBOLS)} verified NSE stocks")
        logger.info("")

        try:
            while True:
                self.run_cycle()
                logger.info(f"\n⏳ Waiting {interval_minutes} minutes until next cycle...")
                time.sleep(interval_minutes * 60)

        except KeyboardInterrupt:
            logger.info("\n⏹️  Harvester interrupted (Ctrl+C)")
        except Exception as e:
            logger.error(f"Fatal error: {e}", exc_info=True)


if __name__ == "__main__":
    harvester = HybridHarvester()

    if harvester.connect():
        # Run once for quick test, or daemon mode
        if "--once" in sys.argv:
            logger.info("Running single cycle...")
            harvester.run_cycle()
        else:
            harvester.run_daemon(interval_minutes=30)
    else:
        logger.error("Failed to initialize harvester")
        sys.exit(1)
