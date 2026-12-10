.PHONY: setup test test-backend test-frontend lint build check-freeze tables api web

PYTHON ?= python3
ifeq ($(OS),Windows_NT)
VENV_PYTHON := .venv/Scripts/python.exe
else
VENV_PYTHON := .venv/bin/python
endif

# Python environment, backend package and frontend packages (pinned).
setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install -r backend/requirements.lock
	$(VENV_PYTHON) -m pip install --no-deps --no-build-isolation -e ./backend
	npm --prefix frontend ci --ignore-scripts --no-audit --no-fund

# Network-free tests.
test: test-backend test-frontend

test-backend:
	cd backend && ../$(VENV_PYTHON) -m pytest tests

test-frontend:
	npm --prefix frontend run test

lint:
	$(VENV_PYTHON) -m ruff check backend
	npm --prefix frontend run lint

build:
	npm --prefix frontend run build

# Verify that the pipeline, prompts, scoring code, guidelines and splits match results/rg/FREEZE.json.
check-freeze:
	cd backend && ../$(VENV_PYTHON) -m app.rg_eval check-freeze

# Regenerate every number and table in the paper into results/rg/paper-tables/ (no model, no network).
tables:
	$(VENV_PYTHON) -I scripts/paper_tables.py

# Local demo: run `make api` and `make web` in two terminals, then open http://127.0.0.1:5173/.
api:
	cd backend && ../$(VENV_PYTHON) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

web:
	npm --prefix frontend run dev
