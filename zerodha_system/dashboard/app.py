import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from apscheduler.schedulers.background import BackgroundScheduler
from core.models import PaperTrade
from core.database import SessionLocal
from backtesting.runner import run_backtest
from backtesting.optimizer import optimizer
from harvesters.idea_queue import idea_queue
from harvesters.orchestrator import alpha_harvester
from scheduler.daily_runner import register_jobs

logger = logging.getLogger(__name__)

INTRADAY_CHECK_INTERVAL = 5   # seconds — intraday trades need tight polling
SWING_CHECK_INTERVAL = 30     # seconds — swing/layer3 trades


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start APScheduler in background (non-blocking)
    scheduler = BackgroundScheduler(timezone="Asia/Kolkata")
    register_jobs(scheduler)
    scheduler.start()
    logger.info("🎯 APScheduler started (all 7 jobs + harvesters)")

    # Fire harvesters once immediately on startup (don't wait 30 min)
    asyncio.create_task(asyncio.to_thread(alpha_harvester.run_all))
    logger.info("🌾 Alpha Harvester firing on startup...")

    # Existing trade checker loops
    tasks = [
        asyncio.create_task(_trade_checker_loop("INTRADAY", INTRADAY_CHECK_INTERVAL)),
        asyncio.create_task(_trade_checker_loop("SWING", SWING_CHECK_INTERVAL)),
    ]
    yield
    for t in tasks:
        t.cancel()
    scheduler.shutdown(wait=False)
    logger.info("Dashboard shutdown complete")


app = FastAPI(title="Paper Trading Dashboard", lifespan=lifespan)


@app.get("/api/walk-forward")
def api_walk_forward(symbol: str = "RELIANCE"):
    """Run Walk-Forward validation to test strategy robustness."""
    try:
        report = optimizer.walk_forward_validation(symbol)
        if not report:
            return JSONResponse({"error": f"Validation failed for {symbol}"}, status_code=404)
        return JSONResponse(report)
    except Exception as e:
        logger.error(f"Walk-forward API failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/optimize")
def api_optimize(symbol: str = "RELIANCE"):
    """Run VectorBT parameter optimization for a symbol."""
    try:
        best_params = optimizer.optimize_wma(symbol)
        if not best_params:
            return JSONResponse({"error": f"Optimization failed for {symbol}"}, status_code=404)
        return JSONResponse(best_params)
    except Exception as e:
        logger.error(f"Optimization API failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/catalysts")
def api_catalysts():
    """Fetch recent alpha catalysts from the harvester queue."""
    recent = sorted(idea_queue.ideas, key=lambda x: x['timestamp'], reverse=True)[:15]
    return JSONResponse({
        "catalysts": [
            {
                "symbol": i['symbol'],
                "title": i['title'],
                "type": i['signal_type'],
                "source": i['source'],
                "confidence": i['confidence'],
                "age": str(datetime.now() - i['timestamp']).split('.')[0]
            }
            for i in recent
        ]
    })

def _fetch_live_prices(symbols: list[str]) -> dict[str, float]:
    """Fetch current prices for a list of NSE symbols via yfinance."""
    if not symbols:
        return {}
    import yfinance as yf
    prices = {}
    for sym in symbols:
        try:
            ticker_sym = f"{sym}.NS" if not sym.endswith(".NS") else sym
            info = yf.Ticker(ticker_sym).fast_info
            price = getattr(info, 'last_price', None) or getattr(info, 'regular_market_price', None)
            if price:
                prices[sym] = round(float(price), 2)
        except Exception as e:
            logger.warning(f"Price fetch failed for {sym}: {e}")
    return prices


async def _trade_checker_loop(trade_type_filter: str, interval: int):
    """
    Separate loops for INTRADAY (5s) and SWING/LAYER3 (30s).
    INTRADAY runs at 5-second intervals to avoid stale-price stop triggers
    during volatile sessions.
    """
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(_check_and_close_trades, trade_type_filter)
        except Exception as e:
            logger.error(f"Trade checker [{trade_type_filter}] error: {e}")


