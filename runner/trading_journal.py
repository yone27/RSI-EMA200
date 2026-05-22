"""Helpers para registrar opens/closes en el journal desde el runner."""

from __future__ import annotations

from config.settings import Settings
from state.journal import TradeJournal
from state.store import BotState


def clear_open_trade(state: BotState) -> None:
    state.open_trade_side = None
    state.open_trade_qty = 0.0
    state.open_trade_entry = 0.0
    state.open_trade_notional = 0.0


def record_open(
    journal: TradeJournal,
    state: BotState,
    side: str,
    quantity: float,
    entry_price: float,
    atr: float,
    dry_run: bool,
    candle_ts: str | None,
) -> None:
    notional = entry_price * quantity if entry_price > 0 else 0.0
    state.open_trade_side = side
    state.open_trade_qty = quantity
    state.open_trade_entry = entry_price
    state.open_trade_notional = notional
    journal.log_open(
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        notional_usdt=notional,
        atr=atr,
        dry_run=dry_run,
        candle_ts=candle_ts,
    )


def record_close(
    journal: TradeJournal,
    state: BotState,
    exit_price: float,
    reason: str,
    dry_run: bool,
    candle_ts: str | None,
) -> None:
    if not state.open_trade_side or state.open_trade_qty <= 0:
        clear_open_trade(state)
        return
    journal.log_close(
        side=state.open_trade_side,
        quantity=state.open_trade_qty,
        entry_price=state.open_trade_entry,
        exit_price=exit_price,
        reason=reason,
        dry_run=dry_run,
        candle_ts=candle_ts,
    )
    clear_open_trade(state)
