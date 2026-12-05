from datetime import datetime, timedelta, timezone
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
from packages.reviewer.lifecycle_dossier import (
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
    assert report["cash_evidence_summary"] == {
        "facility_repayments": [
            {
                "deal_id": "cebf672a-d6ff-5252-a0f6-c1d457c7837f",
                "posting_count": 1,
                "posted_cents": 40_000_000,
                "references": ["SYNTH-ASTER-A01-REPAY"],
                "receipt_review_statuses": [None],
            },
            {
                "deal_id": "f52c43da-13af-55b0-9787-6d72648ab611",
                "posting_count": 1,
                "posted_cents": 4_000_000,
                "references": ["SYNTH-CINDER-C01-REPAY"],
                "receipt_review_statuses": [None],
            },
        ],
        "facility_repayment_posted_cents": 44_000_000,
        "facility_repayment_statuses": ["ALL_REPAYMENT_POSTINGS_UNVERIFIED"],
        "facility_receipt_review_statuses": ["NO_SEPARATE_RECEIPT_REVIEWS"],
        "reported_unverified_receipt_claim_cents": 0,
        "reported_unverified_receipt_claim_count": 0,
        "reported_receipt_artifact_checks": {
            "total": 0,
            "matched_unverified": 0,
            "not_supplied": 0,
        },
        "abs_receipts_reconciled": 0,
        "abs_collected_cash_cents": 0,
        "abs_receipt_status_counts": {},
        "abs_receipt_status_cents": {},
        "recovery_receipt_review_statuses": ["NO_DISPOSITION"],
        "rvi_receipt_review_statuses": [],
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
