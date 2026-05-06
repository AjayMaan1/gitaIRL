#!/bin/bash
# ZITS v2.0 Startup Script

cd /Users/amaan/IdeaProjects/gitaIRL/zerodha_system

echo "═══════════════════════════════════════════════════════════════════════════════"
echo "                    🚀 ZITS v2.0 TOURNAMENT ENGINE STARTING"
echo "═══════════════════════════════════════════════════════════════════════════════"
echo ""
echo "✅ Migration: Complete (tables: idea_trades, idea_scoreboard, trade_decisions)"
echo ""
echo "📊 ACTIVE SCHEDULERS:"
echo "   • 09:00 AM - Daily Recommendations"
echo "   • Every 1 min - Adaptive Paper Trading Scan (9:15-15:30)"
echo "   • Every 30 min - Rollback Monitor (9:30-15:30) [NEW]"
echo "   • Every hour - Return Populator (10:00-15:00) [NEW]"
echo "   • 16:00 PM - Scoreboard Refresh [NEW]"
echo "   • 06:00 AM Sun - Parameter Harvest"
echo "   • 15:45 PM - Post-Trade Analytics"
echo ""
echo "═══════════════════════════════════════════════════════════════════════════════"
echo ""
echo "Starting scheduler (requires venv activation)..."
echo ""

# Activate venv if it exists
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

# Start scheduler
python3 scheduler/daily_runner.py
