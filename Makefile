VENV_NAME := venv
VENV_DIR := $(VENV_NAME)
PYTHON := $(VENV_DIR)/bin/python
PIP := $(VENV_DIR)/bin/pip
TOX := $(VENV_DIR)/bin/tox
PRE_COMMIT := $(VENV_DIR)/bin/pre-commit
ANTIPASTA := $(VENV_DIR)/bin/antipasta
RUFF := $(VENV_DIR)/bin/ruff
MYPY := $(VENV_DIR)/bin/mypy
PYTEST := $(VENV_DIR)/bin/pytest
REPORT_PATH ?= src/antipasta
REPORT_OUTPUT ?= antipasta-report.html
DEV_CONSTRAINTS ?= constraints/development.txt
REPORT_ARGS ?=

.PHONY: install-browser test-browser install-hooks help venv install install-dev install-prod format lint type-check test test-fast test-fast-clean test-cov check check-ci check-all check-dashboard clean clean-venv clean-cov clean-tox build build-check release-dry-run report report-html report-json report-by-module self-check metrics

help:  ## Show this help message
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-15s %s\n", $$1, $$2}'

venv:  ## Create virtual environment if it doesn't exist
	@if [ ! -d "$(VENV_DIR)" ]; then \
		echo "Creating virtual environment..."; \
		python -m venv $(VENV_DIR); \
		$(PIP) install --upgrade pip setuptools wheel; \
	else \
		echo "Virtual environment already exists at $(VENV_DIR)"; \
	fi

install: venv  ## Install the package in development mode
	$(PIP) install -e .

install-dev: venv  ## Install the package in development mode with all dev dependencies
	$(PIP) install -c "$(DEV_CONSTRAINTS)" -e ".[dev]"

install-prod: venv  ## Install the package in production mode
	$(PIP) install .

format: install-dev  ## Format code with ruff
	$(RUFF) format src/antipasta tests scripts
	$(RUFF) check --fix src/antipasta tests scripts

lint: install-dev  ## Run formatting and linting checks with ruff
	$(RUFF) format --check src/antipasta tests scripts
	$(RUFF) check --no-fix src/antipasta tests scripts

type-check: install-dev  ## Run type checking with mypy
	$(MYPY) src/antipasta tests scripts

test: install-dev  ## Run tests with pytest
	$(PYTEST) --no-cov

test-fast: install-dev  ## Run targeted tests with pytest-testmon
	@mkdir -p .cache
	TESTMON_DATAFILE=.cache/testmon.sqlite $(PYTEST) --testmon

test-fast-clean:  ## Remove cached testmon data to force a full run
	rm -f .cache/testmon.sqlite .cache/testmon.sqlite-shm .cache/testmon.sqlite-wal .testmondata*

# Keep coverage's temporary files contained and preserve pytest's exit status
# through cleanup. Shared by the standalone coverage and dashboard workflows.
define run_coverage
@rm -rf .coverage htmlcov
@mkdir -p .coverage
@trap 'status=$$?; mv .coverage/.coverage .coverage.tmp 2>/dev/null; rm -rf .coverage; mv .coverage.tmp .coverage 2>/dev/null || true; exit $$status' EXIT; \
trap 'exit 130' INT; trap 'exit 143' TERM; \
$(PYTEST) --cov=src/antipasta --cov-branch --cov-report=term-missing --cov-report=html -p no:cacheprovider
endef

test-cov: install-dev  ## Run tests with coverage report
	$(run_coverage)

check: lint type-check test  ## Run all quality checks (lint, type-check, test)

check-ci: install-dev  ## Run CI parity checks in isolated tox environments
	$(TOX) run

# One recipe keeps these steps ordered even under make -j. Development tools
# are installed once with install-dev, not on each local hook invocation.
check-dashboard:  ## Check code and coverage, then refresh the HTML dashboard (requires install-dev)
	$(RUFF) format --check src/antipasta tests scripts
	$(RUFF) check --no-fix src/antipasta tests scripts
	$(MYPY) src/antipasta tests scripts
	$(run_coverage)
	$(ANTIPASTA) "$(REPORT_PATH)" --html -o "$(REPORT_OUTPUT)" $(REPORT_ARGS)
	@echo "Dashboard updated: $(REPORT_OUTPUT)"

# Antipasta self-report targets (reporting only; thresholds never fail the build)

report: install  ## Report antipasta's own metrics for src/antipasta as a terminal table
	$(ANTIPASTA) src/antipasta

report-html: install  ## Write the HTML dashboard (REPORT_PATH, REPORT_OUTPUT, REPORT_ARGS override defaults)
	$(ANTIPASTA) "$(REPORT_PATH)" --html -o "$(REPORT_OUTPUT)" $(REPORT_ARGS)

report-json: install  ## Print the JSON snapshot for src/antipasta
	@$(ANTIPASTA) src/antipasta --json

report-by-module: install  ## Report src/antipasta grouped by Python module
	$(ANTIPASTA) src/antipasta --by module

self-check: report  ## Alias for report

metrics: report  ## Alias for report (older name)

install-hooks: install-dev  ## Install pre-commit hooks
	$(PRE_COMMIT) install

check-all: check  ## Run all checks (lint, type-check, test), then the report
	@$(ANTIPASTA) src/antipasta --quiet

clean:  ## Clean up build artifacts and cache files
	rm -rf build dist *.egg-info
	rm -rf .pytest_cache .mypy_cache .ruff_cache
	rm -rf htmlcov coverage.xml
	rm -rf .coverage
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete

clean-venv:  ## Remove virtual environment
	rm -rf $(VENV_DIR)

clean-cov:  ## Clean up coverage files
	rm -rf .coverage htmlcov

clean-tox:  ## Remove tox-managed virtual environments
	rm -rf .tox

# Build targets

build: clean venv  ## Build distribution packages
	$(PYTHON) -m pip install --upgrade build
	$(PYTHON) -m build

build-check: build  ## Build and validate distribution packages
	$(PYTHON) -m pip install --upgrade check-wheel-contents
	$(VENV_DIR)/bin/check-wheel-contents dist/*.whl

release-dry-run: build-check  ## Build and show distribution packages without uploading
	@echo "Files that will be uploaded:"
	@ls -la dist/

install-browser:  ## Install the optional isolated headless browser for dashboard tests
	$(PIP) install -c "$(DEV_CONSTRAINTS)" -e ".[dev,browser]"
	$(PYTHON) -m playwright install --only-shell chromium

test-browser:  ## Run browser integration tests (run install-browser once first)
	$(PYTEST) --run-browser -m browser --no-cov
