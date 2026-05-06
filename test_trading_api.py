#!/usr/bin/env python3
"""Quick test script for Angel One + Paper Trading API."""
import requests
import json
from pprint import pprint
import time

BASE_URL = "http://localhost:8000"

def test_health():
    """Test health check."""
    print("\n1️⃣  Testing /health endpoint...")
    resp = requests.get(f"{BASE_URL}/health")
    print(f"   Status: {resp.status_code}")
    pprint(resp.json())
    return resp.status_code == 200


def test_place_trade():
    """Test paper trade."""
    print("\n2️⃣  Testing /trades/place endpoint...")
    payload = {
        "symbol": "SBIN-EQ",
        "side": "BUY",
        "qty": 1,
        "price": 750.0
    }
    resp = requests.post(f"{BASE_URL}/trades/place", json=payload)
    print(f"   Status: {resp.status_code}")
    pprint(resp.json())
    return resp.status_code == 200


def test_trade_history():
    """Test trade history."""
    print("\n3️⃣  Testing /trades/history endpoint...")
    resp = requests.get(f"{BASE_URL}/trades/history?limit=5")
    print(f"   Status: {resp.status_code}")
    pprint(resp.json())
    return resp.status_code == 200


def test_pnl():
    """Test P&L."""
    print("\n4️⃣  Testing /trades/pnl endpoint...")
    resp = requests.get(f"{BASE_URL}/trades/pnl")
    print(f"   Status: {resp.status_code}")
    pprint(resp.json())
    return resp.status_code == 200


def test_ltp():
    """Test LTP (requires Angel One connection)."""
    print("\n5️⃣  Testing /data/ltp endpoint (requires Angel One)...")
    resp = requests.get(f"{BASE_URL}/data/ltp/SBIN-EQ/3045")
    print(f"   Status: {resp.status_code}")
    if resp.status_code == 200:
        pprint(resp.json())
    else:
        print(f"   Error (expected if Angel One not connected): {resp.json()}")
    return resp.status_code in [200, 503]


if __name__ == "__main__":
    print("=" * 60)
    print("ZITS Trading API Test Suite")
    print("=" * 60)

    tests = [
        ("Health Check", test_health),
        ("Place Trade", test_place_trade),
        ("Trade History", test_trade_history),
        ("P&L", test_pnl),
        ("LTP (Angel One)", test_ltp),
    ]

    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, "✅ PASS" if result else "❌ FAIL"))
        except Exception as e:
            results.append((name, f"❌ ERROR: {e}"))
        time.sleep(0.5)

    print("\n" + "=" * 60)
    print("TEST RESULTS")
    print("=" * 60)
    for name, result in results:
        print(f"{name:20} {result}")
    print("=" * 60)
