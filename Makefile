.PHONY: up down migrate seed api worker web test-api test-web

up:
	docker compose up -d

down:
	docker compose down

migrate:
	cd apps/api && .venv/bin/alembic upgrade head

seed:
	cd apps/api && .venv/bin/python -m app.seed

api:
	cd apps/api && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

worker:
	cd apps/api && .venv/bin/celery -A app.workers.celery_app worker --loglevel=info

web:
	cd apps/web && npm run dev -- --host 0.0.0.0 --port 5173

test-api:
	cd apps/api && .venv/bin/pytest -v

test-web:
	cd apps/web && npm test -- --run
