from pathlib import Path
import shutil

from packages.reviewer.runtime_data_surfaces import RUNTIME_SURFACES, evaluate


APPLICATION_ROOT = Path(__file__).parents[1]


def test_known_non_orm_runtime_surfaces_are_mapped():
    report = evaluate(APPLICATION_ROOT)
    assert report["status"] == "REPOSITORY_RUNTIME_SURFACES_MAPPED"
    assert report["surface_count"] == 6
    assert report["blocked_surface_ids"] == []
    by_id = {surface["surface_id"]: surface for surface in report["surfaces"]}
    assert "upload bytes are read" in by_id["uploaded_document_ingest"]["storage"].lower()
    assert "temporary filesystem" in by_id["audited_response_spool_and_logging"]["storage"]
    assert "localStorage" in by_id["browser_idempotency_storage"]["storage"]
    assert "shared-device" in by_id["browser_idempotency_storage"]["lifecycle_note"]


def test_new_runtime_callsite_cannot_appear_unmapped(tmp_path):
    root = tmp_path / "app"
    expected = "apps/api/deals.py"
    (root / expected).parent.mkdir(parents=True)
    shutil.copy2(APPLICATION_ROOT / expected, root / expected)
    (root / "apps/api/new_ingest.py").write_text("from fastapi import UploadFile\n", encoding="utf-8")

    report = evaluate(root)
    upload = next(surface for surface in report["surfaces"] if surface["surface_id"] == "uploaded_document_ingest")
    assert report["status"] == "BLOCKED"
    assert upload["unexpected_source_files"] == ["apps/api/new_ingest.py"]


def test_runtime_surface_spec_ids_are_unique():
    ids = [surface["surface_id"] for surface in RUNTIME_SURFACES]
    assert len(ids) == len(set(ids))
