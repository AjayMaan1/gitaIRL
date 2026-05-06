# ZITS Quick Start — One Command, Everything Runs

## Start Everything

```bash
bash /Users/amaan/IdeaProjects/gitaIRL/start.sh
```

That's it. One command. No separate terminals. No manual coordination.

---

## What Runs

When you execute `bash start.sh`, the following happens **automatically** in one FastAPI process:

| Component | Trigger | Interval | Purpose |
|-----------|---------|----------|---------|
| **Dashboard** | Immediate | Ongoing | http://localhost:8000 — web UI |
| **Alpha Harvesters** | Immediate + schedule | Every 30 min | NSE, SEBI, News, FnO, Reddit signals populate `idea_queue` |
| **APScheduler** | Immediate | Varies | Manages all 7 scheduled jobs |
| **Daily Recommendations** | 09:00 AM | Daily (Mon–Fri) | Main signal generation engine |
| **Adaptive Paper Scan** | 09:15–15:30 | Every 1 min (5 min in CHOP) | Continuous intraday trading opportunities |
| **Rollback Monitor** | Scheduled | Every 30 min | Auto-close underperforming trades |
| **Return Populator** | Scheduled | Hourly (10 AM–3 PM) | Compute multi-horizon returns |
| **Scoreboard Refresh** | 4:00 PM | Daily (post-market) | Normalize tournament scores, identify promotion-ready candidates |
| **Tournament Engine** | After signals | On-demand | Fire virtual trades for all triggered symbols |
| **Trade Checkers** | Immediate | Continuous | INTRADAY (5s), SWING (30s) — monitor and close positions |

---

## How Signals Flow

```
09:00 AM (or adaptive scan) →
  generate_recommendations() generates signals
  → tournament_trigger.fire_if_signals()
    → TournamentRunner.run_session()
      → VirtualTradeEngine.fire_all_candidates() [for each symbol]
        → IdeaTrade rows created in database
        → Position limits checked
        → Decision logged
      → Returns {candidate_id: "OPENED"|"SKIPPED_*"}

Every 30 min →
  alpha_harvester.run_all() [refreshes idea_queue from NSE, SEBI, Reddit, etc.]

Every hour →
  ReturnPopulator.populate() [fills 1h/1d/3d/5d/10d returns]

Every 30 min →
  rollback_monitor.check_all_rollbacks() [auto-revert underperformers]

16:00 PM →
  TournamentScoreboard.refresh_all() [normalize scores, apply thresholds]
  → Ready candidates (score > 80, trades >= 50) printed to logs
```

---

## Browser Access

Once the dashboard starts, open in your browser:

```
http://localhost:8000
```

The UI shows:
- **Portfolio Summary** — closed vs. active trades
- **Candidate Leaderboard** — tournament performance
- **Idea Queue** — latest signals (NSE, SEBI, news, FnO, Reddit)
- **Scoreboard** — promotion-ready candidates
- API endpoints for programmatic access

---

## Checking Logs

The system logs to console. Watch for these key messages:

```
✅ Starting: Dashboard + APScheduler + Alpha Harvesters
🎯 APScheduler started (all 7 jobs + harvesters)
🌾 Alpha Harvester firing on startup...
TOURNAMENT FIRING for X symbols (RISK_ON | NEUTRAL | RISK_OFF)
```

---

## What Changed Behind the Scenes

### The 5-Part Integration

1. **Fixed IdeaQueue Singleton Bug** (`scripts/tournament_runner.py`)
   - Tournament now uses the shared `idea_queue` module singleton
   - Was creating fresh empty instances → always had zero signals
   - Now sees all harvester signals

2. **Extracted Job Registration** (`scheduler/daily_runner.py`)
   - `register_jobs(scheduler)` works with any APScheduler instance
   - Embedded scheduler in FastAPI uses the same job definitions as standalone

3. **Embedded Scheduler in Lifespan** (`dashboard/app.py`)
   - `BackgroundScheduler` (non-blocking) inside FastAPI lifespan
   - All 7 jobs auto-registered on startup
   - Harvesters fire immediately + every 30 min

4. **Wired Tournament into Signal Flow** (`main.py`)
   - `tournament_trigger.fire_if_signals()` called after each recommendation cycle
   - Tournament fires automatically, not manually

5. **Single Entry Point Script** (`start.sh`)
   - Activates venv
   - Runs `python3 main.py --serve`
   - Everything else follows automatically

---

## Stop Everything

In the terminal where you ran `bash start.sh`, press **Ctrl+C**.

All scheduler jobs, harvesters, trade checkers, and the dashboard shut down cleanly.

---

## Troubleshooting

### "Port 8000 already in use"
```bash
lsof -i :8000                    # Find what's using it
kill -9 <PID>                    # Kill it
```

### "Virtual environment not found"
```bash
cd zerodha_system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### "No signals in dashboard"
- Wait 30+ seconds — harvesters populate `idea_queue` on startup
- Check logs for `Alpha Harvester firing` message
- If missing, manually trigger: `python3 main.py --paper` (generates signals)

### "Dashboard not loading"
- Check http://localhost:8000 in browser
- If refused, check console output for startup errors
- Look for `APScheduler started` message

---

## What It Replaces

**Before:**
```bash
# Terminal 1
bash START_ZITS_v2.sh

# Terminal 2
bash START_DASHBOARD.sh

# Manual: start harvesters
# Manual: trigger tournament
# Manual: monitor multiple processes
```

**After:**
```bash
bash start.sh
# Everything runs automatically in one process
```

---

## Next Steps

1. **Start:** `bash start.sh`
2. **Monitor:** Watch console for `TOURNAMENT FIRING` messages
3. **Observe:** Open http://localhost:8000 to see dashboard
4. **Analyze:** Check logs for signal flow and trade decisions
5. **Iterate:** Adjust thresholds/parameters based on live performance

---

## One Command, Everything Works ✅
