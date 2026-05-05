import vectorbt as vbt
import numpy as np
import pandas as pd
import logging
from .data_loader import data_fetcher

logger = logging.getLogger(__name__)

class StrategyOptimizer:
    """
    Uses VectorBT for high-speed parameter optimization and walk-forward validation.
    Matches the core EMA cross + RSI momentum strategy.
    """
    
    def optimize_wma(self, symbol: str, initial_capital: float = 500000.0):
        """
        Sweeps EMA fast/slow periods and RSI entry thresholds.
        Note: Using 'wma' naming to match DB schema, but logic uses EMA as per strategy.
        """
        logger.info(f"Starting VectorBT Optimization for {symbol}...")
        df = data_fetcher.fetch_data(symbol)
        if df.empty or len(df) < 50:
            return None
            
        close = df['close'].astype(float)
        
        # Define parameter ranges
        fast_range = np.arange(7, 15, 2)    # 7, 9, 11, 13
        slow_range = np.arange(18, 28, 2)   # 18, 20, 22, 24, 26
        rsi_range = np.arange(50, 65, 5)    # 50, 55, 60
        
        best_sharpe = -np.inf
        best_params = None
        
        # Pre-calculate RSI as it only depends on one parameter (fixed at 14 in strategy)
        rsi_all = vbt.talib('RSI').run(close, timeperiod=14).real
        
        for fast in fast_range:
            ema_f = vbt.talib('EMA').run(close, timeperiod=int(fast)).real
            for slow in slow_range:
                ema_s = vbt.talib('EMA').run(close, timeperiod=int(slow)).real
                for rsi_val in rsi_range:
                    # Logic matches core of IntradayAnalyzer.score_intraday
                    # Entry: EMA_fast > EMA_slow AND RSI > rsi_threshold
                    entries = (ema_f > ema_s) & (rsi_all > rsi_val)
                    # Exit: EMA_fast < EMA_slow (simplified cross-back)
                    exits = (ema_f < ema_s)
                    
                    pf = vbt.Portfolio.from_signals(close, entries, exits, init_cash=initial_capital, fees=0.001, freq='1D')
                    sharpe = pf.sharpe_ratio()
                    
                    if not np.isnan(sharpe) and sharpe > best_sharpe:
                        best_sharpe = sharpe
                        best_params = {"fast": int(fast), "slow": int(slow), "rsi": int(rsi_val), "sharpe": float(sharpe)}
                        
        if best_params:
            logger.info(f"Optimization Complete. Best Params: {best_params}")
        return best_params

    def walk_forward_validation(self, symbol: str):
        """
        Splits data into In-Sample and Out-of-Sample to test robustness.
        """
        logger.info(f"Starting Walk-Forward Validation for {symbol}...")
        df = data_fetcher.fetch_data(symbol)
        if df.empty or len(df) < 100:
            return None
            
        # Split 70/30
        split_idx = int(len(df) * 0.7)
        is_df = df.iloc[:split_idx]
        oos_df = df.iloc[split_idx:]
        
        # 1. Optimize on IS
        best_is_params = self.optimize_wma_on_df(is_df)
        if not best_is_params or best_is_params['sharpe'] <= 0:
            return None
        
        # 2. Test on OOS
        oos_results = self.test_params_on_df(oos_df, best_is_params)
        
        return {
            "is_params": best_is_params,
            "oos_sharpe": oos_results['sharpe'],
            "oos_return": oos_results['return'],
            "robustness_score": oos_results['sharpe'] / best_is_params['sharpe'] if best_is_params['sharpe'] > 0 else 0
        }

    def optimize_wma_on_df(self, df: pd.DataFrame):
        """Helper to find best params on a specific dataframe slice."""
        if len(df) < 50: return None
        close = df['close'].astype(float)
        fast_range = np.arange(7, 15, 2)
        slow_range = np.arange(18, 28, 2)
        rsi_range = np.arange(50, 65, 5)
        
        rsi_all = vbt.talib('RSI').run(close, timeperiod=14).real
        
        best_sharpe = -np.inf
        best_params = None
        
        for fast in fast_range:
            ema_f = vbt.talib('EMA').run(close, timeperiod=int(fast)).real
            for slow in slow_range:
                ema_s = vbt.talib('EMA').run(close, timeperiod=int(slow)).real
                for rsi_val in rsi_range:
                    entries = (ema_f > ema_s) & (rsi_all > rsi_val)
                    exits = (ema_f < ema_s)
                    
                    pf = vbt.Portfolio.from_signals(close, entries, exits, init_cash=500000, fees=0.001, freq='1D')
                    sharpe = pf.sharpe_ratio()
                    
                    if not np.isnan(sharpe) and sharpe > best_sharpe:
                        best_sharpe = sharpe
                        best_params = {"fast": int(fast), "slow": int(slow), "rsi": int(rsi_val), "sharpe": float(sharpe)}
        return best_params

    def test_params_on_df(self, df: pd.DataFrame, params: dict):
        """Helper to test specific params on a dataframe slice."""
        close = df['close'].astype(float)
        ema_f = vbt.talib('EMA').run(close, timeperiod=params['fast']).real
        ema_s = vbt.talib('EMA').run(close, timeperiod=params['slow']).real
        rsi_all = vbt.talib('RSI').run(close, timeperiod=14).real
        
        entries = (ema_f > ema_s) & (rsi_all > params['rsi'])
        exits = (ema_f < ema_s)
        
        pf = vbt.Portfolio.from_signals(close, entries, exits, init_cash=500000, fees=0.001, freq='1D')
        return {
            "sharpe": float(pf.sharpe_ratio()) if not np.isnan(pf.sharpe_ratio()) else 0.0,
            "return": float(pf.total_return()) * 100
        }

optimizer = StrategyOptimizer()
