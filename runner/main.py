"""Bucle principal: vela cerrada → señales → órdenes."""

from __future__ import annotations

import argparse
import sys
import time

import structlog

from config.settings import Settings, load_settings
from exchange.client import BinanceFuturesClient
from runner.candle_scheduler import closed_candle_open_ms, ts_to_ms
from runner.trading_journal import record_close, record_open
from state.journal import TradeJournal
from state.store import BotState, StateStore
from strategy.signals import (
    BarSignals,
    compute_signals,
    compute_trailing_stop,
    initial_sl_price,
)

structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ],
)
log = structlog.get_logger(__name__)


def setup_logging(level: str) -> None:
    import logging

    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO))


def reconcile_state(client: BinanceFuturesClient, state: BotState) -> BotState:
    pos = client.fetch_position()
    side = pos["side"]
    if side == "flat":
        state.position_side = "flat"
        state.entry_price = 0.0
        state.entry_atr = 0.0
        state.active_stop_price = None
        state.trail_stop_price = None
        state.trail_activated = False
        return state
    state.position_side = side
    if pos["entry_price"] > 0:
        state.entry_price = pos["entry_price"]
    return state


def effective_stop(
    settings: Settings,
    state: BotState,
    mark_price: float,
) -> float | None:
    if state.position_side == "flat" or state.entry_atr <= 0:
        return None

    stop = None
    if settings.use_hard_sl:
        stop = initial_sl_price(
            state.entry_price,
            state.entry_atr,
            state.position_side,
            settings.sl_mult,
        )

    if settings.use_trail_atr:
        trail = compute_trailing_stop(
            state.position_side,
            state.entry_price,
            state.entry_atr,
            settings.trail_mult,
            settings.trail_offset,
            mark_price,
            state.trail_stop_price,
        )
        if trail is not None:
            state.trail_stop_price = trail
            activation = (
                state.entry_price + settings.trail_offset * state.entry_atr
                if state.position_side == "long"
                else state.entry_price - settings.trail_offset * state.entry_atr
            )
            if state.position_side == "long" and mark_price >= activation:
                state.trail_activated = True
            elif state.position_side == "short" and mark_price <= activation:
                state.trail_activated = True
            if stop is None:
                stop = trail
            elif state.position_side == "long":
                stop = max(stop, trail)
            else:
                stop = min(stop, trail)

    state.active_stop_price = stop
    return stop


def update_stops(
    client: BinanceFuturesClient,
    settings: Settings,
    state: BotState,
    dry_run: bool,
) -> None:
    if state.position_side == "flat":
        if not dry_run:
            client.cancel_bot_stop_orders(dry_run=False)
        return

    mark = client.fetch_mark_price()
    stop = effective_stop(settings, state, mark)
    if stop is None:
        return

    qty = client.fetch_position()["contracts"]
    if qty <= 0:
        return

    prev = state.active_stop_price
    if prev is not None and abs(prev - stop) < (client.market_filters()["price_tick"] or 0.01):
        return

    client.replace_stop(state.position_side, stop, qty, dry_run)


def _close_position(
    client: BinanceFuturesClient,
    journal: TradeJournal,
    state: BotState,
    position_side: str,
    qty: float,
    exit_price: float,
    reason: str,
    dry: bool,
    candle_ts: str,
    store: StateStore,
) -> None:
    client.close_market(position_side, qty, dry)
    record_close(journal, state, exit_price, reason, dry, candle_ts)
    state.position_side = "flat"
    state.entry_price = 0.0
    state.active_stop_price = None
    state.trail_stop_price = None
    if not dry:
        client.cancel_bot_stop_orders(dry_run=False)
    store.save(state)


