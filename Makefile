# Telegram Fleet - Development Commands
# Usage: make <target>

.PHONY: help test lint format typecheck install clean validate-schedule validate-config

# Default target
help:
	@echo "Telegram Fleet - Available Commands:"
	@echo ""
	@echo "  make install      Install dev dependencies (ruff, mypy, pytest)"
	@echo "  make test         Run all tests with pytest"
	@echo "  make lint         Run ruff linter"
	@echo "  make format       Format code with ruff"
	@echo "  make typecheck    Run mypy type checking"
	@echo "  make check        Run lint + typecheck + test"
	@echo "  make validate-schedule  Check schedule snapshot against master config"
	@echo "  make validate-config    Check master config without Telegram connections"
	@echo "  make clean        Remove cache files"
	@echo ""
	@echo "  make run-4am      Run 4am job locally"
	@echo "  make run-8am      Run 8am job locally"
	@echo "  make run-info     Run info_bot job locally"
	@echo "  make run-report   Generate like report locally"
	@echo "  make run-report-tg  Generate & send report to Telegram"
	@echo "  make summary      Show daily likes summary"
	@echo "  make show-uid UID=1852353345  Show history for a UID"

# Install dev dependencies
install:
	pip install -e ".[dev]" --quiet

# Run tests
test:
	python -m pytest tests/ -v --tb=short

# Lint with ruff
lint:
	ruff check src/ tests/

# Format with ruff
format:
	ruff format src/ tests/
	ruff check --fix src/ tests/

# Type check with mypy
typecheck:
	mypy src/

# Validate cron reference snapshot and job names (does not contact cron-job.org)
validate-schedule:
	python -m src.utils.schedule_validation

# Read-only fleet configuration validation
validate-config:
	python -m src.utils.config_validation

# Full check pipeline
check: lint typecheck test

# Clean cache files
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .pytest_cache .mypy_cache .ruff_cache 2>/dev/null || true

# Fleet job shortcuts
run-4am:
	python main.py --time 4am

run-4am-only:
	python main.py --time 4amOnly

run-8am:
	python main.py --time 8am

run-8am-like:
	python main.py --time 8amLike

run-private:
	python main.py --time privateGroup

run-info:
	python main.py --time info_bot

run-info-yogesh:
	python main.py --time info_bot_yogesh

run-10limit:
	python main.py --time 10Limit

run-multi:
	python main.py --time MultipleLikes

run-bonus:
	python main.py --time dailyBonus

# Report commands
run-report:
	python main.py --report

run-report-tg:
	python main.py --report --telegram

run-report-force:
	python main.py --report --telegram --force

# Summary commands
summary:
	python main.py --summary

summary-date:
	@read -p "Date (YYYY-MM-DD): " date; python main.py --summary "$$date"

# Show UID history
show-uid:
	@if [ -z "$(UID)" ]; then echo "Usage: make show-uid UID=1852353345"; exit 1; fi
	python main.py --show $(UID)

# Send single /level query
send-uid:
	@if [ -z "$(UID)" ]; then echo "Usage: make send-uid UID=1852353345"; exit 1; fi
	python main.py --send $(UID)
