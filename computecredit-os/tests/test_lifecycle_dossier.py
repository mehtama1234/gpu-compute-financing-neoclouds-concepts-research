from datetime import datetime, timedelta, timezone
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from packages.reviewer.blind_draw_dossier import create_dossier as create_draw_replay_dossier
from packages.reviewer.blind_draw_review import (
    create_trust_bundle,
    generate_review_keypair,
    prepare as prepare_draw_review,
    sign_response,
)
from packages.reviewer import lifecycle_dossier
from packages.reviewer.lifecycle_dossier import (
    _read_json,
    _decision_replay_analysis,
    create_dossier,
    verify_dossier,
)


FIXTURE = (
    Path(__file__).parents[1]
    / "fixtures"
    / "synthetic-lifecycle-dossier-stage0-v2.zip"
)


def _tamper_entry(source: Path, destination: Path, entry_name: str, addition: bytes):
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED
    ) as changed:
        for entry in original.infolist():
            data = original.read(entry.filename)
            if entry.filename == entry_name:
                data += addition
            changed.writestr(entry, data)


@pytest.mark.parametrize(
    "contents",
    [b'{"record":{"amount":100},"record":{"amount":1}}', b'{"record":{"amount":NaN}}'],
)
def test_lifecycle_component_reader_rejects_ambiguous_json(tmp_path, contents):
    component = tmp_path / "ambiguous.json"
    component.write_bytes(contents)

    with pytest.raises(ValueError):
        _read_json(component)


def test_lifecycle_facility_component_receives_only_referenced_recovery_bytes(
    monkeypatch, tmp_path
):
    receipt = tmp_path / "recovery-receipt.bin"
    receipt.write_bytes(b"synthetic recovery receipt bytes")
    digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
    package = {
        "record": {
            "format": "computecredit-facility/1",
            "recovery": [
                {
                    "history": [
                        {
                            "action": "recovery proceeds receipt reviewed",
                            "receipt_review": {
                                "status": "REVIEWER_ATTESTATION_RECORDED",
                                "evidence_sha256": digest,
                            },
                        }
                    ]
                }
            ],
        }
    }
    captured = {}

    def fake_verify_facility(value, **kwargs):
        captured.update(kwargs)
        return {"record_integrity_status": "DIGEST_AND_REPLAY_VERIFIED"}

    monkeypatch.setattr(lifecycle_dossier, "verify_facility", fake_verify_facility)
    lifecycle_dossier._component_report(
        "facility",
        package,
        trusted_pubkeys=None,
        servicing_sources={},
        facility_recovery_receipt_artifacts={digest: receipt},
    )
    assert captured["recovery_receipt_artifacts"] == {digest: receipt}


def test_lifecycle_abs_component_receives_only_referenced_statement_bytes(
    monkeypatch, tmp_path
):
    statement = tmp_path / "payout-statement.csv"
    statement.write_bytes(b"synthetic payout statement bytes")
    digest = hashlib.sha256(statement.read_bytes()).hexdigest()
    package = {
        "record": {
            "format": "computecredit-abs-trustee/4",
            "distribution_statements": [{"source_sha256": digest}],
        }
    }
    extra = tmp_path / "unreferenced.csv"
    extra.write_bytes(b"not referenced")
    extra_digest = hashlib.sha256(extra.read_bytes()).hexdigest()
    captured = {}

    def fake_verify_abs(value, **kwargs):
        captured.update(kwargs)
        return {"integrity_verified": True}

    monkeypatch.setattr(lifecycle_dossier, "verify_abs_package", fake_verify_abs)
    lifecycle_dossier._component_report(
        "abs",
        package,
        trusted_pubkeys=None,
        servicing_sources={},
        distribution_statement_artifacts={digest: statement, extra_digest: extra},
    )

    assert captured["distribution_statement_artifacts"] == {digest: statement}


def test_lifecycle_dossier_rejects_oversized_archive_before_parsing(tmp_path):
    oversized = tmp_path / "oversized-dossier.zip"
    with oversized.open("wb") as stream:
        stream.truncate(lifecycle_dossier.MAX_DOSSIER_ARCHIVE_BYTES + 1)

    with pytest.raises(ValueError, match="65 MiB compressed size limit"):
        verify_dossier(oversized)


