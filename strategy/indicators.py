"""Indicadores Wilder (RSI, ATR) y EMA — alineados con TradingView."""

from __future__ import annotations

import pandas as pd


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def rsi_wilder(close: pd.Series, length: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.ewm(alpha=1 / length, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / length, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    return 100 - (100 / (1 + rs))


def atr_wilder(
    high: pd.Series, low: pd.Series, close: pd.Series, length: int
) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / length, adjust=False).mean()


def add_indicators(
    df: pd.DataFrame,
    rsi_length: int,
    ema_length: int,
    atr_length: int,
) -> pd.DataFrame:
    out = df.copy()
    out["rsi"] = rsi_wilder(out["close"], rsi_length)
    out["ema"] = ema(out["close"], ema_length)
    out["atr"] = atr_wilder(out["high"], out["low"], out["close"], atr_length)
    return out
