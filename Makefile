# AI Atlas -- reproducibility targets.
#
# Exact order for a fresh clone:
#   make setup    (once)
#   make ingest   (Phase 1 + 2: load CSVs, build the RAG index)
#   make backend  (starts the API AND the daily news-refresh scheduler in-process)
#   make frontend (in a second terminal)
#
# Run `make help` to see this list at any time.

SHELL := /bin/bash
BACKEND_DIR := backend
FRONTEND_DIR := frontend
VENV := $(CURDIR)/$(BACKEND_DIR)/.venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: help setup venv env ingest build-index backend frontend eval news-refresh-now clean

help:
	@echo "AI Atlas -- available targets:"
	@echo "  make setup           Create venv, install backend deps, install frontend deps, copy .env files"
	@echo "  make ingest          Ingest data/atlas_dataset/*.csv into the DB, then build the RAG index"
	@echo "  make backend         Run the FastAPI app (also starts the daily news-refresh scheduler)"
	@echo "  make frontend        Run the Vite dev server"
	@echo "  make eval            Run the round-trip fidelity eval harness against /ask"
	@echo "  make news-refresh-now  Manually trigger one news-refresh pass for all companies"
	@echo "  make clean           Remove the venv, node_modules, __pycache__, and the local SQLite DB"

# --- One-time setup -------------------------------------------------------

venv:
	python3 -m venv $(VENV)

setup: venv env
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	cd $(FRONTEND_DIR) && npm install
	@echo ""
	@echo "Setup complete. Edit .env and frontend/.env if you have real API keys,"
	@echo "then run: make ingest"

env:
	@if [ ! -f .env ]; then cp .env.example .env; echo "Created .env from .env.example"; fi
	@if [ ! -f $(FRONTEND_DIR)/.env ]; then \
		cp $(FRONTEND_DIR)/.env.example $(FRONTEND_DIR)/.env; \
		echo "Created $(FRONTEND_DIR)/.env from $(FRONTEND_DIR)/.env.example"; \
	fi

# --- Data pipeline (Phase 1 + 2) ------------------------------------------
# Run in this exact order: ingest before build-index, since the index is
# built from rows the ingestion step writes to the DB.

ingest: build-db build-index

build-db:
	cd $(BACKEND_DIR) && $(PYTHON) -m scripts.ingest_dataset

build-index:
	cd $(BACKEND_DIR) && $(PYTHON) -m scripts.build_index

# --- Run ------------------------------------------------------------------
# DB tables are also created automatically on backend startup (init_db() in
# app/main.py) if they don't exist yet, so `make backend` alone is enough to
# get a schema -- `make ingest` is what actually populates + indexes it.

backend:
	cd $(BACKEND_DIR) && $(PYTHON) -m uvicorn app.main:app --reload --port 8000

frontend:
	cd $(FRONTEND_DIR) && npm run dev

# --- Extras -----------------------------------------------------------------

eval:
	cd $(BACKEND_DIR) && $(PYTHON) -m scripts.eval_harness

news-refresh-now:
	cd $(BACKEND_DIR) && $(PYTHON) -c "from app.jobs.scheduler import trigger_news_refresh_now; \
		import json; print(json.dumps(trigger_news_refresh_now(), indent=2, default=str))"

clean:
	rm -rf $(VENV) $(FRONTEND_DIR)/node_modules
	find . -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	rm -f $(BACKEND_DIR)/atlas.db