def _check_and_close_trades(trade_type_filter: str = None):
    """Fetch live prices and evaluate open trades that match the given type filter."""
    import pytz
    from execution.paper_broker import paper_broker

    db = SessionLocal()
    try:
        query = db.query(PaperTrade).filter(PaperTrade.is_active == True)
        if trade_type_filter == "INTRADAY":
            query = query.filter(PaperTrade.trade_type == "INTRADAY")
        elif trade_type_filter == "SWING":
            query = query.filter(PaperTrade.trade_type != "INTRADAY")
        active = query.all()
    finally:
        db.close()

    if not active:
        return

    live_prices = _fetch_live_prices([t.symbol for t in active])
    if not live_prices:
        return

    ist = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist)
    market_closed = (now_ist.hour > 15) or (now_ist.hour == 15 and now_ist.minute >= 30)

    db = SessionLocal()
    try:
        query = db.query(PaperTrade).filter(PaperTrade.is_active == True)
        if trade_type_filter == "INTRADAY":
            query = query.filter(PaperTrade.trade_type == "INTRADAY")
        elif trade_type_filter == "SWING":
            query = query.filter(PaperTrade.trade_type != "INTRADAY")
        active_trades = query.all()
        changed = False
        for trade in active_trades:
            price = live_prices.get(trade.symbol)
            if not price:
                continue
            paper_broker._evaluate_trade(db, trade, price, market_closed=market_closed)
            changed = True
        if changed:
            db.commit()
            logger.info(f"Background checker [{trade_type_filter}]: trades evaluated.")
    except Exception as e:
        logger.error(f"_check_and_close_trades [{trade_type_filter}] failed: {e}")
        db.rollback()
    finally:
        db.close()


@app.get("/api/trades")
def api_trades():
    """JSON endpoint polled by the dashboard every N seconds."""
    db = SessionLocal()
    try:
        all_trades = db.query(PaperTrade).order_by(PaperTrade.entry_date.desc()).all()
    finally:
        db.close()

    open_trades = [t for t in all_trades if t.is_active]
    closed_trades = [t for t in all_trades if not t.is_active]

    # Fetch live prices for open trades
    live_prices = _fetch_live_prices([t.symbol for t in open_trades])

    today = date.today()

    open_list = []
    for t in open_trades:
        cmp = live_prices.get(t.symbol)
        unreal_pnl = round((cmp - t.entry_price) * t.quantity, 2) if cmp else None
        days = (today - t.entry_date.date()).days if t.entry_date else 0
        open_list.append({
            "symbol": t.symbol,
            "type": t.trade_type or "LAYER3",
            "entry": t.entry_price,
            "cmp": cmp,
            "target": t.target_price,
            "sl": t.stop_loss,
            "score": t.score or 0,
            "days": days,
            "unreal_pnl": unreal_pnl,
        })

    closed_list = []
    for t in closed_trades:
        gross = t.pnl or 0
        charges = t.charges_total or 0
        net_after_tax = t.net_after_tax if t.net_after_tax is not None else (t.net_pnl or gross)
        tax = t.tax or 0
        closed_list.append({
            "symbol": t.symbol,
            "type": t.trade_type or "LAYER3",
            "entry": t.entry_price,
            "exit": t.exit_price,
            "gross_pnl": gross,
            "charges": charges,
            "tax": tax,
            "net_pnl": net_after_tax,
            "r_multiple": t.r_multiple,
            "catalyst": t.catalyst_type,
            "reason": t.exit_reason or "MANUAL",
        })

    total_gross = round(sum(t.pnl or 0 for t in closed_trades), 2)
    total_charges = round(sum(t.charges_total or 0 for t in closed_trades), 2)
    total_tax = round(sum(t.tax or 0 for t in closed_trades), 2)
    total_net = round(sum(
        t.net_after_tax if t.net_after_tax is not None else (t.net_pnl or t.pnl or 0)
        for t in closed_trades
    ), 2)
    total_unreal = round(sum(
        (live_prices.get(t.symbol, t.entry_price) - t.entry_price) * t.quantity
        for t in open_trades
    ), 2)
    total_capital_used = round(sum(t.entry_price * t.quantity for t in open_trades), 2)

    winners = [t for t in closed_trades if (t.pnl or 0) > 0]
    losers = [t for t in closed_trades if (t.pnl or 0) <= 0]
    win_rate = round(len(winners) / len(closed_trades) * 100) if closed_trades else 0
    avg_win = round(sum(t.net_after_tax or 0 for t in winners) / len(winners), 2) if winners else 0
    avg_loss = round(sum(t.net_after_tax or 0 for t in losers) / len(losers), 2) if losers else 0
    loss_rate = 1 - (win_rate / 100)
    expectancy = round((win_rate / 100 * avg_win) + (loss_rate * avg_loss), 2) if closed_trades else 0

    return JSONResponse({
        "open": open_list,
        "closed": closed_list,
        "summary": {
            "gross_pnl": total_gross,
            "total_charges": total_charges,
            "total_tax": total_tax,
            "net_pnl": total_net,
            "unrealized_pnl": total_unreal,
            "capital_used": total_capital_used,
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "expectancy": expectancy,
            "open_count": len(open_trades),
            "closed_count": len(closed_trades),
        },
        "last_updated": datetime.now().strftime("%H:%M:%S"),
    })


