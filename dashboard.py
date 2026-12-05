#!/usr/bin/env python3
"""
Local dashboard v2 — video: http://127.0.0.1:8765

Stdlib only (no extra deps). Shows agent status, watchlist, PnL,
API cost, countdown to next scan, pause / run scan.
Binds 127.0.0.1 only — not exposed to the internet.
Run:  python dashboard.py   (or: python main.py --loop --dashboard)

v2 changes (2026-11-27, user request: "can I see if open trades are
in profit or loss?"):
- Each OPEN trade now shows its live current price, SL, TP, size,
  UNREALISED (floating) P&L in $ and % of position notional, and the
  price distance left to TP and to SL — green if in profit, red if
  in loss. The old dashboard left the P&L column blank for open
  trades, so there was no way to tell.
- Top line also shows total unrealised P&L and Equity
  (Balance + total unrealised P&L).
- /api/status JSON carries the same fields per open trade
  (current_price, unrealised_pnl, unrealised_pnl_pct, sl, tp,
  dist_tp, dist_sl).
- Live price comes from the same Yahoo Finance chart API endpoint
  used by agents/data_feed.py (_chart_api: query1/query2
  /v8/finance/chart/<ticker>), cheapest call: range=1d, interval=1d
  (1 bar, last close = current price). It is fetched with plain
  urllib (stdlib) instead of data_feed.fetch_bars() on purpose:
  fetch_bars pulls pandas and retries for up to ~60s, which would
  stall a dashboard page load; the dashboard needs a short (8s)
  timeout and a graceful fallback. Prices are cached for 60s so a
  page refresh does not hammer Yahoo. If Yahoo is unreachable the
  page still loads — price/P&L show as "—" and a note says so.
- NO trading logic changed here. NO trailing stop was added: exits
  are still the fixed SL/TP set at entry in agents/execution_agent.py
  (check_exits closes only on SL/TP). Unrealised P&L is display-only
  floating profit/loss; it only becomes realised P&L (and changes
  Balance) when a trade closes at SL/TP.
"""
import json
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Live-price cache: {ticker: (fetched_epoch, price_or_None)} — 60s TTL.
_PRICE_CACHE = {}
_PRICE_CACHE_TTL = 60
_PRICE_LOCK = threading.Lock()
_YAHOO_HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"]
_YAHOO_HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ai-trading-bot-demo/1.0"}


def _load_state():
    p = os.path.join(BASE_DIR, "data", "paper_state.json")
    try:
        return json.load(open(p))
    except Exception:
        return {"balance": 10000.0, "open_trades": [], "closed_trades": [], "daily_pnl": 0.0}


def _paused():
    return os.path.exists(os.path.join(BASE_DIR, "data", "paused"))


