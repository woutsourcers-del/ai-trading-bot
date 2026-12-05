#!/usr/bin/env python3
"""
4-Agent AI Trading Bot — DEMO / PAPER TRADING ONLY.

Scan every 15 min, serial, no overlap (lock file). 3 AI calls per scan
(News, Technical, Risk — Execution is Python, not AI). Weekend
(Sat/Sun UTC): only BTCUSD and ETHUSD.
    python main.py --once                 # one cycle now
    python main.py --loop                 # repeat every 15 min
    python main.py --loop --dashboard     # + local dashboard http://127.0.0.1:8765
    python main.py --dashboard            # dashboard only
    python main.py --backtest             # 12-month historical backtest
No live trading. No real money. No MT5 connection.
"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone

import yaml
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agents.ai_client import AIClient  # noqa: E402
from agents.execution_agent import PaperBroker  # noqa: E402
from agents.news_agent import analyse_news  # noqa: E402
from agents.notifier import format_alert, send_alert  # noqa: E402
from agents.risk_agent import decide, position_size, stop_take  # noqa: E402
from agents.technical_agent import analyse_instrument  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")


def load_config():
    with open(os.path.join(BASE_DIR, "config.yaml")) as f:
        return yaml.safe_load(f)


def is_weekend():
    return datetime.now(timezone.utc).weekday() >= 5  # Sat=5, Sun=6


def run_cycle(cfg, broker, ai):
    lock = os.path.join(BASE_DIR, "data", "scan.lock")
    if os.path.exists(lock):
        log.info("Scan already running (lock exists) — skipping to avoid overlap")
        return
    if os.path.exists(os.path.join(BASE_DIR, "data", "paused")):
        log.info("Paused (data/paused exists) — skipping scan")
        return
    open(lock, "w").write(str(time.time()))
    try:
        _run_cycle_inner(cfg, broker, ai)
    finally:
        try:
            os.remove(lock)
        except FileNotFoundError:
            pass


def _run_cycle_inner(cfg, broker, ai):
    weekend = is_weekend()
    instruments = cfg["instruments"]
    if weekend:
        allowed = set(cfg["scan"]["weekend_only"])
        instruments = [i for i in instruments if i["name"] in allowed]
        log.info("Weekend (UTC) — crypto only: %s", [i["name"] for i in instruments])
    # 1. News Analyst (AI call 1, or rule-based fallback)
    news = analyse_news(cfg, instruments)
    ai.ask("You are a News Analyst for FX/crypto. Return JSON {bias, reason} per instrument.",
           f"Events: {news['events']}. Yields: {news['yields']}. Headlines: {news['headlines'][:3]}") \
        if ai.active else None
    log.info("News Agent: %s | Yields 2y=%s 10y=%s spread=%s | USD bias %s",
             news["reason"], news["yields"]["us_2y"], news["yields"]["us_10y"],
             news["yields"]["spread_10y_2y"], news["yields"]["usd_bias"])
    prices = {}
    for inst in instruments:
        name, ticker = inst["name"], inst["ticker"]
        # 2. Technical Analyst (AI call 2, or rule-based fallback)
        tech = analyse_instrument(ticker, cfg)
        if tech.get("error"):
            log.warning("Technical %s: %s", name, tech["reasoning"])
            continue
        prices[name] = tech["daily_close"]
        signal = tech["signal"]  # LONG / SHORT / WAIT
        log.info("Technical %s: %s conf %s | %s", name, signal, tech["confidence"], tech["reasoning"])
        # Opposite-signal exit (2026-12-04, mirrors backtest): if the fresh
        # signal points the other way, close the open trade at the close.
        for ot in list(broker.open_trades):
            if ot["instrument"] == name:
                opposite = (signal == "SHORT" and ot["direction"] == "LONG") or \
                           (signal == "LONG" and ot["direction"] == "SHORT")
                if opposite:
                    ct = broker.close_trade_at_market(name, tech["daily_close"], "OPPOSITE_SIGNAL")
                    if ct is not None:
                        send_alert(f"📄 PAPER CLOSE #{ct['id']} {name} OPPOSITE_SIGNAL "
                                   f"@ {ct['exit']} P&L ${ct['pnl']:.2f} | Balance ${broker.balance:.2f}")
        if signal == "WAIT":
            continue
        direction = signal
        entry = tech["daily_close"]
        sl, tp, _ = stop_take(entry, tech["atr_daily"], direction, cfg)
        # 3. Risk Agent (AI call 3, or rule-based fallback)
        decision, why = decide(signal, name, entry, sl, tp, broker.balance,
                               broker.open_trades, broker.daily_pnl,
                               news["blocked"], cfg)
        log.info("Risk %s: %s — %s", name, decision, why)
        if decision != "OPEN":
            continue
        size, risk_amt = position_size(broker.balance, entry, sl, cfg)
        if size <= 0:
            log.warning("Risk %s: position size is 0 — skipping", name)
            continue
        trade = broker.open_trade(name, direction, entry, sl, tp, size,
                                  f"{tech['reasoning']} Risk ${risk_amt:.2f} (1%). News: {news['reason']}",
                                  confidence=tech["confidence"], atr=tech["atr_daily"])
        if trade is None:
            continue  # duplicate / order_check rejection
        news_summary = news["per_instrument"].get(name, {}).get("reason", "")
        send_alert(format_alert(trade, confidence=tech["confidence"],
                                reasoning=tech["reasoning"], news_summary=news_summary))
    closed = broker.check_exits(prices)
    for t in closed:
        send_alert(f"📄 PAPER CLOSE #{t['id']} {t['instrument']} {t['status']} "
                   f"@ {t['exit']} P&L ${t['pnl']:.2f} | Balance ${broker.balance:.2f}")
    broker._save()
    log.info("Cycle done. Balance $%.2f | Open %d | Closed %d | Daily P&L $%.2f | AI calls %d | API cost $%.4f",
             broker.balance, len(broker.open_trades), len(broker.closed_trades),
             broker.daily_pnl, ai.calls, ai.api_cost_usd)


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"))
    cfg = load_config()
    if not cfg.get("paper_trading", True):
        print("REFUSED: paper_trading is False. Live trading is not implemented. "
              "See README.md — review the backtest report first.")
        return 2
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--dashboard", action="store_true")
    ap.add_argument("--backtest", action="store_true")
    args = ap.parse_args()
    if args.backtest:
        from backtest import run_backtest
        run_backtest(cfg, BASE_DIR)
        return 0
    if args.dashboard and not args.loop and not args.once:
        from dashboard import run_dashboard
        srv = run_dashboard(cfg)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            srv.shutdown()
        return 0
    ai = AIClient(cfg)
    log.info("PAPER TRADING ONLY — starting balance check, AI provider=%s (cost $0 if no key)",
             ai.provider)
    broker = PaperBroker(cfg, BASE_DIR)
    srv = None
    if args.dashboard:
        from dashboard import run_dashboard
        srv = run_dashboard(cfg)
    try:
        if args.loop:
            while True:
                run_cycle(cfg, broker, ai)
                time.sleep(cfg["scan"]["interval_minutes"] * 60)
        else:
            run_cycle(cfg, broker, ai)
    except KeyboardInterrupt:
        log.info("Stopped by user")
    finally:
        if srv:
            srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
