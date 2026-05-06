#!/usr/bin/env python3
"""Bridge test: Angel One data → ZITS harvester."""
import os
import sys
import json
import time
from datetime import datetime

# Add paths
sys.path.insert(0, "/Users/amaan/IdeaProjects/gitaIRL")
sys.path.insert(0, "/Users/amaan/projects/ZITS")

from angel_one_client import AngelOneDataClient
from paper_broker import PaperBroker, OrderSide

print("=" * 60)
print("Bridge Test: Angel One → Paper Broker → ZITS")
print("=" * 60)
print()

# Step 1: Connect to Angel One
print("1️⃣  Connecting to Angel One SmartAPI...")
client = AngelOneDataClient()
if not client.login():
    print("❌ Failed to connect to Angel One")
    sys.exit(1)

print("✅ Connected to Angel One")
print()

# Step 2: Fetch real market data
print("2️⃣  Fetching real market data (NSE Top 5)...")
symbols = [
    ("SBIN-EQ", "3045"),
    ("TCS-EQ", "3047"),
    ("RELIANCE-EQ", "9917"),
    ("INFY-EQ", "408"),
    ("WIPRO-EQ", "9983"),
]

market_data = {}
for symbol, token in symbols:
    ltp = client.get_ltp("NSE", symbol, token)
    if ltp:
        market_data[symbol] = ltp
        print(f"   {symbol:15} LTP: ₹{ltp:.2f}")
    time.sleep(0.2)

print(f"\n✅ Fetched {len(market_data)} symbols")
print()

# Step 3: Generate trading signals (simple: buy if LTP > 1000)
print("3️⃣  Generating trading signals (simple: LTP > 1000 → BUY)...")
signals = []
for symbol, ltp in market_data.items():
    if ltp > 1000:
        signals.append({
            "symbol": symbol,
            "ltp": ltp,
            "signal": "BUY",
            "confidence": 0.7,
            "reason": "LTP > 1000"
        })
        print(f"   {symbol:15} → BUY (LTP: ₹{ltp:.2f})")
    else:
        print(f"   {symbol:15} → HOLD (LTP: ₹{ltp:.2f})")

print(f"\n✅ Generated {len(signals)} BUY signals")
print()

# Step 4: Execute paper trades based on signals
print("4️⃣  Executing paper trades based on signals...")
broker = PaperBroker()
trades_executed = []

for signal in signals:
    symbol = signal["symbol"]
    ltp = signal["ltp"]

    # Buy at LTP
    result = broker.place_order(
        symbol=symbol,
        side=OrderSide.BUY.value,
        qty=1,
        price=ltp,
        order_type="LIMIT"
    )

    if result.get("status") == "PAPER_FILLED":
        trades_executed.append(result)
        print(f"   ✅ {symbol}: BUY 1 @ ₹{ltp:.2f} (Order: {result['order_id']})")
    else:
        print(f"   ❌ {symbol}: Failed - {result.get('message')}")

print(f"\n✅ Executed {len(trades_executed)} paper trades")
print()

# Step 5: Simulate exit (sell at +1% profit)
print("5️⃣  Simulating exit trades (+1% profit target)...")
exits = []

for signal in signals:
    symbol = signal["symbol"]
    entry_price = signal["ltp"]
    exit_price = entry_price * 1.01  # 1% profit

    result = broker.place_order(
        symbol=symbol,
        side=OrderSide.SELL.value,
        qty=1,
        price=exit_price,
        order_type="LIMIT"
    )

    if result.get("status") == "PAPER_FILLED":
        exits.append(result)
        profit = exit_price - entry_price
        print(f"   ✅ {symbol}: SELL 1 @ ₹{exit_price:.2f} (+₹{profit:.2f})")

print(f"\n✅ Executed {len(exits)} exit trades")
print()

# Step 6: Calculate P&L
print("6️⃣  Calculating P&L...")
pnl_data = broker.get_pnl()

print(f"\n   Total Realized P&L: ₹{pnl_data['total_realized_pnl']:.2f}")
print(f"\n   By Symbol:")
for symbol, pnl in pnl_data["by_symbol"].items():
    print(f"   {symbol:15}")
    print(f"      Buy:  {pnl['buy_qty']} @ ₹{pnl['buy_value']/pnl['buy_qty']:.2f}")
    print(f"      Sell: {pnl['sell_qty']} @ ₹{pnl['sell_value']/pnl['sell_qty']:.2f}")
    print(f"      P&L:  ₹{pnl['realized_pnl']:.2f}")

print()

# Step 7: Verify trades in database
print("7️⃣  Verifying trades in SQLite...")
trades = broker.get_trades(limit=20)
print(f"\n   Total trades in DB: {len(trades)}")
print(f"   Recent trades:")
for i, trade in enumerate(trades[:5], 1):
    print(f"   {i}. {trade['symbol']:15} {trade['side']:4} {trade['qty']} @ ₹{trade['price']:.2f}")

print()

# Final Summary
print("=" * 60)
print("✅ END-TO-END BRIDGE TEST COMPLETE")
print("=" * 60)
print()
print("Summary:")
print(f"  📊 Symbols fetched from Angel One: {len(market_data)}")
print(f"  📈 Trading signals generated: {len(signals)}")
print(f"  💾 Paper trades executed: {len(trades_executed) + len(exits)}")
print(f"  💰 Total P&L: ₹{pnl_data['total_realized_pnl']:.2f}")
print()
print("Next: This flow can be automated in ZITS harvester daemon")
print("      See ~/projects/ZITS/scripts/harvester_daemon.py")
print()
