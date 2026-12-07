from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import ValidationError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from apps.api.draws import canonical
from apps.api.oracle import (
    RecoveryDataRights,
    RecoveryObservationInput,
    permission_covers_sale_and_publication,
    permission_covers_sale_evidence,
)
from packages.oracle.recovery import has_permissioned_review_provenance
from packages.reviewer.verify_oracle import (
    cross_reconcile_recovery_witness_facilities,
    is_real_recovery_disposition,
    observation_evidence_metadata_matches,
    permission_covers_recovery_window,
    verify_oracle_bundle,
    verify_recovery_witness,
)


def test_permission_dates_must_cover_sale_and_publication_days():
    sale_day = date(2025, 1, 3)
    publication_day = date(2025, 1, 4)
    permission = RecoveryDataRights(
        grantor="fictional-grantor",
        permission_reference="synthetic-permission-001",
        permission_sha256="a" * 64,
        covers_evidence_sha256="b" * 64,
        allowed_uses=["retain", "anonymize", "index", "credit_decision"],
        effective_on=date(2024, 1, 1),
        expires_on=date(2025, 1, 3),
    )

    assert not permission_covers_sale_and_publication(
        permission, sale_day, publication_day
    )
    assert permission_covers_sale_and_publication(
        permission, sale_day, sale_day
    )
    assert permission_covers_sale_evidence(permission, "b" * 64)
    assert not permission_covers_sale_evidence(permission, "c" * 64)


def test_permissioned_oracle_provenance_rejects_nonpositive_share():
    observation_digest = "a" * 64
    tick = {
        "synthetic": False,
        "locked": True,
        "permission_status": "REVIEWED_PERMISSION_CLAIM",
        "credit_decision_use_status": "DECLARED_FOR_ALL_SOURCES",
        "anonymize_use_status": "DECLARED_FOR_ALL_SOURCES",
        "permission_attestation_status": "VERIFIED_FOR_ALL_SOURCES",
        "permission_trust_bundle_sha256": "d" * 64,
        "manifest": "b" * 64,
        "value": 50_000,
        "volume": 100,
        "participants": 10,
        "max_share_pct": 10,
        "source_reconciliation_sha256": "c" * 64,
        "source_observation_ids": ["observation-1"],
        "source_reviews": [
            {
                "observation_id": "observation-1",
                "review_id": "review-1",
                "reviewer": "reviewer-1",
                "decision": "accept",
                "evidence_reference": "evidence-1",
                "observation_sha256": observation_digest,
            },
            {
                "observation_id": "observation-1",
                "review_id": "review-2",
                "reviewer": "reviewer-2",
                "decision": "accept",
                "evidence_reference": "evidence-1",
                "observation_sha256": observation_digest,
            },
        ],
    }
    assert has_permissioned_review_provenance(tick)
    missing_decision_right = deepcopy(tick)
    missing_decision_right.pop("credit_decision_use_status")
    assert not has_permissioned_review_provenance(missing_decision_right)
    missing_anonymize_right = deepcopy(tick)
    missing_anonymize_right.pop("anonymize_use_status")
    assert not has_permissioned_review_provenance(missing_anonymize_right)
    for invalid_share in (0, -0.1, float("nan")):
        malformed = deepcopy(tick)
        malformed["max_share_pct"] = invalid_share
        assert not has_permissioned_review_provenance(malformed)


def test_offline_permission_window_covers_sale_and_print_dates():
    sale_day = date(2025, 1, 3)
    print_day = date(2025, 1, 5)

    assert permission_covers_recovery_window(
        date(2025, 1, 3), date(2025, 1, 5), sale_day, print_day
    )
    assert not permission_covers_recovery_window(
        date(2025, 1, 4), date(2025, 1, 8), sale_day, print_day
    )
    assert not permission_covers_recovery_window(
        date(2024, 12, 1), date(2025, 1, 4), sale_day, print_day
    )


def test_offline_oracle_requires_explicitly_real_recovery_disposition():
    real_data = {
        "synthetic": False,
        "proceeds_status": "REPORTED_UNVERIFIED",
        "source_sha256": "a" * 64,
    }
    assert is_real_recovery_disposition({"data": real_data})
    assert not is_real_recovery_disposition({"data": {"synthetic": True}})
    assert not is_real_recovery_disposition({"data": {}})
    assert not is_real_recovery_disposition({})
    assert not is_real_recovery_disposition(
        {"data": dict(real_data, proceeds_status="SYNTHETIC_SCENARIO")}
    )
    assert not is_real_recovery_disposition(
        {"data": dict(real_data, source_sha256="not-a-digest")}
    )
    assert not is_real_recovery_disposition(
        {"data": {key: value for key, value in real_data.items() if key != "source_sha256"}}
    )


def test_offline_oracle_binds_evidence_identity_and_eligibility_claims():
    evidence = {
        "evidence_reference": "sale-record-001",
        "evidence_sha256": "a" * 64,
        "buyer_independent": True,
        "share_permission": True,
    }
    submitted_input = dict(evidence)
    assert observation_evidence_metadata_matches(evidence, submitted_input)
    assert not observation_evidence_metadata_matches(
        evidence, dict(submitted_input, evidence_reference="different-record")
    )
    assert not observation_evidence_metadata_matches(
        evidence, dict(submitted_input, evidence_sha256="b" * 64)
    )
    assert not observation_evidence_metadata_matches(
        evidence, dict(submitted_input, buyer_independent=False)
    )
    assert not observation_evidence_metadata_matches(
        evidence, dict(submitted_input, share_permission=False)
    )


@pytest.mark.parametrize("witness_version", [1, 2])
def test_recovery_witness_links_sale_observations_to_facility_disposition(witness_version):
    case_id = "case-001"
    deal_id = "deal-001"
    disposition_id = str(uuid5(NAMESPACE_URL, "recovery-disposition/" + case_id))
    disposition_data = {
        "case_id": case_id,
        "deal_id": deal_id,
        "synthetic": False,
        "proceeds_status": "REPORTED_UNVERIFIED",
        "source_sha256": "a" * 64,
        "command": {
            "reference": "sale-001",
            "serials": ["gpu-001"],
            "proceeds_cents": 500,
        },
    }
    observation = {
        "id": "observation-001",
        "disposition_id": disposition_id,
        "sku": "H100",
        "sale_day": "2026-11-30",
        "serials": ["gpu-001"],
        "quantity": 1,
        "proceeds_cents": 500,
        "participant": "synthetic-participant-0001",
        "data": {"evidence_sha256": "b" * 64, "input": {"evidence_sha256": "b" * 64}},
        "synthetic": False,
    }
    record = {
        "format": "computecredit-facility/1",
        "facility": {"id": deal_id},
        "collateral": [{"serial": "gpu-001", "sku": "H100"}],
        "recovery": [
            {
                "case_id": case_id,
                "deal_id": deal_id,
                "disposition": {**disposition_data, "id": disposition_id},
                "sale_observations": [{"observation": observation, "reviews": []}],
            }
        ],
    }
    facility_package = {
        "record": record,
        "sha256": sha256(canonical(record)).hexdigest(),
    }
    witness = {
        "format": f"computecredit-recovery-witness/{witness_version}",
        "source_observation_ids": ["observation-001"],
        "reconciliation": {
            "dispositions": [
                {
                    "id": disposition_id,
                    "reference": "sale-001",
                    "data": disposition_data,
                }
            ],
            "observations": [
                {
                    **observation,
                }
            ],
        },
    }

    report = cross_reconcile_recovery_witness_facilities(
        witness, [facility_package]
    )
    assert report["recovery_disposition_count"] == 1
    assert report["links"][0]["deal_id"] == deal_id
    assert report["links"][0]["disposition_source_sha256"] == "a" * 64
    assert report["links"][0]["status"] == "FACILITY_DISPOSITION_AND_COLLATERAL_LINKED"

    tampered_record = dict(record)
    tampered_record["recovery"] = [
        {
            "case_id": case_id,
            "deal_id": deal_id,
            "disposition": dict(disposition_data, id=disposition_id, source_sha256="b" * 64),
            "sale_observations": [{"observation": observation, "reviews": []}],
        }
    ]
    tampered_package = {
        "record": tampered_record,
        "sha256": sha256(canonical(tampered_record)).hexdigest(),
    }
    with pytest.raises(ValueError, match="differs from facility disposition"):
        cross_reconcile_recovery_witness_facilities(witness, [tampered_package])

    wrong_sku = deepcopy(witness)
    wrong_sku["reconciliation"]["observations"][0]["sku"] = "H200"
    with pytest.raises(ValueError, match="observation differs from facility sale observation"):
        cross_reconcile_recovery_witness_facilities(wrong_sku, [facility_package])


