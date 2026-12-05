"""
Technical Analyst Agent — video blueprint indicators.

M15 (up to 300 closed candles) + Daily (up to 100 closed candles),
excluding the forming candle. Indicators: EMA 20/50/200, SMA 20/50/200,
RSI 14, ATR 14, ADX 14, Bollinger 20, MACD 12/26/9, Stochastic 14/3/3,
VWAP on M15; plus swing highs/lows, support/resistance, supply/demand,
liquidity sweeps / FVG / order blocks (simplified, rule-based).

Output: LONG / SHORT / WAIT + entry, SL, TP, reasoning, confidence 0-100.
Same logic is used by main.py and backtest.py, so the backtest
genuinely tests the live logic. No look-ahead.
"""
import numpy as np
import pandas as pd

from agents.data_feed import closed_candles, fetch_bars, fetch_daily, fetch_m15


def compute_indicators(df, cfg):
    df = df.copy()
    t = cfg["technical"]
    close, high, low = df["Close"], df["High"], df["Low"]
    # EMA / SMA 20/50/200
    for p in t["ema_periods"]:
        df[f"EMA{p}"] = close.ewm(span=p, adjust=False).mean()
    for p in t["sma_periods"]:
        df[f"SMA{p}"] = close.rolling(p).mean()
    # RSI 14 (Wilder)
    delta = close.diff()
    gain, loss = delta.clip(lower=0), -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / t["rsi_period"], adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / t["rsi_period"], adjust=False).mean()
    df["RSI"] = 100 - (100 / (1 + avg_gain / avg_loss.replace(0, np.nan)))
    # ATR 14
    tr = pd.concat([high - low, (high - close.shift()).abs(),
                    (low - close.shift()).abs()], axis=1).max(axis=1)
    df["ATR"] = tr.ewm(alpha=1 / t["atr_period"], adjust=False).mean()
    # ADX 14 (simplified Wilder)
    up, down = high.diff(), -low.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / t["adx_period"], adjust=False).mean() / df["ATR"].replace(0, np.nan)
    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / t["adx_period"], adjust=False).mean() / df["ATR"].replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["ADX"] = dx.ewm(alpha=1 / t["adx_period"], adjust=False).mean()
    df["PLUS_DI"], df["MINUS_DI"] = plus_di, minus_di
    # Bollinger 20 (2 std)
    mid = close.rolling(t["bollinger_period"]).mean()
    std = close.rolling(t["bollinger_period"]).std()
    df["BB_MID"], df["BB_UP"], df["BB_LO"] = mid, mid + 2 * std, mid - 2 * std
    # MACD 12/26/9
    ema_f = close.ewm(span=t["macd_fast"], adjust=False).mean()
    ema_s = close.ewm(span=t["macd_slow"], adjust=False).mean()
    df["MACD"] = ema_f - ema_s
    df["MACD_SIG"] = df["MACD"].ewm(span=t["macd_signal"], adjust=False).mean()
    df["MACD_HIST"] = df["MACD"] - df["MACD_SIG"]
    # Stochastic 14/3/3
    lowest = low.rolling(t["stoch_period"]).min()
    highest = high.rolling(t["stoch_period"]).max()
    df["STOCH_K"] = 100 * (close - lowest) / (highest - lowest).replace(0, np.nan)
    df["STOCH_D"] = df["STOCH_K"].rolling(t["stoch_smooth"]).mean()
    # VWAP (M15: typical price x volume; FX volume is 0 on Yahoo, so fall back to close)
    typical = (high + low + close) / 3
    vol = df["Volume"].fillna(0)
    if vol.sum() > 0:
        df["VWAP"] = (typical * vol).cumsum() / vol.cumsum().replace(0, np.nan)
    else:
        df["VWAP"] = close
    # Swing highs/lows, support / resistance
    w = t["swing_window"]
    df["Support"] = low.rolling(w).min()
    df["Resistance"] = high.rolling(w).max()
    df["SwingHigh"] = high.rolling(w).max()
    df["SwingLow"] = low.rolling(w).min()
    # Fair Value Gap (simplified): gap between high[i-2] and low[i] (bullish) or vice versa
    df["FVG_BULL"] = (low > high.shift(2))
    df["FVG_BEAR"] = (high < low.shift(2))
    # Liquidity sweep (simplified): low breaks prior swing low then closes back above it
    df["LIQ_SWEEP_BULL"] = (low < low.shift(1).rolling(w).min()) & (close > low.shift(1).rolling(w).min())
    df["LIQ_SWEEP_BEAR"] = (high > high.shift(1).rolling(w).max()) & (close < high.shift(1).rolling(w).max())
    return df


