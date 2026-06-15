"""Backtesting engine with fees, slippage, and realistic fill assumptions.

Iterates through a DataFrame of OHLCV bars chronologically.
On each bar the strategy is called with the history up to that bar.
Orders fill at the next bar's open with configurable slippage.
"""

from dataclasses import dataclass, field
from decimal import Decimal

import pandas as pd

from trading.logging_config import get_logger
from trading.models.signal import SignalDirection
from trading.strategy.base import BaseStrategy

log = get_logger(__name__)

_DEFAULT_FEE_RATE = Decimal("0.001")
_DEFAULT_SLIPPAGE = Decimal("0.0005")


@dataclass
class BacktestTrade:
    bar_index: int
    direction: str
    qty: Decimal
    entry_price: Decimal
    exit_price: Decimal | None = None
    pnl: Decimal = Decimal("0")
    fee_paid: Decimal = Decimal("0")


@dataclass
class BacktestResult:
    trades: list[BacktestTrade] = field(default_factory=list)
    equity_curve: list[Decimal] = field(default_factory=list)
    total_pnl: Decimal = Decimal("0")
    total_fees: Decimal = Decimal("0")
    max_drawdown: Decimal = Decimal("0")
    win_rate: float = 0.0
    sharpe_ratio: float = 0.0


class Backtester:
    """Single-instrument bar-by-bar backtester."""

    def __init__(
        self,
        strategy: BaseStrategy,
        initial_capital: Decimal = Decimal("10000"),
        order_size_usd: Decimal = Decimal("1000"),
        fee_rate: Decimal = _DEFAULT_FEE_RATE,
        slippage: Decimal = _DEFAULT_SLIPPAGE,
    ) -> None:
        self.strategy = strategy
        self.initial_capital = initial_capital
        self.order_size_usd = order_size_usd
        self.fee_rate = fee_rate
        self.slippage = slippage

    def run(self, df: pd.DataFrame) -> BacktestResult:
        """Run backtest on OHLCV DataFrame with columns: open, high, low, close, volume."""
        capital = self.initial_capital
        position_qty = Decimal("0")
        position_price = Decimal("0")
        result = BacktestResult()
        result.equity_curve.append(capital)
        peak = capital

        for i in range(self.strategy.min_bars_required, len(df)):
            history = df.iloc[:i]
            current_price = Decimal(str(df["close"].iloc[i - 1]))
            signal = self.strategy.generate_signal(history, current_price)

            if signal is None:
                result.equity_curve.append(capital)
                continue

            fill_price_raw = Decimal(str(df["open"].iloc[i]))
            direction = signal.direction

            # Close existing position first
            if position_qty != 0:
                close_slip = fill_price_raw * (
                    (1 - self.slippage) if position_qty > 0 else (1 + self.slippage)
                )
                pnl = (close_slip - position_price) * position_qty
                fee = abs(position_qty) * close_slip * self.fee_rate
                capital += pnl - fee
                result.total_pnl += pnl
                result.total_fees += fee

                # Record the completed trade
                if result.trades:
                    last = result.trades[-1]
                    last.exit_price = close_slip
                    last.pnl = pnl - fee
                    last.fee_paid += fee

                log.debug(
                    "backtest_close",
                    bar=i,
                    price=str(close_slip),
                    pnl=str(pnl),
                    fee=str(fee),
                )
                position_qty = Decimal("0")

            # Open new position
            if direction in (SignalDirection.LONG, SignalDirection.SHORT):
                slip_factor = (1 + self.slippage) if direction == SignalDirection.LONG else (1 - self.slippage)
                fill_price = fill_price_raw * Decimal(str(slip_factor))
                qty = (self.order_size_usd / fill_price).quantize(Decimal("0.00000001"))
                if direction == SignalDirection.SHORT:
                    qty = -qty

                fee = abs(qty) * fill_price * self.fee_rate
                capital -= fee
                position_qty = qty
                position_price = fill_price
                result.total_fees += fee

                trade = BacktestTrade(
                    bar_index=i,
                    direction=direction.value,
                    qty=qty,
                    entry_price=fill_price,
                    fee_paid=fee,
                )
                result.trades.append(trade)
                log.debug(
                    "backtest_open",
                    bar=i,
                    direction=direction,
                    qty=str(qty),
                    price=str(fill_price),
                )

            result.equity_curve.append(capital)
            drawdown = (peak - capital) / peak if peak > 0 else Decimal("0")
            if capital > peak:
                peak = capital
            if drawdown > result.max_drawdown:
                result.max_drawdown = drawdown

        # Close any open position at end
        if position_qty != 0 and len(df) > 0:
            last_price = Decimal(str(df["close"].iloc[-1]))
            pnl = (last_price - position_price) * position_qty
            capital += pnl
            result.total_pnl += pnl
            if result.trades:
                result.trades[-1].exit_price = last_price
                result.trades[-1].pnl = pnl

        winning = [t for t in result.trades if t.pnl > 0]
        result.win_rate = len(winning) / len(result.trades) if result.trades else 0.0

        # Simple Sharpe over equity changes
        if len(result.equity_curve) > 1:
            import numpy as np
            eq = [float(v) for v in result.equity_curve]
            rets = [(eq[i] - eq[i - 1]) / eq[i - 1] for i in range(1, len(eq)) if eq[i - 1] != 0]
            if rets:
                arr = np.array(rets)
                std = arr.std()
                result.sharpe_ratio = float(arr.mean() / std * (252**0.5)) if std > 0 else 0.0

        log.info(
            "backtest_complete",
            trades=len(result.trades),
            total_pnl=str(result.total_pnl),
            total_fees=str(result.total_fees),
            max_drawdown=str(result.max_drawdown),
            win_rate=f"{result.win_rate:.1%}",
            sharpe=f"{result.sharpe_ratio:.2f}",
        )
        return result
