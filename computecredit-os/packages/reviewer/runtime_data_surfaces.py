"""Map known application runtime persistence and external-service call sites."""

from __future__ import annotations

from pathlib import Path

RUNTIME_SURFACES = (
    {
        "surface_id": "application_database",
        "source_files": ("apps/api/db.py",),
        "markers": {
            "apps/api/db.py": ("create_async_engine(", "DATABASE_URL", "sqlite+aiosqlite:///./computecredit.db"),
        },
        "domains": ("business_decision_records", "access_audit", "recovery_vault", "custodian_assertion_use", "database_backups_wal"),
        "storage": "SQLAlchemy database; local development defaults to a file-backed SQLite DB, production preflight requires PostgreSQL",
        "lifecycle_note": "Database data, WAL, and provider backups are durable copies; production copy/backup policy is deployment-owned.",
    },
    {
        "surface_id": "uploaded_document_ingest",
        "source_files": ("apps/api/deals.py",),
        "markers": {
            "apps/api/deals.py": ("UploadFile", "file.read(4_000_001)", "document = Document("),
        },
        "domains": ("source_manifests_uploads", "business_decision_records"),
        "storage": "Upload bytes are read into process memory and parsed; digest, extracted text, and findings are stored in the application database",
        "lifecycle_note": "The original uploaded byte stream is not stored by this route; extracted text and derived findings are persisted.",
    },
    {
        "surface_id": "screening_snapshot_file_and_feed",
        "source_files": ("apps/api/security/screening_list.py",),
        "markers": {
            "apps/api/security/screening_list.py": ("CSL_SNAPSHOT", "urlopen(SOURCE", "NamedTemporaryFile", "os.replace("),
        },
        "domains": ("screening_telemetry",),
        "storage": "A government screening feed is fetched over HTTPS and atomically written to the configured CSL_SNAPSHOT filesystem path",
        "lifecycle_note": "Snapshot file and refresh metadata are local/provider-managed copies; the application requires a snapshot no older than 24 hours.",
    },
    {
        "surface_id": "external_aws_kms",
        "source_files": ("apps/api/recovery.py", "apps/api/security/attestation.py", "apps/api/security/identity_gateway.py"),
        "markers": {
            "apps/api/recovery.py": ("boto3.client(", "KMS_KEY_ID", "ciphertext, wrapped = seal("),
            "apps/api/security/attestation.py": ("boto3.client(", "ATTESTATION_KMS_KEY_ID", "KMS_SIGNING_ALGORITHM"),
            "apps/api/security/identity_gateway.py": ("boto3.client(\"kms\"", "IDENTITY_GATEWAY_KMS_KEY_ARN", "self._kms.sign", "KMS_SIGNING_ALGORITHM"),
        },
        "domains": ("recovery_vault", "signing_identity_material"),
        "storage": "External AWS KMS key material and audit events; recovery ciphertext and wrapped data keys are stored in the application database",
        "lifecycle_note": "KMS key custody, event retention, rotation, deletion, account ownership, and backup policy are external control-owner decisions.",
    },
    {
        "surface_id": "audited_response_spool_and_logging",
        "source_files": ("apps/api/security/access.py",),
        "markers": {
            "apps/api/security/access.py": ("SpooledTemporaryFile", "_logger.exception(", "response_buffer.close()"),
        },
        "domains": ("access_audit", "external_evidence_exports"),
        "storage": "API response bodies are buffered in memory and may spill to the host temporary filesystem; audit persistence failures are logged with a request ID",
        "lifecycle_note": "Temporary spill cleanup follows request completion; host temp storage and container-log retention are deployment-managed.",
    },
    {
        "surface_id": "browser_idempotency_storage",
        "source_files": ("apps/web/components/api.ts",),
        "markers": {
            "apps/web/components/api.ts": (
                "IDEMPOTENCY_STORAGE_PREFIX",
                "localStorage.setItem(storageKey, key)",
            ),
        },
        "domains": ("access_audit",),
        "storage": "The browser persists an opaque write key in localStorage, indexed by a hash of the API path, so retries can reuse the same key across page reloads",
        "lifecycle_note": "Normal completion and explicit operator confirmation clear the key; unresolved writes can remain in the browser profile until cleared, so profile retention, shared-device access, and expiry policy require deployment review.",
    },
)


def evaluate(application_root: Path) -> dict:
    source_roots = (
        application_root / "apps" / "api",
        application_root / "apps" / "web",
    )
    source_files = {
        path.relative_to(application_root).as_posix(): path
        for source_root in source_roots
        if source_root.exists()
        for path in source_root.rglob("*")
        if path.is_file() and path.suffix in {".py", ".ts", ".tsx"}
    }
    reports = []
    for surface in RUNTIME_SURFACES:
        expected = set(surface["source_files"])
        marker_map = surface["markers"]
        observed = {
            relative
            for relative, path in source_files.items()
            if any(marker in path.read_text(encoding="utf-8") for markers in marker_map.values() for marker in markers)
        }
        missing_files = sorted(expected - observed)
        unexpected_files = sorted(observed - expected)
        missing_markers = []
        for relative, markers in marker_map.items():
            source = source_files.get(relative)
            if source is None:
                missing_markers.extend(f"{relative}:{marker}" for marker in markers)
                continue
            text = source.read_text(encoding="utf-8")
            missing_markers.extend(
                f"{relative}:{marker}" for marker in markers if marker not in text
            )
        reports.append({
            "surface_id": surface["surface_id"],
            "source_files": sorted(expected),
            "domains": list(surface["domains"]),
            "storage": surface["storage"],
            "lifecycle_note": surface["lifecycle_note"],
            "missing_source_files": missing_files,
            "unexpected_source_files": unexpected_files,
            "missing_markers": missing_markers,
            "status": "MAPPED" if not (missing_files or unexpected_files or missing_markers) else "BLOCKED",
        })
    blocked = [surface["surface_id"] for surface in reports if surface["status"] != "MAPPED"]
    return {
        "format": "computecredit-runtime-data-surface-inventory/1",
        "status": "BLOCKED" if blocked else "REPOSITORY_RUNTIME_SURFACES_MAPPED",
        "surface_count": len(reports),
        "surfaces": reports,
        "blocked_surface_ids": blocked,
        "scope": "KNOWN_APPLICATION_SOURCE_CALLSITES_ONLY; NOT_PROVIDER_COPY_INVENTORY_OR_INSTITUTIONAL_ACCEPTANCE",
    }
