# Zerodha Intelligent Trading System (ZITS)

This system provides automated stock recommendations based on global macro signals, sector rotation, and technical/fundamental stock screening.

## 🚀 How to Run

1. Navigate to the `zerodha_system` directory.
2. Ensure Python 3.10-3.13 is installed.
3. Create a virtual environment:
   ```bash
   python3.11 -m venv .venv
   source .venv/bin/activate
   ```
4. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
5. Run the recommendation engine manually:
   ```bash
   python main.py
   ```

6. **Start the Automated Scheduler** (Production mode):
   ```bash
   python scheduler/daily_runner.py
   ```
   *This will run the engine automatically at 09:00 AM IST every Monday-Friday.*

## 🏗️ Architecture

- **Layer 1: Global Macro Scanner** (`analysis/macro_scanner.py`) - Analyzes US markets, Crude, DXY, and Bond yields.
- **Layer 2: Sector Engine** (`analysis/sector_engine.py`) - Ranks NSE sectors based on macro sentiment.
- **Layer 3: Stock Selection** (`analysis/stock_scanner.py`) - Filters stocks within top sectors using technical (EMA, RSI, Volume) and fundamental (ROE, Debt) metrics.
- **Orchestration**: `main.py` runs the full pipeline and prints a formatted report.

## 🛡️ Disclaimer
Nothing in this system constitutes financial advice. Trading involves risk of capital loss.
