"""Exchange-state reconciliation.

Periodically queries the exchange for the true state of open orders and
fills, then resolves any divergence from the local database.
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading.exchange.base import BaseExchange
from trading.logging_config import get_logger
from trading.models.fill import Fill
from trading.models.order import Order, OrderStatus
from trading.models.position import Position

log = get_logger(__name__)


class Reconciler:
    def __init__(self, exchange: BaseExchange, session: AsyncSession) -> None:
        self._exchange = exchange
        self._session = session

    async def reconcile_order(self, order: Order) -> None:
        """Sync a single order against exchange truth."""
        if order.exchange_order_id is None or order.is_terminal:
            return

        try:
            ex_order = await self._exchange.get_order(
                order.exchange_order_id, order.symbol
            )
        except Exception as exc:
            log.error("reconcile_get_order_failed", order_id=str(order.id), error=str(exc))
            return

        status_map = {
            "filled": OrderStatus.FILLED,
            "partial": OrderStatus.PARTIAL,
            "cancelled": OrderStatus.CANCELLED,
            "rejected": OrderStatus.REJECTED,
        }
        new_status = status_map.get(ex_order.status)
        if new_status and new_status != order.status:
            log.info(
                "reconcile_status_change",
                order_id=str(order.id),
                old=order.status,
                new=new_status,
            )
            order.status = new_status

        if ex_order.filled_qty != order.filled_qty:
            await self._sync_fills(order)

        if ex_order.avg_fill_price and order.avg_fill_price != ex_order.avg_fill_price:
            order.avg_fill_price = ex_order.avg_fill_price

        order.updated_at = datetime.now(timezone.utc)

    async def _sync_fills(self, order: Order) -> None:
        ex_fills = await self._exchange.get_fills(order.exchange_order_id or "", order.symbol)
        existing_ids_result = await self._session.execute(
            select(Fill.exchange_fill_id).where(Fill.order_id == order.id)
        )
        existing_ids = {row[0] for row in existing_ids_result}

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
            log.info(
                "reconcile_fill_synced",
                order_id=str(order.id),
                fill_id=ef.exchange_fill_id,
                qty=str(ef.qty),
                price=str(ef.price),
            )

        total_filled = sum(Decimal(str(f.qty)) for f in ex_fills)
        order.filled_qty = total_filled
        if total_filled >= order.requested_qty:
            order.status = OrderStatus.FILLED
            order.filled_at = datetime.now(timezone.utc)
        elif total_filled > 0:
            order.status = OrderStatus.PARTIAL

    async def reconcile_position(
        self, position: Position, mark_price: Decimal
    ) -> None:
        """Log exposure check; real reconciliation would compare against exchange positions."""
        notional = position.notional(mark_price)
        log.info(
            "position_snapshot",
            strategy_id=position.strategy_id,
            symbol=position.symbol,
            qty=str(position.qty),
            notional=str(notional),
            realized_pnl=str(position.realized_pnl),
        )

    async def run(self, symbol: str) -> None:
        """Reconcile all non-terminal orders for the given symbol."""
        result = await self._session.execute(
            select(Order).where(
                Order.symbol == symbol,
                Order.status.notin_(
                    [OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED]
                ),
                Order.exchange_order_id.isnot(None),
            )
        )
        orders = result.scalars().all()
        for order in orders:
            await self.reconcile_order(order)
        await self._session.commit()
        log.info("reconcile_complete", symbol=symbol, checked=len(orders))
