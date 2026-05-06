# Angel One + Hybrid Harvester Setup

Complete guide to harvesting market data and executing paper trades.

## Quick Start (2 Terminals)

### Terminal 1: Comprehensive Harvester (24/7 signals)
```bash
cd /Users/amaan/IdeaProjects/gitaIRL
python3 comprehensive_harvester.py
```

### Terminal 2: Trading API (REST endpoints on port 9000)
```bash
cd /Users/amaan/IdeaProjects/gitaIRL
python3 trading_api.py
```

Done! System is running on port 9000. Check results:
```bash
curl http://localhost:9000/trades/pnl
```

---

## What's Included

### Harvesters

| File | Mode | Speed | Data |
|------|------|-------|------|
| `hybrid_harvester.py` | Simple | ~2s | LTP only |
| `comprehensive_harvester.py` | Advanced | ~5-10s | Quote + Depth + Candles |

### APIs

| File | Port | Purpose |
|------|------|---------|
| `trading_api.py` | 8000 | REST endpoints for trades |
| `angel_one_client.py` | N/A | Data client (Angel One connection) |

### Database

| File | Purpose |
|------|---------|
| `trading.db` | SQLite: All paper trades |

---

## Detailed Setup

### Step 1: Configure Credentials

```bash
# Already done, but verify:
cat .env | grep ANGEL
```

Should show:
```
ANGEL_API_KEY=6xUfx3no
ANGEL_CLIENT_CODE=AAAS909296
ANGEL_PASSWORD=7571
ANGEL_TOTP_SECRET=4RHMYSYQI23VBR2YVLKGVDYZ5A
```

### Step 2: Run Harvester

```bash
# Option A: Single cycle (test)
python3 comprehensive_harvester.py --once

# Option B: 24/7 daemon (production)
python3 comprehensive_harvester.py
```

### Step 3: Run Trading API

```bash
python3 trading_api.py
```

Server starts on `http://localhost:8000`

### Step 4: Monitor Results

```bash
# Check portfolio
curl http://localhost:8000/trades/pnl

# Check all trades
curl http://localhost:8000/trades/history

# Check health
curl http://localhost:8000/health
```

---

## Data Harvested

### Per Harvest Cycle (every 30 min)

**Per Symbol:**
- Real LTP (₹1067.50)
- Open, High, Low, Close
- Volume & OI
- Bid-Ask spread
- Technical indicators (SMA, momentum, volatility)
- Confidence score (0-100%)
- Signal type (BUY/ACCUMULATE/HOLD)

**Total:** ~30+ data points per symbol

### Signals Generated

```
SBIN-EQ:      BUY (80%)
RELIANCE-EQ:  BUY (80%)
HDFC BANK-EQ: BUY (75%)
ICICI BANK-EQ: ACCUMULATE (70%)
```

### Trades Executed

- All signals → paper trades
- Orders persisted to SQLite
- P&L calculated automatically

---

## API Endpoints

### Health Check
```bash
GET http://localhost:8000/health
```
Response: `{"status": "ok", "angel_connected": true}`

### Get Real Price
```bash
GET http://localhost:8000/data/ltp/SBIN-EQ/3045
```
Response: `{"symbol": "SBIN-EQ", "ltp": 1067.50}`

### Place Paper Trade
```bash
POST http://localhost:8000/trades/place
Content-Type: application/json

{"symbol": "SBIN-EQ", "side": "BUY", "qty": 1, "price": 1067.50}
```
Response: `{"status": "PAPER_FILLED", "order_id": "..."}`

### View P&L
```bash
GET http://localhost:8000/trades/pnl
```
Response: `{"total_realized_pnl": 27.53, "by_symbol": {...}}`

### View Trade History
```bash
GET http://localhost:8000/trades/history
```
Response: `{"count": 8, "trades": [...]}`

---

## Terminal Reference

