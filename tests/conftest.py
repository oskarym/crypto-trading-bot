"""Shared fixtures for all tests."""

import asyncio
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from trading.db.base import Base
from trading.exchange.paper import PaperExchange
from trading.execution.risk import RiskManager
from trading.market_data.feed import MarketDataFeed

# Use in-memory SQLite for tests — zero setup required
_TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture()
async def db_session() -> AsyncSession:
    engine = create_async_engine(_TEST_DB_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture()
def paper_exchange() -> PaperExchange:
    return PaperExchange(
        initial_balances={"USDT": Decimal("100000"), "BTC": Decimal("0")}
    )


@pytest.fixture()
def risk_manager() -> RiskManager:
    return RiskManager(
        max_position_usd=10_000,
        max_order_usd=2_000,
        max_daily_loss_usd=500,
        position_limit_pct=0.10,
    )


@pytest.fixture()
def market_feed(paper_exchange: PaperExchange) -> MarketDataFeed:
    return MarketDataFeed(paper_exchange)
