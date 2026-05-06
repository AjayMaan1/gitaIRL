"""FastAPI server for Angel One data + paper trading."""
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
import os
from dotenv import load_dotenv
from logzero import logger

from angel_one_client import AngelOneDataClient
from paper_broker import PaperBroker, OrderSide

load_dotenv()

app = FastAPI(title="ZITS Paper Trader", version="0.1.0")

# Global instances
angel_client = None
paper_broker = PaperBroker()


@app.on_event("startup")
async def startup():
    """Initialize Angel One connection on startup."""
    global angel_client
    angel_client = AngelOneDataClient()
    if not angel_client.login():
        logger.warning("Failed to connect to Angel One on startup")


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {
        "status": "ok",
        "mode": "PAPER",
        "angel_connected": angel_client.authenticated if angel_client else False
    }


# ============ Data Endpoints ============

@app.get("/data/ltp/{symbol}/{token}")
async def get_ltp(symbol: str, token: str, exchange: str = "NSE"):
    """Fetch Last Traded Price from Angel One."""
    if not angel_client or not angel_client.authenticated:
        raise HTTPException(status_code=503, detail="Angel One not connected")

    ltp = angel_client.get_ltp(exchange, symbol, token)
    if ltp is None:
        raise HTTPException(status_code=404, detail=f"LTP not found for {symbol}")

    return {"symbol": symbol, "ltp": ltp}


@app.get("/data/candles/{symbol}/{token}")
async def get_candles(
    symbol: str,
    token: str,
    interval: str = "FIVE_MINUTE",
    from_date: str = "2026-05-01 09:15",
    to_date: str = "2026-05-01 15:30",
    exchange: str = "NSE"
):
    """Fetch historical candles from Angel One."""
    if not angel_client or not angel_client.authenticated:
        raise HTTPException(status_code=503, detail="Angel One not connected")

    candles = angel_client.get_candles(exchange, symbol, token, interval, from_date, to_date)
    if candles is None:
        raise HTTPException(status_code=404, detail=f"Candles not found for {symbol}")

    return {"symbol": symbol, "interval": interval, "count": len(candles), "data": candles}


@app.get("/data/profile")
async def get_profile():
    """Fetch account profile from Angel One."""
    if not angel_client or not angel_client.authenticated:
        raise HTTPException(status_code=503, detail="Angel One not connected")

    profile = angel_client.get_profile()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")

    return profile


# ============ Paper Trading Endpoints ============

class OrderRequest(BaseModel):
    symbol: str
    side: str
    qty: int
    price: float
    order_type: str = "LIMIT"


@app.post("/trades/place")
async def place_order(order: OrderRequest):
    """Place a paper trade (no real money at risk)."""
    result = paper_broker.place_order(
        symbol=order.symbol,
        side=order.side,
        qty=order.qty,
        price=order.price,
        order_type=order.order_type
    )

    if result.get("status") == "ERROR":
        raise HTTPException(status_code=400, detail=result["message"])

    return result


@app.get("/trades/history")
async def get_trade_history(symbol: Optional[str] = None, limit: int = 100):
    """Fetch paper trade history."""
    trades = paper_broker.get_trades(symbol=symbol, limit=limit)
    return {"count": len(trades), "trades": trades}


@app.get("/trades/pnl")
async def get_pnl():
    """Fetch P&L from paper trades."""
    pnl = paper_broker.get_pnl()
    return pnl


@app.delete("/trades/{order_id}")
async def cancel_order(order_id: str):
    """Cancel a paper trade."""
    result = paper_broker.cancel_order(order_id)

    if result.get("status") == "ERROR":
        raise HTTPException(status_code=400, detail=result["message"])

    return result


# ============ OAuth Callback (for future Zerodha/Angel One auth flow) ============

@app.get("/callback")
async def oauth_callback(code: Optional[str] = None, state: Optional[str] = None):
    """OAuth callback endpoint for broker integration."""
    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code")

    logger.info(f"OAuth callback: code={code}, state={state}")
    return {"status": "callback_received", "code": code}


if __name__ == "__main__":
    import uvicorn
    host = os.getenv("FASTAPI_HOST", "127.0.0.1")
    port = int(os.getenv("FASTAPI_PORT", 8000))
    uvicorn.run(app, host=host, port=port)
