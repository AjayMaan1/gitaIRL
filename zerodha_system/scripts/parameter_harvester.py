"""
Weekly batch job: optimize WMA parameters for every Nifty 500 symbol and
persist robust configurations to the symbol_parameters table.

Scheduled: Sunday 6:00 AM IST (see scheduler/daily_runner.py).
Can also be run standalone: python scripts/parameter_harvester.py --limit 10
"""
import logging
import os
import sys
import time
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from contextlib import contextmanager

# Ensure the parent directory is in the path so we can import core/backtesting
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from backtesting.optimizer import optimizer
    from core.database import SessionLocal
    from core.models import SymbolParameters
except ImportError as e:
    print(f"Import Error: {e}. Ensure you are running from the zerodha_system directory or have it in your PYTHONPATH.")
    sys.exit(1)

logger = logging.getLogger(__name__)

# Minimum quality thresholds for a parameter set to be accepted.
MIN_OOS_SHARPE = 1.0
MIN_ROBUSTNESS = 0.6

# Default settings
DEFAULT_BATCH_SIZE = 50
DEFAULT_MAX_WORKERS = 4

# Expanded Total Market fallback — a more comprehensive subset for when NSE API is blocked.
# Covers a mix of Large, Mid, and Small caps.
TOTAL_MARKET_FALLBACK = (
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "HINDUNILVR", "ITC",
    "KOTAKBANK", "LT", "AXISBANK", "MARUTI", "ASIANPAINT", "BAJFINANCE",
    "HCLTECH", "WIPRO", "SUNPHARMA", "ULTRACEMCO", "NTPC", "TITAN",
    "BAJAJFINSV", "POWERGRID", "ONGC", "COALINDIA", "TECHM", "NESTLEIND",
    "JSWSTEEL", "TATASTEEL", "ADANIENT", "ADANIPORTS", "HINDALCO", "BPCL",
    "SBILIFE", "DIVISLAB", "DRREDDY", "CIPLA", "EICHERMOT", "M&M", "GRASIM",
    "BRITANNIA", "INDUSINDBK", "BAJAJ-AUTO", "HEROMOTOCO", "SHREECEM",
    "UPL", "TATAMOTORS", "TATACONSUM", "HAVELLS", "PIDILITIND", "DABUR",
    "MCDOWELL-N", "BERGEPAINT", "GODREJCP", "MARICO", "COLPAL", "PGHH",
    "HINDPETRO", "IOC", "SAIL", "NMDC", "VEDL", "GAIL", "BHARTIARTL",
    "SBIN", "PNB", "BANKBARODA", "FEDERALBNK", "IDFCFIRSTB", "RBLBANK",
    "BANDHANBNK", "MUTHOOTFIN", "MANAPPURAM", "CHOLAFIN", "BAJAJHLDNG",
    "SIEMENS", "ABB", "VOLTAS", "WHIRLPOOL", "ASTRAL", "POLYCAB",
    "CUMMINSIND", "BOSCHLTD", "MPHASIS", "LTTS", "PERSISTENT", "COFORGE",
    "LTIM", "NAUKRI", "ZOMATO", "PAYTM", "NYKAA", "POLICYBZR", "DELHIVERY",
    "DIXON", "AMBER", "BHEL", "BEL", "HAL", "IRCTC", "CONCOR", "IRFC",
    "RVNL", "MAZDOCK", "BDL", "COCHINSHIP", "PATELENG", "NCC", "PFC", "RECLTD",
    "ADANIPOWER", "TATAELXSI", "KPITTECH", "TATACOMM", "TATAINVEST", "JUBLFOOD",
    "PAGEIND", "TRENT", "NYKAA", "DMART", "VBL", "DEVYANI", "SAPPHIRE",
    "METROBRAND", "ABFRL", "RAYMOND", "KALYANKJIL", "TITAN", "GGR", "GLENMARK",
    "AUROPHARMA", "LUPIN", "BIOCON", "LAURUSLABS", "GRANULES", "JBCHEPHARM",
    "SYNGENE", "AARTIIND", "DEEPAKNTR", "SRF", "TATACHEM", "GUJGASLTD",
    "IGL", "MGL", "PETRONET", "OIL", "MRF", "APOLLOTYRE", "BALKRISIND",
    "JKTYRE", "CEATLTD", "AMBUJACEM", "ACC", "DALBHARAT", "JKCEMENT",
    "RAMCOCEM", "HEIDELBERG", "INDIACEM", "CANBK", "IDBI", "UNIONBANK",
    "IOB", "CENTRALBK", "MAHABANK", "PSB", "UCOBANK", "SOUTHBANK", "KARURVYSYA",
)