def test_recovery_witness_to_cash_trace_requires_exact_abs_disposition_and_sales():
    from packages.reviewer.verify_oracle_witness import join_recovery_witness_to_abs_cash

    witness = {
        "source_observation_ids": ["obs-1", "obs-2"],
        "reconciliation": {"dispositions": [{"id": "disposition-1"}]},
    }
    facility_links = {"links": [{
        "deal_id": "facility-1",
        "case_id": "case-1",
        "disposition_id": "disposition-1",
        "observation_ids": ["obs-1", "obs-2"],
    }]}
    recovery_link = {
        "deal_id": "facility-1",
        "case_id": "case-1",
        "disposition_id": "disposition-1",
        "exception_sha256": "a" * 64,
        "receipt_reference": "receipt-1",
        "receipt_evidence_sha256": "b" * 64,
        "receipt_amount_cents": 1000,
        "facility_cash_link_status": "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED",
        "period_payout_context": {"remittance_id": "remit-1"},
        "sale_observations": [
            {"observation_id": "obs-1"}, {"observation_id": "obs-2"}
        ],
        "status": "EXCEPTION_TO_RECOVERY_CASE_REPLAYED",
    }
    abs_report = {
        "integrity_verified": True,
        "cash_exception_ledger": {"entries": [{
            "exception_sha256": "a" * 64,
            "kind": "CASH_RECEIPT_ARTIFACT",
            "status": "ARTIFACT_DIGEST_MATCHED_UNVERIFIED",
        }]},
        "cash_receipt_artifact_checks": [{
            "period_index": 4,
            "deal_id": "facility-1",
            "source_type": "recovery_proceeds",
            "reference": "receipt-1",
            "sha256": "b" * 64,
            "status": "ARTIFACT_DIGEST_MATCHED_UNVERIFIED",
        }],
        "cash_exception_followup_replay": {"recovery_case_links": [recovery_link]},
        "cash_correction_lifecycle": {"entries": [
            {
                "correction_id": "correction-same-period",
                "correction_sha256": "e" * 64,
                "entry_sha256": "f" * 64,
                "origin_exception_binding": {"exception_sha256": "g" * 64},
                "applications": [{
                    "remittance_id": "remit-1",
                    "period_index": 4,
                    "period_ref": "SYNTHETIC-2027-03",
                    "amount_cents": 250,
                    "application_sha256": "h" * 64,
                    "period_payout_context": [{"payment_reference": "synthetic-payment"}],
                }],
            },
            {
                "correction_id": "correction-other-period",
                "applications": [{"remittance_id": "remit-2", "amount_cents": 100}],
            },
        ]},
    }
    witness_report = {
        "recovery_witness_verified": True,
        "sha256": "c" * 64,
        "observation_count": 2,
        "source_artifact_bytes_status": "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED",
        "permission_status": "REVIEWED_PERMISSION_CLAIM",
        "permission_attestation_status": "VERIFIED_FOR_ALL_SOURCES",
        "review_signature_status": "TWO_DISTINCT_SUBJECT_BOUND_SIGNATURES_VERIFIED_PER_OBSERVATION",
    }
    trace = join_recovery_witness_to_abs_cash(
        witness, witness_report, facility_links, abs_report, "d" * 64
    )
    assert trace["abs_cash_exception_recovery_trace"]["receipt_amount_cents"] == 1000
    assert trace["cash_receipt_artifact_check"]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert trace["institutional_acceptance"] is False
    assert trace["cash_exception_outcome"] == "MATCHED_UNVERIFIED"
    assert trace["trace_completeness"] == "COMPLETE_UNVERIFIED_BYTES"
    period_corrections = trace["cash_correction_period_context"]
    assert period_corrections["status"] == "CORRECTION_APPLICATIONS_IN_SAME_COLLECTION_PERIOD"
    assert period_corrections["correction_count"] == 1
    assert period_corrections["corrections"][0]["same_origin_exception_as_recovery_receipt"] is False
    assert "NO_CORRECTION_CENTS_ATTRIBUTED_TO_AN_INVESTOR" in period_corrections["scope"]
    assert trace["report_sha256"] == sha256(
        canonical({key: value for key, value in trace.items() if key != "report_sha256"})
    ).hexdigest()

    for row_status, expected_outcome, expected_readiness in (
        ("CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED", "MISSING", "INCOMPLETE"),
        ("RECEIPT_DISPUTED_AFTER_ALLOCATION", "DISPUTED", "INCOMPLETE"),
        ("EVIDENCE_REJECTED_INTERNAL", "REJECTED", "INCOMPLETE"),
    ):
        scenario_report = deepcopy(abs_report)
        scenario_report["cash_exception_ledger"]["entries"][0]["status"] = row_status
        scenario_witness_report = dict(witness_report)
        if expected_outcome == "MISSING":
            scenario_witness_report["source_artifact_bytes_status"] = "NOT_SUPPLIED_OR_INCOMPLETE"
            scenario_report["cash_receipt_artifact_bytes_status"] = "NOT_SUPPLIED_OR_INCOMPLETE"
        scenario_trace = join_recovery_witness_to_abs_cash(
            witness, scenario_witness_report, facility_links, scenario_report, "d" * 64
        )
        assert scenario_trace["cash_exception_outcome"] == expected_outcome
        assert scenario_trace["trace_completeness"] == expected_readiness
        assert "NOT_EVIDENCE_READY" in scenario_trace["status"] or "INSPECTION_ONLY" in scenario_trace["status"]

    abs_report["cash_exception_followup_replay"]["recovery_case_links"][0]["disposition_id"] = "other"
    with pytest.raises(ValueError, match="match exactly one verified ABS cash-exception"):
        join_recovery_witness_to_abs_cash(
            witness, witness_report, facility_links, abs_report, "d" * 64
        )


