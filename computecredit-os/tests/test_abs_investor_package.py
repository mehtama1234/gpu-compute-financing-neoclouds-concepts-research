"""End-to-end test: Ledger-Collected ABS Remittances -> Sealed Investor Package -> Offline Rating-Agency Replay."""

from copy import deepcopy
import base64
from datetime import date, timedelta
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import pytest
import zipfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from packages.reviewer.verify_abs import (
    main as verify_abs_cli,
    verify_abs_package,
    build_cash_exception_ledger,
    verify_cash_correction_authority_evidence,
    verify_cash_exception_ledger,
    verify_cash_correction_evidence,
    verify_cash_correction_lifecycle,
    verify_cash_correction_manifest,
    build_cash_correction_lifecycle,
    verify_cash_exception_followups,
)
from apps.api.draws import canonical
from apps.api import abs_trustee
from test_credit_controls import _seed_locked_oracle_print
from apps.api.db import (
    Case,
    Deal,
    Print,
    RecoveryDisposition,
    RecoverySaleObservation,
    Session,
)
from test_facility import post_command, reserved_draw
from packages.servicing.abs_correction_authorization import (
    MANIFEST_FORMAT as ABS_CORRECTION_AUTH_MANIFEST_FORMAT,
    TRUST_FORMAT as ABS_CORRECTION_AUTH_TRUST_FORMAT,
    authorization_statement as abs_correction_authorization_statement,
    canonical_json as abs_correction_authorization_canonical,
)


