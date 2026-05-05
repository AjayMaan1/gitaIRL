import backtrader as bt
import pandas as pd
import logging
from .wma_momentum import WMAMomentumStrategy
from .data_loader import data_fetcher
from .validator import validator

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def run_backtest(symbol: str, initial_capital: float = 500000.0):
    """Runs a single-symbol backtest using the WMA Momentum strategy."""
    logger.info(f"--- Starting Backtest for {symbol} ---")
    
    # 1. Fetch Data
    df = data_fetcher.fetch_data(symbol)
    if df.empty:
        return None

    # 2. Setup Cerebro
    cerebro = bt.Cerebro()
    cerebro.addstrategy(WMAMomentumStrategy)
    
    # Convert pandas DataFrame to Backtrader Feed
    # Note: yfinance df columns are lowercase 'open', 'high', etc.
    data = bt.feeds.PandasData(dataname=df)
    cerebro.adddata(data)
    
    # 3. Setup Broker
    cerebro.broker.setcash(initial_capital)
    cerebro.broker.setcommission(commission=0.0003) # 0.03% Zerodha charges
    
    # 4. Add Analyzers
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name='sharpe', timeframe=bt.TimeFrame.Days)
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name='drawdown')
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name='trades')
    
    # 5. Run
    logger.info(f"Initial Portfolio Value: {cerebro.broker.getvalue():.2f}")
    results = cerebro.run()
    strat = results[0]
    
    # 6. Extract Results
    final_value = cerebro.broker.getvalue()
    pnl = final_value - initial_capital
    return_pct = (pnl / initial_capital) * 100
    
    dd = strat.analyzers.drawdown.get_analysis()
    sharpe = strat.analyzers.sharpe.get_analysis()
    ta = strat.analyzers.trades.get_analysis()
    
    # Calculate Profit Factor
    won = ta.get('won', {}).get('pnl', {}).get('total', 0)
    lost = abs(ta.get('lost', {}).get('pnl', {}).get('total', 0))
    profit_factor = won / lost if lost > 0 else 1.0
    
    metrics = {
        "symbol": symbol,
        "initial_capital": initial_capital,
        "final_value": round(final_value, 2),
        "total_return_pct": round(return_pct, 2),
        "max_drawdown_pct": round(-dd.get('max', {}).get('drawdown', 0), 2),
        "sharpe_ratio": round(sharpe.get('sharperatio', 0) or 0, 2),
        "win_rate_pct": round((ta.get('won', {}).get('total', 0) / ta.get('total', {}).get('total', 1)) * 100, 2),
        "profit_factor": round(profit_factor, 2),
        "total_trades": ta.get('total', {}).get('total', 0)
    }
    
    logger.info(f"Final Portfolio Value: {final_value:.2f}")
    
    # 7. Validate
    report = validator.validate(metrics)
    return metrics, report

if __name__ == "__main__":
    results, report = run_backtest("RELIANCE")
    print("\nBACKTEST METRICS:")
    print(results)
    print("\nVALIDATION REPORT:")
    print(report)
