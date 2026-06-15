"""Unit tests for the paper exchange simulator."""

from decimal import Decimal

import pytest
import pytest_asyncio

from trading.exchange.paper import PaperExchange
from trading.exchange.base import DuplicateOrderError, InsufficientFundsError


@pytest.fixture()
def exchange() -> PaperExchange:
    ex = PaperExchange({"USDT": Decimal("10000"), "BTC": Decimal("1")})
    ex.set_price("BTC/USDT", Decimal("30000"))
    return ex


@pytest.mark.asyncio
async def test_market_buy_fills_immediately(exchange: PaperExchange) -> None:
    order = await exchange.submit_order(
        client_order_id="buy-1",
        symbol="BTC/USDT",
        side="buy",
        order_type="market",
        qty=Decimal("0.1"),
    )
    assert order.status == "filled"
    assert order.filled_qty == Decimal("0.1")
    assert order.avg_fill_price is not None


@pytest.mark.asyncio
async def test_market_sell_fills_immediately(exchange: PaperExchange) -> None:
    order = await exchange.submit_order(
        client_order_id="sell-1",
        symbol="BTC/USDT",
        side="sell",
        order_type="market",
        qty=Decimal("0.5"),
    )
    assert order.status == "filled"


@pytest.mark.asyncio
async def test_duplicate_client_order_id_raises(exchange: PaperExchange) -> None:
    await exchange.submit_order(
        client_order_id="dup-1",
        symbol="BTC/USDT",
        side="buy",
        order_type="market",
        qty=Decimal("0.01"),
    )
    with pytest.raises(DuplicateOrderError):
        await exchange.submit_order(
            client_order_id="dup-1",
            symbol="BTC/USDT",
            side="buy",
            order_type="market",
            qty=Decimal("0.01"),
        )


@pytest.mark.asyncio
async def test_insufficient_funds_raises(exchange: PaperExchange) -> None:
    with pytest.raises(InsufficientFundsError):
        await exchange.submit_order(
            client_order_id="big-buy",
            symbol="BTC/USDT",
            side="buy",
            order_type="market",
            qty=Decimal("100"),  # way more than balance allows
        )


@pytest.mark.asyncio
async def test_fills_returned(exchange: PaperExchange) -> None:
    order = await exchange.submit_order(
        client_order_id="fill-test",
        symbol="BTC/USDT",
        side="buy",
        order_type="market",
        qty=Decimal("0.1"),
    )
    fills = await exchange.get_fills(order.exchange_order_id, "BTC/USDT")
    assert len(fills) == 1
    assert fills[0].qty == Decimal("0.1")


@pytest.mark.asyncio
async def test_balance_updated_after_buy(exchange: PaperExchange) -> None:
    balances_before = {b.currency: b.available for b in await exchange.get_balances()}
    await exchange.submit_order(
        client_order_id="bal-test",
        symbol="BTC/USDT",
        side="buy",
        order_type="market",
        qty=Decimal("0.1"),
    )
    balances_after = {b.currency: b.available for b in await exchange.get_balances()}
    assert balances_after["BTC"] > balances_before["BTC"]
    assert balances_after["USDT"] < balances_before["USDT"]
