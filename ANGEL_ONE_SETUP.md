# Angel One SmartAPI Setup for ZITS Paper Trading

## Quick Start

### 1. Get Angel One Credentials

1. Go to [SmartAPI Console](https://smartapi.angelone.in/)
2. Log in with your Angel One account
3. Create a new app (or use existing one)
4. Copy these 4 values:
   - **API Key**
   - **Client Code**
   - **Password** (your broker password)
   - **TOTP Secret** (for 2FA - visible only once, save it!)

### 2. Configure .env

```bash
cp .env.example .env
```

Edit `.env` and fill in:

```env
ANGEL_API_KEY=your_api_key_here
ANGEL_CLIENT_CODE=your_client_code_here
ANGEL_PASSWORD=your_broker_password_here
ANGEL_TOTP_SECRET=your_totp_secret_here

TRADING_MODE=PAPER
ALLOW_REAL_ORDERS=false

FASTAPI_HOST=127.0.0.1
FASTAPI_PORT=8000
```

**⚠️ Security**: Never commit `.env` to git. It's in `.gitignore`.

### 3. Start API Server

```bash
./start_trading_api.sh
```

You should see:
```
✅ API running (PID: 12345)
🎯 Endpoints ready:
   GET  http://localhost:8000/health
   POST http://localhost:8000/trades/place
   ...
```

### 4. Test Health Check

```bash
curl http://localhost:8000/health
```

Response:
```json
{
  "status": "ok",
  "mode": "PAPER",
  "angel_connected": true
}
```

---

## For Angel One OAuth (Future)

If you need OAuth callback for Zerodha/Angel One integration:

### 1. Get ngrok URL

In **another terminal**:

```bash
ngrok http 8000
```

You'll see:
```
Forwarding    https://abc-123-def.ngrok.io -> http://localhost:8000
```

### 2. Register Callback in Broker Dashboard

- Go to your broker's app settings
- Set **Redirect URL** to:
  ```
  https://abc-123-def.ngrok.io/callback
  ```
- Or for Angel One:
  ```
  https://abc-123-def.ngrok.io/callback
  ```

### 3. The callback is ready at

```
GET http://localhost:8000/callback?code=AUTH_CODE&state=STATE
```

---

## API Endpoints

### Market Data (Angel One SmartAPI)

**Get Last Traded Price:**
```bash
curl http://localhost:8000/data/ltp/SBIN-EQ/3045?exchange=NSE
```

**Get Historical Candles:**
```bash
curl "http://localhost:8000/data/candles/SBIN-EQ/3045?interval=FIVE_MINUTE&from_date=2026-05-01%2009:15&to_date=2026-05-01%2015:30"
```

**Get Account Profile:**
```bash
curl http://localhost:8000/data/profile
```

### Paper Trading (Local, No Real Orders)

**Place a Trade:**
```bash
curl -X POST http://localhost:8000/trades/place \
  -H "Content-Type: application/json" \
  -d '{"symbol": "SBIN-EQ", "side": "BUY", "qty": 1, "price": 750.0}'
```

Response:
```json
{
  "status": "PAPER_FILLED",
  "order_id": "PAPER_SBIN-EQ_20260506120000",
  "symbol": "SBIN-EQ",
  "side": "BUY",
  "qty": 1,
  "price": 750.0,
  "timestamp": "2026-05-06T12:00:00.123456"
}
```

**View Trade History:**
```bash
curl http://localhost:8000/trades/history?symbol=SBIN-EQ&limit=10
```

**View P&L:**
```bash
curl http://localhost:8000/trades/pnl
```

**Cancel Trade:**
```bash
curl -X DELETE http://localhost:8000/trades/PAPER_SBIN-EQ_20260506120000
```

---

## Symbol Token Mapping

Angel One uses numeric tokens for symbols. Common NSE symbols:

| Symbol | Token |
|--------|-------|
| SBIN-EQ | 3045 |
| TCS-EQ | 3047 |
| RELIANCE-EQ | 9917 |
| INFY-EQ | 408 |
| WIPRO-EQ | 9983 |
| HDFC BANK-EQ | 1333 |

**Get full instrument master from Angel One:**
```python
# TODO: Add endpoint to fetch live tokens
```

---

## Debugging

### Check if Angel One is connected

```bash
curl http://localhost:8000/health
```

If `angel_connected: false`, check:
- `.env` credentials are correct
- Your Angel One account is active
- TOTP secret is valid (try generating a new one)

### View logs

```bash
tail -f trading.log
```

### Test Angel One client directly

```bash
python
>>> from angel_one_client import AngelOneDataClient
>>> client = AngelOneDataClient()
>>> client.login()
True
>>> client.get_ltp("NSE", "SBIN-EQ", "3045")
750.25
```

### Paper trades are in SQLite

```bash
sqlite3 trading.db
sqlite> SELECT * FROM paper_trades;
```

---

## Key Design Decisions

### Why Paper Trading?

- **Safe**: Angel One account has no balance, but code-level protection is better
- **Fast**: No network delay, instant fills for testing
- **Persistent**: Trades saved to local SQLite
- **Observable**: See all trades + P&L easily

### Why Separate Client + Broker?

- **AngelOneDataClient**: Read-only, fetches real market data
- **PaperBroker**: Simulates trades locally
- **Separation of concerns**: Easy to swap data source or add real trading later

### No Real Orders

```python
# This NEVER calls Angel One
broker.place_order("SBIN-EQ", "BUY", 1, 750.0)

# Not this (would be real)
# obj.placeOrder(...)
```

---

## Next Steps

1. ✅ Set up credentials
2. ✅ Start API server
3. ✅ Test health check
4. **Test a paper trade:**
   ```bash
   curl -X POST http://localhost:8000/trades/place \
     -H "Content-Type: application/json" \
     -d '{"symbol": "SBIN-EQ", "side": "BUY", "qty": 1, "price": 750.0}'
   ```
5. **View your P&L:**
   ```bash
   curl http://localhost:8000/trades/pnl
   ```
6. **Integrate with ZITS harvester/feature engine**

---

## Support

- Angel One SmartAPI Docs: https://www.angelone.in/open-api
- SmartAPI Python SDK: https://github.com/angelbrokerindia/smartapi-python
- ZITS Architecture: See `ARCHITECTURE.md`
