"""Integration tests for the backtester."""

from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from trading.backtester.engine import Backtester
from trading.strategy.ma_crossover import MACrossoverStrategy


def _sine_wave_df(n: int = 200) -> pd.DataFrame:
    """Generates a sinusoidal price series that creates clear MA crossovers."""
    t = np.linspace(0, 4 * np.pi, n)
    closes = 30000 + 5000 * np.sin(t)
    return pd.DataFrame({
        "open": closes,
        "high": closes * 1.001,
        "low": closes * 0.999,
        "close": closes,
        "volume": np.ones(n) * 10,
    })


def test_backtest_produces_trades() -> None:
    strat = MACrossoverStrategy("bt-test", "BTC/USDT", fast_period=5, slow_period=20)
    bt = Backtester(strat, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
    df = _sine_wave_df(200)
    result = bt.run(df)
    assert len(result.trades) > 0


def test_backtest_equity_curve_length_matches_bars() -> None:
    strat = MACrossoverStrategy("bt-test", "BTC/USDT", fast_period=5, slow_period=20)
    bt = Backtester(strat, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
    df = _sine_wave_df(100)
    result = bt.run(df)
    assert len(result.equity_curve) == len(df) - strat.min_bars_required + 1


def test_backtest_fees_are_positive() -> None:
    strat = MACrossoverStrategy("bt-test", "BTC/USDT", fast_period=5, slow_period=20)
    bt = Backtester(strat, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
    df = _sine_wave_df(200)
    result = bt.run(df)
    assert result.total_fees > 0


def test_backtest_win_rate_between_0_and_1() -> None:
    strat = MACrossoverStrategy("bt-test", "BTC/USDT", fast_period=5, slow_period=20)
    bt = Backtester(strat, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
    df = _sine_wave_df(200)
    result = bt.run(df)
    assert 0.0 <= result.win_rate <= 1.0


def test_backtest_max_drawdown_non_negative() -> None:
    strat = MACrossoverStrategy("bt-test", "BTC/USDT", fast_period=5, slow_period=20)
    bt = Backtester(strat, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
    df = _sine_wave_df(200)
    result = bt.run(df)
    assert result.max_drawdown >= 0


def test_backtest_no_trades_on_flat_series() -> None:
    strat = MACrossoverStrategy("bt-test", "BTC/USDT", fast_period=5, slow_period=20)
    bt = Backtester(strat, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
    closes = [30000.0] * 100
    df = pd.DataFrame({
        "open": closes, "high": closes, "low": closes, "close": closes, "volume": [1.0] * 100
    })
    result = bt.run(df)
    assert len(result.trades) == 0
