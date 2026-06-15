"""Position model — running net exposure per symbol."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from trading.db.base import Base


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("strategy_id", "symbol", name="uq_positions_strategy_symbol"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)

    qty: Mapped[Decimal] = mapped_column(Numeric(28, 8), nullable=False, default=Decimal("0"))
    avg_entry_price: Mapped[Decimal] = mapped_column(
        Numeric(28, 8), nullable=False, default=Decimal("0")
    )
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(28, 8), nullable=False, default=Decimal("0")
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def unrealized_pnl(self, mark_price: Decimal) -> Decimal:
        if self.qty == 0:
            return Decimal("0")
        return (mark_price - self.avg_entry_price) * self.qty

    def notional(self, mark_price: Decimal) -> Decimal:
        return abs(self.qty) * mark_price

    def apply_fill(self, side: str, qty: Decimal, price: Decimal) -> None:
        """Update position state from a fill. side must be 'buy' or 'sell'."""
        if side == "buy":
            new_qty = self.qty + qty
            if new_qty != 0:
                self.avg_entry_price = (
                    self.avg_entry_price * self.qty + price * qty
                ) / new_qty
            self.qty = new_qty
        else:
            realized = (price - self.avg_entry_price) * min(qty, self.qty)
            self.realized_pnl += realized
            self.qty -= qty
            if self.qty <= 0:
                self.qty = Decimal("0")
                self.avg_entry_price = Decimal("0")
        self.updated_at = datetime.now(timezone.utc)
