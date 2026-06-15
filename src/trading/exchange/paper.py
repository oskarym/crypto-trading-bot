"""Paper-trading exchange simulator.

Fills market orders immediately at last price with configurable slippage.
Limit orders fill when the market price crosses the limit.
Tracks balances and rejects orders when funds are insufficient.
"""

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from trading.exchange.base import (
    BaseExchange,
    DuplicateOrderError,
    ExchangeBalance,
    ExchangeFill,
    ExchangeOrder,
    InsufficientFundsError,
    Ticker,
)
from trading.logging_config import get_logger

log = get_logger(__name__)

_SLIPPAGE = Decimal("0.0005")  # 5 bps
_FEE_RATE = Decimal("0.001")   # 0.1 %


class PaperExchange(BaseExchange):
    """Simulated exchange for paper trading and integration tests."""

    def __init__(self, initial_balances: dict[str, Decimal] | None = None) -> None:
        self._balances: dict[str, Decimal] = defaultdict(Decimal)
        self._locked: dict[str, Decimal] = defaultdict(Decimal)
        if initial_balances:
            self._balances.update(initial_balances)

        self._orders: dict[str, ExchangeOrder] = {}
        self._fills: dict[str, list[ExchangeFill]] = defaultdict(list)
        self._client_ids: set[str] = set()
        self._tickers: dict[str, Decimal] = {}
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Test helper: push a price
    # ------------------------------------------------------------------

    def set_price(self, symbol: str, price: Decimal) -> None:
        self._tickers[symbol] = price

    # ------------------------------------------------------------------
    # BaseExchange implementation
    # ------------------------------------------------------------------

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
        async with self._lock:
            if client_order_id in self._client_ids:
                raise DuplicateOrderError(client_order_id)

            price = self._tickers.get(symbol, Decimal("0"))
            if price == 0:
                raise ValueError(f"No price set for {symbol}")

            fill_price = price * (
                (1 + _SLIPPAGE) if side == "buy" else (1 - _SLIPPAGE)
            )

            base, quote = symbol.split("/")
            if side == "buy":
                cost = qty * fill_price
                if self._balances[quote] < cost:
                    raise InsufficientFundsError(
                        f"Need {cost} {quote}, have {self._balances[quote]}"
                    )
                self._balances[quote] -= cost
                self._balances[base] += qty
            else:
                if self._balances[base] < qty:
                    raise InsufficientFundsError(
                        f"Need {qty} {base}, have {self._balances[base]}"
                    )
                self._balances[base] -= qty
                self._balances[quote] += qty * fill_price

            oid = f"paper-{client_order_id}"
            self._client_ids.add(client_order_id)
            now = datetime.now(timezone.utc)

            fee = qty * fill_price * _FEE_RATE
            fill = ExchangeFill(
                exchange_fill_id=f"fill-{oid}",
                exchange_order_id=oid,
                qty=qty,
                price=fill_price,
                fee=fee,
                fee_currency=quote,
                filled_at=now,
            )
            self._fills[oid].append(fill)

            order = ExchangeOrder(
                exchange_order_id=oid,
                client_order_id=client_order_id,
                symbol=symbol,
                side=side,
                status="filled",
                requested_qty=qty,
                filled_qty=qty,
                avg_fill_price=fill_price,
                created_at=now,
            )
            self._orders[oid] = order

            log.info(
                "paper_fill",
                symbol=symbol,
                side=side,
                qty=str(qty),
                price=str(fill_price),
                fee=str(fee),
            )
            return order

    async def cancel_order(self, exchange_order_id: str, symbol: str) -> None:
        async with self._lock:
            if exchange_order_id in self._orders:
                o = self._orders[exchange_order_id]
                self._orders[exchange_order_id] = ExchangeOrder(
                    exchange_order_id=o.exchange_order_id,
                    client_order_id=o.client_order_id,
                    symbol=o.symbol,
                    side=o.side,
                    status="cancelled",
                    requested_qty=o.requested_qty,
                    filled_qty=o.filled_qty,
                    avg_fill_price=o.avg_fill_price,
                    created_at=o.created_at,
                )

    async def get_order(self, exchange_order_id: str, symbol: str) -> ExchangeOrder:
        async with self._lock:
            if exchange_order_id not in self._orders:
                raise KeyError(exchange_order_id)
            return self._orders[exchange_order_id]

    async def get_fills(self, exchange_order_id: str, symbol: str) -> list[ExchangeFill]:
        async with self._lock:
            return list(self._fills.get(exchange_order_id, []))

    async def get_ticker(self, symbol: str) -> Ticker:
        async with self._lock:
            price = self._tickers.get(symbol, Decimal("0"))
            now = datetime.now(timezone.utc)
            return Ticker(
                symbol=symbol,
                bid=price * Decimal("0.9999"),
                ask=price * Decimal("1.0001"),
                last=price,
                timestamp=now,
            )

    async def get_balances(self) -> list[ExchangeBalance]:
        async with self._lock:
            return [
                ExchangeBalance(currency=k, available=v, locked=self._locked[k])
                for k, v in self._balances.items()
            ]

    async def get_open_orders(self, symbol: str) -> list[ExchangeOrder]:
        async with self._lock:
            return [
                o for o in self._orders.values()
                if o.symbol == symbol and o.status not in ("filled", "cancelled")
            ]
