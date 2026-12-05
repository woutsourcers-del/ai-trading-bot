#!/usr/bin/env python3
"""
Backtest — FIRST-CLASS deliverable. Same Technical + Risk logic as
main.py, run chronologically across all 12 instruments on shared
equity, 2025-11-26 to 2026-11-26 (daily candles, Yahoo chart API).

Outputs in backtest/:
  prices_<TICKER>.csv, trades.csv, equity_curve.csv, BACKTEST_REPORT.md

Rules (identical to live paper logic):
  * Signal at a bar's close, entered at the NEXT bar's open (no look-ahead).
  * Regime filter (2026-12-04): daily ADX(14) >= 25 required, else no trade.
  * SL = 1.5 x ATR(14), TP = 2x SL distance (RR 2:1, passes the 1.5:1 gate).
  * Confidence >= 50 required. Risk = 1% of equity per trade.
  * Max 2 open trades across ALL instruments, 1 per instrument,
    max holding 20 days, exit on SL/TP (daily High/Low), opposite
    signal, or timeout. Trailing stop (breakeven at +1R, then 1x ATR)
    and partial profit (bank half at +1R) both active.
  * No news block in backtest (no reliable 12-month calendar history).
  * No fees / spread / slippage modelled — real results would be worse.
Usage: python main.py --backtest  (or: python backtest.py)
"""
import argparse
import csv
import logging
import os
import sys

import pandas as pd
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agents.data_feed import fetch_daily  # noqa: E402
from agents.risk_agent import position_size, reward_to_risk, stop_take  # noqa: E402
from agents.technical_agent import compute_indicators, generate_signal  # noqa: E402

