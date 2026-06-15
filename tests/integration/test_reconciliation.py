"""Integration tests for Reconciler: fill sync and status updates."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from trading.exchange.paper import PaperExchange
from trading.execution.reconciliation import Reconciler
from trading.models.order import Order, OrderSide, OrderStatus, OrderType


@pytest.fixture()
def exchange() -> PaperExchange:
    ex = PaperExchange({"USDT": Decimal("100000"), "BTC": Decimal("10")})
    ex.set_price("BTC/USDT", Decimal("30000"))
    return ex


@pytest.mark.asyncio
async def test_reconcile_updates_filled_status(
    exchange: PaperExchange, db_session: AsyncSession
) -> None:
    # Submit real order through paper exchange
    ex_order = await exchange.submit_order(
        client_order_id="rec-1",
        symbol="BTC/USDT",
        side="buy",
        order_type="market",
        qty=Decimal("0.1"),
    )

    # Create local order with SUBMITTED status
    order = Order(
        client_order_id="rec-1",
        exchange_order_id=ex_order.exchange_order_id,
        symbol="BTC/USDT",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.SUBMITTED,
        requested_qty=Decimal("0.1"),
        strategy_id="test",
    )
    db_session.add(order)
    await db_session.commit()

    reconciler = Reconciler(exchange, db_session)
    await reconciler.reconcile_order(order)
    await db_session.commit()

    assert order.status == OrderStatus.FILLED
    assert order.filled_qty == Decimal("0.1")


@pytest.mark.asyncio
async def test_reconcile_syncs_fills(
    exchange: PaperExchange, db_session: AsyncSession
) -> None:
    from sqlalchemy import select
    from trading.models.fill import Fill

    ex_order = await exchange.submit_order(
        client_order_id="rec-2",
        symbol="BTC/USDT",
        side="buy",
        order_type="market",
        qty=Decimal("0.2"),
    )

    order = Order(
        client_order_id="rec-2",
        exchange_order_id=ex_order.exchange_order_id,
        symbol="BTC/USDT",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.SUBMITTED,
        requested_qty=Decimal("0.2"),
        strategy_id="test",
    )
    db_session.add(order)
    await db_session.commit()

    reconciler = Reconciler(exchange, db_session)
    await reconciler.reconcile_order(order)
    await db_session.commit()

    result = await db_session.execute(select(Fill).where(Fill.order_id == order.id))
    fills = result.scalars().all()
    assert len(fills) == 1
    assert fills[0].qty == Decimal("0.2")


@pytest.mark.asyncio
async def test_reconcile_skips_terminal_orders(
    exchange: PaperExchange, db_session: AsyncSession
) -> None:
    order = Order(
        client_order_id="terminal-1",
        exchange_order_id="ex-999",
        symbol="BTC/USDT",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.FILLED,
        requested_qty=Decimal("0.1"),
        filled_qty=Decimal("0.1"),
        strategy_id="test",
    )
    db_session.add(order)
    await db_session.commit()

    reconciler = Reconciler(exchange, db_session)
    # Should return immediately without calling the exchange
    await reconciler.reconcile_order(order)
    assert order.status == OrderStatus.FILLED  # unchanged