### Minimal (2 terminals)
```bash
# T1: Harvester
python3 comprehensive_harvester.py

# T2: API
python3 trading_api.py
```

### Full (4 terminals)
```bash
# T1: Harvester
python3 comprehensive_harvester.py

# T2: API
python3 trading_api.py

# T3: ngrok (if you need public URL)
ngrok http 8000

# T4: ZITS engine (optional dashboard)
cd ~/projects/ZITS && bash start.sh
```

---

## Advanced Options

### Edit Harvest Symbols

File: `comprehensive_harvester.py`, line ~20:

```python
HARVEST_SYMBOLS = [
    ("SBIN-EQ", "3045"),
    ("RELIANCE-EQ", "9917"),
    ("YOUR-SYMBOL-EQ", "YOUR_TOKEN"),  # ← Add here
]
```

### Edit Harvest Interval

File: `comprehensive_harvester.py`, line ~290:

```python
harvester.run_daemon(interval_minutes=30)  # Change to 15, 60, etc.
```

### Edit Signal Thresholds

File: `comprehensive_harvester.py`, line ~180:

```python
if signal["confidence"] > 0.7:
    signal["signal"] = "BUY"
elif signal["confidence"] > 0.5:
    signal["signal"] = "ACCUMULATE"
else:
    signal["signal"] = "HOLD"
```

---

## Troubleshooting

### "Angel One not connected"
```bash
# Check .env
cat .env | grep ANGEL

# Test credentials
python3 << 'EOF'
from angel_one_client import AngelOneDataClient
client = AngelOneDataClient()
print("Connected:", client.login())
EOF
```

### "Port 8000 already in use"
```bash
# Find process
lsof -i :8000

# Kill it
kill -9 <PID>
```

### "No trades being generated"
```bash
# Check harvester is running
ps aux | grep comprehensive_harvester

# Check database
sqlite3 trading.db "SELECT COUNT(*) FROM paper_trades;"
```

---

## Performance

| Metric | Value |
|--------|-------|
| Data collection | ~4 seconds (4 symbols) |
| Signal generation | ~1 second |
| Trade execution | <1 second |
| Total cycle | ~5-10 seconds |
| Memory | ~80MB |
| CPU | Low |

---

## Files Reference

### Core
- `comprehensive_harvester.py` — Main harvester with advanced signals
- `hybrid_harvester.py` — Simple harvester (LTP only)
- `angel_one_client.py` — Angel One API client
- `trading_api.py` — FastAPI server
- `paper_broker.py` — Paper trading engine

### Database
- `trading.db` — SQLite with all trades

### Config
- `.env` — Angel One credentials (protected by .gitignore)
- `requirements.txt` — Python dependencies

### Documentation
- `COMPREHENSIVE_HARVESTING.md` — Detailed guide
- `DATA_SOURCES_COMPARISON.md` — Data source evaluation
- `HARVESTER_FIXED.md` — Harvester fixes
- `README_HARVESTING.md` — This file

---

## What Angel One Provides

✅ Real-time quotes (LTP, OHLC)
✅ Market depth (bid-ask)
✅ Historical candles (1-min to daily)
✅ Portfolio data (holdings, positions)
✅ Account info (balance, limits)
✅ Derivatives (options, greeks)

---

## Status

✅ Production ready for:
- 24/7 signal harvesting
- Real market data collection
- Multi-factor signal generation
- Paper trade execution
- Portfolio P&L tracking

No real money at risk (paper trading only).

---

## Support

See documentation files:
- `COMPREHENSIVE_HARVESTING.md` — Full data guide
- `ANGEL_ONE_SETUP.md` — Credentials setup
- `END_TO_END_TEST.md` — Full flow

Questions? Check logs:
```bash
# Harvester logs
grep "ERROR\|INFO" /tmp/harvester.log

# API logs
tail -f /tmp/trading_api.log
```

---

**Ready to harvest! 🚀**