def test_recovery_cash_trace_requires_exact_v4_tabletop_custody_tuple(monkeypatch):
    from packages.reviewer import recovery_tabletop
    from packages.reviewer.verify_oracle_witness import bind_tabletop_custody_to_recovery_cash

    monkeypatch.setattr(
        recovery_tabletop,
        "verify",
        lambda packet, artifacts: {
            "format": "computecredit-recovery-tabletop/4",
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "status": "SYNTHETIC_ONLY",
            "replay_custody_status": "REPLAY_CUSTODY_BYTES_MATCHED",
            "replay_record_review_verification": {
                "status": "REPLAY_RECORD_AND_REVIEW_SIGNATURE_VERIFIED"
            },
            "facility_access_verification": {
                "status": "FACILITY_DISPOSITION_AND_ACCESS_AUDIT_LINK_VERIFIED",
                "facility_id": "facility-1",
                "case_id": "case-1",
                "disposition_id": "disposition-1",
                "disposition_sha256": "a" * 64,
            },
            "runtime_retention_reconciliation": {"replay_copy_reference_matched": True},
            "api_registration_verification": {
                "status": "API_REGISTRATION_SIGNATURE_AND_AUDIT_LINK_VERIFIED"
            },
        },
    )
    trace = {
        "report_sha256": "b" * 64,
        "status": "RECOVERY_ORACLE_TO_ABS_CASH_TRACE_REPLAYED; INSTITUTIONAL_USE_NOT_ESTABLISHED",
        "trace_completeness": "COMPLETE_UNVERIFIED_BYTES",
        "scope": "INTERNAL_TEST_TRACE",
        "institutional_acceptance": False,
        "abs_cash_exception_recovery_trace": {
            "deal_id": "facility-1",
            "case_id": "case-1",
            "disposition_id": "disposition-1",
        },
    }
    tabletop_packet = {
        "format": "computecredit-recovery-tabletop/4",
        "replay_custody": {"disposition_sha256": "a" * 64},
    }
    bound = bind_tabletop_custody_to_recovery_cash(trace, tabletop_packet, [])
    assert bound["tabletop_custody_verification"]["status"] == (
        "TABLETOP_CUSTODY_BOUND_TO_RECOVERY_ABS_CASH_TRACE"
    )
    assert bound["report_sha256"] != "b" * 64
    assert bound["institutional_acceptance"] is False
    tabletop_packet["replay_custody"]["disposition_sha256"] = "c" * 64
    mismatched = bind_tabletop_custody_to_recovery_cash(trace, tabletop_packet, [])
    assert mismatched["tabletop_custody_verification"]["status"] == (
        "TABLETOP_DISPOSITION_DIFFERS_FROM_CASH_TRACE"
    )
    assert mismatched["trace_completeness"] == "INCOMPLETE"


def test_recovery_replay_review_requires_distinct_pinned_reviewer(tmp_path):
    from cryptography.hazmat.primitives.serialization import (
        Encoding, NoEncryption, PrivateFormat, PublicFormat,
    )
    from packages.reviewer.recovery_replay_review import (
        TRUST_FORMAT,
        sign_record,
        verify_review,
    )

    report = {"status": "REPLAYED", "institutional_acceptance": False}
    record = {
        "format": "computecredit-recovery-oracle-replay-record/1",
        "input_artifacts": [{"role": "witness", "sha256": "a" * 64}],
        "replay_report": report,
        "replay_report_sha256": sha256(canonical(report)).hexdigest(),
        "operator_reference": "operator-one",
        "scope": "offline only",
        "independent_reproduction": "PENDING",
        "retention_status": "INSTITUTION_POLICY_AND_STORAGE_CONTROLS_REQUIRED",
    }
    record["record_sha256"] = sha256(canonical(record)).hexdigest()
    record_path = tmp_path / "record.json"
    record_path.write_text(json.dumps(record), encoding="utf-8")

    private_key = Ed25519PrivateKey.from_private_bytes(b"\x51" * 32)
    private_path = tmp_path / "reviewer.key"
    private_path.write_text(
        private_key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex(),
        encoding="ascii",
    )
    private_path.chmod(0o600)
    public_bytes = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = sha256(public_bytes).hexdigest()[:16]
    trust = {
        "format": TRUST_FORMAT,
        "keys": [{
            "reviewer_reference": "reviewer-two",
            "key_id": key_id,
            "public_key_hex": public_bytes.hex(),
            "status": "active",
        }],
    }
    trust_raw = (json.dumps(trust, sort_keys=True) + "\n").encode()
    trust_path = tmp_path / "trust.json"
    trust_path.write_bytes(trust_raw)
    review_path = tmp_path / "review.json"
    signed = sign_record(
        record_path, "reviewer-two", private_path, review_path,
        rationale="Second officer reproduced the report digest.",
    )
    assert signed["scope"].startswith("PINNED_KEY_SIGNATURE_ONLY")
    assert verify_review(record_path, review_path, trust_path, sha256(trust_raw).hexdigest())["verified"]
    duplicated_trust = deepcopy(trust)
    duplicated_trust["keys"].append({
        **duplicated_trust["keys"][0],
        "reviewer_reference": "reviewer-three",
    })
    duplicated_raw = (json.dumps(duplicated_trust, sort_keys=True) + "\n").encode()
    trust_path.write_bytes(duplicated_raw)
    with pytest.raises(ValueError, match="distinct keys"):
        verify_review(record_path, review_path, trust_path, sha256(duplicated_raw).hexdigest())
    trust_path.write_bytes(trust_raw)
    tampered_review = json.loads(review_path.read_text(encoding="utf-8"))
    tampered_review["rationale"] = "Changed after signing."
    tampered_review_path = tmp_path / "tampered-review.json"
    tampered_review_path.write_text(json.dumps(tampered_review), encoding="utf-8")
    with pytest.raises(ValueError, match="signature is invalid"):
        verify_review(record_path, tampered_review_path, trust_path, sha256(trust_raw).hexdigest())

    disputed_path = tmp_path / "disputed-review.json"
    sign_record(
        record_path, "reviewer-two", private_path, disputed_path,
        decision="disputed", rationale="Input byte digest list differs.",
    )
    assert verify_review(record_path, disputed_path, trust_path, sha256(trust_raw).hexdigest())["decision"] == "disputed"
    with pytest.raises(ValueError, match="must differ"):
        sign_record(
            record_path, "operator-one", private_path, tmp_path / "same-person.json",
            rationale="Not independent.",
        )
    revoked = deepcopy(trust)
    revoked["keys"][0]["status"] = "revoked"
    revoked_raw = (json.dumps(revoked, sort_keys=True) + "\n").encode()
    trust_path.write_bytes(revoked_raw)
    with pytest.raises(ValueError, match="not uniquely active"):
        verify_review(record_path, review_path, trust_path, sha256(revoked_raw).hexdigest())
    altered_record = deepcopy(record)
    altered_record["operator_reference"] = "operator-two"
    altered_path = tmp_path / "altered-record.json"
    altered_path.write_text(json.dumps(altered_record), encoding="utf-8")
    with pytest.raises(ValueError, match="record digest is invalid"):
        from packages.reviewer.recovery_replay_review import load_record
        load_record(altered_path)


def test_recovery_receipt_bytes_are_checked_without_claiming_settlement(tmp_path):
    from packages.reviewer.verify import check_recovery_receipt_artifacts

    receipt = tmp_path / "recovery-receipt.txt"
    receipt.write_bytes(b"synthetic recovery receipt bytes\n")
    digest = sha256(receipt.read_bytes()).hexdigest()
    recovery = [{
        "case_id": "case-001",
        "history": [{
            "action": "recovery proceeds receipt reviewed",
            "receipt_review": {
                "status": "REVIEWER_ATTESTATION_RECORDED",
                "receipt_reference": "receipt-001",
                "evidence_sha256": digest,
            },
        }],
    }]

    missing = check_recovery_receipt_artifacts(recovery)
    assert missing[0]["status"] == "RECOVERY_RECEIPT_ARTIFACT_NOT_SUPPLIED"
    matched = check_recovery_receipt_artifacts(recovery, {digest: receipt})
    assert matched[0]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert "CASH_SETTLEMENT_NOT_VERIFIED" in matched[0]["scope"]
    altered = tmp_path / "altered-recovery-receipt.txt"
    altered.write_bytes(b"different receipt bytes\n")
    with pytest.raises(ValueError, match="Recovery receipt artifact digest differs"):
        check_recovery_receipt_artifacts(recovery, {digest: altered})
    with pytest.raises(ValueError, match="not referenced"):
        check_recovery_receipt_artifacts(recovery, {"b" * 64: receipt})


