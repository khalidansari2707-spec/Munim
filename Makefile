.PHONY: backend frontend test seed check up down
backend:
	cd backend && python -m uvicorn app.main:app --reload --port 8000
frontend:
	cd frontend && npm run dev
test:
	cd backend && python -m pytest -q
check: test
	cd frontend && npm run build
up:
	docker compose up --build
down:
	docker compose down
seed:
	cd backend && python -m app.seed
