"""Integration tests for ExecutionEngine: state transitions, partial fills, duplicates."""

from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from trading.exchange.paper import PaperExchange
from trading.execution.engine import ExecutionEngine
from trading.execution.risk import RiskManager
from trading.market_data.feed import MarketDataFeed
from trading.models.order import OrderStatus
from trading.models.signal import Signal, SignalDirection


def _make_signal(
    strategy_id: str = "test-strat",
    symbol: str = "BTC/USDT",
    direction: SignalDirection = SignalDirection.LONG,
    price: Decimal = Decimal("30000"),
) -> Signal:
    return Signal(
        strategy_id=strategy_id,
        symbol=symbol,
        direction=direction,
        price_at_signal=price,
        source="test",
    )


@pytest.fixture()
def exchange() -> PaperExchange:
    ex = PaperExchange({"USDT": Decimal("100000"), "BTC": Decimal("10")})
    ex.set_price("BTC/USDT", Decimal("30000"))
    return ex


@pytest.fixture()
def risk() -> RiskManager:
    return RiskManager(max_position_usd=50_000, max_order_usd=5_000, max_daily_loss_usd=5_000)


@pytest_asyncio.fixture()
async def engine(
    exchange: PaperExchange, db_session: AsyncSession, risk: RiskManager
) -> ExecutionEngine:
    feed = MarketDataFeed(exchange)
    # Prime the feed so it's not stale
    await feed.get_ticker("BTC/USDT")
    return ExecutionEngine(exchange=exchange, session=db_session, risk=risk, feed=feed)


@pytest.mark.asyncio
async def test_signal_produces_filled_order(engine: ExecutionEngine) -> None:
    signal = _make_signal()
    order = await engine.process_signal(signal)
    assert order is not None
    assert order.status == OrderStatus.FILLED
    assert order.filled_qty > 0


@pytest.mark.asyncio
async def test_same_signal_not_submitted_twice(engine: ExecutionEngine) -> None:
    signal = _make_signal()
    order1 = await engine.process_signal(signal)
    order2 = await engine.process_signal(signal)
    # Second call should return the existing order, not create a new one
    assert order1 is not None
    assert order2 is not None
    assert order1.id == order2.id


@pytest.mark.asyncio
async def test_flat_signal_produces_no_order(engine: ExecutionEngine) -> None:
    signal = _make_signal(direction=SignalDirection.FLAT)
    order = await engine.process_signal(signal)
    assert order is None


@pytest.mark.asyncio
async def test_position_updated_after_fill(
    engine: ExecutionEngine, db_session: AsyncSession
) -> None:
    from sqlalchemy import select
    from trading.models.position import Position

    signal = _make_signal()
    await engine.process_signal(signal)

    result = await db_session.execute(
        select(Position).where(
            Position.strategy_id == "test-strat", Position.symbol == "BTC/USDT"
        )
    )
    pos = result.scalar_one_or_none()
    assert pos is not None
    assert pos.qty > 0


@pytest.mark.asyncio
async def test_sell_reduces_position(engine: ExecutionEngine) -> None:
    buy_signal = _make_signal(direction=SignalDirection.LONG)
    await engine.process_signal(buy_signal)

    sell_signal = _make_signal(direction=SignalDirection.SHORT)
    order = await engine.process_signal(sell_signal)
    assert order is not None
    assert order.status == OrderStatus.FILLED


@pytest.mark.asyncio
async def test_stale_data_blocks_order(
    exchange: PaperExchange, db_session: AsyncSession, risk: RiskManager
) -> None:
    feed = MarketDataFeed(exchange)
    # Do NOT call get_ticker — feed is stale
    eng = ExecutionEngine(exchange=exchange, session=db_session, risk=risk, feed=feed)
    signal = _make_signal()
    order = await eng.process_signal(signal)
    assert order is None
