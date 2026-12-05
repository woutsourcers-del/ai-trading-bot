# 4-Agent AI Trading Bot — Paper Trading Only

> ⚠️ **PAPER TRADING ONLY — do not use with real money.**
>
> This bot places **simulated paper trades only**. It has no live-trading
> implementation, no broker API, and no MT5 connection — it cannot move real
> money. The code **refuses to run** if `paper_trading` is set to `false` in
> `config.yaml`. Nothing in this repo is financial advice, and the backtest
> results below are evidence from one historical window, not proof of future
> performance.

A rule-based 4-agent trading bot that scans 12 instruments every 15 minutes:
**News**, **Technical**, **Risk** and **Execution** agents, working in series.
Built following the [Ritish Labs](https://ritishlabs.com/workbooks/ai-trading-bot-part-5-workbook)
tutorial *"How to Build a 4-Agent AI Trading Bot (Zero Coding)"* (video, 46:08,
published 23 Nov 2026 — <https://m.youtube.com/watch?v=phJQqgPS9nw>), then
modified with a regime filter, partial-profit exits and a time exit (see
[What was changed](#what-was-changed-from-the-tutorial)).

## What it is

| Agent | What it does |
|---|---|
| 1. News Analyst | ForexFactory calendar (high **and** medium impact), FRED US 2yr/10yr yields, headline feeds (GDELT / Fed / ECB, best-effort). Output per instrument: BULLISH / BEARISH / NEUTRAL + reason. A dead feed logs a warning and is recorded as degraded — it never kills a scan. Blocks new trades for 2h around high/medium-impact events. |
| 2. Technical Analyst | M15 (up to 300 closed candles) + Daily (up to 100), excluding the forming candle. EMA 20/50/200, SMA 20/50/200, RSI 14, ATR 14, ADX 14, Bollinger 20, MACD 12/26/9, Stochastic 14/3/3, VWAP on M15, plus swing highs/lows, support/resistance, supply/demand, liquidity sweeps / FVG / order blocks (simplified, rule-based). Output: LONG / SHORT / WAIT + entry, SL, TP, reasoning, confidence 0–100 (minimum 50). |
| 3. Risk Management | Returns OPEN / KEEP / CLOSE / REVERSE / SKIP per candidate. SKIP needs a **concrete** issue (news block, reward-to-risk below the gate, too many open trades, daily-loss stop) — never just "neutral news". **Validation gate: minimum 1.5:1 reward-to-risk, otherwise no trade.** |
| 4. Execution (paper only) | Simulated paper broker: `order_check`, duplicate prevention (one open trade per instrument, magic number `20261126`), SL/TP, fill capture (fill = entry, slippage 0 in paper). Trades are logged to `data/paper_state.json` and `data/trades.csv`. No MT5, no broker API. |

**Scan:** every 15 minutes, serial, no overlap (lock file `data/scan.lock`).
Up to 3 AI calls per scan (News, Technical, Risk); Execution is Python, not AI.
**Weekend (Sat/Sun UTC): only BTCUSD and ETHUSD** — FX/metals/oil/indices are closed.

**Instruments (12, from the workbook — the video says 11, the workbook lists 12):**
EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, XAUUSD, BTCUSD,
ETHUSD, USOIL, USTEC.

**Risk (configurable in `config.yaml`):** 1% of equity per trade. The video
defaults to 5% per trade — that is high risk and is **not** used here (noted in
`config.yaml` as `video_risk_per_trade_pct: 5.0` for reference only). Max 2
correlated open trades, 3% daily max loss, max 20-day hold. SL = 1.5 × ATR(14),
TP = 2 × SL distance (2:1 reward-to-risk, gate ≥ 1.5:1).

**AI is optional:** with no key set, all three agent calls use the deterministic
rule-based fallback (same RSI/EMA/RR logic) and API cost is $0.00 — the bot and
the backtest run fully offline. Set `AI_PROVIDER=deepseek|grok` plus the key in
`.env` to enable LLM calls (DeepSeek Chat or Grok fast-reasoning).

> ⚠️ **Do not repeat the tutorial creator's profit claim as fact.** The video
> claims ₹1 lakh profit in 1 week — that is **unverified**, and the same video
> shows another example where a $1,000 account falls to **$298**. Treat both as
> anecdotes, not evidence. The backtests in this repo are the only evidence
> that counts here.

## What was changed from the tutorial

Deployed 4 Dec 2026, after re-running the backtest with each change
(see [Backtest results](#backtest-results)):

- **Daily ADX(14) ≥ 25 regime filter** (`config.yaml` → `regime.adx_min: 25`).
  Trend trades only when the daily ADX shows a real trend; below 25 the market
  is ranging and the confluence system gets whipsawed, so the bot sits out.
- **Bank half the position at +1R, stop moved to breakeven**
  (`exits.partial_enabled: true`, `partial_at_r: 1.0`, `partial_pct: 0.5`).
- **20-day time exit** — a trade that hasn't hit SL/TP after 20 days closes at
  the current price (mirrors the backtest's `TIMEOUT_20D`).
- **Opposite-signal exit** — if a fresh signal points the other way, the open
  trade closes at the current price.
- **Trailing stop OFF** (`exits.trailing_enabled: false`). A 1× ATR trailing
  stop (breakeven at +1R) was tested and collapsed the backtest return to
  +0.11% — it kills returns in this system. The code is still there and can be
  re-enabled in `config.yaml`, but the backtest says don't.

## Backtest results

12 months, 26 Nov 2025 – 26 Nov 2026, daily candles, $10,000 paper starting
balance, same Technical + Risk logic as the live loop, signals entered at the
next bar's open (no look-ahead). Reproduce with `python main.py --backtest`.

| Variant | Return | Trades | Win rate | Profit factor | Max drawdown |
|---|---:|---:|---:|---:|---:|
| **Original** (no regime filter, no partials) | **+5.81%** | 24 | 45.8% | 1.48 | 4.57% |
| **Regime-only** (ADX ≥ 25) | **+4.74%** | 13 | 53.8% | 1.95 | 4.17% |
| **Regime + partials** (current live rules) | **+3.09%** | 22 | 68.2% | 1.44 | 2.66% |
| **Regime + trailing stop** (rejected) | **+0.11%** | 27 | 55.6% | 1.01 | 4.34% |

Full reports and trade lists: `backtest_baseline_20261126/` (original),
`backtest_variants/report_v3_regime_only.md`, `report_v5_regime_partials.md`
(current rules — also in `backtest/`), `report_v4_regime_trailing.md`, and
`report_v2_full_fixes.md` (+1.23%, an intermediate variant with both trailing
and partials on).

**This is evidence, not proof.** One 12-month window, 13–27 trades, no
fees/spread/slippage modelled, no news block in the backtest (no reliable
12-month calendar history), daily candles only (the live loop uses M15 +
Daily), simplified P&L (price move × units in USD — broker pip/contract values
differ, especially USDJPY and USTEC), no walk-forward or out-of-sample testing.
A strategy that wins in one window can lose in the next. The regime + partials
rules were chosen because they had the **lowest drawdown (2.66%)** and the
highest win rate, not the highest return — the original's +5.81% came with
more whipsaw risk.

## Live status

Paper trading on an Oracle Always Free VPS (Ubuntu 24.04, 1 OCPU / 1 GB RAM)
since **26 Nov 2026**, via a systemd timer running one scan every 15 minutes
(`:00, :15, :30, :45`). No live trading, no MT5 (MT5 needs Windows; this VPS
is Linux), no firewall ports opened. Dashboard is localhost-only
(`http://127.0.0.1:8765`, view via SSH port forwarding).

## How to run

Requires Python 3.10+.

```bash
git clone <this-repo>
cd ai-trading-bot
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python main.py --once                 # one full scan cycle
python main.py --loop                 # repeat every 15 min
python main.py --loop --dashboard     # + dashboard at http://127.0.0.1:8765
python main.py --dashboard            # dashboard only
python main.py --backtest             # 12-month backtest, writes backtest/
```

Or use the demo runner: `bash run_demo.sh` (creates the venv, installs deps,
runs one paper cycle).

Paper state lives in `data/paper_state.json` and `data/trades.csv` (created on
first run, git-ignored). Delete `data/` to reset the demo balance to $10,000.
Create `data/paused` (or use the dashboard's Pause link) to skip scans without
stopping the timer.

### Optional: Telegram alerts

```bash
cp .env.example .env
# edit .env — never share or commit .env
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

Create a bot via @BotFather, then get your chat id by messaging the bot and
visiting `https://api.telegram.org/bot<TOKEN>/getUpdates`. Only that chat ID
gets alerts. Without these values the bot still runs — alerts just go to the
log. Telegram is entirely optional and off by default.

### Optional: AI (DeepSeek / Grok)

In `.env`, set `AI_PROVIDER=deepseek` (or `grok`) plus `DEEPSEEK_API_KEY`
(or `GROK_API_KEY` / `XAI_API_KEY`). With no key, the rule-based fallback runs
at $0.00. See `.env.example`.

## Deploying to a VPS

`deploy.sh` installs the bot on an Ubuntu VPS with a systemd service + timer.
Read it before running it.

> ⚠️ **`deploy.sh` wipes `data/` (`rm -rf data`) in step 3** — it resets the
> paper state to a fresh $10,000 and deletes all open/closed paper trades.
> That is correct for a **first** install, but **never run `deploy.sh` on a VPS
> that already has live paper trades you care about**. To update code on a
> running install, copy the changed files only (stop the timer first, restart
> it after) and leave `data/paper_state.json` alone. See
> `docs/UPDATE_2026-12-04.md` for the update procedure used on 4 Dec 2026.

```bash
# On the VPS, as user ubuntu, from the repo folder:
bash deploy.sh
# It checks paper_trading=true, creates .venv, installs deps,
# runs one test scan from a fresh $10,000 paper state,
# installs + enables ai-trading-bot.service / ai-trading-bot.timer.
```

Verify with: `systemctl status ai-trading-bot.timer --no-pager` and
`journalctl -u ai-trading-bot --no-pager -n 50`. Stop any time with
`sudo systemctl disable --now ai-trading-bot.timer` (stops future scans; does
not delete paper trades or files). The dashboard is **not** started by the
timer — start it separately if wanted:
`nohup .venv/bin/python main.py --dashboard > dashboard.log 2>&1 &`, and view
it over an SSH tunnel (`ssh -L 8765:127.0.0.1:8765 <user>@<host>`). Do **not**
open port 8765 in the cloud firewall.

## Files

```
ai-trading-bot/
  main.py                  one cycle / --loop / --dashboard / --backtest (15-min, serial, no overlap)
  backtest.py              12-month chronological backtest, shared equity
  dashboard.py             local dashboard http://127.0.0.1:8765 (stdlib only)
  config.yaml              12 instruments, risk (1%), RR gate 1.5:1, scan 15 min,
                           regime filter, exits (partials on, trailing off)
  requirements.txt         lightweight deps only (pandas, numpy, yfinance, requests, pyyaml, python-dotenv)
  .env.example             Telegram + AI credentials template (no real values)
  run_demo.sh              demo runner: venv + deps + one paper cycle
  deploy.sh                VPS deploy — ⚠️ wipes data/ (see above)
  ai-trading-bot.service   systemd oneshot service: one paper scan per run
  ai-trading-bot.timer     systemd timer: every 15 min (:00, :15, :30, :45)
  agents/
    data_feed.py           Yahoo chart API (primary) + yfinance fallback
    news_agent.py          ForexFactory high/medium + FRED yields + headlines
    technical_agent.py     EMA/SMA/RSI/ATR/ADX/Bollinger/MACD/Stochastic/VWAP + FVG/sweeps
    risk_agent.py          OPEN/KEEP/CLOSE/REVERSE/SKIP + RR gate + position sizing
    execution_agent.py     PAPER broker: order_check, duplicates, magic number, fill capture,
                           partials, trailing stop, 20-day time exit
    ai_client.py           optional DeepSeek/Grok, $0 rule-based fallback when no key
    notifier.py            Telegram (optional) or log alerts, video format
  backtest/                current-rules report + trades.csv + equity_curve.csv + prices_*.csv
  backtest_baseline_20261126/  original (pre-filter) report + data
  backtest_variants/       v2–v5 variant reports + trade lists
  docs/
    SETUP_SUMMARY.md       original setup summary (Nov 2026, placeholders for VPS details)
    VPS_DEPLOY.md          original VPS deploy note (historical)
    DASHBOARD_V2_UPDATE.md dashboard v2 update note (historical)
    UPDATE_2026-12-04.md   regime filter + partials update procedure (Dec 2026)
  data/                    paper_state.json, trades.csv (created on first run, git-ignored)
```

## Switching to MT5 demo later (outline only — NOT implemented)

1. Open a **demo** (not live) MT5 account with a broker that offers MT5 demo.
2. MT5 needs Windows — use a Windows VPS / Windows machine, not a Linux VPS.
3. Replace `agents/execution_agent.py` (`PaperBroker`) with an MT5 client
   (MetaTrader5 Python package, Windows only) that places demo orders with the
   same SL/TP/size the Risk Agent calculated. Keep News / Technical / Risk
   unchanged — only Execution changes.
4. Paper-test the MT5 demo for at least 2–4 weeks before even *thinking*
   about live, and never enable live from this codebase without a separate,
   explicit review.

## License

MIT — see [LICENSE](LICENSE).
