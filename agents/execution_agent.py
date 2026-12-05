"""
Execution Agent — PAPER TRADING ONLY.

Simulated paper broker: logs paper trades with entry, SL, TP, size
and P&L to data/paper_state.json and data/trades.csv. No MT5, no
broker API, no real money.

GUARD: if cfg["paper_trading"] is False, open_trade() REFUSES to
run. Live mode can only be enabled by editing config.yaml AND
explicitly approving it after reviewing the backtest report.

Paper version of the video's Execution Agent: order_check,
duplicate prevention, magic-number scoping, SL/TP, fill capture.
All simulated — no MT5, no broker API, no real money.
"""
import csv
import json
import logging
import os
from datetime import date, datetime, timezone

log = logging.getLogger(__name__)


class PaperBroker:
    def __init__(self, cfg, base_dir):
        if not cfg.get("paper_trading", True):
            raise RuntimeError(
                "LIVE MODE REFUSED: paper_trading is False in config.yaml. "
                "Live trading is not implemented and must not be enabled "
                "until the backtest report has been reviewed and the user "
                "has explicitly approved it. See README.md."
            )
        self.cfg = cfg
        self.base_dir = base_dir
        self.state_path = os.path.join(base_dir, "data", "paper_state.json")
        self.trades_path = os.path.join(base_dir, "data", "trades.csv")
        os.makedirs(os.path.join(base_dir, "data"), exist_ok=True)
        self.balance = float(cfg["starting_balance"])
        self.magic_number = int(cfg.get("magic_number", 20261126))
        self.open_trades = []
        self.closed_trades = []
        self.daily_pnl = 0.0
        self._load()

    # -- persistence -------------------------------------------------
    def _load(self):
        if os.path.exists(self.state_path):
            try:
                s = json.load(open(self.state_path))
                self.balance = float(s.get("balance", self.balance))
                self.open_trades = s.get("open_trades", [])
                self.closed_trades = s.get("closed_trades", [])
                self.daily_pnl = float(s.get("daily_pnl", 0.0)) if s.get("date") == str(date.today()) else 0.0
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not load paper state (%s) — starting fresh", exc)

    def _save(self):
        json.dump({
            "balance": self.balance, "open_trades": self.open_trades,
            "closed_trades": self.closed_trades, "daily_pnl": self.daily_pnl,
            "date": str(date.today()), "paper_trading": True,
            "magic_number": self.magic_number,
            "last_scan": datetime.now(timezone.utc).isoformat(),
        }, open(self.state_path, "w"), indent=2)

    def _log_trade(self, trade):
        new = not os.path.exists(self.trades_path)
        with open(self.trades_path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(trade.keys()))
            if new:
                w.writeheader()
            w.writerow(trade)

    # -- trading -----------------------------------------------------
    def order_check(self, instrument, direction, entry, stop_loss, take_profit, size):
        """Video's order_check, simulated: returns (ok, reason)."""
        if size is None or size <= 0:
            return False, "order_check failed: size must be > 0"
        if entry <= 0 or stop_loss <= 0 or take_profit <= 0:
            return False, "order_check failed: entry/SL/TP must be > 0"
        if direction in ("BUY", "LONG"):
            if not (stop_loss < entry < take_profit):
                return False, "order_check failed: LONG needs SL < entry < TP"
        elif direction in ("SELL", "SHORT"):
            if not (take_profit < entry < stop_loss):
                return False, "order_check failed: SHORT needs TP < entry < SL"
        else:
            return False, f"order_check failed: unknown direction {direction}"
        return True, "order_check passed"

    def open_trade(self, instrument, direction, entry, stop_loss, take_profit,
                   size, reasoning, confidence=None, atr=None):
        # Duplicate prevention (magic-number scoped): one open trade per instrument
        for t in self.open_trades:
            if t["instrument"] == instrument and t.get("magic_number") == self.magic_number:
                log.warning("Duplicate prevented: already open #%s in %s (magic %s)",
                            t["id"], instrument, self.magic_number)
                return None
        ok, why = self.order_check(instrument, direction, entry, stop_loss, take_profit, size)
        if not ok:
            log.warning("PAPER order rejected for %s: %s", instrument, why)
            return None
        direction = {"BUY": "LONG", "SELL": "SHORT"}.get(direction, direction)
        # Fill capture (paper: fill = requested entry, slippage 0)
        fill_price = round(float(entry), 6)
        trade = {
            "id": len(self.closed_trades) + len(self.open_trades) + 1,
            "instrument": instrument, "direction": direction,
            "entry": fill_price, "fill_price": fill_price, "slippage": 0.0,
            "stop_loss": round(float(stop_loss), 6),
            "take_profit": round(float(take_profit), 6), "size": round(float(size), 6),
            "magic_number": self.magic_number,
            "confidence": confidence,
            "status": "OPEN",
            "opened_at": datetime.now(timezone.utc).isoformat(),
            "reasoning": reasoning,
            # Exit management (2026-12-04): original risk distance is the
            # yardstick for R-multiples; ATR is the trailing step size.
            # Old trades loaded from state lack these — check_exits falls
            # back to entry/SL-derived values, so they still work.
            "risk_distance": round(abs(float(entry) - float(stop_loss)), 6),
            "atr": round(float(atr), 6) if atr else None,
            "best_price": fill_price,
            "partial_done": False,
            "partial_pnl": 0.0,
        }
        self.open_trades.append(trade)
        self._save()
        log.info("PAPER OPEN #%s %s %s @ %s size=%s SL=%s TP=%s magic=%s",
                 trade["id"], instrument, direction, entry, size, stop_loss, take_profit, self.magic_number)
        return trade

    def _finalise_close(self, t, exit_price, reason):
        """Mark one open trade closed at exit_price and bank its P&L.
        Any partial profit already banked is included in the recorded
        total P&L but NOT added to the balance twice."""
        move = (exit_price - t["entry"]) if t["direction"] in ("BUY", "LONG") \
            else (t["entry"] - exit_price)
        remaining_pnl = move * t["size"]
        total_pnl = remaining_pnl + float(t.get("partial_pnl", 0.0))
        t.update({"status": reason, "exit": round(float(exit_price), 6),
                  "pnl": round(float(total_pnl), 2),
                  "closed_at": datetime.now(timezone.utc).isoformat()})
        self.balance += remaining_pnl
        self.daily_pnl += remaining_pnl
        self.closed_trades.append(t)
        self._log_trade(t)
        log.info("PAPER CLOSE #%s %s %s @ %s P&L $%.2f balance $%.2f",
                 t["id"], t["instrument"], reason, exit_price, total_pnl, self.balance)
        return t

    def close_trade_at_market(self, instrument, price, reason):
        """Close the open trade in instrument at the given price
        (used for the opposite-signal exit). Returns the trade or None."""
        for t in list(self.open_trades):
            if t["instrument"] == instrument:
                closed_t = self._finalise_close(t, float(price), reason)
                self.open_trades = [x for x in self.open_trades if x is not t]
                self._save()
                return closed_t
        return None

    def check_exits(self, prices):
        """Manage open trades at current prices (2026-12-04 exit overhaul):
        1) partial profit at +1R (bank half, stop to breakeven),
        2) trailing stop (past +1R, 1x ATR behind best price),
        3) SL / TP, 4) 20-day time exit (mirrors backtest TIMEOUT_20D).
        Returns the list of trades fully closed this scan."""
        closed = []
        still_open = []
        ex = self.cfg.get("exits", {})
        trail_on = bool(ex.get("trailing_enabled", False))
        partial_on = bool(ex.get("partial_enabled", False))
        be_r = float(ex.get("trailing_breakeven_at_r", 1.0))
        trail_mult = float(ex.get("trailing_atr_multiplier", 1.0))
        part_r = float(ex.get("partial_at_r", 1.0))
        part_pct = float(ex.get("partial_pct", 0.5))
        max_hold = int(self.cfg.get("risk", {}).get("max_holding_days", 20))
        now = datetime.now(timezone.utc)
        mutated = False
        for t in self.open_trades:
            price = prices.get(t["instrument"])
            if price is None:
                still_open.append(t)
                continue
            price = float(price)
            direction = t["direction"]
            entry = float(t["entry"])
            # Fallbacks for trades opened before these fields existed.
            risk_dist = float(t.get("risk_distance") or abs(entry - float(t["stop_loss"])) or 1.0)
            atr = t.get("atr")
            atr = float(atr) if atr else risk_dist / 1.5
            # Best price so far — ratchets only in our favour.
            best = float(t.get("best_price", entry))
            best = max(best, price) if direction in ("BUY", "LONG") else min(best, price)
            if best != float(t.get("best_price", entry)):
                mutated = True
            t["best_price"] = best
            r = (best - entry) / risk_dist if direction in ("BUY", "LONG") \
                else (entry - best) / risk_dist
            # 1) Partial: bank half at +1R, move stop to breakeven.
            if partial_on and not t.get("partial_done") and r >= part_r:
                half = float(t["size"]) * part_pct
                move = (price - entry) if direction in ("BUY", "LONG") else (entry - price)
                ppnl = move * half
                t["partial_pnl"] = round(float(t.get("partial_pnl", 0.0)) + ppnl, 2)
                t["size"] = round(float(t["size"]) - half, 6)
                t["partial_done"] = True
                t["stop_loss"] = round(entry, 6)
                self.balance += ppnl
                self.daily_pnl += ppnl
                mutated = True
                log.info("PAPER PARTIAL #%s %s banked $%.2f at +%.2fR, SL to breakeven, size now %s",
                         t["id"], t["instrument"], ppnl, r, t["size"])
            # 2) Trailing: past breakeven, stop trails 1x ATR behind best.
            if trail_on and r >= be_r:
                if direction in ("BUY", "LONG"):
                    new_sl = max(float(t["stop_loss"]), entry, best - trail_mult * atr)
                else:
                    new_sl = min(float(t["stop_loss"]), entry, best + trail_mult * atr)
                if round(new_sl, 6) != float(t["stop_loss"]):
                    t["stop_loss"] = round(float(new_sl), 6)
                    mutated = True
            # 3) SL / TP at current price.
            exit_price, exit_reason = None, None
            if direction in ("BUY", "LONG"):
                if price <= float(t["stop_loss"]):
                    exit_price, exit_reason = float(t["stop_loss"]), "STOP_LOSS"
                elif price >= float(t["take_profit"]):
                    exit_price, exit_reason = float(t["take_profit"]), "TAKE_PROFIT"
            else:
                if price >= float(t["stop_loss"]):
                    exit_price, exit_reason = float(t["stop_loss"]), "STOP_LOSS"
                elif price <= float(t["take_profit"]):
                    exit_price, exit_reason = float(t["take_profit"]), "TAKE_PROFIT"
            # 4) Time exit (mirrors backtest TIMEOUT_20D).
            if exit_price is None:
                try:
                    opened = datetime.fromisoformat(
                        str(t.get("opened_at", "")).replace("Z", "+00:00"))
                    age_days = (now - opened).days
                except Exception:  # noqa: BLE001
                    age_days = 0
                if age_days >= max_hold:
                    exit_price, exit_reason = price, "TIMEOUT_20D"
            if exit_price is None:
                still_open.append(t)
                continue
            closed.append(self._finalise_close(t, exit_price, exit_reason))
        self.open_trades = still_open
        if closed or mutated:
            self._save()
        return closed