def test_reference_dossier_replays_and_rejects_component_and_source_tampering(
    tmp_path,
):
    report = verify_dossier(FIXTURE)

    assert report["integrity_verified"] is True
    assert report["evidence_status"] == "SYNTHETIC_DEMONSTRATION"
    assert report["component_count"] == 4
    assert report["servicing_source_count"] == 2
    assert report["signer_trust"] == "NOT_ESTABLISHED"
    assert report["source_authenticity"] == "NOT_ESTABLISHED_BY_DOSSIER"
    assert report["cash_evidence_summary"]["decision_servicing_lineage"] == []
    cash_statement_links = report["cash_evidence_summary"][
        "facility_repayment_statement_links"
    ]
    assert {
        (item["posting_reference"], item["status"])
        for item in cash_statement_links
    } == {
        ("SYNTH-ASTER-A01-REPAY", "STATEMENT_EXCEPTION"),
        ("SYNTH-CINDER-C01-REPAY", "STATEMENT_EXCEPTION"),
    }
    assert {
        key: value
        for key, value in report["cash_evidence_summary"].items()
        if key not in {
            "facility_repayment_statement_links",
            "decision_servicing_lineage",
        }
    } == {
        "facility_repayments": [
            {
                "deal_id": "cebf672a-d6ff-5252-a0f6-c1d457c7837f",
                "posting_count": 1,
                "posted_cents": 40_000_000,
                "references": ["SYNTH-ASTER-A01-REPAY"],
                "receipt_review_statuses": [None],
                    "receipt_review_signature_statuses": [],
                "source_receipt_signature_statuses": [],
            },
            {
                "deal_id": "f52c43da-13af-55b0-9787-6d72648ab611",
                "posting_count": 1,
                "posted_cents": 4_000_000,
                "references": ["SYNTH-CINDER-C01-REPAY"],
                "receipt_review_statuses": [None],
                    "receipt_review_signature_statuses": [],
                "source_receipt_signature_statuses": [],
            },
        ],
        "draw_permission_to_servicing_cash": {
            "status": "NO_SERVICING_REPAYMENT_CASH_LINKS",
            "servicing_repayment_cash_link_count": 0,
            "complete_draw_permission_link_count": 0,
            "permission_link_status_counts": {},
            "draw_permission_status_counts": {},
            "funding_permission_status_counts": {},
            "links": [],
            "scope": (
                "DECISION-TIME_PERMISSION_REPORT_DIGESTS_REPLAYED_FROM_FACILITY_RECORDS_AND_LINKED_TO_ABS_SERVICING_CASH; "
                "DOES_NOT_ESTABLISH_SOURCE_AUTHORITY_OR_PAYMENT_SETTLEMENT"
            ),
        },
        "recovery_permission_to_abs_cash": {
            "status": "NO_RECOVERY_PROCEEDS_CASH_LINKS",
            "recovery_proceeds_cash_link_count": 0,
            "permission_lineage_status_counts": {},
            "links": [],
            "scope": (
                "ARCHIVED_PERMISSION_HISTORY_REPLAY_JOINED_TO_THE_EXACT_FACILITY_CASE_DISPOSITION_AND_ABS_CASH_LINK; "
                "DOES_NOT_ESTABLISH_LEGAL_AUTHORITY_SALE_TRUTH_OR_PAYMENT_SETTLEMENT"
            ),
        },
        "facility_repayment_posted_cents": 44_000_000,
        "facility_repayment_statuses": ["ALL_REPAYMENT_POSTINGS_UNVERIFIED"],
        "facility_receipt_review_statuses": ["NO_SEPARATE_RECEIPT_REVIEWS"],
        "facility_receipt_review_signature_statuses": [],
        "facility_receipt_source_signature_statuses": [],
        "reported_unverified_receipt_claim_cents": 0,
        "reported_unverified_receipt_claim_count": 0,
        "reported_receipt_artifact_checks": {
            "total": 0,
            "matched_unverified": 0,
            "not_supplied": 0,
        },
        "recovery_receipt_artifact_checks": {
            "total": 0,
            "matched_unverified": 0,
            "not_supplied": 0,
        },
        "abs_receipts_reconciled": 0,
        "abs_collected_cash_cents": 0,
        "abs_receipt_status_counts": {},
        "abs_receipt_status_cents": {},
        "abs_to_facility_cash_links": {
            "source_count": 0,
            "status_counts": {},
            "matched_amount_cents": 0,
            "all_links_match": None,
        },
        "recovery_receipt_review_statuses": ["NO_DISPOSITION"],
        "rvi_receipt_review_statuses": [],
        "abs_cash_correction_lifecycle": {
            "status": "LEGACY_PACKAGES_WITHOUT_CASH_CORRECTION_LIFECYCLE_MANIFEST",
            "correction_count": 0,
            "application_count": 0,
            "payout_period_context_count": 0,
            "legacy_package_count": 1,
            "reports": [
                {
                    "corrections_verified": 0,
                    "applications_verified": 0,
                    "scope": "LEGACY_PACKAGE_WITHOUT_CASH_CORRECTION_LIFECYCLE_MANIFEST",
                }
            ],
            "scope": "OFFLINE ABS CORRECTION ORIGIN/APPLICATION/PERIOD PAYOUT CONTEXT; HISTORICAL PACKAGES WITHOUT THE MANIFEST REMAIN EXPLICIT",
        },
        "interpretation": (
            "REPLAYED_COMPONENT_TOTALS_ONLY; FACILITY_POSTINGS_ARE_INTERNAL_LEDGER_EVENTS; "
            "RECEIPT_ARTIFACT_MATCHES_DO_NOT_PROVE_SETTLEMENT; "
            "ABS_RECONCILIATION_DOES_NOT_ESTABLISH_SOURCE_AUTHORITY; "
            "FACILITY_AND_ABS_AMOUNTS_ARE_NOT_CROSS_RECONCILED"
        ),
    }
    assert report["scope"] == (
        "COMPONENTS_AND_SERVICING_SOURCE_SNAPSHOTS_REPLAYED; "
        "NOT_INSTITUTIONAL_EVIDENCE"
    )
    unused_recovery_receipt = tmp_path / "unreferenced-recovery-receipt.bin"
    unused_recovery_receipt.write_bytes(b"synthetic receipt bytes")
    with pytest.raises(ValueError, match="not referenced by an included facility"):
        verify_dossier(
            FIXTURE,
            facility_recovery_receipt_artifacts={
                hashlib.sha256(unused_recovery_receipt.read_bytes()).hexdigest(): unused_recovery_receipt
            },
        )
    source_checks = [
        check
        for item in report["verification"]
        if item.get("kind") == "facility"
        for check in item["verification"].get("statement_source_snapshot_checks", [])
    ]
    assert len(source_checks) == 2
    assert {item["status"] for item in source_checks} == {
        "SNAPSHOT_AND_ALL_ROWS_MATCHED"
    }
    assert [item["row_counts"] for item in source_checks] == [
        {
            "snapshot_rows": 3,
            "included_rows_bound": 3,
            "excluded_rows_bound": 0,
            "all_snapshot_rows_bound": True,
        },
        {
            "snapshot_rows": 3,
            "included_rows_bound": 3,
            "excluded_rows_bound": 0,
            "all_snapshot_rows_bound": True,
        },
    ]

    with zipfile.ZipFile(FIXTURE) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    recovery_links = [
        item for item in manifest["links"] if item.get("kind") == "facility_lifecycle"
    ]
    assert len(recovery_links) == 2
    assert all(item["statement_exception_ids"] for item in recovery_links)
    assert all(item["recovery_case_ids"] for item in recovery_links)
    assert {item["deal_id"] for item in recovery_links} == {
        "cebf672a-d6ff-5252-a0f6-c1d457c7837f",
        "f52c43da-13af-55b0-9787-6d72648ab611",
    }

    with zipfile.ZipFile(FIXTURE) as archive:
        source_entry = next(
            name for name in archive.namelist() if name.startswith("sources/")
        )

    tampered_component = tmp_path / "tampered-component.zip"
    _tamper_entry(
        FIXTURE,
        tampered_component,
        "components/facility-01.json",
        b" ",
    )
    with pytest.raises(ValueError, match="Dossier component digest differs"):
        verify_dossier(tampered_component)

    tampered_source = tmp_path / "tampered-source.zip"
    _tamper_entry(FIXTURE, tampered_source, source_entry, b"\n")
    with pytest.raises(ValueError, match="Dossier servicing source digest differs"):
        verify_dossier(tampered_source)


