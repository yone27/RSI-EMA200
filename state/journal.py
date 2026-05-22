"""Journal de trades (JSONL) y métricas estilo Strategy Tester."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

EventType = Literal["open", "close"]


@dataclass
class PerformanceMetrics:
    initial_equity: float
    total_pnl_usdt: float
    total_pnl_pct: float
    max_drawdown_usdt: float
    max_drawdown_pct: float
    total_trades: int
    profitable_trades: int
    win_rate_pct: float
    profit_factor: float | None
    gross_profit: float
    gross_loss: float


def journal_path_from_state(state_path: Path) -> Path:
    """state/bnbusdt_4h.json -> state/journal_bnbusdt_4h.jsonl"""
    stem = state_path.stem
    return state_path.parent / f"journal_{stem}.jsonl"


def pnl_usdt(side: str, entry: float, exit_price: float, quantity: float) -> float:
    if quantity <= 0 or entry <= 0:
        return 0.0
    if side == "long":
        return (exit_price - entry) * quantity
    return (entry - exit_price) * quantity


class TradeJournal:
    def __init__(self, path: Path, bot_id: str, symbol: str, interval: str) -> None:
        self.path = path
        self.bot_id = bot_id
        self.symbol = symbol
        self.interval = interval
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _append(self, record: dict[str, Any]) -> None:
        record.setdefault("ts", datetime.now(timezone.utc).isoformat())
        record["bot_id"] = self.bot_id
        record["symbol"] = self.symbol
        record["interval"] = self.interval
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def log_open(
        self,
        side: str,
        quantity: float,
        entry_price: float,
        notional_usdt: float,
        atr: float,
        dry_run: bool,
        candle_ts: str | None = None,
    ) -> None:
        self._append(
            {
                "event": "open",
                "side": side,
                "quantity": quantity,
                "entry_price": entry_price,
                "notional_usdt": notional_usdt,
                "atr": atr,
                "dry_run": dry_run,
                "candle_ts": candle_ts,
            }
        )

    def log_close(
        self,
        side: str,
        quantity: float,
        entry_price: float,
        exit_price: float,
        reason: str,
        dry_run: bool,
        candle_ts: str | None = None,
    ) -> None:
        pnl = pnl_usdt(side, entry_price, exit_price, quantity)
        notional = entry_price * quantity if entry_price > 0 else 0
        pnl_pct = (pnl / notional * 100.0) if notional > 0 else 0.0
        self._append(
            {
                "event": "close",
                "side": side,
                "quantity": quantity,
                "entry_price": entry_price,
                "exit_price": exit_price,
                "reason": reason,
                "pnl_usdt": round(pnl, 4),
                "pnl_pct": round(pnl_pct, 4),
                "dry_run": dry_run,
                "candle_ts": candle_ts,
            }
        )

    @staticmethod
    def load_events(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        events: list[dict[str, Any]] = []
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return events

    @staticmethod
    def compute_metrics(
        events: list[dict[str, Any]],
        initial_equity: float,
        include_dry_run: bool = True,
    ) -> PerformanceMetrics:
        closes = [
            e
            for e in events
            if e.get("event") == "close"
            and (include_dry_run or not e.get("dry_run"))
        ]
        if initial_equity <= 0:
            initial_equity = 1000.0

        total_pnl = sum(float(c.get("pnl_usdt", 0)) for c in closes)
        gross_profit = sum(
            float(c["pnl_usdt"]) for c in closes if float(c.get("pnl_usdt", 0)) > 0
        )
        gross_loss = abs(
            sum(
                float(c["pnl_usdt"])
                for c in closes
                if float(c.get("pnl_usdt", 0)) < 0
            )
        )
        wins = sum(1 for c in closes if float(c.get("pnl_usdt", 0)) > 0)
        n = len(closes)
        win_rate = (wins / n * 100.0) if n else 0.0
        pf = (gross_profit / gross_loss) if gross_loss > 0 else None

        # Curva de equity y max drawdown
        equity = initial_equity
        peak = equity
        max_dd_usdt = 0.0
        max_dd_pct = 0.0
        for c in closes:
            equity += float(c.get("pnl_usdt", 0))
            if equity > peak:
                peak = equity
            dd = peak - equity
            if dd > max_dd_usdt:
                max_dd_usdt = dd
                max_dd_pct = (dd / peak * 100.0) if peak > 0 else 0.0

        total_pnl_pct = (total_pnl / initial_equity * 100.0) if initial_equity > 0 else 0.0

        return PerformanceMetrics(
            initial_equity=initial_equity,
            total_pnl_usdt=round(total_pnl, 2),
            total_pnl_pct=round(total_pnl_pct, 2),
            max_drawdown_usdt=round(max_dd_usdt, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            total_trades=n,
            profitable_trades=wins,
            win_rate_pct=round(win_rate, 2),
            profit_factor=round(pf, 3) if pf is not None else None,
            gross_profit=round(gross_profit, 2),
            gross_loss=round(gross_loss, 2),
        )
