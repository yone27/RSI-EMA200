"""Configuración desde variables de entorno."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_INTERVALS = {
    "1m",
    "3m",
    "5m",
    "15m",
    "30m",
    "1h",
    "2h",
    "4h",
    "6h",
    "8h",
    "12h",
    "1d",
    "3d",
    "1w",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Conexión
    binance_api_key: str = Field(alias="BINANCE_API_KEY")
    binance_api_secret: str = Field(alias="BINANCE_API_SECRET")
    binance_use_demo: bool = Field(default=True, alias="BINANCE_USE_DEMO")

    # Par
    symbol: str = Field(default="BNBUSDT", alias="SYMBOL")
    interval: str = Field(default="4h", alias="INTERVAL")

    # Capital
    capital_pct: float = Field(default=10.0, alias="CAPITAL_PCT", ge=1.0, le=100.0)
    bot_wallet_share_pct: float = Field(
        default=100.0, alias="BOT_WALLET_SHARE_PCT", ge=1.0, le=100.0
    )
    bot_allocated_capital_usdt: float | None = Field(
        default=None,
        alias="BOT_ALLOCATED_CAPITAL_USDT",
        description="Capital fijo de este bot (USDT). Si se define, el sizing no usa el saldo total de la cuenta.",
    )

    # Estrategia
    rsi_length: int = Field(default=14, alias="RSI_LENGTH", ge=2)
    rsi_level: float = Field(default=50.0, alias="RSI_LEVEL", ge=1.0, le=99.0)
    ema_length: int = Field(default=200, alias="EMA_LENGTH", ge=1)
    use_ema_filter: bool = Field(default=True, alias="USE_EMA_FILTER")
    allow_long: bool = Field(default=True, alias="ALLOW_LONG")
    allow_short: bool = Field(default=True, alias="ALLOW_SHORT")
    exit_on_cross: bool = Field(default=True, alias="EXIT_ON_CROSS")
    use_trail_atr: bool = Field(default=True, alias="USE_TRAIL_ATR")
    atr_length: int = Field(default=14, alias="ATR_LENGTH", ge=1)
    trail_mult: float = Field(default=2.0, alias="TRAIL_MULT", gt=0)
    trail_offset: float = Field(default=0.5, alias="TRAIL_OFFSET", ge=0)
    use_hard_sl: bool = Field(default=True, alias="USE_HARD_SL")
    sl_mult: float = Field(default=2.0, alias="SL_MULT", gt=0)

    # Exchange
    leverage: int = Field(default=1, alias="LEVERAGE", ge=1, le=125)
    margin_type: Literal["ISOLATED", "CROSSED"] = Field(
        default="ISOLATED", alias="MARGIN_TYPE"
    )

    # Operación
    dry_run: bool = Field(default=False, alias="DRY_RUN")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    state_file: str = Field(default="state/bot.json", alias="STATE_FILE")
    poll_interval_sec: int = Field(default=30, alias="POLL_INTERVAL_SEC", ge=5)
    klines_buffer: int = Field(default=50, alias="KLINES_BUFFER", ge=10)

    @field_validator("bot_allocated_capital_usdt", mode="before")
    @classmethod
    def parse_allocated_capital(cls, v: object) -> float | None:
        if v is None or v == "":
            return None
        if isinstance(v, str) and not v.strip():
            return None
        val = float(v)
        if val <= 0:
            return None
        return val

    @field_validator("symbol", mode="before")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        return str(v).strip().upper()

    @field_validator("interval", mode="before")
    @classmethod
    def validate_interval(cls, v: str) -> str:
        s = str(v).strip().lower()
        if s not in VALID_INTERVALS:
            raise ValueError(f"INTERVAL inválido: {v}. Válidos: {sorted(VALID_INTERVALS)}")
        return s

    @field_validator("binance_api_key", "binance_api_secret", mode="before")
    @classmethod
    def strip_secrets(cls, v: str) -> str:
        s = str(v).strip()
        if not s:
            raise ValueError("API key/secret no pueden estar vacíos")
        return s

    @property
    def ccxt_symbol(self) -> str:
        """BNBUSDT -> BNB/USDT:USDT para ccxt binanceusdm."""
        m = re.match(r"^([A-Z0-9]+)(USDT)$", self.symbol)
        if not m:
            raise ValueError(f"Símbolo no soportado (esperado *USDT): {self.symbol}")
        base, quote = m.group(1), m.group(2)
        return f"{base}/{quote}:{quote}"

    @property
    def state_path(self) -> Path:
        return Path(self.state_file)

    @property
    def journal_path(self) -> Path:
        from state.journal import journal_path_from_state

        return journal_path_from_state(self.state_path)

    def journal_initial_equity(self) -> float:
        if self.bot_allocated_capital_usdt is not None:
            return self.bot_allocated_capital_usdt
        return 10_000.0

    def min_bars_required(self) -> int:
        return max(self.rsi_length, self.ema_length, self.atr_length) + 5

    def sizing_equity_base(self, wallet_balance_usdt: float) -> float:
        """
        Base en USDT para calcular notional (antes de CAPITAL_PCT).
        Con BOT_ALLOCATED_CAPITAL_USDT usa ese techo; si no, el saldo de la cuenta.
        """
        if self.bot_allocated_capital_usdt is not None:
            base = self.bot_allocated_capital_usdt
        else:
            base = wallet_balance_usdt
        return base * (self.bot_wallet_share_pct / 100.0)

    def uses_allocated_capital(self) -> bool:
        return self.bot_allocated_capital_usdt is not None


def load_settings(env_file: str | Path | None = None) -> Settings:
    if env_file is not None:
        path = Path(env_file)
        if not path.exists():
            raise FileNotFoundError(f"Archivo de entorno no encontrado: {path}")
        return Settings(_env_file=str(path))
    return Settings()
