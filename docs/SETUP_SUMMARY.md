> **Note for this repo:** this is the original 26–27 Nov 2026 setup summary, kept as a historical record. Some details (VPS IP, SSH key file) have been replaced with placeholders, and the one-off packaging tarballs it mentions are not included in this repo.

# Ritish Labs 4-Agent AI Trading Bot — Setup Summary
Paper / demo only. No live trading, no real money, no MT5.

## Source
- Video: "How to Build a 4-Agent AI Trading Bot (Zero Coding)" — Ritish Labs, 46:08, published 2026-11-23
  https://m.youtube.com/watch?v=phJQqgPS9nw
- Workbook (free): https://ritishlabs.com/workbooks/ai-trading-bot-part-5-workbook
- Built: 2026-11-26. Backtest approved by user 2026-11-26 14:45 IST. Paper run deployed on VPS 2026-11-26 22:23 IST.

## Architecture
- 4 agents, serial scan every 15 minutes, no overlap (lock file)
  - News Agent: ForexFactory calendar (high/medium), FRED US 2y/10y yields, GDELT/Fed/ECB/EIA headlines. Output BULLISH/BEARISH/NEUTRAL + reason. Blocks trading 2h around high/medium events.
  - Technical Agent: up to 300 closed M15 candles + 100 closed daily, excluding forming candle. EMA 20/50/200, SMA 20/50/200, RSI 14, ATR 14, ADX 14, Bollinger 20, MACD 12/26/9, Stochastic 14/3/3, VWAP, swing highs/lows, support/resistance, supply/demand, liquidity zones/sweeps, FVG, order blocks. Output LONG/SHORT/WAIT + entry, SL, TP, reasoning, confidence 0-100 (min confidence 50).
  - Risk Agent: OPEN / KEEP / CLOSE / REVERSE / SKIP. SKIP needs a concrete issue, not just neutral news.
  - Execution Agent: Python paper broker only (no MT5, no broker API). order_check, duplicate prevention (one open trade per instrument, magic number 20261126), SL/TP, fill capture (slippage 0).
- Validation gate: minimum reward-to-risk 1.5:1. TP distance = 2x SL distance. SL = 1.5 x ATR(14).
- Risk: 1% per trade (video default is 5% — NOT used, too high). Max 2 correlated open trades. Daily max loss 3%. Max holding 20 days.
- AI: optional. AI_PROVIDER=none by default, rule-based fallback runs at $0.00 cost. Optional DeepSeek (cheapest, $2 min recharge) or Grok free. 3 AI calls per scan when a key is set (News, Technical, Risk).
- Data feed: Yahoo Finance chart API (query1/query2 /v8/finance/chart) as primary, yfinance as fallback. Direct chart API used because yfinance cookie/crumb fails behind proxy.

## Instruments (12, from workbook — video says 11)
EURUSDm, GBPUSDm, USDJPYm, USDCHFm, USDCADm, AUDUSDm, NZDUSDm, XAUUSDm, BTCUSDm, ETHUSDm, USOILm, USTECm
Yahoo tickers: EURUSD=X, GBPUSD=X, USDJPY=X, USDCHF=X, USDCAD=X, AUDUSD=X, NZDUSD=X, GC=F, BTC-USD, ETH-USD, CL=F, ^NDX
Weekend Sat/Sun UTC: only BTCUSD and ETHUSD.

## Backtest (user's gate, delivered 2026-11-26)
- Period: 2025-11-26 to 2026-11-26, daily candles, starting $10,000 paper
- Results: 24 trades, 11 wins / 13 losses, win rate 45.8%, total P&L +$581.49, total return +5.81%, final equity $10,581.49, profit factor 1.48, avg win $163.31, avg loss $93.46, max drawdown 4.57%
- Best: +$203.27 XAUUSD SHORT 2026-11-19 → 2026-11-25 TAKE_PROFIT
- Worst: -$102.98 ETHUSD SHORT 2026-06-26 → 2026-07-02 STOP_LOSS
- Per instrument: XAUUSD 5 trades, 4 wins, +$518.47; AUDUSD 1/1 +$199.24; USOIL 2/1 +$96.72; BTCUSD 8/3 -$74.00; ETHUSD 6/2 -$56.57; USDCAD 1/0 -$100.62; EURUSD 1/0 -$1.75; GBPUSD, USDJPY, USDCHF, NZDUSD, USTEC 0 trades
- Limitations: no fees/spread/slippage, no news block, daily candles only (not M15), simplified P&L (price move x units), one window/parameter set, no walk-forward, small sample (24 trades) — not proof it will work live.
- Files: backtest/BACKTEST_REPORT.md, trades.csv (24 trades), equity_curve.csv (366 rows), prices_<TICKER>.csv x12

## Codebase (local)
- Location: ~/workspace/ai-trading-bot/
- main.py (--once / --loop / --dashboard / --backtest), backtest.py, dashboard.py, config.yaml, requirements.txt, run_demo.sh, .env.example
- agents/: data_feed.py, news_agent.py, technical_agent.py, risk_agent.py, execution_agent.py, ai_client.py, notifier.py
- config.yaml: paper_trading: true (guard — code refuses live mode), starting_balance 10000.0, magic_number 20261126, scan interval 15 min, risk 1%, RR 2.0 / min 1.5, ATR SL 1.5x, min confidence 50
- Dashboard: http://127.0.0.1:8765, stdlib only, binds 127.0.0.1 only
- Dashboard v2 (2026-11-27): shows live current price (Yahoo chart API, 60s cache, 8s timeout, fallback "—" if Yahoo fails), SL, TP, size, unrealised P&L $ and %, distance to TP/SL, total unrealised P&L, Equity = Balance + unrealised P&L. No trading logic changed, no trailing stop added. File: dashboard.py (5,251 bytes in v2 tarball).

