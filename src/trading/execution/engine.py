"""Execution engine — the single code path for paper and live trading.

Responsibilities:
- Accept signals from any strategy
- Run pre-trade risk checks
- Submit orders idempotently (duplicate prevention via client_order_id)
- Persist every state transition
- Handle retries with exponential backoff
- Update positions after fills
- Detect stale market data before acting
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from trading.config import settings
from trading.exchange.base import BaseExchange, DuplicateOrderError, RateLimitError
from trading.logging_config import get_logger
from trading.market_data.feed import MarketDataFeed
from trading.models.fill import Fill
from trading.models.order import Order, OrderSide, OrderStatus, OrderType
from trading.models.position import Position
from trading.models.signal import Signal, SignalDirection
from trading.execution.risk import RiskManager

log = get_logger(__name__)


def _make_client_order_id(signal_id: str, suffix: str = "") -> str:
    """Deterministic client_order_id ties each signal to exactly one order."""
    base = f"{signal_id}-{suffix}" if suffix else signal_id
    return base[:64]


class ExecutionEngine:
    def __init__(
        self,
        exchange: BaseExchange,
        session: AsyncSession,
        risk: RiskManager,
        feed: MarketDataFeed,
    ) -> None:
        self._exchange = exchange
        self._session = session
        self._risk = risk
        self._feed = feed

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def process_signal(self, signal: Signal) -> Order | None:
        """Convert a signal into a submitted order, respecting all guards."""
        ctx = structlog.contextvars
        ctx.bind_contextvars(
            signal_id=str(signal.id),
            strategy_id=signal.strategy_id,
            symbol=signal.symbol,
            direction=signal.direction,
        )

        if settings.kill_switch:
            log.warning("signal_blocked_kill_switch")
            return None

        if self._feed.is_stale(signal.symbol, settings.stale_data_seconds):
            log.warning("signal_blocked_stale_data", symbol=signal.symbol)
            return None

        if signal.direction == SignalDirection.FLAT:
            log.info("signal_flat_no_order")
            return None

        price = await self._feed.get_ticker(signal.symbol)
        position = await self._get_or_create_position(signal.strategy_id, signal.symbol)
        pnl_today = await self._realized_pnl_today(signal.strategy_id)

        qty = self._size_order(signal, price, position)
        if qty <= 0:
            log.info("signal_zero_qty")
            return None

        risk_result = self._risk.evaluate(
            qty=qty,
            price=price,
            current_position_usd=position.notional(price),
            realized_pnl_today=pnl_today,
        )
        if not risk_result.approved:
            log.warning("signal_blocked_risk", reason=risk_result.reason)
            return None

        qty = risk_result.adjusted_qty or qty
        side = OrderSide.BUY if signal.direction == SignalDirection.LONG else OrderSide.SELL
        client_oid = _make_client_order_id(str(signal.id))

        order = await self._idempotent_submit(
            client_order_id=client_oid,
            symbol=signal.symbol,
            side=side,
            qty=qty,
            price=price,
            strategy_id=signal.strategy_id,
            signal_id=str(signal.id),
        )

        structlog.contextvars.unbind_contextvars("signal_id", "strategy_id", "symbol", "direction")
        return order

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _size_order(
        self, signal: Signal, price: Decimal, position: Position
    ) -> Decimal:
        """Size = max_order_usd / price, adjusted by signal strength."""
        base_qty = (self._risk.max_order_usd / price) * Decimal(str(signal.strength))
        if signal.direction == SignalDirection.SELL and position.qty > 0:
            # Close existing long position; don't exceed it
            base_qty = min(base_qty, position.qty)
        return base_qty.quantize(Decimal("0.00000001"))

    async def _idempotent_submit(
        self,
        *,
        client_order_id: str,
        symbol: str,
        side: OrderSide,
        qty: Decimal,
        price: Decimal,
        strategy_id: str,
        signal_id: str,
    ) -> Order:
        # Check DB for existing order with this client_order_id first
        existing = await self._session.execute(
            select(Order).where(Order.client_order_id == client_order_id)
        )
        row = existing.scalar_one_or_none()
        if row is not None:
            log.info("duplicate_order_suppressed", client_order_id=client_order_id)
            return row

        order = Order(
            client_order_id=client_order_id,
            symbol=symbol,
            side=side,
            order_type=OrderType.MARKET,
            status=OrderStatus.PENDING,
            requested_qty=qty,
            strategy_id=strategy_id,
            signal_id=signal_id,
        )
        self._session.add(order)
        await self._session.flush()  # get the DB-generated id

        log.info(
            "order_pending",
            order_id=str(order.id),
            symbol=symbol,
            side=side,
            qty=str(qty),
        )

        try:
            async for attempt in AsyncRetrying(
                retry=retry_if_exception_type(RateLimitError),
                stop=stop_after_attempt(5),
                wait=wait_exponential(multiplier=1, min=1, max=30),
                reraise=True,
            ):
                with attempt:
                    ex_order = await self._exchange.submit_order(
                        client_order_id=client_order_id,
                        symbol=symbol,
                        side=side.value,
                        order_type="market",
                        qty=qty,
                    )
                    order.exchange_order_id = ex_order.exchange_order_id
                    order.status = OrderStatus.SUBMITTED
                    order.submitted_at = datetime.now(timezone.utc)
                    order.retry_count = attempt.retry_state.attempt_number - 1
                    log.info(
                        "order_submitted",
                        order_id=str(order.id),
                        exchange_order_id=ex_order.exchange_order_id,
                    )

        except DuplicateOrderError:
            log.warning("exchange_duplicate_order", client_order_id=client_order_id)
            order.status = OrderStatus.SUBMITTED  # already on exchange

        except Exception as exc:
            order.status = OrderStatus.ERROR
            order.last_error = str(exc)[:512]
            log.error("order_submission_failed", error=str(exc), order_id=str(order.id))
            await self._session.commit()
            raise

        await self._process_fills(order)
        await self._session.commit()
        return order

    async def _process_fills(self, order: Order) -> None:
        if order.exchange_order_id is None:
            return

        ex_fills = await self._exchange.get_fills(order.exchange_order_id, order.symbol)
        if not ex_fills:
            return

        position = await self._get_or_create_position(order.strategy_id, order.symbol)
        total_qty = Decimal("0")
        total_notional = Decimal("0")

        existing_ids_result = await self._session.execute(
            select(Fill.exchange_fill_id).where(Fill.order_id == order.id)
        )
        existing_ids = {r[0] for r in existing_ids_result}

        for ef in ex_fills:
            if ef.exchange_fill_id in existing_ids:
                continue
            fill = Fill(
                order_id=order.id,
                exchange_fill_id=ef.exchange_fill_id,
                qty=ef.qty,
                price=ef.price,
                fee=ef.fee,
                fee_currency=ef.fee_currency,
                filled_at=ef.filled_at,
            )
            self._session.add(fill)
            position.apply_fill(order.side.value, ef.qty, ef.price)
            total_qty += ef.qty
            total_notional += ef.qty * ef.price
            log.info(
                "fill_recorded",
                order_id=str(order.id),
                qty=str(ef.qty),
                price=str(ef.price),
                fee=str(ef.fee),
            )

        order.filled_qty += total_qty
        if order.filled_qty >= order.requested_qty:
            order.status = OrderStatus.FILLED
            order.filled_at = datetime.now(timezone.utc)
        elif order.filled_qty > 0:
            order.status = OrderStatus.PARTIAL

        if total_qty > 0:
            order.avg_fill_price = total_notional / total_qty

    async def _get_or_create_position(
        self, strategy_id: str, symbol: str
    ) -> Position:
        result = await self._session.execute(
            select(Position).where(
                Position.strategy_id == strategy_id, Position.symbol == symbol
            )
        )
        pos = result.scalar_one_or_none()
        if pos is None:
            pos = Position(strategy_id=strategy_id, symbol=symbol)
            self._session.add(pos)
            await self._session.flush()
        return pos

    async def _realized_pnl_today(self, strategy_id: str) -> Decimal:
        from sqlalchemy import func, Date
        from trading.models.fill import Fill as FillModel
        from trading.models.order import Order as OrderModel

        today = datetime.now(timezone.utc).date()
        result = await self._session.execute(
            select(func.sum(FillModel.fee)).where(
                FillModel.order_id == OrderModel.id,
                OrderModel.strategy_id == strategy_id,
                func.date(FillModel.filled_at) == today,
            )
        )
        fees = result.scalar() or Decimal("0")

        pos_result = await self._session.execute(
            select(Position.realized_pnl).where(Position.strategy_id == strategy_id)
        )
        total_realized = sum(r[0] or Decimal("0") for r in pos_result)
        return total_realized - fees