def test_ledger_collected_abs_remittance_and_sealed_investor_package(
    client, monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({"collector": "test-sensor", "local officer": "poster-token", "dispute officer": "dispute-token", "amend officer": "amend-token"}),
    )
    # 1. Two live facilities with active reserved draws
    base_1, _, url_1, _ = reserved_draw(client)
    base_2, _, url_2, _ = reserved_draw(client)
    base_3, _, url_3, _ = reserved_draw(client)
    deal_1 = base_1.split("/")[-1]
    deal_2 = base_2.split("/")[-1]
    deal_3 = base_3.split("/")[-1]

    # Book & repay on both facilities; these are ledger entries, not verified cash receipts.
    for url, book_ref, repay_ref, repay_amt in [
        (url_1, "book-abs-1", "repay-abs-1", 1500),
        (url_2, "book-abs-2", "repay-abs-2", 2500),
    ]:
        client.post(
            url, json=post_command(client, url, "book", 4000, book_ref)
        ).raise_for_status()
        client.post(
            url, json=post_command(client, url, "repay", repay_amt, repay_ref)
        ).raise_for_status()

    client.post(
        url_3, json=post_command(client, url_3, "book", 4000, "book-abs-3")
    ).raise_for_status()

    # 2. Pool both facilities into an ABS structure
    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-ClosedLoop-2026",
            deal_ids=[deal_1, deal_2, deal_3],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    ).json()
    remit_base = f"/api/v1/portfolio/abs-pools/{pool['id']}/remittances"

    # 3. Period 1 excludes unreviewed internal postings.
    p1 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2026-12",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=1000,
            scheduled_mezz_principal_cents=500,
        ),
    )
    assert p1.status_code == 201, p1.text
    r1 = p1.json()
    assert r1["collected_cash_cents"] == 0
    assert r1["cash_sources"] == []
    assert r1["rapid_amortization"] is False
    assert r1["waterfall"]["super_senior_principal_paid_cents"] == 0
    assert r1["waterfall"]["equity_distribution_paid_cents"] == 0

    # A separate settlement custodian records a receipt review against each exact posting.
    review_headers = {"Authorization": "Bearer test-sensor"}
    receipt_artifacts = {}
    for base, posting_reference, amount_cents in [
        (base_1, "repay-abs-1", 1500),
        (base_2, "repay-abs-2", 2500),
    ]:
        receipt_bytes = f"synthetic receipt for {posting_reference}".encode()
        receipt_digest = hashlib.sha256(receipt_bytes).hexdigest()
        receipt_path = tmp_path / f"{posting_reference}-receipt.bin"
        receipt_path.write_bytes(receipt_bytes)
        receipt_artifacts[receipt_digest] = receipt_path
        review_body = dict(
            receipt_reference=f"receipt-{posting_reference}",
            source_identity="SYNTHETIC-DEMO-BANK",
            source_authority="SYNTHETIC-TEST-FIXTURE",
            evidence_sha256=receipt_digest,
            settled_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            amount_cents=amount_cents,
        )
        review_url = f"{base}/servicing/{posting_reference}/verify-receipt"
        self_review = client.post(
            review_url,
            headers={"Authorization": "Bearer poster-token"},
            json=review_body,
        )
        assert self_review.status_code == 403
        response = client.post(review_url, headers=review_headers, json=review_body)
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "REVIEWER_ATTESTATION_RECORDED"
        retry = client.post(review_url, headers=review_headers, json=review_body)
        assert retry.status_code == 201
        assert retry.json() == response.json()

    collected_receipt_digest = hashlib.sha256(
        b"synthetic receipt for repay-abs-2"
    ).hexdigest()

    # A distinct third officer disputes one reviewed source before the next collection.
    dispute = client.post(
        f"{base_1}/servicing/repay-abs-1/receipt-review-events",
        headers={"Authorization": "Bearer dispute-token"},
        json={
            "action": "dispute",
            "reason": "Synthetic rehearsal: receipt authority claim is stale pending re-verification.",
            "disputed_fields": ["source_authority", "settlement"],
        },
    )
    assert dispute.status_code == 201, dispute.text
    assert dispute.json()["status"] == "RECEIPT_DISPUTED_NOT_COLLECTIBLE"

    # 4. Period 2: Record an oracle-pinned re-mark with an LTV breach and a modeled 1500-cent RVI claim.
    day = str(date.today() - timedelta(days=25))
    _seed_locked_oracle_print(client, "resale_ltv", "B300-ABS", day, 30.0)
    client.post(
        base_1 + "/collateral-remarks",
        json=dict(
            reference="abs-rvi-trigger-1",
            oracle_family="resale_ltv",
            sku="B300-ABS",
            oracle_day=day,
            unit_count=1,
            ltv_limit_pct=85.0,
            sale_proceeds_cents=3000,
            rvi_floor_cents=4500,
            rvi_premium_cents=0,
            oem_warranty_active=True,
            has_index_lapse_exclusion=False,
        ),
    ).raise_for_status()

    # A modeled claim is not a verified insurer receipt, so it must not enter ABS cash.
    # The LTV breach still engages Turbo Rapid-Amortization.
    p2 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-01",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p2.status_code == 201, p2.text
    r2 = p2.json()
    assert r2["collected_cash_cents"] == 2500
    assert {source["posting_reference"] for source in r2["cash_sources"]} == {
        "repay-abs-2",
    }
    assert r2["cash_source_exceptions"][0]["posting_reference"] == "repay-abs-1"
    assert r2["cash_source_exceptions"][0]["status"] == "RECEIPT_DISPUTED_NOT_COLLECTED"
    assert r2["cash_source_exceptions"][0]["review_event_sha256"] == dispute.json()["event_sha256"]
    assert r2["rapid_amortization"] is True
    assert r2["waterfall"]["equity_distribution_paid_cents"] == 0
    assert r2["waterfall"]["super_senior_principal_paid_cents"] == 2500

    # A later period preserves the still-open dispute and identifies re-use of
    # the already allocated, otherwise eligible repayment as a duplicate.
    p3 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-02",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p3.status_code == 201, p3.text
    r3 = p3.json()
    assert r3["collected_cash_cents"] == 0
    assert {item["status"] for item in r3["cash_source_exceptions"]} == {
        "RECEIPT_DISPUTED_NOT_COLLECTED",
        "DUPLICATE_RECEIPT_ALREADY_ALLOCATED",
    }

    # A source-signed amendment resolves the dispute prospectively. The sealed
    # periods remain byte-for-byte unchanged and the corrected receipt is eligible once.
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from packages.servicing.receipt_attestation import (
        ATTESTATION_FORMAT,
        TRUST_FORMAT,
        canonical_json as receipt_canonical_json,
    )

    corrected_receipt_bytes = b"synthetic corrected receipt for repay-abs-1"
    corrected_receipt_digest = hashlib.sha256(corrected_receipt_bytes).hexdigest()
    corrected_receipt_path = tmp_path / "repay-abs-1-corrected-receipt.bin"
    corrected_receipt_path.write_bytes(corrected_receipt_bytes)
    receipt_artifacts[corrected_receipt_digest] = corrected_receipt_path
    source_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    source_public_key = source_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    source_key_id = hashlib.sha256(source_public_key).hexdigest()[:16]
    corrected_settled_at = (
        datetime.now(timezone.utc) - timedelta(days=2)
    ).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    corrected_statement = {
        "format": ATTESTATION_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "facility_reference": deal_1,
        "posting_reference": "repay-abs-1",
        "receipt_reference": "receipt-repay-abs-1-corrected",
        "source_system": "SYNTHETIC-DEMO-BANK",
        "source_authority": "SYNTHETIC-TEST-FIXTURE",
        "amount_cents": 1500,
        "currency": "USD",
        "settled_at": corrected_settled_at,
        "evidence_sha256": corrected_receipt_digest,
    }
    corrected_source_attestation = {
        **corrected_statement,
        "attestation": {
            "key_id": source_key_id,
            "signer_reference": "synthetic-demo-bank-signer",
            "signature": source_key.sign(receipt_canonical_json(corrected_statement)).hex(),
        },
    }
    receipt_source_trust = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": source_key_id,
            "signer_reference": "synthetic-demo-bank-signer",
            "source_system": "SYNTHETIC-DEMO-BANK",
            "public_key_hex": source_public_key.hex(),
            "status": "active",
        }],
    }
    receipt_source_trust_sha256 = hashlib.sha256(
        receipt_canonical_json(receipt_source_trust)
    ).hexdigest()
    amendment = client.post(
        f"{base_1}/servicing/repay-abs-1/receipt-review-events",
        headers={"Authorization": "Bearer amend-token"},
        json={
            "action": "amend",
            "reason": "Synthetic rehearsal: corrected source-signed receipt resolves the disputed reference.",
            "receipt": {
                "receipt_reference": "receipt-repay-abs-1-corrected",
                "source_identity": "SYNTHETIC-DEMO-BANK",
                "source_authority": "SYNTHETIC-TEST-FIXTURE",
                "evidence_sha256": corrected_receipt_digest,
                "settled_at": corrected_settled_at,
                "amount_cents": 1500,
                "source_attestation": corrected_source_attestation,
            },
        },
    )
    assert amendment.status_code == 201, amendment.text
    assert amendment.json()["sequence"] == 2
    assert amendment.json()["replacement_review"]["receipt_reference"] == (
        "receipt-repay-abs-1-corrected"
    )
    r2_sha256 = r2["remittance_sha256"]
    r3_sha256 = r3["remittance_sha256"]
    p4 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-03",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p4.status_code == 201, p4.text
    r4 = p4.json()
    assert r4["collected_cash_cents"] == 1500
    assert len(r4["cash_sources"]) == 1
    assert r4["cash_sources"][0]["reference"] == "receipt-repay-abs-1-corrected"
    assert r4["cash_sources"][0]["receipt_review_event_sha256"] == amendment.json()["event_sha256"]
    assert r4["cash_sources"][0]["receipt_review_revision"] == 2
    assert {item["status"] for item in r4["cash_source_exceptions"]} == {
        "DUPLICATE_RECEIPT_ALREADY_ALLOCATED"
    }
    r4_sha256 = r4["remittance_sha256"]

    # A dispute arrives after the facility-2 receipt was collected in period 2.
    # The next remittance must identify the existing allocation rather than
    # mislabeling the receipt as never collected or rewriting its old remittance.
    late_dispute = client.post(
        f"{base_2}/servicing/repay-abs-2/receipt-review-events",
        headers={"Authorization": "Bearer dispute-token"},
        json={
            "action": "dispute",
            "reason": "Synthetic rehearsal: source receipt challenged after prior ABS allocation.",
            "disputed_fields": ["source_authority", "settlement"],
        },
    )
    assert late_dispute.status_code == 201, late_dispute.text
    p5 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-04",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p5.status_code == 201, p5.text
    r5 = p5.json()
    assert r5["collected_cash_cents"] == 0
    retroactive_exception = next(
        item
        for item in r5["cash_source_exceptions"]
        if item["status"] == "RECEIPT_DISPUTED_AFTER_ALLOCATION"
    )
    assert retroactive_exception["deal_id"] == deal_2
    assert retroactive_exception["posting_reference"] == "repay-abs-2"
    assert retroactive_exception["prior_remittance_id"] == r2["id"]
    assert retroactive_exception["prior_period_index"] == 2
    assert retroactive_exception["prior_receipt_reference"] == "receipt-repay-abs-2"
    assert retroactive_exception["prior_amount_cents"] == 2500
    assert retroactive_exception["review_event_sha256"] == late_dispute.json()["event_sha256"]
    origin_package = client.get(f"{remit_base}/investor-package").json()
    origin_exception = next(
        row for row in origin_package["record"]["cash_exception_ledger"]["entries"]
        if row["kind"] == "SOURCE_CASH_EXCEPTION"
        and row["status"] == "RECEIPT_DISPUTED_AFTER_ALLOCATION"
    )
    origin_followups_url = f"{remit_base}/cash-exception-ledger/{origin_package['sha256']}/follow-ups"
    origin_evidence = b"synthetic source evidence for the retroactive receipt dispute"
    origin_evidence_sha256 = hashlib.sha256(origin_evidence).hexdigest()
    origin_evidence_url = (
        f"{origin_followups_url}/{origin_exception['exception_sha256']}/evidence"
    )
    origin_evidence_retained = client.post(
        origin_evidence_url,
        headers={"X-Test-Actor": "synthetic-origin-evidence-custodian"},
        json={
            "evidence_sha256": origin_evidence_sha256,
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "media_type": "application/octet-stream",
            "label": "synthetic disputed receipt evidence",
            "content_base64": base64.b64encode(origin_evidence).decode("ascii"),
        },
    )
    assert origin_evidence_retained.status_code == 201, origin_evidence_retained.text
    origin_evidence_review = client.post(
        f"{origin_evidence_url}/{origin_evidence_sha256}/review",
        headers={"X-Test-Actor": "synthetic-origin-custody-reviewer"},
        json={
            "decision": "accept_for_internal_review",
            "decision_reference": "SYNTHETIC-ORIGIN-CUSTODY-REVIEW-001",
            "reason": "Synthetic internal review: retained dispute evidence matches its digest.",
        },
    )
    assert origin_evidence_review.status_code == 201, origin_evidence_review.text
    origin_followup = client.post(
        origin_followups_url,
        headers={"X-Test-Actor": "synthetic-correction-origin-reviewer"},
        json={
            "exception_sha256": origin_exception["exception_sha256"],
            "action": "reconciliation_finding",
            "disposition": "seek_correction",
            "decision_reference": "SYNTHETIC-CORRECTION-ORIGIN-001",
            "note": "Synthetic internal finding: prepare a separately reviewed future-offset proposal.",
            "evidence_sha256": origin_evidence_sha256,
        },
    )
    assert origin_followup.status_code == 201, origin_followup.text
    origin_followups_export = client.get(origin_followups_url).json()
    correction_body = {
        "source_remittance_id": r2["id"],
        "deal_id": deal_2,
        "source_type": "servicing_repay",
        "posting_reference": "repay-abs-2",
        "amount_cents": 2500,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "dispute_event_sha256": late_dispute.json()["event_sha256"],
        "origin_package_sha256": origin_package["sha256"],
        "origin_exception_sha256": origin_exception["exception_sha256"],
        "origin_followup_event_sha256": origin_followup.json()["event_sha256"],
        "basis_evidence_sha256": hashlib.sha256(
            b"synthetic future-period correction basis"
        ).hexdigest(),
        "reason": "Synthetic test: prepare a future-period offset for independent review.",
    }
    correction_url = f"/api/v1/portfolio/abs-pools/{pool['id']}/remittances/cash-corrections"
    prepared_correction = client.post(
        correction_url,
        headers={"X-Test-Actor": "synthetic-correction-preparer"},
        json=correction_body,
    )
    assert prepared_correction.status_code == 201, prepared_correction.text
    correction = prepared_correction.json()
    assert client.post(
        correction_url,
        headers={"X-Test-Actor": "synthetic-correction-preparer"},
        json={**correction_body, "origin_followup_event_sha256": "0" * 64},
    ).status_code == 409
    assert correction["application_status"] == "AWAITING_INDEPENDENT_REVIEW"
    assert correction["source_remittance_id"] == r2["id"]
    assert correction["amount_cents"] == 2500
    assert correction["origin_exception_binding"]["package_sha256"] == origin_package["sha256"]
    assert correction["origin_exception_binding"]["followup_event_sha256"] == origin_followup.json()["event_sha256"]
    assert correction["review"] is None
    assert client.post(
        correction_url,
        headers={"X-Test-Actor": "synthetic-correction-preparer"},
        json=correction_body,
    ).json()["id"] == correction["id"]
    correction_basis = b"synthetic future-period correction basis"
    correction_basis_path = tmp_path / "synthetic-correction-basis.bin"
    correction_basis_path.write_bytes(correction_basis)
    correction_auth_key = Ed25519PrivateKey.generate()
    correction_auth_public_hex = correction_auth_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()
    correction_auth_key_id = hashlib.sha256(
        bytes.fromhex(correction_auth_public_hex)
    ).hexdigest()[:16]
    correction_auth_base = {
        "format": ABS_CORRECTION_AUTH_MANIFEST_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "pool_id": pool["id"],
        "correction_id": correction["id"],
        "source_identity": "SYNTHETIC-CORRECTION-SOURCE",
        "evidence_sha256": correction_body["basis_evidence_sha256"],
        "authorization_reference": "SYNTHETIC-CORRECTION-AUTH-001",
        "effective_on": "2026-01-01",
        "valid_until": "2027-12-06",
        "permitted_uses": ["abs_future_cash_correction"],
        "authorization_attestation": {
            "key_id": correction_auth_key_id,
            "signer_reference": "SYNTHETIC-CORRECTION-SIGNER",
            "signature": "0" * 128,
        },
    }
    correction_auth_statement = abs_correction_authorization_statement(correction_auth_base)
    correction_auth_manifest = {
        **correction_auth_base,
        "authorization_attestation": {
            "key_id": correction_auth_key_id,
            "signer_reference": "SYNTHETIC-CORRECTION-SIGNER",
            "signature": correction_auth_key.sign(
                abs_correction_authorization_canonical(correction_auth_statement)
            ).hex(),
        },
    }
    correction_auth_trust = {
        "format": ABS_CORRECTION_AUTH_TRUST_FORMAT,
        "keys": [{
            "key_id": correction_auth_key_id,
            "signer_reference": "SYNTHETIC-CORRECTION-SIGNER",
            "source_identity": "SYNTHETIC-CORRECTION-SOURCE",
            "public_key_hex": correction_auth_public_hex,
            "status": "active",
        }],
    }
    correction_auth_trust_bytes = json.dumps(
        correction_auth_trust, sort_keys=True, separators=(",", ":")
    ).encode()
    correction_auth_trust_sha256 = hashlib.sha256(correction_auth_trust_bytes).hexdigest()
    correction_auth_trust_path = tmp_path / "synthetic-correction-auth-trust.json"
    correction_auth_trust_path.write_bytes(correction_auth_trust_bytes)
    evidence_url = f"{correction_url}/{correction['id']}/evidence"
    evidence_request = {
        "evidence_sha256": correction_body["basis_evidence_sha256"],
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "media_type": "application/octet-stream",
        "label": "synthetic correction basis fixture",
        "content_base64": base64.b64encode(correction_basis).decode("ascii"),
        "authorization_manifest": correction_auth_manifest,
    }
    recorded_evidence = client.post(
        evidence_url,
        headers={"X-Test-Actor": "synthetic-evidence-custodian"},
        json=evidence_request,
    )
    assert recorded_evidence.status_code == 201, recorded_evidence.text
    assert recorded_evidence.json()["evidence_artifact"]["status"] == "BYTES_RETAINED_AUTHORITY_UNVERIFIED"
    assert client.post(
        evidence_url,
        headers={"X-Test-Actor": "synthetic-evidence-custodian"},
        json=evidence_request,
    ).json()["evidence_artifact"]["id"] == recorded_evidence.json()["evidence_artifact"]["id"]
    assert client.get(evidence_url).json()["content_base64"] == evidence_request["content_base64"]
    bad_evidence = dict(evidence_request, content_base64=base64.b64encode(b"tampered").decode("ascii"))
    assert client.post(
        evidence_url,
        headers={"X-Test-Actor": "synthetic-evidence-custodian"},
        json=bad_evidence,
    ).status_code == 422
    authority_document = b"synthetic transaction-authority document fixture"
    authority_document_digest = hashlib.sha256(authority_document).hexdigest()
    authority_document_path = tmp_path / "synthetic-transaction-authority-document.bin"
    authority_document_path.write_bytes(authority_document)
    authority_evidence_url = f"{correction_url}/{correction['id']}/authority-evidence"
    authority_document_request = {
        "evidence_sha256": authority_document_digest,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "media_type": "application/octet-stream",
        "label": "synthetic transaction authority document fixture",
        "content_base64": base64.b64encode(authority_document).decode("ascii"),
    }
    recorded_authority_document = client.post(
        authority_evidence_url,
        headers={"X-Test-Actor": "synthetic-authority-document-custodian"},
        json=authority_document_request,
    )
    assert recorded_authority_document.status_code == 201, recorded_authority_document.text
    assert recorded_authority_document.json()["transaction_authority_artifact"]["status"] == (
        "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED"
    )
    assert client.get(authority_evidence_url).json()["content_base64"] == authority_document_request["content_base64"]
    assert client.post(
        authority_evidence_url,
        headers={"X-Test-Actor": "synthetic-authority-document-custodian"},
        json=authority_document_request,
    ).json()["transaction_authority_artifact"]["evidence_sha256"] == authority_document_digest
    review_url = f"{correction_url}/{correction['id']}/review"
    authority_review_fields = {
        "transaction_authority_decision": "permitted_for_future_offset",
        "transaction_authority_reference": "SYNTHETIC-TRANSACTION-DOC-001",
        "transaction_authority_evidence_sha256": authority_document_digest,
    }
    assert client.post(
        review_url,
        headers={"X-Test-Actor": "synthetic-evidence-custodian"},
        json={
            "decision": "approve_future_offset",
            "reason": "Synthetic test: evidence uploader cannot approve the correction.",
            **authority_review_fields,
        },
    ).status_code == 403
    assert client.post(
        review_url,
        headers={"X-Test-Actor": "synthetic-authority-document-custodian"},
        json={
            "decision": "approve_future_offset",
            "reason": "Synthetic test: document custodian cannot approve.",
            **authority_review_fields,
        },
    ).status_code == 403
    assert client.post(
        review_url,
        headers={"X-Test-Actor": "synthetic-correction-reviewer"},
        json={
            "decision": "approve_future_offset",
            "reason": "Synthetic test: unreviewed transaction authority cannot approve.",
            **{
                **authority_review_fields,
                "transaction_authority_decision": "not_established",
            },
        },
    ).status_code == 409
    correction_review = client.post(
        review_url,
        headers={"X-Test-Actor": "synthetic-correction-reviewer"},
        json={
            "decision": "approve_future_offset",
            "reason": "Synthetic test: independent officer approves a future-cash offset.",
            **authority_review_fields,
        },
    )
    assert correction_review.status_code == 201, correction_review.text
    approved_correction = correction_review.json()
    assert approved_correction["application_status"] == "APPROVED_AWAITING_FUTURE_CASH"
    assert approved_correction["review"]["reviewed_by"] == "synthetic-correction-reviewer"
    assert approved_correction["review"]["reviewed_by"] != correction["prepared_by"]
    assert approved_correction["review"]["evidence_sha256"] == correction_body["basis_evidence_sha256"]
    assert approved_correction["review"]["transaction_authority_status"] == "REVIEWER_ASSERTED_UNVERIFIED"
    assert client.post(
        review_url,
        headers={"X-Test-Actor": "synthetic-correction-preparer"},
        json={
            "decision": "approve_future_offset",
            "reason": "Synthetic test: preparer cannot self-review.",
            **authority_review_fields,
        },
    ).status_code == 403

    # Eligible future receipts reduce the correction balance across periods.
    # Each offset is applied once; any unpaid balance carries forward.
    def record_future_receipt(draw_url, base, amount_cents, posting_reference):
        client.post(
            draw_url,
            json=post_command(client, draw_url, "repay", amount_cents, posting_reference),
        ).raise_for_status()
        receipt_bytes = f"synthetic future receipt {posting_reference}".encode()
        receipt_digest = hashlib.sha256(receipt_bytes).hexdigest()
        receipt_path = tmp_path / f"{posting_reference}-receipt.bin"
        receipt_path.write_bytes(receipt_bytes)
        receipt_artifacts[receipt_digest] = receipt_path
        review_body = {
            "receipt_reference": f"receipt-{posting_reference}",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_digest,
            "settled_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "amount_cents": amount_cents,
        }
        verified = client.post(
            f"{base}/servicing/{posting_reference}/verify-receipt",
            headers=review_headers,
            json=review_body,
        )
        assert verified.status_code == 201, verified.text
        return posting_reference, receipt_digest, receipt_path

    future_receipt_1 = record_future_receipt(
        url_2, base_2, 1000, "repay-after-dispute-1"
    )

    p6 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-05",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p6.status_code == 201, p6.text
    r6 = p6.json()
    assert r6["collected_cash_cents"] == 1000
    assert r6["cash_correction_offset_cents"] == 1000
    assert r6["cash_available_cents"] == 0
    assert r6["waterfall"]["super_senior_principal_paid_cents"] == 0
    assert r6["cash_adjustments"][0]["application"]["outstanding_after_cents"] == 1500
    carry_forward_package = client.get(remit_base + "/investor-package").json()
    carry_forward_correction = carry_forward_package["record"]["cash_corrections"][0]
    assert carry_forward_correction["outstanding_cents"] == 1500
    assert carry_forward_correction["evidence_artifact"]["status"] == "BYTES_RETAINED_AUTHORITY_UNVERIFIED"
    assert verify_abs_package(
        carry_forward_package,
        require_cash_receipt_artifacts=False,
        require_distribution_receipt_artifacts=False,
        require_distribution_statement_artifacts=False,
    )["cash_correction_manifest"]["outstanding_cents"] == 1500

    future_receipt_2 = record_future_receipt(
        url_3, base_3, 2000, "repay-after-dispute-2"
    )

    p7 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-06",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p7.status_code == 201, p7.text
    r7 = p7.json()
    assert r7["collected_cash_cents"] == 2000
    assert r7["cash_correction_offset_cents"] == 1500
    assert r7["cash_available_cents"] == 500
    assert r7["waterfall"]["super_senior_principal_paid_cents"] == 500
    assert r7["cash_adjustments"][0]["application"]["outstanding_before_cents"] == 1500
    assert r7["cash_adjustments"][0]["application"]["outstanding_after_cents"] == 0
    correction_status = client.get(correction_url).json()[0]
    assert correction_status["application_status"] == "FULLY_APPLIED_TO_FUTURE_REMITTANCES"
    assert correction_status["applied_cents"] == 2500
    assert correction_status["outstanding_cents"] == 0
    assert correction_status["application_count"] == 2
    p8 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-07",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p8.status_code == 201, p8.text
    r8 = p8.json()
    assert r8["cash_source_exceptions"]
    assert r8["collected_cash_cents"] == 0
    assert r8["cash_adjustments"] == []
    assert r8["cash_correction_offset_cents"] == 0
    assert r8["cash_available_cents"] == 0
    final_remittances = client.get(remit_base).json()
    assert next(item for item in final_remittances if item["period_index"] == 2)["remittance_sha256"] == r2_sha256
    assert next(item for item in final_remittances if item["period_index"] == 3)["remittance_sha256"] == r3_sha256
    assert next(item for item in final_remittances if item["period_index"] == 4)["remittance_sha256"] == r4_sha256

    monkeypatch.setattr(
        abs_trustee,
        "identity",
        lambda request: request.headers.get("X-Test-Actor", "synthetic-plan-preparer"),
    )
    plan_url = remit_base + "/2/distribution-plan"
    plan_body = {
        "plan_reference": "synthetic-plan-2027-01",
        "payments": [
            {
                "payment_reference": "synthetic-senior-principal-payment",
                "component": "super_senior_principal",
                "beneficiary_reference": "SYNTHETIC-SENIOR-TRUSTEE",
                "amount_cents": 2500,
            }
        ],
    }
    invalid_plan = deepcopy(plan_body)
    invalid_plan["payments"][0]["amount_cents"] = 2499
    assert client.post(plan_url, json=invalid_plan).status_code == 422
    plan_response = client.post(plan_url, json=plan_body)
    assert plan_response.status_code == 201, plan_response.text
    revision_one = plan_response.json()
    revised_body = deepcopy(plan_body)
    revised_body["plan_reference"] = "synthetic-plan-2027-01-r2"
    revised_body["supersedes_plan_id"] = revision_one["id"]
    revised_body["payments"][0]["beneficiary_reference"] = "SYNTHETIC-SENIOR-TRUSTEE-REV2"
    revised = client.post(plan_url, json=revised_body)
    assert revised.status_code == 201, revised.text
    assert revised.json()["revision"] == 2
    assert revised.json()["supersedes_plan_id"] == revision_one["id"]
    payout_receipt = b"SYNTHETIC payout receipt for 2500 cents"
    payout_digest = hashlib.sha256(payout_receipt).hexdigest()
    payout_path = tmp_path / "synthetic-payout-receipt.bin"
    payout_path.write_bytes(payout_receipt)
    payout_review_url = plan_url + "/synthetic-senior-principal-payment/verify-receipt"
    payout_review_body = {
        "receipt_reference": "SYNTHETIC-TRANSFER-001",
        "source_identity": "SYNTHETIC-SETTLEMENT-RAIL",
        "source_authority": "SYNTHETIC-TEST-FIXTURE",
        "evidence_sha256": payout_digest,
        "settled_at": (
            datetime.fromisoformat(revised.json()["recorded_at"])
            + timedelta(milliseconds=1)
        ).isoformat(),
        "amount_cents": 2500,
    }
    self_review = client.post(
        payout_review_url,
        headers={"X-Test-Actor": "synthetic-plan-preparer"},
        json=payout_review_body,
    )
    assert self_review.status_code == 403
    mismatched_receipt = deepcopy(payout_review_body)
    mismatched_receipt["amount_cents"] = 3999
    assert client.post(
        payout_review_url,
        headers={"X-Test-Actor": "synthetic-independent-reviewer"},
        json=mismatched_receipt,
    ).status_code == 422
    payout_review = client.post(
        payout_review_url,
        headers={"X-Test-Actor": "synthetic-independent-reviewer"},
        json=payout_review_body,
    )
    assert payout_review.status_code == 201, payout_review.text
    assert payout_review.json()["verified_by"] == "synthetic-independent-reviewer"
    assert datetime.fromisoformat(payout_review.json()["settled_at"]) > datetime.fromisoformat(
        revised.json()["recorded_at"]
    ), (payout_review.json()["settled_at"], revised.json()["recorded_at"])
    assert client.get(plan_url).json()["settlement_status"] == (
        "ALL_RECEIPTS_REVIEWED_UNVERIFIED"
    )
    blocked_revision = deepcopy(revised_body)
    blocked_revision["plan_reference"] = "synthetic-plan-after-review"
    blocked_revision["supersedes_plan_id"] = revised.json()["id"]
    assert client.post(plan_url, json=blocked_revision).status_code == 409

    # A synthetic trustee statement is reconciled against the current immutable plan.
    statement_csv = (
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        "line-001,synthetic-senior-principal-payment,SYNTHETIC-SENIOR-TRUSTEE-REV2,2500,2027-01-31T12:00:00Z\n"
        "line-002,unplanned-payment,SYNTHETIC-UNKNOWN-BENEFICIARY,25,2027-01-31T12:01:00Z\n"
    )
    statement_path = tmp_path / "synthetic-trustee-statement.csv"
    statement_path.write_text(statement_csv, encoding="utf-8")
    statement_import = client.post(
        remit_base + "/2/distribution-statements",
        json={
            "statement_reference": "SYNTHETIC-TRUSTEE-STATEMENT-001",
            "source_identity": "SYNTHETIC-TRUSTEE-FEED",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "csv_text": statement_csv,
        },
    )
    assert statement_import.status_code == 201, statement_import.text
    assert hashlib.sha256(statement_path.read_bytes()).hexdigest() == statement_import.json()["source_sha256"]
    assert statement_import.json()["reconciliation"]["status_counts"] == {
        "MATCHED_UNVERIFIED": 1,
        "UNPLANNED_STATEMENT_PAYMENT": 1,
    }
    p4_plan_url = remit_base + "/4/distribution-plan"
    p4_principal_cents = r4["waterfall"]["super_senior_principal_paid_cents"]
    assert p4_principal_cents == 1500
    p4_plan = client.post(
        p4_plan_url,
        json={
            "plan_reference": "synthetic-plan-2027-03",
            "payments": [{
                "payment_reference": "synthetic-amended-senior-payment",
                "component": "super_senior_principal",
                "beneficiary_reference": "SYNTHETIC-SENIOR-TRUSTEE",
                "amount_cents": p4_principal_cents,
            }],
        },
    )
    assert p4_plan.status_code == 201, p4_plan.text
    p4_payout_bytes = b"synthetic investor payout after receipt amendment"
    p4_payout_digest = hashlib.sha256(p4_payout_bytes).hexdigest()
    p4_payout_path = tmp_path / "synthetic-amended-payout-receipt.bin"
    p4_payout_path.write_bytes(p4_payout_bytes)
    p4_payout_review = client.post(
        p4_plan_url + "/synthetic-amended-senior-payment/verify-receipt",
        headers={"X-Test-Actor": "synthetic-independent-reviewer-2"},
        json={
            "receipt_reference": "SYNTHETIC-TRANSFER-AMENDED-001",
            "source_identity": "SYNTHETIC-SETTLEMENT-RAIL",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": p4_payout_digest,
            "settled_at": (
                datetime.fromisoformat(p4_plan.json()["recorded_at"])
                + timedelta(milliseconds=1)
            ).isoformat(),
            "amount_cents": p4_principal_cents,
        },
    )
    assert p4_payout_review.status_code == 201, p4_payout_review.text
    p4_statement_csv = (
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        f"line-amended-001,synthetic-amended-senior-payment,SYNTHETIC-SENIOR-TRUSTEE,{p4_principal_cents},2027-03-31T12:00:00Z\n"
    )
    p4_statement_path = tmp_path / "synthetic-amended-trustee-statement.csv"
    p4_statement_path.write_text(p4_statement_csv, encoding="utf-8")
    p4_statement_import = client.post(
        remit_base + "/4/distribution-statements",
        json={
            "statement_reference": "SYNTHETIC-TRUSTEE-STATEMENT-AMENDED-001",
            "source_identity": "SYNTHETIC-TRUSTEE-FEED",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "csv_text": p4_statement_csv,
        },
    )
    assert p4_statement_import.status_code == 201, p4_statement_import.text
    assert p4_statement_import.json()["reconciliation"]["status_counts"] == {
        "MATCHED_UNVERIFIED": 1,
    }
    p7_plan_url = remit_base + "/7/distribution-plan"
    p7_principal_cents = r7["waterfall"]["super_senior_principal_paid_cents"]
    assert p7_principal_cents == 500
    p7_plan = client.post(
        p7_plan_url,
        json={
            "plan_reference": "synthetic-plan-after-correction-offset",
            "payments": [{
                "payment_reference": "synthetic-offset-adjusted-senior-payment",
                "component": "super_senior_principal",
                "beneficiary_reference": "SYNTHETIC-SENIOR-TRUSTEE",
                "amount_cents": p7_principal_cents,
            }],
        },
    )
    assert p7_plan.status_code == 201, p7_plan.text
    p7_payout_bytes = b"synthetic investor payout after partial correction offset"
    p7_payout_digest = hashlib.sha256(p7_payout_bytes).hexdigest()
    p7_payout_path = tmp_path / "synthetic-offset-adjusted-payout-receipt.bin"
    p7_payout_path.write_bytes(p7_payout_bytes)
    p7_payout_review = client.post(
        p7_plan_url + "/synthetic-offset-adjusted-senior-payment/verify-receipt",
        headers={"X-Test-Actor": "synthetic-independent-reviewer-3"},
        json={
            "receipt_reference": "SYNTHETIC-TRANSFER-OFFSET-001",
            "source_identity": "SYNTHETIC-SETTLEMENT-RAIL",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": p7_payout_digest,
            "settled_at": (
                datetime.fromisoformat(p7_plan.json()["recorded_at"])
                + timedelta(milliseconds=1)
            ).isoformat(),
            "amount_cents": p7_principal_cents,
        },
    )
    assert p7_payout_review.status_code == 201, p7_payout_review.text
    p7_statement_csv = (
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        "line-offset-001,synthetic-offset-adjusted-senior-payment,SYNTHETIC-SENIOR-TRUSTEE,500,2027-06-30T12:00:00Z\n"
    )
    p7_statement_path = tmp_path / "synthetic-offset-adjusted-trustee-statement.csv"
    p7_statement_path.write_text(p7_statement_csv, encoding="utf-8")
    p7_statement_import = client.post(
        remit_base + "/7/distribution-statements",
        json={
            "statement_reference": "SYNTHETIC-TRUSTEE-STATEMENT-OFFSET-001",
            "source_identity": "SYNTHETIC-TRUSTEE-FEED",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "csv_text": p7_statement_csv,
        },
    )
    assert p7_statement_import.status_code == 201, p7_statement_import.text
    assert p7_statement_import.json()["reconciliation"]["status_counts"] == {
        "MATCHED_UNVERIFIED": 1,
    }
    joined_status = client.get(plan_url).json()["distribution_evidence_summary"]
    assert joined_status["payment_count"] == 1
    assert joined_status["receipt_reviewed_count"] == 1
    assert joined_status["statement_observation_count"] == 1
    assert joined_status["statement_exception_count"] == 1
    assert joined_status["unplanned_statement_payment_count"] == 1
    assert joined_status["payments"][0]["evidence_status"] == (
        "RECEIPT_REVIEWED_AND_STATEMENT_MATCHED_UNVERIFIED"
    )
    assert joined_status["payments"][0]["remittance_id"] == r2["id"]
    assert joined_status["payments"][0]["remittance_collected_cash_cents"] == 2500
    assert len(joined_status["payments"][0]["remittance_cash_sources"]) == 1
    assert {source["deal_id"] for source in joined_status["payments"][0]["remittance_cash_sources"]} == {deal_2}
    assert all(source["facility_link_status"] == (
        "FACILITY_PACKAGE_NOT_SUPPLIED"
    ) for source in joined_status["payments"][0]["remittance_cash_sources"])

    # 5. Export the signed v4 package with allocation, payout, and statement evidence.
    pkg = client.get(remit_base + "/investor-package").json()
    assert pkg["record"]["format"] == "computecredit-abs-trustee/8"
    p2_sealed_plan = next(
        plan for plan in pkg["record"]["distribution_plans"]
        if plan["id"] == revised.json()["id"]
    )
    assert p2_sealed_plan["recorded_at"] == revised.json()["recorded_at"], (
        p2_sealed_plan["recorded_at"], revised.json()["recorded_at"]
    )
    p2_sealed_review = next(
        review for review in pkg["record"]["distribution_receipt_reviews"]
        if review["payment_reference"] == "synthetic-senior-principal-payment"
    )
    assert p2_sealed_review["plan_id"] == p2_sealed_plan["id"]
    assert p2_sealed_review["settled_at"] == payout_review.json()["settled_at"], (
        p2_sealed_review["settled_at"], payout_review.json()["settled_at"]
    )
    assert datetime.fromisoformat(p2_sealed_review["settled_at"]) >= datetime.fromisoformat(
        p2_sealed_plan["recorded_at"]
    ), (p2_sealed_review["settled_at"], p2_sealed_plan["recorded_at"])
    assert p2_sealed_review["evidence_sha256"] == payout_digest
    assert p2_sealed_review["amount_cents"] == 2500
    p4_sealed_review = next(
        review for review in pkg["record"]["distribution_receipt_reviews"]
        if review["payment_reference"] == "synthetic-amended-senior-payment"
    )
    p7_sealed_review = next(
        review for review in pkg["record"]["distribution_receipt_reviews"]
        if review["payment_reference"] == "synthetic-offset-adjusted-senior-payment"
    )
    assert p4_sealed_review["evidence_sha256"] == p4_payout_digest
    assert p4_sealed_review["amount_cents"] == 1500
    assert p7_sealed_review["evidence_sha256"] == p7_payout_digest
    assert p7_sealed_review["amount_cents"] == 500
    sealed_p6_adjustment = next(
        item for item in pkg["record"]["remittances"]
        if item["period_index"] == 6
    )["cash_adjustments"][0]
    sealed_p7_adjustment = next(
        item for item in pkg["record"]["remittances"]
        if item["period_index"] == 7
    )["cash_adjustments"][0]
    assert sealed_p6_adjustment["correction"]["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert sealed_p6_adjustment["correction"]["evidence_artifact"]["status"] == "BYTES_RETAINED_AUTHORITY_UNVERIFIED"
    assert sealed_p6_adjustment["application"]["outstanding_after_cents"] == 1500
    assert sealed_p7_adjustment["correction"]["id"] == sealed_p6_adjustment["correction"]["id"]
    assert sealed_p7_adjustment["application"]["outstanding_after_cents"] == 0
    assert len(pkg["record"]["cash_corrections"]) == 1
    sealed_correction_origin = pkg["record"]["cash_corrections"][0]["origin_exception_binding"]
    assert sealed_correction_origin["exception_sha256"] == origin_exception["exception_sha256"]
    assert sealed_correction_origin["followup_event_sha256"] == origin_followup.json()["event_sha256"]
    linked_application = next(
        row for row in pkg["record"]["cash_exception_ledger"]["entries"]
        if row["kind"] == "CORRECTION_APPLICATION"
    )
    assert linked_application["origin_exception_binding"] == sealed_correction_origin
    assert pkg["record"]["cash_exception_ledger"]["format"] == "computecredit-abs-cash-exception-ledger/1"
    assert verify_cash_exception_ledger(pkg["record"]["cash_exception_ledger"])["periods_verified"] == 8
    assert pkg["record"]["cash_corrections"][0]["outstanding_cents"] == 0
    assert "content_base64" not in pkg["record"]["cash_corrections"][0]["evidence_artifact"]
    assert pkg["record"]["cash_corrections"][0]["transaction_authority_artifact"]["evidence_sha256"] == authority_document_digest
    assert "content_base64" not in pkg["record"]["cash_corrections"][0]["transaction_authority_artifact"]
    assert verify_cash_correction_evidence(pkg["record"])[0]["status"] == "ARTIFACT_BYTES_NOT_SUPPLIED"
    with pytest.raises(ValueError, match="artifact digest differs"):
        verify_cash_correction_evidence(
            pkg["record"],
            {correction_body["basis_evidence_sha256"]: b"tampered correction basis"},
        )
    bad_authorization_package = deepcopy(pkg["record"])
    bad_authorization_package["remittances"] = []
    bad_authorization_package["cash_corrections"][0]["evidence_artifact"][
        "authorization_manifest"
    ]["authorization_attestation"]["signature"] = "0" * 128
    with pytest.raises(ValueError, match="authorization signature is invalid"):
        verify_cash_correction_evidence(
            bad_authorization_package,
            {correction_body["basis_evidence_sha256"]: correction_basis_path},
            correction_auth_trust,
            correction_auth_trust_sha256,
        )
    with pytest.raises(ValueError, match="Required cash receipt artifacts"):
        verify_abs_package(pkg)
    untrusted_summary = verify_abs_package(
        pkg,
        require_cash_receipt_artifacts=False,
        require_distribution_receipt_artifacts=False,
        require_distribution_statement_artifacts=False,
    )
    assert untrusted_summary["integrity_verified"] is True
    assert untrusted_summary["signature_verified"] is True
    assert untrusted_summary["signer_trust_established"] is False
    assert untrusted_summary["verified"] is False
    trusted = {
        key["public_key_hex"]
        for key in client.get("/api/v1/attestations/public-keys").json()["keys"]
    }
    facility_packages = []
    for base in (base_1, base_2, base_3):
        sealed_id = client.post(base + "/facility-files", json={}).json()["id"]
        facility_packages.append(
            client.get(base + "/facility-files/" + sealed_id).json()
        )
    receipt_source_trust_path = tmp_path / "synthetic-amended-receipt-trust.json"
    receipt_source_trust_path.write_bytes(receipt_canonical_json(receipt_source_trust))
    amended_cash_digest = r4["cash_sources"][0]["evidence_sha256"]
    cash_artifacts = {
        collected_receipt_digest: receipt_artifacts[collected_receipt_digest],
        amended_cash_digest: receipt_artifacts[amended_cash_digest],
        future_receipt_1[1]: future_receipt_1[2],
        future_receipt_2[1]: future_receipt_2[2],
    }
    facility_receipt_artifacts = receipt_artifacts
    payout_artifacts = {
        payout_digest: payout_path,
        p4_payout_digest: p4_payout_path,
        p7_payout_digest: p7_payout_path,
    }
    statement_artifacts = {
        statement_import.json()["source_sha256"]: statement_path,
        p4_statement_import.json()["source_sha256"]: p4_statement_path,
        p7_statement_import.json()["source_sha256"]: p7_statement_path,
    }
    summary = verify_abs_package(
        pkg,
        trusted_pubkeys=trusted,
        facility_packages=facility_packages,
        cash_receipt_artifacts=cash_artifacts,
        distribution_receipt_artifacts=payout_artifacts,
        distribution_statement_artifacts=statement_artifacts,
        facility_receipt_artifacts=facility_receipt_artifacts,
        servicing_receipt_trust_bundle=receipt_source_trust,
        servicing_receipt_trust_bundle_sha256=receipt_source_trust_sha256,
        cash_correction_evidence_artifacts={correction_body["basis_evidence_sha256"]: correction_basis_path},
        cash_correction_authority_artifacts={authority_document_digest: authority_document_path},
        correction_authorization_trust_bundle=correction_auth_trust,
        correction_authorization_trust_bundle_sha256=correction_auth_trust_sha256,
    )
    assert summary["verified"] is True
    assert summary["cash_exception_ledger_replay"]["ledger_sha256"] == summary["cash_exception_ledger"]["ledger_sha256"]
    assert summary["cash_exception_ledger_replay"]["periods_verified"] == 8
    assert summary["cash_exception_ledger"]["periods"][5]["correction_offset_cents"] == 1000
    assert summary["cash_exception_ledger"]["periods"][6]["correction_offset_cents"] == 1500
    assert any(row["kind"] == "TRANSACTION_AUTHORITY_REVIEW" for row in summary["cash_exception_ledger"]["entries"])
    tampered_exception_ledger = deepcopy(summary["cash_exception_ledger"])
    tampered_exception_ledger["entries"][0]["status"] = "FALSELY_CLEARED"
    with pytest.raises(ValueError, match="ledger digest differs"):
        verify_cash_exception_ledger(tampered_exception_ledger)
    assert summary["signer_trust_established"] is True
    assert summary["periods_verified"] == 8
    assert summary["cash_correction_evidence"][0]["status"] == "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
    assert summary["cash_correction_evidence"][0]["source_authorization_status"] == (
        "AUTHORIZATION_SIGNATURE_VERIFIED; TRANSACTION_AUTHORITY_AND_ACCEPTANCE_UNVERIFIED"
    )
    assert summary["cash_correction_authority_documents"][0]["status"] == "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
    assert "LEGAL_EFFECT_AND_INSTITUTIONAL_ACCEPTANCE_UNVERIFIED" in summary["cash_correction_authority_documents"][0]["scope"]
    with pytest.raises(ValueError, match="document digest differs"):
        verify_cash_correction_authority_evidence(
            pkg["record"], {authority_document_digest: b"tampered document"}
        )
    assert summary["receipts_reconciled"] == 4
    assert summary["collected_cash_cents"] == 7000
    assert summary["receipt_status_cents"] == {
        "REVIEWER_ATTESTATION_RECORDED": 7000
    }
    assert summary["cash_allocation_witness"] == {
        "entries_verified": 4,
        "pool_sources_verified": 4,
    }
    authority_exception = next(
        row for row in pkg["record"]["cash_exception_ledger"]["entries"]
        if row["kind"] == "TRANSACTION_AUTHORITY_REVIEW"
    )
    followups_url = (
        f"{correction_url.rsplit('/remittances/', 1)[0]}/remittances/"
        f"cash-exception-ledger/{pkg['sha256']}/follow-ups"
    )
    followup_body = {
        "exception_sha256": authority_exception["exception_sha256"],
        "action": "request_evidence",
        "decision_reference": "SYNTHETIC-EXCEPTION-FOLLOWUP-001",
        "note": "Synthetic internal follow-up: request an independently reviewable source record.",
        "evidence_sha256": authority_document_digest,
    }
    evidence_url = f"{followups_url}/{authority_exception['exception_sha256']}/evidence"
    evidence_body = {
        "evidence_sha256": authority_document_digest,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "media_type": "application/octet-stream",
        "label": "synthetic authority evidence sidecar",
        "content_base64": base64.b64encode(authority_document).decode("ascii"),
    }
    assert client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer"},
        json=followup_body,
    ).status_code == 409
    retained_exception_evidence = client.post(
        evidence_url,
        headers={"X-Test-Actor": "synthetic-exception-evidence-custodian"},
        json=evidence_body,
    )
    assert retained_exception_evidence.status_code == 201, retained_exception_evidence.text
    evidence_review_url = f"{evidence_url}/{authority_document_digest}/review"
    custody_review_body = {
        "decision": "accept_for_internal_review",
        "decision_reference": "SYNTHETIC-CUSTODY-REVIEW-001",
        "reason": "Synthetic custody check: retained bytes match the declared digest.",
    }
    assert client.post(
        evidence_review_url,
        headers={"X-Test-Actor": "synthetic-exception-evidence-custodian"},
        json=custody_review_body,
    ).status_code == 403
    evidence_custody_review = client.post(
        evidence_review_url,
        headers={"X-Test-Actor": "synthetic-custody-reviewer"},
        json=custody_review_body,
    )
    assert evidence_custody_review.status_code == 201, evidence_custody_review.text
    rejected_evidence_bytes = b"synthetic evidence rejected during custody review"
    rejected_evidence_sha256 = hashlib.sha256(rejected_evidence_bytes).hexdigest()
    rejected_evidence_body = {
        **evidence_body,
        "evidence_sha256": rejected_evidence_sha256,
        "label": "synthetic rejected evidence",
        "content_base64": base64.b64encode(rejected_evidence_bytes).decode("ascii"),
    }
    assert client.post(
        evidence_url,
        headers={"X-Test-Actor": "synthetic-rejected-evidence-custodian"},
        json=rejected_evidence_body,
    ).status_code == 201
    rejected_review = client.post(
        f"{evidence_url}/{rejected_evidence_sha256}/review",
        headers={"X-Test-Actor": "synthetic-custody-reviewer-2"},
        json={
            "decision": "reject",
            "decision_reference": "SYNTHETIC-CUSTODY-REVIEW-002",
            "reason": "Synthetic rehearsal: do not cite this sidecar as reviewed evidence.",
        },
    )
    assert rejected_review.status_code == 201, rejected_review.text
    assert rejected_review.json()["status"] == "CUSTODY_REVIEW_REJECTED_INTERNAL"
    assert client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer-3"},
        json={
            **followup_body,
            "decision_reference": "SYNTHETIC-REJECTED-EVIDENCE-001",
            "evidence_sha256": rejected_evidence_sha256,
        },
    ).status_code == 409
    rejected_evidence_disposition = client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer-4"},
        json={
            **followup_body,
            "action": "reconciliation_finding",
            "disposition": "reject_evidence",
            "decision_reference": "SYNTHETIC-REJECTED-EVIDENCE-DISPOSITION-001",
            "note": "Synthetic internal disposition: reject this sidecar after its custody review.",
            "evidence_sha256": rejected_evidence_sha256,
        },
    )
    assert rejected_evidence_disposition.status_code == 201, rejected_evidence_disposition.text
    assert rejected_evidence_disposition.json()["status"] == "DISPOSITION_EVIDENCE_REJECTED_INTERNAL"
    assert rejected_evidence_disposition.json()["evidence_status"] == "CITED_BYTES_REJECTED_AT_CUSTODY"
    retrieved_exception_evidence = client.get(
        evidence_url + f"/{authority_document_digest}",
        headers={"X-Test-Actor": "synthetic-custody-reviewer"},
    )
    assert retrieved_exception_evidence.json()["content_base64"] == evidence_body["content_base64"]
    assert client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-authority-document-custodian"},
        json=followup_body,
    ).status_code == 403
    assert client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-correction-reviewer"},
        json=followup_body,
    ).status_code == 403
    followup_response = client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer"},
        json=followup_body,
    )
    assert followup_response.status_code == 201, followup_response.text
    first_followup = followup_response.json()
    assert first_followup["status"] == "EVIDENCE_REQUEST_RECORDED"
    assert first_followup["source_settlement_status"] == "UNVERIFIED"
    assert first_followup["legal_effect_status"] == "UNVERIFIED"
    assert first_followup["institutional_acceptance_status"] == "UNVERIFIED"
    assert first_followup["evidence_status"] == "CITED_BYTES_AND_CUSTODY_REVIEWED_INTERNAL"
    assert first_followup["evidence_custody_review_sha256"] == evidence_custody_review.json()["review_sha256"]
    assert client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer"},
        json=followup_body,
    ).json()["id"] == first_followup["id"]
    second_followup_response = client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer-2"},
        json={
            **followup_body,
            "action": "reconciliation_finding",
            "disposition": "keep_open",
            "decision_reference": "SYNTHETIC-EXCEPTION-FOLLOWUP-002",
            "note": "Synthetic internal finding: cited authority bytes match the referenced digest only.",
        },
    )
    assert second_followup_response.status_code == 201, second_followup_response.text
    second_followup = second_followup_response.json()
    assert second_followup["sequence"] == 3
    assert second_followup["previous_event_sha256"] == first_followup["event_sha256"]
    assert second_followup["status"] == "DISPOSITION_RETAINED_OPEN"
    third_followup_response = client.post(
        followups_url,
        headers={"X-Test-Actor": "synthetic-exception-reviewer-5"},
        json={
            **followup_body,
            "action": "reconciliation_finding",
            "disposition": "internally_reconciled",
            "decision_reference": "SYNTHETIC-EXCEPTION-FOLLOWUP-003",
            "note": "Synthetic internal outcome: accepted evidence resolves this review question only.",
        },
    )
    assert third_followup_response.status_code == 201, third_followup_response.text
    assert third_followup_response.json()["sequence"] == 4
    assert third_followup_response.json()["status"] == "DISPOSITION_RECONCILED_INTERNAL"
    followup_export = client.get(followups_url).json()
    assert followup_export["current_status_by_exception"][authority_exception["exception_sha256"]] == (
        "DISPOSITION_RECONCILED_INTERNAL"
    )
    assert verify_cash_exception_followups(
        pkg["record"], pkg["sha256"], followup_export
    )["events_verified"] == 4
    assert verify_cash_exception_followups(
        pkg["record"], pkg["sha256"], followup_export
    )["evidence_artifacts_verified"] == 2
    tampered_custody = deepcopy(followup_export)
    tampered_custody["evidence_custody"][0]["content_base64"] = base64.b64encode(b"wrong bytes").decode("ascii")
    with pytest.raises(ValueError, match="evidence bytes differ"):
        verify_cash_exception_followups(pkg["record"], pkg["sha256"], tampered_custody)
    tampered_manifest = deepcopy(followup_export)
    tampered_manifest["evidence_custody"][0]["label"] = "changed label"
    with pytest.raises(ValueError, match="manifest digest differs"):
        verify_cash_exception_followups(pkg["record"], pkg["sha256"], tampered_manifest)
    tampered_followups = deepcopy(followup_export)
    tampered_followups["events"][0]["note"] = "tampered"
    with pytest.raises(ValueError, match="event digest differs"):
        verify_cash_exception_followups(pkg["record"], pkg["sha256"], tampered_followups)
    tampered_disposition = deepcopy(followup_export)
    finding = next(
        event for event in tampered_disposition["events"]
        if event.get("disposition") == "internally_reconciled"
    )
    finding["disposition"] = "seek_correction"
    finding["status"] = "DISPOSITION_CORRECTION_REQUESTED"
    with pytest.raises(ValueError, match="event digest differs"):
        verify_cash_exception_followups(pkg["record"], pkg["sha256"], tampered_disposition)
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine

    async def mutate_followup():
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE abs_cash_exception_followups SET reviewer=reviewer WHERE id=:id"),
                {"id": first_followup["id"]},
            )

    with pytest.raises(DBAPIError):
        client.portal.call(mutate_followup)
    assert summary["cross_component_cash_links"]["exception_count"] == 15
    assert {item["status"] for item in summary["cross_component_cash_links"]["exceptions"]} == {
        "RECEIPT_DISPUTED_NOT_COLLECTED",
        "RECEIPT_DISPUTED_AFTER_ALLOCATION",
        "DUPLICATE_RECEIPT_ALREADY_ALLOCATED",
    }
    packaged_retroactive_exception = next(
        item
        for item in summary["cross_component_cash_links"]["exceptions"]
        if item["status"] == "RECEIPT_DISPUTED_AFTER_ALLOCATION"
    )
    assert packaged_retroactive_exception["prior_remittance_id"] == r2["id"]
    assert packaged_retroactive_exception["prior_amount_cents"] == 2500
    assert summary["distribution_settlement"]["receipt_review_status"] == (
        "ALL_PLANNED_PAYMENTS_REVIEWED_UNVERIFIED"
    )
    assert summary["distribution_settlement"]["planned_cents_by_component"] == {
        "super_senior_principal": 4500
    }
    assert summary["distribution_settlement"]["superseded_plans"] == 1
    assert summary["distribution_settlement"]["current_plans"] == 3
    assert summary["distribution_statement_reconciliation"]["matched_statement_cents"] == 4500
    assert summary["cash_correction_summary"] == {
        "applications_verified": 2,
        "offset_cents": 2500,
        "outstanding_cents": 0,
    }
    assert summary["cash_correction_lifecycle"]["applications_verified"] == 2
    lifecycle_entry = pkg["record"]["cash_correction_lifecycle"]["entries"][0]
    assert [item["period_index"] for item in lifecycle_entry["applications"]] == [6, 7]
    assert lifecycle_entry["origin_exception_binding"]["followup_event_sha256"] == origin_followup.json()["event_sha256"]
    assert any(
        payment["payment_reference"] == "synthetic-offset-adjusted-senior-payment"
        for payment in lifecycle_entry["applications"][1]["period_payout_context"]
    )
    tampered_cash_lifecycle = deepcopy(pkg["record"])
    tampered_cash_lifecycle["cash_correction_lifecycle"]["entries"][0]["applications"][0]["amount_cents"] += 1
    with pytest.raises(ValueError, match="lifecycle manifest differs"):
        verify_cash_correction_lifecycle(tampered_cash_lifecycle)
    rejected_correction = deepcopy(pkg["record"]["cash_corrections"][0])
    rejected_correction["review"]["decision"] = "reject"
    rejected_correction["review"].pop("review_sha256")
    rejected_correction["review"]["review_sha256"] = hashlib.sha256(
        canonical({key: value for key, value in rejected_correction["review"].items() if key != "id"})
    ).hexdigest()
    rejected_correction.update(
        application_status="REVIEW_REJECTED",
        application_count=0,
        applied_cents=0,
        outstanding_cents=rejected_correction["amount_cents"],
    )
    rejected_record = {"cash_corrections": [rejected_correction], "remittances": []}
    rejected_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(rejected_record)
    rejected_manifest = verify_cash_correction_manifest(rejected_record)
    rejected_lifecycle = verify_cash_correction_lifecycle(rejected_record)
    assert rejected_manifest["corrections_verified"] == 1
    assert rejected_manifest["corrections_with_applications"] == 0
    assert rejected_lifecycle["applications_verified"] == 0
    assert rejected_correction["outstanding_cents"] == rejected_correction["amount_cents"]
    empty_correction_record = {"cash_corrections": [], "remittances": []}
    empty_correction_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(
        empty_correction_record
    )
    empty_correction_lifecycle = verify_cash_correction_lifecycle(
        empty_correction_record
    )
    assert empty_correction_lifecycle["corrections_verified"] == 0
    assert empty_correction_lifecycle["applications_verified"] == 0

    # Preserve payout gaps in the correction trace: one missing review is a partial
    # payout context, while removing every review leaves each application awaiting review.
    # This isolated projection scenario adds one planned but unreviewed payment to period 7.
    partial_payout_record = deepcopy(pkg["record"])
    period_7_remittance = next(
        remit for remit in partial_payout_record["remittances"]
        if remit["period_index"] == 7
    )
    period_7_plan = next(
        plan for plan in partial_payout_record["distribution_plans"]
        if plan["row_binding"]["remittance_id"] == period_7_remittance["id"]
    )
    period_7_plan["payments"].append({
        "payment_reference": "synthetic-unreviewed-correction-period-payment",
        "component": "super_senior_principal",
        "amount_cents": 100,
        "beneficiary_reference": "SYNTHETIC-UNREVIEWED-BENEFICIARY",
    })
    plan_core = {
        key: value for key, value in period_7_plan.items()
        if key not in {"id", "row_binding", "plan_sha256"}
    }
    period_7_plan["plan_sha256"] = hashlib.sha256(canonical(plan_core)).hexdigest()
    partial_payout_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(
        partial_payout_record
    )
    verify_cash_correction_lifecycle(partial_payout_record)
    partial_payout_statuses = {
        payout["receipt_review_status"]
        for entry in partial_payout_record["cash_correction_lifecycle"]["entries"]
        for application in entry["applications"]
        for payout in application["period_payout_context"]
    }
    assert "AWAITING_RECEIPT_REVIEW" in partial_payout_statuses
    assert "REVIEWER_ATTESTATION_RECORDED" in partial_payout_statuses
    missing_payout_record = deepcopy(pkg["record"])
    missing_payout_record["distribution_receipt_reviews"] = []
    missing_payout_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(
        missing_payout_record
    )
    verify_cash_correction_lifecycle(missing_payout_record)
    missing_payout_statuses = {
        payout["receipt_review_status"]
        for entry in missing_payout_record["cash_correction_lifecycle"]["entries"]
        for application in entry["applications"]
        for payout in application["period_payout_context"]
    }
    assert missing_payout_statuses == {"AWAITING_RECEIPT_REVIEW"}
    assert summary["distribution_statement_reconciliation"]["exception_cents"] == 25
    assert summary["distribution_evidence_summary"]["statement_exception_count"] == 1
    assert summary["distribution_evidence_summary"]["payments"][0]["evidence_status"] == (
        "RECEIPT_REVIEWED_AND_STATEMENT_MATCHED_UNVERIFIED"
    )
    assert summary["distribution_statement_artifact_bytes_status"] == "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    from packages.reviewer.lifecycle_dossier import _component_report

    lifecycle_abs_summary = _component_report(
        "abs",
        pkg,
        trusted_pubkeys=trusted,
        servicing_sources={},
        cash_receipt_artifacts=cash_artifacts,
        distribution_receipt_artifacts=payout_artifacts,
        distribution_statement_artifacts=statement_artifacts,
        servicing_receipt_trust_bundle=receipt_source_trust,
        servicing_receipt_trust_bundle_sha256=receipt_source_trust_sha256,
        cash_exception_followups=[origin_followups_export, followup_export],
    )
    assert lifecycle_abs_summary["cash_exception_followup_replay"]["origin_followup_links"][0]["status"] == (
        "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED"
    )
    assert lifecycle_abs_summary["distribution_statement_reconciliation"]["exception_cents"] == 25
    assert lifecycle_abs_summary["distribution_statement_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    )
    # Carry the actual origin/current correction exports through the shared
    # dossier archive as well as the direct ABS component verifier. The pinned
    # Stage 0 facility/oracle/replay components make this the same offline
    # envelope used by the operator rehearsal, with the synthetic API packages
    # appended as additional ABS records.
    from packages.reviewer.lifecycle_dossier import create_dossier, verify_dossier

    stage0_path = Path(__file__).resolve().parents[1] / "fixtures/synthetic-lifecycle-dossier-stage0-v8.zip"
    stage0_components = {"facility": [], "abs": [], "oracle": []}
    stage0_sources = []
    stage0_replays = []
    with zipfile.ZipFile(stage0_path) as stage0_archive:
        stage0_manifest = json.loads(stage0_archive.read("manifest.json"))
        for entry in stage0_manifest["components"]:
            component_path = tmp_path / f"shared-{Path(entry['path']).name}"
            component_path.write_bytes(stage0_archive.read(entry["path"]))
            stage0_components[entry["kind"]].append(component_path)
        for entry in stage0_manifest["servicing_sources"]:
            source_path = tmp_path / f"shared-{Path(entry['path']).name}"
            source_path.write_bytes(stage0_archive.read(entry["path"]))
            stage0_sources.append(source_path)
        for entry in stage0_manifest["decision_replays"]:
            replay_path = tmp_path / f"shared-{Path(entry['path']).name}"
            replay_path.write_bytes(stage0_archive.read(entry["path"]))
            stage0_replays.append(replay_path)
        stage0_followup_entries = stage0_manifest.get("cash_exception_followup_exports", [])
        stage0_followups = []
        for entry in stage0_followup_entries:
            export_path = tmp_path / f"shared-{Path(entry['path']).name}"
            export_path.write_bytes(stage0_archive.read(entry["path"]))
            export_value = json.loads(export_path.read_text(encoding="utf-8"))
            stage0_package = next(
                json.loads(path.read_text(encoding="utf-8"))
                for path in stage0_components["abs"]
                if json.loads(path.read_text(encoding="utf-8"))["sha256"] == entry["package_sha256"]
            )
            export_value["package_record"] = stage0_package["record"]
            export_path.write_text(json.dumps(export_value), encoding="utf-8")
            stage0_followups.append(export_path)
    origin_path = tmp_path / "shared-origin-abs.json"
    current_path = tmp_path / "shared-current-abs.json"
    origin_path.write_text(json.dumps(origin_package), encoding="utf-8")
    current_path.write_text(json.dumps(pkg), encoding="utf-8")
    stage0_components["abs"].extend([origin_path, current_path])
    origin_export_path = tmp_path / "shared-origin-followups.json"
    current_export_path = tmp_path / "shared-current-followups.json"
    origin_export_path.write_text(json.dumps(origin_followups_export), encoding="utf-8")
    current_export_path.write_text(json.dumps(followup_export), encoding="utf-8")
    stage0_followups.extend([origin_export_path, current_export_path])
    stage0_receipt = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-repayment-receipt.bin"
    stage0_distribution_receipt = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-distribution-receipt.bin"
    stage0_statement = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-v8-payout-statement.csv"
    disbursement_trust_path = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-disbursement-trust.json"
    disbursement_trust_sha = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-disbursement-trust.sha256"
    receipt_trust_path = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-receipt-trust.json"
    receipt_trust_sha = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-receipt-trust.sha256"
    from packages.servicing.disbursement_authorization import load_pinned_trust_bundle
    from packages.servicing.receipt_attestation import load_pinned_trust_bundle as load_receipt_trust_bundle

    stage0_disbursement_trust_sha = disbursement_trust_sha.read_text().strip()
    stage0_receipt_trust_sha = receipt_trust_sha.read_text().strip()
    stage0_disbursement_trust = load_pinned_trust_bundle(disbursement_trust_path, stage0_disbursement_trust_sha)
    stage0_receipt_trust = load_receipt_trust_bundle(receipt_trust_path, stage0_receipt_trust_sha)
    combined_receipt_trust = {
        "format": stage0_receipt_trust["format"],
        "keys": sorted(
            [*stage0_receipt_trust["keys"], *receipt_source_trust["keys"]],
            key=lambda item: item["key_id"],
        ),
    }
    combined_receipt_trust_sha = hashlib.sha256(
        receipt_canonical_json(combined_receipt_trust)
    ).hexdigest()
    shared_dossier = tmp_path / "shared-cross-package-lifecycle.zip"
    create_dossier(
        stage0_components["facility"], stage0_components["abs"], stage0_components["oracle"],
        stage0_sources, shared_dossier,
        decision_replay_paths=stage0_replays,
        decision_replay_trust_bundle_sha256=(Path(__file__).resolve().parents[1] / "fixtures/synthetic-lifecycle-dossier-stage0-v8-replay-trust.sha256").read_text().strip(),
        facility_receipt_artifacts={hashlib.sha256(stage0_receipt.read_bytes()).hexdigest(): stage0_receipt},
        cash_receipt_artifacts={hashlib.sha256(stage0_receipt.read_bytes()).hexdigest(): stage0_receipt, **cash_artifacts},
        distribution_receipt_artifacts={hashlib.sha256(stage0_distribution_receipt.read_bytes()).hexdigest(): stage0_distribution_receipt, **payout_artifacts},
        distribution_statement_artifacts={hashlib.sha256(stage0_statement.read_bytes()).hexdigest(): stage0_statement, **statement_artifacts},
        disbursement_authorization_trust_bundle=stage0_disbursement_trust,
        disbursement_authorization_trust_bundle_sha256=stage0_disbursement_trust_sha,
        servicing_receipt_trust_bundle=combined_receipt_trust,
        servicing_receipt_trust_bundle_sha256=combined_receipt_trust_sha,
        cash_exception_followup_paths=stage0_followups,
    )
    shared_report = verify_dossier(
        shared_dossier,
        decision_replay_trust_bundle_sha256=(Path(__file__).resolve().parents[1] / "fixtures/synthetic-lifecycle-dossier-stage0-v8-replay-trust.sha256").read_text().strip(),
        facility_receipt_artifacts={hashlib.sha256(stage0_receipt.read_bytes()).hexdigest(): stage0_receipt},
        cash_receipt_artifacts={hashlib.sha256(stage0_receipt.read_bytes()).hexdigest(): stage0_receipt, **cash_artifacts},
        distribution_receipt_artifacts={hashlib.sha256(stage0_distribution_receipt.read_bytes()).hexdigest(): stage0_distribution_receipt, **payout_artifacts},
        distribution_statement_artifacts={hashlib.sha256(stage0_statement.read_bytes()).hexdigest(): stage0_statement, **statement_artifacts},
        disbursement_authorization_trust_bundle=stage0_disbursement_trust,
        disbursement_authorization_trust_bundle_sha256=stage0_disbursement_trust_sha,
        servicing_receipt_trust_bundle=combined_receipt_trust,
        servicing_receipt_trust_bundle_sha256=combined_receipt_trust_sha,
    )
    shared_abs_results = [
        item["verification"] for item in shared_report["verification"] if item["kind"] == "abs"
    ]
    shared_current = next(
        result for result in shared_abs_results
        if result.get("cash_correction_lifecycle", {}).get("corrections_verified") == 1
    )
    assert shared_current["cash_exception_followup_replay"]["events_verified"] == 4
    assert shared_current["cash_exception_followup_replay"]["origin_followup_links"][0]["status"] == (
        "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED"
    )
    trace_report = shared_current["cash_exception_lifecycle_trace"]
    assert trace_report["trace_count"] == 1
    assert trace_report["replayed_count"] == 1
    trace = trace_report["traces"][0]
    assert trace["trace_status"] == "COMPLETE_INTERNAL_TRACE"
    trace_core = {key: value for key, value in trace.items() if key != "trace_sha256"}
    assert hashlib.sha256(canonical(trace_core)).hexdigest() == trace["trace_sha256"]
    assert trace["origin_exception_row"]["status"] == "RECEIPT_DISPUTED_AFTER_ALLOCATION"
    assert trace["followup_event"]["action"] == "reconciliation_finding"
    assert trace["exception_disposition"] == "seek_correction"
    assert trace["evidence_custody"][0]["custody_review_status"] == "CUSTODY_REVIEW_ACCEPTED_INTERNAL"
    assert trace["correction_review_sha256"] is not None
    assert [item["amount_cents"] for item in trace["applications"]] == [1000, 1500]
    assert all(
        payout["receipt_review_status"] == "REVIEWER_ATTESTATION_RECORDED"
        and payout["statement_lines"][0]["status"] == "MATCHED_UNVERIFIED"
        for application in trace["applications"]
        for payout in application["period_payout_context"]
    )
    tampered_trace = deepcopy(trace)
    tampered_trace["applications"][0]["amount_cents"] += 1
    tampered_trace_core = {key: value for key, value in tampered_trace.items() if key != "trace_sha256"}
    assert hashlib.sha256(canonical(tampered_trace_core)).hexdigest() != trace["trace_sha256"]
    assert shared_current["cash_correction_lifecycle"]["applications_verified"] == 2
    assert shared_current["facility_member_coverage"]["status"] == (
        "POOL_MEMBER_FACILITY_EVIDENCE_INCOMPLETE"
    )
    assert len(shared_current["facility_member_coverage"]["missing_deal_ids"]) == 3
    with zipfile.ZipFile(shared_dossier) as archive:
        shared_manifest = json.loads(archive.read("manifest.json"))
        current_followup_entry = next(
            item for item in shared_manifest["cash_exception_followup_exports"]
            if item["package_sha256"] == pkg["sha256"]
        )
        tampered_shared_dossier = tmp_path / "shared-cross-package-lifecycle-tampered.zip"
        with zipfile.ZipFile(tampered_shared_dossier, "w", compression=zipfile.ZIP_DEFLATED) as changed:
            for name in archive.namelist():
                payload = archive.read(name)
                if name == current_followup_entry["path"]:
                    payload += b" "
                changed.writestr(name, payload)
    with pytest.raises(ValueError, match="follow-up digest differs"):
        verify_dossier(tampered_shared_dossier)
    assert summary["distribution_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    legacy_pkg = deepcopy(pkg)
    legacy_pkg["record"]["format"] = "computecredit-abs-trustee/1"
    legacy_pkg["record"].pop("cash_allocation_witness")
    legacy_pkg["record"].pop("distribution_plans")
    legacy_pkg["record"].pop("distribution_receipt_reviews")
    legacy_pkg["record"].pop("distribution_statements")
    legacy_pkg["record"]["pool"].pop("id")
    legacy_pkg.pop("attestation", None)
    legacy_pkg.pop("attestations", None)
    legacy_pkg.pop("quorum_status", None)
    legacy_pkg["sha256"] = hashlib.sha256(
        canonical(legacy_pkg["record"])
    ).hexdigest()
    legacy_summary = verify_abs_package(
        legacy_pkg, require_cash_receipt_artifacts=False
    )
    assert legacy_summary["format"] == "computecredit-abs-trustee/1"
    assert legacy_summary["cash_allocation_witness"] is None
    legacy_v7 = deepcopy(pkg)
    legacy_v7["record"]["format"] = "computecredit-abs-trustee/7"
    legacy_v7["record"].pop("cash_correction_lifecycle")
    legacy_v7["record"].pop("cash_exception_ledger")
    legacy_v7["record"]["cash_exception_ledger"] = build_cash_exception_ledger(
        legacy_v7["record"],
        package_sha256=hashlib.sha256(canonical(legacy_v7["record"])).hexdigest(),
    )
    legacy_v7["sha256"] = hashlib.sha256(canonical(legacy_v7["record"])).hexdigest()
    legacy_v7.pop("attestation", None)
    legacy_v7.pop("attestations", None)
    legacy_v7.pop("quorum_status", None)
    legacy_v7_summary = verify_abs_package(
        legacy_v7,
        require_cash_receipt_artifacts=False,
        require_distribution_receipt_artifacts=False,
        require_distribution_statement_artifacts=False,
        require_facility_receipt_artifacts=False,
        require_facility_recovery_receipt_artifacts=False,
    )
    assert legacy_v7_summary["format"] == "computecredit-abs-trustee/7"
    assert "LEGACY_PACKAGE_WITHOUT_CASH_CORRECTION_LIFECYCLE_MANIFEST" in (
        legacy_v7_summary["cash_correction_lifecycle"]["scope"]
    )
    assert summary["cash_source_manifests_bound"] == 8
    assert summary["cross_component_cash_links"]["facility_packages_supplied"] == 3
    assert summary["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 3,
        "RECEIPT_STATUS_MISMATCH": 1,
    }
    linked_servicing_cash = [
        link for link in summary["cross_component_cash_links"]["links"]
        if link["source_type"] == "servicing_repay"
    ]
    assert linked_servicing_cash
    assert all(
        link["draw_permission_lineage"]["draw_review_id"]
        and link["draw_permission_lineage"]["status"] in {
            "DRAW_PERMISSION_REPORT_DIGEST_MATCHED",
            "DRAW_PERMISSION_REPORT_NOT_RECORDED",
            "DRAW_AUTHORIZATION_NOT_FOUND",
        }
        for link in linked_servicing_cash
    )
    linked_payment = summary["distribution_evidence_summary"]["payments"][0]
    assert linked_payment["remittance_id"] == r2["id"]
    assert linked_payment["remittance_cash_sources"]
    assert {
        source["facility_link_status"]
        for source in linked_payment["remittance_cash_sources"]
    } == {"RECEIPT_STATUS_MISMATCH"}
    assert all(
        package["servicing_receipt_review_signature_statuses"]
        == ["LEGACY_UNSIGNED_REVIEW"]
        for package in summary["facility_package_verifications"]
    )
    assert any(
        status.startswith("SYNTHETIC_SOURCE_SIGNATURE_VERIFIED")
        for package in summary["facility_package_verifications"]
        for status in package["servicing_receipt_source_signature_statuses"]
    )
    package_path = tmp_path / "investor-package.json"
    package_path.write_text(json.dumps(pkg), encoding="utf-8")
    followup_path = tmp_path / "cash-exception-followups.json"
    followup_bundle = [origin_followups_export, followup_export]
    followup_path.write_text(json.dumps(followup_bundle), encoding="utf-8")
    cli_args = [str(package_path)]
    cli_args.extend(["--cash-exception-followups", str(followup_path)])
    for digest, path in payout_artifacts.items():
        cli_args.extend(["--distribution-receipt", f"{digest}={path}"])
    for digest, path in statement_artifacts.items():
        cli_args.extend(["--distribution-statement", f"{digest}={path}"])
    for digest, path in cash_artifacts.items():
        cli_args.extend(["--cash-receipt", f"{digest}={path}"])
    cli_args.extend([
        "--cash-correction-evidence",
        f"{correction_body['basis_evidence_sha256']}={correction_basis_path}",
        "--cash-correction-authority-document",
        f"{authority_document_digest}={authority_document_path}",
    ])
    cli_args.extend([
        "--abs-correction-authorization-trust-bundle",
        str(correction_auth_trust_path),
        "--abs-correction-authorization-trust-bundle-sha256",
        correction_auth_trust_sha256,
    ])
    cli_args.extend([
        "--servicing-receipt-trust-bundle", str(receipt_source_trust_path),
        "--servicing-receipt-trust-bundle-sha256", receipt_source_trust_sha256,
    ])
    for index, facility_package in enumerate(facility_packages):
        facility_path = tmp_path / f"facility-{index}.json"
        facility_path.write_text(json.dumps(facility_package), encoding="utf-8")
        cli_args.extend(["--facility-file", str(facility_path)])
    assert verify_abs_cli(cli_args) == 1
    assert "Required servicing receipt artifacts" in capsys.readouterr().err
    assert verify_abs_cli(
        [*cli_args, "--allow-missing-facility-receipts"]
    ) == 0
    facility_inspection = json.loads(capsys.readouterr().out)
    assert {
        item["receipt_artifact_bytes_status"]
        for item in facility_inspection["facility_package_verifications"]
    } == {"NOT_SUPPLIED_OR_INCOMPLETE"}
    for digest, path in facility_receipt_artifacts.items():
        cli_args.extend(["--facility-receipt", f"{digest}={path}"])
    assert verify_abs_cli(cli_args) == 0
    cli_summary = json.loads(capsys.readouterr().out)
    assert cli_summary["cash_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    assert cli_summary["cash_exception_followup_replay"]["events_verified"] == 4
    assert cli_summary["cash_exception_followup_replay"]["current_status_by_exception"][
        authority_exception["exception_sha256"]
    ] == "DISPOSITION_RECONCILED_INTERNAL"
    assert cli_summary["cash_exception_followup_replay"]["origin_followup_links"][0]["status"] == (
        "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED"
    )
    assert cli_summary["cash_correction_evidence"][0]["source_authorization_verification"]["trust_bundle_sha256"] == correction_auth_trust_sha256
    assert cli_summary["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 3,
        "RECEIPT_STATUS_MISMATCH": 1,
    }
    assert {
        item["receipt_artifact_bytes_status"]
        for item in cli_summary["facility_package_verifications"]
    } == {"ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"}
    assert sum(
        len(item["receipt_artifact_checks"])
        for item in cli_summary["facility_package_verifications"]
    ) == 5

    # Tampering with a single cent in the sealed remittance must fail offline replay.
    tampered = deepcopy(pkg)
    tampered["record"]["remittances"][0]["collected_cash_cents"] += 1
    with pytest.raises(ValueError, match="digest"):
        verify_abs_package(tampered)

    # Even a consistently re-sealed package cannot silently omit a source's global owner.
    tampered_witness = deepcopy(pkg)
    witness = tampered_witness["record"]["cash_allocation_witness"]
    witness["entries"].pop()
    witness["entry_count"] = len(witness["entries"])
    witness_core = {key: value for key, value in witness.items() if key != "sha256"}
    witness["sha256"] = hashlib.sha256(canonical(witness_core)).hexdigest()
    tampered_witness["sha256"] = hashlib.sha256(
        canonical(tampered_witness["record"])
    ).hexdigest()
    with pytest.raises(ValueError, match="missing or misallocated"):
        verify_abs_package(
            tampered_witness,
            require_cash_receipt_artifacts=False,
        )

    tampered_distribution = deepcopy(pkg)
    distribution = tampered_distribution["record"]["distribution_plans"][-1]
    distribution["payments"][0]["amount_cents"] -= 1
    distribution_core = {
        key: value
        for key, value in distribution.items()
        if key not in {"id", "row_binding", "plan_sha256"}
    }
    distribution["plan_sha256"] = hashlib.sha256(
        canonical(distribution_core)
    ).hexdigest()
    tampered_distribution["sha256"] = hashlib.sha256(
        canonical(tampered_distribution["record"])
    ).hexdigest()
    with pytest.raises(ValueError, match="waterfall obligations"):
        verify_abs_package(
            tampered_distribution,
            require_cash_receipt_artifacts=False,
            require_distribution_receipt_artifacts=False,
        )


def test_rvi_receipt_review_flows_to_abs_with_facility_linkage(
    client, monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"settlement-reviewer": "review-token"}))
    base, _, _, _ = reserved_draw(client)
    second_base, _, _, _ = reserved_draw(client)
    deal_id = base.split("/")[-1]
    second_deal_id = second_base.split("/")[-1]
    day = str(date.today() - timedelta(days=20))
    synthetic_sku = "RVI-SYNTHETIC-REJECT"
    _seed_locked_oracle_print(client, "resale_ltv", synthetic_sku, day, 30.0)
    synthetic_remark = client.post(
        base + "/collateral-remarks",
        json=dict(
            reference="rvi-synthetic-re-mark",
            sku=synthetic_sku,
            oracle_day=day,
            unit_count=1,
            sale_proceeds_cents=3000,
            rvi_floor_cents=4500,
        ),
    )
    assert synthetic_remark.status_code == 201, synthetic_remark.text
    synthetic_claim = synthetic_remark.json()["rvi_claim"]
    denied = client.post(
        f"{base}/collateral-remarks/rvi-synthetic-re-mark/verify-rvi-receipt",
        headers={"Authorization": "Bearer review-token"},
        json=dict(
            receipt_reference="synthetic-rvi-receipt",
            source_identity="SYNTHETIC-SOURCE",
            source_authority="SYNTHETIC-TEST",
            evidence_sha256=hashlib.sha256(b"synthetic RVI receipt").hexdigest(),
            settled_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            amount_cents=synthetic_claim["rvi_payout_cents"],
        ),
    )
    assert denied.status_code == 409

    legacy_sku = "RVI-LEGACY-UNVERIFIED"

    async def add_legacy_print():
        async with Session() as session:
            session.add(
                Print(
                    family="resale_ltv",
                    sku=legacy_sku,
                    day=day,
                    data={
                        "value": 30.0,
                        "locked": True,
                        "synthetic": False,
                        "manifest": "legacy-print-without-review-provenance",
                    },
                )
            )
            await session.commit()

    client.portal.call(add_legacy_print)
    legacy_remark = client.post(
        base + "/collateral-remarks",
        json=dict(
            reference="rvi-legacy-re-mark",
            sku=legacy_sku,
            oracle_day=day,
            unit_count=1,
            sale_proceeds_cents=3000,
            rvi_floor_cents=4500,
        ),
    )
    assert legacy_remark.status_code == 409
    assert "lacks complete permissioned review provenance" in legacy_remark.text

    sku = "RVI-REVIEWED-PATH"
    permission_private = Ed25519PrivateKey.from_private_bytes(b"\x71" * 32)
    permission_public = permission_private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    permission_key_id = hashlib.sha256(permission_public).hexdigest()[:16]
    permission_trust = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{
            "key_id": permission_key_id,
            "grantor_reference": "synthetic-test-grantor",
            "public_key_hex": permission_public.hex(),
            "status": "active",
        }],
    }
    permission_trust_bytes = json.dumps(
        permission_trust, sort_keys=True, separators=(",", ":")
    ).encode()
    permission_trust_sha256 = hashlib.sha256(permission_trust_bytes).hexdigest()
    permission_evidence_sha256 = hashlib.sha256(b"synthetic observed sale evidence").hexdigest()
    permission_claim = {
        "grantor": "synthetic-test-grantor",
        "permission_reference": "synthetic-rvi-permission",
        "permission_sha256": hashlib.sha256(b"synthetic permission instrument").hexdigest(),
        "covers_evidence_sha256": permission_evidence_sha256,
        "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": "2020-01-01",
        "expires_on": "2035-01-01",
    }
    from packages.oracle.permission import (
        canonical_permission_bytes,
        verify_permission_attestation,
    )

    permission_claim["attestation"] = {
        "key_id": permission_key_id,
        "signer_reference": "synthetic-test-grantor",
        "signature": permission_private.sign(
            canonical_permission_bytes(permission_claim)
        ).hex(),
    }
    permission_verification = verify_permission_attestation(
        permission_claim,
        permission_trust,
        expected_bundle_sha256=permission_trust_sha256,
    ) | {"trust_bundle_bytes_b64": base64.b64encode(permission_trust_bytes).decode("ascii")}

    async def add_permissioned_print():
        async with Session() as session:
            source_deal = Deal(
                name="Synthetic observed sale source facility",
                data={"principal": 1000, "annual_revenue": 1000},
            )
            session.add(source_deal)
            await session.flush()
            case = Case(
                deal_id=source_deal.id,
                trigger="borrower_default",
                data={"synthetic": True},
            )
            session.add(case)
            await session.flush()
            disposition = RecoveryDisposition(
                deal_id=source_deal.id,
                case_id=case.id,
                reference="synthetic-permissioned-print-sale",
                data={"synthetic": True},
            )
            session.add(disposition)
            await session.flush()
            observation = RecoverySaleObservation(
                deal_id=source_deal.id,
                disposition_id=disposition.id,
                permission_sha256=permission_claim["permission_sha256"],
                sku=sku,
                participant="synthetic-observed-participant",
                sale_day=date.today() - timedelta(days=21),
                quantity=1,
                proceeds_cents=3000,
                synthetic=False,
                data={
                    "input": {"permission_evidence": permission_claim},
                    "evidence_sha256": permission_evidence_sha256,
                    "permission_attestation_verification": permission_verification,
                },
            )
            session.add(observation)
            await session.flush()
            session.add(
                Print(
                    family="resale_ltv",
                    sku=sku,
                    day=day,
                    data={
                        "value": 30.0,
                        "volume": 100.0,
                        "participants": 10,
                        "window_days": 3,
                        "max_share_pct": 10.0,
                        "locked": True,
                        "synthetic": False,
                        "manifest": hashlib.sha256(
                            b"test permissioned print manifest"
                        ).hexdigest(),
                        "volume": 100.0,
                        "participants": 10,
                        "max_share_pct": 10.0,
                        "permission_status": "REVIEWED_PERMISSION_CLAIM",
                        "credit_decision_use_status": "DECLARED_FOR_ALL_SOURCES",
                        "anonymize_use_status": "DECLARED_FOR_ALL_SOURCES",
        "permission_attestation_status": "VERIFIED_FOR_ALL_SOURCES",
        "permission_trust_bundle_sha256": "d" * 64,
                            "source_observation_ids": [observation.id],
                        "source_reconciliation_sha256": hashlib.sha256(
                            b"synthetic test reconciliation"
                        ).hexdigest(),
                        "source_reviews": [
                            {
                                    "observation_id": observation.id,
                                "review_id": "synthetic-review-one",
                                "reviewer": "synthetic-reviewer-one",
                                "decision": "accept",
                                "observation_sha256": hashlib.sha256(
                                    b"synthetic observation"
                                ).hexdigest(),
                                "evidence_reference": "synthetic review evidence 1",
                            },
                            {
                                    "observation_id": observation.id,
                                "review_id": "synthetic-review-two",
                                "reviewer": "synthetic-reviewer-two",
                                "decision": "accept",
                                "observation_sha256": hashlib.sha256(
                                    b"synthetic observation"
                                ).hexdigest(),
                                "evidence_reference": "synthetic review evidence 2",
                            },
                        ],
                    },
                )
            )
            await session.commit()

    client.portal.call(add_permissioned_print)
    remark = client.post(
        base + "/collateral-remarks",
        json=dict(
            reference="rvi-reviewed-re-mark",
            sku=sku,
            oracle_day=day,
            unit_count=1,
            sale_proceeds_cents=3000,
            rvi_floor_cents=4500,
        ),
    )
    assert remark.status_code == 201, remark.text
    claim = remark.json()["rvi_claim"]
    receipt_bytes = b"synthetic test only: separate RVI receipt"
    review = client.post(
        f"{base}/collateral-remarks/rvi-reviewed-re-mark/verify-rvi-receipt",
        headers={"Authorization": "Bearer review-token"},
        json=dict(
            receipt_reference="rvi-receipt-reviewed-01",
            source_identity="SYNTHETIC-TEST-SOURCE",
            source_authority="SYNTHETIC-TEST-FIXTURE",
            evidence_sha256=hashlib.sha256(receipt_bytes).hexdigest(),
            settled_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            amount_cents=claim["rvi_payout_cents"],
        ),
    )
    assert review.status_code == 201, review.text
    assert review.json()["status"] == "REVIEWER_ATTESTATION_RECORDED"

    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from apps.api.db import engine

    async def attempt_mutation(statement):
        async with engine.begin() as conn:
            await conn.execute(text(statement))

    for statement in [
        "UPDATE rvi_receipt_reviews SET receipt_reference=receipt_reference",
        "DELETE FROM rvi_receipt_reviews",
    ]:
        with pytest.raises(DBAPIError):
            client.portal.call(attempt_mutation, statement)

    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="RVI-Receipt-Review-ABS-Test",
            deal_ids=[deal_id, second_deal_id],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    )
    assert pool.status_code == 201, pool.text
    remit_base = f"/api/v1/portfolio/abs-pools/{pool.json()['id']}/remittances"
    collected = client.post(
        remit_base + "/collect",
        json=dict(period_ref="2026-12", servicing_fee_bps=0, super_senior_coupon_bps=0, mezzanine_coupon_bps=0),
    )
    assert collected.status_code == 201, collected.text
    source = collected.json()["cash_sources"][0]
    assert source["source_type"] == "rvi_payout"
    assert source["receipt_status"] == "REVIEWER_ATTESTATION_RECORDED"
    assert source["remark_reference"] == "rvi-reviewed-re-mark"
    assert source["amount_cents"] == claim["rvi_payout_cents"]

    package = client.get(remit_base + "/investor-package").json()
    trusted = {
        key["public_key_hex"]
        for key in client.get("/api/v1/attestations/public-keys").json()["keys"]
    }
    facility_packages = []
    for deal_base in (base, second_base):
        sealed_id = client.post(deal_base + "/facility-files", json={}).json()["id"]
        facility_packages.append(
            client.get(deal_base + "/facility-files/" + sealed_id).json()
        )
    verified = verify_abs_package(
        package,
        trusted_pubkeys=trusted,
        facility_packages=facility_packages,
        require_cash_receipt_artifacts=False,
    )
    assert verified["receipt_status_cents"] == {
        "REVIEWER_ATTESTATION_RECORDED": claim["rvi_payout_cents"]
    }
    assert verified["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1
    }

    package_path = tmp_path / "abs-package.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    assert verify_abs_cli([str(package_path)]) == 1
    assert "Required cash receipt artifacts" in capsys.readouterr().err
    assert verify_abs_cli(
        [str(package_path), "--allow-missing-cash-receipts"]
    ) == 0
    inspection_result = json.loads(capsys.readouterr().out)
    assert inspection_result["cash_receipt_artifact_bytes_status"] == (
        "NOT_SUPPLIED_OR_INCOMPLETE"
    )

    receipt_path = tmp_path / "cash-receipt.bin"
    receipt_path.write_bytes(receipt_bytes)
    args = [
        str(package_path),
        "--cash-receipt",
        f"{hashlib.sha256(receipt_bytes).hexdigest()}={receipt_path}",
    ]
    for facility_package in facility_packages:
        facility_path = tmp_path / f"facility-{len(list(tmp_path.glob('facility-*.json')))}.json"
        facility_path.write_text(json.dumps(facility_package), encoding="utf-8")
        args.extend(["--facility-file", str(facility_path)])
    assert verify_abs_cli(args) == 0
    cli_result = json.loads(capsys.readouterr().out)
    assert cli_result["cash_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
