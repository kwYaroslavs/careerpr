.PHONY: setup run test
setup:
	cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
	[ -f .env ] || cp .env.example .env
run:  ## http://localhost:8000
	cd backend && . .venv/bin/activate && uvicorn app.main:app --reload --port 8000
test:
	cd backend && . .venv/bin/activate && pytest -q