@app.get("/api/backtest")
def api_run_backtest(symbol: str = "RELIANCE"):
    """Trigger a backtest for a specific symbol."""
    try:
        metrics, report = run_backtest(symbol)
        if not metrics:
            return JSONResponse({"error": f"No data found for {symbol}"}, status_code=404)
        return JSONResponse({
            "metrics": metrics,
            "report": report
        })
    except Exception as e:
        logger.error(f"Backtest API failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(content=_html())


def _html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Paper Trading Dashboard</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: #0d1117; color: #c9d1d9; font-family: 'Segoe UI', monospace; font-size: 14px; }
  header { background: #161b22; border-bottom: 1px solid #30363d; padding: 16px 24px; display: flex; align-items: center; justify-content: space-between; }
  header h1 { font-size: 18px; font-weight: 600; color: #f0f6fc; }
  #status { font-size: 12px; color: #8b949e; }
  #status span { color: #3fb950; font-weight: 600; }
  .summary-bar { display: flex; gap: 12px; padding: 16px 24px; flex-wrap: wrap; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 14px 20px; min-width: 160px; flex: 1; }
  .card .label { font-size: 11px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px; }
  .card .value { font-size: 22px; font-weight: 700; margin-top: 4px; }
  .pos { color: #3fb950; }
  .neg { color: #f85149; }
  .neu { color: #c9d1d9; }
  section { padding: 0 24px 24px; }
  h2 { font-size: 14px; font-weight: 600; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px; margin: 20px 0 10px; }
  table { width: 100%; border-collapse: collapse; background: #161b22; border-radius: 8px; overflow: hidden; border: 1px solid #30363d; }
  th { background: #1c2128; color: #8b949e; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; padding: 10px 14px; text-align: right; }
  th:first-child, th:nth-child(2) { text-align: left; }
  td { padding: 10px 14px; border-top: 1px solid #21262d; text-align: right; }
  td:first-child, td:nth-child(2) { text-align: left; }
  .sym { font-weight: 600; color: #79c0ff; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 600; }
  .badge-intraday { background: #1f3a5f; color: #79c0ff; }
  .badge-swing { background: #2d2d0e; color: #e3b341; }
  .badge-layer3 { background: #1e1e1e; color: #8b949e; }
  .empty { color: #484f58; text-align: center; padding: 24px; font-style: italic; }
  #refresh-bar { height: 2px; background: #21262d; position: fixed; top: 0; left: 0; width: 100%; }
  #refresh-progress { height: 2px; background: #3fb950; width: 0%; transition: width 0.1s linear; }
  .spinner { display: inline-block; width: 8px; height: 8px; border: 2px solid #3fb950; border-top-color: transparent; border-radius: 50%; animation: spin 0.6s linear infinite; margin-right: 6px; vertical-align: middle; }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
</head>
<body>

<div id="refresh-bar"><div id="refresh-progress"></div></div>

<header>
  <h1>&#x25CF; Paper Trading Dashboard</h1>
  <div id="status">Connecting...</div>
</header>

<section id="catalyst-section">
  <h2>Alpha Intelligence (Live Catalysts)</h2>
  <div id="catalyst-container" style="display:flex; gap:12px; overflow-x:auto; padding-bottom:10px; margin-bottom:10px">
    <div class="empty">No catalysts detected yet... run a scan to fetch.</div>
  </div>
</section>

<div class="summary-bar" id="summary-bar">
  <div class="card"><div class="label">Gross PnL</div><div class="value neu" id="s-gross">—</div></div>
  <div class="card"><div class="label">Net PnL</div><div class="value neu" id="s-net">—</div></div>
  <div class="card"><div class="label">Unrealized</div><div class="value neu" id="s-unreal">—</div></div>
  <div class="card"><div class="label">Capital Used</div><div class="value neu" id="s-capital">—</div></div>
  <div class="card"><div class="label">Win Rate</div><div class="value neu" id="s-winrate">—</div></div>
  <div class="card"><div class="label">Expectancy</div><div class="value neu" id="s-expectancy">—</div></div>
  <div class="card"><div class="label">Open / Closed</div><div class="value neu" id="s-counts">—</div></div>
</div>

<section id="open-positions-container">
  <!-- Dynamic sections for Intraday, Swing, Layer 3 will be injected here -->
</section>

<section id="backtest-section">
  <h2>Strategy Backtester</h2>
  <div class="card" style="display:flex; gap:10px; align-items:center; margin-bottom:15px">
    <input type="text" id="bt-symbol" value="RELIANCE" style="background:#0d1117; color:#f0f6fc; border:1px solid #30363d; padding:8px 12px; border-radius:6px; font-family:monospace; width:150px">
    <button onclick="runBacktest()" id="bt-btn" style="background:#238636; color:#fff; border:none; padding:8px 16px; border-radius:6px; font-weight:600; cursor:pointer">Run Backtest</button>
    <div id="bt-status" style="font-size:12px; color:#8b949e"></div>
  </div>
  <div id="bt-results" style="display:none">
    <div class="summary-bar" style="padding:0; margin-bottom:15px">
      <div class="card"><div class="label">Return %</div><div class="value" id="bt-return">—</div></div>
      <div class="card"><div class="label">Sharpe</div><div class="value" id="bt-sharpe">—</div></div>
      <div class="card"><div class="label">Drawdown</div><div class="value neg" id="bt-dd">—</div></div>
      <div class="card"><div class="label">Win Rate</div><div class="value" id="bt-winrate">—</div></div>
      <div class="card"><div class="label">Profit Factor</div><div class="value" id="bt-pf">—</div></div>
    </div>
    <div id="bt-report" style="font-family:monospace; font-size:12px; background:#161b22; border:1px solid #30363d; padding:15px; border-radius:8px; line-height:1.6"></div>
  </div>

  <div style="margin-top:20px; border-top: 1px solid #30363d; padding-top:20px">
    <h2>VectorBT Multi-Parameter Optimizer</h2>
    <div class="card" style="display:flex; gap:10px; align-items:center; margin-bottom:15px">
        <button onclick="runOptimization()" id="opt-btn" style="background:#8957e5; color:#fff; border:none; padding:8px 16px; border-radius:6px; font-weight:600; cursor:pointer">Find Best WMA Params</button>
        <div id="opt-status" style="font-size:12px; color:#8b949e"></div>
    </div>
    <div id="opt-results" style="display:none; font-family:monospace; background:#161b22; padding:15px; border-radius:8px; border:1px solid #30363d">
        <div>Best Config Found:</div>
        <div style="margin:10px 0; color:#79c0ff; font-size:16px">WMA Fast: <span id="opt-fast"></span> | WMA Slow: <span id="opt-slow"></span> | RSI Entry: <span id="opt-rsi"></span></div>
        <div>Expected Sharpe: <b class="pos" id="opt-sharpe"></b></div>
    </div>
  </div>

  <div style="margin-top:20px; border-top: 1px solid #30363d; padding-top:20px">
    <h2>Anti-Overfitting (Walk-Forward)</h2>
    <div class="card" style="display:flex; gap:10px; align-items:center; margin-bottom:15px">
        <button onclick="runWalkForward()" id="wf-btn" style="background:#d29922; color:#fff; border:none; padding:8px 16px; border-radius:6px; font-weight:600; cursor:pointer">Validate Strategy Robustness</button>
        <div id="wf-status" style="font-size:12px; color:#8b949e"></div>
    </div>
    <div id="wf-results" style="display:none; font-family:monospace; background:#161b22; padding:15px; border-radius:8px; border:1px solid #30363d">
        <div id="wf-report"></div>
    </div>
  </div>
</section>

<section>
  <h2>Closed Trades</h2>
  <table id="closed-table">
    <thead>
      <tr>
        <th>Symbol</th><th>Type</th><th>Entry &#x20B9;</th><th>Exit &#x20B9;</th>
        <th>Gross PnL</th><th>Charges</th><th>Tax</th><th>Net PnL</th><th>R</th><th>Catalyst</th><th>Result</th>
      </tr>
    </thead>
    <tbody id="closed-body"><tr><td colspan="11" class="empty">Loading...</td></tr></tbody>
  </table>
  <p style="color:#484f58;font-size:11px;margin-top:8px;padding-left:2px">
    * Intraday profits: speculative business income taxed at your income slab rate — not auto-calculated here.
    Delivery profits: STCG @ 20% (Budget 2024, effective Jul 23 2024).
  </p>
</section>

<script>
const REFRESH_INTERVAL = 30000; // 30 seconds
let progressTimer = null;

function fmt(n) {
  if (n == null) return '—';
  return new Intl.NumberFormat('en-IN', {maximumFractionDigits: 2, minimumFractionDigits: 2}).format(n);
}

function pnlClass(n) {
  if (n == null) return 'neu';
  return n > 0 ? 'pos' : n < 0 ? 'neg' : 'neu';
}

function pnlStr(n) {
  if (n == null) return '—';
  return (n >= 0 ? '+' : '') + fmt(n);
}

function badgeClass(type) {
  if (!type) return 'badge-layer3';
  const t = type.toUpperCase();
  if (t === 'INTRADAY') return 'badge-intraday';
  if (t === 'SWING') return 'badge-swing';
  return 'badge-layer3';
}

function renderOpen(trades) {
  const container = document.getElementById('open-positions-container');
  if (!trades.length) {
    container.innerHTML = '<h2>Open Positions</h2><div class="empty">No open positions</div>';
    return;
  }

  // Group trades by type
  const groups = {
    'INTRADAY': [],
    'SWING': [],
    'LAYER3': []
  };
  
  trades.forEach(t => {
    const type = (t.type || 'LAYER3').toUpperCase();
    if (!groups[type]) groups[type] = [];
    groups[type].push(t);
  });

  let html = '';
  const types = ['INTRADAY', 'SWING', 'LAYER3'];
  
  types.forEach(type => {
    const list = groups[type];
    if (list.length === 0) return;

    html += `<h2>${type} POSITIONS</h2>`;
    html += `
      <table>
        <thead>
          <tr>
            <th>Symbol</th><th>Entry &#x20B9;</th><th>CMP &#x20B9;</th>
            <th>Target &#x20B9;</th><th>SL &#x20B9;</th><th>Unreal. PnL</th><th>Score</th><th>Days</th>
          </tr>
        </thead>
        <tbody>
          ${list.map(t => `
            <tr>
              <td class="sym">${t.symbol}</td>
              <td>${fmt(t.entry)}</td>
              <td>${t.cmp != null ? fmt(t.cmp) : '—'}</td>
              <td>${fmt(t.target)}</td>
              <td>${fmt(t.sl)}</td>
              <td class="${pnlClass(t.unreal_pnl)}">${pnlStr(t.unreal_pnl)}</td>
              <td>${t.score}</td>
              <td>${t.days}d</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;
  });

  container.innerHTML = html;
}

function renderClosed(trades) {
  const tbody = document.getElementById('closed-body');
  if (!trades.length) {
    tbody.innerHTML = '<tr><td colspan="11" class="empty">No closed trades yet</td></tr>';
    return;
  }
  tbody.innerHTML = trades.map(t => {
    const rStr = t.r_multiple != null ? `${t.r_multiple > 0 ? '+' : ''}${t.r_multiple}R` : '—';
    const rCls = t.r_multiple != null ? pnlClass(t.r_multiple) : 'neu';
    return `
    <tr>
      <td class="sym">${t.symbol}</td>
      <td><span class="badge ${badgeClass(t.type)}">${t.type}</span></td>
      <td>${fmt(t.entry)}</td>
      <td>${fmt(t.exit)}</td>
      <td class="${pnlClass(t.gross_pnl)}">${pnlStr(t.gross_pnl)}</td>
      <td class="neg">-${fmt(t.charges)}</td>
      <td class="neg">${t.tax > 0 ? '-' + fmt(t.tax) : '—'}</td>
      <td class="${pnlClass(t.net_pnl)}" style="font-weight:600">${pnlStr(t.net_pnl)}</td>
      <td class="${rCls}">${rStr}</td>
      <td style="color:#8b949e;font-size:11px">${t.catalyst || '—'}</td>
      <td>${t.reason}</td>
    </tr>`;
  }).join('');
}

function renderSummary(s) {
  const set = (id, val, cls) => {
    const el = document.getElementById(id);
    if (el) {
        el.textContent = val;
        el.className = 'value ' + cls;
    }
  };
  const rs = (v) => (v >= 0 ? '+' : '') + '₹' + fmt(v);
  set('s-gross',    rs(s.gross_pnl),       pnlClass(s.gross_pnl));
  set('s-net',      rs(s.net_pnl),         pnlClass(s.net_pnl));
  set('s-unreal',   rs(s.unrealized_pnl),  pnlClass(s.unrealized_pnl));
  set('s-capital',  '₹' + fmt(s.capital_used), 'neu');
  set('s-winrate',  s.win_rate + '%',       s.win_rate >= 50 ? 'pos' : 'neg');
  set('s-expectancy', (s.expectancy >= 0 ? '+' : '') + '₹' + fmt(s.expectancy), pnlClass(s.expectancy));
  set('s-counts',   s.open_count + ' / ' + s.closed_count, 'neu');
}

function setStatus(msg, loading) {
  const el = document.getElementById('status');
  el.innerHTML = loading
    ? `<span class="spinner"></span><span>${msg}</span>`
    : `Last updated: <span>${msg}</span>`;
}

function animateProgress() {
  const bar = document.getElementById('refresh-progress');
  let pct = 0;
  clearInterval(progressTimer);
  bar.style.width = '0%';
  const step = 100 / (REFRESH_INTERVAL / 100);
  progressTimer = setInterval(() => {
    pct = Math.min(pct + step, 100);
    bar.style.width = pct + '%';
    if (pct >= 100) clearInterval(progressTimer);
  }, 100);
}

function renderCatalysts(catalysts) {
  const container = document.getElementById('catalyst-container');
  if (!catalysts || !catalysts.length) {
    container.innerHTML = '<div class="empty">No catalysts detected yet... run a scan to fetch.</div>';
    return;
  }
  
  container.innerHTML = catalysts.map(c => `
    <div class="card" style="min-width: 250px; max-width: 250px; padding: 12px; border-left: 4px solid #79c0ff">
      <div style="display:flex; justify-content:space-between; align-items:start; margin-bottom:6px">
        <span class="sym">${c.symbol || 'MARKET'}</span>
        <span style="font-size:10px; color:#8b949e">${c.age} ago</span>
      </div>
      <div style="font-size:12px; font-weight:600; line-height:1.4; height:34px; overflow:hidden; margin-bottom:8px">${c.title}</div>
      <div style="display:flex; justify-content:space-between; align-items:center">
        <span class="badge badge-layer3" style="font-size:9px">${c.source}</span>
        <span style="font-size:10px; color:${c.confidence > 0.7 ? '#3fb950' : '#8b949e'}">Conf: ${Math.round(c.confidence*100)}%</span>
      </div>
    </div>
  `).join('');
}

async function refresh() {
  setStatus('Fetching...', true);
  try {
    const [tradesRes, catalystRes] = await Promise.all([
      fetch('/api/trades'),
      fetch('/api/catalysts')
    ]);
    
    const tradesData = await tradesRes.json();
    const catalystData = await catalystRes.json();
    
    renderOpen(tradesData.open);
    renderClosed(tradesData.closed);
    renderSummary(tradesData.summary);
    renderCatalysts(catalystData.catalysts);
    
    setStatus(tradesData.last_updated, false);
    animateProgress();
  } catch (e) {
    setStatus('Error — retrying...', false);
  }
}

async function runBacktest() {
  const symbol = document.getElementById('bt-symbol').value;
  const statusEl = document.getElementById('bt-status');
  const btn = document.getElementById('bt-btn');
  const resultsDiv = document.getElementById('bt-results');
  
  statusEl.textContent = 'Running backtest (this may take a few seconds)...';
  btn.disabled = true;
  btn.style.opacity = '0.5';
  
  try {
    const res = await fetch(`/api/backtest?symbol=${symbol}`);
    const data = await res.json();
    
    if (data.error) {
      statusEl.innerHTML = `<span class="neg">${data.error}</span>`;
      resultsDiv.style.display = 'none';
    } else {
      const m = data.metrics;
      const r = data.report;
      
      document.getElementById('bt-return').textContent = m.total_return_pct + '%';
      document.getElementById('bt-return').className = 'value ' + pnlClass(m.total_return_pct);
      document.getElementById('bt-sharpe').textContent = m.sharpe_ratio;
      document.getElementById('bt-sharpe').className = 'value ' + (m.sharpe_ratio > 1 ? 'pos' : 'neu');
      document.getElementById('bt-dd').textContent = m.max_drawdown_pct + '%';
      document.getElementById('bt-winrate').textContent = m.win_rate_pct + '%';
      document.getElementById('bt-winrate').className = 'value ' + (m.win_rate_pct > 45 ? 'pos' : 'neu');
      document.getElementById('bt-pf').textContent = m.profit_factor;
      document.getElementById('bt-pf').className = 'value ' + (m.profit_factor > 1.5 ? 'pos' : 'neu');
      
      const reportHtml = `
        <div style="margin-bottom:10px">Validation Status: <b class="${r.status === 'PASS' ? 'pos' : 'neg'}">${r.status}</b></div>
        ${Object.keys(r.metrics).map(k => {
          const item = r.metrics[k];
          return `<div>• ${k.replace(/_/g, ' ')}: ${item.value} (Threshold: ${item.threshold}) → <span class="${item.passed ? 'pos' : 'neg'}">${item.passed ? 'PASS' : 'FAIL'}</span></div>`;
        }).join('')}
      `;
      document.getElementById('bt-report').innerHTML = reportHtml;
      resultsDiv.style.display = 'block';
      statusEl.textContent = 'Backtest complete.';
    }
  } catch (e) {
    statusEl.innerHTML = '<span class="neg">API error occurred.</span>';
  } finally {
    btn.disabled = false;
    btn.style.opacity = '1';
  }
}

async function runOptimization() {
  const symbol = document.getElementById('bt-symbol').value;
  const statusEl = document.getElementById('opt-status');
  const btn = document.getElementById('opt-btn');
  const resultsDiv = document.getElementById('opt-results');
  
  statusEl.textContent = 'Scanning 100+ parameter combinations via VectorBT...';
  btn.disabled = true;
  btn.style.opacity = '0.5';
  
  try {
    const res = await fetch(`/api/optimize?symbol=${symbol}`);
    const data = await res.json();
    
    if (data.error) {
      statusEl.innerHTML = `<span class="neg">${data.error}</span>`;
      resultsDiv.style.display = 'none';
    } else {
      document.getElementById('opt-fast').textContent = data.fast;
      document.getElementById('opt-slow').textContent = data.slow;
      document.getElementById('opt-rsi').textContent = data.rsi;
      document.getElementById('opt-sharpe').textContent = data.sharpe.toFixed(2);
      
      resultsDiv.style.display = 'block';
      statusEl.textContent = 'Optimization complete.';
    }
  } catch (e) {
    statusEl.innerHTML = '<span class="neg">API error occurred.</span>';
  } finally {
    btn.disabled = false;
    btn.style.opacity = '1';
  }
}

async function runWalkForward() {
  const symbol = document.getElementById('bt-symbol').value;
  const statusEl = document.getElementById('wf-status');
  const btn = document.getElementById('wf-btn');
  const resultsDiv = document.getElementById('wf-results');
  const reportDiv = document.getElementById('wf-report');
  
  statusEl.textContent = 'Simulating rolling periods (In-Sample vs Out-of-Sample)...';
  btn.disabled = true;
  btn.style.opacity = '0.5';
  
  try {
    const res = await fetch(`/api/walk-forward?symbol=${symbol}`);
    const data = await res.json();
    
    if (data.error) {
      statusEl.innerHTML = `<span class="neg">${data.error}</span>`;
      resultsDiv.style.display = 'none';
    } else {
      const robustness = data.robustness_score;
      const statusCls = robustness > 0.7 ? 'pos' : robustness > 0.4 ? 'neu' : 'neg';
      const statusTxt = robustness > 0.7 ? 'HIGHLY ROBUST' : robustness > 0.4 ? 'ADAPTIVE' : 'OVERFITTED';
      
      reportDiv.innerHTML = `
        <div style="margin-bottom:10px">Robustness Score: <b class="${statusCls}">${robustness.toFixed(2)}</b> (${statusTxt})</div>
        <div style="color:#8b949e; font-size:11px">
          <div>• In-Sample Sharpe: ${data.is_params.sharpe.toFixed(2)}</div>
          <div>• Out-of-Sample Sharpe: ${data.oos_sharpe.toFixed(2)}</div>
          <div>• Out-of-Sample Return: ${data.oos_return.toFixed(2)}%</div>
        </div>
      `;
      
      resultsDiv.style.display = 'block';
      statusEl.textContent = 'Validation complete.';
    }
  } catch (e) {
    statusEl.innerHTML = '<span class="neg">API error occurred.</span>';
  } finally {
    btn.disabled = false;
    btn.style.opacity = '1';
  }
}

refresh();
setInterval(refresh, REFRESH_INTERVAL);
</script>
</body>
</html>"""
