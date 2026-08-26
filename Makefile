.PHONY: up down logs reset test
up:
	docker compose up --build -d
down:
	docker compose down
logs:
	docker compose logs -f
reset:
	docker compose down -v
	docker compose up --build -d
test:
	docker compose exec api pytest

