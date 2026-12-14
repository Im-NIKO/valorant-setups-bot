.DEFAULT_GOAL := help
.PHONY: help install lint fmt typecheck test check run build up down logs backup

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies and git hooks
	uv sync
	uv run pre-commit install || true

lint: ## Ruff lint + format check
	uv run ruff check src tests
	uv run ruff format --check src tests

fmt: ## Auto-format and fix
	uv run ruff format src tests
	uv run ruff check --fix src tests

typecheck: ## mypy --strict
	uv run mypy

test: ## Tests with coverage
	uv run pytest

check: lint typecheck test ## Everything CI runs

run: ## Run locally (reads .env)
	LOG_FORMAT=text uv run python -m setups_bot

build: ## Build the Docker image
	docker compose build

up: ## Start in background and wait until healthy
	docker compose up -d --wait

down: ## Stop
	docker compose down

logs: ## Follow logs
	docker compose logs -f --tail=100

backup: ## Copy the SQLite DB out of the volume
	docker compose cp bot:/app/data/setups.db ./setups-$$(date +%F).db
