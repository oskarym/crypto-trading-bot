"""Unit tests for RiskManager."""

from decimal import Decimal
from unittest.mock import patch

import pytest

from trading.execution.risk import RiskManager


@pytest.fixture()
def risk() -> RiskManager:
    return RiskManager(
        max_position_usd=10_000,
        max_order_usd=2_000,
        max_daily_loss_usd=500,
        position_limit_pct=0.10,
    )


def test_kill_switch_blocks(risk: RiskManager) -> None:
    with patch("trading.execution.risk.settings") as mock_settings:
        mock_settings.kill_switch = True
        decision = risk.check_kill_switch()
    assert not decision.approved
    assert "KILL_SWITCH" in decision.reason


def test_order_within_limits(risk: RiskManager) -> None:
    decision = risk.check_order_size(Decimal("0.05"), Decimal("30000"))
    # 0.05 * 30000 = 1500 < 2000
    assert decision.approved
    assert decision.adjusted_qty == Decimal("0.05")


def test_order_exceeds_cap_is_adjusted(risk: RiskManager) -> None:
    decision = risk.check_order_size(Decimal("1"), Decimal("30000"))
    # 1 * 30000 = 30000 > 2000 — should be capped
    assert decision.approved
    assert decision.adjusted_qty is not None
    assert decision.adjusted_qty * Decimal("30000") <= Decimal("2000.1")


def test_position_limit_blocks(risk: RiskManager) -> None:
    decision = risk.check_position_limit(
        current_position_usd=Decimal("9900"),
        order_notional=Decimal("200"),
    )
    assert not decision.approved


def test_position_limit_allows(risk: RiskManager) -> None:
    decision = risk.check_position_limit(
        current_position_usd=Decimal("1000"),
        order_notional=Decimal("500"),
    )
    assert decision.approved


def test_daily_loss_blocks(risk: RiskManager) -> None:
    decision = risk.check_daily_loss(Decimal("-600"))
    assert not decision.approved


def test_daily_loss_allows(risk: RiskManager) -> None:
    decision = risk.check_daily_loss(Decimal("-100"))
    assert decision.approved


def test_evaluate_full_pipeline(risk: RiskManager) -> None:
    with patch("trading.execution.risk.settings") as mock_settings:
        mock_settings.kill_switch = False
        decision = risk.evaluate(
            qty=Decimal("0.05"),
            price=Decimal("30000"),
            current_position_usd=Decimal("0"),
            realized_pnl_today=Decimal("0"),
        )
    assert decision.approved
