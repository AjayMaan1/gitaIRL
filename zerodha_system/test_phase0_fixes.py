#!/usr/bin/env python3
"""
Test script for Phase 0 fixes.
Verifies all 4 critical fixes are in place.

Run: python test_phase0_fixes.py
"""

import sys
import json
from datetime import datetime

print("=" * 80)
print("ZITS PHASE 0 FIXES VERIFICATION")
print("=" * 80)

# Test 1: Config variable exists
print("\n[TEST 1] Verify DYNAMIC_THRESHOLD in config...")
try:
    from core.config import settings
    if hasattr(settings, 'DYNAMIC_THRESHOLD'):
        print(f"  ✓ DYNAMIC_THRESHOLD exists: {settings.DYNAMIC_THRESHOLD}")
    else:
        print("  ✗ DYNAMIC_THRESHOLD not found in settings")
        sys.exit(1)
except Exception as e:
    print(f"  ✗ Error: {e}")
    sys.exit(1)

# Test 2: execute_virtual_buy accepts new parameters
print("\n[TEST 2] Verify execute_virtual_buy() signature...")
try:
    from execution.paper_broker import paper_broker
    import inspect
    sig = inspect.signature(paper_broker.execute_virtual_buy)
    params = list(sig.parameters.keys())
    required = ['trade_type', 'shadow_data', 'learning_metadata']
    for param in required:
        if param in params:
            print(f"  ✓ Parameter '{param}' present")
        else:
            print(f"  ✗ Parameter '{param}' missing")
            sys.exit(1)
except Exception as e:
    print(f"  ✗ Error: {e}")
    sys.exit(1)

# Test 3: PaperTrade model has new columns
print("\n[TEST 3] Verify PaperTrade model columns...")
try:
    from core.models import PaperTrade
    required_columns = ['trade_type', 'shadow_data', 'learning_metadata']
    for col_name in required_columns:
        if hasattr(PaperTrade, col_name):
            print(f"  ✓ Column '{col_name}' defined")
        else:
            print(f"  ✗ Column '{col_name}' not found")
            sys.exit(1)
except Exception as e:
    print(f"  ✗ Error: {e}")
    sys.exit(1)

# Test 4: Can create a trade with new parameters
print("\n[TEST 4] Simulate trade creation with new parameters...")
try:
    from core.database import SessionLocal, Base, engine
    from core.models import PaperTrade
    import json
    from datetime import datetime

    # Ensure tables exist
    Base.metadata.create_all(bind=engine)
    print("  ✓ Database tables created")

    # Create a test trade
    db = SessionLocal()
    try:
        test_trade = PaperTrade(
            symbol="TESTLRN",
            entry_price=100.0,
            quantity=10,
            target_price=105.0,
            stop_loss=95.0,
            strategy_id="test_v1",
            strategy_family="test",
            strategy_variant="test_variant",
            entry_score=6.5,
            entry_signals=json.dumps(["test_signal"]),
            regime_context=json.dumps({
                "session": "power_1",
                "vix": 18.5,
                "market_phase": "trending"
            }),
            trade_type="INTRADAY",
            shadow_data=json.dumps({
                "would_be_blocked": False,
                "shadow_score": 7.2
            }),
            learning_metadata=json.dumps({
                "params": {"wma_fast": 9, "wma_slow": 21},
                "window": "POWER_1",
                "vix": 18.5
            }),
            is_active=True,
        )
        db.add(test_trade)
        db.commit()
        db.refresh(test_trade)
        print(f"  ✓ Test trade created (ID: {test_trade.id})")
        print(f"    - trade_type: {test_trade.trade_type}")
        print(f"    - shadow_data: {test_trade.shadow_data is not None}")
        print(f"    - learning_metadata: {test_trade.learning_metadata is not None}")

        # Clean up
        db.delete(test_trade)
        db.commit()
        print("  ✓ Test trade cleaned up")
    finally:
        db.close()

except Exception as e:
    print(f"  ✗ Error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Test 5: Dynamic threshold won't crash
print("\n[TEST 5] Verify dynamic threshold logic...")
try:
    from ml.trade_learner import trade_learner
    # This should not crash now
    base_threshold = 8.5
    adjusted = trade_learner.adjust_threshold(base_threshold)
    print(f"  ✓ adjust_threshold(8.5) = {adjusted} (no crash)")
except Exception as e:
    print(f"  ✗ Error: {e}")
    sys.exit(1)

print("\n" + "=" * 80)
print("✓ ALL PHASE 0 TESTS PASSED")
print("=" * 80)
print("\nSummary:")
print("  [✓] DYNAMIC_THRESHOLD config variable added")
print("  [✓] trade_type parameter added to execute_virtual_buy()")
print("  [✓] shadow_data parameter added to execute_virtual_buy()")
print("  [✓] learning_metadata parameter added to execute_virtual_buy()")
print("  [✓] All new columns defined in PaperTrade model")
print("  [✓] Test trade creation with new fields succeeds")
print("  [✓] Dynamic threshold logic doesn't crash")
print("\nNext steps:")
print("  1. Run: python migrate_db.py")
print("  2. Test: python main.py --paper")
print("=" * 80)
