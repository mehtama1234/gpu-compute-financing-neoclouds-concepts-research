import hashlib

import pytest

from packages.reviewer.verify_oracle import (
    check_permission_artifacts,
    check_sale_evidence_artifacts,
)


def _observation(permission_digest):
    return {
        "id": "observation-001",
        "data": {
            "input": {
                "permission_evidence": {
                    "permission_reference": "sale-permission-001",
                    "permission_sha256": permission_digest,
                }
            }
        },
    }


def test_permission_artifact_check_reports_missing_and_matching_bytes(tmp_path):
    artifact = b"synthetic permission document; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    observations = [_observation(digest)]
    path = tmp_path / "permission.txt"
    path.write_bytes(artifact)

    missing = check_permission_artifacts(observations)
    matched = check_permission_artifacts(observations, {digest: path})

    assert missing[0]["status"] == "PERMISSION_ARTIFACT_NOT_SUPPLIED"
    assert matched[0]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert matched[0]["scope"] == (
        "ARTIFACT_BYTES_ONLY; GRANTOR_AUTHORITY_AND_APPROVED_SCOPE_NOT_VERIFIED"
    )


def test_permission_artifact_check_rejects_unreferenced_or_changed_bytes(tmp_path):
    digest = "a" * 64
    observations = [_observation(digest)]
    path = tmp_path / "permission.txt"
    path.write_text("different bytes", encoding="utf-8")

    with pytest.raises(ValueError, match="not referenced by this witness"):
        check_permission_artifacts(observations, {"b" * 64: path})
    with pytest.raises(ValueError, match="Permission artifact digest differs"):
        check_permission_artifacts(observations, {digest: path})


def _sale_observation(sale_digest):
    return {
        "id": "observation-sale-001",
        "data": {
            "evidence_sha256": sale_digest,
            "input": {"evidence_reference": "sale-receipt-001"},
        },
    }


def test_sale_evidence_artifact_check_reports_missing_and_matching_bytes(tmp_path):
    artifact = b"synthetic sale receipt; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    observations = [_sale_observation(digest)]
    path = tmp_path / "sale-receipt.txt"
    path.write_bytes(artifact)

    missing = check_sale_evidence_artifacts(observations)
    matched = check_sale_evidence_artifacts(observations, {digest: path})

    assert missing[0]["status"] == "SALE_EVIDENCE_NOT_SUPPLIED"
    assert matched[0]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert matched[0]["scope"] == (
        "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_SALE_TERMS_NOT_VERIFIED"
    )


def test_sale_evidence_artifact_check_rejects_unreferenced_or_changed_bytes(tmp_path):
    digest = "a" * 64
    observations = [_sale_observation(digest)]
    path = tmp_path / "sale-receipt.txt"
    path.write_text("different bytes", encoding="utf-8")

    with pytest.raises(ValueError, match="not referenced by this witness"):
        check_sale_evidence_artifacts(observations, {"b" * 64: path})
    with pytest.raises(ValueError, match="Sale-evidence artifact digest differs"):
        check_sale_evidence_artifacts(observations, {digest: path})
