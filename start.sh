#!/bin/bash
# ZITS Single Entry Point
# Starts everything: Dashboard + Scheduler + Harvesters + Tournament

cd /Users/amaan/IdeaProjects/gitaIRL/zerodha_system

if [ ! -d ".venv" ]; then
    echo "❌ Virtual environment not found. Please activate venv first:"
    echo "   cd zerodha_system && python3 -m venv .venv && source .venv/bin/activate"
    exit 1
fi

source .venv/bin/activate

echo ""
echo "════════════════════════════════════════════════════════════════════════════════"
echo "                    🚀 ZITS — STARTING ALL SYSTEMS"
echo "════════════════════════════════════════════════════════════════════════════════"
echo ""
echo "✅ Starting:"
echo "   • Dashboard: http://localhost:8000"
echo "   • APScheduler: All 7 scheduled jobs"
echo "   • Alpha Harvesters: NSE, SEBI, News, FnO, Reddit (parallel threads)"
echo "   • Tournament Engine: Fires on every signal cycle"
echo "   • Rollback Monitor: Every 30 min"
echo "   • Return Populator: Hourly during market hours"
echo "   • Scoreboard Refresh: Daily post-market"
echo ""
echo "🎯 Everything runs in one process via FastAPI lifespan"
echo ""
echo "════════════════════════════════════════════════════════════════════════════════"
echo ""

python3 main.py --serve