@contextmanager
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def fetch_harvest_universe() -> list:
    """Returns Total Market symbols; tries NSE live first, falls back to static list."""
    try:
        from data.nse_utils import fetch_index_symbols
        symbols = fetch_index_symbols("NIFTY TOTAL MARKET")
        if len(symbols) > 200:
            return symbols
    except Exception as e:
        logger.warning(f"NSE live fetch failed, using fallback list: {e}")
    return list(TOTAL_MARKET_FALLBACK)


def _process_symbol(symbol: str) -> dict | None:
    """
    Runs VectorBT optimization + walk-forward validation for one symbol.
    Returns a dict ready for DB upsert, or None if the symbol doesn't pass
    robustness thresholds.
    """
    try:
        # 1. Quick optimization check (In-Sample)
        opt = optimizer.optimize_wma(symbol)
        if opt is None or opt.get("sharpe", 0) < 0.5:
            logger.debug(f"{symbol}: skipped (IS sharpe {opt.get('sharpe', 0):.2f} too low or no data)")
            return None

        # 2. Walk-forward validation (Out-of-Sample)
        wfv = optimizer.walk_forward_validation(symbol)
        if wfv is None:
            return None

        oos_sharpe = wfv.get("oos_sharpe", 0)
        robustness = wfv.get("robustness_score", 0)

        # 3. Acceptance criteria
        if oos_sharpe < MIN_OOS_SHARPE or robustness < MIN_ROBUSTNESS:
            logger.info(f"{symbol}: REJECTED (oos_sharpe={oos_sharpe:.2f}, robustness={robustness:.2f})")
            return None

        is_params = wfv.get("is_params", opt)
        logger.info(f"{symbol}: ACCEPTED | fast={is_params['fast']}, slow={is_params['slow']}, rsi={is_params['rsi']}, robustness={robustness:.2f}")
        
        return {
            "symbol":           symbol,
            "wma_fast":         is_params["fast"],
            "wma_slow":         is_params["slow"],
            "rsi_entry":        is_params["rsi"],
            "sharpe":           is_params["sharpe"],
            "robustness_score": robustness,
            "validated_at":     datetime.utcnow(),
        }
    except Exception as e:
        logger.error(f"Optimization failed for {symbol}: {e}")
        return None


def _upsert_symbol_params(params: dict):
    with get_db() as db:
        try:
            existing = db.query(SymbolParameters).filter_by(symbol=params["symbol"]).first()
            if existing:
                for k, v in params.items():
                    setattr(existing, k, v)
            else:
                db.add(SymbolParameters(**params))
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(f"DB upsert failed for {params['symbol']}: {e}")


def run_parameter_harvest(limit: int = None, batch_size: int = DEFAULT_BATCH_SIZE, max_workers: int = DEFAULT_MAX_WORKERS):
    logger.info("=== TOTAL MARKET PARAMETER HARVESTER STARTED ===")
    symbols = fetch_harvest_universe()
    
    if limit:
        symbols = symbols[:limit]
        logger.info(f"Limiting harvest to first {limit} symbols.")

    total = len(symbols)
    saved = 0
    rejected = 0

    for batch_start in range(0, total, batch_size):
        batch = symbols[batch_start: batch_start + batch_size]
        batch_num = batch_start // batch_size + 1
        logger.info(f"Batch {batch_num}: Processing {len(batch)} symbols ({batch_start + 1}–{min(batch_start + batch_size, total)}/{total})")

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(_process_symbol, sym): sym for sym in batch}
            for future in as_completed(futures):
                result = future.result()
                if result:
                    _upsert_symbol_params(result)
                    saved += 1
                else:
                    rejected += 1

        # Small cooldown between batches to be kind to the data provider
        if batch_start + batch_size < total:
            time.sleep(2)

    logger.info(f"=== HARVEST COMPLETE: {saved} saved, {rejected} rejected out of {total} ===")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Weekly WMA Parameter Harvester")
    parser.add_argument("--limit", type=int, help="Limit number of symbols to process (for testing)")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Batch size for parallel processing")
    parser.add_argument("--workers", type=int, default=DEFAULT_MAX_WORKERS, help="Max workers for ThreadPoolExecutor")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    
    args = parser.parse_args()
    
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s - %(levelname)s - %(message)s")
    
    # Run the harvest
    run_parameter_harvest(limit=args.limit, batch_size=args.batch_size, max_workers=args.workers)
