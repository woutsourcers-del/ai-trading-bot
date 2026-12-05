"""
Market data feed — free, no key.

Primary: Yahoo Finance chart API (query1/query2) via plain requests.
yfinance's own cookie/crumb fetch fails behind this VM's proxy
("possibly delisted; no price data found" for every ticker), while
the chart API itself returns data fine — so we call it directly.
Fallback: yfinance, if installed.

Ranges: 1d candles use range=1y; M15 candles use range=5d/interval=15m
(yfinance/Yahoo limit intraday history). Always excludes the forming
candle: callers drop the last row when it is still forming.
"""
import logging
import time

import pandas as pd
import requests

log = logging.getLogger(__name__)
_HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"]
_HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ai-trading-bot-demo/1.0"}


def _chart_api(ticker, range_, interval):
    last_exc = None
    for attempt in range(3):
        for host in _HOSTS:
            try:
                r = requests.get(
                    f"{host}/v8/finance/chart/{ticker}",
                    params={"range": range_, "interval": interval},
                    headers=_HEADERS, timeout=20,
                )
                r.raise_for_status()
                j = r.json()
                res = j["chart"]["result"][0]
                ts = res["timestamp"]
                q = res["indicators"]["quote"][0]
                df = pd.DataFrame({
                    "Open": q.get("open"), "High": q.get("high"),
                    "Low": q.get("low"), "Close": q.get("close"),
                    "Volume": q.get("volume"),
                }, index=pd.to_datetime(ts, unit="s", utc=True))
                df = df.dropna(subset=["Close"])
                if len(df) < 10:
                    raise ValueError(f"too few bars for {ticker}: {len(df)}")
                df.index.name = "Date"
                return df
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                continue
        time.sleep(2 * (attempt + 1))
    raise ValueError(f"Yahoo chart API failed for {ticker} ({range_}/{interval}): {last_exc}")


def fetch_bars(ticker, range_="1y", interval="1d", retries_sleep=1.0):
    """Return flat OHLCV DataFrame, oldest first. Raises on failure."""
    try:
        return _chart_api(ticker, range_, interval)
    except Exception as exc:  # noqa: BLE001
        log.warning("Chart API failed for %s (%s), trying yfinance fallback", ticker, exc)
    try:
        import yfinance as yf
        kw = dict(progress=False, auto_adjust=False)
        df = yf.download(ticker, period=range_, interval=interval, **kw)
        if df is None or df.empty:
            raise ValueError("yfinance returned no data")
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        df.index = pd.to_datetime(df.index, utc=True)
        return df
    except Exception as exc2:  # noqa: BLE001
        raise ValueError(f"No data for {ticker}: chart API + yfinance both failed ({exc2})") from exc2


def fetch_daily(ticker, range_="1y"):
    return fetch_bars(ticker, range_=range_, interval="1d")


def fetch_m15(ticker):
    """M15 closed candles, up to ~300 (range 5d). Caller drops forming candle."""
    return fetch_bars(ticker, range_="5d", interval="15m")


def closed_candles(df):
    """Drop the last (forming) candle — video blueprint: closed candles only."""
    return df.iloc[:-1] if len(df) > 1 else df