def _fetch_price(ticker):
    """Last close for ticker from Yahoo chart API (range=1d, interval=1d).

    Same endpoint as agents/data_feed._chart_api, stdlib urllib only,
    8s timeout, one attempt per host. Returns float or None — never raises.
    """
    now = time.time()
    with _PRICE_LOCK:
        hit = _PRICE_CACHE.get(ticker)
        if hit and (now - hit[0]) < _PRICE_CACHE_TTL:
            return hit[1]
    price = None
    for host in _YAHOO_HOSTS:
        try:
            req = urllib.request.Request(
                f"{host}/v8/finance/chart/{ticker}?range=1d&interval=1d",
                headers=_YAHOO_HEADERS,
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.load(resp)
            res = data["chart"]["result"][0]
            closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
            if closes:
                price = float(closes[-1])
                break
        except Exception:
            continue
    with _PRICE_LOCK:
        _PRICE_CACHE[ticker] = (now, price)
    return price


def _ticker_for(instrument, cfg):
    for inst in cfg.get("instruments", []):
        if inst.get("name") == instrument:
            return inst.get("ticker")
    return None


def _enrich_open_trades(cfg):
    """Add live price + floating P&L to each open trade.

    Returns (enriched_list, total_unrealised_pnl, price_available, as_of_iso).
    Unrealised P&L: LONG (current-entry)*size, SHORT (entry-current)*size.
    unrealised_pnl_pct: unrealised P&L as % of position notional (entry*size).
    dist_tp / dist_sl: price distance still to go to TP / SL (positive =
    not yet hit). If the live price is unavailable every derived field
    is None and the page shows "—" instead of crashing.
    """
    s = _load_state()
    enriched = []
    total = 0.0
    any_price = False
    as_of = None
    for t in s.get("open_trades", []):
        e = dict(t)
        e["sl"] = t.get("stop_loss")
        e["tp"] = t.get("take_profit")
        ticker = _ticker_for(t.get("instrument"), cfg)
        price = _fetch_price(ticker) if ticker else None
        e["current_price"] = round(price, 6) if price is not None else None
        if price is not None:
            any_price = True
            as_of = datetime.now(timezone.utc).isoformat()
            entry = float(t["entry"])
            size = float(t["size"])
            direction = t.get("direction", "")
            if direction in ("BUY", "LONG"):
                pnl = (price - entry) * size
                dist_tp = float(t["take_profit"]) - price
                dist_sl = price - float(t["stop_loss"])
            else:  # SHORT / SELL
                pnl = (entry - price) * size
                dist_tp = price - float(t["take_profit"])
                dist_sl = float(t["stop_loss"]) - price
            notional = entry * size if entry * size else 0.0
            e["unrealised_pnl"] = round(pnl, 2)
            e["unrealised_pnl_pct"] = round(100 * pnl / notional, 2) if notional else 0.0
            e["dist_tp"] = round(dist_tp, 6)
            e["dist_sl"] = round(dist_sl, 6)
            e["dist_tp_pct"] = round(100 * dist_tp / entry, 2) if entry else None
            e["dist_sl_pct"] = round(100 * dist_sl / entry, 2) if entry else None
            total += pnl
        else:
            e["unrealised_pnl"] = None
            e["unrealised_pnl_pct"] = None
            e["dist_tp"] = None
            e["dist_sl"] = None
            e["dist_tp_pct"] = None
            e["dist_sl_pct"] = None
        enriched.append(e)
    return enriched, round(total, 2), any_price, as_of


def _pnl_style(pnl):
    """Inline colour for a P&L number: green profit, red loss, plain zero/None."""
    if pnl is None:
        return ""
    if pnl > 0:
        return "color:green;font-weight:bold"
    if pnl < 0:
        return "color:red;font-weight:bold"
    return ""


def _fmt_price(v):
    return f"{v:,.6f}" if v is not None else "—"


def _fmt_money(v):
    if v is None:
        return "—"
    sign = "+" if v > 0 else ""
    return f"{sign}${v:,.2f}"


def status_dict(cfg):
    import yaml
    cfg = cfg or yaml.safe_load(open(os.path.join(BASE_DIR, "config.yaml")))
    s = _load_state()
    closed = s.get("closed_trades", [])
    wins = sum(1 for t in closed if t.get("pnl", 0) > 0)
    total_pnl = sum(t.get("pnl", 0) for t in closed)
    last_scan = s.get("last_scan")
    next_scan = None
    if last_scan:
        try:
            dt = datetime.fromisoformat(last_scan)
            next_scan = (dt.timestamp() + cfg["scan"]["interval_minutes"] * 60)
        except Exception:
            pass
    open_enriched, total_unrealised, price_available, price_as_of = _enrich_open_trades(cfg)
    balance = round(float(s.get("balance", 10000)), 2)
    return {
        "paper_trading": True,
        "paused": _paused(),
        "balance": balance,
        "starting_balance": cfg["starting_balance"],
        "total_pnl": round(total_pnl, 2),
        "total_unrealised_pnl": total_unrealised,
        "equity": round(balance + total_unrealised, 2),
        "open_trades": len(open_enriched),
        "closed_trades": len(closed),
        "win_rate": round(100 * wins / len(closed), 1) if closed else 0.0,
        "daily_pnl": round(float(s.get("daily_pnl", 0)), 2),
        "api_cost_usd": 0.0,  # rule-based fallback; AIClient tracks real cost when a key is set
        "ai_provider": os.getenv("AI_PROVIDER", cfg.get("ai", {}).get("provider", "none")),
        "last_scan": last_scan,
        "next_scan_epoch": next_scan,
        "scan_interval_minutes": cfg["scan"]["interval_minutes"],
        "instruments": [i["name"] for i in cfg["instruments"]],
        "open": open_enriched,
        "closed_recent": closed[-10:],
        "live_price_available": price_available,
        "live_price_as_of": price_as_of,
        "agents": {
            "news": "ok (ForexFactory + FRED, fallback if offline)",
            "technical": "ok (EMA/SMA/RSI/ATR/ADX/Bollinger/MACD/Stochastic/VWAP)",
            "risk": "ok (RR gate >= 1.5:1, 1% risk/trade)",
            "execution": "PAPER ONLY",
        },
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body, ctype="text/html"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        import yaml
        cfg = yaml.safe_load(open(os.path.join(BASE_DIR, "config.yaml")))
        if self.path.startswith("/api/status"):
            return self._send(json.dumps(status_dict(cfg), indent=2), "application/json")
        if self.path.startswith("/pause"):
            open(os.path.join(BASE_DIR, "data", "paused"), "w").write("paused\n")
            return self._send("<p>Paused. <a href='/'>Back</a></p>")
        if self.path.startswith("/resume"):
            try:
                os.remove(os.path.join(BASE_DIR, "data", "paused"))
            except FileNotFoundError:
                pass
            return self._send("<p>Resumed. <a href='/'>Back</a></p>")
        s = status_dict(cfg)
        open_rows = "".join(
            f"<tr><td>{t['id']}</td><td>{t['instrument']}</td><td>{t['direction']}</td>"
            f"<td>{_fmt_price(t['entry'])}</td>"
            f"<td>{_fmt_price(t.get('current_price'))}</td>"
            f"<td>{_fmt_price(t.get('sl'))}</td>"
            f"<td>{_fmt_price(t.get('tp'))}</td>"
            f"<td>{t.get('size', '')}</td>"
            f"<td style=\"{_pnl_style(t.get('unrealised_pnl'))}\">{_fmt_money(t.get('unrealised_pnl'))}"
            + (f" ({t['unrealised_pnl_pct']:+.2f}%)" if t.get('unrealised_pnl_pct') is not None else "")
            + "</td>"
            f"<td>{_fmt_price(t.get('dist_tp'))}"
            + (f" ({t['dist_tp_pct']:+.2f}%)" if t.get('dist_tp_pct') is not None else "")
            + "</td>"
            f"<td>{_fmt_price(t.get('dist_sl'))}"
            + (f" ({t['dist_sl_pct']:+.2f}%)" if t.get('dist_sl_pct') is not None else "")
            + "</td>"
            f"<td>{t['status']}</td></tr>"
            for t in s["open"]
        )
        closed_rows = "".join(
            f"<tr><td>{t['id']}</td><td>{t['instrument']}</td><td>{t['direction']}</td>"
            f"<td>{t['entry']}</td><td>{t.get('pnl', '')}</td><td>{t['status']}</td></tr>"
            for t in s["closed_recent"]
        )
        price_note = (
            f"Live prices as of {s['live_price_as_of']} (Yahoo, cached 60s)."
            if s["live_price_available"]
            else "Live price unavailable — Yahoo unreachable, showing entry/SL/TP only. Refresh to retry."
        )
        html = f"""<html><head><title>AI Trading Bot — PAPER ONLY</title></head><body>
<h1>4-Agent AI Trading Bot — PAPER TRADING ONLY</h1>
<p><b>Balance:</b> ${s['balance']:,.2f} (started ${s['starting_balance']:,.2f}) |
<b>Total realised P&amp;L:</b> ${s['total_pnl']:,.2f} | <b>Daily P&amp;L:</b> ${s['daily_pnl']:,.2f}</p>
<p><b>Unrealised (floating) P&amp;L:</b> <span style="{_pnl_style(s['total_unrealised_pnl'])}">${s['total_unrealised_pnl']:+,.2f}</span> |
<b>Equity (Balance + floating):</b> ${s['equity']:,.2f}</p>
<p><b>Open:</b> {s['open_trades']} | <b>Closed:</b> {s['closed_trades']} |
<b>Win rate:</b> {s['win_rate']}% | <b>API cost:</b> ${s['api_cost_usd']:.4f} (provider: {s['ai_provider']})</p>
<p><b>Status:</b> {'⏸ PAUSED' if s['paused'] else '▶ RUNNING'} |
<b>Last scan:</b> {s['last_scan']} | <b>Next scan in:</b> {s['scan_interval_minutes']} min cycle</p>
<p><a href='/pause'>Pause</a> | <a href='/resume'>Resume</a> | <a href='/api/status'>JSON</a></p>
<h2>Agents</h2><ul>{''.join(f'<li><b>{k}:</b> {v}</li>' for k, v in s['agents'].items())}</ul>
<h2>Watchlist</h2><p>{', '.join(s['instruments'])}</p>
<h2>Open Trades — floating P&amp;L</h2>
<p>{price_note} Unrealised P&amp;L is floating: green = in profit, red = in loss. It only becomes realised when a trade closes at SL/TP. No trailing stop — exits are fixed SL/TP only.</p>
<table border='1'><tr><th>#</th><th>Instrument</th><th>Dir</th><th>Entry</th><th>Current</th><th>SL</th><th>TP</th><th>Size</th><th>Unrealised P&amp;L</th><th>Dist to TP</th><th>Dist to SL</th><th>Status</th></tr>{open_rows if open_rows else "<tr><td colspan='12'>No open trades</td></tr>"}</table>
<h2>Closed Trades — realised P&amp;L</h2>
<table border='1'><tr><th>#</th><th>Instrument</th><th>Dir</th><th>Entry</th><th>P&amp;L</th><th>Status</th></tr>{closed_rows if closed_rows else "<tr><td colspan='6'>No closed trades yet</td></tr>"}</table>
<p>Demo only — no live trading, no real money. Review backtest/BACKTEST_REPORT.md before any VPS run.</p>
</body></html>"""
        return self._send(html)


def run_dashboard(cfg):
    host = cfg["dashboard"]["host"]
    port = int(cfg["dashboard"]["port"])
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"Dashboard at http://{host}:{port} (127.0.0.1 only)")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    import yaml
    cfg = yaml.safe_load(open(os.path.join(BASE_DIR, "config.yaml")))
    srv = run_dashboard(cfg)
    try:
        while True:
            import time
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.shutdown()
