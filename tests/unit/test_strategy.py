"""Unit tests for MA crossover strategy."""

from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from trading.models.signal import SignalDirection
from trading.strategy.ma_crossover import MACrossoverStrategy


def _make_df(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"close": closes, "open": closes, "high": closes, "low": closes, "volume": [1.0] * len(closes)})


def test_no_signal_insufficient_bars() -> None:
    strat = MACrossoverStrategy("s", "BTC/USDT", fast_period=5, slow_period=10)
    df = _make_df([100.0] * 9)
    signal = strat.generate_signal(df, Decimal("100"))
    assert signal is None


def test_bullish_crossover() -> None:
    strat = MACrossoverStrategy("s", "BTC/USDT", fast_period=3, slow_period=5)
    # Downtrend then uptrend
    closes = [10, 9, 8, 7, 6, 7, 8, 9, 10, 11, 12]
    df = _make_df(closes)
    signal = strat.generate_signal(df, Decimal("12"))
    assert signal is not None
    assert signal.direction == SignalDirection.LONG


def test_bearish_crossover_no_short_by_default() -> None:
    strat = MACrossoverStrategy("s", "BTC/USDT", fast_period=3, slow_period=5, allow_short=False)
    closes = [12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2]
    df = _make_df(closes)
    signal = strat.generate_signal(df, Decimal("2"))
    assert signal is None or signal.direction == SignalDirection.FLAT


def test_bearish_crossover_with_short_enabled() -> None:
    strat = MACrossoverStrategy("s", "BTC/USDT", fast_period=3, slow_period=5, allow_short=True)
    closes = [12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2]
    df = _make_df(closes)
    signal = strat.generate_signal(df, Decimal("2"))
    assert signal is not None
    assert signal.direction == SignalDirection.SHORT


def test_no_repeated_signals_same_direction() -> None:
    strat = MACrossoverStrategy("s", "BTC/USDT", fast_period=3, slow_period=5)
    closes = [10, 9, 8, 7, 6, 7, 8, 9, 10, 11, 12]
    df = _make_df(closes)
    sig1 = strat.generate_signal(df, Decimal("12"))
    sig2 = strat.generate_signal(df, Decimal("12"))
    assert sig1 is not None
    assert sig2 is None  # duplicate suppressed
