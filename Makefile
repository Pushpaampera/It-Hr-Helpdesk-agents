# Ampera HelpDesk: short commands for everyday jobs. Run `make` (or `make help`) to see them.
#
# A shortcut only: every command below just runs the normal ones (poetry / npm / scripts), which
# still work on their own (README.md, HANDOFF.md). Local only: no Docker, no CI, no sudo.
# Commands that wipe data ask first; add YES=1 to skip the question (e.g. `make reset-demo YES=1`).

SHELL := /bin/bash
.DEFAULT_GOAL := help

BACKEND  := backend
FRONTEND := frontend
API_PORT ?= 8000
WEB_PORT ?= 5173

# Asks "Type yes to continue" unless YES=1. Keep messages free of commas (make splits on them).
define confirm
	@if [ "$(YES)" != "1" ]; then \
	  printf '\n  %s\n  Type yes to continue: ' "$(1)"; read -r answer; \
	  if [ "$$answer" != "yes" ]; then echo "  Cancelled. Nothing was changed."; exit 1; fi; \
	fi
endef

# Stops with a clear message if something already listens on the port.
define port_free
	@if (exec 3<>/dev/tcp/127.0.0.1/$(1)) 2>/dev/null; then \
	  echo "  Port $(1) is already in use ($(2) may already be running in another terminal)."; \
	  echo "  Stop it first or pick another port: make dev API_PORT=8010 WEB_PORT=5180"; exit 1; \
	fi
endef

.PHONY: help setup dev backend frontend migrate db-backup reset-demo check test eval backup

help: ## Show these commands
	@echo ""
	@echo "  Ampera HelpDesk: make <command>"
	@echo ""
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  \033[1m%-12s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Ports: API_PORT=$(API_PORT) WEB_PORT=$(WEB_PORT) (change with e.g. make dev API_PORT=8010 WEB_PORT=5180)"
	@echo ""

setup: ## Install everything (backend with Poetry and frontend with npm)
	cd $(BACKEND) && poetry install
	cd $(FRONTEND) && npm install
	@echo "  Done. Next: make migrate and then make dev"

dev: ## Start backend and frontend together (Ctrl+C stops both)
	$(call port_free,$(API_PORT),the backend)
	$(call port_free,$(WEB_PORT),the frontend)
	@echo "  Backend  http://localhost:$(API_PORT)   Frontend  http://localhost:$(WEB_PORT)"
	@echo "  Press Ctrl+C to stop both."
	@# Each server runs in its own process group (setsid), so Ctrl+C, or one of them stopping,
	@# ends both servers and everything they started; nothing is left running. Their keyboard
	@# input is /dev/null, so a server can never be paused waiting on the terminal.
	@bash -c ' \
	  (cd $(BACKEND) && APP_PORT=$(API_PORT) exec setsid poetry run dev </dev/null) & api=$$!; \
	  (cd $(FRONTEND) && BACKEND_PORT=$(API_PORT) exec setsid npm run dev -- --port $(WEB_PORT) --strictPort </dev/null) & web=$$!; \
	  trap "kill -TERM -- -$$api -$$web 2>/dev/null; wait; echo; echo \"  Both servers stopped.\"" EXIT; \
	  trap "exit 0" INT TERM; \
	  wait -n; echo "  One server stopped; stopping the other."'

backend: ## Start only the backend
	$(call port_free,$(API_PORT),the backend)
	cd $(BACKEND) && APP_PORT=$(API_PORT) poetry run dev

frontend: ## Start only the frontend
	$(call port_free,$(WEB_PORT),the frontend)
	cd $(FRONTEND) && BACKEND_PORT=$(API_PORT) npm run dev -- --port $(WEB_PORT) --strictPort

db-backup: ## Back up the database to backups/db-<date>.dump
	@mkdir -p backups
	@out="backups/db-$$(date +%Y%m%d-%H%M%S).dump"; \
	conn="$$(cd $(BACKEND) && poetry run python -c 'from app.db import psycopg_conninfo; print(psycopg_conninfo())')" \
	  || { echo "  Couldn't read the database settings (.env)."; exit 1; }; \
	pg_dump -Fc -d "$$conn" -f "$$out" && echo "  Database backed up to $$out" \
	  || { rm -f "$$out"; echo "  Backup failed. Nothing else was done."; exit 1; }

migrate: db-backup ## Apply new database migrations (backs up the database first)
	cd $(BACKEND) && poetry run migrate

reset-demo: ## Put the demo data back (removes everything created while testing)
	$(call confirm,This replaces all chats / tickets / requests / notifications with the demo set.)
	cd $(BACKEND) && poetry run reset-demo

check: ## Quick safety check: types + production build + backend loads (changes no data)
	cd $(FRONTEND) && npx tsc -b --noEmit
	cd $(FRONTEND) && npm run build
	cd $(BACKEND) && poetry run python -c "import app.main" && echo "  Backend loads."
	@echo "  All checks passed."

test: ## Run every backend test (ends by resetting the demo data)
	$(call confirm,The full test suite ends by resetting the demo data (like make reset-demo).)
	cd $(BACKEND) && poetry run pytest -q

eval: ## Run the 70-question accuracy check (uses the AI service unless mock mode is on)
	cd $(BACKEND) && poetry run eval

backup: ## Back up the whole project to backups/ (without node_modules / .venv / .env)
	bash scripts/backup.sh
