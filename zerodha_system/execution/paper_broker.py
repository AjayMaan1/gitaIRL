import logging
from datetime import datetime, date, timedelta
from sqlalchemy.orm import Session
from core.models import PaperTrade
from core.database import SessionLocal, Base, engine

logger = logging.getLogger(__name__)

# Fraction of position to close at T1; remainder runs to T2 or breakeven stop.
T1_CLOSE_FRACTION = 0.5

def get_dynamic_slippage(price: float, quantity: int, is_stop_exit: bool = False, symbol: str = None) -> float:
    """
    Advanced Execution Modeling: Impact Cost + Time-of-Day Penalties.
    
    Layers:
    1. Base Impact Cost (Symbol-level liquidity prior)
    2. Size Impact (Participation rate impact)
    3. Opening Window Penalty (09:15-09:45 wide spreads)
    4. Stop-Loss Friction (Worse fill on stop triggers)
    """
    import pytz
    from datetime import datetime
    ist = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist)

    # 1. Base Impact Cost (NSE Category Prior)
    from data.liquidity_priors import liquidity_manager
    base_slippage = liquidity_manager.get_slippage_prior(symbol or "")

    # 2. Size Impact
    trade_value = price * quantity
    # 0.01% per ₹1,00,000 as a proxy for participation rate impact
    size_impact = (trade_value / 100_000) * 0.0001
    
    # 3. Time-of-Day Penalty (Opening Window)
    # Spreads are widest 09:15-09:30, stabilize by 09:45
    tod_penalty = 0.0
    if now_ist.hour == 9:
        if 15 <= now_ist.minute <= 30:
            tod_penalty = 0.0015 # +15 bps
        elif 30 < now_ist.minute <= 45:
            tod_penalty = 0.0005 # +5 bps

    # 4. Stop-Loss Friction
    # Stop orders often fill worse due to momentum/gap during trigger
    sl_friction = 0.0010 if is_stop_exit else 0.0 # +10 bps for stops

    total_slip = base_slippage + size_impact + tod_penalty + sl_friction
    return min(total_slip, 0.0050) # Cap max slippage at 50 bps for realism

