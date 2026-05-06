#!/usr/bin/env python3
"""
Test script: Fire tournament manually with sample data.
Use this to see trades being generated in real-time.
"""
import sys
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

from tournament_trigger import tournament_trigger
from core.database import SessionLocal
from core.models import IdeaTrade, IdeaScoreboard

# Sample market data
test_symbols = ["RELIANCE", "INFY", "TCS", "ICICIBANK"]
features = {
    "RELIANCE": {"close": 2750.0, "volume": 1000000, "oi": 5000},
    "INFY": {"close": 3100.0, "volume": 500000, "oi": 3000},
    "TCS": {"close": 3850.0, "volume": 200000, "oi": 1500},
    "ICICIBANK": {"close": 980.0, "volume": 800000, "oi": 4000},
}

print("═" * 80)
print("               🎯 TOURNAMENT FIRING TEST")
print("═" * 80)
print("")
print(f"Symbols: {test_symbols}")
print(f"Regime: RISK_ON")
print("")

# Fire tournament
results = tournament_trigger.fire_if_signals("RISK_ON", features)

print("")
print("═" * 80)
print("               ✅ TOURNAMENT FIRED - CHECKING DATABASE")
print("═" * 80)
print("")

# Check results
session = SessionLocal()
try:
    idea_trades = session.query(IdeaTrade).order_by(IdeaTrade.id.desc()).limit(10).all()
    
    print(f"Total idea trades in DB: {session.query(IdeaTrade).count()}")
    print(f"Total scoreboard entries: {session.query(IdeaScoreboard).count()}")
    print("")
    
    if idea_trades:
        print("Recent Virtual Trades:")
        print("─" * 80)
        for trade in idea_trades:
            print(f"  • {trade.symbol:12} | Candidate {trade.candidate_id:3} | Status: {trade.status:6} | "
                  f"Entry: ₹{trade.entry_price:8.2f} | PnL: {trade.pnl_pct}")
    else:
        print("⚠️  No trades found (candidates may not be active in tournament)")
    
    print("")
    scoreboard = session.query(IdeaScoreboard).order_by(IdeaScoreboard.normalized_score.desc()).limit(5).all()
    if scoreboard:
        print("Top Tournament Candidates:")
        print("─" * 80)
        for sb in scoreboard:
            print(f"  • Candidate {sb.candidate_id:3} | Score: {sb.normalized_score:5.1f} | "
                  f"Status: {sb.status:8} | Trades: {sb.total_trades} | Win%: {sb.win_rate}")
    
finally:
    session.close()

print("")
print("✅ Test complete. Dashboard: http://localhost:8000")
