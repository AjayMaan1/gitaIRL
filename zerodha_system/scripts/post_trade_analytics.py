"""
EOD batch job: segment today's closed trades and write performance analytics
to the trade_analytics table for next-day confluence score feedback.

Scheduled: Mon–Fri 3:45 PM IST (see scheduler/daily_runner.py).
Can also be run standalone: python scripts/post_trade_analytics.py
"""
import logging
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import SessionLocal
from core.models import PaperTrade, TradeAnalytics

logger = logging.getLogger(__name__)

IST_OFFSET_MINUTES = 330  # UTC+5:30


def _classify_time_window(entry_date: datetime) -> str:
    """
    Maps a UTC entry_date to the IST trading window in which the trade was opened.
    Converts UTC → IST by adding 330 minutes before bucketing.
    9:45 AM IST = 4:15 UTC, 11:30 AM IST = 6:00 UTC, etc.
    """
    if entry_date is None:
        return "UNKNOWN"
    ist_minutes = (entry_date.hour * 60 + entry_date.minute + IST_OFFSET_MINUTES) % (24 * 60)
    if ist_minutes < 9 * 60 + 45:
        return "OBSERVE"
    if ist_minutes < 11 * 60 + 30:
        return "POWER_1"
    if ist_minutes < 13 * 60 + 30:
        return "CHOP"
    if ist_minutes < 15 * 60:
        return "POWER_2"
    return "CLOSING"


def _compute_segment(trades: list, key_fn, label: str) -> list:
    buckets = defaultdict(list)
    for t in trades:
        buckets[key_fn(t)].append(t)

    today_str = date.today().isoformat()
    rows = []
    for seg_value, seg_trades in buckets.items():
        trade_count = len(seg_trades)
        win_count = sum(1 for t in seg_trades if (t.r_multiple or 0) > 0)
        total_r = sum(t.r_multiple or 0 for t in seg_trades)
        win_rate_pct = round(win_count / trade_count * 100, 2) if trade_count > 0 else 0.0
        avg_r = round(total_r / trade_count, 3) if trade_count > 0 else 0.0
        rows.append({
            "date":           today_str,
            "segment_type":   label,
            "segment_value":  str(seg_value),
            "trade_count":    trade_count,
            "win_count":      win_count,
            "total_r":        round(total_r, 3),
            "win_rate_pct":   win_rate_pct,
            "avg_r_multiple": avg_r,
        })
    return rows


def run_post_trade_analytics():
    logger.info("=== POST-TRADE ANALYTICS STARTED ===")
    today_str = date.today().isoformat()

    # Today's IST day in UTC: IST midnight = UTC 18:30 of previous day.
    # To capture all trades from 9:15 AM IST onwards, use UTC start = today 00:00 IST = yesterday 18:30 UTC.
    ist_day_start_utc = datetime.utcnow().replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(minutes=IST_OFFSET_MINUTES)

    db = SessionLocal()
    try:
        trades_today = (
            db.query(PaperTrade)
            .filter(
                PaperTrade.is_active == False,
                PaperTrade.exit_date >= ist_day_start_utc,
            )
            .all()
        )
    finally:
        db.close()

    if not trades_today:
        logger.info("No closed trades today — skipping analytics.")
        return

    logger.info(f"Analysing {len(trades_today)} closed trades for {today_str}")

    rows_time = _compute_segment(
        trades_today,
        key_fn=lambda t: _classify_time_window(t.entry_date),
        label="TIME_WINDOW",
    )
    rows_mode = _compute_segment(
        trades_today,
        key_fn=lambda t: t.trade_type or "UNKNOWN",
        label="MODE",
    )
    rows_regime = _compute_segment(
        trades_today,
        key_fn=lambda t: t.regime or "UNKNOWN",
        label="REGIME",
    )
    rows_global = _compute_segment(
        trades_today,
        key_fn=lambda t: "ALL",
        label="GLOBAL",
    )
    rows_signal = _compute_segment(
        trades_today,
        key_fn=lambda t: "HIGH_SCORE" if (t.score or 0) >= 8 else "LOW_SCORE",
        label="SIGNAL_STRENGTH",
    )
    rows_exit = _compute_segment(
        trades_today,
        key_fn=lambda t: t.exit_reason or "UNKNOWN",
        label="EXIT_REASON",
    )

    all_rows = rows_time + rows_mode + rows_regime + rows_global + rows_signal + rows_exit

    db = SessionLocal()
    try:
        db.query(TradeAnalytics).filter(TradeAnalytics.date == today_str).delete()
        for row in all_rows:
            db.add(TradeAnalytics(**row))
        db.commit()
        logger.info(f"Analytics written: {len(all_rows)} segments for {today_str}")
        for r in all_rows:
            logger.info(f"  [{r['segment_type']}] {r['segment_value']}: "
                        f"{r['win_count']}/{r['trade_count']} wins, "
                        f"win_rate={r['win_rate_pct']}%, avg_R={r['avg_r_multiple']}")
    except Exception as e:
        db.rollback()
        logger.error(f"Analytics DB write failed: {e}")
    finally:
        db.close()

    logger.info("=== POST-TRADE ANALYTICS COMPLETE ===")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    run_post_trade_analytics()
