"""
Risk Management Agent — video blueprint decisions.

Returns OPEN / KEEP / CLOSE / REVERSE / SKIP per candidate.
SKIP needs a CONCRETE issue (news block, RR below gate, too many open
trades, daily-loss stop, size 0) — never just "neutral news".
Validation gate: minimum 1.5:1 reward-to-risk, otherwise no trade.
"""
import math


def position_size(equity, entry, stop_loss, cfg):
    risk_pct = cfg["risk"]["risk_per_trade_pct"] / 100.0
    risk_amount = equity * risk_pct
    sl_distance = abs(entry - stop_loss)
    if sl_distance <= 0 or risk_amount <= 0:
        return 0.0, risk_amount
    return risk_amount / sl_distance, risk_amount


def stop_take(entry, atr, direction, cfg):
    r = cfg["risk"]
    sl_dist = r["atr_sl_multiplier"] * atr
    tp_dist = r["reward_to_risk"] * sl_dist
    if direction in ("BUY", "LONG"):
        return entry - sl_dist, entry + tp_dist, sl_dist
    return entry + sl_dist, entry - tp_dist, sl_dist


def reward_to_risk(entry, stop_loss, take_profit):
    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)
    return (reward / risk) if risk > 0 else 0.0


def decide(signal, instrument, entry, stop_loss, take_profit, equity,
           open_trades, daily_pnl, news_block, cfg):
    """signal: LONG/SHORT/WAIT (or BUY/SELL/HOLD). Returns (decision, reason)."""
    r = cfg["risk"]
    sig = {"BUY": "LONG", "SELL": "SHORT", "HOLD": "WAIT"}.get(signal, signal)
    if sig == "WAIT":
        return "SKIP", "No signal (WAIT) — no candidate to open."
    if news_block:
        return "SKIP", "Concrete issue: high/medium-impact news within 2h (News Agent block)."
    rr = reward_to_risk(entry, stop_loss, take_profit)
    if rr < r["min_reward_to_risk"]:
        return "SKIP", f"Concrete issue: reward-to-risk {rr:.2f}:1 is below the {r['min_reward_to_risk']}:1 validation gate."
    if len(open_trades) >= r["max_correlated_open_trades"]:
        return "SKIP", f"Concrete issue: {len(open_trades)} open trade(s), max is {r['max_correlated_open_trades']} (correlation guard)."
    if any(t["instrument"] == instrument for t in open_trades):
        return "KEEP", f"Already holding {instrument} — KEEP existing trade, do not double up."
    daily_limit = equity * r["daily_max_loss_pct"] / 100.0
    if daily_pnl <= -daily_limit:
        return "SKIP", f"Concrete issue: daily paper loss ${daily_pnl:.2f} hit the {r['daily_max_loss_pct']}% daily stop (${daily_limit:.2f})."
    return "OPEN", f"OPEN approved: RR {rr:.2f}:1 passes the {r['min_reward_to_risk']}:1 gate."


def approve(signal, instrument, equity, open_trades, daily_pnl, news_block, cfg):
    """Backwards-compatible wrapper: (approved, reason)."""
    # approve() is called before SL/TP are known in main.py; RR is checked
    # again in decide() once SL/TP exist. Here we only check non-RR guards.
    decision, reason = decide(signal, instrument, 100.0, 99.0, 102.0, equity,
                              open_trades, daily_pnl, news_block, cfg) \
        if signal not in ("HOLD", "WAIT") else ("SKIP", "No signal (HOLD).")
    # The dummy RR above is 2:1, so a SKIP here means a real guard fired.
    if decision == "OPEN":
        return True, reason
    if decision == "KEEP":
        return False, reason
    return False, reason