def test_witness_cli_requires_pinned_trust_for_facility_package(tmp_path, capsys):
    from packages.reviewer.verify_oracle_witness import main as verify_witness_cli

    bundle = tmp_path / "bundle.json"
    witness = tmp_path / "witness.json"
    keys = tmp_path / "keys.json"
    package = tmp_path / "facility.json"
    for path in (bundle, witness, keys, package):
        path.write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        verify_witness_cli([
            str(bundle), str(witness), "--trusted-keys", str(keys),
            "--facility-package", str(package),
        ])
    assert error.value.code == 2
    assert "requires a pinned --trust-bundle" in capsys.readouterr().err


def test_witness_cli_verifies_facility_package_against_pinned_role_bundle(
    tmp_path, client, monkeypatch, capsys
):
    import hashlib
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from apps.api.security.attestation import ROLES
    from packages.reviewer.signing_trust import create_bundle
    import packages.reviewer.verify_oracle_witness as witness_cli

    private_keys = {}
    public_keys = []
    for index, role in enumerate(ROLES, start=1):
        private = Ed25519PrivateKey.from_private_bytes(bytes([index + 30]) * 32)
        public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        key_id = hashlib.sha256(public).hexdigest()[:16]
        private_keys[role] = private
        public_keys.append({
            "role": role,
            "algorithm": "Ed25519",
            "key_id": key_id,
            "public_key_hex": public.hex(),
        })
    trust_bundle = create_bundle({"keys": public_keys})
    trust_path = tmp_path / "trust.json"
    trust_path.write_text(json.dumps(trust_bundle), encoding="utf-8")
    trust_digest = sha256(trust_path.read_bytes()).hexdigest()

    deal = client.post(
        "/api/v1/deals",
        json={
            "name": "Synthetic verifier test",
            "principal": 1000,
            "annual_revenue": 1000,
            "tenor_months": 12,
            "rate": 0.1,
        },
    ).json()
    base = f"/api/v1/deals/{deal['id']}"
    created = client.post(base + "/facility-files", json={})
    assert created.status_code == 201, created.text
    package = client.get(base + "/facility-files/" + created.json()["id"]).json()
    package.pop("attestations", None)
    role = "credit_officer"
    public = private_keys[role].public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw
    )
    digest = package["sha256"]
    package["attestation"] = {
        "algorithm": "Ed25519",
        "key_id": hashlib.sha256(public).hexdigest()[:16],
        "public_key_hex": public.hex(),
        "signer_role": role,
        "signed_digest": digest,
        "signature_hex": private_keys[role].sign(f"{role}:{digest}".encode()).hex(),
    }

    bundle_path = tmp_path / "oracle.json"
    witness_path = tmp_path / "witness.json"
    package_path = tmp_path / "facility.json"
    bundle_path.write_text("{}", encoding="utf-8")
    witness_path.write_text("{}", encoding="utf-8")
    package_path.write_text(json.dumps(package), encoding="utf-8")
    monkeypatch.setattr(
        witness_cli,
        "verify_recovery_witness",
        lambda *args, **kwargs: {"recovery_witness_verified": True},
    )
    monkeypatch.setattr(
        witness_cli,
        "cross_reconcile_recovery_witness_facilities",
        lambda *args, **kwargs: {"links": []},
    )

    assert witness_cli.main([
        str(bundle_path), str(witness_path),
        "--trust-bundle", str(trust_path),
        "--trust-bundle-sha256", trust_digest,
        "--facility-package", str(package_path),
    ]) == 0
    report = json.loads(capsys.readouterr().out)
    facility_report = report["facility_package_verifications"][0]
    assert facility_report["record_integrity_status"] == "DIGEST_AND_REPLAY_VERIFIED"
    assert facility_report["attestation"]["trust_status"] == "active"
    assert facility_report["attestation"]["signer_role"] == role


def test_recovery_observation_requires_gross_costs_to_reconcile_to_net():
    from pydantic import ValidationError

    observation = {
        "disposition_id": "disposition-1",
        "sku": "H100",
        "sale_day": "2025-01-03",
        "serials": ["serial-1"],
        "participant": "participant-0000001",
        "unit_proceeds_cents": 100_000,
        "unit_gross_proceeds_cents": 110_000,
        "unit_costs_cents": 10_000,
        "buyer_independent": True,
        "share_permission": True,
        "evidence_reference": "synthetic-sale-record",
        "evidence_sha256": "a" * 64,
        "synthetic": True,
    }

    assert RecoveryObservationInput.model_validate(observation).unit_proceeds_cents == 100_000
    with pytest.raises(ValidationError, match="Gross proceeds and costs must be supplied together"):
        RecoveryObservationInput.model_validate(
            {**observation, "unit_costs_cents": None}
        )
    with pytest.raises(ValidationError, match="Net proceeds must equal gross proceeds less costs"):
        RecoveryObservationInput.model_validate(
            {**observation, "unit_costs_cents": 9_999}
        )
    permission = {
        "grantor": "fictional-grantor",
        "permission_reference": "synthetic-permission-001",
        "permission_sha256": "b" * 64,
        "covers_evidence_sha256": "a" * 64,
        "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": "2024-01-01",
        "expires_on": "2026-12-31",
    }
    assert RecoveryObservationInput.model_validate(
        {**observation, "permission_evidence": permission}
    ).permission_evidence.covers_evidence_sha256 == "a" * 64
    with pytest.raises(ValidationError, match="credit-decision use"):
        RecoveryObservationInput.model_validate(
            {
                **observation,
                "permission_evidence": {
                    **permission,
                    "allowed_uses": ["retain", "index"],
                },
            }
        )
    with pytest.raises(ValidationError, match="anonymization"):
        RecoveryObservationInput.model_validate(
            {
                **observation,
                "permission_evidence": {
                    **permission,
                    "allowed_uses": ["retain", "index", "credit_decision"],
                },
            }
        )
    with pytest.raises(ValidationError, match="permission claim must reference this sale-evidence digest"):
        RecoveryObservationInput.model_validate(
            {
                **observation,
                "evidence_sha256": "c" * 64,
                "permission_evidence": permission,
            }
        )