log = logging.getLogger("backtest")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def run_backtest(cfg, base_dir, interval=None):
    bt = cfg["backtest"]
    interval = interval or bt.get("interval", "1d")
    start, end = bt["start"], bt["end"]
    out_dir = os.path.join(base_dir, "backtest")
    os.makedirs(out_dir, exist_ok=True)
    starting = float(cfg["starting_balance"])
    equity = starting

    # --- fetch + indicators per instrument ---
    data = {}  # name -> (ticker, df with indicators, index position map)
    for inst in cfg["instruments"]:
        ticker, name = inst["ticker"], inst["name"]
        try:
            df = fetch_daily(ticker, range_="1y")
            df = df[(df.index >= pd.Timestamp(start, tz="UTC")) &
                    (df.index < pd.Timestamp(end, tz="UTC"))]
            if len(df) < 210:
                log.warning("Backtest skipping %s: only %d bars", name, len(df))
                continue
            df = compute_indicators(df, cfg)
            price_path = os.path.join(out_dir, f"prices_{ticker.replace('^', '').replace('=', '_')}.csv")
            df.reset_index().to_csv(price_path, index=False)
            data[name] = (ticker, df)
            log.info("Backtest data %s: %d bars %s to %s", name, len(df),
                     str(df.index[0].date()), str(df.index[-1].date()))
        except Exception as exc:  # noqa: BLE001
            log.warning("Backtest skipping %s: %s", name, exc)
        import time; time.sleep(1)

    if not data:
        raise RuntimeError("Backtest failed: no instrument data could be fetched at all.")

    # --- unified chronological simulation ---
    all_dates = sorted(set().union(*[set(df.index) for _, df in data.values()]))
    # position lookup: name -> {date: row_index}
    pos = {name: {d: i for i, d in enumerate(df.index)} for name, (_, df) in data.items()}
    open_trades = {}  # name -> trade dict + held
    trades = []
    equity_curve = []
    per_inst = {name: {"trades": 0, "wins": 0, "pnl": 0.0, "gross_profit": 0.0, "gross_loss": 0.0}
                for name in data}

    def close_trade(name, trade, exit_price, exit_date, reason):
        nonlocal equity
        move = (exit_price - trade["entry"]) if trade["direction"] == "LONG" \
            else (trade["entry"] - exit_price)
        remaining_pnl = move * trade["size"]
        # Partial profit was already added to equity when banked; the
        # recorded trade P&L is the remainder + the banked partial.
        pnl = remaining_pnl + float(trade.get("partial_pnl", 0.0))
        equity += remaining_pnl
        trade.update({"exit": round(float(exit_price), 6), "exit_date": str(exit_date),
                      "exit_reason": reason, "pnl": round(float(pnl), 2), "status": reason})
        trades.append(trade)
        s = per_inst[name]
        s["trades"] += 1; s["pnl"] += pnl
        if pnl > 0:
            s["wins"] += 1; s["gross_profit"] += pnl
        else:
            s["gross_loss"] += abs(pnl)

    for di, today in enumerate(all_dates):
        # 1) manage open trades against today's High/Low
        for name in list(open_trades):
            ticker, df = data[name]
            if today not in pos[name]:
                continue
            i = pos[name][today]
            row = df.iloc[i]
            t = open_trades[name]
            t["held"] += 1
            # --- trailing stop + partials (mirror live check_exits, 2026-12-04) ---
            ex = cfg.get("exits", {})
            risk_dist = float(t.get("risk_dist") or abs(t["entry"] - t["stop_loss"]))
            atr = float(t.get("atr") or risk_dist / 1.5)
            if t["direction"] == "LONG":
                t["best"] = max(t.get("best", t["entry"]), float(row["High"]))
            else:
                t["best"] = min(t.get("best", t["entry"]), float(row["Low"]))
            r = (t["best"] - t["entry"]) / risk_dist if t["direction"] == "LONG" \
                else (t["entry"] - t["best"]) / risk_dist
            if ex.get("partial_enabled", False) and not t.get("partial_done") \
                    and r >= float(ex.get("partial_at_r", 1.0)):
                fill = t["entry"] + risk_dist * float(ex.get("partial_at_r", 1.0)) \
                    if t["direction"] == "LONG" \
                    else t["entry"] - risk_dist * float(ex.get("partial_at_r", 1.0))
                half = float(t["size"]) * float(ex.get("partial_pct", 0.5))
                ppnl = (fill - t["entry"]) * half if t["direction"] == "LONG" \
                    else (t["entry"] - fill) * half
                equity += ppnl
                t["partial_pnl"] = float(t.get("partial_pnl", 0.0)) + ppnl
                t["size"] = round(float(t["size"]) - half, 6)
                t["partial_done"] = True
                t["stop_loss"] = round(float(t["entry"]), 6)  # breakeven
            if ex.get("trailing_enabled", False) and r >= float(ex.get("trailing_breakeven_at_r", 1.0)):
                mult = float(ex.get("trailing_atr_multiplier", 1.0))
                if t["direction"] == "LONG":
                    t["stop_loss"] = round(max(float(t["stop_loss"]), float(t["entry"]),
                                              t["best"] - mult * atr), 6)
                else:
                    t["stop_loss"] = round(min(float(t["stop_loss"]), float(t["entry"]),
                                              t["best"] + mult * atr), 6)
            exit_price, reason = None, None
            if t["direction"] == "LONG":
                if row["Low"] <= t["stop_loss"]:
                    exit_price, reason = t["stop_loss"], "STOP_LOSS"
                elif row["High"] >= t["take_profit"]:
                    exit_price, reason = t["take_profit"], "TAKE_PROFIT"
            else:
                if row["High"] >= t["stop_loss"]:
                    exit_price, reason = t["stop_loss"], "STOP_LOSS"
                elif row["Low"] <= t["take_profit"]:
                    exit_price, reason = t["take_profit"], "TAKE_PROFIT"
            if exit_price is None and t["held"] >= cfg["risk"]["max_holding_days"]:
                exit_price, reason = float(row["Close"]), "TIMEOUT_20D"
            if exit_price is None:
                sig, _, _, _ = generate_signal(row, cfg)
                opposite = (sig == "SHORT" and t["direction"] == "LONG") or \
                           (sig == "LONG" and t["direction"] == "SHORT")
                if opposite:
                    exit_price, reason = float(row["Close"]), "OPPOSITE_SIGNAL"
            if exit_price is not None:
                close_trade(name, t, exit_price, today.date(), reason)
                del open_trades[name]
        # 2) new signals at today's close, entered at next bar's open
        if len(open_trades) >= cfg["risk"]["max_correlated_open_trades"]:
            pass  # still record equity below
        else:
            for name, (ticker, df) in data.items():
                if name in open_trades or today not in pos[name]:
                    continue
                i = pos[name][today]
                if i < 200 or i + 1 >= len(df):
                    continue
                row, nxt = df.iloc[i], df.iloc[i + 1]
                sig, reasoning, conf, _ = generate_signal(row, cfg)
                if sig == "WAIT":
                    continue
                entry = float(nxt["Open"])
                sl, tp, _ = stop_take(entry, float(row["ATR"]), sig, cfg)
                if reward_to_risk(entry, sl, tp) < cfg["risk"]["min_reward_to_risk"]:
                    continue
                size, risk_amt = position_size(equity, entry, sl, cfg)
                if size <= 0:
                    continue
                open_trades[name] = {
                    "instrument": name, "ticker": ticker, "direction": sig,
                    "entry": round(entry, 6), "entry_date": str(nxt.name.date()),
                    "stop_loss": round(float(sl), 6), "take_profit": round(float(tp), 6),
                    "size": round(float(size), 6), "risk_usd": round(float(risk_amt), 2),
                    "confidence": conf, "held": 0, "reason": reasoning,
                    "atr": float(row["ATR"]),
                    "risk_dist": round(abs(entry - float(sl)), 6),
                    "best": round(entry, 6),
                    "partial_done": False, "partial_pnl": 0.0,
                }
                if len(open_trades) >= cfg["risk"]["max_correlated_open_trades"]:
                    break
        # 3) daily equity (closed + unrealised mark-to-close)
        unreal = 0.0
        for name, t in open_trades.items():
            _, df = data[name]
            if today in pos[name]:
                close = float(df.iloc[pos[name][today]]["Close"])
                move = (close - t["entry"]) if t["direction"] == "LONG" else (t["entry"] - close)
                unreal += move * t["size"]
        equity_curve.append({"date": str(today.date()), "equity": round(equity + unreal, 2)})

    # close anything still open at last close
    for name, t in list(open_trades.items()):
        _, df = data[name]
        last = df.iloc[-1]
        close_trade(name, t, float(last["Close"]), df.index[-1].date(), "END_OF_DATA")
    open_trades.clear()

    # --- write outputs ---
    fields = ["instrument", "ticker", "direction", "entry_date", "entry", "exit_date",
              "exit", "stop_loss", "take_profit", "size", "risk_usd", "confidence",
              "pnl", "status", "exit_reason", "reason"]
    with open(os.path.join(out_dir, "trades.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for t in sorted(trades, key=lambda x: x["entry_date"]):
            w.writerow(t)
    # Deduplicate by calendar date (FX/crypto bars can carry different
    # intraday timestamps for the same date) — keep the last value per date.
    _eq = pd.DataFrame(equity_curve).drop_duplicates(subset=["date"], keep="last")
    _eq.to_csv(os.path.join(out_dir, "equity_curve.csv"), index=False)
    equity_curve = _eq.to_dict("records")

    total = len(trades)
    wins = sum(1 for t in trades if t["pnl"] > 0)
    gross_p = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    gross_l = sum(abs(t["pnl"]) for t in trades if t["pnl"] <= 0)
    total_pnl = sum(t["pnl"] for t in trades)
    profit_factor = round(gross_p / gross_l, 2) if gross_l > 0 else (float("inf") if gross_p > 0 else 0.0)
    win_rate = round(100 * wins / total, 1) if total else 0.0
    avg_win = round(gross_p / wins, 2) if wins else 0.0
    avg_loss = round(gross_l / (total - wins), 2) if total - wins else 0.0
    best = max(trades, key=lambda t: t["pnl"]) if trades else None
    worst = min(trades, key=lambda t: t["pnl"]) if trades else None
    eq = pd.DataFrame(equity_curve)["equity"]
    peak, max_dd = -1e18, 0.0
    for v in eq:
        peak = max(peak, v)
        max_dd = max(max_dd, (peak - v) / peak * 100 if peak else 0)
    total_return = round(100 * total_pnl / starting, 2)
    final_equity = round(starting + total_pnl, 2)

    def _fmt(t):
        return f"${t['pnl']:,.2f} — {t['instrument']} {t['direction']} {t['entry_date']} → {t['exit_date']} ({t['exit_reason']})" if t else "—"

    report = f"""# Backtest Report — 4-Agent AI Trading Bot (DEMO / PAPER ONLY)

**Period:** {start} to 2026-11-26 (daily candles, `{interval}`) · **Starting balance:** ${starting:,.2f} (paper money)
**Instruments:** 12 (EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, XAUUSD, BTCUSD, ETHUSD, USOIL, USTEC)
**Strategy:** EMA 20/50/200 + SMA, RSI(14), ATR(14), ADX(14), Bollinger(20), MACD, Stochastic, VWAP, swing/FVG/liquidity; regime filter daily ADX >= 25; SL = 1.5×ATR, TP = 2× SL (RR 2:1, gate ≥1.5:1), confidence ≥50, 1% risk/trade, max 2 open, max 20-day hold; trailing stop (breakeven at +1R, 1× ATR) + bank half at +1R.
**Generated:** 2026-11-26 · **Files:** `trades.csv`, `equity_curve.csv`, `prices_<TICKER>.csv` in this folder.
**Data source:** Yahoo Finance chart API (direct, no key). yfinance's cookie/crumb fetch fails behind this VM's proxy, so the chart API is used first.

> ⚠️ Read this before any VPS run: this bot must NOT auto-run on the VPS until you have
> reviewed this report and explicitly approved it. See README.md — "VPS gate".

## Headline results

| Metric | Value |
|---|---|
| Total trades | {total} |
| Wins / losses | {wins} / {total - wins} |
| Win rate | {win_rate}% |
| Total P&L | ${total_pnl:,.2f} |
| Total return | {total_return}% on ${starting:,.2f} |
| Profit factor (gross profit / gross loss) | {profit_factor} |
| Average win | ${avg_win:,.2f} |
| Average loss | ${avg_loss:,.2f} |
| Best trade | {_fmt(best)} |
| Worst trade | {_fmt(worst)} |
| Max drawdown (daily equity curve) | {max_dd:.2f}% |
| Final equity | ${final_equity:,.2f} |

## Verdict (honest, no cherry-picking)

"""
    if total == 0:
        report += "No trades were taken — the signal + confidence + RR conditions never aligned. That is itself a result: this rule set is selective, not a money machine.\n"
    elif total_pnl > 0:
        report += (f"The strategy was profitable on this 12-month window (${total_pnl:,.2f}, {total_return}%), "
                   "but with a small sample this is NOT proof it will work live. Do not deploy real money on one backtest.\n")
    elif total_pnl == 0:
        report += "The strategy was flat over 12 months.\n"
    else:
        report += (f"The strategy LOST money on this 12-month window (${total_pnl:,.2f}, {total_return}%). "
                   "Do not use it live as-is. It needs a different rule, different parameters, "
                   "or a different market regime before any real-money consideration.\n")
    report += """
## Per-instrument breakdown

| Instrument | Trades | Wins | P&L |
|---|---:|---:|---:|
"""
    for name, s in per_inst.items():
        report += f"| {name} | {s['trades']} | {s['wins']} | ${s['pnl']:,.2f} |\n"
    report += """
## What this backtest does NOT model (results would be worse in reality)

- **No fees, spread or slippage.** Real trades pay all three.
- **No news block.** No reliable 12-month high-impact calendar history, so the News Agent's 2-hour block was not applied. Live paper runs do apply it.
- **Daily candles only.** The video uses M15 + Daily; this 12-month run uses daily bars because M15 history is too short for 12 months. A shorter M15 test is possible on a shorter window.
- **Simplified P&L model:** P&L = price move × units in USD (see README). Broker pip/contract values differ by instrument — especially USDJPY (price ~159) and USTEC (^NDX ~26,000), where the same 1% risk rule produces very different unit sizes.
- **One window, one parameter set.** No walk-forward or out-of-sample testing. A strategy that wins in one 12-month window can lose in the next.

## How to reproduce

```bash
pip install -r requirements.txt
python main.py --backtest
# outputs land in backtest/ — trades.csv, equity_curve.csv, prices_*.csv, BACKTEST_REPORT.md
```
"""
    with open(os.path.join(out_dir, "BACKTEST_REPORT.md"), "w") as f:
        f.write(report)
    log.info("Backtest done: %d trades, win rate %.1f%%, P&L $%.2f, return %.2f%%, max DD %.2f%%",
             total, win_rate, total_pnl, total_return, max_dd)
    print(report)
    return {"total_trades": total, "win_rate": win_rate, "total_pnl": total_pnl,
            "total_return_pct": total_return, "max_drawdown_pct": round(max_dd, 2),
            "profit_factor": profit_factor}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", default=None)
    args = ap.parse_args()
    base = os.path.dirname(os.path.abspath(__file__))
    cfg = yaml.safe_load(open(os.path.join(base, "config.yaml")))
    run_backtest(cfg, base, interval=args.interval)
