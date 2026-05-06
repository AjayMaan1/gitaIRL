"""
3 hand-written seed strategy templates for the Idea Harvester.
Each template is a complete strategy definition ready for Optuna parameter search.
"""

SEED_TEMPLATES = [
    {
        "name": "momentum_breakout_v1",
        "description": "EMA crossover + volume breakout, trending archetype",
        "archetype_cluster": "trending",
        "allowed_regimes": ["RISK_ON", "NEUTRAL"],
        "blocked_regimes": ["RISK_OFF", "DANGER"],
        "entry": {
            "primary": "ema_cross",
            "volume_filter": "volume_breakout",
            "alpha_gate": None,
            "confluence": ["price_above_ema"]
        },
        "exit": {
            "fixed_target": 2.0,  # R multiple
            "trailing_stop": 1.5,  # ATR multiplier
            "time_stop": 240  # 4 hours for intraday
        },
        "risk": {
            "max_position_size": 0.05,
            "max_loss_per_trade": 0.01,
            "max_correlation": 0.6
        },
        "filter": {
            "regime_gate": ["RISK_ON", "NEUTRAL"],
            "liquidity_gate": 1000000,
            "sector_gate": None
        },
        "parameters_to_tune": {
            "ema_fast_range": [7, 9, 11, 13, 15],
            "ema_slow_range": [18, 20, 22, 24, 26],
            "volume_threshold": [1.5, 2.0, 2.5, 3.0],
            "atr_multiple": [1.0, 1.5, 2.0]
        }
    },
    {
        "name": "mean_reversion_bounce_v1",
        "description": "RSI oversold + Bollinger reversion, mean-reverting archetype",
        "archetype_cluster": "mean_reverting",
        "allowed_regimes": ["NEUTRAL"],
        "blocked_regimes": ["RISK_ON", "RISK_OFF", "DANGER"],
        "entry": {
            "primary": "rsi_oversold",
            "volume_filter": "obv_divergence",
            "alpha_gate": None,
            "confluence": ["bollinger_reversion"]
        },
        "exit": {
            "fixed_target": 1.5,
            "trailing_stop": 1.0,
            "time_stop": 120  # 2 hours
        },
        "risk": {
            "max_position_size": 0.04,
            "max_loss_per_trade": 0.008,
            "max_correlation": 0.5
        },
        "filter": {
            "regime_gate": ["NEUTRAL"],
            "liquidity_gate": 500000,
            "sector_gate": None
        },
        "parameters_to_tune": {
            "rsi_threshold": [25, 30, 35],
            "rsi_lookback": [14, 21, 28],
            "bb_std_dev": [1.5, 2.0, 2.5],
            "exit_profit_target": [1.0, 1.5, 2.0]
        }
    },
    {
        "name": "catalyst_gap_v1",
        "description": "News catalyst + volume surge, event-driven archetype",
        "archetype_cluster": "event_driven",
        "allowed_regimes": ["RISK_ON"],
        "blocked_regimes": ["RISK_OFF", "DANGER"],
        "entry": {
            "primary": "fresh_news_catalyst",
            "volume_filter": "volume_breakout",
            "alpha_gate": "bulk_deal_velocity",
            "confluence": ["price_above_ema"]
        },
        "exit": {
            "fixed_target": 3.0,
            "trailing_stop": 2.0,
            "time_stop": 60  # 1 hour catalyst decay
        },
        "risk": {
            "max_position_size": 0.03,
            "max_loss_per_trade": 0.01,
            "max_correlation": 0.4
        },
        "filter": {
            "regime_gate": ["RISK_ON"],
            "liquidity_gate": 2000000,
            "sector_gate": None
        },
        "parameters_to_tune": {
            "catalyst_confidence_threshold": [0.6, 0.7, 0.8],
            "smart_money_threshold": [0.5, 0.65, 0.8],
            "volume_spike_multiplier": [2.0, 2.5, 3.0],
            "entry_within_minutes": [5, 10, 15]
        }
    }
]

# Export as dict keyed by name for easy lookup
TEMPLATES_BY_NAME = {t["name"]: t for t in SEED_TEMPLATES}
