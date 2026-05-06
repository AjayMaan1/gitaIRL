#!/bin/bash
# Orchestrate full end-to-end test: Angel One + ZITS Paper Trading

set -e

GITA_DIR="/Users/amaan/IdeaProjects/gitaIRL"
ZITS_DIR="/Users/amaan/projects/ZITS"

echo "============================================"
echo "🚀 ZITS End-to-End Test Orchestration"
echo "============================================"
echo ""

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check prerequisites
echo "${BLUE}Checking prerequisites...${NC}"

if [ ! -f "$GITA_DIR/.env" ]; then
    echo "❌ .env not found in $GITA_DIR"
    exit 1
fi

if [ ! -d "$ZITS_DIR" ]; then
    echo "❌ ZITS project not found at $ZITS_DIR"
    exit 1
fi

echo "${GREEN}✅ All prerequisites met${NC}"
echo ""

# Instructions
echo "${BLUE}To run this test, open 4 terminals and execute:${NC}"
echo ""

echo "${YELLOW}Terminal 1 - Trading API (Angel One + Paper Broker):${NC}"
echo "  cd $GITA_DIR"
echo "  python3 trading_api.py"
echo ""

echo "${YELLOW}Terminal 2 - ngrok tunnel:${NC}"
echo "  ngrok http 8000"
echo ""

echo "${YELLOW}Terminal 3 - ZITS Harvester (24/7 signal collection):${NC}"
echo "  cd $ZITS_DIR"
echo "  bash start_harvester.sh"
echo ""

echo "${YELLOW}Terminal 4 - ZITS Trading Engine (market hours):${NC}"
echo "  cd $ZITS_DIR"
echo "  bash start.sh"
echo ""

echo "${BLUE}Then in a 5th terminal, run tests:${NC}"
echo "  cd $GITA_DIR"
echo "  python3 test_trading_api.py"
echo ""

echo "${GREEN}Full test flow documented in: $GITA_DIR/END_TO_END_TEST.md${NC}"
echo ""

# Optional: Start things automatically
read -p "Auto-start components? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo ""
    echo "${YELLOW}Starting components...${NC}"

    # Terminal 1: Trading API
    echo "${BLUE}[T1] Starting Trading API...${NC}"
    cd "$GITA_DIR"
    python3 trading_api.py > /tmp/trading_api.log 2>&1 &
    TRADING_API_PID=$!
    sleep 2
    echo "${GREEN}✅ Trading API (PID: $TRADING_API_PID)${NC}"

    # Terminal 3: ZITS Harvester
    echo "${BLUE}[T3] Starting ZITS Harvester...${NC}"
    cd "$ZITS_DIR"
    bash start_harvester.sh > /tmp/zits_harvester.log 2>&1 &
    HARVESTER_PID=$!
    sleep 3
    echo "${GREEN}✅ ZITS Harvester (PID: $HARVESTER_PID)${NC}"

    # Terminal 4: ZITS Engine
    echo "${BLUE}[T4] Starting ZITS Trading Engine...${NC}"
    cd "$ZITS_DIR"
    bash start.sh > /tmp/zits_engine.log 2>&1 &
    ENGINE_PID=$!
    sleep 3
    echo "${GREEN}✅ ZITS Engine (PID: $ENGINE_PID)${NC}"

    echo ""
    echo "${GREEN}All components started!${NC}"
    echo ""
    echo "Next steps:"
    echo "  1. Terminal 2: ngrok http 8000"
    echo "  2. Monitor logs:"
    echo "     - tail -f /tmp/trading_api.log"
    echo "     - tail -f /tmp/zits_harvester.log"
    echo "     - tail -f /tmp/zits_engine.log"
    echo "  3. Run tests:"
    echo "     - cd $GITA_DIR && python3 test_trading_api.py"
    echo ""
    echo "Stop everything:"
    echo "  kill $TRADING_API_PID $HARVESTER_PID $ENGINE_PID"
fi

echo ""
echo "📖 See END_TO_END_TEST.md for detailed test flow"
