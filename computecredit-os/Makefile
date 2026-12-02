dev:
	docker compose up -d --build
seed:
	docker compose exec api python -m apps.api.seed
test:
	python -m pytest
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run build
