"""Pre-trade risk checks.

All checks are stateless relative to the database — they operate on values
passed in. The engine is responsible for fetching current state.
"""

from dataclasses import dataclass
from decimal import Decimal

from trading.config import settings
from trading.logging_config import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reason: str
    adjusted_qty: Decimal | None = None


class RiskManager:
    """Enforces position limits, order size caps, and daily loss limits."""

    def __init__(
        self,
        max_position_usd: float | None = None,
        max_order_usd: float | None = None,
        max_daily_loss_usd: float | None = None,
        position_limit_pct: float | None = None,
    ) -> None:
        self.max_position_usd = Decimal(
            str(max_position_usd if max_position_usd is not None else settings.max_position_usd)
        )
        self.max_order_usd = Decimal(
            str(max_order_usd if max_order_usd is not None else settings.max_order_usd)
        )
        self.max_daily_loss_usd = Decimal(
            str(max_daily_loss_usd if max_daily_loss_usd is not None else settings.max_daily_loss_usd)
        )
        self.position_limit_pct = Decimal(
            str(position_limit_pct if position_limit_pct is not None else settings.position_limit_pct)
        )

    def check_kill_switch(self) -> RiskDecision:
        if settings.kill_switch:
            return RiskDecision(approved=False, reason="KILL_SWITCH active")
        return RiskDecision(approved=True, reason="ok")

    def check_order_size(
        self, qty: Decimal, price: Decimal
    ) -> RiskDecision:
        notional = qty * price
        if notional > self.max_order_usd:
            capped_qty = (self.max_order_usd / price).quantize(Decimal("0.00000001"))
            log.warning(
                "order_size_capped",
                requested=str(notional),
                cap=str(self.max_order_usd),
                adjusted_qty=str(capped_qty),
            )
            return RiskDecision(
                approved=True,
                reason=f"qty capped to max_order_usd={self.max_order_usd}",
                adjusted_qty=capped_qty,
            )
        return RiskDecision(approved=True, reason="ok", adjusted_qty=qty)

    def check_position_limit(
        self,
        current_position_usd: Decimal,
        order_notional: Decimal,
    ) -> RiskDecision:
        new_exposure = current_position_usd + order_notional
        if new_exposure > self.max_position_usd:
            return RiskDecision(
                approved=False,
                reason=f"position limit exceeded: {new_exposure} > {self.max_position_usd}",
            )
        return RiskDecision(approved=True, reason="ok")

    def check_daily_loss(self, realized_pnl_today: Decimal) -> RiskDecision:
        if realized_pnl_today < -self.max_daily_loss_usd:
            return RiskDecision(
                approved=False,
                reason=f"daily loss limit hit: {realized_pnl_today}",
            )
        return RiskDecision(approved=True, reason="ok")

    def evaluate(
        self,
        qty: Decimal,
        price: Decimal,
        current_position_usd: Decimal,
        realized_pnl_today: Decimal,
    ) -> RiskDecision:
        for check in [
            self.check_kill_switch(),
            self.check_daily_loss(realized_pnl_today),
        ]:
            if not check.approved:
                log.warning("risk_check_failed", reason=check.reason)
                return check

        size_decision = self.check_order_size(qty, price)
        adjusted_qty = size_decision.adjusted_qty or qty

        pos_decision = self.check_position_limit(
            current_position_usd, adjusted_qty * price
        )
        if not pos_decision.approved:
            log.warning("risk_check_failed", reason=pos_decision.reason)
            return pos_decision

        return RiskDecision(approved=True, reason="ok", adjusted_qty=adjusted_qty)
