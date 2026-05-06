#!/bin/bash
# Start Angel One + Hybrid Harvester system

set -e

GITA_DIR="/Users/amaan/IdeaProjects/gitaIRL"

echo "=================================="
echo "🚀 Angel One + Harvester System"
echo "=================================="
echo ""

# Check prerequisites
if [ ! -f "$GITA_DIR/.env" ]; then
    echo "❌ .env not found. Please configure it first."
    exit 1
fi

echo "✅ Prerequisites OK"
echo ""

# Menu
echo "Choose what to run:"
echo "1. Trading API only (http://localhost:8000)"
echo "2. Harvester daemon only (24/7 signals)"
echo "3. Both Trading API + Harvester"
echo "4. Test harvester (single cycle)"
echo ""
read -p "Enter choice (1-4): " choice

cd "$GITA_DIR"

case $choice in
    1)
        echo "📡 Starting Trading API..."
        python3 trading_api.py
        ;;
    2)
        echo "🌾 Starting Harvester Daemon..."
        python3 hybrid_harvester.py
        ;;
    3)
        echo "📡 Starting Trading API..."
        python3 trading_api.py > /tmp/trading_api.log 2>&1 &
        API_PID=$!
        sleep 2

        echo "🌾 Starting Harvester Daemon..."
        python3 hybrid_harvester.py > /tmp/harvester.log 2>&1 &
        HARVESTER_PID=$!
        sleep 2

        echo ""
        echo "✅ Both systems running!"
        echo ""
        echo "📊 Trading API (PID: $API_PID)"
        echo "   - Health: curl http://localhost:8000/health"
        echo "   - P&L: curl http://localhost:8000/trades/pnl"
        echo ""
        echo "🌾 Harvester (PID: $HARVESTER_PID)"
        echo "   - Watch: tail -f /tmp/harvester.log"
        echo ""
        echo "Stop with: kill $API_PID $HARVESTER_PID"
        echo ""
        wait
        ;;
    4)
        echo "🔄 Running single harvest cycle..."
        python3 hybrid_harvester.py --once
        ;;
    *)
        echo "Invalid choice"
        exit 1
        ;;
esac
