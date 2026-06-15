"""Market data feed — fetches OHLCV candles and tracks freshness."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd

from trading.exchange.base import BaseExchange
from trading.logging_config import get_logger

log = get_logger(__name__)


@dataclass
class Candle:
    symbol: str
    timeframe: str
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class MarketDataFeed:
    """Thin wrapper around the exchange adapter for OHLCV data."""

    def __init__(self, exchange: BaseExchange) -> None:
        self._exchange = exchange
        self._last_updated: dict[str, datetime] = {}

    async def get_ticker(self, symbol: str) -> Decimal:
        ticker = await self._exchange.get_ticker(symbol)
        self._last_updated[symbol] = ticker.timestamp
        return ticker.last

    def last_updated(self, symbol: str) -> datetime | None:
        return self._last_updated.get(symbol)

    def is_stale(self, symbol: str, max_age_seconds: int) -> bool:
        ts = self._last_updated.get(symbol)
        if ts is None:
            return True
        age = (datetime.now(timezone.utc) - ts).total_seconds()
        return age > max_age_seconds

    @staticmethod
    def candles_to_dataframe(candles: list[Candle]) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "open_time": c.open_time,
                    "open": float(c.open),
                    "high": float(c.high),
                    "low": float(c.low),
                    "close": float(c.close),
                    "volume": float(c.volume),
                }
                for c in candles
            ]
        ).set_index("open_time")
