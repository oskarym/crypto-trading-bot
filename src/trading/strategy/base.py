"""Abstract base for all trading strategies."""

from abc import ABC, abstractmethod
from decimal import Decimal

import pandas as pd

from trading.models.signal import Signal


class BaseStrategy(ABC):
    """A strategy receives market data and emits signals.

    The execution engine is responsible for sizing orders.
    Strategies must not contain order or position management logic.
    """

    def __init__(self, strategy_id: str, symbol: str) -> None:
        self.strategy_id = strategy_id
        self.symbol = symbol

    @abstractmethod
    def generate_signal(self, df: pd.DataFrame, current_price: Decimal) -> Signal | None:
        """Return a Signal or None if no actionable opinion."""

    @property
    @abstractmethod
    def min_bars_required(self) -> int:
        """Minimum number of bars needed before signals are valid."""
