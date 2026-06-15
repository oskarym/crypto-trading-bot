"""Abstract ML signal interface.

Concrete implementations should override `predict` with a trained model.
The interface deliberately avoids inventing a profitable model — it only
defines the contract so the execution engine can treat ML signals the same
as any other strategy signal.
"""

from abc import abstractmethod
from decimal import Decimal

import numpy as np
import pandas as pd

from trading.models.signal import Signal, SignalDirection
from trading.strategy.base import BaseStrategy


class MLSignalStrategy(BaseStrategy):
    """Base class for ML-backed signal generators.

    Subclasses implement `predict` to return a probability in [0, 1] where:
      > threshold_long  → LONG
      < threshold_short → SHORT
      else              → no signal
    """

    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        threshold_long: float = 0.6,
        threshold_short: float = 0.4,
    ) -> None:
        super().__init__(strategy_id, symbol)
        self.threshold_long = threshold_long
        self.threshold_short = threshold_short

    @property
    def min_bars_required(self) -> int:
        return 50

    @abstractmethod
    def predict(self, features: np.ndarray) -> float:
        """Return a directional probability in [0, 1]."""

    def extract_features(self, df: pd.DataFrame) -> np.ndarray:
        """Override to build the feature matrix your model expects."""
        closes = df["close"].values.astype(float)
        returns = np.diff(closes) / closes[:-1]
        return returns[-self.min_bars_required:].reshape(1, -1)

    def generate_signal(self, df: pd.DataFrame, current_price: Decimal) -> Signal | None:
        if len(df) < self.min_bars_required:
            return None

        features = self.extract_features(df)
        prob = self.predict(features)

        if prob > self.threshold_long:
            direction = SignalDirection.LONG
        elif prob < self.threshold_short:
            direction = SignalDirection.SHORT
        else:
            return None

        return Signal(
            strategy_id=self.strategy_id,
            symbol=self.symbol,
            direction=direction,
            strength=Decimal(str(round(abs(prob - 0.5) * 2, 4))),
            price_at_signal=current_price,
            source="ml_signal",
            meta=f"prob={prob:.4f}",
        )
