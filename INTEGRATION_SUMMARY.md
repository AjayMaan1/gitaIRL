# ZITS Integration: Single Entry Point

## What Changed

All separate processes are now unified into **one command**:

```bash
bash /Users/amaan/IdeaProjects/gitaIRL/start.sh
```

This starts:
- 📊 **Dashboard** at http://localhost:8000
- ⏰ **APScheduler** with all 7 jobs
- 🌾 **Alpha Harvesters** (NSE, SEBI, News, FnO, Reddit) firing immediately + every 30 min
- 🎯 **Tournament Engine** wired into signal flow
- 🔄 **Trade Checkers** (INTRADAY 5s, SWING 30s)
- ✅ **Rollback Monitor** every 30 min
- 📈 **Return Populator** hourly
- 📊 **Scoreboard Refresh** daily post-market

All in **ONE uvicorn process** via FastAPI `lifespan`.

---

## Files Modified (4 files + 1 bug fix)

### 1. `scripts/tournament_runner.py` — IdeaQueue Singleton Bug Fix
**Line 16:** Changed `from harvesters.idea_queue import IdeaQueue` → `import idea_queue`
**Line 24-27:** Removed `self.idea_queue = IdeaQueue()` (created fresh empty instance)
**Line 47:** Changed `self.idea_queue.get_ideas_for_symbol()` → `idea_queue.get_ideas_for_symbol()`

**Why:** Tournament now sees signals from harvesters (shared singleton)

---

### 2. `scheduler/daily_runner.py` — Extracted Job Registration
**Lines 139-207:** New function `register_jobs(scheduler)` — takes any APScheduler instance
**Lines 210-232:** Refactored `start_scheduler()` to call `register_jobs(scheduler)`

**Why:** Same jobs run whether embedded in app.py or standalone

---

### 3. `dashboard/app.py` — Embedded Scheduler in Lifespan
**Imports added:**
```python
from apscheduler.schedulers.background import BackgroundScheduler
from harvesters.orchestrator import alpha_harvester
from scheduler.daily_runner import register_jobs
```

**Lifespan (lines 19-38):**
- Creates `BackgroundScheduler(timezone="Asia/Kolkata")`
- Calls `register_jobs(scheduler)` to register all 7 jobs
- Fires `alpha_harvester.run_all()` immediately on startup
- Starts trade checker loops (existing)
- Shuts down scheduler on exit

**Why:** Everything runs inside one FastAPI app

---

### 4. `main.py` — Tournament Wired Into Signal Flow
**Lines 486-502:** After `paper_broker.print_portfolio()`:
```python
from tournament_trigger import tournament_trigger
features_by_symbol = {
    pick['symbol']: {"close": pick['cmp'], "volume": pick.get('volume', 0)}
    for pick in intraday_picks
    if pick['score'] >= trade_threshold
}
if features_by_symbol:
    tournament_trigger.fire_if_signals(risk_regime, features_by_symbol)
```

**Line 503:** Added `--serve` flag as alias for `--dashboard`

**Why:** Tournament fires automatically after every recommendation cycle

---

### 5. New File: `start.sh`
```bash
#!/bin/bash
# ZITS Single Entry Point
cd /Users/amaan/IdeaProjects/gitaIRL/zerodha_system
source .venv/bin/activate
python3 main.py --serve
```

**Why:** One-liner to start everything

---

## Startup Sequence

1. **`bash start.sh`** activates venv, runs `python3 main.py --serve`
2. **FastAPI starts** → `lifespan` executes
3. **APScheduler starts** (non-blocking, background thread)
4. **Harvesters fire immediately** (populate idea_queue)
5. **Trade checkers loop** (INTRADAY 5s, SWING 30s)
6. **Dashboard serves** on port 8000
7. **All 7 jobs scheduled**:
   - 09:00 AM: Daily recommendations → fires tournament
   - Every 1 min: Adaptive paper scan → fires tournament
   - Every 30 min: Rollback monitor
   - Hourly (10-15): Return populator
   - 16:00 PM: Scoreboard refresh
   - (+ 2 other existing jobs)

---

## What Didn't Change

- All 7 APScheduler jobs keep existing timing/triggers
- Dashboard HTML, API routes, all endpoints unchanged
- Tournament engine, scoreboard, position limits all unchanged
- `START_ZITS_v2.sh`, `START_DASHBOARD.sh` still available as fallback
- `daily_runner.py` still works standalone: `python3 scheduler/daily_runner.py`

---

## Verification

```bash
# Start everything
bash /Users/amaan/IdeaProjects/gitaIRL/start.sh

# Check dashboard (in another terminal)
curl -s http://localhost:8000 | head -5

# Check logs show:
# "APScheduler started (all 7 jobs + harvesters)"
# "Alpha Harvester firing on startup..."
# "TOURNAMENT FIRING" on each signal cycle
```

---

## The Flow: From Signal to Trade

```
09:00 AM →
  generate_recommendations() generates signals
  → tournament_trigger.fire_if_signals()
    → TournamentRunner.run_session()
      → VirtualTradeEngine.fire_all_candidates() [for each symbol]
        → IdeaTrade rows created
        → Position limits checked
        → Decision logged
      → Returns {candidate_id: "OPENED"|"SKIPPED_*"}

Every 30 min →
  alpha_harvester.run_all() [refreshes idea_queue]

Every hour →
  ReturnPopulator.populate() [fills 1h/1d/3d/5d/10d returns]

Every 30 min →
  rollback_monitor.check_all_rollbacks() [auto-revert underperformers]

16:00 PM →
  TournamentScoreboard.refresh_all() [normalize scores, apply thresholds]
  → Ready candidates (score > 80, trades >= 50) printed to logs
```

---

## One Command, Everything Runs

```
bash start.sh
```

That's it! ✅
