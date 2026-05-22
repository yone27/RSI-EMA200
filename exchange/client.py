"""Cliente Binance USDT-M Futures vía ccxt."""

from __future__ import annotations

import time
from typing import Any

import ccxt
import pandas as pd
import structlog

from config.settings import Settings
from exchange.sizing import quantity_from_notional, round_price

log = structlog.get_logger(__name__)

STOP_CLIENT_ID_PREFIX = "rsi_bot_sl_"


class BinanceFuturesClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._exchange: ccxt.binanceusdm | None = None
        self._market: dict[str, Any] | None = None

    @property
    def exchange(self) -> ccxt.binanceusdm:
        if self._exchange is None:
            raise RuntimeError("Cliente no inicializado; llama connect()")
        return self._exchange

    def connect(self) -> None:
        s = self.settings
        ex = ccxt.binanceusdm(
            {
                "apiKey": s.binance_api_key,
                "secret": s.binance_api_secret,
                "enableRateLimit": True,
                "options": {
                    "defaultType": "future",
                    "adjustForTimeDifference": True,
                },
            }
        )
        if s.binance_use_demo:
            ex.enable_demo_trading(True)
            log.info("modo_demo", base=ex.urls.get("api", {}))
        else:
            log.info("modo_produccion")

        ex.load_time_difference()
        ex.load_markets()
        self._exchange = ex
        sym = s.ccxt_symbol
        if sym not in ex.markets:
            raise ValueError(f"Símbolo no encontrado en mercado: {sym}")
        self._market = ex.markets[sym]
        self._setup_symbol()
        log.info("conectado", symbol=s.symbol, ccxt=sym)

    def _setup_symbol(self) -> None:
        s = self.settings
        ex = self.exchange
        sym = s.ccxt_symbol
        try:
            ex.set_margin_mode(s.margin_type.lower(), sym)
        except ccxt.ExchangeError as e:
            if "No need to change" not in str(e) and "margin type" not in str(e).lower():
                log.warning("set_margin_mode", error=str(e))
        try:
            ex.set_leverage(s.leverage, sym)
        except ccxt.ExchangeError as e:
            log.warning("set_leverage", error=str(e))

    def ping(self) -> bool:
        self.exchange.fetch_time()
        return True

    def fetch_ohlcv_df(self, limit: int) -> pd.DataFrame:
        s = self.settings
        raw = self.exchange.fetch_ohlcv(
            s.ccxt_symbol, timeframe=s.interval, limit=limit
        )
        df = pd.DataFrame(
            raw, columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        return df

    def fetch_mark_price(self) -> float:
        ticker = self.exchange.fetch_ticker(self.settings.ccxt_symbol)
        return float(ticker.get("last") or ticker.get("close") or 0)

    def fetch_wallet_balance_usdt(self) -> float:
        balance = self.exchange.fetch_balance()
        usdt = balance.get("USDT") or balance.get("total", {}).get("USDT")
        if isinstance(usdt, dict):
            return float(usdt.get("free") or usdt.get("total") or 0)
        return float(balance.get("free", {}).get("USDT", 0) or 0)

    def fetch_position(self) -> dict[str, Any]:
        """Posición one-way: contracts > 0 long, < 0 short, 0 flat."""
        positions = self.exchange.fetch_positions([self.settings.ccxt_symbol])
        sym = self.settings.ccxt_symbol
        for p in positions:
            if p.get("symbol") == sym:
                contracts = float(p.get("contracts") or 0)
                side = (p.get("side") or "").lower()
                if contracts == 0:
                    return {"side": "flat", "contracts": 0.0, "entry_price": 0.0}
                if side in ("long", "short"):
                    entry = float(p.get("entryPrice") or p.get("entry_price") or 0)
                    signed = contracts if side == "long" else -contracts
                    return {
                        "side": side,
                        "contracts": abs(contracts),
                        "signed_contracts": signed,
                        "entry_price": entry,
                    }
                # infer from sign
                if contracts > 0:
                    return {
                        "side": "long",
                        "contracts": abs(contracts),
                        "signed_contracts": contracts,
                        "entry_price": float(p.get("entryPrice") or 0),
                    }
                return {
                    "side": "short",
                    "contracts": abs(contracts),
                    "signed_contracts": -abs(contracts),
                    "entry_price": float(p.get("entryPrice") or 0),
                }
        return {"side": "flat", "contracts": 0.0, "entry_price": 0.0}

    def market_filters(self) -> dict[str, float | None]:
        m = self._market or self.exchange.market(self.settings.ccxt_symbol)
        limits = m.get("limits", {})
        amount = limits.get("amount", {})
        cost = limits.get("cost", {})
        amount_step = float(amount.get("min") or 0.001)
        price_tick = 0.01
        min_notional = float(cost.get("min")) if cost.get("min") else None
        for f in m.get("info", {}).get("filters", []):
            if f.get("filterType") == "LOT_SIZE":
                amount_step = float(f.get("stepSize", amount_step))
            elif f.get("filterType") == "PRICE_FILTER":
                price_tick = float(f.get("tickSize", price_tick))
            elif f.get("filterType") == "MIN_NOTIONAL":
                min_notional = float(f.get("notional", min_notional or 0)) or min_notional
        return {
            "amount_min": float(amount.get("min") or amount_step),
            "amount_step": amount_step,
            "price_tick": price_tick,
            "min_notional": min_notional,
        }

    def calc_order_quantity(self) -> float | None:
        balance = self.fetch_wallet_balance_usdt()
        price = self.fetch_mark_price()
        from exchange.sizing import notional_for_trade

        equity_base = self.settings.sizing_equity_base(balance)
        notional = notional_for_trade(
            equity_base,
            self.settings.capital_pct,
            wallet_balance_usdt=balance,
        )
        f = self.market_filters()
        qty = quantity_from_notional(
            notional,
            price,
            f["amount_min"],
            f["amount_step"],
            f["min_notional"],
        )
        log.debug(
            "sizing",
            wallet_balance=balance,
            equity_base=equity_base,
            allocated_capital=self.settings.bot_allocated_capital_usdt,
            capital_pct=self.settings.capital_pct,
            notional=notional,
            price=price,
            quantity=qty,
        )
        return qty

    def _order_params(self, reduce_only: bool = False) -> dict[str, Any]:
        params: dict[str, Any] = {"positionSide": "BOTH"}
        if reduce_only:
            params["reduceOnly"] = True
        return params

    def open_market(self, side: str, quantity: float, dry_run: bool) -> dict[str, Any] | None:
        if quantity is None or quantity <= 0:
            log.warning("open_market_skip", reason="invalid_quantity")
            return None
        sym = self.settings.ccxt_symbol
        order_side = "buy" if side == "long" else "sell"
        if dry_run:
            log.info("dry_run_open", side=side, quantity=quantity)
            return {"dry_run": True, "side": side, "quantity": quantity}
        order = self.exchange.create_order(
            sym, "market", order_side, quantity, None, self._order_params()
        )
        log.info("opened", side=side, quantity=quantity, order_id=order.get("id"))
        return order

    def close_market(self, position_side: str, quantity: float, dry_run: bool) -> dict[str, Any] | None:
        if quantity <= 0:
            return None
        sym = self.settings.ccxt_symbol
        order_side = "sell" if position_side == "long" else "buy"
        if dry_run:
            log.info("dry_run_close", position_side=position_side, quantity=quantity)
            return {"dry_run": True}
        order = self.exchange.create_order(
            sym,
            "market",
            order_side,
            quantity,
            None,
            self._order_params(reduce_only=True),
        )
        log.info("closed", position_side=position_side, quantity=quantity)
        return order

    def cancel_bot_stop_orders(self, dry_run: bool) -> None:
        sym = self.settings.ccxt_symbol
        try:
            open_orders = self.exchange.fetch_open_orders(sym)
        except ccxt.ExchangeError:
            return
        for o in open_orders:
            cid = o.get("clientOrderId") or ""
            if str(cid).startswith(STOP_CLIENT_ID_PREFIX):
                if not dry_run:
                    self.exchange.cancel_order(o["id"], sym)
                log.info("cancelled_stop", order_id=o.get("id"), client_id=cid)

    def place_stop_market(
        self,
        position_side: str,
        stop_price: float,
        quantity: float,
        dry_run: bool,
        client_suffix: str = "main",
    ) -> dict[str, Any] | None:
        f = self.market_filters()
        stop_price = round_price(stop_price, f["price_tick"])
        sym = self.settings.ccxt_symbol
        order_side = "sell" if position_side == "long" else "buy"
        client_id = f"{STOP_CLIENT_ID_PREFIX}{client_suffix}"
        params = {
            **self._order_params(reduce_only=True),
            "stopPrice": stop_price,
            "workingType": "MARK_PRICE",
            "newClientOrderId": client_id,
        }
        if dry_run:
            log.info(
                "dry_run_stop",
                position_side=position_side,
                stop_price=stop_price,
                quantity=quantity,
            )
            return {"dry_run": True, "stopPrice": stop_price}
        try:
            self.cancel_bot_stop_orders(dry_run=False)
        except ccxt.ExchangeError:
            pass
        order = self.exchange.create_order(
            sym, "STOP_MARKET", order_side, quantity, None, params
        )
        log.info(
            "stop_placed",
            position_side=position_side,
            stop_price=stop_price,
            client_id=client_id,
        )
        return order

    def replace_stop(
        self,
        position_side: str,
        stop_price: float,
        quantity: float,
        dry_run: bool,
    ) -> dict[str, Any] | None:
        if not dry_run:
            self.cancel_bot_stop_orders(dry_run=False)
        return self.place_stop_market(
            position_side, stop_price, quantity, dry_run, client_suffix="trail"
        )
