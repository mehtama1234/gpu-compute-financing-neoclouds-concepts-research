dev:
	docker compose up -d --build
seed:
	docker compose exec api python -m apps.api.seed
test:
	python -m pytest
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run build

.PHONY: verify verify-python verify-postgres verify-review verify-recovery-tabletop verify-synthetic-restore verify-web

verify: verify-python verify-review verify-synthetic-restore verify-web

verify-python:
	python -m pytest -q

verify-postgres:
	test -n "$$TEST_DATABASE_URL"
	python -m pytest -q

verify-review:
	python tools/export_access_policy_inventory.py --check
	python -m packages.reviewer.lifecycle_dossier verify fixtures/synthetic-lifecycle-dossier-stage0-v3.zip --decision-replay-trust-bundle-sha256 "$$(cat fixtures/synthetic-lifecycle-dossier-stage0-v3-replay-trust.sha256)"
	$(MAKE) verify-recovery-tabletop

verify-recovery-tabletop:
	python -m packages.reviewer.recovery_tabletop fixtures/synthetic-recovery-tabletop.json

verify-synthetic-restore:
	python -m tools.synthetic_restore_rehearsal

verify-web:
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run build
