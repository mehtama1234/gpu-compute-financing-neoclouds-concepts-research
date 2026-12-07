"""Recovery proceeds remain linked through collection and offline review."""

from datetime import date, datetime, timedelta, timezone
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
        json.dumps({
            "officer": "officer-token",
            "reviewer": "reviewer-token",
            "backup operator": "backup-operator-token",
            "sale reviewer one": "sale-review-one-token",
            "sale reviewer two": "sale-review-two-token",
        }),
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

    breach = client.post(
        f"/api/v1/deals/{deal_id}/covenants/simulate-breach",
        json={
            "reference": "SYNTHETIC-RECOVERY-CURE-NOTICE-001",
            "utilization_pct": 50,
            "dscr": 0.8,
            "ltv_pct": 90,
            "ltv_limit_pct": 75,
            "lessee_revenue_shortfall_cents": 2_000,
            "cure_window_days": 10,
        },
    )
    assert breach.status_code == 201, breach.text
    assert breach.json()["status"] == "CURE_WINDOW_OPEN"
    breach_id = breach.json()["id"]
    cure = client.post(
        f"/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/cure",
        json={"cure_payment_cents": 100, "evidence": "Synthetic partial cure receipt"},
    )
    assert cure.status_code == 200, cure.text
    assert cure.json()["remaining_shortfall_cents"] > 0
    escalated = client.post(
        f"/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/escalate-default",
        json={
            "trigger": "borrower_default",
            "gross_remarketing_proceeds_cents": 0,
            "rationale": "Synthetic rehearsal after the cure window remained unsatisfied.",
        },
    )
    assert escalated.status_code == 201, escalated.text
    assert escalated.json()["status"] == "ESCALATED_TO_DEFAULT"
    case_id = escalated.json()["recovery_case_id"]
    recovery = f"/api/v1/recovery/{case_id}"
    from test_escrow_audit import FixtureKeyService
    from apps.api import recovery as recovery_api

    monkeypatch.setenv("KMS_KEY_ID", "synthetic-test-key")
    synthetic_kms = FixtureKeyService()
    monkeypatch.setattr(recovery_api, "kms", lambda: synthetic_kms)
    monkeypatch.setattr(
        recovery_api,
        "check_name",
        lambda buyer: {"status": "NO_NAME_MATCH", "buyer": buyer},
    )
    vault = client.post(
        f"/api/v1/recovery/{deal_id}/vault",
        headers=officer,
        json={"credentials": "synthetic escrow value", "operator": "backup operator"},
    )
    assert vault.status_code == 200, vault.text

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
    released = client.post(
        recovery + "/release/" + vault.json()["vault_id"],
        headers={"Authorization": "Bearer backup-operator-token"},
    )
    assert released.status_code == 200
    assert released.content == b"synthetic escrow value"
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
            "screening": {
                "buyer": "Synthetic independent buyer",
                "destination": "US",
                "end_use": "Commercial GPU compute",
                "evidence_reference": "SYNTHETIC-SCREENING-001",
                "restricted_party_match": False,
                "unresolved_red_flags": False,
                "authorization_verified": True,
            },
            "floor": 100_000,
            "proceeds": 125_000,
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
    from apps.api.db import RecoveryDisposition, Session
    from sqlalchemy import select

    async def get_disposition_id():
        async with Session() as session:
            row = await session.scalar(
                select(RecoveryDisposition).where(RecoveryDisposition.case_id == case_id)
            )
            return row.id

    disposition_id = client.portal.call(get_disposition_id)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from packages.oracle.permission import canonical_permission_bytes

    permission_private_key = Ed25519PrivateKey.from_private_bytes(b"\x31" * 32)
    permission_public_key = permission_private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    permission_key_id = hashlib.sha256(permission_public_key).hexdigest()[:16]
    permission_trust_bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{
            "key_id": permission_key_id,
            "grantor_reference": "SYNTHETIC-RECOVERY-GRANTOR",
            "public_key_hex": permission_public_key.hex(),
            "status": "active",
        }],
    }
    permission_trust_path = tmp_path / "recovery-permission-trust.json"
    permission_trust_bytes = json.dumps(
        permission_trust_bundle, sort_keys=True, separators=(",", ":")
    ).encode()
    permission_trust_path.write_bytes(permission_trust_bytes)
    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_PATH", str(permission_trust_path))
    monkeypatch.setenv(
        "ORACLE_PERMISSION_TRUST_BUNDLE_SHA256",
        hashlib.sha256(permission_trust_bytes).hexdigest(),
    )
    sale_evidence_bytes = b"synthetic permissioned sale evidence; not institutional evidence\n"
    sale_evidence_digest = hashlib.sha256(sale_evidence_bytes).hexdigest()
    sale_evidence_path = tmp_path / "recovery-sale-evidence.bin"
    sale_evidence_path.write_bytes(sale_evidence_bytes)
    permission_bytes = b"synthetic data rights instrument; not legal authority\n"
    permission_digest = hashlib.sha256(permission_bytes).hexdigest()
    permission_path = tmp_path / "recovery-sale-permission.bin"
    permission_path.write_bytes(permission_bytes)
    permission_claim = {
        "grantor": "SYNTHETIC-RECOVERY-GRANTOR",
        "permission_reference": "SYNTHETIC-RECOVERY-PERMISSION-001",
        "permission_sha256": permission_digest,
        "covers_evidence_sha256": sale_evidence_digest,
        "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": (date.today() - timedelta(days=30)).isoformat(),
        "expires_on": (date.today() + timedelta(days=30)).isoformat(),
    }
    permission_claim["attestation"] = {
        "key_id": permission_key_id,
        "signer_reference": "SYNTHETIC-RECOVERY-GRANTOR",
        "signature": permission_private_key.sign(
            canonical_permission_bytes(permission_claim)
        ).hex(),
    }
    sale_observation = client.post(
        "/api/v1/oracle/recovery-observations",
        json={
            "disposition_id": disposition_id,
            "sku": "SYNTHETIC-GPU",
            "sale_day": (date.today() - timedelta(days=1)).isoformat(),
            "serials": serials,
            "participant": "SYNTHETIC-INDEPENDENT-BUYER-001",
            "unit_proceeds_cents": 125_000,
            "unit_gross_proceeds_cents": 125_000,
            "unit_costs_cents": 0,
            "buyer_independent": True,
            "share_permission": True,
            "evidence_reference": "SYNTHETIC-RECOVERY-SALE-EVIDENCE-001",
            "evidence_sha256": sale_evidence_digest,
            "permission_evidence": permission_claim,
            "synthetic": False,
        },
    )
    assert sale_observation.status_code == 201, sale_observation.text
    observation_id = sale_observation.json()["id"]
    for reviewer_name, reviewer_token in (
        ("sale reviewer one", "sale-review-one-token"),
        ("sale reviewer two", "sale-review-two-token"),
    ):
        reviewed = client.post(
            f"/api/v1/oracle/recovery-observations/{observation_id}/review",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "decision": "accept",
                "evidence_reference": f"SYNTHETIC-SALE-REVIEW-{reviewer_name}",
            },
        )
        assert reviewed.status_code == 201, reviewed.text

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
    cash_exception = next(
        row for row in package["record"]["cash_exception_ledger"]["entries"]
        if row["kind"] == "CASH_RECEIPT_ARTIFACT"
        and row.get("deal_id") == deal_id
        and row.get("source_reference") == "SYNTHETIC-RECOVERY-RECEIPT-001"
    )
    followups_url = (
        f"/api/v1/portfolio/abs-pools/{pool.json()['id']}/remittances/"
        f"cash-exception-ledger/{package['sha256']}/follow-ups"
    )
    followup = client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-recovery-exception-reviewer"},
        json={
            "exception_sha256": cash_exception["exception_sha256"],
            "action": "reconciliation_finding",
            "disposition": "keep_open",
            "decision_reference": "SYNTHETIC-RECOVERY-EXCEPTION-LINK-001",
            "note": "Keep the receipt-byte exception open while linking the reviewed recovery case.",
            "recovery_case_id": case_id,
            "recovery_facility_file_sha256": facility_package["sha256"],
        },
    )
    assert followup.status_code == 201, followup.text
    assert followup.json()["recovery_case_binding"]["case_id"] == case_id
    assert followup.json()["recovery_case_binding"]["disposition_id"] == facility_package["record"]["recovery"][0]["disposition"]["id"]
    followup_export = client.get(followups_url).json()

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
        cash_exception_followups=followup_export,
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
    assert link["recovery_case_id"] == case_id
    assert link["recovery_disposition_id"] == followup.json()[
        "recovery_case_binding"
    ]["disposition_id"]
    assert link["receipt_reference"] == "SYNTHETIC-RECOVERY-RECEIPT-001"
    assert link["facility_event_reference"] == "SYNTHETIC-RECOVERY-SALE-001"
    assert link["amount_cents"] == link["facility_event_cents"] == 125_000
    assert link["evidence_sha256"] == link["facility_evidence_sha256"] == receipt_digest
    assert link["receipt_status"] == link["facility_receipt_status"] == (
        "REVIEWER_ATTESTATION_RECORDED"
    )
    recovery_link = verified["cash_exception_followup_replay"]["recovery_case_links"][0]
    assert recovery_link["status"] == "EXCEPTION_TO_RECOVERY_CASE_REPLAYED"
    assert recovery_link["case_id"] == case_id
    assert recovery_link["disposition_id"] == followup.json()["recovery_case_binding"]["disposition_id"]
    assert recovery_link["disposition_reference"] == "SYNTHETIC-RECOVERY-SALE-001"
    assert recovery_link["receipt_reference"] == "SYNTHETIC-RECOVERY-RECEIPT-001"
    assert recovery_link["receipt_evidence_sha256"] == receipt_digest
    assert recovery_link["receipt_amount_cents"] == 125_000
    assert recovery_link["facility_cash_link_status"] == "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
    assert recovery_link["period_payout_context"]["collected_cash_cents"] == 125_000
    assert recovery_link["period_payout_context"]["scope"].startswith("PERIOD_LEVEL_CASH_AND_PAYOUT_CONTEXT")
    assert recovery_link["receipt_access_audit_status"] == "NO_PRODUCTION_ACCESS_REQUEST_CONTEXT"
    assert recovery_link["notice_cure_status"] == "COVENANT_NOTICE_CURE_AND_DEFAULT_LINKED"
    assert recovery_link["notice_cure"]["breach_id"] == breach_id
    assert recovery_link["notice_cure"]["cure_payment_count"] == 1
    assert recovery_link["notice_cure"]["remaining_shortfall_cents"] > 0
    assert recovery_link["backup_operator_escrow_release_status"] == "ESCROW_RELEASE_EVENT_PRESENT"
    assert recovery_link["sale_evidence_status"].startswith("SALE_OBSERVATION_AND_REVIEW_METADATA_PRESENT")
    assert recovery_link["next_required_evidence"] == [
        "OFFLINE_PERMISSION_GRANTOR_TRUST_PIN_AND_SALE_BYTES",
        "ORACLE_RECOVERY_WITNESS_JOIN",
    ]
    assert recovery_link["sale_observation_status"] == "SALE_OBSERVATION_METADATA_PRESENT"
    assert recovery_link["sale_observation_count"] == 1
    assert recovery_link["sale_observations"][0]["evidence_sha256"] == sale_evidence_digest
    assert recovery_link["sale_observations"][0]["review_decisions"] == ["accept", "accept"]
    assert recovery_link["sale_observations"][0]["permission_status"] == "REPORTED_PERMISSION_CLAIM"
    assert recovery_link["sale_observations"][0]["source_artifact_status"].startswith("NOT_INCLUDED")
    assert recovery_link["recovery_history_event_count"] >= 5
    tampered_facility = json.loads(json.dumps(facility_package))
    tampered_facility["record"]["recovery"][0]["history"][0]["evidence"] = "tampered"
    with pytest.raises(ValueError, match="recovery facility-file digest differs"):
        verify_abs_package(
            package,
            facility_packages=[tampered_facility],
            cash_receipt_artifacts={receipt_digest: receipt_path},
            facility_recovery_receipt_artifacts={receipt_digest: receipt_path},
            cash_exception_followups=followup_export,
        )
    from packages.reviewer.lifecycle_dossier import _component_report

    dossier_component = _component_report(
        "abs",
        package,
        trusted_pubkeys=None,
        servicing_sources={},
        cash_receipt_artifacts={receipt_digest: receipt_path},
        facility_recovery_receipt_artifacts={receipt_digest: receipt_path},
        facility_records=[facility_package],
        cash_exception_followups=[followup_export],
    )
    assert dossier_component["cash_exception_followup_replay"]["recovery_case_links"][0]["status"] == (
        "EXCEPTION_TO_RECOVERY_CASE_REPLAYED"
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
