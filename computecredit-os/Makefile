dev:
	docker compose up -d --build
seed:
	docker compose exec api python -m apps.api.seed
test:
	python -m pytest
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run build

.PHONY: verify verify-python verify-postgres verify-postgres-docker verify-review verify-api-access-audit-links verify-recovery-tabletop verify-synthetic-restore verify-synthetic-tenant-isolation verify-pilot-measurement verify-pilot-cohort verify-north-star-evidence verify-identity-lifecycle verify-retention-disposition verify-retention-inventory verify-runtime-surfaces verify-runtime-deployment-review verify-runtime-retention-bundle verify-docs verify-web

verify: verify-python verify-review verify-api-access-audit-links verify-synthetic-restore verify-synthetic-tenant-isolation verify-pilot-measurement verify-pilot-cohort verify-north-star-evidence verify-identity-lifecycle verify-retention-disposition verify-retention-inventory verify-runtime-surfaces verify-runtime-deployment-review verify-runtime-retention-bundle verify-docs verify-web

verify-python:
	python -m pytest -q

verify-postgres:
	test -n "$$TEST_DATABASE_URL"
	python -m pytest -q

verify-postgres-docker:
	python tools/run_postgres_verification.py

verify-api-access-audit-links:
	python tools/export_access_audit_link_inventory.py --check

verify-review:
	python tools/export_access_policy_inventory.py --check
	python -m tools.check_review_requirements_lock
	python -m tools.review_stage0_packet
	$(MAKE) verify-recovery-tabletop

verify-recovery-tabletop:
	python -m packages.reviewer.recovery_tabletop fixtures/synthetic-recovery-tabletop.json
	python -m packages.reviewer.recovery_tabletop fixtures/synthetic-recovery-replay-tabletop.json
	python -m packages.reviewer.recovery_tabletop fixtures/synthetic-recovery-api-custody-tabletop.json

verify-synthetic-restore:
	python -m tools.synthetic_restore_rehearsal

verify-synthetic-tenant-isolation:
	python -m tools.synthetic_tenant_isolation_rehearsal

verify-pilot-measurement:
	python -m packages.reviewer.lender_pilot_measurement fixtures/synthetic-lender-pilot-measurement.json

verify-pilot-cohort:
	python -m packages.reviewer.lender_pilot_cohort fixtures/synthetic-lender-pilot-measurement.json fixtures/synthetic-lender-pilot-measurement-02.json

verify-north-star-evidence:
	python -m packages.reviewer.end_to_end_evidence ../platform-north-star/END-TO-END-EVIDENCE-REGISTER.json

verify-identity-lifecycle:
	python -m packages.reviewer.identity_lifecycle_review fixtures/synthetic-identity-lifecycle-review.json

verify-retention-disposition:
	python -m packages.reviewer.retention_disposition fixtures/synthetic-retention-disposition-review.json

verify-retention-inventory:
	python -m tools.check_retention_domain_inventory

verify-runtime-surfaces:
	python -m tools.check_runtime_data_surfaces

verify-runtime-deployment-review:
	python -m packages.reviewer.runtime_deployment_review fixtures/synthetic-runtime-data-surface-deployment-review.json

verify-runtime-retention-bundle:
	python -m packages.reviewer.runtime_retention_bundle fixtures/synthetic-runtime-data-surface-deployment-review.json fixtures/synthetic-retention-disposition-review.json

verify-docs:
	python tools/check_north_star_docs.py

verify-web:
	../scripts/sync_web_sd_kit_assets.sh --check
	npm --prefix apps/web run test
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run build
