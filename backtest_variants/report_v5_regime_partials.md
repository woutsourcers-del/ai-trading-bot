# Backtest Report — 4-Agent AI Trading Bot (DEMO / PAPER ONLY)

**Period:** 2025-11-26 to 2026-11-26 (daily candles, `1d`) · **Starting balance:** $10,000.00 (paper money)
**Instruments:** 12 (EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, XAUUSD, BTCUSD, ETHUSD, USOIL, USTEC)
**Strategy:** EMA 20/50/200 + SMA, RSI(14), ATR(14), ADX(14), Bollinger(20), MACD, Stochastic, VWAP, swing/FVG/liquidity; regime filter daily ADX >= 25; SL = 1.5×ATR, TP = 2× SL (RR 2:1, gate ≥1.5:1), confidence ≥50, 1% risk/trade, max 2 open, max 20-day hold; trailing stop (breakeven at +1R, 1× ATR) + bank half at +1R.
**Generated:** 2026-11-26 · **Files:** `trades.csv`, `equity_curve.csv`, `prices_<TICKER>.csv` in this folder.
**Data source:** Yahoo Finance chart API (direct, no key). yfinance's cookie/crumb fetch fails behind this VM's proxy, so the chart API is used first.

> ⚠️ Read this before any VPS run: this bot must NOT auto-run on the VPS until you have
> reviewed this report and explicitly approved it. See README.md — "VPS gate".

## Headline results

| Metric | Value |
|---|---|
| Total trades | 22 |
| Wins / losses | 15 / 7 |
| Win rate | 68.2% |
| Total P&L | $309.26 |
| Total return | 3.09% on $10,000.00 |
| Profit factor (gross profit / gross loss) | 1.44 |
| Average win | $67.84 |
| Average loss | $101.20 |
| Best trade | $151.43 — AUDUSD SHORT 2026-11-11 → 2026-11-19 (TAKE_PROFIT) |
| Worst trade | $-101.98 — BTCUSD LONG 2026-10-08 → 2026-10-15 (STOP_LOSS) |
| Max drawdown (daily equity curve) | 2.66% |
| Final equity | $10,309.26 |

## Verdict (honest, no cherry-picking)

The strategy was profitable on this 12-month window ($309.26, 3.09%), but with a small sample this is NOT proof it will work live. Do not deploy real money on one backtest.

## Per-instrument breakdown

| Instrument | Trades | Wins | P&L |
|---|---:|---:|---:|
| EURUSD | 7 | 6 | $251.68 |
| GBPUSD | 1 | 0 | $-101.47 |
| USDJPY | 1 | 0 | $-99.99 |
| USDCHF | 0 | 0 | $0.00 |
| USDCAD | 1 | 1 | $62.89 |
| AUDUSD | 1 | 1 | $151.43 |
| NZDUSD | 1 | 1 | $49.97 |
| XAUUSD | 0 | 0 | $0.00 |
| BTCUSD | 7 | 3 | $-255.22 |
| ETHUSD | 3 | 3 | $249.97 |
| USOIL | 0 | 0 | $0.00 |
| USTEC | 0 | 0 | $0.00 |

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
