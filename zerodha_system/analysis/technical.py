import pandas as pd
import numpy as np
import talib

class TechnicalIndicators:
    """Computes technical indicators using TA-Lib."""

    @staticmethod
    def add_vwap(df: pd.DataFrame) -> pd.DataFrame:
        """
        Add Volume Weighted Average Price.
        TA-Lib doesn't have VWAP, so we compute it manually.
        """
        if not all(col in df.columns for col in ['high', 'low', 'close', 'volume']):
            return df
        
        typical_price = (df['high'] + df['low'] + df['close']) / 3
        df['vwap'] = (typical_price * df['volume']).cumsum() / df['volume'].cumsum()
        return df

    @staticmethod
    def add_emas(df: pd.DataFrame, periods=[9, 21, 50, 200]) -> pd.DataFrame:
        """Add Exponential Moving Averages using TA-Lib."""
        for period in periods:
            df[f'ema_{period}'] = talib.EMA(df['close'], timeperiod=period)
        return df

    @staticmethod
    def add_rsi(df: pd.DataFrame, length=14) -> pd.DataFrame:
        """Add Relative Strength Index using TA-Lib."""
        df['rsi'] = talib.RSI(df['close'], timeperiod=length)
        return df

    @staticmethod
    def add_macd(df: pd.DataFrame, fast=12, slow=26, signal=9) -> pd.DataFrame:
        """Add MACD using TA-Lib."""
        macd, macdsignal, macdhist = talib.MACD(df['close'], fastperiod=fast, slowperiod=slow, signalperiod=signal)
        df['macd'] = macd
        df['macdsignal'] = macdsignal
        df['macdhist'] = macdhist
        return df

    @staticmethod
    def add_bollinger_bands(df: pd.DataFrame, length=20, std=2) -> pd.DataFrame:
        """Add Bollinger Bands using TA-Lib."""
        upper, middle, lower = talib.BBANDS(df['close'], timeperiod=length, nbdevup=std, nbdevdn=std, matype=0)
        df['bb_upper'] = upper
        df['bb_middle'] = middle
        df['bb_lower'] = lower
        return df

    @staticmethod
    def add_atr(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """Add Average True Range using TA-Lib."""
        df['atr'] = talib.ATR(df['high'], df['low'], df['close'], timeperiod=period)
        return df

    @staticmethod
    def add_camarilla_pivots(df: pd.DataFrame) -> pd.DataFrame:
        """Add Camarilla pivot levels based on the previous session's H/L/C."""
        prev = df[['high', 'low', 'close']].shift(1)
        spread = prev['high'] - prev['low']
        df['cam_h4'] = prev['close'] + spread * 1.1 / 2
        df['cam_h3'] = prev['close'] + spread * 1.1 / 4
        df['cam_l3'] = prev['close'] - spread * 1.1 / 4
        df['cam_l4'] = prev['close'] - spread * 1.1 / 2
        return df

    @staticmethod
    def add_relative_strength(df: pd.DataFrame, benchmark_df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
        """Add price-ratio relative strength vs a benchmark (e.g. Nifty 50)."""
        bench = benchmark_df['close'].reindex(df.index, method='ffill')
        stock_ret = df['close'] / df['close'].shift(period)
        bench_ret = bench / bench.shift(period)
        df['rel_strength'] = (stock_ret / bench_ret) - 1
        return df

    @staticmethod
    def add_dma(df: pd.DataFrame, periods: list = None) -> pd.DataFrame:
        """Add Simple Moving Averages (DMA) for the given periods."""
        if periods is None:
            periods = [20, 50, 200]
        for p in periods:
            df[f'sma_{p}'] = talib.SMA(df['close'], timeperiod=p)
        return df

    @staticmethod
    def add_macd_extended(df: pd.DataFrame) -> pd.DataFrame:
        """Add MACD plus a boolean flag for histogram turning positive, and EMA 200."""
        df = TechnicalIndicators.add_macd(df)
        df['macd_hist_positive'] = (df['macdhist'] > 0) & (df['macdhist'] > df['macdhist'].shift(1))
        df['ema_200'] = talib.EMA(df['close'], timeperiod=200)
        return df

    @staticmethod
    def add_supertrend(df: pd.DataFrame, period: int = 10, factor: float = 3.0) -> pd.DataFrame:
        """
        Supertrend indicator (ATR-based trend filter).
        Green (supertrend_green=True)  → only take long trades.
        Red  (supertrend_green=False) → avoid longs / consider shorts.
        """
        if not all(c in df.columns for c in ['high', 'low', 'close']):
            return df
        atr = talib.ATR(df['high'], df['low'], df['close'], timeperiod=period)
        hl2 = (df['high'] + df['low']) / 2
        upper = hl2 + factor * atr
        lower = hl2 - factor * atr

        supertrend = pd.Series(index=df.index, dtype=float)
        direction = pd.Series(index=df.index, dtype=bool)  # True = green/long

        for i in range(len(df)):
            if i < period:
                supertrend.iloc[i] = float('nan')
                direction.iloc[i] = True
                continue
            prev_st = supertrend.iloc[i - 1]
            prev_dir = direction.iloc[i - 1]
            close = df['close'].iloc[i]

            # Upper band: only move down, never up
            if pd.isna(prev_st):
                cur_upper = upper.iloc[i]
                cur_lower = lower.iloc[i]
            elif prev_dir:  # was green
                cur_lower = max(lower.iloc[i], prev_st) if not pd.isna(lower.iloc[i]) else lower.iloc[i]
                cur_upper = upper.iloc[i]
            else:           # was red
                cur_upper = min(upper.iloc[i], prev_st) if not pd.isna(upper.iloc[i]) else upper.iloc[i]
                cur_lower = lower.iloc[i]

            if prev_dir and close < cur_lower:
                direction.iloc[i] = False
                supertrend.iloc[i] = cur_upper
            elif not prev_dir and close > cur_upper:
                direction.iloc[i] = True
                supertrend.iloc[i] = cur_lower
            else:
                direction.iloc[i] = prev_dir
                supertrend.iloc[i] = cur_lower if prev_dir else cur_upper

        df['supertrend_val'] = supertrend.round(2)
        df['supertrend_green'] = direction
        return df

    @staticmethod
    def add_obv(df: pd.DataFrame) -> pd.DataFrame:
        """
        On-Balance Volume (OBV) and a 5-period slope for divergence detection.
        Rising OBV = smart money accumulating.
        """
        if not all(c in df.columns for c in ['close', 'volume']):
            return df
        df['obv'] = talib.OBV(df['close'], df['volume'])
        # 5-period rate-of-change as slope proxy
        df['obv_slope'] = df['obv'].diff(5)
        return df

    @staticmethod
    def add_stochastic_rsi(df: pd.DataFrame, rsi_len: int = 14, k: int = 3, d: int = 3) -> pd.DataFrame:
        """
        Stochastic RSI: Stochastic applied to RSI, then smoothed.
        %K crossing %D from below 20 in uptrend = buy timing signal.
        """
        if 'close' not in df.columns:
            return df
        rsi = talib.RSI(df['close'], timeperiod=rsi_len)
        stoch_len = rsi_len
        rsi_min = rsi.rolling(stoch_len).min()
        rsi_max = rsi.rolling(stoch_len).max()
        rsi_range = rsi_max - rsi_min
        raw_k = 100 * (rsi - rsi_min) / rsi_range.replace(0, float('nan'))
        df['stochrsi_k'] = raw_k.rolling(k).mean().round(2)
        df['stochrsi_d'] = df['stochrsi_k'].rolling(d).mean().round(2)
        return df

    @staticmethod
    def add_vwap_bands(df: pd.DataFrame) -> pd.DataFrame:
        """
        VWAP with ±1 standard deviation bands.
        vwap_upper = VWAP + 1 SD  (price extended above = chasing)
        vwap_lower = VWAP - 1 SD  (price here + reversal candle = high-prob long)
        Designed for intraday (15-min) data.
        """
        if not all(c in df.columns for c in ['high', 'low', 'close', 'volume']):
            return df
        tp = (df['high'] + df['low'] + df['close']) / 3
        cum_vol = df['volume'].cumsum()
        vwap = (tp * df['volume']).cumsum() / cum_vol
        # Rolling std of (typical_price - vwap) weighted by volume
        deviation = tp - vwap
        variance = (deviation ** 2 * df['volume']).cumsum() / cum_vol
        std = variance ** 0.5
        df['vwap'] = vwap.round(2)
        df['vwap_upper'] = (vwap + std).round(2)
        df['vwap_lower'] = (vwap - std).round(2)
        return df

    @staticmethod
    def add_relative_volume(df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
        """
        Relative Volume (RVOL) Percentile.
        Calculates where current volume sits relative to the last 'period' days.
        Used as an orthogonal feature to complement trend.
        """
        if 'volume' not in df.columns:
            return df
        
        def calc_pct(s):
            if len(s) < period: return 50.0
            last = s.iloc[-1]
            return (s < last).mean() * 100.0

        df['rel_vol_pct'] = df['volume'].rolling(window=period).apply(calc_pct, raw=False).round(1)
        return df

    @staticmethod
    def compute_all_primary(df: pd.DataFrame) -> pd.DataFrame:
        """Computes all primary indicators defined in the plan."""
        df = TechnicalIndicators.add_vwap(df)
        df = TechnicalIndicators.add_emas(df)
        df = TechnicalIndicators.add_rsi(df)
        df = TechnicalIndicators.add_relative_volume(df)
        return df
