"""Persistencia de estado por instancia (un par/timeframe)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class BotState:
    last_processed_candle_ms: int | None = None
    position_side: str = "flat"
    entry_price: float = 0.0
    entry_atr: float = 0.0
    active_stop_price: float | None = None
    trail_stop_price: float | None = None
    trail_activated: bool = False
    # Trade abierto para journal (persiste entre reinicios)
    open_trade_side: str | None = None
    open_trade_qty: float = 0.0
    open_trade_entry: float = 0.0
    open_trade_notional: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BotState:
        return cls(
            last_processed_candle_ms=data.get("last_processed_candle_ms"),
            position_side=data.get("position_side", "flat"),
            entry_price=float(data.get("entry_price", 0)),
            entry_atr=float(data.get("entry_atr", 0)),
            active_stop_price=data.get("active_stop_price"),
            trail_stop_price=data.get("trail_stop_price"),
            trail_activated=bool(data.get("trail_activated", False)),
            open_trade_side=data.get("open_trade_side"),
            open_trade_qty=float(data.get("open_trade_qty", 0)),
            open_trade_entry=float(data.get("open_trade_entry", 0)),
            open_trade_notional=float(data.get("open_trade_notional", 0)),
        )


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> BotState:
        if not self.path.exists():
            return BotState()
        with self.path.open(encoding="utf-8") as f:
            return BotState.from_dict(json.load(f))

    def save(self, state: BotState) -> None:
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(state.to_dict(), f, indent=2)
