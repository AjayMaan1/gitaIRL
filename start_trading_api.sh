#!/bin/bash
# Start Angel One Paper Trading API with ngrok tunnel

set -e

echo "🚀 Starting ZITS Paper Trading API..."

# Check .env exists
if [ ! -f .env ]; then
    echo "❌ .env not found. Creating from .env.example..."
    cp .env.example .env
    echo "⚠️  Edit .env with your Angel One credentials:"
    echo "   - ANGEL_API_KEY"
    echo "   - ANGEL_CLIENT_CODE"
    echo "   - ANGEL_PASSWORD"
    echo "   - ANGEL_TOTP_SECRET"
    exit 1
fi

# Load .env
export $(cat .env | grep -v '^#' | xargs)

# Start API
echo "📡 Starting FastAPI server on ${FASTAPI_HOST}:${FASTAPI_PORT}..."
python trading_api.py &
API_PID=$!

sleep 2

# Check if API started
if ! kill -0 $API_PID 2>/dev/null; then
    echo "❌ FastAPI failed to start"
    exit 1
fi

echo "✅ API running (PID: $API_PID)"

# Optional: Start ngrok tunnel
if command -v ngrok &> /dev/null; then
    echo ""
    echo "🌍 Starting ngrok tunnel..."
    echo "Run in another terminal: ngrok http 8000"
    echo ""
    echo "You'll see: Forwarding https://abc-123-def.ngrok.io -> http://localhost:8000"
    echo "Use that URL in Angel One OAuth settings."
    echo ""
fi

echo "🎯 Endpoints ready:"
echo "   GET  http://localhost:8000/health            - Health check"
echo "   GET  http://localhost:8000/data/ltp/SYMBOL/TOKEN  - Get LTP"
echo "   POST http://localhost:8000/trades/place      - Place paper trade"
echo "   GET  http://localhost:8000/trades/pnl        - View P&L"
echo ""
echo "Press Ctrl+C to stop"

wait $API_PID
