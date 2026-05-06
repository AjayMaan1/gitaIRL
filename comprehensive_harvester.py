#!/usr/bin/env python3
"""Comprehensive harvester: Uses all Angel One SmartAPI data for advanced signals."""
import os
import sys
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from collections import defaultdict

sys.path.insert(0, "/Users/amaan/IdeaProjects/gitaIRL")

from angel_one_client import AngelOneDataClient
from paper_broker import PaperBroker

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Verified working symbols
HARVEST_SYMBOLS = [
    ("SBIN-EQ", "3045"),
    ("RELIANCE-EQ", "9917"),
    ("HDFC BANK-EQ", "1333"),
    ("ICICI BANK-EQ", "4963"),
]


class ComprehensiveHarvester:
    """Harvest comprehensive market data from Angel One for advanced signal generation."""

    def __init__(self):
        self.client = AngelOneDataClient()
        self.broker = PaperBroker()
        self.signals = []
        self.market_data = {}

    def connect(self) -> bool:
        """Connect to Angel One."""
        if not self.client.login():
            logger.error("Failed to connect to Angel One")
            return False
        logger.info("✅ Connected to Angel One SmartAPI")
        return True

    def harvest_comprehensive_data(self) -> Dict[str, Dict]:
        """Harvest all available data from Angel One."""
        logger.info(f"\n📊 Harvesting comprehensive data for {len(HARVEST_SYMBOLS)} symbols...")
        self.market_data = {}

        for symbol, token in HARVEST_SYMBOLS:
            try:
                data = {}

                # 1. LTP + Basic Quote
                quote = self.client.get_quote("NSE", symbol, token)
                if quote:
                    data["quote"] = quote
                    logger.info(f"   ✅ {symbol:20} Quote: LTP=₹{quote['ltp']:.2f}, Vol={quote['volume']}")

                # 2. Market Depth (Bid-Ask)
                depth = self.client.get_market_depth("NSE", symbol, token)
                if depth:
                    data["depth"] = depth
                    logger.debug(f"      Bid: ₹{depth['bid']['price']:.2f} | Ask: ₹{depth['ask']['price']:.2f} | Spread: ₹{depth['spread']:.2f}")

                # 3. Candles (for technical analysis)
                candles = self.client.get_candles(
                    exchange="NSE",
                    symbol=symbol,
                    token=token,
                    interval="FIVE_MINUTE",
                    from_date=(datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
                    to_date=datetime.now().strftime("%Y-%m-%d %H:%M")
                )
                if candles:
                    data["candles"] = candles
                    logger.debug(f"      Fetched {len(candles)} 5-min candles")

                self.market_data[symbol] = data
                time.sleep(0.1)

            except Exception as e:
                logger.warning(f"   ⚠️  {symbol}: {e}")

        logger.info(f"✅ Harvested {len(self.market_data)} symbols with comprehensive data")
        return self.market_data

    def analyze_technicals(self, symbol: str, data: Dict) -> Dict:
        """Analyze technical indicators from candlestick data."""
        analysis = {
            "symbol": symbol,
            "indicators": {},
        }

        if "candles" not in data or not data["candles"]:
            return analysis

        candles = data["candles"]
        if not candles:
            return analysis

        # Extract closes (handle both dict and list formats)
        closes = []
        for c in candles:
            try:
                if isinstance(c, dict):
                    close = float(c.get("close", 0))
                elif isinstance(c, (list, tuple)) and len(c) > 3:
                    close = float(c[3])  # Candle format: [open, high, low, close]
                else:
                    continue
                closes.append(close)
            except (ValueError, TypeError):
                continue

        if not closes:
            return analysis

        # SMA (Simple Moving Average)
        if len(closes) >= 5:
            sma_5 = sum(closes[-5:]) / 5
            analysis["indicators"]["sma_5"] = sma_5

        if len(closes) > 1:
            sma_all = sum(closes) / len(closes)
            analysis["indicators"]["sma_all"] = sma_all

        # Momentum (simplified)
        if len(closes) > 1:
            ups = sum(1 for i in range(1, len(closes)) if closes[i] > closes[i-1])
            downs = len(closes) - 1 - ups
            momentum = (ups - downs) / (ups + downs) if (ups + downs) > 0 else 0
            analysis["indicators"]["momentum"] = momentum

        # Volatility
        if len(closes) > 1:
            avg = sum(closes) / len(closes)
            variance = sum((c - avg) ** 2 for c in closes) / len(closes)
            volatility = variance ** 0.5
            analysis["indicators"]["volatility"] = volatility

        return analysis

    def generate_advanced_signals(self) -> List[Dict]:
        """Generate signals using comprehensive data."""
        logger.info(f"\n📈 Generating advanced signals for {len(self.market_data)} symbols...")
        self.signals = []

        for symbol, data in self.market_data.items():
            if "quote" not in data:
                continue

            quote = data["quote"]
            ltp = quote["ltp"]

            # Technical analysis
            tech = self.analyze_technicals(symbol, data)

            signal = {
                "timestamp": datetime.now().isoformat(),
                "symbol": symbol,
                "ltp": ltp,
                "source": "ANGEL_ONE_COMPREHENSIVE",
                "confidence": 0.5,
                "reasons": [],
            }

            # Multi-factor signal generation
            confidence_score = 0

            # Factor 1: Price level
            if ltp > 3000:
                signal["reasons"].append("High price (>3000)")
            elif ltp > 1000:
                signal["reasons"].append("Sweet spot (1000-3000)")
                confidence_score += 0.2
            else:
                signal["reasons"].append("Low price (<1000)")
                confidence_score += 0.15

            # Factor 2: Volume
            volume = quote.get("volume", 0)
            if volume > 1000000:
                signal["reasons"].append(f"High volume ({volume/1e6:.1f}M)")
                confidence_score += 0.15
            elif volume > 100000:
                signal["reasons"].append(f"Good volume ({volume/1e3:.0f}K)")
                confidence_score += 0.1

            # Factor 3: Technical indicators
            if tech.get("indicators"):
                indicators = tech["indicators"]

                # Momentum
                momentum = indicators.get("momentum", 0)
                if momentum > 0.3:
                    signal["reasons"].append("Positive momentum")
                    confidence_score += 0.2
                elif momentum < -0.3:
                    signal["reasons"].append("Negative momentum")
                    confidence_score -= 0.1

                # Volatility
                volatility = indicators.get("volatility", 0)
                if volatility > 50:
                    signal["reasons"].append("High volatility")
                    confidence_score += 0.1

            # Factor 4: Bid-Ask Spread
            if "depth" in data:
                spread = data["depth"]["spread"]
                if spread < 1:
                    signal["reasons"].append("Tight spread (liquid)")
                    confidence_score += 0.1
                else:
                    signal["reasons"].append(f"Wide spread (₹{spread:.2f})")

            # Determine signal type
            signal["confidence"] = max(0, min(1, 0.5 + confidence_score))

            if signal["confidence"] > 0.7:
                signal["signal"] = "BUY"
            elif signal["confidence"] > 0.5:
                signal["signal"] = "ACCUMULATE"
            else:
                signal["signal"] = "HOLD"

            self.signals.append(signal)

            logger.info(f"   {symbol:20} ₹{ltp:8.2f} → {signal['signal']:10} (confidence: {signal['confidence']:.0%})")
            for reason in signal["reasons"]:
                logger.debug(f"      • {reason}")

        return self.signals

    def execute_signals(self) -> int:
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
                        logger.info(f"   ✅ {signal['symbol']} BUY 1 @ ₹{signal['ltp']:.2f}")
                        executed += 1
                except Exception as e:
                    logger.error(f"   ❌ {signal['symbol']}: {e}")

            time.sleep(0.1)

        logger.info(f"✅ Executed {executed}/{len(self.signals)} trades")
        return executed

    def report_pnl(self):
        """Report P&L and portfolio status."""
        pnl = self.broker.get_pnl()
        total_trades = len(self.broker.get_trades())

        logger.info(f"\n💰 Portfolio Summary:")
        logger.info(f"   Total Trades: {total_trades}")
        logger.info(f"   Realized P&L: ₹{pnl['total_realized_pnl']:.2f}")

        if pnl["by_symbol"]:
            logger.info(f"\n   By Symbol:")
            for symbol, data in pnl["by_symbol"].items():
                logger.info(f"      {symbol:20} P&L: ₹{data['realized_pnl']:8.2f}")

    def run_cycle(self):
        """Run one complete harvest cycle."""
        logger.info("\n" + "=" * 80)
        logger.info(f"🔄 Comprehensive Harvest Cycle at {datetime.now().isoformat()}")
        logger.info("=" * 80)

        # Harvest
        self.harvest_comprehensive_data()

        # Analyze
        self.generate_advanced_signals()

        # Execute
        self.execute_signals()

        # Report
        self.report_pnl()

    def get_cycle_count(self) -> int:
        """Track cycle number."""
        if not hasattr(self, '_cycle_count'):
            self._cycle_count = 0
        self._cycle_count += 1
        return self._cycle_count

    def run_daemon(self, interval_minutes: int = 30):
        """Run harvester continuously."""
        logger.info("\n" + "=" * 80)
        logger.info("🌾 COMPREHENSIVE HARVESTER DAEMON")
        logger.info("=" * 80)
        logger.info("Data Source: Angel One SmartAPI (Full Market Data)")
        logger.info(f"Harvest interval: every {interval_minutes} minutes")
        logger.info(f"Symbols: {len(HARVEST_SYMBOLS)} verified NSE stocks")
        logger.info("\nData Points:")
        logger.info("  • Real-time LTP")
        logger.info("  • Volume & OI")
        logger.info("  • Technical indicators (SMA, momentum, volatility)")
        logger.info("  • Market depth (bid-ask)")
        logger.info("  • 1-hour candle history")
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
    harvester = ComprehensiveHarvester()

    if harvester.connect():
        if "--once" in sys.argv:
            logger.info("Running single cycle...")
            harvester.run_cycle()
        else:
            harvester.run_daemon(interval_minutes=30)
    else:
        logger.error("Failed to initialize harvester")
        sys.exit(1)
