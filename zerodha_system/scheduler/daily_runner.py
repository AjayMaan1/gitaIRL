import logging
import time
import os
import sys
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

# Add parent directory to path to allow importing main
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from main import generate_recommendations

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("scheduler.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

def run_daily_recommendation():
    """Wrapper to run the recommendation engine and log completion."""
    logger.info("CRON TRIGGERED: Running Daily Recommendation Engine...")
    try:
        generate_recommendations()
        logger.info("Daily Recommendation completed successfully.")
    except Exception as e:
        logger.error(f"Automation Error: {e}")

# Effective scan frequency per market window.
# Base APScheduler tick is every 1 minute; windows with interval > 1 self-throttle
# by skipping ticks where minute % interval != 0.
_WINDOW_INTERVALS = {
    "OBSERVE":  1,   # 9:15–9:45  — watch closely for opening moves
    "POWER_1":  2,   # 9:45–11:30 — active, every 2 min
    "CHOP":     5,   # 11:30–13:30 — relaxed, every 5 min
    "POWER_2":  2,   # 13:30–15:00 — active again, every 2 min
    "CLOSING":  1,   # 15:00–15:30 — tight monitoring for square-off
}


def run_frequent_paper_scan():
    """
    Adaptive paper trading scan. APScheduler ticks every 1 minute; each window
    throttles itself via _WINDOW_INTERVALS to reduce unnecessary API calls:
      OBSERVE / CLOSING : every 1 min
      POWER_1 / POWER_2 : every 2 min
      CHOP              : every 5 min
      CLOSED            : skipped entirely
    """
    from strategies.intraday.momentum import get_market_window
    import pytz
    from datetime import datetime as _dt

    now_ist = _dt.now(pytz.timezone("Asia/Kolkata"))
    window = get_market_window()

    if window == "CLOSED":
        return

    interval = _WINDOW_INTERVALS.get(window, 1)
    if now_ist.minute % interval != 0:
        logger.debug(f"{window} throttle ({interval} min): skipping :{now_ist.minute:02d}")
        return

    logger.info(f"INTERVAL TRIGGERED: Paper Trading Scan [{window}] at {now_ist.strftime('%H:%M')} (every {interval} min)...")
    try:
        generate_recommendations(execute_paper_trades=True)
        logger.info("Interval scan completed successfully.")
    except Exception as e:
        logger.error(f"Interval Scan Error: {e}")


def run_parameter_harvest():
    """Weekly Sunday job: optimize WMA params for the Nifty 500 universe."""
    logger.info("CRON TRIGGERED: Parameter Harvester (Weekly)...")
    try:
        from scripts.parameter_harvester import run_parameter_harvest as _harvest
        _harvest()
        logger.info("Parameter Harvest completed successfully.")
    except Exception as e:
        logger.error(f"Parameter Harvest Error: {e}", exc_info=True)


def run_post_trade_analytics():
    """Daily EOD job: compute trade analytics and write feedback data."""
    logger.info("CRON TRIGGERED: Post-Trade Analytics (EOD)...")
    try:
        from scripts.post_trade_analytics import run_post_trade_analytics as _analytics
        _analytics()
        logger.info("Post-Trade Analytics completed successfully.")
    except Exception as e:
        logger.error(f"Post-Trade Analytics Error: {e}", exc_info=True)


def run_rollback_monitor():
    """Rollback monitor: every 30 min during market hours."""
    logger.info("INTERVAL TRIGGERED: Rollback Monitor...")
    try:
        from scripts.rollback_monitor import check_all_rollbacks
        check_all_rollbacks()
        logger.info("Rollback check completed successfully.")
    except Exception as e:
        logger.error(f"Rollback Monitor Error: {e}", exc_info=True)


def run_return_populator():
    """Return populator: every hour during market hours."""
    logger.info("INTERVAL TRIGGERED: Multi-Horizon Return Populator...")
    try:
        from tournament.return_populator import ReturnPopulator
        from core.database import SessionLocal
        from data.nse_utils import fetch_nse_current_price

        session = SessionLocal()
        try:
            populator = ReturnPopulator()
            populator.populate(session, fetch_nse_current_price)
            logger.info("Return population completed successfully.")
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Return Populator Error: {e}", exc_info=True)


def run_scoreboard_refresh():
    """Tournament scoreboard refresh: daily post-market (16:00 IST)."""
    logger.info("CRON TRIGGERED: Tournament Scoreboard Refresh...")
    try:
        from scripts.tournament_runner import run_tournament_refresh
        run_tournament_refresh()
        logger.info("Tournament scoreboard refresh completed successfully.")
    except Exception as e:
        logger.error(f"Scoreboard Refresh Error: {e}", exc_info=True)

def register_jobs(scheduler):
    """Register all scheduled jobs. Works with any APScheduler scheduler instance."""
    # 1. Pre-Market Recommendation Routine
    # Runs at 09:00 AM IST, Monday to Friday
    scheduler.add_job(
        run_daily_recommendation,
        trigger=CronTrigger(day_of_week='mon-fri', hour=9, minute=0),
        id='daily_recommendation',
        name='Run Daily Stock Recommendations'
    )

    # 2. Adaptive Paper Trading Scan
    # Base tick: every 1 minute. CHOP window (11:30–13:30) self-throttles to every 5 min.
    # POWER_1, POWER_2, OBSERVE, CLOSING all run every minute.
    scheduler.add_job(
        run_frequent_paper_scan,
        trigger='interval',
        minutes=1,
        start_date=datetime.now().replace(hour=9, minute=15, second=0, microsecond=0),
        id='frequent_paper_scan',
        name='Adaptive Paper Trading Scan (1 min / 5 min CHOP)',
        max_instances=1,        # skip tick if previous run is still going
        misfire_grace_time=30,
    )

    # 3. Weekly Parameter Harvester — Sunday 6:00 AM IST
    scheduler.add_job(
        run_parameter_harvest,
        trigger=CronTrigger(day_of_week='sun', hour=6, minute=0),
        id='weekly_parameter_harvest',
        name='Weekly WMA Parameter Optimization (Nifty 500)',
        max_instances=1,
        misfire_grace_time=3600,
    )

    # 4. Daily EOD Post-Trade Analytics — Mon–Fri 3:45 PM IST
    scheduler.add_job(
        run_post_trade_analytics,
        trigger=CronTrigger(day_of_week='mon-fri', hour=15, minute=45),
        id='daily_post_trade_analytics',
        name='EOD Post-Trade Analytics and Feedback',
        max_instances=1,
        misfire_grace_time=1800,
    )

    # 5. Rollback Monitor — every 30 min during market hours (9:30–15:30 Mon–Fri)
    scheduler.add_job(
        run_rollback_monitor,
        trigger='interval',
        minutes=30,
        start_date=datetime.now().replace(hour=9, minute=30, second=0, microsecond=0),
        id='rollback_monitor',
        name='Strategy Rollback Monitor (every 30 min)',
        max_instances=1,
        misfire_grace_time=60,
    )

    # 6. Return Populator — every hour during market hours (10:00–15:00 Mon–Fri)
    scheduler.add_job(
        run_return_populator,
        trigger='cron',
        hour='10-15',
        minute=0,
        day_of_week='mon-fri',
        id='return_populator',
        name='Multi-Horizon Return Population (hourly)',
        max_instances=1,
        misfire_grace_time=300,
    )

    # 7. Tournament Scoreboard Refresh — daily post-market (4:00 PM IST Mon–Fri)
    scheduler.add_job(
        run_scoreboard_refresh,
        trigger=CronTrigger(day_of_week='mon-fri', hour=16, minute=0),
        id='scoreboard_refresh',
        name='Tournament Scoreboard Refresh (post-market)',
        max_instances=1,
        misfire_grace_time=1800,
    )

    logger.info("All scheduled jobs registered (7 existing + harvesters)")


def start_scheduler():
    scheduler = BlockingScheduler(timezone="Asia/Kolkata")
    register_jobs(scheduler)

    logger.info("Scheduler initialized. Daily routine at 09:00 AM, "
                "Adaptive scan every 1 min (5 min during CHOP), "
                "Parameter harvest Sundays 6 AM, Analytics EOD Mon–Fri 3:45 PM, "
                "Rollback monitor every 30 min, Return populator hourly, "
                "Scoreboard refresh post-market 4:00 PM.")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")

if __name__ == "__main__":
    start_scheduler()
