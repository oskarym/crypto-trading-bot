# python-crypto-trading-bot

A production-structured cryptocurrency trading bot written in Python 3.12.

Supports **backtesting**, **paper trading**, and **live execution** without any changes to strategy logic.  
Every signal, decision, order, fill, retry, and exception is persisted and auditable.

---

## Architecture

```mermaid
graph TD
    A[Market Data Feed] -->|OHLCV + Ticker| B[Strategy Engine]
    B -->|Signal| C[Execution Engine]
    C -->|Pre-trade check| D[Risk Manager]
    D -->|Approved + sized qty| C
    C -->|Submit idempotent order| E{Exchange Adapter}
    E -->|Paper| F[Paper Exchange Simulator]
    E -->|Live| G[Binance REST API]
    C -->|Persist| H[(PostgreSQL)]
    I[Reconciler] -->|Poll open orders| E
    I -->|Sync fills + status| H
    J[Backtester] -->|Historical OHLCV| B
    J -->|Fill simulation| K[BacktestResult]
```

### Directory layout

```
src/trading/
├── config.py              # Pydantic-settings env config
├── logging_config.py      # Structured JSON logging (structlog)
├── __main__.py            # Bot entrypoint
│
├── models/                # SQLAlchemy ORM models
│   ├── order.py           # Order with status FSM
│   ├── fill.py            # Individual fills (partial fill support)
│   ├── position.py        # Running net position per symbol
│   ├── balance.py         # Balance snapshots
│   └── signal.py          # Every signal persisted
│
├── db/
│   ├── base.py            # DeclarativeBase
│   ├── session.py         # Async session factory
│   └── migrations/        # Alembic async migrations
│
├── exchange/
│   ├── base.py            # BaseExchange abstract interface
│   ├── paper.py           # Paper trading simulator
│   └── binance.py         # Binance REST adapter
│
├── market_data/
│   └── feed.py            # Ticker fetch + staleness detection
│
├── strategy/
│   ├── base.py            # BaseStrategy abstract
│   ├── ma_crossover.py    # MA crossover (fast/slow SMA)
│   └── ml_signal.py       # Abstract ML signal interface
│
├── execution/
│   ├── engine.py          # ExecutionEngine — single code path
│   ├── risk.py            # RiskManager pre-trade checks
│   └── reconciliation.py  # Exchange state reconciliation
│
└── backtester/
    └── engine.py          # Bar-by-bar backtester with fees + slippage
```

---

## Safety controls

| Control | Where enforced |
|---|---|
| Kill switch | `RiskManager.check_kill_switch()` — checked on every signal |
| Daily loss limit | `RiskManager.check_daily_loss()` |
| Max position size | `RiskManager.check_position_limit()` |
| Max order size (hard cap) | `RiskManager.check_order_size()` — qty adjusted, not rejected |
| Stale market data detection | `MarketDataFeed.is_stale()` — blocks order if data is too old |
| Idempotent order submission | `client_order_id` unique constraint in DB + exchange |
| Duplicate-order prevention | DB check before exchange call; `DuplicateOrderError` handled |
| Partial-fill handling | `Fill` table + `Order.filled_qty` updated per fill |
| Retry with exponential backoff | `tenacity.AsyncRetrying` on `RateLimitError` |
| Exchange reconciliation | `Reconciler.run()` syncs open orders after every loop tick |
| Paper ↔ live parity | Both modes go through `ExecutionEngine` — no forking |
| Full audit trail | Every signal, order, fill, retry, error persisted to PostgreSQL |

---

## Setup

### Prerequisites

- Python 3.12+
- Docker & Docker Compose (for PostgreSQL)
- `make`

### Quickstart

```bash
# 1. Clone
git clone https://github.com/your-org/python-crypto-trading-bot
cd python-crypto-trading-bot

# 2. Create env file
cp .env.example .env
# Edit .env — set TRADING_MODE=paper to stay safe

# 3. Install dependencies
make install

# 4. Start PostgreSQL
make up

# 5. Run migrations
make migrate

# 6. Run tests
make test

# 7. Start the bot (paper mode)
python -m trading
```

### Docker (full stack)

```bash
docker compose up --build
```

This starts PostgreSQL, runs migrations, then starts the bot.

---

## Commands

| Command | Description |
|---|---|
| `make install` | Install all dev dependencies + pre-commit hooks |
| `make lint` | Ruff lint + format check |
| `make format` | Auto-fix lint + format |
| `make typecheck` | mypy strict type checking |
| `make test` | All tests with coverage |
| `make test-unit` | Unit tests only |
| `make test-integration` | Integration tests only |
| `make migrate` | Apply all pending migrations |
| `make new-migration MSG="add col"` | Generate a new Alembic migration |
| `make up` | Start Docker services |
| `make down` | Stop Docker services |
| `make logs` | Tail bot logs |

---

## Configuration

All configuration is via environment variables (see `.env.example`).

| Variable | Default | Description |
|---|---|---|
| `TRADING_MODE` | `paper` | `paper` / `live` / `backtest` |
| `KILL_SWITCH` | `0` | Set to `1` to halt all trading immediately |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async PostgreSQL URL |
| `EXCHANGE_API_KEY` | — | Required in live mode |
| `EXCHANGE_API_SECRET` | — | Required in live mode |
| `MAX_POSITION_USD` | `10000` | Hard cap on total position exposure |
| `MAX_ORDER_USD` | `2000` | Hard cap per order |
| `MAX_DAILY_LOSS_USD` | `500` | Halt trading if daily loss exceeds this |
| `STRATEGY_SYMBOL` | `BTC/USDT` | Trading pair |
| `STRATEGY_FAST_PERIOD` | `10` | Fast MA period |
| `STRATEGY_SLOW_PERIOD` | `30` | Slow MA period |
| `STALE_DATA_SECONDS` | `120` | Max age of market data before blocking orders |
| `LOG_LEVEL` | `INFO` | Log level |
| `LOG_FORMAT` | `json` | `json` or `console` |

---

## Adding a new strategy

1. Subclass `BaseStrategy` in `src/trading/strategy/`
2. Implement `generate_signal(df, current_price) -> Signal | None`
3. Set `min_bars_required`
4. Pass the strategy instance to `ExecutionEngine.process_signal()`

No changes to the execution or risk layer required.

---

## Adding a new exchange

1. Subclass `BaseExchange` in `src/trading/exchange/`
2. Implement all abstract methods
3. Pass the adapter to `ExecutionEngine`

---

## Running a backtest

```python
import pandas as pd
from trading.backtester.engine import Backtester
from trading.strategy.ma_crossover import MACrossoverStrategy
from decimal import Decimal

df = pd.read_csv("btc_hourly.csv", index_col="open_time", parse_dates=True)
strategy = MACrossoverStrategy("bt", "BTC/USDT", fast_period=10, slow_period=30)
bt = Backtester(strategy, initial_capital=Decimal("10000"), order_size_usd=Decimal("1000"))
result = bt.run(df)
print(f"PnL: {result.total_pnl}  Fees: {result.total_fees}  Win rate: {result.win_rate:.1%}  Sharpe: {result.sharpe_ratio:.2f}")
```

---

## Emergency kill switch

```bash
# Immediately halt all new orders without restarting:
export KILL_SWITCH=1

# Or in .env:
KILL_SWITCH=1
```

The kill switch is checked on every signal before any exchange call.

---

## License

MIT
