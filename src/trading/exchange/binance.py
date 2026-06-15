"""Binance exchange adapter using the REST API via aiohttp.

Only methods required by BaseExchange are implemented.
Authentication uses HMAC-SHA256 as documented by Binance.
"""

import hashlib
import hmac
import time
from decimal import Decimal
from urllib.parse import urlencode

import aiohttp

from trading.config import settings
from trading.exchange.base import (
    BaseExchange,
    DuplicateOrderError,
    ExchangeBalance,
    ExchangeFill,
    ExchangeOrder,
    ExchangeError,
    InsufficientFundsError,
    RateLimitError,
    Ticker,
)
from trading.logging_config import get_logger

log = get_logger(__name__)

_BASE_URL = "https://api.binance.com"


def _sign(secret: str, params: dict[str, str]) -> str:
    query = urlencode(params)
    return hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()


class BinanceExchange(BaseExchange):
    """Live Binance adapter. Requires EXCHANGE_API_KEY and EXCHANGE_API_SECRET."""

    def __init__(self) -> None:
        self._key = settings.exchange_api_key
        self._secret = settings.exchange_api_secret
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                base_url=_BASE_URL,
                headers={"X-MBX-APIKEY": self._key},
            )
        return self._session

    async def _request(
        self, method: str, path: str, signed: bool = False, **kwargs: object
    ) -> dict:  # type: ignore[type-arg]
        session = await self._get_session()
        params: dict[str, str] = {k: str(v) for k, v in kwargs.items()}
        if signed:
            params["timestamp"] = str(int(time.time() * 1000))
            params["signature"] = _sign(self._secret, params)

        async with session.request(method, path, params=params) as resp:
            if resp.status == 429:
                raise RateLimitError("Binance rate limit exceeded")
            data = await resp.json()
            if isinstance(data, dict) and "code" in data:
                code = int(data["code"])
                msg = data.get("msg", "")
                if code == -2010:
                    raise DuplicateOrderError(msg)
                if code == -2011:
                    raise InsufficientFundsError(msg)
                raise ExchangeError(f"Binance error {code}: {msg}")
            return data  # type: ignore[return-value]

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
        # Binance uses BTCUSDT not BTC/USDT
        bsymbol = symbol.replace("/", "")
        params: dict[str, object] = {
            "symbol": bsymbol,
            "side": side.upper(),
            "type": order_type.upper(),
            "quantity": str(qty),
            "newClientOrderId": client_order_id,
            "newOrderRespType": "FULL",
        }
        if order_type == "limit" and limit_price is not None:
            params["price"] = str(limit_price)
            params["timeInForce"] = "GTC"

        data = await self._request("POST", "/api/v3/order", signed=True, **params)
        return self._parse_order(data, symbol)

    async def cancel_order(self, exchange_order_id: str, symbol: str) -> None:
        bsymbol = symbol.replace("/", "")
        await self._request(
            "DELETE", "/api/v3/order", signed=True,
            symbol=bsymbol, orderId=exchange_order_id
        )

    async def get_order(self, exchange_order_id: str, symbol: str) -> ExchangeOrder:
        bsymbol = symbol.replace("/", "")
        data = await self._request(
            "GET", "/api/v3/order", signed=True,
            symbol=bsymbol, orderId=exchange_order_id
        )
        return self._parse_order(data, symbol)

    async def get_fills(self, exchange_order_id: str, symbol: str) -> list[ExchangeFill]:
        bsymbol = symbol.replace("/", "")
        data = await self._request(
            "GET", "/api/v3/myTrades", signed=True,
            symbol=bsymbol, orderId=exchange_order_id
        )
        from datetime import datetime, timezone
        return [
            ExchangeFill(
                exchange_fill_id=str(t["id"]),
                exchange_order_id=exchange_order_id,
                qty=Decimal(str(t["qty"])),
                price=Decimal(str(t["price"])),
                fee=Decimal(str(t["commission"])),
                fee_currency=t["commissionAsset"],
                filled_at=datetime.fromtimestamp(t["time"] / 1000, tz=timezone.utc),
            )
            for t in data
        ]

    async def get_ticker(self, symbol: str) -> Ticker:
        from datetime import datetime, timezone
        bsymbol = symbol.replace("/", "")
        data = await self._request("GET", "/api/v3/ticker/bookTicker", symbol=bsymbol)
        return Ticker(
            symbol=symbol,
            bid=Decimal(str(data["bidPrice"])),
            ask=Decimal(str(data["askPrice"])),
            last=(Decimal(str(data["bidPrice"])) + Decimal(str(data["askPrice"]))) / 2,
            timestamp=datetime.now(timezone.utc),
        )

    async def get_balances(self) -> list[ExchangeBalance]:
        data = await self._request("GET", "/api/v3/account", signed=True)
        return [
            ExchangeBalance(
                currency=b["asset"],
                available=Decimal(str(b["free"])),
                locked=Decimal(str(b["locked"])),
            )
            for b in data["balances"]
            if Decimal(str(b["free"])) > 0 or Decimal(str(b["locked"])) > 0
        ]

    async def get_open_orders(self, symbol: str) -> list[ExchangeOrder]:
        bsymbol = symbol.replace("/", "")
        data = await self._request(
            "GET", "/api/v3/openOrders", signed=True, symbol=bsymbol
        )
        return [self._parse_order(o, symbol) for o in data]

    @staticmethod
    def _parse_order(data: dict, symbol: str) -> ExchangeOrder:  # type: ignore[type-arg]
        from datetime import datetime, timezone
        status_map = {
            "NEW": "submitted",
            "PARTIALLY_FILLED": "partial",
            "FILLED": "filled",
            "CANCELED": "cancelled",
            "REJECTED": "rejected",
            "EXPIRED": "cancelled",
        }
        filled = Decimal(str(data.get("executedQty", "0")))
        avg_price_raw = data.get("avgPrice") or data.get("price") or "0"
        avg_price = Decimal(str(avg_price_raw)) if filled > 0 else None
        return ExchangeOrder(
            exchange_order_id=str(data["orderId"]),
            client_order_id=str(data.get("clientOrderId", "")),
            symbol=symbol,
            side=data["side"].lower(),
            status=status_map.get(data["status"], "error"),
            requested_qty=Decimal(str(data["origQty"])),
            filled_qty=filled,
            avg_fill_price=avg_price,
            created_at=datetime.fromtimestamp(data["time"] / 1000, tz=timezone.utc),
        )
