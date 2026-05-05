import pandas as pd
import logging
from typing import Callable

logger = logging.getLogger(__name__)

class Position:
    def __init__(self, symbol: str, quantity: int, entry_price: float, side: str):
        self.symbol = symbol
        self.quantity = quantity
        self.entry_price = entry_price
        self.side = side  # "LONG" or "SHORT"

class BacktestEngine:
    """A simplified Event-Driven Backtesting Engine."""
    
    def __init__(self, initial_capital: float = 100000.0, slippage: float = 0.001, commission: float = 0.0005):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.slippage = slippage
        self.commission = commission
        
        self.positions = {} # symbol -> Position
        self.trades = []
        self.equity_curve = []

    def execute_trade(self, date: pd.Timestamp, symbol: str, side: str, quantity: int, price: float, reason: str = ""):
        # Apply slippage
        exec_price = price * (1 + self.slippage) if side == "LONG" else price * (1 - self.slippage)
        
        # Calculate cost
        trade_value = exec_price * quantity
        cost = trade_value * self.commission
        
        # Determine if opening or closing
        if symbol in self.positions:
            pos = self.positions[symbol]
            if pos.side != side:
                # Closing position (simplified: assuming full close)
                pnl = (exec_price - pos.entry_price) * quantity if pos.side == "LONG" else (pos.entry_price - exec_price) * quantity
                self.capital += pnl - cost
                self.trades.append({
                    "date": date, "symbol": symbol, "side": side, "action": "CLOSE", 
                    "quantity": quantity, "price": exec_price, "pnl": pnl, "reason": reason
                })
                del self.positions[symbol]
            else:
                # Adding to position (unsupported in this simplified version)
                pass
        else:
            # Opening position
            self.positions[symbol] = Position(symbol, quantity, exec_price, side)
            self.capital -= cost # just pay commission on open
            self.trades.append({
                "date": date, "symbol": symbol, "side": side, "action": "OPEN", 
                "quantity": quantity, "price": exec_price, "reason": reason
            })

    def run(self, df: pd.DataFrame, strategy_func: Callable):
        """
        Runs the backtest.
        `df` must have a DatetimeIndex and standard OHLCV.
        `strategy_func` receives (current_row, engine) and makes decisions.
        """
        self.capital = self.initial_capital
        self.positions.clear()
        self.trades.clear()
        self.equity_curve.clear()

        for date, row in df.iterrows():
            strategy_func(date, row, self)
            
            # Mark to market equity
            open_pnl = 0
            for sym, pos in self.positions.items():
                current_price = row['close']
                if pos.side == "LONG":
                    open_pnl += (current_price - pos.entry_price) * pos.quantity
                else:
                    open_pnl += (pos.entry_price - current_price) * pos.quantity
                    
            self.equity_curve.append({
                "date": date,
                "equity": self.capital + open_pnl
            })

        return self.get_results()

    def get_results(self) -> dict:
        if not self.equity_curve:
            return {}
            
        eq_df = pd.DataFrame(self.equity_curve).set_index("date")
        final_equity = eq_df['equity'].iloc[-1]
        total_return = (final_equity - self.initial_capital) / self.initial_capital
        
        # Calculate max drawdown
        eq_df['high_water_mark'] = eq_df['equity'].cummax()
        eq_df['drawdown'] = (eq_df['equity'] - eq_df['high_water_mark']) / eq_df['high_water_mark']
        max_drawdown = eq_df['drawdown'].min()

        winning_trades = sum(1 for t in self.trades if t.get('pnl', 0) > 0)
        losing_trades = sum(1 for t in self.trades if t.get('pnl', 0) <= 0 and 'pnl' in t)
        total_closed = winning_trades + losing_trades
        win_rate = winning_trades / total_closed if total_closed > 0 else 0

        return {
            "initial_capital": self.initial_capital,
            "final_equity": final_equity,
            "total_return_pct": total_return * 100,
            "max_drawdown_pct": max_drawdown * 100,
            "total_trades": total_closed,
            "win_rate": win_rate * 100
        }
