"""Utilidades de tiempo para velas cerradas."""

from __future__ import annotations

import time
from datetime import datetime, timezone

INTERVAL_MS = {
    "1m": 60_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "8h": 28_800_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
    "3d": 259_200_000,
    "1w": 604_800_000,
}


def interval_to_ms(interval: str) -> int:
    if interval not in INTERVAL_MS:
        raise ValueError(f"Intervalo no soportado: {interval}")
    return INTERVAL_MS[interval]


def closed_candle_open_ms(now_ms: int | None, interval: str) -> int:
    """Timestamp (ms) de apertura de la última vela ya cerrada."""
    now_ms = now_ms or int(time.time() * 1000)
    step = interval_to_ms(interval)
    current_open = (now_ms // step) * step
    return current_open - step


def ts_to_ms(ts) -> int:
    if hasattr(ts, "timestamp"):
        return int(ts.timestamp() * 1000)
    return int(ts)
