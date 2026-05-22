"""Señales de estrategia (paridad Pine) sobre la última vela cerrada."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from config.settings import Settings
from strategy.indicators import add_indicators


@dataclass
class BarSignals:
    timestamp: pd.Timestamp
    close: float
    rsi: float
    ema: float
    atr: float
    cross_up: bool
    cross_down: bool
    trend_long_ok: bool
    trend_short_ok: bool
    long_entry: bool
    short_entry: bool
    exit_long_cross: bool
    exit_short_cross: bool


def _crossover(prev: float, curr: float, level: float) -> bool:
    return prev <= level and curr > level


def _crossunder(prev: float, curr: float, level: float) -> bool:
    return prev >= level and curr < level


def compute_signals(
    df: pd.DataFrame,
    settings: Settings,
    position_side: str,
) -> BarSignals | None:
    """
    Evalúa la penúltima fila como vela cerrada (última fila = vela en curso).
    """
    min_len = settings.min_bars_required()
    if len(df) < min_len + 1:
        return None

    enriched = add_indicators(
        df, settings.rsi_length, settings.ema_length, settings.atr_length
    )
    # Índice -2 = última vela cerrada; -3 = anterior para cruce
    closed = enriched.iloc[-2]
    prev = enriched.iloc[-3]

    if pd.isna(closed["rsi"]) or pd.isna(prev["rsi"]):
        return None

    rsi = float(closed["rsi"])
    rsi_prev = float(prev["rsi"])
    level = settings.rsi_level
    cross_up = _crossover(rsi_prev, rsi, level)
    cross_down = _crossunder(rsi_prev, rsi, level)

    close = float(closed["close"])
    ema = float(closed["ema"]) if not pd.isna(closed["ema"]) else close
    atr = float(closed["atr"]) if not pd.isna(closed["atr"]) else 0.0

    trend_long_ok = not settings.use_ema_filter or close > ema
    trend_short_ok = not settings.use_ema_filter or close < ema

    flat_or_short = position_side in ("flat", "short")
    flat_or_long = position_side in ("flat", "long")

    long_entry = (
        settings.allow_long
        and cross_up
        and trend_long_ok
        and flat_or_short
    )
    short_entry = (
        settings.allow_short
        and cross_down
        and trend_short_ok
        and flat_or_long
    )

    exit_long_cross = position_side == "long" and cross_down
    exit_short_cross = position_side == "short" and cross_up

    return BarSignals(
        timestamp=closed["timestamp"],
        close=close,
        rsi=rsi,
        ema=ema,
        atr=atr,
        cross_up=cross_up,
        cross_down=cross_down,
        trend_long_ok=trend_long_ok,
        trend_short_ok=trend_short_ok,
        long_entry=long_entry,
        short_entry=short_entry,
        exit_long_cross=exit_long_cross,
        exit_short_cross=exit_short_cross,
    )


def initial_sl_price(
    entry: float,
    atr: float,
    position_side: str,
    sl_mult: float,
) -> float | None:
    if atr <= 0:
        return None
    if position_side == "long":
        return entry - sl_mult * atr
    if position_side == "short":
        return entry + sl_mult * atr
    return None


def trail_activation_price(
    entry: float,
    atr: float,
    position_side: str,
    trail_offset: float,
) -> float:
    if position_side == "long":
        return entry + trail_offset * atr
    return entry - trail_offset * atr


def compute_trailing_stop(
    position_side: str,
    entry: float,
    atr: float,
    trail_mult: float,
    trail_offset: float,
    mark_price: float,
    current_stop: float | None,
) -> float | None:
    """
    Replica trail de Pine: activa cuando precio supera entry +/- offset*atr,
    luego stop sigue a precio -/+ trail_mult*atr (solo mejora el stop).
    """
    if atr <= 0:
        return current_stop

    activation = trail_activation_price(entry, atr, position_side, trail_offset)
    offset = trail_mult * atr

    if position_side == "long":
        if mark_price < activation:
            return current_stop
        candidate = mark_price - offset
        if current_stop is None:
            return candidate
        return max(current_stop, candidate)

    if mark_price > activation:
        return current_stop
    candidate = mark_price + offset
    if current_stop is None:
        return candidate
    return min(current_stop, candidate)
