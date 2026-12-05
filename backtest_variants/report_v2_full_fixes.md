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
| Total trades | 27 |
| Wins / losses | 15 / 12 |
| Win rate | 55.6% |
| Total P&L | $122.53 |
| Total return | 1.23% on $10,000.00 |
| Profit factor (gross profit / gross loss) | 1.11 |
| Average win | $85.62 |
| Average loss | $96.81 |
| Best trade | $121.37 — EURUSD SHORT 2026-09-23 → 2026-09-30 (STOP_LOSS) |
| Worst trade | $-101.89 — ETHUSD SHORT 2026-06-25 → 2026-07-03 (STOP_LOSS) |
| Max drawdown (daily equity curve) | 3.83% |
| Final equity | $10,122.53 |

## Verdict (honest, no cherry-picking)

The strategy was profitable on this 12-month window ($122.53, 1.23%), but with a small sample this is NOT proof it will work live. Do not deploy real money on one backtest.

## Per-instrument breakdown

| Instrument | Trades | Wins | P&L |
|---|---:|---:|---:|
| EURUSD | 6 | 5 | $387.58 |
| GBPUSD | 3 | 1 | $-199.20 |
| USDJPY | 1 | 0 | $-98.73 |
| USDCHF | 0 | 0 | $0.00 |
| USDCAD | 1 | 1 | $97.47 |
| AUDUSD | 0 | 0 | $0.00 |
| NZDUSD | 2 | 1 | $-12.97 |
| XAUUSD | 0 | 0 | $0.00 |
| BTCUSD | 9 | 4 | $-141.86 |
| ETHUSD | 5 | 3 | $90.24 |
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
