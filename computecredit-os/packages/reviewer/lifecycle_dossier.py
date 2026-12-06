"""Build and verify a portable, local-only synthetic lifecycle dossier.

The dossier is an unsigned envelope around existing facility, ABS, and oracle
exports. Each component remains subject to its own offline verifier and trust
bundle. The envelope never upgrades source authenticity, cash settlement, or
institutional authority.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile

from apps.api.draws import canonical
from packages.reviewer.verify_blind_draw_challenge import BlindDrawChallenge
from packages.reviewer.verify import (
    referenced_recovery_receipt_artifact_digests,
    referenced_servicing_receipt_artifact_digests,
    verify as verify_facility,
)
from packages.reviewer.verify_abs import (
    cross_reconcile_cash_sources,
    verify_abs_package,
)
from packages.reviewer.verify_oracle import verify_oracle_bundle
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-lifecycle-dossier/2"
EVIDENCE_STATUS = "SYNTHETIC_DEMONSTRATION"
MAX_COMPONENT_BYTES = 32 * 1024 * 1024
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_DOSSIER_BYTES = 64 * 1024 * 1024
MAX_DOSSIER_ARCHIVE_BYTES = MAX_DOSSIER_BYTES + 1024 * 1024
MAX_COMPONENTS = 50
MAX_SERVICING_SOURCES = 50
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMPONENT_PATH = re.compile(r"^components/(facility|abs|oracle)-[0-9]{2}\.json$")
SOURCE_PATH = re.compile(r"^sources/servicing-([0-9a-f]{64})\.csv$")
DECISION_REPLAY_PATH = re.compile(r"^decision-replays/blind-draw-[0-9]{2}\.zip$")
MAX_DECISION_REPLAYS = 20
MAX_DECISION_REPLAY_BYTES = 16 * 1024 * 1024
DECISION_SOURCE_FIELDS = (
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


def _read_json(path: Path) -> tuple[bytes, dict]:
    raw = path.read_bytes()
    if len(raw) > MAX_COMPONENT_BYTES:
        raise ValueError(f"Component exceeds {MAX_COMPONENT_BYTES} bytes: {path}")
    try:
        value = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Component is not valid UTF-8 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Component must contain a JSON object: {path}")
    return raw, value


def _trusted_keys(path: Path | None) -> set[str] | None:
    if path is None:
        return None
    try:
        raw = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Trusted public-key file is not valid UTF-8 JSON") from exc
    values = raw.get("keys", []) if isinstance(raw, dict) else raw
    if not isinstance(values, list) or not values:
        raise ValueError("Trusted public-key file must contain a nonempty keys list")
    keys = set()
    for item in values:
        key = (
            item
            if isinstance(item, str)
            else item.get("public_key_hex")
            if isinstance(item, dict)
            else None
        )
        if not isinstance(key, str) or not key:
            raise ValueError(
                "Trusted public-key entries must be strings or public_key_hex objects"
            )
        keys.add(key)
    return keys


def _artifact_paths(values: list[str]) -> dict[str, Path]:
    artifacts = {}
    for value in values:
        digest, separator, path = value.partition("=")
        if not separator or not SHA256.fullmatch(digest) or not path:
            raise ValueError("Evidence artifacts must use SHA256=PATH")
        if digest in artifacts:
            raise ValueError("A receipt artifact digest was supplied more than once")
        artifacts[digest] = Path(path)
    return artifacts


def _component_report(
    kind: str,
    value: dict,
    trusted_pubkeys: set[str] | None,
    servicing_sources: dict[str, Path],
    trust_bundle: dict | None = None,
    facility_receipt_artifacts: dict[str, Path] | None = None,
    cash_receipt_artifacts: dict[str, Path] | None = None,
    facility_recovery_receipt_artifacts: dict[str, Path] | None = None,
    distribution_receipt_artifacts: dict[str, Path] | None = None,
    facility_records: list[dict] | None = None,
    distribution_statement_artifacts: dict[str, Path] | None = None,
    disbursement_authorization_trust_bundle: dict | None = None,
    disbursement_authorization_trust_bundle_sha256: str | None = None,
    servicing_receipt_trust_bundle: dict | None = None,
    servicing_receipt_trust_bundle_sha256: str | None = None,
) -> dict:
    if kind == "facility":
        record = value.get("record")
        if (
            not isinstance(record, dict)
            or record.get("format") != "computecredit-facility/1"
        ):
            raise ValueError("Facility component has an unsupported format")
        facility_source_digests = _required_servicing_source_digests([value])
        facility_sources = {
            digest: path
            for digest, path in servicing_sources.items()
            if digest in facility_source_digests
        }
        referenced_receipts = referenced_servicing_receipt_artifact_digests(
            record.get("statements", []), record.get("servicing", [])
        )
        facility_receipts = {
            digest: path
            for digest, path in (facility_receipt_artifacts or {}).items()
            if digest in referenced_receipts
        }
        recovery_receipts = {
            digest: path
            for digest, path in (facility_recovery_receipt_artifacts or {}).items()
            if digest in referenced_recovery_receipt_artifact_digests(
                record.get("recovery", [])
            )
        }
        report = verify_facility(
            value,
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
            servicing_source_snapshots=facility_sources,
            servicing_receipt_artifacts=facility_receipts,
            recovery_receipt_artifacts=recovery_receipts,
            disbursement_authorization_trust_bundle=disbursement_authorization_trust_bundle,
            disbursement_authorization_trust_bundle_sha256=disbursement_authorization_trust_bundle_sha256,
            servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=servicing_receipt_trust_bundle_sha256,
        )
        if report.get("record_integrity_status") != "DIGEST_AND_REPLAY_VERIFIED":
            raise ValueError("Facility component did not pass offline replay")
        return report
    if kind == "abs":
        record = value.get("record") or {}
        referenced_cash_receipts = {
            source.get("evidence_sha256")
            for remittance in record.get("remittances", [])
            for source in (remittance.get("cash_sources") or [])
        }
        cash_receipts = {
            digest: path
            for digest, path in (cash_receipt_artifacts or {}).items()
            if digest in referenced_cash_receipts
        }
        referenced_distribution_receipts = {
            review.get("evidence_sha256")
            for review in record.get("distribution_receipt_reviews", [])
        }
        distribution_receipts = {
            digest: path
            for digest, path in (distribution_receipt_artifacts or {}).items()
            if digest in referenced_distribution_receipts
        }
        referenced_distribution_statements = {
            statement.get("source_sha256")
            for statement in record.get("distribution_statements", [])
        }
        distribution_statements = {
            digest: path
            for digest, path in (distribution_statement_artifacts or {}).items()
            if digest in referenced_distribution_statements
        }
        report = verify_abs_package(
            value,
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
            cash_receipt_artifacts=cash_receipts,
            distribution_receipt_artifacts=distribution_receipts,
            distribution_statement_artifacts=distribution_statements,
            servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=servicing_receipt_trust_bundle_sha256,
        )
        if facility_records is not None:
            report["cross_component_cash_links"] = cross_reconcile_cash_sources(
                record,
                [
                    package if "record" in package else {"record": package}
                    for package in facility_records
                ],
            )
        if not report.get("integrity_verified"):
            raise ValueError("ABS component did not pass integrity verification")
        links = report.get("cross_component_cash_links")
        if links and links.get("cash_source_count") and links.get("status_counts") != {
            "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": links.get("cash_source_count")
        }:
            raise ValueError("ABS cash sources do not all match included facility evidence")
        return report
    if kind == "oracle":
        report = verify_oracle_bundle(
            value, trusted_pubkeys=trusted_pubkeys, trust_bundle=trust_bundle
        )
        if report.get("data_status") != "SYNTHETIC_SCENARIO":
            raise ValueError("Oracle component is not entirely classified synthetic")
        return report
    raise ValueError(f"Unknown lifecycle component kind: {kind}")


def _identity(kind: str, value: dict) -> dict:
    record = value.get("record") or {}
    if kind == "facility":
        return {"deal_id": (record.get("facility") or {}).get("id")}
    if kind == "abs":
        return {"pool_reference": (record.get("pool") or {}).get("reference")}
    if kind == "oracle":
        return {"family": record.get("family"), "sku": record.get("sku")}
    raise ValueError(f"Unknown lifecycle component kind: {kind}")


def _decision_servicing_lineage(
    facilities: list[dict], decision_replays: list[dict]
) -> list[dict]:
    """Join replayed draw decisions to internal servicing events by exact review ID."""
    facility_by_id = {}
    for package in facilities:
        record = package.get("record") or {}
        facility_id = (record.get("facility") or {}).get("id")
        if facility_id:
            if facility_id in facility_by_id:
                raise ValueError("Duplicate facility identity in decision lineage")
            facility_by_id[facility_id] = record
    lineage = []
    for replay in decision_replays:
        deal_id = replay.get("facility_reference")
        record = facility_by_id.get(deal_id)
        if record is None:
            raise ValueError("Decision replay lineage has no matching facility component")
        draws = [
            draw
            for draw in record.get("draws", [])
            if draw.get("reference") == replay.get("challenge_reference")
        ]
        if len(draws) != 1:
            raise ValueError("Decision replay lineage must resolve to one facility draw")
        draw = draws[0]
        draw_id = draw.get("id")
        if not isinstance(draw_id, str) or not draw_id:
            raise ValueError("Linked facility draw is missing its review ID")
        events = sorted(
            (
                event
                for event in record.get("servicing", [])
                if event.get("review_id") == draw_id
            ),
            key=lambda event: (event.get("sequence", 0), event.get("reference", "")),
        )
        decision_racks = {item.get("rack") for item in draw.get("racks", [])}
        unmapped_events = [
            event for event in events if event.get("rack") not in decision_racks
        ]
        racks = []
        for decision in sorted(
            draw.get("racks", []),
            key=lambda item: (item.get("rack", ""), item.get("order", "")),
        ):
            rack_events = [
                event
                for event in events
                if event.get("rack") == decision.get("rack")
            ]
            racks.append(
                {
                    "rack": decision.get("rack"),
                    "order": decision.get("order"),
                    "call": decision.get("call"),
                    "requested_cents": decision.get("requested_cents"),
                    "servicing_events": [
                        {
                            "sequence": event.get("sequence"),
                            "action": event.get("action"),
                            "reference": event.get("reference"),
                            "amount_cents": event.get("amount_cents"),
                            "receipt_status": event.get("receipt_status"),
                            "receipt_review_status": (
                                (event.get("receipt_review") or {}).get("status")
                            ),
                        }
                        for event in rack_events
                    ],
                }
            )
        lineage.append(
            {
                "deal_id": deal_id,
                "decision_replay_sha256": replay.get("sha256"),
                "draw_review_id": draw_id,
                "draw_reference": draw.get("reference"),
                "decision_date": draw.get("as_of"),
                "policy": draw.get("policy"),
                "fund_cents": draw.get("fund_cents"),
                "hold_cents": draw.get("hold_cents"),
                "linked_servicing_event_count": len(events),
                "unmapped_servicing_events": [
                    {
                        "rack": event.get("rack"),
                        "sequence": event.get("sequence"),
                        "action": event.get("action"),
                        "reference": event.get("reference"),
                        "amount_cents": event.get("amount_cents"),
                    }
                    for event in unmapped_events
                ],
                "status": (
                    "SERVICING_EVENTS_INCLUDE_UNMAPPED_RACKS"
                    if unmapped_events
                    else "INTERNAL_SERVICING_EVENTS_LINKED_BY_DRAW_REVIEW_ID"
                    if events
                    else "NO_SERVICING_EVENTS_LINKED_TO_DRAW_REVIEW"
                ),
                "racks": racks,
                "scope": (
                    "REPLAYED_DECISION_TO_INTERNAL_LEDGER_LINKAGE_BY_REVIEW_ID; "
                    "DOES_NOT_ESTABLISH_EXTERNAL_DISBURSEMENT_OR_CASH_SETTLEMENT"
                ),
            }
        )
    return lineage


def _required_servicing_source_digests(facilities: list[dict]) -> set[str]:
    digests = set()
    for package in facilities:
        record = package.get("record") or {}
        for statement in record.get("statements", []):
            manifest = statement.get("conversion_manifest") or {}
            digest = manifest.get("source_snapshot_sha256")
            if isinstance(digest, str) and SHA256.fullmatch(digest):
                digests.add(digest)
    return digests


def _servicing_source_entries(digests: set[str]) -> list[dict]:
    return [
        {
            "path": f"sources/servicing-{digest}.csv",
            "sha256": digest,
            "evidence_status": EVIDENCE_STATUS,
        }
        for digest in sorted(digests)
    ]


def _decision_replay_analysis(
    facilities: list[dict],
    replay_paths: list[Path],
    trust_bundle_sha256: str | None,
) -> tuple[list[dict], list[dict], list[dict], dict[str, bytes]]:
    if not replay_paths:
        return [], [], [], {}
    if not trust_bundle_sha256:
        raise ValueError(
            "Signed decision replays require --decision-replay-trust-bundle-sha256"
        )
    if len(replay_paths) > MAX_DECISION_REPLAYS:
        raise ValueError(f"A dossier can include at most {MAX_DECISION_REPLAYS} decision replays")

    facility_by_id = {}
    for package in facilities:
        record = package.get("record") or {}
        facility = record.get("facility") or {}
        facility_id = facility.get("id")
        if isinstance(facility_id, str):
            facility_by_id[facility_id] = record

    try:
        from packages.reviewer.blind_draw_dossier import verify_dossier as verify_draw_dossier

        replay_items = []
        for path in replay_paths:
            raw = path.read_bytes()
            if len(raw) > MAX_DECISION_REPLAY_BYTES:
                raise ValueError("A signed decision replay exceeds the 16 MiB size limit")
            verification = verify_draw_dossier(path, trust_bundle_sha256)
            with zipfile.ZipFile(path) as archive:
                challenge_raw = archive.read("challenge.json")
                answer_key = strict_json_loads(archive.read("answer-key.json").decode("utf-8"))
            challenge = BlindDrawChallenge.model_validate(
                strict_json_loads(challenge_raw.decode("utf-8"))
            )
            if not isinstance(answer_key, dict) or not isinstance(
                answer_key.get("preparer_response"), dict
            ):
                raise ValueError("Signed decision replay has no preparer decision record")
            facility_id = challenge.facility_reference
            if not facility_id or facility_id not in facility_by_id:
                raise ValueError(
                    "Every decision replay must name an exact facility ID "
                    "included in the lifecycle dossier"
                )
            facility_record = facility_by_id[facility_id]
            matching_draws = [
                draw
                for draw in facility_record.get("draws", [])
                if draw.get("reference") == challenge.draw_request.reference
            ]
            if len(matching_draws) != 1:
                raise ValueError(
                    "Decision replay must identify one exact draw already recorded on the linked facility"
                )
            stored_draw = matching_draws[0]
            if (
                stored_draw.get("as_of") != challenge.draw_request.as_of.isoformat()
                or stored_draw.get("policy") != challenge.draw_request.policy
            ):
                raise ValueError("Decision replay date or policy differs from the facility draw")
            challenge_sources = [item.model_dump(mode="json") for item in challenge.sources]
            stored_sources = [
                {field: item.get(field) for field in DECISION_SOURCE_FIELDS}
                for item in stored_draw.get("evidence", [])
            ]
            if challenge_sources != stored_sources:
                raise ValueError(
                    "Decision replay sources must exactly match the recorded facility draw evidence"
                )
            stored_racks = {
                (item.get("rack"), item.get("order")): item
                for item in stored_draw.get("racks", [])
            }
            requested_racks = {
                (line.rack, line.order): line for line in challenge.draw_request.racks
            }
            if set(stored_racks) != set(requested_racks):
                raise ValueError("Decision replay racks differ from the recorded facility draw")
            preparer_rows = {
                (item.get("rack"), item.get("order")): item
                for item in answer_key["preparer_response"].get("racks", [])
            }
            if set(preparer_rows) != set(stored_racks):
                raise ValueError("Signed preparer response does not cover the recorded facility draw")
            for pair, recorded in stored_racks.items():
                request = requested_racks[pair]
                response = preparer_rows[pair]
                if (
                    request.requested_cents != recorded.get("requested_cents")
                    or response.get("call") != recorded.get("call")
                    or response.get("exposure_cents")
                    != (
                        recorded["requested_cents"]
                        if recorded.get("call") == "FUND"
                        else 0
                    )
                ):
                    raise ValueError(
                        "Signed preparer call or exposure differs from the recorded facility draw"
                    )
                expected_actions = sorted(
                    check.get("name")
                    for check in recorded.get("checks", [])
                    if not check.get("passed")
                )
                if response.get("required_actions") != expected_actions:
                    raise ValueError(
                        "Signed preparer actions differ from the recorded facility draw"
                    )
                allowed_evidence_ids = {
                    evidence_id
                    for check in recorded.get("checks", [])
                    for evidence_id in check.get("evidence_ids", [])
                }
                cited_evidence_ids = {
                    stored_draw["evidence"][index].get("id")
                    for index in response.get("cited_source_indices", [])
                }
                if not cited_evidence_ids.issubset(allowed_evidence_ids):
                    raise ValueError(
                        "Signed preparer citations differ from the recorded facility draw evidence"
                    )
            replay_items.append(
                (hashlib.sha256(raw).hexdigest(), raw, path, challenge, verification)
            )
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Signed decision replay dossier is malformed") from exc

    replay_items.sort(key=lambda item: item[0])
    if len({item[0] for item in replay_items}) != len(replay_items):
        raise ValueError("Duplicate signed decision replay archives are not allowed")
    entries = []
    reports = []
    links = []
    replay_bytes = {}
    for index, (digest, raw, _, challenge, verification) in enumerate(replay_items, start=1):
        archive_path = f"decision-replays/blind-draw-{index:02d}.zip"
        entry = {
            "path": archive_path,
            "sha256": digest,
            "facility_reference": challenge.facility_reference,
            "challenge_reference": challenge.draw_request.reference,
            "challenge_sha256": verification["challenge_sha256"],
            "evidence_status": EVIDENCE_STATUS,
        }
        entries.append(entry)
        replay_bytes[digest] = raw
        links.append(
            {
                "kind": "facility_decision_replay",
                "deal_id": challenge.facility_reference,
                "challenge_reference": challenge.draw_request.reference,
                "challenge_sha256": verification["challenge_sha256"],
                "source_count": verification["source_count"],
                "replay_sha256": digest,
            }
        )
        reports.append(
            {
                "kind": "blind_draw_replay",
                "facility_reference": challenge.facility_reference,
                "verification": verification,
            }
        )
    return entries, reports, links, replay_bytes


def _analyze(
    facilities: list[dict],
    abs_packages: list[dict],
    oracle_bundles: list[dict],
    trusted_pubkeys: set[str] | None,
    servicing_sources: dict[str, Path],
    trust_bundle: dict | None = None,
    facility_receipt_artifacts: dict[str, Path] | None = None,
    cash_receipt_artifacts: dict[str, Path] | None = None,
    facility_recovery_receipt_artifacts: dict[str, Path] | None = None,
    distribution_receipt_artifacts: dict[str, Path] | None = None,
    distribution_statement_artifacts: dict[str, Path] | None = None,
    disbursement_authorization_trust_bundle: dict | None = None,
    disbursement_authorization_trust_bundle_sha256: str | None = None,
    servicing_receipt_trust_bundle: dict | None = None,
    servicing_receipt_trust_bundle_sha256: str | None = None,
) -> tuple[dict, list[dict]]:
    if not facilities or not abs_packages or not oracle_bundles:
        raise ValueError(
            "A dossier requires facility files, an ABS package, and oracle bundles"
        )
    if len(facilities) + len(abs_packages) + len(oracle_bundles) > MAX_COMPONENTS:
        raise ValueError(f"A dossier can contain at most {MAX_COMPONENTS} components")

    expected_distribution_statements = {
        statement.get("source_sha256")
        for package in abs_packages
        for statement in (package.get("record") or {}).get("distribution_statements", [])
    }
    if set(distribution_statement_artifacts or {}) - expected_distribution_statements:
        raise ValueError(
            "A supplied distribution statement is not referenced by an included ABS package"
        )

    expected_recovery_receipts = {
        digest
        for package in facilities
        for digest in referenced_recovery_receipt_artifact_digests(
            (package.get("record") or {}).get("recovery", [])
        )
    }
    if set(facility_recovery_receipt_artifacts or {}) - expected_recovery_receipts:
        raise ValueError(
            "A supplied facility recovery receipt is not referenced by an included facility"
        )

    facility_by_deal: dict[str, dict] = {}
    collateral_skus: dict[str, set[str]] = {}
    reports = []
    links = []
    for package in facilities:
        report = _component_report(
            "facility",
            package,
            trusted_pubkeys,
            servicing_sources,
            trust_bundle,
            facility_receipt_artifacts,
            facility_recovery_receipt_artifacts=facility_recovery_receipt_artifacts,
            distribution_receipt_artifacts=distribution_receipt_artifacts,
            disbursement_authorization_trust_bundle=disbursement_authorization_trust_bundle,
            disbursement_authorization_trust_bundle_sha256=disbursement_authorization_trust_bundle_sha256,
            servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=servicing_receipt_trust_bundle_sha256,
        )
        record = package["record"]
        facility = record.get("facility") or {}
        deal_id = facility.get("id")
        if not isinstance(deal_id, str) or not deal_id:
            raise ValueError("Facility file is missing its deal ID")
        if deal_id in facility_by_deal:
            raise ValueError(f"Duplicate facility file for deal {deal_id}")
        if facility.get("demo") is not True or record.get("workspace_id") is not None:
            raise ValueError(
                "Only unbound local demo facilities may enter this synthetic dossier"
            )
        draw_claims = report.get("draw_evidence_availability_claims", [])
        if not draw_claims or any(
            claim.get("status") != "SYNTHETIC_SCENARIO_ONLY" for claim in draw_claims
        ):
            raise ValueError("Facility draw evidence must be explicitly synthetic")
        statements = record.get("statements", [])
        exception_statement_ids = {
            statement.get("id")
            for statement in statements
            if any(
                line.get("status") != "matched"
                for line in statement.get("lines", [])
            )
        }
        if not record.get("servicing") or not exception_statement_ids:
            raise ValueError(
                "Facility file must link servicing postings to a statement exception"
            )
        statement_bindings = report.get("statement_provenance_bindings", [])
        if not statement_bindings or any(
            binding.get("evidence_classification") != "SYNTHETIC_SCENARIO"
            for binding in statement_bindings
        ):
            raise ValueError(
                "Every statement must have a conversion manifest classified as synthetic"
            )
        required_digests = {
            binding.get("source_snapshot_sha256") for binding in statement_bindings
        }
        if not required_digests.issubset(servicing_sources):
            raise ValueError(
                "Every synthetic statement source snapshot must be embedded in the dossier"
            )
        snapshot_checks = report.get("statement_source_snapshot_checks", [])
        if any(
            check.get("status") != "SNAPSHOT_AND_ALL_ROWS_MATCHED"
            for check in snapshot_checks
        ):
            raise ValueError(
                "Every embedded servicing source snapshot must match its complete feed mapping"
            )
        recovery_cases = record.get("recovery", [])
        linked_cases = [
            case
            for case in recovery_cases
            if (case.get("statement_exception") or {}).get("statement_id")
            in exception_statement_ids
        ]
        if not linked_cases:
            raise ValueError(
                "Facility file must link a statement exception to a recovery case"
            )
        for case in recovery_cases:
            disposition = case.get("disposition")
            if disposition is not None and disposition.get("synthetic") is not True:
                raise ValueError(
                    "Real or unclassified recovery dispositions cannot enter this synthetic dossier"
                )
            if case.get("proceeds_receipt_reviews"):
                raise ValueError(
                    "Recovery receipt attestations cannot be represented as synthetic cash"
                )
        skus = {
            asset.get("sku")
            for asset in record.get("collateral", [])
            if isinstance(asset.get("sku"), str) and asset.get("sku")
        }
        facility_by_deal[deal_id] = record
        collateral_skus[deal_id] = skus
        links.append(
            {
                "kind": "facility_lifecycle",
                "deal_id": deal_id,
                "statement_exception_ids": sorted(exception_statement_ids),
                "recovery_case_ids": sorted(case["case_id"] for case in linked_cases),
            }
        )
        reports.append({"kind": "facility", "deal_id": deal_id, "verification": report})

    for package in abs_packages:
        report = _component_report(
            "abs",
            package,
            trusted_pubkeys,
            servicing_sources,
            trust_bundle,
            facility_receipt_artifacts=facility_receipt_artifacts,
            cash_receipt_artifacts=cash_receipt_artifacts,
            distribution_receipt_artifacts=distribution_receipt_artifacts,
            facility_records=list(facility_by_deal.values()),
            distribution_statement_artifacts=distribution_statement_artifacts,
        )
        record = package.get("record") or {}
        pool = record.get("pool") or {}
        members = pool.get("members")
        if not isinstance(members, list) or not members:
            raise ValueError("ABS package must identify at least one facility member")
        if any(
            not isinstance(member, dict)
            or not isinstance(member.get("deal_id"), str)
            or not member["deal_id"]
            for member in members
        ):
            raise ValueError("Every ABS pool member must identify a facility deal ID")
        member_ids = sorted(member["deal_id"] for member in members)
        if len(member_ids) != len(set(member_ids)):
            raise ValueError("ABS pool cannot include the same facility more than once")
        if not set(member_ids).issubset(facility_by_deal):
            raise ValueError(
                "Every ABS member must have an included synthetic facility file"
            )
        if any(
            source.get("deal_id") not in set(member_ids)
            for remittance in record.get("remittances", [])
            for source in (remittance.get("cash_sources") or [])
        ):
            raise ValueError("Every ABS cash source must belong to an included pool member")
        for member in members:
            deal_record = facility_by_deal[member["deal_id"]]
            opening = deal_record.get("opening")
            if opening is not None:
                expected_cents = opening.get("commitment_cents")
                if not isinstance(expected_cents, int) or isinstance(
                    expected_cents, bool
                ):
                    raise ValueError(
                        "Included facility opening is missing integer commitment cents"
                    )
            else:
                principal = (deal_record.get("facility") or {}).get("principal")
                if not isinstance(principal, (int, float)) or isinstance(
                    principal, bool
                ):
                    raise ValueError(
                        "Facility without an opening must include numeric principal"
                    )
                expected_cents = int(round(principal * 100))
            contribution_cents = member.get("contribution_cents")
            if (
                not isinstance(contribution_cents, int)
                or isinstance(contribution_cents, bool)
                or contribution_cents != expected_cents
            ):
                raise ValueError(
                    "ABS member contribution differs from the included facility exposure"
                )
        links.append(
            {
                "kind": "abs_membership",
                "pool_reference": pool.get("reference"),
                "deal_ids": member_ids,
            }
        )
        reports.append(
            {
                "kind": "abs",
                "pool_reference": pool.get("reference"),
                "verification": report,
            }
        )

    for package in oracle_bundles:
        report = _component_report(
            "oracle", package, trusted_pubkeys, servicing_sources, trust_bundle
        )
        record = package.get("record") or {}
        if record.get("family") not in {"rental_dscr", "resale_ltv"}:
            raise ValueError("Oracle component uses an unsupported index family")
        matching_deals = sorted(
            deal_id
            for deal_id, skus in collateral_skus.items()
            if record.get("sku") in skus
        )
        if not matching_deals:
            raise ValueError(
                "Oracle SKU must match collateral in an included facility file"
            )
        links.append(
            {
                "kind": "oracle_collateral_sku",
                "family": record.get("family"),
                "sku": record.get("sku"),
                "deal_ids": matching_deals,
                "data_status": report["data_status"],
            }
        )
        reports.append(
            {
                "kind": "oracle",
                "family": record.get("family"),
                "sku": record.get("sku"),
                "verification": report,
            }
        )

    core = {
        "format": FORMAT,
        "evidence_status": EVIDENCE_STATUS,
        "components": [],
        "links": sorted(links, key=lambda item: canonical(item)),
    }
    return core, reports


def create_dossier(
    facility_paths: list[Path],
    abs_paths: list[Path],
    oracle_paths: list[Path],
    servicing_source_paths: list[Path],
    output: Path,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
    decision_replay_paths: list[Path] | None = None,
    decision_replay_trust_bundle_sha256: str | None = None,
    facility_receipt_artifacts: dict[str, Path] | None = None,
    cash_receipt_artifacts: dict[str, Path] | None = None,
    facility_recovery_receipt_artifacts: dict[str, Path] | None = None,
    distribution_receipt_artifacts: dict[str, Path] | None = None,
    distribution_statement_artifacts: dict[str, Path] | None = None,
    disbursement_authorization_trust_bundle: dict | None = None,
    disbursement_authorization_trust_bundle_sha256: str | None = None,
    servicing_receipt_trust_bundle: dict | None = None,
    servicing_receipt_trust_bundle_sha256: str | None = None,
) -> dict:
    inputs = []
    for kind, paths in (
        ("facility", facility_paths),
        ("abs", abs_paths),
        ("oracle", oracle_paths),
    ):
        for path in paths:
            raw, value = _read_json(path)
            inputs.append((kind, raw, value))
    inputs.sort(
        key=lambda item: (
            item[0],
            str(
                (item[2].get("record") or {}).get("facility", {}).get("id")
                or (item[2].get("record") or {}).get("pool", {}).get("reference")
                or (item[2].get("record") or {}).get("sku")
                or ""
            ),
            hashlib.sha256(item[1]).hexdigest(),
        )
    )
    facilities = [value for kind, _, value in inputs if kind == "facility"]
    abs_packages = [value for kind, _, value in inputs if kind == "abs"]
    oracle_bundles = [value for kind, _, value in inputs if kind == "oracle"]
    expected_facility_receipts = set()
    for facility_package in facilities:
        record = facility_package.get("record") or {}
        expected_facility_receipts.update(
            referenced_servicing_receipt_artifact_digests(
                record.get("statements", []), record.get("servicing", [])
            )
        )
    expected_facility_recovery_receipts = {
        digest
        for facility_package in facilities
        for digest in referenced_recovery_receipt_artifact_digests(
            (facility_package.get("record") or {}).get("recovery", [])
        )
    }
    expected_cash_receipts = {
        source.get("evidence_sha256")
        for package in abs_packages
        for remittance in (package.get("record") or {}).get("remittances", [])
        for source in (remittance.get("cash_sources") or [])
    }
    expected_distribution_receipts = {
        review.get("evidence_sha256")
        for package in abs_packages
        for review in (package.get("record") or {}).get("distribution_receipt_reviews", [])
    }
    expected_distribution_statements = {
        statement.get("source_sha256")
        for package in abs_packages
        for statement in (package.get("record") or {}).get("distribution_statements", [])
    }
    if set(facility_receipt_artifacts or {}) - expected_facility_receipts:
        raise ValueError("A supplied facility receipt is not referenced by an included facility")
    if set(facility_recovery_receipt_artifacts or {}) - expected_facility_recovery_receipts:
        raise ValueError(
            "A supplied facility recovery receipt is not referenced by an included facility"
        )
    if set(cash_receipt_artifacts or {}) - expected_cash_receipts:
        raise ValueError("A supplied cash receipt is not referenced by an included ABS package")
    if set(distribution_receipt_artifacts or {}) - expected_distribution_receipts:
        raise ValueError("A supplied distribution receipt is not referenced by an included ABS package")
    if set(distribution_statement_artifacts or {}) - expected_distribution_statements:
        raise ValueError("A supplied distribution statement is not referenced by an included ABS package")
    source_data = {}
    for path in servicing_source_paths:
        raw = path.read_bytes()
        if len(raw) > MAX_SOURCE_BYTES:
            raise ValueError(f"Servicing source exceeds {MAX_SOURCE_BYTES} bytes: {path}")
        digest = hashlib.sha256(raw).hexdigest()
        source_data.setdefault(digest, (raw, path))
    required_source_digests = _required_servicing_source_digests(facilities)
    if set(source_data) != required_source_digests:
        missing = sorted(required_source_digests - set(source_data))
        extra = sorted(set(source_data) - required_source_digests)
        raise ValueError(
            f"Servicing source snapshots must exactly match statement manifests; missing={missing}, extra={extra}"
        )
    servicing_sources = {digest: item[1] for digest, item in source_data.items()}
    core, reports = _analyze(
        facilities,
        abs_packages,
        oracle_bundles,
        trusted_pubkeys,
        servicing_sources,
        trust_bundle,
        facility_receipt_artifacts,
        cash_receipt_artifacts,
        facility_recovery_receipt_artifacts,
        distribution_receipt_artifacts,
        distribution_statement_artifacts,
        disbursement_authorization_trust_bundle,
        disbursement_authorization_trust_bundle_sha256,
        servicing_receipt_trust_bundle,
        servicing_receipt_trust_bundle_sha256,
    )
    decision_replay_entries, decision_replay_reports, decision_replay_links, replay_bytes = (
        _decision_replay_analysis(
            facilities,
            decision_replay_paths or [],
            decision_replay_trust_bundle_sha256,
        )
    )
    if decision_replay_entries:
        core["decision_replays"] = decision_replay_entries
        core["links"] = sorted(
            [*core["links"], *decision_replay_links], key=lambda item: canonical(item)
        )
        reports.extend(decision_replay_reports)
    total_input_bytes = (
        sum(len(raw) for _, raw, _ in inputs)
        + sum(len(raw) for raw, _ in source_data.values())
        + sum(len(raw) for raw in replay_bytes.values())
    )
    if total_input_bytes > MAX_DOSSIER_BYTES:
        raise ValueError(f"Dossier inputs exceed {MAX_DOSSIER_BYTES} bytes")

    entries = []
    counts = {"facility": 0, "abs": 0, "oracle": 0}
    for kind, raw, value in inputs:
        counts[kind] += 1
        name = f"components/{kind}-{counts[kind]:02d}.json"
        record = value.get("record") or {}
        entries.append(
            {
                "kind": kind,
                "path": name,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "format": record.get("format"),
                "identity": _identity(kind, value),
                "evidence_status": EVIDENCE_STATUS,
            }
        )
    core["components"] = entries
    source_entries = _servicing_source_entries(set(source_data))
    core["servicing_sources"] = source_entries
    manifest = {**core, "dossier_sha256": hashlib.sha256(canonical(core)).hexdigest()}
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _write_zip_entry(archive, "manifest.json", canonical(manifest) + b"\n")
        for entry, (_, raw, _) in zip(entries, inputs):
            _write_zip_entry(archive, entry["path"], raw)
        for entry in source_entries:
            _write_zip_entry(
                archive,
                entry["path"],
                source_data[entry["sha256"]][0],
            )
        for entry in decision_replay_entries:
            _write_zip_entry(
                archive,
                entry["path"],
                replay_bytes[entry["sha256"]],
            )
    return {
        "format": FORMAT,
        "evidence_status": EVIDENCE_STATUS,
        "dossier_sha256": manifest["dossier_sha256"],
        "output": str(output),
        "component_count": len(entries),
        "servicing_source_count": len(source_entries),
        "decision_replay_count": len(decision_replay_entries),
        "decision_replay_trust": (
            "PINNED_KEY_REFERENCE_ONLY" if decision_replay_entries else "NOT_INCLUDED"
        ),
        "servicing_sources": source_entries,
        "components": entries,
        "verification": reports,
        "scope": (
            "UNSIGNED_ENVELOPE; COMPONENT_SOURCE_AUTHORITY_AND_INSTITUTIONAL_USE_NOT_ESTABLISHED"
            + (
                "; SIGNED_SYNTHETIC_DRAW_REPLAY_LINKED_TO_FACILITY_EVIDENCE"
                if decision_replay_entries
                else ""
            )
        ),
    }


def _write_zip_entry(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100600 << 16
    archive.writestr(info, data)


def verify_dossier(
    path: Path,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
    decision_replay_trust_bundle_sha256: str | None = None,
    facility_receipt_artifacts: dict[str, Path] | None = None,
    cash_receipt_artifacts: dict[str, Path] | None = None,
    facility_recovery_receipt_artifacts: dict[str, Path] | None = None,
    distribution_receipt_artifacts: dict[str, Path] | None = None,
    distribution_statement_artifacts: dict[str, Path] | None = None,
    disbursement_authorization_trust_bundle: dict | None = None,
    disbursement_authorization_trust_bundle_sha256: str | None = None,
    servicing_receipt_trust_bundle: dict | None = None,
    servicing_receipt_trust_bundle_sha256: str | None = None,
) -> dict:
    if path.stat().st_size > MAX_DOSSIER_ARCHIVE_BYTES:
        raise ValueError("Dossier archive exceeds the 65 MiB compressed size limit")
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("Dossier contains duplicate archive paths")
        if (
            len(infos) > MAX_COMPONENTS + MAX_SERVICING_SOURCES + MAX_DECISION_REPLAYS + 1
            or sum(info.file_size for info in infos) > MAX_DOSSIER_BYTES
        ):
            raise ValueError("Dossier exceeds component count or size limits")
        if "manifest.json" not in names:
            raise ValueError("Dossier is missing manifest.json")
        manifest_info = archive.getinfo("manifest.json")
        if manifest_info.file_size > 1024 * 1024:
            raise ValueError("Dossier manifest exceeds the size limit")
        manifest = strict_json_loads(archive.read("manifest.json").decode("utf-8"))
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise ValueError("Unsupported lifecycle dossier format")
        if manifest.get("evidence_status") != EVIDENCE_STATUS:
            raise ValueError("Dossier evidence status must remain synthetic")
        core = {
            key: value
            for key, value in manifest.items()
            if key != "dossier_sha256"
        }
        digest = hashlib.sha256(canonical(core)).hexdigest()
        if manifest.get("dossier_sha256") != digest:
            raise ValueError("Dossier manifest digest differs")
        components = manifest.get("components")
        servicing_source_entries = manifest.get("servicing_sources")
        decision_replay_entries = manifest.get("decision_replays", [])
        if (
            not isinstance(components, list)
            or not components
            or len(components) > MAX_COMPONENTS
        ):
            raise ValueError("Dossier component list is invalid")
        if (
            not isinstance(servicing_source_entries, list)
            or not servicing_source_entries
            or len(servicing_source_entries) > MAX_SERVICING_SOURCES
        ):
            raise ValueError("Dossier servicing source list is invalid")
        if (
            not isinstance(decision_replay_entries, list)
            or len(decision_replay_entries) > MAX_DECISION_REPLAYS
        ):
            raise ValueError("Dossier decision replay list is invalid")
        if any(not isinstance(item, dict) for item in components):
            raise ValueError("Dossier component list contains an invalid entry")
        if any(not isinstance(item, dict) for item in servicing_source_entries):
            raise ValueError("Dossier servicing source list contains an invalid entry")
        if any(not isinstance(item, dict) for item in decision_replay_entries):
            raise ValueError("Dossier decision replay list contains an invalid entry")
        component_paths = [item.get("path") for item in components]
        if any(not isinstance(name, str) for name in component_paths):
            raise ValueError("Dossier component path is invalid")
        servicing_source_paths = [item.get("path") for item in servicing_source_entries]
        if any(not isinstance(name, str) for name in servicing_source_paths):
            raise ValueError("Dossier servicing source path is invalid")
        decision_replay_paths = [item.get("path") for item in decision_replay_entries]
        if any(not isinstance(name, str) for name in decision_replay_paths):
            raise ValueError("Dossier decision replay path is invalid")
        expected_paths = {
            "manifest.json",
            *component_paths,
            *servicing_source_paths,
            *decision_replay_paths,
        }
        if (
            len(component_paths) != len(set(component_paths))
            or len(servicing_source_paths) != len(set(servicing_source_paths))
            or len(decision_replay_paths) != len(set(decision_replay_paths))
            or set(component_paths) & set(servicing_source_paths)
            or set(component_paths) & set(decision_replay_paths)
            or set(servicing_source_paths) & set(decision_replay_paths)
            or set(names) != expected_paths
        ):
            raise ValueError("Dossier archive entries differ from its manifest")

        values: dict[str, list[dict]] = {"facility": [], "abs": [], "oracle": []}
        for item in components:
            if not isinstance(item, dict) or item.get("kind") not in values:
                raise ValueError("Dossier contains an unknown component kind")
            name = item.get("path")
            if (
                not isinstance(name, str)
                or not COMPONENT_PATH.fullmatch(name)
                or item.get("evidence_status") != EVIDENCE_STATUS
                or not isinstance(item.get("sha256"), str)
                or not SHA256.fullmatch(item["sha256"])
            ):
                raise ValueError("Dossier component manifest entry is invalid")
            info = archive.getinfo(name)
            if info.file_size > MAX_COMPONENT_BYTES:
                raise ValueError("Dossier component exceeds the size limit")
            raw = archive.read(name)
            if hashlib.sha256(raw).hexdigest() != item["sha256"]:
                raise ValueError(f"Dossier component digest differs: {name}")
            try:
                value = strict_json_loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"Dossier component is not UTF-8 JSON: {name}"
                ) from exc
            if not isinstance(value, dict):
                raise ValueError(f"Dossier component is not a JSON object: {name}")
            record = value.get("record") or {}
            if (
                item.get("format") != record.get("format")
                or item.get("identity") != _identity(item["kind"], value)
            ):
                raise ValueError(f"Dossier component identity differs from its manifest: {name}")
            values[item["kind"]].append(value)

        source_paths = {}
        with tempfile.TemporaryDirectory(prefix="computecredit-dossier-") as temp_dir:
            temp_root = Path(temp_dir)
            for item in servicing_source_entries:
                name = item.get("path")
                digest_match = SOURCE_PATH.fullmatch(name) if isinstance(name, str) else None
                digest_value = item.get("sha256")
                if (
                    digest_match is None
                    or item.get("evidence_status") != EVIDENCE_STATUS
                    or not isinstance(digest_value, str)
                    or not SHA256.fullmatch(digest_value)
                    or digest_match.group(1) != digest_value
                ):
                    raise ValueError("Dossier servicing source entry is invalid")
                info = archive.getinfo(name)
                if info.file_size > MAX_SOURCE_BYTES:
                    raise ValueError("Dossier servicing source exceeds the size limit")
                raw = archive.read(name)
                if hashlib.sha256(raw).hexdigest() != digest_value:
                    raise ValueError(f"Dossier servicing source digest differs: {name}")
                snapshot_path = temp_root / f"{digest_value}.csv"
                snapshot_path.write_bytes(raw)
                source_paths[digest_value] = snapshot_path

            required_sources = _required_servicing_source_digests(values["facility"])
            if set(source_paths) != required_sources:
                raise ValueError(
                    "Dossier servicing sources do not match facility statement manifests"
                )
            rebuilt, reports = _analyze(
                values["facility"],
                values["abs"],
                values["oracle"],
                trusted_pubkeys,
                source_paths,
                trust_bundle,
                facility_receipt_artifacts,
                cash_receipt_artifacts,
                facility_recovery_receipt_artifacts,
                distribution_receipt_artifacts,
                distribution_statement_artifacts,
                disbursement_authorization_trust_bundle,
                disbursement_authorization_trust_bundle_sha256,
                servicing_receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256,
            )
            stored_replay_paths = []
            for index, item in enumerate(decision_replay_entries, start=1):
                replay_path = item.get("path")
                replay_digest = item.get("sha256")
                if (
                    not isinstance(replay_path, str)
                    or not DECISION_REPLAY_PATH.fullmatch(replay_path)
                    or item.get("evidence_status") != EVIDENCE_STATUS
                    or not isinstance(replay_digest, str)
                    or not SHA256.fullmatch(replay_digest)
                ):
                    raise ValueError("Dossier decision replay entry is invalid")
                info = archive.getinfo(replay_path)
                if info.file_size > MAX_DECISION_REPLAY_BYTES:
                    raise ValueError("Dossier decision replay exceeds the size limit")
                replay_raw = archive.read(replay_path)
                if hashlib.sha256(replay_raw).hexdigest() != replay_digest:
                    raise ValueError(
                        f"Dossier decision replay digest differs: {replay_path}"
                    )
                replay_file = temp_root / f"decision-replay-{index:02d}.zip"
                replay_file.write_bytes(replay_raw)
                stored_replay_paths.append(replay_file)

            if stored_replay_paths:
                (
                    replay_entries,
                    replay_reports,
                    replay_links,
                    _,
                ) = _decision_replay_analysis(
                    values["facility"],
                    stored_replay_paths,
                    decision_replay_trust_bundle_sha256,
                )
                if replay_entries != decision_replay_entries:
                    raise ValueError(
                        "Dossier decision replay manifest differs from verified archives"
                    )
                rebuilt["decision_replays"] = replay_entries
                rebuilt["links"] = sorted(
                    [*rebuilt["links"], *replay_links],
                    key=lambda item: canonical(item),
                )
                reports.extend(replay_reports)

        if _servicing_source_entries(set(source_paths)) != servicing_source_entries:
            raise ValueError(
                "Dossier servicing source manifest differs from verified snapshots"
            )
        if rebuilt["links"] != manifest.get("links"):
            raise ValueError(
                "Dossier lifecycle links do not match its component records"
            )
        if (
            rebuilt["format"] != manifest["format"]
            or rebuilt["evidence_status"] != manifest["evidence_status"]
        ):
            raise ValueError("Dossier core fields differ from verified component records")
        facility_components = [item for item in reports if item.get("kind") == "facility"]
        facility_reports = [item["verification"] for item in facility_components]
        abs_reports = [item["verification"] for item in reports if item.get("kind") == "abs"]
        abs_cash_links = [
            report.get("cross_component_cash_links", {}) for report in abs_reports
        ]
        cash_link_count = sum(item.get("cash_source_count", 0) for item in abs_cash_links)
        cash_link_counts = {}
        matched_cash_link_cents = 0
        for item in abs_cash_links:
            for status, count in item.get("status_counts", {}).items():
                cash_link_counts[status] = cash_link_counts.get(status, 0) + count
            matched_cash_link_cents += sum(
                link.get("amount_cents", 0)
                for link in item.get("links", [])
                if link.get("status") == "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
            )
        all_cash_links_match = cash_link_count > 0 and cash_link_counts == {
            "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": cash_link_count
        }
        receipt_checks = [
            check
            for report in facility_reports
            for check in report.get("statement_receipt_artifact_checks", [])
        ]
        recovery_receipt_checks = [
            check
            for report in facility_reports
            for check in report.get("recovery_receipt_artifact_checks", [])
        ]
        recovery_reviews = [
            review
            for report in facility_reports
            for review in report.get("recovery_proceeds_receipt_reviews", [])
        ]
        return {
            "format": FORMAT,
            "evidence_status": EVIDENCE_STATUS,
            "dossier_sha256": digest,
            "component_count": len(components),
            "servicing_source_count": len(servicing_source_entries),
            "decision_replay_count": len(decision_replay_entries),
            "decision_replay_trust": (
                "PINNED_KEY_REFERENCE_ONLY"
                if decision_replay_entries
                else "NOT_INCLUDED"
            ),
            "servicing_sources": servicing_source_entries,
            "components": components,
            "verification": reports,
            "cash_evidence_summary": {
                "decision_servicing_lineage": _decision_servicing_lineage(
                    values["facility"], decision_replay_entries
                ),
                "facility_repayment_statement_links": [
                    {
                        "deal_id": item.get("deal_id"),
                        "posting_reference": posting.get("reference"),
                        "amount_cents": posting.get("amount_cents"),
                        "status": posting.get("statement_reconciliation_status"),
                        "observations": posting.get(
                            "statement_reconciliation_observations", []
                        ),
                    }
                    for item in facility_components
                    for posting in item["verification"].get("repayment_postings", [])
                ],
                "facility_repayments": [
                    {
                        "deal_id": item.get("deal_id"),
                        "posting_count": item["verification"].get(
                            "repayment_posting_count", 0
                        ),
                        "posted_cents": item["verification"].get(
                            "repayment_posted_cents", 0
                        ),
                        "references": [
                            entry.get("reference")
                            for entry in item["verification"].get(
                                "repayment_postings", []
                            )
                        ],
                        "receipt_review_statuses": [
                            entry.get("receipt_review_status")
                            for entry in item["verification"].get(
                                "repayment_postings", []
                            )
                        ],
                        "receipt_review_signature_statuses": [
                            entry.get("receipt_review_signature_status")
                            for entry in item["verification"].get(
                                "repayment_postings", []
                            )
                            if entry.get("receipt_review_signature_status")
                        ],
                        "source_receipt_signature_statuses": [
                            entry.get("source_receipt_signature_status")
                            for entry in item["verification"].get("repayment_postings", [])
                            if entry.get("source_receipt_signature_status")
                        ],
                    }
                    for item in facility_components
                ],
                "facility_repayment_posted_cents": sum(
                    report.get("repayment_posted_cents", 0)
                    for report in facility_reports
                ),
                "facility_repayment_statuses": sorted(
                    {
                        report.get("repayment_cash_evidence_status", "UNKNOWN")
                        for report in facility_reports
                    }
                ),
                "facility_receipt_review_statuses": sorted(
                    {
                        report.get(
                            "repayment_receipt_review_status", "UNKNOWN"
                        )
                        for report in facility_reports
                    }
                ),
                "facility_receipt_review_signature_statuses": sorted(
                    {
                        status
                        for report in facility_reports
                        for status in report.get(
                            "repayment_receipt_review_signature_statuses", {}
                        )
                    }
                ),
                "facility_receipt_source_signature_statuses": sorted(
                    {
                        status
                        for report in facility_reports
                        for status in report.get("servicing_receipt_source_signature_statuses", {}).values()
                    }
                ),
                "reported_unverified_receipt_claim_cents": sum(
                    report.get("reported_unverified_receipt_claim_cents", 0)
                    for report in facility_reports
                ),
                "reported_unverified_receipt_claim_count": sum(
                    report.get("reported_unverified_receipt_claim_count", 0)
                    for report in facility_reports
                ),
                "reported_receipt_artifact_checks": {
                    "total": len(receipt_checks),
                    "matched_unverified": sum(
                        check.get("status") == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
                        for check in receipt_checks
                    ),
                    "not_supplied": sum(
                        check.get("status") == "RECEIPT_ARTIFACT_NOT_SUPPLIED"
                        for check in receipt_checks
                    ),
                },
                "recovery_receipt_artifact_checks": {
                    "total": len(recovery_receipt_checks),
                    "matched_unverified": sum(
                        check.get("status") == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
                        for check in recovery_receipt_checks
                    ),
                    "not_supplied": sum(
                        check.get("status") == "RECOVERY_RECEIPT_ARTIFACT_NOT_SUPPLIED"
                        for check in recovery_receipt_checks
                    ),
                },
                "abs_receipts_reconciled": sum(
                    report.get("receipts_reconciled", 0) for report in abs_reports
                ),
                "abs_collected_cash_cents": sum(
                    report.get("collected_cash_cents", 0) for report in abs_reports
                ),
                "abs_receipt_status_counts": {
                    status: sum(
                        report.get("receipt_status_counts", {}).get(status, 0)
                        for report in abs_reports
                    )
                    for status in sorted({
                        status
                        for report in abs_reports
                        for status in report.get("receipt_status_counts", {})
                    })
                },
                "abs_receipt_status_cents": {
                    status: sum(
                        report.get("receipt_status_cents", {}).get(status, 0)
                        for report in abs_reports
                    )
                    for status in sorted({
                        status
                        for report in abs_reports
                        for status in report.get("receipt_status_cents", {})
                    })
                },
                "abs_to_facility_cash_links": {
                    "source_count": cash_link_count,
                    "status_counts": cash_link_counts,
                    "matched_amount_cents": matched_cash_link_cents,
                    "all_links_match": all_cash_links_match if cash_link_count else None,
                },
                "recovery_receipt_review_statuses": sorted(
                    {review.get("status", "UNKNOWN") for review in recovery_reviews}
                ),
                "rvi_receipt_review_statuses": sorted(
                    {
                        status
                        for report in facility_reports
                        for status in report.get("rvi_receipt_review_statuses", [])
                    }
                ),
                "interpretation": (
                    "REPLAYED_COMPONENT_TOTALS_AND_ABS_TO_FACILITY_REFERENCE_AMOUNT_DIGEST_STATUS_LINKS; "
                    "LINK_MATCHES_DO_NOT_PROVE_SETTLEMENT; SOURCE_AUTHORITY_AND_CASH_CUSTODY_NOT_ESTABLISHED"
                    if all_cash_links_match
                    else "REPLAYED_COMPONENT_TOTALS_ONLY; FACILITY_POSTINGS_ARE_INTERNAL_LEDGER_EVENTS; "
                    "RECEIPT_ARTIFACT_MATCHES_DO_NOT_PROVE_SETTLEMENT; "
                    "ABS_RECONCILIATION_DOES_NOT_ESTABLISH_SOURCE_AUTHORITY; "
                    "FACILITY_AND_ABS_AMOUNTS_ARE_NOT_CROSS_RECONCILED"
                ),
            },
            "integrity_verified": True,
            "signer_trust": (
                "TRUST_BUNDLE_CHECKED"
                if trust_bundle is not None
                else "CHECKED_AGAINST_CALLER_TRUST_SET"
                if trusted_pubkeys is not None
                else "NOT_ESTABLISHED"
            ),
            "source_authenticity": "NOT_ESTABLISHED_BY_DOSSIER",
            "scope": (
                "COMPONENTS_AND_SERVICING_SOURCE_SNAPSHOTS_REPLAYED; "
                "NOT_INSTITUTIONAL_EVIDENCE"
                + (
                    "; SIGNED_SYNTHETIC_DRAW_REPLAY_LINKED_TO_FACILITY_EVIDENCE"
                    if decision_replay_entries
                    else ""
                )
            ),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser(
        "create", help="package synthetic facility, ABS, and oracle exports"
    )
    create.add_argument("--facility-file", action="append", required=True, type=Path)
    create.add_argument("--abs-package", action="append", required=True, type=Path)
    create.add_argument("--oracle-bundle", action="append", required=True, type=Path)
    create.add_argument(
        "--servicing-source",
        action="append",
        required=True,
        type=Path,
        help="Original CSV snapshot for a statement conversion manifest; repeat as needed",
    )
    create.add_argument("--output", required=True, type=Path)
    create.add_argument("--trusted-public-keys", type=Path)
    create.add_argument("--trust-bundle", type=Path)
    create.add_argument("--trust-bundle-sha256")
    create.add_argument("--disbursement-authorization-trust-bundle", type=Path)
    create.add_argument("--disbursement-authorization-trust-bundle-sha256")
    create.add_argument("--servicing-receipt-trust-bundle", type=Path)
    create.add_argument("--servicing-receipt-trust-bundle-sha256")
    create.add_argument("--decision-replay", action="append", type=Path)
    create.add_argument("--decision-replay-trust-bundle-sha256")
    create.add_argument(
        "--facility-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private receipt bytes referenced by an included facility file; repeat as needed",
    )
    create.add_argument(
        "--cash-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private receipt bytes referenced by an included ABS cash source; repeat as needed",
    )
    create.add_argument(
        "--distribution-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private receipt bytes referenced by an ABS distribution review; repeat as needed",
    )
    create.add_argument(
        "--distribution-statement",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply the original payout statement CSV referenced by an ABS package; repeat as needed",
    )
    create.add_argument(
        "--facility-recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private recovery receipt bytes referenced by an included facility file; repeat as needed",
    )
    verify = subparsers.add_parser("verify", help="verify a lifecycle dossier offline")
    verify.add_argument("dossier", type=Path)
    verify.add_argument("--trusted-public-keys", type=Path)
    verify.add_argument("--trust-bundle", type=Path)
    verify.add_argument("--trust-bundle-sha256")
    verify.add_argument("--disbursement-authorization-trust-bundle", type=Path)
    verify.add_argument("--disbursement-authorization-trust-bundle-sha256")
    verify.add_argument("--servicing-receipt-trust-bundle", type=Path)
    verify.add_argument("--servicing-receipt-trust-bundle-sha256")
    verify.add_argument("--decision-replay-trust-bundle-sha256")
    verify.add_argument(
        "--facility-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private receipt bytes referenced by an included facility file; repeat as needed",
    )
    verify.add_argument(
        "--cash-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private receipt bytes referenced by an included ABS cash source; repeat as needed",
    )
    verify.add_argument(
        "--distribution-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private receipt bytes referenced by an ABS distribution review; repeat as needed",
    )
    verify.add_argument(
        "--distribution-statement",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply the original payout statement CSV referenced by an ABS package; repeat as needed",
    )
    verify.add_argument(
        "--facility-recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply private recovery receipt bytes referenced by an included facility file; repeat as needed",
    )
    args = parser.parse_args()
    keys = _trusted_keys(args.trusted_public_keys)
    if bool(args.trust_bundle) != bool(args.trust_bundle_sha256):
        parser.error("--trust-bundle and --trust-bundle-sha256 must be supplied together")
    trust_bundle = None
    trust_digest = None
    if args.trust_bundle:
        from packages.reviewer.signing_trust import load_pinned_bundle

        trust_bundle, trust_digest = load_pinned_bundle(
            args.trust_bundle, args.trust_bundle_sha256
        )
    if bool(args.disbursement_authorization_trust_bundle) != bool(
        args.disbursement_authorization_trust_bundle_sha256
    ):
        parser.error("--disbursement-authorization-trust-bundle and its SHA-256 pin must be supplied together")
    disbursement_trust_bundle = None
    disbursement_trust_digest = None
    if args.disbursement_authorization_trust_bundle:
        from packages.servicing.disbursement_authorization import load_pinned_trust_bundle
        disbursement_trust_bundle = load_pinned_trust_bundle(
            args.disbursement_authorization_trust_bundle,
            args.disbursement_authorization_trust_bundle_sha256,
        )
        disbursement_trust_digest = args.disbursement_authorization_trust_bundle_sha256
    if bool(args.servicing_receipt_trust_bundle) != bool(args.servicing_receipt_trust_bundle_sha256):
        parser.error("--servicing-receipt-trust-bundle and its SHA-256 pin must be supplied together")
    servicing_receipt_trust_bundle = None
    servicing_receipt_trust_digest = None
    if args.servicing_receipt_trust_bundle:
        from packages.servicing.receipt_attestation import load_pinned_trust_bundle

        servicing_receipt_trust_bundle = load_pinned_trust_bundle(
            args.servicing_receipt_trust_bundle, args.servicing_receipt_trust_bundle_sha256
        )
        servicing_receipt_trust_digest = args.servicing_receipt_trust_bundle_sha256
    if args.command == "create":
        result = create_dossier(
            args.facility_file,
            args.abs_package,
            args.oracle_bundle,
            args.servicing_source,
            args.output,
            keys,
            trust_bundle,
            args.decision_replay,
            args.decision_replay_trust_bundle_sha256,
            _artifact_paths(args.facility_receipt),
            _artifact_paths(args.cash_receipt),
            _artifact_paths(args.facility_recovery_receipt),
            _artifact_paths(args.distribution_receipt),
            _artifact_paths(args.distribution_statement),
            disbursement_trust_bundle,
            disbursement_trust_digest,
            servicing_receipt_trust_bundle,
            servicing_receipt_trust_digest,
        )
    else:
        result = verify_dossier(
            args.dossier,
            keys,
            trust_bundle,
            args.decision_replay_trust_bundle_sha256,
            _artifact_paths(args.facility_receipt),
            _artifact_paths(args.cash_receipt),
            _artifact_paths(args.facility_recovery_receipt),
            _artifact_paths(args.distribution_receipt),
            _artifact_paths(args.distribution_statement),
            disbursement_trust_bundle,
            disbursement_trust_digest,
            servicing_receipt_trust_bundle,
            servicing_receipt_trust_digest,
        )
    if trust_digest:
        result["trust_bundle_sha256"] = trust_digest
        result["signer_trust"] = "PINNED_TRUST_BUNDLE_CHECKED"
    if disbursement_trust_digest:
        result["disbursement_authorization_trust_bundle_sha256"] = disbursement_trust_digest
    if servicing_receipt_trust_digest:
        result["servicing_receipt_trust_bundle_sha256"] = servicing_receipt_trust_digest
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
