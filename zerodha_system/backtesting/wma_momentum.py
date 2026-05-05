import backtrader as bt
from .base_strategy import BaseZITSStrategy

class WMAMomentumStrategy(BaseZITSStrategy):
    """
    Implementation of the WMA Momentum Trend strategy.
    Rules:
    - Long if Close > WMA(9) > WMA(21) AND RSI(14) > 55 AND Volume > 1.5x 20DMA Volume
    - Exit if Price < WMA(21) OR RSI < 45 OR Trailing SL 1.5 ATR hit
    """
    params = dict(
        wma_fast=9,
        wma_slow=21,
        rsi_period=14,
        rsi_entry=55,
        rsi_exit=45,
        vol_mult=1.5,
        atr_period=14,
        trail_atr=1.5,
        time_exit=20, # days
    )

    def __init__(self):
        super().__init__()
        self.wma_fast = bt.ind.WMA(period=self.p.wma_fast)
        self.wma_slow = bt.ind.WMA(period=self.p.wma_slow)
        self.rsi      = bt.ind.RSI(period=self.p.rsi_period)
        self.atr      = bt.ind.ATR(period=self.p.atr_period)
        self.vol_sma  = bt.ind.SMA(self.data.volume, period=20)
        
        self.stop_price = None
        self.entry_bar = None

    def next(self):
        if not self.position:
            # Entry logic
            trend_align = self.data.close[0] > self.wma_fast[0] > self.wma_slow[0]
            momentum    = self.rsi[0] > self.p.rsi_entry
            vol_spike   = self.data.volume[0] > self.vol_sma[0] * self.p.vol_mult
            
            if trend_align and momentum and vol_spike:
                # Risk management: 1% risk per trade
                risk_amount = self.broker.get_cash() * self.p.risk_per_trade
                stop_loss_val = self.wma_slow[0]
                risk_per_share = self.data.close[0] - stop_loss_val
                
                if risk_per_share > 0:
                    size = int(risk_amount / risk_per_share)
                    
                    # Concentration limit check (max 10% capital)
                    max_size = int((self.broker.get_cash() * self.p.max_position_size) / self.data.close[0])
                    size = min(size, max_size)
                    
                    if size > 0:
                        self.log(f'BUY CREATE, Price: {self.data.close[0]:.2f}, Size: {size}')
                        self.order = self.buy(size=size)
                        self.stop_price = stop_loss_val
                        self.entry_bar = len(self)
        else:
            # Exit logic
            
            # 1. Trailing Stop
            trail = self.data.close[0] - self.p.trail_atr * self.atr[0]
            self.stop_price = max(self.stop_price, trail)
            
            # 2. Conditions
            trend_broken = self.data.close[0] < self.wma_slow[0]
            momentum_loss = self.rsi[0] < self.p.rsi_exit
            stop_hit = self.data.close[0] < self.stop_price
            stale_trade = (len(self) - self.entry_bar) >= self.p.time_exit
            
            if trend_broken or momentum_loss or stop_hit or stale_trade:
                reason = "Trend Broken" if trend_broken else \
                         "Momentum Loss" if momentum_loss else \
                         "Stop Hit" if stop_hit else "Stale Trade"
                self.log(f'SELL CREATE, Price: {self.data.close[0]:.2f}, Reason: {reason}')
                self.order = self.close()
