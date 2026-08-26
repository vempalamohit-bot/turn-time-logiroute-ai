.PHONY: up down reset ps logs build frontend-test backend-test
up:
	docker compose up --build -d
down:
	docker compose down
reset:
	docker compose down -v
	docker compose up --build -d
ps:
	docker compose ps
logs:
	docker compose logs -f api web
build:
	cd frontend && npm ci && npm run build
frontend-test:
	cd frontend && npm run build
backend-test:
	cd backend && pytest -q
