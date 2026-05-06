"""Paper trading broker - simulates trades locally without touching Angel One."""
import sqlite3
import os
from datetime import datetime
from typing import Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum
from logzero import logger

TRADING_DB = "trading.db"


class OrderStatus(Enum):
    PAPER_PENDING = "PAPER_PENDING"
    PAPER_FILLED = "PAPER_FILLED"
    PAPER_CANCELLED = "PAPER_CANCELLED"
    PAPER_REJECTED = "PAPER_REJECTED"


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass
class Trade:
    order_id: str
    symbol: str
    side: str
    qty: int
    price: float
    timestamp: str
    status: str


class PaperBroker:
    """Local paper trading without touching real broker API."""

    def __init__(self, db_path: str = TRADING_DB):
        self.db_path = db_path
        self.trades = []
        self._init_db()

    def _init_db(self):
        """Initialize SQLite database for paper trades."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS paper_trades (
                order_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                qty INTEGER NOT NULL,
                price REAL NOT NULL,
                timestamp TEXT NOT NULL,
                status TEXT NOT NULL
            )
        """)
        conn.commit()
        conn.close()
        logger.info(f"Paper broker DB initialized: {self.db_path}")

    def place_order(
        self,
        symbol: str,
        side: str,
        qty: int,
        price: float,
        order_type: str = "LIMIT"
    ) -> Dict[str, Any]:
        """Place a paper trade (no real API call)."""
        if side not in [OrderSide.BUY.value, OrderSide.SELL.value]:
            return {"status": "ERROR", "message": f"Invalid side: {side}"}

        if qty <= 0 or price <= 0:
            return {"status": "ERROR", "message": "qty and price must be > 0"}

        import uuid
        order_id = f"PAPER_{symbol}_{int(datetime.now().timestamp() * 1000)}_{uuid.uuid4().hex[:8]}"
        timestamp = datetime.now().isoformat()

        trade = Trade(
            order_id=order_id,
            symbol=symbol,
            side=side,
            qty=qty,
            price=price,
            timestamp=timestamp,
            status=OrderStatus.PAPER_FILLED.value
        )

        self.trades.append(trade)
        self._save_trade(trade)

        logger.info(f"[PAPER] {side} {qty} {symbol} @ {price} | Order: {order_id}")

        return {
            "status": OrderStatus.PAPER_FILLED.value,
            "order_id": order_id,
            "symbol": symbol,
            "side": side,
            "qty": qty,
            "price": price,
            "timestamp": timestamp
        }

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        """Cancel a paper trade."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT status FROM paper_trades WHERE order_id = ?", (order_id,))
        row = cursor.fetchone()

        if not row:
            return {"status": "ERROR", "message": f"Order not found: {order_id}"}

        if row[0] == OrderStatus.PAPER_FILLED.value:
            return {"status": "ERROR", "message": "Cannot cancel filled order"}

        cursor.execute("UPDATE paper_trades SET status = ? WHERE order_id = ?",
                      (OrderStatus.PAPER_CANCELLED.value, order_id))
        conn.commit()
        conn.close()

        logger.info(f"[PAPER] Cancelled order: {order_id}")
        return {"status": "OK", "order_id": order_id, "new_status": OrderStatus.PAPER_CANCELLED.value}

    def get_trades(self, symbol: Optional[str] = None, limit: int = 100) -> list:
        """Fetch paper trades from DB."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        if symbol:
            cursor.execute(
                "SELECT * FROM paper_trades WHERE symbol = ? ORDER BY timestamp DESC LIMIT ?",
                (symbol, limit)
            )
        else:
            cursor.execute(
                "SELECT * FROM paper_trades ORDER BY timestamp DESC LIMIT ?",
                (limit,)
            )

        rows = cursor.fetchall()
        conn.close()

        return [
            {
                "order_id": row[0],
                "symbol": row[1],
                "side": row[2],
                "qty": row[3],
                "price": row[4],
                "timestamp": row[5],
                "status": row[6]
            }
            for row in rows
        ]

    def get_pnl(self) -> Dict[str, Any]:
        """Calculate P&L from paper trades (buy vs sell)."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Group by symbol: sum(buy_qty, buy_value), sum(sell_qty, sell_value)
        cursor.execute("""
            SELECT symbol,
                   SUM(CASE WHEN side = 'BUY' THEN qty ELSE 0 END) as buy_qty,
                   SUM(CASE WHEN side = 'BUY' THEN qty * price ELSE 0 END) as buy_value,
                   SUM(CASE WHEN side = 'SELL' THEN qty ELSE 0 END) as sell_qty,
                   SUM(CASE WHEN side = 'SELL' THEN qty * price ELSE 0 END) as sell_value
            FROM paper_trades
            WHERE status = ?
            GROUP BY symbol
        """, (OrderStatus.PAPER_FILLED.value,))

        rows = cursor.fetchall()
        conn.close()

        pnl_by_symbol = {}
        total_pnl = 0

        for row in rows:
            symbol, buy_qty, buy_value, sell_qty, sell_value = row
            buy_qty = buy_qty or 0
            buy_value = buy_value or 0
            sell_qty = sell_qty or 0
            sell_value = sell_value or 0

            # P&L = (sell_value - buy_value) - unrealized loss on unsold qty
            qty_held = buy_qty - sell_qty
            cost_basis = (buy_value / buy_qty) if buy_qty > 0 else 0

            # Simple: realized P&L only
            realized_pnl = sell_value - (sell_qty * cost_basis) if buy_qty > 0 else 0

            pnl_by_symbol[symbol] = {
                "buy_qty": buy_qty,
                "buy_value": buy_value,
                "sell_qty": sell_qty,
                "sell_value": sell_value,
                "qty_held": qty_held,
                "realized_pnl": realized_pnl
            }

            total_pnl += realized_pnl

        return {"by_symbol": pnl_by_symbol, "total_realized_pnl": total_pnl}

    def _save_trade(self, trade: Trade):
        """Persist trade to DB."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO paper_trades (order_id, symbol, side, qty, price, timestamp, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (trade.order_id, trade.symbol, trade.side, trade.qty, trade.price, trade.timestamp, trade.status))
        conn.commit()
        conn.close()


if __name__ == "__main__":
    broker = PaperBroker()

    # Test: place some trades
    broker.place_order("SBIN-EQ", OrderSide.BUY.value, 1, 750.0)
    broker.place_order("SBIN-EQ", OrderSide.SELL.value, 1, 760.0)
    broker.place_order("TCS-EQ", OrderSide.BUY.value, 2, 3500.0)

    # View trades
    print("\nAll Trades:")
    for trade in broker.get_trades():
        print(trade)

    # P&L
    print("\nP&L:")
    print(broker.get_pnl())