class PaperBroker:
    """Manages virtual paper trades with realistic slippage and charges."""

    def __init__(self):
        Base.metadata.create_all(bind=engine)

    def execute_virtual_buy(
        self,
        symbol: str,
        price: float,
        quantity: int,
        target: float,
        sl: float,
        strategy_id: str = "momentum_v3",
        strategy_family: str = "momentum",
        strategy_variant: str = "ema_volume_breakout",
        score: float = 0.0,
        signals: list = None,
        regime_context: dict = None,
        sector: str = None,
        trade_type: str = "INTRADAY",
        shadow_data: dict = None,
        learning_metadata: dict = None,
        market_window_at_entry: str = None,
    ):
        """Log a virtual buy with rich learning metadata for the research phase."""
        if quantity <= 0:
            return None

        # Apply non-linear slippage
        slip_pct = get_dynamic_slippage(price, quantity, symbol=symbol)
        entry_price = round(price * (1 + slip_pct), 2)

        if self.is_symbol_active(symbol):
            logger.info(f"Skipping VIRTUAL BUY for {symbol} — already active.")
            return None

        db = SessionLocal()
        try:
            import json
            trade = PaperTrade(
                symbol=symbol,
                sector=sector,
                entry_price=entry_price,
                quantity=quantity,
                target_price=target,
                stop_loss=sl,
                strategy_id=strategy_id,
                strategy_family=strategy_family,
                strategy_variant=strategy_variant,
                entry_score=score,
                entry_signals=json.dumps(signals or []),
                regime_context=json.dumps(regime_context or {}),
                trade_type=trade_type,
                shadow_data=json.dumps(shadow_data or {}),
                learning_metadata=json.dumps(learning_metadata or {}),
                market_window_at_entry=market_window_at_entry,
                is_active=True,
            )
            db.add(trade)
            db.commit()
            db.refresh(trade)
            logger.info(
                f"VIRTUAL BUY: {quantity} x {symbol} @ ₹{entry_price} | "
                f"Score={score} | Strategy={strategy_id}"
            )
            return trade
        except Exception as e:
            logger.error(f"execute_virtual_buy failed for {symbol}: {e}")
            return None
        finally:
            db.close()

    def update_portfolio(self, current_prices: dict):
        """Check active trades against provided prices. Called during main run."""
        db = SessionLocal()
        try:
            active = db.query(PaperTrade).filter(PaperTrade.is_active == True).all()
            for trade in active:
                price = current_prices.get(trade.symbol)
                if not price:
                    continue
                self._evaluate_trade(db, trade, price, market_closed=False)
            db.commit()
        except Exception as e:
            logger.error(f"update_portfolio failed: {e}")
        finally:
            db.close()

    def eod_update(self):
        """
        Standalone EOD check: fetch latest prices via yfinance for all open trades,
        force-close INTRADAY trades (market closed), check SL/target for SWING.
        """
        import yfinance as yf

        db = SessionLocal()
        active = db.query(PaperTrade).filter(PaperTrade.is_active == True).all()
        db.close()

        if not active:
            print("\n  No open paper trades to update.")
            self.print_portfolio()
            return

        print(f"\n  Fetching closing prices for {len(active)} open trade(s)...")
        current_prices = {}
        for trade in active:
            try:
                sym = f"{trade.symbol}.NS" if not trade.symbol.endswith(".NS") else trade.symbol
                info = yf.Ticker(sym).fast_info
                price = getattr(info, 'last_price', None) or getattr(info, 'regular_market_price', None)
                if price:
                    current_prices[trade.symbol] = price
                    print(f"    {trade.symbol}: ₹{round(price, 2)}")
            except Exception as e:
                logger.warning(f"Could not fetch price for {trade.symbol}: {e}")

        try:
            import pytz
            ist = pytz.timezone("Asia/Kolkata")
            now_ist = datetime.now(ist)
            market_closed = (now_ist.hour > 15) or (now_ist.hour == 15 and now_ist.minute >= 30)
        except ImportError:
            market_closed = True

        db = SessionLocal()
        try:
            active_trades = db.query(PaperTrade).filter(PaperTrade.is_active == True).all()
            for trade in active_trades:
                price = current_prices.get(trade.symbol)
                if not price:
                    continue
                self._evaluate_trade(db, trade, price, market_closed=market_closed)
            db.commit()
        except Exception as e:
            logger.error(f"eod_update failed: {e}")
        finally:
            db.close()

        self.print_portfolio()

    def _evaluate_trade(self, db: Session, trade: PaperTrade, price: float, market_closed: bool):
        """
        Central evaluation logic for a single open trade.
        Handles: entry expiry, invalidation, T1 partial exit, T2 full exit, SL, market close.
        Also tracks MAE/MFE for learning.
        """
        import math
        now = datetime.utcnow()

        # Track maximum and minimum prices for MAE/MFE calculation
        if trade.entry_price > 0:
            # MAE: Maximum Adverse Excursion (how much against us)
            if trade.mfe is None:  # Initialize MFE on first check
                trade.mfe = 0.0
            if trade.mae is None:  # Initialize MAE on first check
                trade.mae = 0.0

            # Update MAE (worst price we hit against the trade)
            adverse_move = trade.entry_price - price
            if adverse_move > (trade.mae or 0):
                trade.mae = adverse_move

            # Update MFE (best price we hit favoring the trade)
            favorable_move = price - trade.entry_price
            if favorable_move > (trade.mfe or 0):
                trade.mfe = favorable_move

        # Pending limit order: check expiry and invalidation before treating as open
        if trade.entry_expires_at and not trade.t1_hit:
            if now > trade.entry_expires_at:
                self._close_trade(db, trade, price, "ENTRY_EXPIRED")
                return
            if trade.invalidation_price and price < trade.invalidation_price:
                self._close_trade(db, trade, price, "ENTRY_EXPIRED")
                return

        # Force-close intraday at market close
        if trade.trade_type == "INTRADAY" and market_closed:
            self._close_trade(db, trade, price, "MARKET_CLOSE")
            return

        # Stop loss
        if price <= trade.stop_loss:
            self._close_trade(db, trade, price, "STOP_LOSS")
            return

        # T1 partial exit (scale-out): close T1_CLOSE_FRACTION, move SL to breakeven
        if not trade.t1_hit and trade.target_2_price and price >= trade.target_price:
            self._partial_close_t1(db, trade, price)
            return

        # T2 full exit (or T1 when no T2)
        if price >= (trade.target_2_price if trade.target_2_price and trade.t1_hit else trade.target_price):
            self._close_trade(db, trade, price, "TARGET")

    def _partial_close_t1(self, db: Session, trade: PaperTrade, exit_price: float):
        """Close T1_CLOSE_FRACTION of the position at T1; move SL to cost-adjusted breakeven."""
        import json
        from execution.charges import calculate_charges, calculate_net, calculate_breakeven

        t1_qty = trade.t1_quantity or int(trade.quantity * T1_CLOSE_FRACTION)
        
        # Apply dynamic slippage on sell
        slip_pct = get_dynamic_slippage(exit_price, t1_qty)
        exit_price_adj = round(exit_price * (1 - slip_pct), 2)

        remaining_qty = trade.quantity - t1_qty

        gross_t1 = round((exit_price_adj - trade.entry_price) * t1_qty, 2)
        charges = calculate_charges(trade.entry_price, exit_price_adj, t1_qty, trade.trade_type or "SWING")
        net = calculate_net(gross_t1, charges, trade.trade_type or "SWING")

        # Accumulate partial PnL into the trade record
        trade.pnl = round((trade.pnl or 0) + gross_t1, 2)
        trade.charges_total = round((trade.charges_total or 0) + charges["total_charges"], 2)
        trade.net_pnl = round((trade.net_pnl or 0) + net["net_after_charges"], 2)
        trade.tax = round((trade.tax or 0) + net["tax"], 2)
        trade.net_after_tax = round((trade.net_after_tax or 0) + net["net_after_tax"], 2)

        # Update state: reduce quantity, move SL to breakeven, flag T1 hit
        trade.quantity = remaining_qty
        
        # Expert Review: use all-in round-trip cost breakeven
        be_price = calculate_breakeven(trade.entry_price, trade.quantity + t1_qty, trade.trade_type or "SWING")
        trade.stop_loss = be_price
        trade.t1_hit = True

        logger.info(
            f"T1 PARTIAL EXIT [{trade.symbol}]: sold {t1_qty} @ ₹{exit_price} | "
            f"Gross: ₹{gross_t1} | Net: ₹{net['net_after_tax']} | "
            f"Remaining: {remaining_qty} shares, SL moved to BE ₹{trade.stop_loss}"
        )

    def _close_trade(self, db: Session, trade: PaperTrade, exit_price: float, reason: str, is_stop_exit: bool = False):
        import json
        from ml.attributor import attributor

        # Apply dynamic slippage on sell
        slip_pct = get_dynamic_slippage(exit_price, trade.quantity, is_stop_exit=is_stop_exit, symbol=trade.symbol)
        exit_price_adj = round(exit_price * (1 - slip_pct), 2)

        trade.is_active = False
        trade.exit_date = datetime.utcnow()
        trade.exit_price = exit_price_adj
        trade.exit_reason = reason

        pnl = round((exit_price_adj - trade.entry_price) * trade.quantity, 2)
        trade.pnl = pnl

        # R-multiple: actual net gain / initial risk-per-share × original quantity
        initial_risk = abs(trade.entry_price - trade.stop_loss) * trade.quantity
        if initial_risk > 0:
            trade.r_multiple = round(pnl / initial_risk, 2)

        # Convert MAE/MFE from absolute price moves to R-multiples
        if trade.mae is not None and trade.mae > 0:
            risk_per_share = abs(trade.entry_price - trade.stop_loss)
            if risk_per_share > 0:
                trade.mae = round(trade.mae / risk_per_share, 2)
        if trade.mfe is not None and trade.mfe > 0:
            risk_per_share = abs(trade.entry_price - trade.stop_loss)
            if risk_per_share > 0:
                trade.mfe = round(trade.mfe / risk_per_share, 2)

        # ── Learning Engine: Post-Trade Attribution ──
        try:
            regime_dict = json.loads(trade.regime_context or "{}")
            trade.trade_quality = attributor.classify_trade_quality(pnl)
            trade.failure_reason = attributor.detect_failure_reason(
                {"exit_reason": reason, "entry_price": trade.entry_price, "stop_loss": trade.stop_loss, "mfe": 0}, # simplified mfe
                regime_dict
            )
            # Calculate hold duration
            duration = (trade.exit_date - trade.entry_date).total_seconds() / 60
            trade.hold_duration_min = int(duration)

            # Run counterfactual analysis
            counterfactuals = attributor.run_counterfactuals(
                {
                    "exit_reason": reason,
                    "entry_price": trade.entry_price,
                    "exit_price": exit_price,
                    "stop_loss": trade.stop_loss,
                    "mfe": 0,
                    "hold_duration_min": trade.hold_duration_min,
                    "entry_quality": "acceptable"  # TODO: compute from entry signals
                },
                regime_dict
            )
            trade.counterfactuals = json.dumps(counterfactuals)
        except Exception as e:
            logger.warning(f"Attribution failed for {trade.symbol}: {e}")

        logger.info(
            f"VIRTUAL CLOSE [{reason}]: {trade.symbol} @ ₹{exit_price} | "
            f"PnL: ₹{pnl} | R: {trade.r_multiple} | Quality: {trade.trade_quality}"
        )

    def get_active_trades(self):
        db = SessionLocal()
        try:
            return db.query(PaperTrade).filter(PaperTrade.is_active == True).all()
        finally:
            db.close()

    def is_symbol_active(self, symbol: str, trade_type: str = None) -> bool:
        db = SessionLocal()
        try:
            query = db.query(PaperTrade).filter(
                PaperTrade.symbol == symbol.upper(),
                PaperTrade.is_active == True
            )
            if trade_type:
                query = query.filter(PaperTrade.trade_type == trade_type)
            return query.count() > 0
        finally:
            db.close()

    def get_portfolio_summary(self):
        db = SessionLocal()
        try:
            trades = db.query(PaperTrade).all()
            total_pnl = round(sum(t.pnl or 0 for t in trades), 2)
            active = sum(1 for t in trades if t.is_active)
            closed = sum(1 for t in trades if not t.is_active)
            return {"total_pnl": total_pnl, "active_trades": active, "closed_trades": closed}
        finally:
            db.close()

    def print_portfolio(self):
        """Print a full human-readable portfolio table to stdout."""
        db = SessionLocal()
        try:
            all_trades = db.query(PaperTrade).order_by(PaperTrade.entry_date.desc()).all()
        finally:
            db.close()

        open_trades = [t for t in all_trades if t.is_active]
        closed_trades = [t for t in all_trades if not t.is_active]

        W = 80
        print("\n" + "=" * W)
        print("  PAPER TRADING PORTFOLIO")
        print("=" * W)

        print(f"\n  OPEN TRADES ({len(open_trades)})")
        if open_trades:
            print(f"  {'#':<3} {'SYMBOL':<12} {'TYPE':<10} {'Entry':>8} {'T1':>8} {'T2':>8} {'SL':>8} {'Score':>6} {'Days':>5} {'Catalyst'}")
            print("  " + "─" * (W - 2))
            today = date.today()
            for i, t in enumerate(open_trades, 1):
                days = (today - t.entry_date.date()).days if t.entry_date else 0
                t2 = f"{t.target_2_price:>8.2f}" if t.target_2_price else "    N/A"
                catalyst = t.catalyst_type or "—"
                print(
                    f"  {i:<3} {t.symbol:<12} {(t.trade_type or 'LAYER3'):<10} "
                    f"{t.entry_price:>8.2f} {t.target_price:>8.2f} {t2} {t.stop_loss:>8.2f} "
                    f"{(t.score or 0):>6} {days:>4}d  {catalyst}"
                )
        else:
            print("  No open trades.")

        print(f"\n  CLOSED TRADES ({len(closed_trades)})")
        if closed_trades:
            print(f"  {'#':<3} {'SYMBOL':<12} {'TYPE':<10} {'Entry':>8} {'Exit':>8} "
                  f"{'Gross':>8} {'Charges':>8} {'Net':>9} {'R':>5} {'Result'}")
            print("  " + "─" * (W + 10))
            for i, t in enumerate(closed_trades, 1):
                gross = t.pnl or 0
                charges = t.charges_total or 0
                net_tax = t.net_after_tax if t.net_after_tax is not None else (t.net_pnl or gross)
                r_mult = f"{t.r_multiple:.1f}R" if t.r_multiple is not None else "—"
                sign = lambda v: f"+{v:,.0f}" if v >= 0 else f"{v:,.0f}"
                print(
                    f"  {i:<3} {t.symbol:<12} {(t.trade_type or 'LAYER3'):<10} "
                    f"{t.entry_price:>8.2f} {(t.exit_price or 0):>8.2f} "
                    f"{sign(gross):>8} {charges:>8.0f} {sign(net_tax):>9} "
                    f"{r_mult:>5}  {t.exit_reason or 'MANUAL'}"
                )
        else:
            print("  No closed trades yet.")

        total_gross = round(sum(t.pnl or 0 for t in closed_trades), 2)
        total_charges = round(sum(t.charges_total or 0 for t in closed_trades), 2)
        total_tax = round(sum(t.tax or 0 for t in closed_trades), 2)
        total_net = round(sum(
            t.net_after_tax if t.net_after_tax is not None else (t.net_pnl or t.pnl or 0)
            for t in closed_trades
        ), 2)
        winners = [t for t in closed_trades if (t.pnl or 0) > 0]
        losers = [t for t in closed_trades if (t.pnl or 0) <= 0]
        win_rate = round(len(winners) / len(closed_trades) * 100) if closed_trades else 0

        avg_win = round(sum(t.net_after_tax or 0 for t in winners) / len(winners), 2) if winners else 0
        avg_loss = round(sum(t.net_after_tax or 0 for t in losers) / len(losers), 2) if losers else 0
        # Expectancy = (win_rate * avg_win) + (loss_rate * avg_loss)
        loss_rate = 1 - (win_rate / 100)
        expectancy = round((win_rate / 100 * avg_win) + (loss_rate * avg_loss), 2) if closed_trades else 0

        sign = lambda v: f"+₹{v:,.0f}" if v >= 0 else f"-₹{abs(v):,.0f}"
        print("\n  " + "─" * (W - 2))
        print(f"  Gross PnL : {sign(total_gross)}  |  Charges: ₹{total_charges:,.0f}  |  "
              f"Tax: ₹{total_tax:,.0f}  |  Net: {sign(total_net)}")
        print(f"  Win Rate  : {win_rate}%  ({len(winners)}W / {len(losers)}L)  |  "
              f"Avg Win: {sign(avg_win)}  |  Avg Loss: {sign(avg_loss)}")
        print(f"  Expectancy: {sign(expectancy)} per trade  |  Open: {len(open_trades)}  Closed: {len(closed_trades)}")
        print(f"  * Intraday profits taxed as speculative business income (slab rate)")
        print("=" * W + "\n")


paper_broker = PaperBroker()
