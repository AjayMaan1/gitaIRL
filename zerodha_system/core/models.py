from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean
from datetime import datetime
from .database import Base


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True)
    sector = Column(String, nullable=True)
    entry_date = Column(DateTime, default=datetime.utcnow)
    entry_price = Column(Float)
    quantity = Column(Integer)
    target_price = Column(Float)
    stop_loss = Column(Float)

    # Strategy Metadata
    strategy_id = Column(String, index=True) # e.g. "momentum_v3"
    strategy_family = Column(String)         # e.g. "momentum"
    strategy_variant = Column(String)        # e.g. "ema_volume_breakout"
    entry_score = Column(Float)
    entry_signals = Column(String)           # JSON string of signals list
    
    # Regime Metadata (at entry)
    regime_context = Column(String)          # JSON string: vix, session, market_phase, etc.
    
    # Trade State
    trade_type = Column(String, nullable=True)           # "INTRADAY", "SWING", etc.
    is_active = Column(Boolean, default=True)
    exit_date = Column(DateTime, nullable=True)
    exit_price = Column(Float, nullable=True)
    pnl = Column(Float, default=0.0)
    exit_reason = Column(String, nullable=True) # "TARGET", "STOP_LOSS", "MARKET_CLOSE", etc.
    r_multiple = Column(Float, nullable=True)

    # Post-Trade Learning (Attribution)
    trade_quality = Column(String, nullable=True) # GOOD_TRADE_GOOD_OUTCOME, etc.
    failure_reason = Column(String, nullable=True)
    mae = Column(Float, nullable=True)           # Max Adverse Excursion
    mfe = Column(Float, nullable=True)           # Max Favourable Excursion
    hold_duration_min = Column(Integer, nullable=True)
    
    # Counterfactuals (JSON string)
    counterfactuals = Column(String, nullable=True) # "if_exit_at_30min", "if_trailing_stop", etc.

    # Shadow Model Data (JSON string)
    shadow_data = Column(String, nullable=True)   # what shadow models would have done

    # Learning Metadata (JSON string)
    learning_metadata = Column(String, nullable=True) # entry params, window, vix at entry

    # Market context at entry (for regime-specific analysis)
    market_window_at_entry = Column(String, nullable=True)  # POWER_1, CHOP, POWER_2, etc.

    def __repr__(self):
        return f"<PaperTrade(symbol='{self.symbol}', entry_price={self.entry_price}, pnl={self.pnl})>"


class SymbolParameters(Base):
    __tablename__ = "symbol_parameters"

    id               = Column(Integer, primary_key=True, index=True)
    symbol           = Column(String, index=True, unique=True, nullable=False)
    wma_fast         = Column(Integer, nullable=False)
    wma_slow         = Column(Integer, nullable=False)
    rsi_entry        = Column(Integer, nullable=False)
    sharpe           = Column(Float, nullable=False)
    robustness_score = Column(Float, nullable=False)
    validated_at     = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<SymbolParameters(symbol='{self.symbol}', fast={self.wma_fast}, slow={self.wma_slow}, rsi={self.rsi_entry})>"


class TradeAnalytics(Base):
    __tablename__ = "trade_analytics"

    id             = Column(Integer, primary_key=True, index=True)
    date           = Column(String, index=True, nullable=False)   # YYYY-MM-DD
    segment_type   = Column(String, nullable=False)               # TIME_WINDOW | SIGNAL_STRENGTH | EXIT_REASON
    segment_value  = Column(String, nullable=False)
    trade_count    = Column(Integer, nullable=False)
    win_count      = Column(Integer, nullable=False)
    total_r        = Column(Float, nullable=False)
    win_rate_pct   = Column(Float, nullable=False)
    avg_r_multiple = Column(Float, nullable=False)
    generated_at   = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<TradeAnalytics(date='{self.date}', type='{self.segment_type}', value='{self.segment_value}', win_rate={self.win_rate_pct}%)>"
