#!/bin/bash
# Start Paper Trading Dashboard

cd /Users/amaan/IdeaProjects/gitaIRL/zerodha_system

echo "═══════════════════════════════════════════════════════════════════════════════"
echo "                     📊 PAPER TRADING DASHBOARD STARTING"
echo "═══════════════════════════════════════════════════════════════════════════════"
echo ""
echo "Dashboard Features:"
echo "  • Live Paper Trades (Intraday, Swing, Layer 3)"
echo "  • Real-time PnL tracking"
echo "  • Alpha Intelligence (Live Catalysts)"
echo "  • Strategy Backtester"
echo "  • Parameter Optimizer (VectorBT)"
echo "  • Anti-Overfitting (Walk-Forward Validation)"
echo ""
echo "Access at: http://localhost:8000"
echo ""
echo "═══════════════════════════════════════════════════════════════════════════════"
echo ""

# Activate venv
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

# Start FastAPI dashboard
uvicorn dashboard.app:app --host 0.0.0.0 --port 8000 --reload
