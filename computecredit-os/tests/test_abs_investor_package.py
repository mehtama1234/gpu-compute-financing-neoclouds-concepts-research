"""End-to-end test: Ledger-Collected ABS Remittances -> Sealed Investor Package -> Offline Rating-Agency Replay."""

from copy import deepcopy
from datetime import date, timedelta
from datetime import datetime, timezone
import hashlib
import json
import pytest

from packages.reviewer.verify_abs import main as verify_abs_cli, verify_abs_package
from apps.api.draws import canonical
from apps.api import abs_trustee
from test_credit_controls import _seed_locked_oracle_print
from apps.api.db import Print, Session
from test_facility import post_command, reserved_draw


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
    deal_1 = base_1.split("/")[-1]
    deal_2 = base_2.split("/")[-1]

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

    # 2. Pool both facilities into an ABS structure
    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-ClosedLoop-2026",
            deal_ids=[deal_1, deal_2],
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
    assert pkg["record"]["format"] == "computecredit-abs-trustee/4"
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
    for base in (base_1, base_2):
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
    }
    facility_receipt_artifacts = receipt_artifacts
    payout_artifacts = {
        payout_digest: payout_path,
        p4_payout_digest: p4_payout_path,
    }
    statement_artifacts = {
        statement_import.json()["source_sha256"]: statement_path,
        p4_statement_import.json()["source_sha256"]: p4_statement_path,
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
    )
    assert summary["verified"] is True
    assert summary["signer_trust_established"] is True
    assert summary["periods_verified"] == 5
    assert summary["receipts_reconciled"] == 2
    assert summary["collected_cash_cents"] == 4000
    assert summary["receipt_status_cents"] == {
        "REVIEWER_ATTESTATION_RECORDED": 4000
    }
    assert summary["cash_allocation_witness"] == {
        "entries_verified": 2,
        "pool_sources_verified": 2,
    }
    assert summary["cross_component_cash_links"]["exception_count"] == 6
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
        "super_senior_principal": 4000
    }
    assert summary["distribution_settlement"]["superseded_plans"] == 1
    assert summary["distribution_settlement"]["current_plans"] == 2
    assert summary["distribution_statement_reconciliation"]["matched_statement_cents"] == 4000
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
    )
    assert lifecycle_abs_summary["distribution_statement_reconciliation"]["exception_cents"] == 25
    assert lifecycle_abs_summary["distribution_statement_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    )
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
    assert summary["cash_source_manifests_bound"] == 5
    assert summary["cross_component_cash_links"]["facility_packages_supplied"] == 2
    assert summary["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1,
        "RECEIPT_STATUS_MISMATCH": 1,
    }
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
    cli_args = [str(package_path)]
    for digest, path in payout_artifacts.items():
        cli_args.extend(["--distribution-receipt", f"{digest}={path}"])
    for digest, path in statement_artifacts.items():
        cli_args.extend(["--distribution-statement", f"{digest}={path}"])
    for digest, path in cash_artifacts.items():
        cli_args.extend(["--cash-receipt", f"{digest}={path}"])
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
    assert cli_summary["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1,
        "RECEIPT_STATUS_MISMATCH": 1,
    }
    assert {
        item["receipt_artifact_bytes_status"]
        for item in cli_summary["facility_package_verifications"]
    } == {"ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"}
    assert sum(
        len(item["receipt_artifact_checks"])
        for item in cli_summary["facility_package_verifications"]
    ) == 3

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
    assert legacy_remark.status_code == 201, legacy_remark.text
    legacy_claim = legacy_remark.json()["rvi_claim"]
    legacy_review = client.post(
        f"{base}/collateral-remarks/rvi-legacy-re-mark/verify-rvi-receipt",
        headers={"Authorization": "Bearer review-token"},
        json=dict(
            receipt_reference="legacy-rvi-receipt",
            source_identity="SYNTHETIC-TEST-SOURCE",
            source_authority="SYNTHETIC-TEST-FIXTURE",
            evidence_sha256=hashlib.sha256(b"legacy RVI test").hexdigest(),
            settled_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            amount_cents=legacy_claim["rvi_payout_cents"],
        ),
    )
    assert legacy_review.status_code == 409

    sku = "RVI-REVIEWED-PATH"

    async def add_permissioned_print():
        async with Session() as session:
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
                        "source_observation_ids": ["synthetic-test-observation"],
                        "source_reconciliation_sha256": hashlib.sha256(
                            b"synthetic test reconciliation"
                        ).hexdigest(),
                        "source_reviews": [
                            {
                                "observation_id": "synthetic-test-observation",
                                "review_id": "synthetic-review-one",
                                "reviewer": "synthetic-reviewer-one",
                                "decision": "accept",
                                "observation_sha256": hashlib.sha256(
                                    b"synthetic observation"
                                ).hexdigest(),
                                "evidence_reference": "synthetic review evidence 1",
                            },
                            {
                                "observation_id": "synthetic-test-observation",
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
