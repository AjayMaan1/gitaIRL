"""
Strategy grammar: building blocks for signal composition and structure discovery.
Defines signal types that can be combined into entry/exit rules.
"""

TREND = [
    "ema_cross",         # fast EMA > slow EMA
    "price_above_ema",   # price > EMA 200
    "adx_trend",         # ADX > 25 (strong trend)
    "supertrend",        # Supertrend green
    "moving_avg_alignment"  # 20 > 50 > 200
]

MEAN_REVERSION = [
    "rsi_oversold",      # RSI < 30
    "bollinger_reversion",  # price < lower band
    "stoch_reversal",    # StochRSI < 20
    "price_below_ma",    # price < 20-day MA
    "volume_divergence"  # price low but volume high
]

BREAKOUT = [
    "donchian_breakout",     # price > 20-day high
    "range_breakout",        # close > 3-day range high
    "volume_breakout",       # volume > 2x 20-day avg with directional move
    "opening_range_breakout",  # price > ORB level
    "volatility_breakout"    # ATR expansion
]

VOLATILITY = [
    "atr_expansion",     # ATR trending up
    "bb_squeeze",        # BB width < 20-day median width
    "low_vol_compression",  # vol recently compressed
    "vix_spike",         # VIX up sharply
    "iv_expansion"       # implied vol rising
]

VOLUME = [
    "vwap_deviation",    # price > VWAP + ATR
    "obv_divergence",    # price trending but OBV not
    "cmf_positive",      # Chaikin Money Flow > 0
    "delivery_pct_spike",   # delivery % > 1.5x 20d median
    "volume_profile_support"  # price near POC
]

ALPHA = [
    "fresh_news_catalyst",   # announcement/earnings
    "bulk_deal_velocity",    # institutional buying acceleration
    "rs_leader",             # relative strength vs benchmark
    "promoter_buying",       # insider buying activity
    "earnings_beat",         # beat expectations
    "pcr_buildup",           # put-call ratio trend
    "unusual_oi"             # OI buildup in options
]

# Entry template structure (simplified definition)
ENTRY_STRUCTURE = {
    "primary_signal": "from TREND/BREAKOUT/MEAN_REVERSION/ALPHA",
    "volume_filter": "from VOLUME (required)",
    "alpha_gate": "optional from ALPHA (0/1)",
    "confluence": "optional list of supporting signals"
}

# Exit structure
EXIT_STRUCTURE = {
    "fixed_target": "float (R multiple)",
    "trailing_stop": "float (ATR multiplier)",
    "trend_invalidated": "bool (exit if trend reverses)",
    "time_stop": "optional int (hours)"
}

# Risk structure
RISK_STRUCTURE = {
    "max_position_size": "% of capital",
    "max_loss_per_trade": "% of capital",
    "max_correlation": "max corr to other positions"
}

# Filter structure
FILTER_STRUCTURE = {
    "regime_gate": "list of allowed regimes",
    "sector_gate": "optional sector whitelist",
    "liquidity_gate": "min avg volume"
}
