"""Cálculo de cantidad y redondeo según filtros del mercado."""

from __future__ import annotations

from decimal import Decimal, ROUND_DOWN


def round_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    d_value = Decimal(str(value))
    d_step = Decimal(str(step))
    rounded = (d_value / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step
    return float(rounded)


def quantity_from_notional(
    notional_usdt: float,
    price: float,
    amount_min: float,
    amount_step: float,
    min_notional: float | None,
) -> float | None:
    if price <= 0 or notional_usdt <= 0:
        return None
    raw_qty = notional_usdt / price
    qty = round_step(raw_qty, amount_step)
    if qty < amount_min:
        return None
    if min_notional is not None and qty * price < min_notional:
        return None
    return qty


def round_price(price: float, tick_size: float) -> float:
    return round_step(price, tick_size)


def notional_for_trade(
    equity_base_usdt: float,
    capital_pct: float,
    wallet_balance_usdt: float | None = None,
) -> float:
    """Notional por operación; opcionalmente limitado al saldo disponible."""
    notional = equity_base_usdt * (capital_pct / 100.0)
    if wallet_balance_usdt is not None and wallet_balance_usdt > 0:
        notional = min(notional, wallet_balance_usdt)
    return notional


def notional_for_bot(
    wallet_balance_usdt: float,
    bot_wallet_share_pct: float,
    capital_pct: float,
) -> float:
    """Compatibilidad: sizing solo desde saldo de cuenta (sin capital asignado)."""
    equity_base = wallet_balance_usdt * (bot_wallet_share_pct / 100.0)
    return notional_for_trade(equity_base, capital_pct, wallet_balance_usdt)
