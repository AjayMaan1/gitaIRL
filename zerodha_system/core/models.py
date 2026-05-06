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


class StrategyCandidate(Base):
    __tablename__ = "strategy_candidates"

    id                  = Column(Integer, primary_key=True, index=True)
    strategy_name       = Column(String, nullable=False, index=True)
    strategy_json       = Column(String)
    archetype_cluster   = Column(String)
    allowed_regimes     = Column(String)
    blocked_regimes     = Column(String)
    created_at          = Column(DateTime, default=datetime.utcnow)
    status              = Column(String, default="PENDING")
    in_sample_sharpe    = Column(Float, nullable=True)
    oos_sharpe          = Column(Float, nullable=True)
    robustness_score    = Column(Float, nullable=True)
    max_drawdown        = Column(Float, nullable=True)
    trade_count         = Column(Integer, nullable=True)
    profit_factor       = Column(Float, nullable=True)
    promoted            = Column(Boolean, default=False)

    def __repr__(self):
        return f"<StrategyCandidate(id={self.id}, name='{self.strategy_name}', status='{self.status}', oos_sharpe={self.oos_sharpe})>"


class StrategyRun(Base):
    __tablename__ = "strategy_runs"

    id              = Column(Integer, primary_key=True, index=True)
    candidate_id    = Column(Integer, index=True)
    symbol          = Column(String, index=True)
    start_date      = Column(String)
    end_date        = Column(String)
    sharpe          = Column(Float, nullable=True)
    drawdown        = Column(Float, nullable=True)
    pnl             = Column(Float, nullable=True)
    trade_count     = Column(Integer, nullable=True)
    regime          = Column(String, nullable=True)

    def __repr__(self):
        return f"<StrategyRun(id={self.id}, candidate={self.candidate_id}, symbol='{self.symbol}', pnl={self.pnl})>"


class StrategyAssignment(Base):
    __tablename__ = "strategy_assignments"

    id                  = Column(Integer, primary_key=True, index=True)
    symbol              = Column(String, index=True, nullable=False)
    strategy_id         = Column(Integer, index=True)
    archetype_cluster   = Column(String)
    active              = Column(Boolean, default=True)
    promoted_at         = Column(DateTime, nullable=True)
    version             = Column(String)
    previous_strategy_id = Column(Integer, nullable=True)
    rollback_reason     = Column(String, nullable=True)

    def __repr__(self):
        return f"<StrategyAssignment(symbol='{self.symbol}', strategy={self.strategy_id}, active={self.active})>"


class StrategyConfig(Base):
    __tablename__ = "strategy_configs"

    id              = Column(Integer, primary_key=True, index=True)
    strategy_id     = Column(Integer, index=True)
    config_json     = Column(String)
    version         = Column(String)
    created_at      = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<StrategyConfig(id={self.id}, strategy={self.strategy_id}, version='{self.version}')>"


class IdeaTrade(Base):
    __tablename__ = "idea_trades"

    id                   = Column(Integer, primary_key=True, index=True)
    candidate_id         = Column(Integer, index=True)
    symbol               = Column(String, index=True)
    entry_time           = Column(DateTime)
    entry_price          = Column(Float)
    exit_time            = Column(DateTime, nullable=True)
    exit_price           = Column(Float, nullable=True)
    stop_loss            = Column(Float)
    target               = Column(Float)
    pnl                  = Column(Float, nullable=True)
    pnl_pct              = Column(Float, nullable=True)
    regime               = Column(String)
    status               = Column(String, default="OPEN")
    primary_signal       = Column(String)
    supporting_signals   = Column(String)
    signal_weights       = Column(String)
    features_json        = Column(String)
    return_1h            = Column(Float, nullable=True)
    return_1d            = Column(Float, nullable=True)
    return_3d            = Column(Float, nullable=True)
    return_5d            = Column(Float, nullable=True)
    return_10d           = Column(Float, nullable=True)
    virtual_capital_used = Column(Float, nullable=True)

    def __repr__(self):
        return f"<IdeaTrade(id={self.id}, candidate={self.candidate_id}, symbol='{self.symbol}', pnl_pct={self.pnl_pct})>"


class IdeaScoreboard(Base):
    __tablename__ = "idea_scoreboard"

    candidate_id         = Column(Integer, primary_key=True, index=True)
    total_trades         = Column(Integer, default=0)
    win_rate             = Column(Float, nullable=True)
    avg_win              = Column(Float, nullable=True)
    avg_loss             = Column(Float, nullable=True)
    expectancy           = Column(Float, nullable=True)
    profit_factor        = Column(Float, nullable=True)
    sharpe               = Column(Float, nullable=True)
    max_drawdown         = Column(Float, nullable=True)
    win_rate_stability   = Column(Float, nullable=True)
    regime_consistency   = Column(Float, nullable=True)
    normalized_score     = Column(Float, nullable=True)
    status               = Column(String, default="ACTIVE")
    best_regime          = Column(String, nullable=True)
    worst_regime         = Column(String, nullable=True)
    best_cluster         = Column(String, nullable=True)
    last_updated         = Column(DateTime)
    cooldown_until       = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<IdeaScoreboard(candidate={self.candidate_id}, score={self.normalized_score}, status='{self.status}')>"


class TradeDecision(Base):
    __tablename__ = "trade_decisions"

    id                       = Column(Integer, primary_key=True, index=True)
    timestamp                = Column(DateTime, default=datetime.utcnow)
    symbol                   = Column(String, index=True)
    mode                     = Column(String)
    selected_candidate_id    = Column(Integer, nullable=True)
    rejected_candidate_ids   = Column(String)
    decision                 = Column(String)
    reason_json              = Column(String)
    features_json            = Column(String)
    regime                   = Column(String)

    def __repr__(self):
        return f"<TradeDecision(symbol='{self.symbol}', mode='{self.mode}', decision='{self.decision}')>"