@pytest.mark.parametrize("synthetic", [True, False])
def test_recovery_sale_observations_build_resale_print(
    client, monkeypatch, synthetic, tmp_path, capsys
):
    from apps.api.db import Asset, Case, Deal, RecoveryDisposition, Session

    settlement_day = date(2025, 1, 3) if synthetic else date(2025, 1, 4)
    permission_private = Ed25519PrivateKey.from_private_bytes(b"\x27" * 32)
    permission_public = permission_private.public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw
    )
    permission_key_id = sha256(permission_public).hexdigest()[:16]
    permission_trust_bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{
            "key_id": permission_key_id,
            "grantor_reference": "fictional-grantor",
            "public_key_hex": permission_public.hex(),
            "status": "active",
        }],
    }
    permission_trust_path = tmp_path / "oracle-permission-trust.json"
    permission_trust_raw = json.dumps(
        permission_trust_bundle, sort_keys=True, separators=(",", ":")
    ).encode()
    permission_trust_path.write_bytes(permission_trust_raw)
    monkeypatch.setenv(
        "ORACLE_PERMISSION_TRUST_BUNDLE_PATH", str(permission_trust_path)
    )
    monkeypatch.setenv(
        "ORACLE_PERMISSION_TRUST_BUNDLE_SHA256",
        sha256(permission_trust_raw).hexdigest(),
    )
    permission_record = b"synthetic sale permission artifact; not institutional evidence\n"
    permission_digest = sha256(permission_record).hexdigest()
    permission_path = tmp_path / "permission-record.txt"
    permission_path.write_bytes(permission_record)

    async def prepare_dispositions():
        async with Session() as session:
            dispositions = []
            for participant_index in range(10):
                deal = Deal(
                    name=f"Zeta Synthetic Sale {participant_index}",
                    data={"principal": 100_000, "annual_revenue": 1},
                )
                session.add(deal)
                await session.flush()
                case_id = f"sale-case-{synthetic}-{participant_index}"
                session.add(
                    Case(
                        id=case_id,
                        deal_id=deal.id,
                        trigger="borrower_default",
                        data={"synthetic": True},
                    )
                )
                await session.flush()
                serials = {
                    sku: [f"SYN-{synthetic}-{participant_index}-{sku}-{unit}" for unit in range(10)]
                    for sku in ("H100", "H200")
                }
                for sku, sku_serials in serials.items():
                    for serial in sku_serials:
                        session.add(Asset(deal_id=deal.id, serial=serial, data={"sku": sku}))
                disposition = RecoveryDisposition(
                    deal_id=deal.id,
                    case_id=case_id,
                    reference=f"synthetic-sale-{participant_index}",
                    data={
                        "command": {
                            "serials": serials["H100"] + serials["H200"],
                            "proceeds_cents": 20_000_000,
                        },
                        "synthetic": synthetic,
                        "proceeds_status": (
                            "SYNTHETIC_SCENARIO"
                            if synthetic
                            else "REPORTED_UNVERIFIED"
                        ),
                        "source_sha256": sha256(
                            f"synthetic disposition source {participant_index}".encode()
                        ).hexdigest(),
                    },
                )
                session.add(disposition)
                await session.flush()
                dispositions.append((disposition.id, serials))
            await session.commit()
            return dispositions

    dispositions = client.portal.call(prepare_dispositions)
    observation_ids = {"H100": [], "H200": []}
    sale_evidence_artifacts = {}
    for participant_index, (disposition_id, sku_serials) in enumerate(dispositions):
        for sku, serials in sku_serials.items():
            sale_record = (
                f"synthetic sale receipt {participant_index} {sku}; not institutional evidence\n"
            ).encode()
            sale_digest = sha256(sale_record).hexdigest()
            sale_path = tmp_path / f"sale-record-{participant_index}-{sku}.txt"
            sale_path.write_bytes(sale_record)
            if sku == "H100":
                sale_evidence_artifacts[sale_digest] = sale_path
            observation_input = {
                "disposition_id": disposition_id,
                "sku": sku,
                "sale_day": str(settlement_day - timedelta(days=participant_index % 2)),
                "serials": serials,
                "participant": f"participant-{participant_index:04d}",
                "unit_proceeds_cents": 1_000_000,
                "unit_gross_proceeds_cents": 1_100_000,
                "unit_costs_cents": 100_000,
                "buyer_independent": True,
                "share_permission": True,
                "evidence_reference": f"sale-evidence-{participant_index}-{sku}",
                "evidence_sha256": sale_digest,
                "synthetic": synthetic,
            }
            if not synthetic:
                observation_input["permission_evidence"] = {
                    "grantor": "fictional-grantor",
                    "permission_reference": "synthetic-permission-001",
                    "permission_sha256": permission_digest,
                    "covers_evidence_sha256": sale_digest,
                    "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
                    "effective_on": "2024-01-01",
                    "expires_on": "2030-12-31",
                }
                from packages.oracle.permission import canonical_permission_bytes

                permission_claim = observation_input["permission_evidence"]
                permission_claim["attestation"] = {
                    "key_id": permission_key_id,
                    "signer_reference": "fictional-grantor",
                    "signature": permission_private.sign(
                        canonical_permission_bytes(permission_claim)
                    ).hex(),
                }
                tampered_permission = deepcopy(observation_input)
                tampered_permission["permission_evidence"]["permission_reference"] = (
                    "permission:tampered"
                )
                rejected = client.post(
                    "/api/v1/oracle/recovery-observations",
                    json=tampered_permission,
                )
                assert rejected.status_code == 422
                assert "permission signature is invalid" in rejected.text
                unpermissioned = dict(observation_input)
                unpermissioned.pop("permission_evidence")
                rejected = client.post(
                    "/api/v1/oracle/recovery-observations",
                    json=unpermissioned,
                )
                assert rejected.status_code == 422
                assert "credit-decision use" in rejected.json()["detail"]
                missing_decision_right = deepcopy(observation_input)
                missing_decision_right["permission_evidence"]["allowed_uses"] = [
                    "retain",
                    "index",
                ]
                rejected = client.post(
                    "/api/v1/oracle/recovery-observations",
                    json=missing_decision_right,
                )
                assert rejected.status_code == 422
                assert "credit-decision use" in rejected.text
                missing_anonymize_right = deepcopy(observation_input)
                missing_anonymize_right["permission_evidence"]["allowed_uses"] = [
                    "retain", "index", "credit_decision"
                ]
                rejected = client.post(
                    "/api/v1/oracle/recovery-observations",
                    json=missing_anonymize_right,
                )
                assert rejected.status_code == 422
                assert "anonymization" in rejected.text
            response = client.post(
                "/api/v1/oracle/recovery-observations",
                json=observation_input,
            )
            assert response.status_code == 201, response.text
            observation_ids[sku].append(response.json()["id"])

    if not synthetic:
        monkeypatch.setenv(
            "CUSTODIANS",
            '{"reviewer-one":"review-token-one","reviewer-two":"review-token-two"}',
        )
        pending = client.post(
            "/api/v1/oracle/recovery-ticks",
            json={"sku": "H100", "day": str(settlement_day), "observation_ids": observation_ids["H100"]},
        )
        assert pending.status_code == 409
        for observation_id in observation_ids["H100"] + observation_ids["H200"]:
            packet = client.get(
                f"/api/v1/oracle/recovery-observations/{observation_id}",
                headers={"Authorization": "Bearer review-token-one"},
            )
            assert packet.status_code == 200
            assert packet.json()["review_status"] == "PENDING_REVIEW"
            assert packet.json()["evidence_sha256"]
            assert packet.json()["serials"]
            observation_hash = packet.json()["observation_sha256"]
            for reviewer, token in (
                ("reviewer-one", "review-token-one"),
                ("reviewer-two", "review-token-two"),
            ):
                reviewed = client.post(
                    f"/api/v1/oracle/recovery-observations/{observation_id}/review",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"decision": "accept", "evidence_reference": f"review-{reviewer}-{observation_id}"},
                )
                assert reviewed.status_code == 201, reviewed.text
                assert reviewed.json()["observation_sha256"] == observation_hash
                assert reviewed.json()["review_id"]
                if reviewer == "reviewer-one":
                    duplicate = client.post(
                        f"/api/v1/oracle/recovery-observations/{observation_id}/review",
                        headers={"Authorization": f"Bearer {token}"},
                        json={"decision": "accept", "evidence_reference": "duplicate review"},
                    )
                    assert duplicate.status_code == 409

    if not synthetic:
        replacement_private = Ed25519PrivateKey.from_private_bytes(b"\x28" * 32)
        replacement_public = replacement_private.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw
        )
        replacement_bundle = {
            "format": "computecredit-oracle-permission-trust/1",
            "keys": [
                {
                    **permission_trust_bundle["keys"][0],
                    "status": "retired",
                },
                {
                    "key_id": sha256(replacement_public).hexdigest()[:16],
                    "grantor_reference": "fictional-grantor",
                    "public_key_hex": replacement_public.hex(),
                    "status": "active",
                },
            ],
        }
        permission_trust_bundle = replacement_bundle
        permission_trust_raw = json.dumps(
            replacement_bundle, sort_keys=True, separators=(",", ":")
        ).encode()
        rotated_permission_trust_path = tmp_path / "rotated-oracle-permission-trust.json"
        rotated_permission_trust_path.write_bytes(permission_trust_raw)
        monkeypatch.setenv(
            "ORACLE_PERMISSION_TRUST_BUNDLE_PATH",
            str(rotated_permission_trust_path),
        )
        monkeypatch.setenv(
            "ORACLE_PERMISSION_TRUST_BUNDLE_SHA256",
            sha256(permission_trust_raw).hexdigest(),
        )
    settled = client.post(
        "/api/v1/oracle/recovery-ticks",
        json={"sku": "H100", "day": str(settlement_day), "observation_ids": observation_ids["H100"]},
    )
    assert settled.status_code == 201, settled.text
    assert settled.json()["value"] == 10_000
    assert settled.json()["volume"] == 100
    assert settled.json()["max_share_pct"] == 10
    assert settled.json()["synthetic"] is synthetic
    if not synthetic:
        assert settled.json()["permission_trust_bundle_sha256"] == sha256(
            permission_trust_raw
        ).hexdigest()

    mixed = client.post(
        "/api/v1/oracle/recovery-ticks",
        json={"sku": "H100", "day": str(settlement_day), "observation_ids": observation_ids["H100"][:9]},
    )
    assert mixed.status_code == 422
    index = client.get("/api/v1/oracle/indices/resale_ltv/H100").json()
    recovery_print = next(tick for tick in index if tick["day"] == str(settlement_day))
    assert recovery_print["synthetic"] is synthetic
    assert len(recovery_print["source_observation_ids"]) == 10
    if synthetic:
        assert recovery_print["source_reviews"] == []
    else:
        assert len(recovery_print["source_reviews"]) == 20
        assert len({item["observation_sha256"] for item in recovery_print["source_reviews"]}) == 10
        assert all(item["review_id"] and item["evidence_reference"] for item in recovery_print["source_reviews"])
        assert not any(
            serial in str(recovery_print)
            for disposition_id, sku_serials in dispositions
            for serial in sku_serials["H100"]
        )
    trusted = {
        item["public_key_hex"]
        for item in client.get("/api/v1/attestations/public-keys").json()["keys"]
    }
    from packages.reviewer.signing_trust import create_bundle

    review_trust_bundle = create_bundle(
        client.get("/api/v1/attestations/public-keys").json()
    )
    bundle = client.get(
        "/api/v1/oracle/indices/resale_ltv/H100/signed-bundle"
    ).json()
    verified_index = verify_oracle_bundle(bundle, trusted_pubkeys=trusted)
    assert verified_index["attestation"]["verified"]
    if not synthetic:
        assert verified_index["credit_decision_use_status"] == "DECLARED_FOR_ALL_SOURCES"
        assert verified_index["anonymize_use_status"] == "DECLARED_FOR_ALL_SOURCES"
    else:
        assert verified_index["credit_decision_use_status"] == "NOT_APPLICABLE"
    assert verified_index["data_status"] == (
        "SYNTHETIC_SCENARIO"
        if synthetic
        else "MIXED_DATA"
    )
    witness_url = (
        f"/api/v1/oracle/indices/resale_ltv/H100/recovery-witness/{settlement_day}"
    )
    if synthetic:
        monkeypatch.setenv(
            "CUSTODIANS",
            '{"reviewer-one":"review-token-one","reviewer-two":"review-token-two"}',
        )
        assert client.get(witness_url).status_code == 401
        assert client.get(
            witness_url,
            headers={"Authorization": "Bearer review-token-one"},
        ).status_code == 409
    else:
        witness_response = client.get(
            witness_url,
            headers={"Authorization": "Bearer review-token-one"},
        )
        assert witness_response.status_code == 200, witness_response.text
        history_url = f"/api/v1/oracle/permission-history/{permission_digest}"
        before_withdrawal = client.get(history_url)
        assert before_withdrawal.status_code == 200, before_withdrawal.text
        history_before = before_withdrawal.json()
        assert history_before["permission_claim_count"] == 20
        assert all(
            item["permission_state_as_of_evaluation"] == "ACTIVE_PERMISSION_CLAIM_NO_EFFECTIVE_WITHDRAWAL"
            for item in history_before["claims"]
        )
        assert any(
            item["day"] == str(settlement_day)
            and item["historical_bytes_rewritten"] is False
            for item in history_before["sealed_prints"]
        )
        async def source_deal_id():
            from apps.api.db import RecoverySaleObservation, Session

            async with Session() as session:
                observation = await session.get(
                    RecoverySaleObservation, observation_ids["H100"][0]
                )
                return observation.deal_id

        deal_id = client.portal.call(source_deal_id)
        permitted_remark = client.post(
            f"/api/v1/deals/{deal_id}/collateral-remarks",
            json={
                "reference": "permissioned-credit-mark-before-withdrawal",
                "sku": "H100",
                "oracle_day": str(settlement_day),
                "unit_count": 1,
            },
        )
        assert permitted_remark.status_code == 201, permitted_remark.text
        decision_permission = permitted_remark.json()["decision_permission_evidence"]
        assert decision_permission["status"] == "PERMITTED_FOR_CREDIT_DECISION"
        assert decision_permission["intended_use"] == "credit_decision"
        assert decision_permission["source_count"] == 10
        from packages.oracle.decision_permission import verify_credit_decision_permission_report

        assert verify_credit_decision_permission_report(decision_permission) == decision_permission
        sealed_decision = client.post(f"/api/v1/deals/{deal_id}/facility-files", json={})
        assert sealed_decision.status_code == 201, sealed_decision.text
        decision_packet = client.get(
            f"/api/v1/deals/{deal_id}/facility-files/{sealed_decision.json()['id']}"
        ).json()
        assert decision_packet["record"]["collateral_remarks"][0][
            "decision_permission_evidence"
        ] == decision_permission
        facility_base = f"/api/v1/deals/{deal_id}"
        opening = client.post(
            facility_base + "/facility-opening",
            json={
                "as_of": "2026-01-01",
                "commitment_cents": 100000,
                "outstanding_cents": 0,
                "external_reserved_cents": 0,
                "encumbered_racks": [],
                "source": "synthetic draw gate integration fixture",
            },
        )
        assert opening.status_code == 201, opening.text
        from test_facility import draw as create_draw, instruction as draw_instruction

        funding_draw_url = create_draw(
            client, facility_base, "before-withdrawal", [("R", 1000)]
        )
        funding_preview = client.get(funding_draw_url).json()
        assert funding_preview["oracle_permission_decision"]["status"] == (
            "PERMITTED_FOR_CREDIT_DECISION"
        )
        assert funding_preview["approved_cents"] == 1000
        funding_decision = client.post(
            funding_draw_url, json=draw_instruction(funding_preview)
        )
        assert funding_decision.status_code == 200, funding_decision.text
        authorized_draw = funding_decision.json()
        funding_review_id = funding_draw_url.split("/draws/")[1].split("/")[0]
        from packages.oracle.permission_revocation import (
            FORMAT as REVOCATION_FORMAT,
            canonical_revocation_bytes,
        )

        withdrawal = {
            "format": REVOCATION_FORMAT,
            "grantor": "fictional-grantor",
            "permission_sha256": permission_digest,
            "revocation_reference": "synthetic-withdrawal-001",
            "revoked_uses": ["index", "credit_decision"],
            "effective_on": "2025-01-04",
            "reported_signed_on": "2025-01-03",
        }
        withdrawal["attestation"] = {
            "key_id": permission_key_id,
            "signer_reference": "fictional-grantor",
            "signature": permission_private.sign(
                canonical_revocation_bytes(withdrawal)
            ).hex(),
        }
        withdrawal.pop("format")
        registered_withdrawal = client.post(
            "/api/v1/oracle/permission-revocations", json=withdrawal,
        )
        assert registered_withdrawal.status_code == 201, registered_withdrawal.text
        after_withdrawal = client.get(history_url)
        assert after_withdrawal.status_code == 200, after_withdrawal.text
        history_after = after_withdrawal.json()
        assert history_after["withdrawal_claims"][0]["current_state"] == (
            "EFFECTIVE_SIGNED_WITHDRAWAL_CLAIM"
        )
        assert all(item["effective_withdrawal_claim_present"] for item in history_after["claims"])
        assert history_after["sealed_prints"] == history_before["sealed_prints"]
        from datetime import datetime, timezone
        funding_instruction = {
            "format": "computecredit-lender-funding-instruction/1",
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "facility_reference": deal_id,
            "review_reference": funding_review_id,
            "source_system": "synthetic-bank",
            "instruction_reference": "funding-after-permission-withdrawal",
            "issued_at": datetime.now(timezone.utc).isoformat(),
            "currency": "USD",
            "amount_cents": authorized_draw["approved_cents"],
            "authorization_sha256": sha256(canonical(authorized_draw)).hexdigest(),
            "allocations": [
                {"rack": row["rack"], "amount_cents": row["approved_cents"]}
                for row in authorized_draw["racks"]
                if row["approved_cents"] > 0
            ],
            "attestation": {
                "key_id": "0" * 16,
                "signer_reference": "synthetic-bank",
                "signature": "0" * 128,
            },
        }
        funding_attempt = client.post(
            f"{facility_base}/draws/{funding_review_id}/funding-instructions",
            headers={"Authorization": "Bearer review-token-one"},
            json={"instruction": funding_instruction},
        )
        assert funding_attempt.status_code == 409
        assert "holds this funding instruction" in funding_attempt.text
        withdrawn_remark = client.post(
            f"/api/v1/deals/{deal_id}/collateral-remarks",
            json={
                "reference": "permissioned-credit-mark-after-withdrawal",
                "sku": "H100",
                "oracle_day": str(settlement_day),
                "unit_count": 1,
            },
        )
        assert withdrawn_remark.status_code == 409
        assert "CREDIT_DECISION_USE_WITHDRAWN" in withdrawn_remark.text
        draw_url = create_draw(client, facility_base, "after-withdrawal", [("R", 1000)])
        draw_preview = client.get(draw_url).json()
        assert draw_preview["oracle_permission_decision"]["status"] == (
            "HOLD_PERMISSION_NOT_ESTABLISHED"
        )
        assert draw_preview["approved_cents"] == 0
        assert any("CREDIT_DECISION_USE_WITHDRAWN" in reason for reason in draw_preview[
            "oracle_permission_decision"
        ]["blockers"])
        async def latest_mark():
            from apps.api.db import CollateralRemark, Session

            async with Session() as session:
                row = await session.get(CollateralRemark, permitted_remark.json()["id"])
                return {"id": row.id, **row.data}

        from packages.oracle.decision_permission import verify_draw_permission_decision_report

        assert verify_draw_permission_decision_report(
            draw_preview["oracle_permission_decision"],
            [client.portal.call(latest_mark)],
        )["status"] == "HOLD_PERMISSION_NOT_ESTABLISHED"
        draw_decision = client.post(
            draw_url, json=draw_instruction(draw_preview)
        )
        assert draw_decision.status_code == 200, draw_decision.text
        assert draw_decision.json()["approved_cents"] == 0
        # The sealed facility export must carry both the original permitted draw
        # decision and the later held decision so offline review can replay the
        # permission state transition without relying on live Oracle state.
        latest_file = client.post(f"{facility_base}/facility-files", json={})
        assert latest_file.status_code == 201, latest_file.text
        latest_envelope = client.get(
            f"{facility_base}/facility-files/{latest_file.json()['id']}"
        ).json()
        latest_packet = latest_envelope["record"]
        from packages.oracle.decision_permission import (
            verify_draw_permission_decision_report as verify_draw_permission_report,
        )

        assert len(latest_packet["authorizations"]) == 2
        auth_reports = [
            row["oracle_permission_decision"] for row in latest_packet["authorizations"]
        ]
        assert sorted(report["status"] for report in auth_reports) == sorted([
            "PERMITTED_FOR_CREDIT_DECISION", "HOLD_PERMISSION_NOT_ESTABLISHED"
        ])
        for authorization in latest_packet["authorizations"]:
            assert verify_draw_permission_report(
                authorization["oracle_permission_decision"],
                latest_packet["collateral_remarks"],
            ) == authorization["oracle_permission_decision"]
        witness = witness_response.json()
        with pytest.raises(ValueError, match="pinned signing trust bundle is required"):
            verify_recovery_witness(
                bundle,
                witness,
                trusted_pubkeys=trusted,
                permission_artifacts={permission_digest: permission_path},
                sale_artifacts=sale_evidence_artifacts,
            )
        verified_witness = verify_recovery_witness(
            bundle,
            witness,
            trusted_pubkeys=trusted,
            trust_bundle=review_trust_bundle,
            require_source_artifacts=False,
            permission_trust_bundle=permission_trust_bundle,
            permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
        )
        assert verified_witness["recovery_witness_verified"] is True
        assert verified_witness["credit_decision_use_status"] == (
            "DECLARED_FOR_ALL_SOURCES"
        )
        assert verified_witness["anonymize_use_status"] == "DECLARED_FOR_ALL_SOURCES"
        assert verified_witness["permission_attestation_status"] == "VERIFIED_FOR_ALL_SOURCES"
        with pytest.raises(ValueError, match="pinned oracle permission trust bundle is required"):
            verify_recovery_witness(
                bundle,
                witness,
                trusted_pubkeys=trusted,
                trust_bundle=review_trust_bundle,
                require_source_artifacts=False,
            )
        assert verified_witness["recomputed_value"] == settled.json()["value"]
        assert verified_witness["proceeds_cost_status"] == "GROSS_COSTS_RECONCILED"
        assert verified_witness["source_artifact_bytes_status"] == "NOT_SUPPLIED_OR_INCOMPLETE"
        assert all(
            item["status"] == "PERMISSION_ARTIFACT_NOT_SUPPLIED"
            for item in verified_witness["permission_artifact_checks"]
        )
        assert all(
            item["status"] == "SALE_EVIDENCE_NOT_SUPPLIED"
            for item in verified_witness["sale_evidence_artifact_checks"]
        )
        with pytest.raises(ValueError, match="Required permission and sale source artifacts"):
            verify_recovery_witness(
                bundle,
                witness,
                trusted_pubkeys=trusted,
                trust_bundle=review_trust_bundle,
                permission_trust_bundle=permission_trust_bundle,
                permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
            )
        verified_with_artifacts = verify_recovery_witness(
            bundle,
            witness,
            trusted_pubkeys=trusted,
            trust_bundle=review_trust_bundle,
            permission_artifacts={permission_digest: permission_path},
            sale_artifacts=sale_evidence_artifacts,
            permission_trust_bundle=permission_trust_bundle,
            permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
        )
        assert verified_with_artifacts["source_artifact_bytes_status"] == (
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
        )
        assert verified_with_artifacts["review_signature_status"] == (
            "TWO_DISTINCT_SUBJECT_BOUND_SIGNATURES_VERIFIED_PER_OBSERVATION"
        )
        assert all(
            item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for item in verified_with_artifacts["permission_artifact_checks"]
        )
        assert all(
            item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for item in verified_with_artifacts["sale_evidence_artifact_checks"]
        )
        rejected_witness = deepcopy(witness)
        rejected_witness["reviews"][0]["decision"] = "reject"
        rejected_witness["reviews"][0]["data"]["decision"] = "reject"
        with pytest.raises(ValueError, match="review does not match its observation"):
            verify_recovery_witness(
                bundle,
                rejected_witness,
                trusted_pubkeys=trusted,
                trust_bundle=review_trust_bundle,
                permission_artifacts={permission_digest: permission_path},
                sale_artifacts=sale_evidence_artifacts,
                permission_trust_bundle=permission_trust_bundle,
                permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
            )
        from packages.reviewer.verify_oracle_witness import main as verify_witness_cli

        bundle_path = tmp_path / "signed-bundle.json"
        witness_path = tmp_path / "private-witness.json"
        trust_bundle_path = tmp_path / "review-trust-bundle.json"
        permission_trust_bundle_path = tmp_path / "permission-trust-bundle.json"
        bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
        witness_path.write_text(json.dumps(witness), encoding="utf-8")
        trust_bundle_bytes = (json.dumps(review_trust_bundle, sort_keys=True, indent=2) + "\n").encode()
        trust_bundle_path.write_bytes(trust_bundle_bytes)
        trust_bundle_digest = sha256(trust_bundle_bytes).hexdigest()
        permission_trust_bundle_path.write_bytes(permission_trust_raw)
        incomplete_cli_args = [
            str(bundle_path),
            str(witness_path),
            "--trust-bundle",
            str(trust_bundle_path),
            "--trust-bundle-sha256",
            trust_bundle_digest,
            "--permission-trust-bundle",
            str(permission_trust_bundle_path),
            "--permission-trust-bundle-sha256",
            sha256(permission_trust_raw).hexdigest(),
        ]
        assert verify_witness_cli(incomplete_cli_args) == 1
        assert "Required permission and sale source artifacts" in capsys.readouterr().err
        cli_args = [
            str(bundle_path),
            str(witness_path),
            "--trust-bundle",
            str(trust_bundle_path),
            "--trust-bundle-sha256",
            trust_bundle_digest,
            "--permission-trust-bundle",
            str(permission_trust_bundle_path),
            "--permission-trust-bundle-sha256",
            sha256(permission_trust_raw).hexdigest(),
            "--permission-record",
            f"{permission_digest}={permission_path}",
        ]
        for digest, path in sale_evidence_artifacts.items():
            cli_args.extend(("--sale-record", f"{digest}={path}"))
        assert verify_witness_cli(cli_args) == 0
        cli_report = json.loads(capsys.readouterr().out)
        assert all(
            item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for item in cli_report["sale_evidence_artifact_checks"]
        )
        replay_record_path = tmp_path / "recovery-replay-record.json"
        assert verify_witness_cli(cli_args + [
            "--report-output", str(replay_record_path),
            "--operator-reference", "synthetic-operator-1",
        ]) == 0
        recorded_cli_report = json.loads(capsys.readouterr().out)
        replay_record = json.loads(replay_record_path.read_text(encoding="utf-8"))
        assert replay_record["format"] == "computecredit-recovery-oracle-replay-record/1"
        assert replay_record["independent_reproduction"] == "PENDING"
        assert replay_record["retention_status"] == "INSTITUTION_POLICY_AND_STORAGE_CONTROLS_REQUIRED"
        assert replay_record["replay_report_sha256"] == recorded_cli_report["replay_record"]["replay_report_sha256"]
        assert replay_record["record_sha256"] == sha256(
            canonical({key: value for key, value in replay_record.items() if key != "record_sha256"})
        ).hexdigest()
        assert all(
            set(item) == {"role", "sha256"}
            for item in replay_record["input_artifacts"]
        )
        assert replay_record_path.stat().st_mode & 0o777 == 0o600
        second_record_path = tmp_path / "recovery-replay-record-second-review.json"
        assert verify_witness_cli(
            cli_args + [
                "--report-output", str(second_record_path),
                "--operator-reference", "synthetic-operator-2",
                "--expect-report-sha256", replay_record["replay_report_sha256"],
            ]
        ) == 0
        capsys.readouterr()
        assert json.loads(second_record_path.read_text(encoding="utf-8"))["replay_report_sha256"] == (
            replay_record["replay_report_sha256"]
        )
        assert verify_witness_cli(
            cli_args + [
                "--report-output", str(tmp_path / "recovery-replay-record-mismatch.json"),
                "--operator-reference", "synthetic-operator-2",
                "--expect-report-sha256", "0" * 64,
            ]
        ) == 1
        assert "report digest differs" in capsys.readouterr().err
        assert verify_witness_cli(cli_args + [
            "--report-output", str(replay_record_path),
            "--operator-reference", "synthetic-operator-1",
        ]) == 1
        assert "File exists" in capsys.readouterr().err
        forged_witness = deepcopy(witness)
        forged_witness["reconciliation"]["observations"][0]["quantity"] += 1
        with pytest.raises(ValueError, match="reconciliation digest mismatch"):
            verify_recovery_witness(
                bundle, forged_witness, trusted_pubkeys=trusted,
                trust_bundle=review_trust_bundle,
                permission_trust_bundle=permission_trust_bundle,
                permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
            )

        forged_review = deepcopy(witness)
        forged_review["reviews"][0]["data"]["evidence_reference"] = "tampered-review"
        with pytest.raises(ValueError, match="review signature binding is invalid"):
            verify_recovery_witness(
                bundle,
                forged_review,
                trusted_pubkeys=trusted,
                trust_bundle=review_trust_bundle,
                permission_artifacts={permission_digest: permission_path},
                sale_artifacts=sale_evidence_artifacts,
                permission_trust_bundle=permission_trust_bundle,
                permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
            )
        forged_signature = deepcopy(witness)
        forged_signature["reviews"][0]["data"]["attestation"]["signature_hex"] = "00" * 64
        with pytest.raises(ValueError, match="review signature is invalid"):
            verify_recovery_witness(
                bundle,
                forged_signature,
                trusted_pubkeys=trusted,
                trust_bundle=review_trust_bundle,
                permission_artifacts={permission_digest: permission_path},
                sale_artifacts=sale_evidence_artifacts,
                permission_trust_bundle=permission_trust_bundle,
                permission_trust_bundle_sha256=sha256(permission_trust_raw).hexdigest(),
            )

        forged = {
            **bundle,
            "record": {
                **bundle["record"],
                "ticks": [
                    {
                        **tick,
                        "source_reviews": tick["source_reviews"][:-1],
                    }
                    if tick.get("source_observation_ids")
                    == recovery_print["source_observation_ids"]
                    else tick
                    for tick in bundle["record"]["ticks"]
                ],
            },
        }
        forged["sha256"] = sha256(canonical(forged["record"])).hexdigest()
        with pytest.raises(ValueError, match="lacks two matching independent reviews"):
            verify_oracle_bundle(forged, trusted_pubkeys=trusted)