def _score_row(row, cfg):
    """Confluence score: +points for bullish, -points for bearish. Returns (score, factors)."""
    t = cfg["technical"]
    score, factors = 0, []
    close = float(row["Close"])
    def _f(col, default=np.nan):
        v = row.get(col, default)
        return float(v) if pd.notna(v) else None
    ema20, ema50, ema200 = _f("EMA20"), _f("EMA50"), _f("EMA200")
    if ema20 and ema50 and ema200:
        if close > ema20 > ema50 > ema200:
            score += 2; factors.append("EMA 20>50>200 uptrend")
        elif close < ema20 < ema50 < ema200:
            score -= 2; factors.append("EMA 20<50<200 downtrend")
    sma50, sma200 = _f("SMA50"), _f("SMA200")
    if sma50 and sma200:
        if close > sma50 > sma200:
            score += 1; factors.append("SMA 50>200")
        elif close < sma50 < sma200:
            score -= 1; factors.append("SMA 50<200")
    rsi = _f("RSI")
    if rsi is not None:
        # Directional, non-overlapping: above 50 is bullish momentum, below 50 bearish.
        if rsi > 50:
            score += 1; factors.append(f"RSI {rsi:.0f} above 50")
        elif rsi < 50:
            score -= 1; factors.append(f"RSI {rsi:.0f} below 50")
        if rsi >= 70:
            score -= 1; factors.append("RSI overbought")
        if rsi <= 30:
            score += 1; factors.append("RSI oversold bounce")
    macd, sig = _f("MACD"), _f("MACD_SIG")
    if macd is not None and sig is not None:
        if macd > sig:
            score += 1; factors.append("MACD above signal")
        else:
            score -= 1; factors.append("MACD below signal")
    adx = _f("ADX")
    if adx is not None and adx > 20:
        score += 1 if score >= 0 else -1
        factors.append(f"ADX {adx:.0f} trending")
    stoch_k = _f("STOCH_K")
    if stoch_k is not None:
        if stoch_k < 20:
            score += 1; factors.append("Stochastic oversold")
        elif stoch_k > 80:
            score -= 1; factors.append("Stochastic overbought")
    bb_up, bb_lo = _f("BB_UP"), _f("BB_LO")
    if bb_up and bb_lo:
        if close <= bb_lo:
            score += 1; factors.append("Price at lower Bollinger")
        elif close >= bb_up:
            score -= 1; factors.append("Price at upper Bollinger")
    vwap = _f("VWAP")
    if vwap:
        if close > vwap:
            score += 1; factors.append("Price above VWAP")
        else:
            score -= 1; factors.append("Price below VWAP")
    if bool(row.get("LIQ_SWEEP_BULL")):
        score += 1; factors.append("Bullish liquidity sweep")
    if bool(row.get("LIQ_SWEEP_BEAR")):
        score -= 1; factors.append("Bearish liquidity sweep")
    if bool(row.get("FVG_BULL")):
        score += 1; factors.append("Bullish FVG")
    if bool(row.get("FVG_BEAR")):
        score -= 1; factors.append("Bearish FVG")
    return score, factors


