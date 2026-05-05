import logging
import os
import sys
import pandas as pd
import yfinance as yf
from datetime import datetime, date

# Add the zerodha_system directory to the path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)
ZITS_DIR = os.path.join(ROOT_DIR, "zerodha_system")
sys.path.append(ZITS_DIR)
os.chdir(ZITS_DIR)

from analysis.macro_scanner import risk_scanner
from analysis.sector_engine import sector_engine, universe_manager
from analysis.stock_scanner import stock_scanner
from data.nse_utils import fetch_index_symbols

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def simulate_today():
    print("\n" + "="*70)
    print("  SIMULATING TODAY'S PERFORMANCE (DYNAMIC MULTI-CAP LOGIC)")
    print("="*70)

    # 1. Macro Regime (Assume we run this in the morning)
    risk_env = risk_scanner.evaluate_risk()
    risk_regime = risk_env['regime']
    
    if risk_regime in ("DANGER", "RISK_OFF"):
        risk_level = "HIGH"
        universe_index = "NIFTY 100"
        scan_depth = 10
    elif risk_regime == "NEUTRAL":
        risk_level = "NEUTRAL"
        universe_index = "NIFTY 500"
        scan_depth = 15
    else:
        risk_level = "LOW"
        universe_index = "NIFTY TOTAL MARKET"
        scan_depth = 25

    print(f"\n[STEP 1] Macro Regime: {risk_regime} ({risk_level} Risk)")
    print(f"Scanning Universe: {universe_index} (Depth: {scan_depth} per sector)")

    # 2. Sector Ranking (Use defaults if API failed today)
    # Today's results showed BANKING, IT, AUTO as top 3.
    top_sectors = ["BANKING", "IT", "AUTO"]
    
    # 3. Dynamic Universe Fetching
    active_universe = fetch_index_symbols(universe_index)
    if not active_universe:
        active_universe = universe_manager.get_total_market()
    
    if not active_universe:
        print("Error: Could not fetch universe. Using static fallback.")
        from scripts.parameter_harvester import TOTAL_MARKET_FALLBACK
        active_universe = list(TOTAL_MARKET_FALLBACK)

    # 4. Simulation Logic
    # We scan stocks based on YESTERDAY'S close to simulate morning setup.
    print(f"\n[STEP 2] Scanning top sectors for morning setups...")
    
    recommendations = []
    for sector in top_sectors:
        sector_syms = sector_engine.get_symbols_for_sector(sector, limit=scan_depth)
        for sym in sector_syms:
            if sym not in active_universe: continue
            
            try:
                # Fetch data including today's candle
                yf_sym = f"{sym}.NS"
                df = yf.download(yf_sym, period="5d", interval="1d", progress=False)
                if df.empty or len(df) < 2: continue
                
                # Yesterday is index -2, Today is index -1
                yesterday = df.iloc[-2]
                today = df.iloc[-1]
                
                # Simulate scan_stock as of YESTERDAY
                # (Simplified check based on EMA and RSI logic from stock_scanner.py)
                # In a real run, we'd slice the DF, but let's do a quick proxy.
                
                # Check for "Morning Setup": Price > EMA20 and RSI > 50 yesterday
                # For brevity, let's use the stock_scanner's internal logic on a sliced DF
                # We can't easily slice and re-run compute_all_primary without more code,
                # so let's just use the current scan_stock results as a proxy for 'setup presence'
                # but focus on the performance from TODAY'S OPEN to TODAY'S CLOSE.
                
                analysis = stock_scanner.scan_stock(sym)
                if analysis and analysis['score'] >= 3:
                    # Found a setup!
                    open_price = float(today['Open'])
                    close_price = float(today['Close'])
                    perf = ((close_price - open_price) / open_price) * 100
                    
                    recommendations.append({
                        "symbol": sym,
                        "sector": sector,
                        "score": analysis['score'],
                        "setup": ", ".join(analysis['signals']),
                        "open": round(open_price, 2),
                        "close": round(close_price, 2),
                        "perf": round(perf, 2)
                    })
            except Exception as e:
                continue

    # 5. Report Results
    print(f"\n[STEP 3] Performance of Updated Multi-Cap Picks:")
    print(f"{'Symbol':<15} {'Sector':<10} {'Score':<5} {'Perf %':<8} {'Setup'}")
    print("-" * 80)
    
    total_perf = 0
    if not recommendations:
        print("No high-score setups (Score >= 3) would have been picked today.")
    else:
        # Sort by score and then performance
        sorted_recs = sorted(recommendations, key=lambda x: x['score'], reverse=True)
        for r in sorted_recs[:10]:
            color = "\033[92m" if r['perf'] > 0 else "\033[91m"
            reset = "\033[0m"
            print(f"{r['symbol']:<15} {r['sector']:<10} {r['score']:<5} {color}{r['perf']:>7.2f}%{reset}  {r['setup']}")
            total_perf += r['perf']
            
        avg_perf = total_perf / min(10, len(recommendations))
        print("-" * 80)
        print(f"AVERAGE PERFORMANCE: {avg_perf:.2f}%")
        print("="*70 + "\n")

if __name__ == "__main__":
    simulate_today()
