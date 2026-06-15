"""Central configuration loaded from environment variables."""

from enum import StrEnum

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class TradingMode(StrEnum):
    PAPER = "paper"
    LIVE = "live"
    BACKTEST = "backtest"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Runtime
    trading_mode: TradingMode = TradingMode.PAPER
    kill_switch: bool = Field(default=False, description="Halt all trading when True")

    # Database
    database_url: str = "postgresql+asyncpg://trader:secret@localhost:5432/trading"

    # Exchange credentials
    exchange_api_key: str = ""
    exchange_api_secret: str = ""
    exchange_passphrase: str = ""

    # Risk limits
    max_position_usd: float = 10_000.0
    max_daily_loss_usd: float = 500.0
    max_order_usd: float = 2_000.0
    position_limit_pct: float = 0.10

    # Strategy
    strategy_symbol: str = "BTC/USDT"
    strategy_fast_period: int = 10
    strategy_slow_period: int = 30
    strategy_timeframe: str = "1h"

    # Market data
    stale_data_seconds: int = 120

    # Logging
    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.JSON

    @field_validator("kill_switch", mode="before")
    @classmethod
    def parse_kill_switch(cls, v: object) -> bool:
        if isinstance(v, str):
            return v.strip() in ("1", "true", "yes")
        return bool(v)


settings = Settings()
