.PHONY: setup run dev test lint fmt check
VENV = cd backend && . .venv/bin/activate &&
setup:
	cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
	[ -f .env ] || cp .env.example .env
run dev:  ## http://localhost:8000
	$(VENV) uvicorn app.main:app --reload --port 8000
test:
	$(VENV) pytest -q
lint:
	$(VENV) ruff check . && ruff format --check .
fmt:
	$(VENV) ruff check --fix . && ruff format .
check: lint test  ## run before every commit; same as CI
