"""Bot entrypoint: runs the trading loop in paper or live mode."""

import asyncio
from decimal import Decimal

from trading.config import settings, TradingMode
from trading.db.session import AsyncSessionLocal
from trading.exchange.paper import PaperExchange
from trading.execution.engine import ExecutionEngine
from trading.execution.reconciliation import Reconciler
from trading.execution.risk import RiskManager
from trading.logging_config import configure_logging, get_logger
from trading.market_data.feed import MarketDataFeed
from trading.strategy.ma_crossover import MACrossoverStrategy

log = get_logger(__name__)

_POLL_INTERVAL = 60  # seconds


async def main() -> None:
    configure_logging()
    log.info(
        "bot_starting",
        mode=settings.trading_mode,
        symbol=settings.strategy_symbol,
        kill_switch=settings.kill_switch,
    )

    if settings.trading_mode == TradingMode.LIVE:
        from trading.exchange.binance import BinanceExchange
        exchange = BinanceExchange()
    else:
        exchange = PaperExchange(
            initial_balances={"USDT": Decimal("100000"), "BTC": Decimal("0")}
        )

    risk = RiskManager()
    strategy = MACrossoverStrategy(
        strategy_id="ma-crossover-v1",
        symbol=settings.strategy_symbol,
        fast_period=settings.strategy_fast_period,
        slow_period=settings.strategy_slow_period,
    )

    async with AsyncSessionLocal() as session:
        feed = MarketDataFeed(exchange)
        engine = ExecutionEngine(exchange=exchange, session=session, risk=risk, feed=feed)
        reconciler = Reconciler(exchange=exchange, session=session)

        log.info("bot_running")

        # Seed with some fake OHLCV history for demo purposes
        import pandas as pd
        import numpy as np

        while True:
            if settings.kill_switch:
                log.warning("kill_switch_active_halting")
                break

            try:
                price = await feed.get_ticker(settings.strategy_symbol)

                # In production, fetch real candles from the exchange.
                # Here we build a synthetic dataframe for the MA crossover demo.
                closes = [float(price)] * (settings.strategy_slow_period + 2)
                df = pd.DataFrame({
                    "open": closes, "high": closes, "low": closes,
                    "close": closes, "volume": [1.0] * len(closes)
                })

                signal = strategy.generate_signal(df, price)
                if signal:
                    session.add(signal)
                    await session.flush()
                    log.info(
                        "signal_generated",
                        direction=signal.direction,
                        price=str(price),
                    )
                    await engine.process_signal(signal)

                await reconciler.run(settings.strategy_symbol)

            except Exception as exc:
                log.error("loop_error", error=str(exc), exc_info=True)

            await asyncio.sleep(_POLL_INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
