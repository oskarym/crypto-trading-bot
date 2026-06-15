.PHONY: install lint typecheck test test-unit test-integration migrate up down clean

install:
	pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check src/ tests/
	ruff format --check src/ tests/

format:
	ruff format src/ tests/
	ruff check --fix src/ tests/

typecheck:
	mypy src/

test:
	pytest

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

migrate:
	alembic upgrade head

migrate-down:
	alembic downgrade -1

new-migration:
	alembic revision --autogenerate -m "$(MSG)"

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f bot

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