def process_bar(
    client: BinanceFuturesClient,
    settings: Settings,
    state: BotState,
    signals: BarSignals,
    store: StateStore,
    journal: TradeJournal,
) -> None:
    dry = settings.dry_run
    candle_ts = str(signals.timestamp)
    exit_price = signals.close
    pos = client.fetch_position()
    position_side = pos["side"]
    state.position_side = position_side

    # 1) Salidas por cruce contrario
    if settings.exit_on_cross:
        if signals.exit_long_cross and position_side == "long":
            _close_position(
                client,
                journal,
                state,
                "long",
                pos["contracts"],
                exit_price,
                "cross_down",
                dry,
                candle_ts,
                store,
            )
            log.info("exit_long_cross", timestamp=candle_ts)
            return

        if signals.exit_short_cross and position_side == "short":
            _close_position(
                client,
                journal,
                state,
                "short",
                pos["contracts"],
                exit_price,
                "cross_up",
                dry,
                candle_ts,
                store,
            )
            log.info("exit_short_cross", timestamp=candle_ts)
            return

    pos = client.fetch_position()
    position_side = pos["side"]

    # 2) Entradas
    if signals.long_entry and position_side != "long":
        if position_side == "short":
            _close_position(
                client,
                journal,
                state,
                "short",
                pos["contracts"],
                exit_price,
                "flip_to_long",
                dry,
                candle_ts,
                store,
            )
        qty = client.calc_order_quantity()
        if qty is None:
            log.warning("long_entry_skip", reason="quantity_too_small")
        else:
            client.open_market("long", qty, dry)
            if not dry:
                time.sleep(1)
                pos = client.fetch_position()
            entry = pos["entry_price"] or signals.close
            state.position_side = "long"
            state.entry_price = entry
            state.entry_atr = signals.atr
            state.active_stop_price = None
            state.trail_stop_price = None
            state.trail_activated = False
            record_open(journal, state, "long", qty, entry, signals.atr, dry, candle_ts)
            if state.position_side == "long":
                update_stops(client, settings, state, dry)
            log.info("long_entry", price=state.entry_price, atr=state.entry_atr)

    elif signals.short_entry and position_side != "short":
        if position_side == "long":
            _close_position(
                client,
                journal,
                state,
                "long",
                pos["contracts"],
                exit_price,
                "flip_to_short",
                dry,
                candle_ts,
                store,
            )
        qty = client.calc_order_quantity()
        if qty is None:
            log.warning("short_entry_skip", reason="quantity_too_small")
        else:
            client.open_market("short", qty, dry)
            if not dry:
                time.sleep(1)
                pos = client.fetch_position()
            entry = pos["entry_price"] or signals.close
            state.position_side = "short"
            state.entry_price = entry
            state.entry_atr = signals.atr
            state.active_stop_price = None
            state.trail_stop_price = None
            state.trail_activated = False
            record_open(journal, state, "short", qty, entry, signals.atr, dry, candle_ts)
            if state.position_side == "short":
                update_stops(client, settings, state, dry)
            log.info("short_entry", price=state.entry_price, atr=state.entry_atr)

    # 3) Stops / trailing
    if state.position_side != "flat":
        if state.entry_atr <= 0:
            state.entry_atr = signals.atr
        update_stops(client, settings, state, dry)

    store.save(state)


def run_loop(env_file: str | None) -> None:
    settings = load_settings(env_file)
    setup_logging(settings.log_level)
    store = StateStore(settings.state_path)
    state = store.load()
    journal = TradeJournal(
        settings.journal_path,
        bot_id=settings.state_path.stem,
        symbol=settings.symbol,
        interval=settings.interval,
    )
    client = BinanceFuturesClient(settings)

    log.info(
        "iniciando",
        symbol=settings.symbol,
        interval=settings.interval,
        demo=settings.binance_use_demo,
        dry_run=settings.dry_run,
        allocated_capital_usdt=settings.bot_allocated_capital_usdt,
        capital_pct=settings.capital_pct,
        journal=str(settings.journal_path),
        sizing_mode="allocated"
        if settings.uses_allocated_capital()
        else "wallet_share",
    )

    client.connect()
    client.ping()
    state = reconcile_state(client, state)
    store.save(state)

    while True:
        try:
            closed_ms = closed_candle_open_ms(None, settings.interval)
            if state.last_processed_candle_ms == closed_ms:
                time.sleep(settings.poll_interval_sec)
                continue

            limit = settings.min_bars_required() + settings.klines_buffer
            df = client.fetch_ohlcv_df(limit)
            pos = client.fetch_position()
            signals = compute_signals(df, settings, pos["side"])

            if signals is None:
                log.debug("esperando_datos", bars=len(df))
                time.sleep(settings.poll_interval_sec)
                continue

            candle_ms = ts_to_ms(signals.timestamp)
            if state.last_processed_candle_ms == candle_ms:
                time.sleep(settings.poll_interval_sec)
                continue

            log.info(
                "vela_cerrada",
                timestamp=str(signals.timestamp),
                rsi=round(signals.rsi, 2),
                close=signals.close,
                long_entry=signals.long_entry,
                short_entry=signals.short_entry,
            )

            state = reconcile_state(client, state)
            process_bar(client, settings, state, signals, store, journal)
            state.last_processed_candle_ms = candle_ms
            store.save(state)

        except KeyboardInterrupt:
            log.info("detenido_por_usuario")
            break
        except Exception:
            log.exception("error_bucle")
            time.sleep(settings.poll_interval_sec)


def main() -> None:
    parser = argparse.ArgumentParser(description="RSI+EMA200 Binance Futures Bot")
    parser.add_argument(
        "--env",
        type=str,
        default=None,
        help="Ruta al archivo .env (ej. .env.bnb4h)",
    )
    args = parser.parse_args()
    try:
        run_loop(args.env)
    except FileNotFoundError as e:
        log.error("config_error", error=str(e))
        sys.exit(1)
    except ValueError as e:
        log.error("config_error", error=str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