def generate_signal(row, cfg):
    """Daily/backtest entry point. Returns (signal, reasoning, confidence, details)."""
    score, factors = _score_row(row, cfg)
    # confidence: |score| mapped 0..~12 -> 0..100, floored by trend strength
    confidence = int(min(100, max(0, abs(score) * 8 + 20)))
    close = float(row["Close"])
    base = (
        f"Close {close:.4f}, RSI {float(row['RSI']):.1f}, "
        f"EMA20 {float(row['EMA20']):.4f}, EMA50 {float(row['EMA50']):.4f}, "
        f"EMA200 {float(row['EMA200']):.4f}, ATR {float(row['ATR']):.4f}, "
        f"ADX {float(row['ADX']):.1f}, MACD {float(row['MACD']):.4f}, "
        f"Support {float(row['Support']):.4f}, Resistance {float(row['Resistance']):.4f}. "
        f"Confluence: {'; '.join(factors) if factors else 'none'}. "
    )
    min_conf = cfg["technical"].get("min_confidence", 50)
    # Regime filter (2026-12-04): no trend trade in a ranging market.
    # Daily ADX(14) below the threshold means chop — the confluence
    # system gets whipsawed there, so sit out. Applies to the daily row
    # in the backtest and to both timeframes live (a WAIT on M15 just
    # lets the daily signal win at reduced confidence, as before).
    adx_min = cfg.get("regime", {}).get("adx_min", 25)
    adx = row.get("ADX", float("nan"))
    adx = float(adx) if pd.notna(adx) else None
    if adx is not None and adx < adx_min:
        return "WAIT", base + f"Ranging market (ADX {adx:.1f} < {adx_min}) — regime filter, no trade.", confidence, {"score": score}
    if score >= 3 and confidence >= min_conf:
        return "LONG", base + f"Bullish confluence (score +{score}).", confidence, {"score": score}
    if score <= -3 and confidence >= min_conf:
        return "SHORT", base + f"Bearish confluence (score {score}).", confidence, {"score": score}
    return "WAIT", base + f"No edge (score {score}, confidence {confidence} < {min_conf} or weak).", confidence, {"score": score}


# Backwards-compatible wrappers used by older code / backtest
def generate_signal_legacy(row, cfg):
    sig, reasoning, conf, _ = generate_signal(row, cfg)
    mapping = {"LONG": "BUY", "SHORT": "SELL", "WAIT": "HOLD"}
    return mapping[sig], reasoning


def fetch_history(ticker, period="1y", interval="1d", start=None, end=None):
    """Daily history via data_feed (chart API first). start/end are accepted
    for compatibility but period is used — the chart API handles ranges."""
    if interval == "15m":
        return closed_candles(fetch_m15(ticker))
    return fetch_daily(ticker, range_=period)


def fetch_m15_and_daily(ticker, cfg):
    """Video blueprint: M15 up to 300 closed candles + Daily up to 100."""
    m15 = closed_candles(fetch_m15(ticker)).tail(300)
    daily = closed_candles(fetch_daily(ticker, range_="1y")).tail(100)
    return compute_indicators(m15, cfg), compute_indicators(daily, cfg)


def analyse_instrument(ticker, cfg):
    """Full M15+Daily analysis. Returns dict with signal/confidence/SL/TP inputs."""
    try:
        m15, daily = fetch_m15_and_daily(ticker, cfg)
    except Exception as exc:  # noqa: BLE001
        return {"signal": "WAIT", "confidence": 0, "reasoning": f"Data fetch failed: {exc}", "error": str(exc)}
    m15_row, daily_row = m15.iloc[-1], daily.iloc[-1]
    # Daily trend gates the M15 signal; M15 gives timing
    d_sig, d_reason, d_conf, _ = generate_signal(daily_row, cfg)
    m_sig, m_reason, m_conf, _ = generate_signal(m15_row, cfg)
    if d_sig == m_sig and d_sig != "WAIT":
        signal, conf = d_sig, int((d_conf + m_conf) / 2)
        reasoning = f"Daily + M15 agree {signal}. Daily: {d_reason} M15: {m_reason}"
    elif d_sig != "WAIT":
        signal, conf = d_sig, int(d_conf * 0.8)
        reasoning = f"Daily {d_sig}, M15 {m_sig} (disagree) — daily trend wins, confidence reduced. {d_reason}"
    else:
        signal, conf = "WAIT", m_conf
        reasoning = f"Daily WAIT, M15 {m_sig}. {d_reason}"
    return {"signal": signal, "confidence": conf, "reasoning": reasoning,
            "m15_close": float(m15_row["Close"]), "daily_close": float(daily_row["Close"]),
            "atr_daily": float(daily_row["ATR"]), "atr_m15": float(m15_row["ATR"])}
