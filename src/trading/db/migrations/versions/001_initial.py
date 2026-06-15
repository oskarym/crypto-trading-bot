"""Initial schema: orders, fills, positions, balances, signals.

Revision ID: 001
Revises:
Create Date: 2024-01-01 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("client_order_id", sa.String(64), nullable=False),
        sa.Column("exchange_order_id", sa.String(128), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("side", sa.Enum("buy", "sell", name="orderside"), nullable=False),
        sa.Column(
            "order_type", sa.Enum("market", "limit", name="ordertype"), nullable=False
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending", "submitted", "partial", "filled",
                "cancelled", "rejected", "error", name="orderstatus"
            ),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("requested_qty", sa.Numeric(28, 8), nullable=False),
        sa.Column("filled_qty", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("limit_price", sa.Numeric(28, 8), nullable=True),
        sa.Column("avg_fill_price", sa.Numeric(28, 8), nullable=True),
        sa.Column("strategy_id", sa.String(64), nullable=False),
        sa.Column("signal_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(512), nullable=True),
        sa.UniqueConstraint("client_order_id", name="uq_orders_client_order_id"),
    )
    op.create_index("ix_orders_client_order_id", "orders", ["client_order_id"])

    op.create_table(
        "fills",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id"),
            nullable=False,
        ),
        sa.Column("exchange_fill_id", sa.String(128), nullable=True, unique=True),
        sa.Column("qty", sa.Numeric(28, 8), nullable=False),
        sa.Column("price", sa.Numeric(28, 8), nullable=False),
        sa.Column("fee", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("fee_currency", sa.String(16), nullable=False, server_default="USDT"),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_fills_order_id", "fills", ["order_id"])

    op.create_table(
        "positions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("strategy_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("qty", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("avg_entry_price", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("realized_pnl", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("strategy_id", "symbol", name="uq_positions_strategy_symbol"),
    )

    op.create_table(
        "balances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("strategy_id", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(16), nullable=False),
        sa.Column("available", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("locked", sa.Numeric(28, 8), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("strategy_id", "currency", name="uq_balances_strategy_currency"),
    )

    op.create_table(
        "signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("strategy_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column(
            "direction",
            sa.Enum("long", "short", "flat", name="signaldirection"),
            nullable=False,
        ),
        sa.Column("strength", sa.Numeric(10, 4), nullable=False, server_default="1.0"),
        sa.Column("price_at_signal", sa.Numeric(28, 8), nullable=False),
        sa.Column("source", sa.String(64), nullable=False, server_default="strategy"),
        sa.Column("meta", sa.String(512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_signals_strategy_id", "signals", ["strategy_id"])


def downgrade() -> None:
    op.drop_table("signals")
    op.drop_table("balances")
    op.drop_table("positions")
    op.drop_table("fills")
    op.drop_table("orders")
    op.execute("DROP TYPE IF EXISTS signaldirection")
    op.execute("DROP TYPE IF EXISTS orderstatus")
    op.execute("DROP TYPE IF EXISTS ordertype")
    op.execute("DROP TYPE IF EXISTS orderside")
