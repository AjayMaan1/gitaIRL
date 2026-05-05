import logging
from typing import List, Dict
from core.database import SessionLocal
from core.models import PaperTrade, SymbolParameters
from sqlalchemy import desc

logger = logging.getLogger(__name__)

class StrategyEvolution:
    """
    Nightly engine to evolve strategy variants and optimize parameters.
    Matches mutation logic from the architecture spec.
    """

    def generate_mutants(self, base_strategy_id: str) -> List[Dict]:
        """
        Creates new mutants from a base strategy.
        Example: momentum_v3 -> momentum_v3_atr_exit, momentum_v3_vwap_confirm
        """
        mutations = [
            {"variant": "atr_exit", "desc": "Uses ATR-scaled trailing stop"},
            {"variant": "vwap_confirm", "desc": "Requires price > VWAP for entry"},
            {"variant": "no_rsi_filter", "desc": "Removes RSI threshold gate"},
            {"variant": "tight_stop", "desc": "Reduces SL from 1.5 ATR to 0.75 ATR"}
        ]
        
        mutants = []
        for m in mutations:
            mutants.append({
                "strategy_id": f"{base_strategy_id}_{m['variant']}",
                "base_id": base_strategy_id,
                "description": m['desc']
            })
        return mutants

    def run_nightly_optimization(self):
        """
        Standalone optimization run to update SymbolParameters.
        """
        from backtesting.optimizer import optimizer
        
        db = SessionLocal()
        try:
            # Fetch symbols traded in last 7 days
            recent_symbols = db.query(PaperTrade.symbol).distinct().all()
            for row in recent_symbols:
                symbol = row.symbol
                logger.info(f"Optimizing parameters for {symbol}...")
                params = optimizer.optimize_wma(symbol)
                
                if params:
                    # Update or Create
                    existing = db.query(SymbolParameters).filter(SymbolParameters.symbol == symbol).first()
                    if existing:
                        existing.wma_fast = params['fast']
                        existing.wma_slow = params['slow']
                        existing.rsi_entry = params['rsi']
                        existing.sharpe = params['sharpe']
                    else:
                        new_params = SymbolParameters(
                            symbol=symbol,
                            wma_fast=params['fast'],
                            wma_slow=params['slow'],
                            rsi_entry=params['rsi'],
                            sharpe=params['sharpe'],
                            robustness_score=0.0
                        )
                        db.add(new_params)
            db.commit()
        except Exception as e:
            logger.error(f"Nightly optimization failed: {e}")
        finally:
            db.close()

strategy_evolution = StrategyEvolution()
