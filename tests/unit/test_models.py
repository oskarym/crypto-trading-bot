"""Unit tests for domain models."""

from decimal import Decimal

import pytest

from trading.models.order import Order, OrderSide, OrderStatus, OrderType
from trading.models.position import Position


def test_order_remaining_qty() -> None:
    order = Order(
        client_order_id="test-1",
        symbol="BTC/USDT",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        status=OrderStatus.PARTIAL,
        requested_qty=Decimal("1.0"),
        filled_qty=Decimal("0.6"),
        strategy_id="test",
    )
    assert order.remaining_qty == Decimal("0.4")


def test_order_is_terminal() -> None:
    for status in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED):
        o = Order(
            client_order_id="x",
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            status=status,
            requested_qty=Decimal("1"),
            strategy_id="test",
        )
        assert o.is_terminal

    for status in (OrderStatus.PENDING, OrderStatus.SUBMITTED, OrderStatus.PARTIAL):
        o = Order(
            client_order_id="x",
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            status=status,
            requested_qty=Decimal("1"),
            strategy_id="test",
        )
        assert not o.is_terminal


def test_position_apply_fill_buy() -> None:
    pos = Position(strategy_id="s", symbol="BTC/USDT")
    pos.apply_fill("buy", Decimal("1"), Decimal("30000"))
    assert pos.qty == Decimal("1")
    assert pos.avg_entry_price == Decimal("30000")


def test_position_apply_fill_partial_sell() -> None:
    pos = Position(strategy_id="s", symbol="BTC/USDT")
    pos.apply_fill("buy", Decimal("2"), Decimal("30000"))
    pos.apply_fill("sell", Decimal("1"), Decimal("32000"))
    assert pos.qty == Decimal("1")
    assert pos.realized_pnl == Decimal("2000")


def test_position_full_close_resets_avg_price() -> None:
    pos = Position(strategy_id="s", symbol="BTC/USDT")
    pos.apply_fill("buy", Decimal("1"), Decimal("30000"))
    pos.apply_fill("sell", Decimal("1"), Decimal("30000"))
    assert pos.qty == Decimal("0")
    assert pos.avg_entry_price == Decimal("0")


def test_position_unrealized_pnl() -> None:
    pos = Position(strategy_id="s", symbol="BTC/USDT")
    pos.apply_fill("buy", Decimal("1"), Decimal("30000"))
    assert pos.unrealized_pnl(Decimal("31000")) == Decimal("1000")


def test_position_notional() -> None:
    pos = Position(strategy_id="s", symbol="BTC/USDT")
    pos.apply_fill("buy", Decimal("2"), Decimal("30000"))
    assert pos.notional(Decimal("31000")) == Decimal("62000")
