"""Simple moving-average crossover strategy.

Signal logic:
  - LONG  when fast MA crosses above slow MA
  - SHORT when fast MA crosses below slow MA  (if short selling enabled)
  - FLAT  when already aligned (no repeated signals in same direction)
"""

from decimal import Decimal

import pandas as pd

from trading.models.signal import Signal, SignalDirection
from trading.strategy.base import BaseStrategy


class MACrossoverStrategy(BaseStrategy):
    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        fast_period: int = 10,
        slow_period: int = 30,
        allow_short: bool = False,
    ) -> None:
        super().__init__(strategy_id, symbol)
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.allow_short = allow_short
        self._last_direction: SignalDirection | None = None

    @property
    def min_bars_required(self) -> int:
        return self.slow_period + 1

    def generate_signal(self, df: pd.DataFrame, current_price: Decimal) -> Signal | None:
        if len(df) < self.min_bars_required:
            return None

        closes = df["close"]
        fast = closes.rolling(self.fast_period).mean()
        slow = closes.rolling(self.slow_period).mean()

        prev_fast, prev_slow = fast.iloc[-2], slow.iloc[-2]
        curr_fast, curr_slow = fast.iloc[-1], slow.iloc[-1]

        if prev_fast <= prev_slow and curr_fast > curr_slow:
            direction = SignalDirection.LONG
        elif prev_fast >= prev_slow and curr_fast < curr_slow:
            direction = SignalDirection.SHORT if self.allow_short else SignalDirection.FLAT
        else:
            return None

        # Suppress duplicate consecutive signals in the same direction
        if direction == self._last_direction:
            return None

        self._last_direction = direction
        return Signal(
            strategy_id=self.strategy_id,
            symbol=self.symbol,
            direction=direction,
            price_at_signal=current_price,
            source="ma_crossover",
            meta=f"fast={float(curr_fast):.2f} slow={float(curr_slow):.2f}",
        )
