"""Abstract exchange adapter interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class Ticker:
    symbol: str
    bid: Decimal
    ask: Decimal
    last: Decimal
    timestamp: datetime


@dataclass(frozen=True)
class ExchangeBalance:
    currency: str
    available: Decimal
    locked: Decimal


@dataclass(frozen=True)
class ExchangeOrder:
    exchange_order_id: str
    client_order_id: str
    symbol: str
    side: str
    status: str
    requested_qty: Decimal
    filled_qty: Decimal
    avg_fill_price: Decimal | None
    created_at: datetime


@dataclass(frozen=True)
class ExchangeFill:
    exchange_fill_id: str
    exchange_order_id: str
    qty: Decimal
    price: Decimal
    fee: Decimal
    fee_currency: str
    filled_at: datetime


class ExchangeError(Exception):
    """Base class for exchange-originated errors."""


class DuplicateOrderError(ExchangeError):
    """Exchange rejected because client_order_id already exists."""


class InsufficientFundsError(ExchangeError):
    pass


class RateLimitError(ExchangeError):
    pass


class BaseExchange(ABC):
    """All exchange adapters implement this interface.

    The execution engine only calls methods defined here, ensuring that
    paper trading and live execution follow the exact same code path.
    """

    @abstractmethod
    async def submit_order(
        self,
        *,
        client_order_id: str,
        symbol: str,
        side: str,
        order_type: str,
        qty: Decimal,
        limit_price: Decimal | None = None,
    ) -> ExchangeOrder:
        """Submit an order. Must be idempotent on client_order_id."""

    @abstractmethod
    async def cancel_order(self, exchange_order_id: str, symbol: str) -> None:
        pass

    @abstractmethod
    async def get_order(self, exchange_order_id: str, symbol: str) -> ExchangeOrder:
        pass

    @abstractmethod
    async def get_fills(self, exchange_order_id: str, symbol: str) -> list[ExchangeFill]:
        pass

    @abstractmethod
    async def get_ticker(self, symbol: str) -> Ticker:
        pass

    @abstractmethod
    async def get_balances(self) -> list[ExchangeBalance]:
        pass

    @abstractmethod
    async def get_open_orders(self, symbol: str) -> list[ExchangeOrder]:
        pass