@pytest.mark.parametrize(
    "recovery_change, expected_error",
    [
        (
            {"disposition": {"synthetic": False}},
            "Real or unclassified recovery dispositions",
        ),
        (
            {
                "disposition": {"synthetic": True},
                "proceeds_receipt_reviews": [{"status": "REVIEWER_ATTESTATION_RECORDED"}],
            },
            "Recovery receipt attestations cannot be represented as synthetic cash",
        ),
    ],
)
def test_synthetic_dossier_rejects_real_dispositions_and_recovery_cash(
    monkeypatch, tmp_path, recovery_change, expected_error
):
    from packages.reviewer import lifecycle_dossier

    digest = "a" * 64
    source_path = tmp_path / "synthetic-servicing-source.csv"
    source_path.write_text("synthetic source only\n", encoding="utf-8")
    case = {
        "case_id": "synthetic-case-1",
        "statement_exception": {"statement_id": "statement-1"},
        "disposition": None,
        "proceeds_receipt_reviews": [],
    }
    case.update(recovery_change)
    record = {
        "facility": {"id": "synthetic-deal-1", "demo": True},
        "workspace_id": None,
        "statements": [
            {"id": "statement-1", "lines": [{"status": "exception"}]}
        ],
        "servicing": [{"reference": "synthetic-repayment-1"}],
        "recovery": [case],
        "collateral": [],
    }
    monkeypatch.setattr(
        lifecycle_dossier,
        "_component_report",
        lambda *_args, **_kwargs: {
            "draw_evidence_availability_claims": [
                {"status": "SYNTHETIC_SCENARIO_ONLY"}
            ],
            "statement_provenance_bindings": [
                {
                    "evidence_classification": "SYNTHETIC_SCENARIO",
                    "source_snapshot_sha256": digest,
                }
            ],
            "statement_source_snapshot_checks": [
                {"status": "SNAPSHOT_AND_ALL_ROWS_MATCHED"}
            ],
        },
    )

    with pytest.raises(ValueError, match=expected_error):
        lifecycle_dossier._analyze(
            [{"record": record}],
            [{}],
            [{}],
            None,
            {digest: source_path},
        )


