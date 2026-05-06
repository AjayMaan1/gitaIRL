# End-to-End Flow: Angel One + ZITS Paper Trading

## Architecture

```
Angel One SmartAPI (Real Market Data)
         ↓
    Trading API (http://localhost:8000)
         ↓
    Paper Broker (SQLite trades)
         ↓
    ZITS Harvester (collect signals)
         ↓
    Trading Engine (execute paper trades)
         ↓
    Results Dashboard
```

## Terminal Setup (4 terminals)

### Terminal 1: Trading API (Angel One + Paper Broker)
```bash
cd /Users/amaan/IdeaProjects/gitaIRL
python3 trading_api.py
```

Expected output:
```
✅ API running on 127.0.0.1:8000
   - Angel One connected
   - Paper broker ready
```

### Terminal 2: ngrok tunnel (for OAuth callback)
```bash
ngrok http 8000
```

Note the ngrok URL (e.g., `https://abc-123-def.ngrok.io`)

### Terminal 3: ZITS Harvester (24/7 signal collection)
```bash
cd ~/projects/ZITS
bash start_harvester.sh
```

Expected output:
```
🚀 ZITS Harvester Starting...
📊 Collecting signals from:
   - NSE Top 50
   - SEBI Alerts
   - FnO Delivery
   - News Feeds
```

### Terminal 4: ZITS Trading Engine (market hours)
```bash
cd ~/projects/ZITS
bash start.sh
```

Expected output:
```
🎯 Trading Engine Starting...
📈 Tournament Scoreboard Running
💾 Executing paper trades...
📊 Dashboard: http://localhost:8001
```

---

## Test Flow (Step by Step)

### Step 1: Verify Angel One Connection
```bash
curl http://localhost:8000/health
```

Response should show:
```json
{
  "status": "ok",
  "mode": "PAPER",
  "angel_connected": true
}
```

### Step 2: Fetch Real Market Data (Angel One)
```bash
# Get SBIN-EQ LTP
curl http://localhost:8000/data/ltp/SBIN-EQ/3045

# Get 5-min candles
curl "http://localhost:8000/data/candles/SBIN-EQ/3045?interval=FIVE_MINUTE&from_date=2026-05-06%2009:15&to_date=2026-05-06%2015:30"
```

### Step 3: Place Paper Trades via API
```bash
# BUY trade
curl -X POST http://localhost:8000/trades/place \
  -H "Content-Type: application/json" \
  -d '{"symbol": "SBIN-EQ", "side": "BUY", "qty": 1, "price": 1070.0}'

# SELL trade (take profit)
curl -X POST http://localhost:8000/trades/place \
  -H "Content-Type: application/json" \
  -d '{"symbol": "SBIN-EQ", "side": "SELL", "qty": 1, "price": 1080.0}'
```

### Step 4: View Paper Trading Results
```bash
# Trade history
curl http://localhost:8000/trades/history

# P&L
curl http://localhost:8000/trades/pnl
```

### Step 5: Monitor ZITS Harvester
```bash
# Check ZITS database for signals
cd ~/projects/ZITS
sqlite3 harvest.db "SELECT * FROM signals LIMIT 5;"
```

### Step 6: View ZITS Dashboard
```
Open browser: http://localhost:8001
- Live tournament scoreboard
- Signal quality metrics
- Paper trade executions
- P&L tracking
```

---

## Integration Points

### 1. Data Flow: Angel One → Trading API
**File:** `angel_one_client.py`
- Fetches real LTP, candles, profile
- Called by `/data/*` endpoints
- Status: ✅ Working

### 2. Paper Trading: Local Broker
**File:** `paper_broker.py`
- Stores trades in SQLite
- Calculates P&L
- Status: ✅ Working

### 3. Signal Harvesting: ZITS
**Directory:** `~/projects/ZITS/harvesters/`
- 7 independent harvesters
- Store signals in harvest.db
- Status: ✅ Ready

### 4. Trading Engine: ZITS
**Directory:** `~/projects/ZITS/execution/`
- Reads signals from harvest.db
- Places paper trades
- Status: ✅ Ready

### 5. Dashboard: ZITS
**Directory:** `~/projects/ZITS/dashboard/`
- FastAPI frontend (http://localhost:8001)
- Real-time metrics
- Status: ✅ Ready

---

## Expected Results (Full Flow)

**After ~5 minutes:**
- ✅ Angel One connected, fetching real LTP
- ✅ Paper trades showing in `/trades/pnl`
- ✅ ZITS harvester collecting signals
- ✅ Trading engine executing simulated trades
- ✅ Dashboard showing tournament results

---

## Troubleshooting

### Angel One not connecting
```bash
# Check credentials in .env
cat .env | grep ANGEL

# Test directly
python3 << 'EOF'
from angel_one_client import AngelOneDataClient
client = AngelOneDataClient()
print("Connected:", client.login())
EOF
```

### Trading API not responding
```bash
# Kill and restart
pkill -f trading_api.py
python3 trading_api.py
```

### ZITS harvester errors
```bash
cd ~/projects/ZITS
tail -f logs/harvester.log
```

### Dashboard not opening
```bash
# Check if port 8001 is in use
lsof -i :8001

# Restart ZITS engine
cd ~/projects/ZITS
bash start.sh
```

---

## Next Steps

1. ✅ Start Trading API
2. ✅ Start ngrok
3. ✅ Start ZITS Harvester
4. ✅ Start ZITS Engine
5. **Run test steps above**
6. **Verify P&L on both systems:**
   - Paper API: `/trades/pnl`
   - ZITS Dashboard: http://localhost:8001

---

## Key Metrics to Track

**Trading API:**
- Real LTP from Angel One ✅
- Paper trade count
- Total P&L
- Realized/unrealized gains

**ZITS System:**
- Signal quality score
- Tournament rank
- Execution accuracy
- Overnight signal accumulation

---

## Files Involved

```
Trading API:
  - trading_api.py ✅
  - angel_one_client.py ✅
  - paper_broker.py ✅
  - .env (credentials) ✅

ZITS:
  - ~/projects/ZITS/start.sh ✅
  - ~/projects/ZITS/start_harvester.sh ✅
  - ~/projects/ZITS/harvesters/ ✅
  - ~/projects/ZITS/execution/ ✅
  - ~/projects/ZITS/dashboard/ ✅
```

Ready to start? Go to **Terminal Setup** above!
