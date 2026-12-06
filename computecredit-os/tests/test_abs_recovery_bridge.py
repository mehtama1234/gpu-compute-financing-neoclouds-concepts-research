"""Recovery proceeds remain linked through collection and offline review."""

from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from packages.reviewer.verify_abs import main as verify_abs_cli, verify_abs_package
from test_facility import reserved_draw


def test_recovery_receipt_flows_through_abs_and_offline_facility_link(
    client, monkeypatch, tmp_path
):
    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({"officer": "officer-token", "reviewer": "reviewer-token"}),
    )
    base, _, _, _ = reserved_draw(client)
    other_base, _, _, _ = reserved_draw(client)
    deal_id = base.rsplit("/", 1)[-1]
    other_deal_id = other_base.rsplit("/", 1)[-1]
    officer = {"Authorization": "Bearer officer-token"}
    reviewer = {"Authorization": "Bearer reviewer-token"}
    asset = client.post(
        base + "/assets",
        json={
            "serial": "SYNTHETIC-RECOVERY-SERIAL-001",
            "sku": "SYNTHETIC-GPU",
            "oem": "Synthetic OEM",
            "rack": "Synthetic rack",
            "colocation_host": "Synthetic host",
            "offtaker": "Synthetic offtaker",
            "ucc1_filing": "Synthetic filing",
        },
    )
    assert asset.status_code == 201, asset.text

    opened = client.post(
        f"/api/v1/recovery/{deal_id}/trigger",
        json={"trigger": "hardware_damage"},
    )
    assert opened.status_code == 201, opened.text
    case_id = opened.json()["case_id"]
    recovery = f"/api/v1/recovery/{case_id}"

    assert client.post(
        recovery + "/advance-step",
        headers=officer,
        json={"expected_step": 0, "evidence": "Synthetic serial reconciliation"},
    ).status_code == 200
    assert client.post(recovery + "/approve-escrow", headers=officer).status_code == 200
    assert client.post(
        recovery + "/approve-escrow",
        headers={"Authorization": "Bearer reviewer-token"},
    ).status_code == 200
    for step, evidence in [
        (1, "Synthetic OEM RMA"),
        (2, "Synthetic EDP claim"),
    ]:
        response = client.post(
            recovery + "/advance-step",
            headers=officer,
            json={"expected_step": step, "evidence": evidence},
        )
        assert response.status_code == 200, response.text
    response = client.post(
        recovery + "/advance-step",
        headers=officer,
        json={
            "expected_step": 3,
            "evidence": "Synthetic disposition packet",
        },
    )
    assert response.status_code == 200, response.text
    serials = [row["serial"] for row in client.get(recovery).json()["serials"]]
    disposition = client.post(
        recovery + "/disposition",
        headers=officer,
        json={
            "expected_step": 4,
            "reference": "SYNTHETIC-RECOVERY-SALE-001",
            "serials": serials,
            "proceeds_cents": 125_000,
            "evidence": "Synthetic proceeds record; not settlement evidence",
            "rationale": "Exercise the reviewed receipt-to-ABS link.",
            "synthetic": False,
        },
    )
    assert disposition.status_code == 201, disposition.text
    receipt_bytes = b"synthetic receipt bytes; not settlement evidence\n"
    receipt_digest = hashlib.sha256(receipt_bytes).hexdigest()
    receipt_path = tmp_path / "synthetic-recovery-receipt.bin"
    receipt_path.write_bytes(receipt_bytes)

    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json={
            "reference": "SYNTHETIC-RECOVERY-BRIDGE-ABS",
            "deal_ids": [deal_id, other_deal_id],
            "super_senior_pct": 25.0,
            "mezzanine_pct": 55.0,
            "equity_pct": 20.0,
            "rvi_floor_pct": 25.0,
            "stress_loss_pct": 80.0,
        },
    )
    assert pool.status_code == 201, pool.text
    remittances = (
        f"/api/v1/portfolio/abs-pools/{pool.json()['id']}/remittances"
    )
    before_review = client.post(
        remittances + "/collect",
        json={
            "period_ref": "SYNTHETIC-BEFORE-REVIEW",
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
        },
    )
    assert before_review.status_code == 201, before_review.text
    assert before_review.json()["collected_cash_cents"] == 0
    assert before_review.json()["cash_sources"] == []

    receipt_review = client.post(
        recovery + "/verify-proceeds-receipt",
        headers=reviewer,
        json={
            "receipt_reference": "SYNTHETIC-RECOVERY-RECEIPT-001",
            "source_identity": "SYNTHETIC-TEST-SOURCE",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_digest,
            "settled_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "amount_cents": 125_000,
        },
    )
    assert receipt_review.status_code == 201, receipt_review.text
    assert receipt_review.json()["status"] == "REVIEWER_ATTESTATION_RECORDED"

    collected = client.post(
        remittances + "/collect",
        json={
            "period_ref": "SYNTHETIC-AFTER-REVIEW",
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
        },
    )
    assert collected.status_code == 201, collected.text
    remittance = collected.json()
    assert remittance["collected_cash_cents"] == 125_000
    assert remittance["cash_sources"] == [
        {
            "deal_id": deal_id,
            "source_type": "recovery_proceeds",
            "reference": "SYNTHETIC-RECOVERY-RECEIPT-001",
            "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
            "source_identity": "SYNTHETIC-TEST-SOURCE",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_digest,
            "settled_at": receipt_review.json()["settled_at"],
            "verified_by": receipt_review.json()["verified_by"],
            "verified_at": receipt_review.json()["verified_at"],
            "recorded_by": "officer",
            "disposition_reference": "SYNTHETIC-RECOVERY-SALE-001",
            "amount_cents": 125_000,
        }
    ]

    duplicate_pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json={
            "reference": "SYNTHETIC-RECOVERY-BRIDGE-ABS-SECOND-POOL",
            "deal_ids": [deal_id, other_deal_id],
            "super_senior_pct": 25.0,
            "mezzanine_pct": 55.0,
            "equity_pct": 20.0,
            "rvi_floor_pct": 25.0,
            "stress_loss_pct": 80.0,
        },
    )
    assert duplicate_pool.status_code == 201, duplicate_pool.text
    duplicate_attempt = client.post(
        f"/api/v1/portfolio/abs-pools/{duplicate_pool.json()['id']}/remittances/collect",
        json={
            "period_ref": "SYNTHETIC-CROSS-POOL-RECOLLECTION-ATTEMPT",
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
        },
    )
    assert duplicate_attempt.status_code == 201, duplicate_attempt.text
    assert duplicate_attempt.json()["collected_cash_cents"] == 0
    assert duplicate_attempt.json()["cash_sources"] == []

    package = client.get(remittances + "/investor-package").json()
    facility_files = f"/api/v1/deals/{deal_id}/facility-files"
    sealed = client.post(facility_files, json={})
    assert sealed.status_code == 201, sealed.text
    facility_package = client.get(
        facility_files + "/" + sealed.json()["id"]
    ).json()

    with pytest.raises(ValueError, match="Required cash receipt artifacts"):
        verify_abs_package(
            package,
            facility_packages=[facility_package],
            facility_recovery_receipt_artifacts={receipt_digest: receipt_path},
        )
    with pytest.raises(ValueError, match="Required recovery receipt artifacts"):
        verify_abs_package(
            package,
            facility_packages=[facility_package],
            cash_receipt_artifacts={receipt_digest: receipt_path},
        )

    verified = verify_abs_package(
        package,
        facility_packages=[facility_package],
        cash_receipt_artifacts={receipt_digest: receipt_path},
        facility_recovery_receipt_artifacts={receipt_digest: receipt_path},
    )
    assert verified["collected_cash_cents"] == 125_000
    assert verified["receipt_status_cents"] == {
        "REVIEWER_ATTESTATION_RECORDED": 125_000
    }
    assert verified["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1
    }
    link = verified["cross_component_cash_links"]["links"][0]
    assert link["deal_id"] == deal_id
    assert link["source_type"] == "recovery_proceeds"
    assert link["receipt_reference"] == "SYNTHETIC-RECOVERY-RECEIPT-001"
    assert link["facility_event_reference"] == "SYNTHETIC-RECOVERY-SALE-001"
    assert link["amount_cents"] == link["facility_event_cents"] == 125_000
    assert link["evidence_sha256"] == link["facility_evidence_sha256"] == receipt_digest
    assert link["receipt_status"] == link["facility_receipt_status"] == (
        "REVIEWER_ATTESTATION_RECORDED"
    )
    assert verified["facility_package_verifications"][0][
        "recovery_receipt_artifact_bytes_status"
    ] == "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    assert verified["facility_package_verifications"][0][
        "recovery_receipt_review_signature_statuses"
    ] == ["LEGACY_UNSIGNED_REVIEW"]
    assert verified["verified"] is False

    mismatched_receipt = tmp_path / "mismatched-recovery-receipt.bin"
    mismatched_receipt.write_bytes(b"different synthetic bytes")
    with pytest.raises(ValueError, match="Recovery receipt artifact digest differs"):
        verify_abs_package(
            package,
            facility_packages=[facility_package],
            cash_receipt_artifacts={receipt_digest: receipt_path},
            facility_recovery_receipt_artifacts={receipt_digest: mismatched_receipt},
        )

    abs_path = tmp_path / "abs-package.json"
    facility_path = tmp_path / "facility-package.json"
    abs_path.write_text(json.dumps(package), encoding="utf-8")
    facility_path.write_text(json.dumps(facility_package), encoding="utf-8")
    assert verify_abs_cli(
        [
            str(abs_path),
            "--facility-file",
            str(facility_path),
            "--cash-receipt",
            f"{receipt_digest}={receipt_path}",
            "--facility-recovery-receipt",
            f"{receipt_digest}={receipt_path}",
        ]
    ) == 0