## VPS — Oracle Always Free
- Instance: always-free-vps, Ubuntu 24.04, VM.Standard.E2.1.Micro (1 OCPU / 1 GB RAM)
- Region: India West (Mumbai), ap-mumbai-1
- Public IP: <YOUR_VPS_IP>, SSH user: ubuntu
- SSH key: your Oracle private key file (keep it private, `chmod 600`). Only the correct copy matches the VPS — if SSH rejects the key, you have the wrong copy.
- MT5 cannot run natively on this Ubuntu VPS (needs Windows). Paper/Linux version runs here; a real MT5 demo would need a Windows VPS.
- Hermes Agent v0.23.3 also runs on this VPS via systemd hermes-gateway.service — do NOT stop/restart/break it. It was reported inactive during the bot deploy on 2026-11-26 (deploy script did not touch it).

## VPS deploy (manual — SSH from Muse VM is proxy-blocked on port 22)
- Package: vps-deploy/ai-trading-bot-paper.tar.gz (691 KB, excludes .venv, __pycache__, data/)
- Tarball extracts to ./ (not to an ai-trading-bot/ subfolder) — create the folder and move files, or extract with -C.
- VPS needs python3-venv first: sudo apt update && sudo apt install -y python3-venv python3-pip
- Deploy: cd /home/ubuntu, tar -xzf ai-trading-bot-paper.tar.gz, mkdir -p ai-trading-bot, move bot files in, cd ai-trading-bot, bash deploy.sh
- deploy.sh: checks paper_trading=true, creates .venv, pip install -r requirements.txt, runs one test scan from fresh $10,000, installs + enables systemd timer
- Timer: ai-trading-bot.timer, OnCalendar=*:00,15,30,45, service is oneshot `python main.py --once`
- Dashboard is NOT started by the timer. Start separately: cd /home/ubuntu/ai-trading-bot && nohup .venv/bin/python main.py --dashboard > dashboard.log 2>&1 &
- View dashboard: SSH port-forward from laptop: ssh -i <your-ssh-key> -L 8765:127.0.0.1:8765 ubuntu@<YOUR_VPS_IP>, then open http://127.0.0.1:8765. Do NOT open port 8765 in Oracle firewall / iptables.
- Verify: systemctl status ai-trading-bot.timer --no-pager; cat /home/ubuntu/ai-trading-bot/data/paper_state.json; journalctl -u ai-trading-bot --no-pager -n 50
- Stop any time: sudo systemctl disable --now ai-trading-bot.timer (stops future scans, does not delete paper trades/files)

## Current status (2026-11-27 21:13 IST, dashboard v2 test 15:48 UTC)
- Paper run LIVE on VPS, timer loaded, enabled, active (waiting), 15-min scans
- Last scan at last check: 2026-11-27 15:30 UTC
- Balance: $10,000.00, Total / Daily P&L: $0.00, Open: 2, Closed: 0, Win rate: 0.0%, API cost: $0.00
- Open paper trades:
  1. EURUSD SHORT @ 1.096227, SL 1.107196, TP 1.074289, size 9116.76 — unrealised +$20.56 (+0.21%) at 15:48 UTC test, current 1.093972
  2. GBPUSD SHORT @ 1.311183, SL 1.324326, TP 1.284898, size 7608.87 — unrealised +$8.36 (+0.08%) at 15:48 UTC test, current 1.310084
  - Total unrealised at that test: +$28.92, Equity $10,028.92
- Telegram: bot @Saiba_paper_trading_bot created via BotFather 2026-11-26 22:42 IST. User later said "forget about telegram" (2026-11-27) — Telegram alerts are dropped for now. No token in this summary — token is in the user's BotFather message only. Chat ID not obtained, .env not set.
- No live trading, no MT5, no opening firewall ports, no touching Hermes — these gates remain until a separate explicit review/approval.

## Known issues / lessons
- deploy.sh had a bug: `$10,000` in an echo line expanded as `$1` under `set -u` — fixed to "fresh 10000 USD paper state".
- Tarball extracts to ./, not a subfolder — see deploy notes above.
- python3-venv was missing on a fresh Ubuntu 24.04 VPS — install it first.
- SSH key: only the 1675-byte third download matches the VPS. The 1679-byte first downloads do not.
- Dashboard v1 did not show unrealised P&L or SL/TP for open trades. Dashboard v2 (2026-11-27) fixes that — display only, no trailing stop.
- Dashboard process dies if its SSH session closes — restart with nohup (above).

## Files to share with Kiro
- This summary
- ~/workspace/ai-trading-bot/README.md
- ~/workspace/ai-trading-bot/backtest/BACKTEST_REPORT.md
- ~/workspace/ai-trading-bot/dashboard.py (v2)
- ~/workspace/ai-trading-bot/config.yaml
- Do NOT share: .env, your SSH private key, Telegram bot token