def test_lifecycle_dossier_reconciles_private_synthetic_cash_receipt_bytes(tmp_path):
    from apps.api.abs_trustee import run_monthly_waterfall
    from apps.api.draws import canonical

    with zipfile.ZipFile(FIXTURE) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        components = {"facility": [], "abs": [], "oracle": []}
        sources = []
        for item in manifest["components"]:
            value = json.loads(archive.read(item["path"]))
            components[item["kind"]].append(value)
        aster = next(
            package for package in components["facility"]
            if package["record"]["facility"]["name"].startswith("Aster")
        )
        record = aster["record"]
        posting = next(
            event for event in record["servicing"]
            if event.get("action") == "repay"
        )
        receipt_bytes = b"synthetic reviewed repayment receipt; not settlement evidence\n"
        receipt_digest = hashlib.sha256(receipt_bytes).hexdigest()
        posting["receipt_review"] = {
            "status": "REVIEWER_ATTESTATION_RECORDED",
            "posting_reference": posting["reference"],
            "posting_sha256": hashlib.sha256(canonical({
                key: val for key, val in posting.items() if key != "receipt_review"
            })).hexdigest(),
            "amount_cents": posting["amount_cents"],
            "recorded_by": posting["officer"],
            "verified_by": "synthetic-independent-receipt-reviewer",
            "receipt_reference": "SYNTHETIC-RECEIPT-ASTER-001",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_digest,
        }
        aster.pop("attestation", None)
        aster.pop("attestations", None)
        aster.pop("quorum_status", None)
        aster["sha256"] = hashlib.sha256(canonical(record)).hexdigest()

        abs_package = components["abs"][0]
        pool = abs_package["record"]["pool"]
        source = {
            "deal_id": record["facility"]["id"],
            "source_type": "servicing_repay",
            "reference": "SYNTHETIC-RECEIPT-ASTER-001",
            "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_digest,
            "settled_at": "2026-12-04T00:00:00Z",
            "verified_by": "synthetic-independent-receipt-reviewer",
            "verified_at": "2026-12-04T00:01:00Z",
            "recorded_by": posting["officer"],
            "posting_reference": posting["reference"],
            "amount_cents": posting["amount_cents"],
        }
        opening = {item["name"]: item["principal_cents"] for item in pool["tranches"]}
        waterfall = run_monthly_waterfall(
            opening_balances=opening,
            collected_cash_cents=posting["amount_cents"],
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=0,
            scheduled_mezz_principal_cents=0,
            trigger_reasons=[],
        )
        remittance = {
            "pool_id": "synthetic-stage0-pool",
            "period_index": 1,
            "period_ref": "SYNTHETIC-2026-12",
            "prev_sha256": pool["pool_sha256"],
            "collected_cash_cents": posting["amount_cents"],
            "cash_source_binding_version": 1,
            "cash_sources": [source],
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
            "scheduled_senior_principal_cents": 0,
            "scheduled_mezz_principal_cents": 0,
            **waterfall,
        }
        remittance["remittance_sha256"] = hashlib.sha256(canonical(remittance)).hexdigest()
        remittance.update(recorded_by="synthetic-trustee", recorded_at="2026-12-04T00:02:00Z")
        abs_package["record"]["remittances"] = [remittance]
        abs_package.pop("attestation", None)
        abs_package.pop("attestations", None)
        abs_package.pop("quorum_status", None)
        abs_package["sha256"] = hashlib.sha256(canonical(abs_package["record"])).hexdigest()
        for item in manifest["servicing_sources"]:
            target = tmp_path / Path(item["path"]).name
            target.write_bytes(archive.read(item["path"]))
            sources.append(target)

    paths = {kind: [] for kind in components}
    for kind, packages in components.items():
        for index, package in enumerate(packages):
            target = tmp_path / f"{kind}-{index}.json"
            target.write_text(json.dumps(package), encoding="utf-8")
            paths[kind].append(target)
    receipt_path = tmp_path / "private-synthetic-receipt.bin"
    receipt_path.write_bytes(receipt_bytes)
    receipt_paths = {receipt_digest: receipt_path}
    output = tmp_path / "cash-linked-dossier.zip"

    create_dossier(
        paths["facility"], paths["abs"], paths["oracle"], sources, output,
        facility_receipt_artifacts=receipt_paths,
        cash_receipt_artifacts=receipt_paths,
    )
    report = verify_dossier(
        output,
        facility_receipt_artifacts=receipt_paths,
        cash_receipt_artifacts=receipt_paths,
    )
    cash = report["cash_evidence_summary"]
    assert cash["abs_to_facility_cash_links"] == {
        "source_count": 1,
        "status_counts": {"REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1},
        "matched_amount_cents": 40_000_000,
        "all_links_match": True,
    }
    assert cash["facility_repayment_posted_cents"] == 44_000_000
    assert cash["abs_collected_cash_cents"] == 40_000_000
    assert cash["abs_to_facility_cash_links"]["matched_amount_cents"] == 40_000_000
    assert cash["interpretation"].startswith(
        "REPLAYED_COMPONENT_TOTALS_AND_ABS_TO_FACILITY_REFERENCE_AMOUNT_DIGEST_STATUS_LINKS;"
    )
    with pytest.raises(ValueError, match="Required cash receipt artifacts"):
        verify_dossier(output, facility_receipt_artifacts=receipt_paths)
    wrong_receipt_path = tmp_path / "tampered-private-synthetic-receipt.bin"
    wrong_receipt_path.write_bytes(b"different synthetic receipt bytes")
    with pytest.raises(ValueError, match="receipt artifact digest differs"):
        verify_dossier(
            output,
            facility_receipt_artifacts={receipt_digest: wrong_receipt_path},
            cash_receipt_artifacts={receipt_digest: wrong_receipt_path},
        )
    with zipfile.ZipFile(output) as archive:
        assert all("receipt" not in name for name in archive.namelist())

    wrong_link_abs = deepcopy(components["abs"][0])
    wrong_link = wrong_link_abs["record"]["remittances"][0]
    wrong_link["cash_sources"][0]["posting_reference"] = "SYNTHETIC-WRONG-POSTING"
    remittance_core = {
        key: value
        for key, value in wrong_link.items()
        if key not in {"remittance_sha256", "recorded_by", "recorded_at"}
    }
    wrong_link["remittance_sha256"] = hashlib.sha256(canonical(remittance_core)).hexdigest()
    wrong_link_abs["sha256"] = hashlib.sha256(
        canonical(wrong_link_abs["record"])
    ).hexdigest()
    wrong_link_path = tmp_path / "wrong-link-abs.json"
    wrong_link_path.write_text(json.dumps(wrong_link_abs), encoding="utf-8")
    with pytest.raises(ValueError, match="cash sources do not all match"):
        create_dossier(
            paths["facility"], [wrong_link_path], paths["oracle"], sources,
            tmp_path / "wrong-link-dossier.zip",
            facility_receipt_artifacts=receipt_paths,
            cash_receipt_artifacts=receipt_paths,
        )


def test_lifecycle_dossier_links_signed_draw_replay_to_facility_sources(tmp_path):
    with zipfile.ZipFile(FIXTURE) as archive:
        fixture_manifest = json.loads(archive.read("manifest.json"))
        components = {}
        servicing_sources = []
        for item in fixture_manifest["components"]:
            path = tmp_path / Path(item["path"]).name
            path.write_bytes(archive.read(item["path"]))
            components[item["kind"]] = components.get(item["kind"], []) + [path]
            if item["kind"] == "facility":
                value = json.loads(path.read_text(encoding="utf-8"))
                if value["record"]["facility"]["name"].startswith("Aster"):
                    aster_path = path
                    aster = value["record"]
        for item in fixture_manifest["servicing_sources"]:
            path = tmp_path / Path(item["path"]).name
            path.write_bytes(archive.read(item["path"]))
            servicing_sources.append(path)

    draw = aster["draws"][0]
    challenge_payload = {
        "format": "computecredit-blind-draw-challenge/1",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "scenario_label": (
            "Aster fixture-linked draw replay; synthetic integration test, not a blind review"
        ),
        "facility_reference": aster["facility"]["id"],
        "draw_request": {
            "reference": draw["reference"],
            "as_of": draw["as_of"],
            "policy": draw["policy"],
            "racks": [
                {
                    "rack": rack["rack"],
                    "order": rack["order"],
                    "requested_cents": rack["requested_cents"],
                }
                for rack in draw["racks"]
            ],
        },
        "sources": [
            {
                field: source.get(field)
                for field in (
                    "rack",
                    "order",
                    "kind",
                    "title",
                    "issuer",
                    "issued_on",
                    "available_on",
                    "fact_date",
                    "milestone",
                    "text",
                    "synthetic",
                    "excerpt",
                )
            }
            for source in draw["evidence"]
        ],
    }
    challenge_path = tmp_path / "aster-source-challenge.json"
    challenge_path.write_text(json.dumps(challenge_payload, indent=2), encoding="utf-8")

    preparer_private = tmp_path / "preparer.key"
    preparer_public = tmp_path / "preparer-public.json"
    reviewer_private = tmp_path / "reviewer.key"
    reviewer_public = tmp_path / "reviewer-public.json"
    generate_review_keypair("PREPARER", "fixture-preparer", preparer_private, preparer_public)
    generate_review_keypair(
        "INDEPENDENT_REVIEWER", "fixture-reviewer", reviewer_private, reviewer_public
    )
    trust_bundle = create_trust_bundle(
        json.loads(preparer_public.read_text(encoding="utf-8")),
        json.loads(reviewer_public.read_text(encoding="utf-8")),
    )
    trust_path = tmp_path / "draw-trust.json"
    trust_path.write_text(json.dumps(trust_bundle, sort_keys=True, indent=2) + "\n")
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()

    rack_calls = {rack["rack"]: rack["call"] for rack in draw["racks"]}
    original_racks = {rack["rack"]: rack for rack in draw["racks"]}

    def write_response(role, reference, locked_at, path):
        racks = []
        for line in challenge_payload["draw_request"]["racks"]:
            citations = [
                index
                for index, source in enumerate(challenge_payload["sources"])
                if source["rack"] == line["rack"] and source["order"] == line["order"]
            ]
            call = rack_calls[line["rack"]]
            required_actions = sorted(
                check["name"]
                for check in original_racks[line["rack"]]["checks"]
                if not check["passed"]
            )
            racks.append(
                {
                    **line,
                    "call": call,
                    "exposure_cents": line["requested_cents"] if call == "FUND" else 0,
                    "required_actions": required_actions,
                    "cited_source_indices": citations[:1],
                    "rationale": f"Synthetic {role.lower()} replay for {line['rack']}.",
                }
            )
        payload = {
            "format": "computecredit-blind-draw-response/1",
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "challenge_sha256": hashlib.sha256(challenge_path.read_bytes()).hexdigest(),
            "respondent_reference": reference,
            "respondent_role": role,
            "locked_at": locked_at.isoformat(),
            "policy": challenge_payload["draw_request"]["policy"],
            "racks": racks,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    now = datetime.now(timezone.utc)
    preparer_unsigned = tmp_path / "preparer.json"
    write_response(
        "PREPARER",
        "fixture-preparer",
        now - timedelta(seconds=3),
        preparer_unsigned,
    )
    preparer_signed = tmp_path / "preparer-signed.json"
    sign_response(preparer_unsigned, preparer_private, preparer_signed)
    answer_key = tmp_path / "answer-key.json"
    prepared = prepare_draw_review(
        challenge_path, preparer_signed, answer_key, trust_path, trust_sha
    )
    reviewer_unsigned = tmp_path / "reviewer.json"
    write_response(
        "INDEPENDENT_REVIEWER",
        "fixture-reviewer",
        datetime.now(timezone.utc),
        reviewer_unsigned,
    )
    reviewer_signed = tmp_path / "reviewer-signed.json"
    sign_response(reviewer_unsigned, reviewer_private, reviewer_signed)
    draw_replay_path = tmp_path / "signed-draw-replay.zip"
    create_draw_replay_dossier(
        challenge_path,
        answer_key,
        prepared["answer_key_sha256"],
        reviewer_signed,
        trust_path,
        trust_sha,
        draw_replay_path,
    )

    lifecycle_path = tmp_path / "linked-lifecycle.zip"
    created = create_dossier(
        components["facility"],
        components["abs"],
        components["oracle"],
        servicing_sources,
        lifecycle_path,
        decision_replay_paths=[draw_replay_path],
        decision_replay_trust_bundle_sha256=trust_sha,
    )
    assert created["decision_replay_count"] == 1
    verified = verify_dossier(
        lifecycle_path,
        decision_replay_trust_bundle_sha256=trust_sha,
    )
    assert verified["decision_replay_count"] == 1
    assert verified["decision_replay_trust"] == "PINNED_KEY_REFERENCE_ONLY"
    replay_report = next(
        item for item in verified["verification"] if item["kind"] == "blind_draw_replay"
    )
    assert replay_report["facility_reference"] == aster["facility"]["id"]
    assert replay_report["verification"]["signatures_verified"] is True
    assert replay_report["verification"]["reviewer_matches_preparer"] is False
    with pytest.raises(
        ValueError,
        match="decision replays require --decision-replay-trust-bundle-sha256",
    ):
        verify_dossier(lifecycle_path)
    with pytest.raises(ValueError, match="trust bundle differs from the external pin"):
        verify_dossier(
            lifecycle_path,
            decision_replay_trust_bundle_sha256="0" * 64,
        )

    changed_facility = json.loads(json.dumps(aster))
    changed_facility["draws"][0]["evidence"][0]["text"] += " changed"
    with pytest.raises(
        ValueError,
        match="sources must exactly match the recorded facility draw evidence",
    ):
        _decision_replay_analysis(
            [{"record": changed_facility}],
            [draw_replay_path],
            trust_sha,
        )
    changed_facility = json.loads(json.dumps(aster))
    changed_facility["draws"][0]["racks"][0]["call"] = "HOLD"
    with pytest.raises(ValueError, match="preparer call or exposure differs"):
        _decision_replay_analysis(
            [{"record": changed_facility}],
            [draw_replay_path],
            trust_sha,
        )

    tampered_replay = tmp_path / "tampered-decision-replay.zip"
    _tamper_entry(
        lifecycle_path,
        tampered_replay,
        "decision-replays/blind-draw-01.zip",
        b" ",
    )
    with pytest.raises(ValueError, match="decision replay digest differs"):
        verify_dossier(
            tampered_replay,
            decision_replay_trust_bundle_sha256=trust_sha,
        )


def test_recovery_cash_replay_analysis_rebuilds_report_and_rejects_tampering(tmp_path, monkeypatch):
    from packages.reviewer import verify_oracle_witness
    from apps.api.draws import canonical

    report = {
        "recovery_to_cash_trace": {
            "tabletop_custody_verification": {
                "packet_format": "computecredit-recovery-tabletop/4",
                "evidence_classification": "SYNTHETIC_SCENARIO",
                "status": "TABLETOP_CUSTODY_EVIDENCE_INCOMPLETE",
            },
            "trace_completeness": "INCOMPLETE",
            "cash_exception_outcome": "ABSENT",
            "abs_cash_exception_recovery_trace": {
                "deal_id": "facility-synthetic-1", "case_id": "case-1",
                "disposition_id": "disposition-1", "exception_sha256": "a" * 64,
            },
        },
        "integrity_verified": True,
        "institutional_acceptance": False,
    }
    monkeypatch.setattr(
        verify_oracle_witness, "main",
        lambda argv: (print(json.dumps(report, sort_keys=True)) or 0),
    )
    input_artifacts = []
    inputs = []
    for role in ("abs_package", "bundle", "signer_trust_bundle", "tabletop_packet", "witness"):
        path = tmp_path / f"{role}.bin"
        path.write_bytes(role.encode())
        input_artifacts.append({"role": role, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        inputs.append(f"{role}={path}")
    input_artifacts.sort(key=lambda item: (item["role"], item["sha256"]))
    record = {
        "format": "computecredit-recovery-oracle-replay-record/1",
        "input_artifacts": input_artifacts,
        "replay_report": report,
        "replay_report_sha256": hashlib.sha256(canonical(report)).hexdigest(),
        "operator_reference": "synthetic-operator",
    }
    record["record_sha256"] = hashlib.sha256(canonical(record)).hexdigest()
    record_path = tmp_path / "replay-record.json"
    record_path.write_text(json.dumps(record), encoding="utf-8")
    entries, reports, links, archived_bytes = lifecycle_dossier._recovery_cash_replay_analysis(
        [record_path], inputs
    )
    assert entries[0]["trace_completeness"] == "INCOMPLETE"
    assert entries[0]["cash_exception_outcome"] == "ABSENT"
    assert links[0]["case_id"] == "case-1"
    assert len(reports) == 1
    assert hashlib.sha256(archived_bytes[record["record_sha256"]]).hexdigest() == hashlib.sha256(record_path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="differ from the dossier component archive"):
        lifecycle_dossier._recovery_cash_replay_analysis(
            [record_path], inputs,
            {"bundle": {"0" * 64}, "abs_package": {"0" * 64}, "facility_package": set()},
        )
    (tmp_path / "witness.bin").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="input bytes are missing"):
        lifecycle_dossier._recovery_cash_replay_analysis([record_path], inputs)


def test_dossier_archive_replays_recovery_cash_section_and_rejects_evidence_tamper(
    tmp_path, monkeypatch
):
    from apps.api.draws import canonical

    with zipfile.ZipFile(FIXTURE) as source:
        manifest = json.loads(source.read("manifest.json"))
        oracle_component = next(item for item in manifest["components"] if item["kind"] == "oracle")
        abs_component = next(item for item in manifest["components"] if item["kind"] == "abs")
        oracle_bytes = source.read(oracle_component["path"])
        abs_bytes = source.read(abs_component["path"])
        external_bytes = {
            "bundle": oracle_bytes,
            "abs_package": abs_bytes,
            "signer_trust_bundle": b"synthetic pinned trust bytes",
            "tabletop_packet": b"synthetic tabletop /4 packet bytes",
            "witness": b"synthetic oracle witness bytes",
        }
        input_entries = []
        archived = {}
        for role, raw in external_bytes.items():
            digest = hashlib.sha256(raw).hexdigest()
            archived[digest] = raw
            input_entries.append({
                "role": role,
                "sha256": digest,
                "path": f"recovery-evidence/{digest}.bin",
            })
        input_entries.sort(key=lambda item: (item["role"], item["sha256"]))
        replay_report = {
            "recovery_to_cash_trace": {
                "tabletop_custody_verification": {
                    "packet_format": "computecredit-recovery-tabletop/4",
                    "evidence_classification": "SYNTHETIC_SCENARIO",
                    "status": "TABLETOP_CUSTODY_EVIDENCE_INCOMPLETE",
                },
                "trace_completeness": "INCOMPLETE",
                "cash_exception_outcome": "ABSENT",
                "abs_cash_exception_recovery_trace": {
                    "deal_id": "synthetic-facility",
                    "case_id": "synthetic-case",
                    "disposition_id": "synthetic-disposition",
                    "exception_sha256": "a" * 64,
                },
            },
            "integrity_verified": True,
            "institutional_acceptance": False,
        }
        report_digest = hashlib.sha256(canonical(replay_report)).hexdigest()
        record = {
            "format": "computecredit-recovery-oracle-replay-record/1",
            "input_artifacts": [
                {"role": item["role"], "sha256": item["sha256"]}
                for item in input_entries
            ],
            "replay_report": replay_report,
            "replay_report_sha256": report_digest,
            "operator_reference": "synthetic-operator",
            "record_sha256": "b" * 64,
        }
        record_bytes = json.dumps(record, sort_keys=True).encode("utf-8")
        record_digest = "b" * 64
        entry = {
            "path": "recovery-replays/oracle-witness-01.json",
            "sha256": hashlib.sha256(record_bytes).hexdigest(),
            "record_sha256": record_digest,
            "replay_report_sha256": report_digest,
            "status": "TABLETOP_CUSTODY_EVIDENCE_INCOMPLETE",
            "trace_completeness": "INCOMPLETE",
            "cash_exception_outcome": "ABSENT",
            "input_artifacts": input_entries,
            "evidence_status": lifecycle_dossier.EVIDENCE_STATUS,
        }
        replay_link = {
            "kind": "recovery_oracle_to_abs_cash_trace",
            "deal_id": "synthetic-facility",
            "case_id": "synthetic-case",
            "disposition_id": "synthetic-disposition",
            "exception_sha256": "a" * 64,
            "record_sha256": record_digest,
            "replay_report_sha256": report_digest,
            "custody_status": "TABLETOP_CUSTODY_EVIDENCE_INCOMPLETE",
            "cash_exception_outcome": "ABSENT",
            "trace_completeness": "INCOMPLETE",
        }
        report_item = {
            "kind": "recovery_cash_replay",
            "path": entry["path"],
            "record_sha256": record_digest,
            "replay_report_sha256": report_digest,
            "verification": replay_report,
        }
        monkeypatch.setattr(
            lifecycle_dossier,
            "_recovery_cash_replay_analysis",
            lambda *_args, **_kwargs: (
                [entry], [report_item], [replay_link],
                {record_digest: record_bytes, **archived},
            ),
        )
        core = {key: value for key, value in manifest.items() if key != "dossier_sha256"}
        core["recovery_cash_replays"] = [entry]
        core["links"] = sorted([*core["links"], replay_link], key=canonical)
        manifest = {**core, "dossier_sha256": hashlib.sha256(canonical(core)).hexdigest()}
        dossier_path = tmp_path / "recovery-cash-dossier.zip"
        with zipfile.ZipFile(dossier_path, "w", compression=zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.json", canonical(manifest) + b"\n")
            for name in source.namelist():
                if name != "manifest.json":
                    output.writestr(name, source.read(name))
            output.writestr(entry["path"], record_bytes)
            for item in input_entries:
                output.writestr(item["path"], archived[item["sha256"]])

    verified = verify_dossier(dossier_path)
    assert verified["integrity_verified"] is True
    assert any(item.get("kind") == "recovery_cash_replay" for item in verified["verification"])
    with zipfile.ZipFile(dossier_path) as archived_dossier:
        verified_manifest = json.loads(archived_dossier.read("manifest.json"))
    assert any(item.get("case_id") == "synthetic-case" for item in verified_manifest["links"])

    tampered_path = tmp_path / "recovery-cash-dossier-tampered.zip"
    with zipfile.ZipFile(dossier_path) as source, zipfile.ZipFile(
        tampered_path, "w", compression=zipfile.ZIP_DEFLATED
    ) as output:
        for name in source.namelist():
            raw = source.read(name)
            if name == input_entries[0]["path"]:
                raw += b"tampered"
            output.writestr(name, raw)
    with pytest.raises(ValueError, match="evidence digest differs"):
        verify_dossier(tampered_path)
