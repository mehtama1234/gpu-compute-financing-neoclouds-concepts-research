"""Verify a downloaded facility record with python -m packages.reviewer.verify FILE."""

import hashlib
import argparse
import json
import re
from datetime import date, datetime, timezone
from uuid import uuid5, NAMESPACE_URL
from pathlib import Path
from apps.api.draws import canonical, replay_packet_payload
from apps.api.reconciliation import (
    ConversionManifest,
    bind_conversion_manifest,
    parse_statement,
    reconcile,
    statement_postings,
)
from packages.draw_policy.review import DrawRequest, evaluate, POLICY
from packages.draw_policy.encumbrance import encumbrance_sources, facility_attribution
from packages.servicing.convert_feed import file_sha256, verify_source_rows
from apps.api.draw_disbursement import (
    reconcile_draw_disbursements,
    disbursement_replay_commitment,
    booking_events_snapshot,
)
from packages.oracle.recovery import has_permissioned_review_provenance
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.servicing.authorization import verify_attestation

SOURCE_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_recovery_sale_observation_exports(recovery_cases, trusted_pubkeys, trust_bundle):
    """Check sale observation and reviewer packet integrity in a sealed facility file.

    This verifies the declared observation/review chain only. Sale bytes and the
    permission grant remain separate evidence inputs and are verified by an oracle
    recovery witness.
    """
    from packages.oracle.recovery import (
        observation_packet_sha256,
        recovery_review_statement_sha256,
    )
    from apps.api.security.attestation import verify_attestation as verify_review_attestation

    summaries = []
    all_observation_ids = set()
    for case in recovery_cases:
        disposition = case.get("disposition") or {}
        disposition_id = disposition.get("id")
        exports = case.get("sale_observations", [])
        require(isinstance(exports, list), "Recovery sale observation export is malformed")
        observations = []
        sale_serials = set()
        sale_proceeds = 0
        for export in exports:
            require(isinstance(export, dict), "Recovery sale observation export is malformed")
            observation = export.get("observation")
            reviews = export.get("reviews", [])
            require(isinstance(observation, dict) and isinstance(reviews, list), "Recovery sale observation packet is malformed")
            observation_id = observation.get("id")
            require(
                isinstance(observation_id, str)
                and observation_id not in all_observation_ids
                and observation.get("disposition_id") == disposition_id
                and isinstance(disposition_id, str),
                "Recovery sale observation disposition binding differs",
            )
            all_observation_ids.add(observation_id)
            serials = observation.get("serials")
            require(
                isinstance(serials, list)
                and serials
                and len(serials) == len(set(serials))
                and isinstance(observation.get("quantity"), int)
                and observation["quantity"] == len(serials)
                and isinstance(observation.get("proceeds_cents"), int)
                and observation["proceeds_cents"] > 0
                and isinstance(observation.get("synthetic"), bool)
                and observation.get("synthetic") is disposition.get("synthetic"),
                "Recovery sale observation fields or classification differ",
            )
            digest = observation.get("data", {}).get("evidence_sha256")
            input_digest = (observation.get("data", {}).get("input") or {}).get("evidence_sha256")
            require(
                isinstance(digest, str)
                and SOURCE_SHA256.fullmatch(digest)
                and digest == input_digest,
                "Recovery sale evidence digest differs from its input",
            )
            packet_sha256 = observation_packet_sha256(observation)
            reviewers = set()
            decisions = []
            review_signature_statuses = []
            require(len(reviews) <= 2, "Recovery sale observation has too many reviews")
            for review in reviews:
                require(isinstance(review, dict), "Recovery sale observation review is malformed")
                reviewer = review.get("reviewer")
                data = review.get("data") or {}
                require(
                    isinstance(reviewer, str)
                    and reviewer
                    and reviewer not in reviewers
                    and reviewer != observation.get("data", {}).get("recorded_by")
                    and review.get("observation_id") == observation_id
                    and review.get("decision") in {"accept", "reject"}
                    and data.get("reviewer") == reviewer
                    and data.get("decision") == review.get("decision")
                    and data.get("observation_sha256") == packet_sha256,
                    "Recovery sale review binding or reviewer separation differs",
                )
                reviewers.add(reviewer)
                decisions.append(review["decision"])
                attestation = data.get("attestation")
                if attestation is None:
                    require(
                        data.get("statement_sha256") is None,
                        "Unsigned recovery review contains a statement digest",
                    )
                    review_signature_statuses.append("LEGACY_UNSIGNED_REVIEW")
                else:
                    statement_sha256 = recovery_review_statement_sha256(
                        review_id=review.get("id"),
                        observation_id=observation_id,
                        reviewer=reviewer,
                        decision=review.get("decision"),
                        evidence_reference=data.get("evidence_reference"),
                        observation_sha256=packet_sha256,
                    )
                    require(
                        data.get("statement_sha256") == statement_sha256
                        and attestation.get("signer_role") == "credit_officer"
                        and attestation.get("signer_subject_hash") == hashlib.sha256(reviewer.encode()).hexdigest(),
                        "Recovery sale review signature binding differs",
                    )
                    try:
                        verify_review_attestation(
                            statement_sha256,
                            attestation,
                            trusted_pubkeys=trusted_pubkeys,
                            trust_bundle=trust_bundle,
                        )
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ValueError("Recovery sale review signature is invalid") from exc
                    review_signature_statuses.append("REVIEW_SIGNATURE_VERIFIED_OR_TRUST_UNCHECKED")
            if observation.get("synthetic"):
                require(not reviews, "Synthetic recovery sale observations cannot carry review claims")
                observation_status = "SYNTHETIC_SCENARIO"
            elif "reject" in decisions:
                observation_status = "REJECTED"
            elif len(decisions) == 2 and set(decisions) == {"accept"}:
                observation_status = "ACCEPTED_TWO_REVIEWERS"
            elif decisions:
                observation_status = "PENDING_SECOND_REVIEW"
            else:
                observation_status = "PENDING_REVIEW"
            observations.append({
                "observation_id": observation_id,
                "disposition_id": disposition_id,
                "sku": observation.get("sku"),
                "sale_day": observation.get("sale_day"),
                "participant": observation.get("participant"),
                "serials": serials,
                "proceeds_cents": observation.get("proceeds_cents"),
                "evidence_sha256": digest,
                "observation_sha256": packet_sha256,
                "review_count": len(reviews),
                "review_decisions": decisions,
                "review_signature_statuses": review_signature_statuses,
                "permission_status": (
                    "SYNTHETIC_NOT_APPLICABLE"
                    if observation.get("synthetic")
                    else "PERMISSION_CLAIM_PRESENT_UNVERIFIED"
                    if (observation.get("data", {}).get("input") or {}).get("permission_evidence")
                    else "PERMISSION_EVIDENCE_MISSING"
                ),
                "sale_evidence_artifact_status": "NOT_INCLUDED; VERIFY_WITH_ORACLE_RECOVERY_WITNESS",
                "status": observation_status,
            })
            sale_serials.update(serials)
            sale_proceeds += observation["proceeds_cents"]
        if disposition_id:
            require(
                sale_proceeds <= (disposition.get("command") or {}).get("proceeds_cents", -1)
                and sale_serials.issubset(set((disposition.get("command") or {}).get("serials", []))),
                "Recovery sale observations exceed or mismatch their disposition",
            )
        summaries.append({
            "case_id": case.get("case_id"),
            "disposition_id": disposition_id,
            "observation_count": len(observations),
            "observations": observations,
            "allocated_sale_proceeds_cents": sale_proceeds,
            "unallocated_disposition_proceeds_cents": (
                (disposition.get("command") or {}).get("proceeds_cents", 0) - sale_proceeds
                if disposition_id else 0
            ),
            "status": "SALE_OBSERVATIONS_REPLAYED" if observations else "SALE_OBSERVATIONS_NOT_SUPPLIED",
            "scope": "OBSERVATION_AND_REVIEW_METADATA_ONLY; SOURCE_BYTES_AND_PERMISSION_AUTHORITY_REQUIRE_ORACLE_WITNESS_REPLAY",
        })
    return summaries


def verify_signed_receipt_review_attestation(
    review, workspace_id, trust_bundle, route
):
    require(
        review.get("review_version") == 2,
        "Recovery receipt review version is unsupported",
    )
    require(
        trust_bundle is not None,
        "Signed reviewer claim requires a signing trust bundle",
    )
    require(
        isinstance(workspace_id, str)
        and workspace_id
        and review.get("workspace_id") == workspace_id,
        "Recovery receipt review workspace binding differs",
    )
    from apps.api.security.access import WRITE_ROLE_POLICIES

    require(
        review.get("reviewer_role")
        in WRITE_ROLE_POLICIES.get(route, frozenset()),
        "Signed reviewer role is not authorized for its route",
    )
    attestation = review.get("review_attestation")
    require(
        isinstance(attestation, dict),
        "Signed reviewer claim is missing its attestation",
    )
    statement = {
        key: value
        for key, value in review.items()
        if key not in {"statement_sha256", "review_attestation"}
    }
    statement_digest = hashlib.sha256(canonical(statement)).hexdigest()
    require(
        review.get("statement_sha256") == statement_digest,
        "Reviewer claim statement digest differs",
    )
    from apps.api.security.attestation import verify_attestation

    verified = verify_attestation(statement_digest, attestation, trust_bundle=trust_bundle)
    require(
        verified.get("signer_role") == "credit_officer"
        and verified.get("signer_subject_hash")
        == hashlib.sha256(review["verified_by"].encode("utf-8")).hexdigest(),
        "Recovery receipt review signer differs from its reviewer",
    )
    return f"CRYPTOGRAPHICALLY_VALID; TRUSTED_KEY_{verified['trust_status'].upper()}"


def verify_recovery_receipt_review_attestation(review, workspace_id, trust_bundle):
    return verify_signed_receipt_review_attestation(
        review,
        workspace_id,
        trust_bundle,
        "/api/v1/recovery/{key}/verify-proceeds-receipt",
    )


def verify_recovery_replay_reviews(recovery_cases, workspace_id, trust_bundle):
    """Verify API review claims and their case/disposition/access-audit bindings."""
    summaries = []
    seen = set()

    def timestamp(value):
        if not isinstance(value, str):
            raise ValueError("Recovery replay access-audit timestamp is invalid")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)

    for case in recovery_cases:
        events = [
            event for event in case.get("history", [])
            if event.get("action") == "offline recovery replay review registered"
        ]
        disposition = case.get("disposition")
        require(disposition is not None or not events, "Recovery replay review exists without a disposition")
        disposition_core = {
            key: value for key, value in (disposition or {}).items()
            if key not in {"id", "reference"}
        }
        disposition_digest = hashlib.sha256(canonical(disposition_core)).hexdigest() if disposition else None
        for event in events:
            review = event.get("replay_review")
            require(isinstance(review, dict), "Recovery replay review event is malformed")
            record_digest = review.get("replay_record_sha256")
            reviewer = review.get("reviewer_reference")
            identity = (case["case_id"], record_digest, reviewer)
            require(identity not in seen, "Recovery replay review is duplicated for this operator record and reviewer")
            seen.add(identity)
            require(
                review.get("status") == "OFFLINE_REPLAY_REVIEW_REGISTERED"
                and review.get("case_id") == case["case_id"]
                and review.get("deal_id") == case.get("deal_id")
                and review.get("disposition_id") == disposition.get("id")
                and review.get("disposition_sha256") == disposition_digest
                and isinstance(record_digest, str) and SOURCE_SHA256.fullmatch(record_digest)
                and isinstance(review.get("replay_report_sha256"), str)
                and SOURCE_SHA256.fullmatch(review["replay_report_sha256"])
                and isinstance(review.get("review_attestation_sha256"), str)
                and SOURCE_SHA256.fullmatch(review["review_attestation_sha256"])
                and isinstance(review.get("reviewer_trust_bundle_sha256"), str)
                and SOURCE_SHA256.fullmatch(review["reviewer_trust_bundle_sha256"])
                and isinstance(review.get("operator_reference"), str)
                and review.get("operator_reference")
                and reviewer != review.get("operator_reference")
                and review.get("verified_by") == reviewer
                and review.get("decision") in {"confirmed", "disputed"}
                and isinstance(review.get("rationale"), str)
                and review["rationale"].strip()
                and review.get("evidence_classification") == (
                    "SYNTHETIC_SCENARIO"
                    if disposition.get("synthetic") is True
                    else "REPORTED_UNVERIFIED"
                )
                and review.get("offline_signature_status")
                == "CALLER_SUPPLIED_DIGEST; API_DID_NOT_REVERIFY_OFFLINE_ATTESTATION",
                "Recovery replay review differs from its sealed disposition or claim contract",
            )
            signature_status = "UNSIGNED_REVIEWER_CLAIM"
            if review.get("review_version") is not None:
                signature_status = verify_signed_receipt_review_attestation(
                    review,
                    workspace_id,
                    trust_bundle,
                    "/api/v1/recovery/{key}/replay-review",
                )
            access_request_id = event.get("access_request_id")
            access_audit_status = "NO_PRODUCTION_REQUEST_ID" if access_request_id is None else "LINKED_TO_PRODUCTION_ACCESS_JOURNAL"
            if access_request_id is not None:
                audit = event.get("access_audit") or {}
                link = audit.get("resource_link") or {}
                attempt = audit.get("attempt") or {}
                outcome = audit.get("outcome") or {}
                require(
                    isinstance(access_request_id, str) and access_request_id
                    and link.get("request_id") == access_request_id
                    and link.get("workspace_id")
                    and (workspace_id is None or link.get("workspace_id") == workspace_id)
                    and link.get("principal") == reviewer
                    and link.get("action") == "record_replay_review"
                    and link.get("resource_type") == "recovery_case"
                    and link.get("resource_id") == case["case_id"]
                    and attempt.get("request_id") == access_request_id
                    and attempt.get("principal") == reviewer
                    and attempt.get("workspace_id") == link.get("workspace_id")
                    and attempt.get("method") == "POST"
                    and attempt.get("resource") == "/api/v1/recovery/{key}/replay-review"
                    and attempt.get("decision") == "ALLOW"
                    and attempt.get("policy_version") == "workspace-access/1"
                    and outcome.get("request_id") == access_request_id
                    and outcome.get("principal") == reviewer
                    and outcome.get("workspace_id") == link.get("workspace_id")
                    and outcome.get("method") == "POST"
                    and outcome.get("resource") == "/api/v1/recovery/{key}/replay-review"
                    and outcome.get("decision") == "ALLOW"
                    and outcome.get("response_status") == 201
                    and outcome.get("policy_version") == "workspace-access/1"
                    and timestamp(link["occurred_at"]) >= timestamp(attempt["occurred_at"])
                    and timestamp(outcome["occurred_at"]) >= timestamp(link["occurred_at"]),
                    "Recovery replay review access audit attribution differs",
                )
            summaries.append({
                "case_id": case["case_id"],
                "record_sha256": record_digest,
                "report_sha256": review["replay_report_sha256"],
                "reviewer_reference": reviewer,
                "decision": review["decision"],
                "reviewer_signature_status": signature_status,
                "access_audit_status": access_audit_status,
                "evidence_classification": review.get("evidence_classification"),
                "scope": review.get("scope"),
            })
    return summaries


def verify_servicing_receipt_review_history(
    event,
    facility_id,
    base_review,
    workspace_id,
    reviewer_trust_bundle,
    receipt_trust_bundle,
    receipt_trust_bundle_sha256,
):
    history = event.get("receipt_review_history") or []
    if not isinstance(history, list) or len(history) > 10000:
        raise ValueError("Servicing receipt review history is malformed")
    if not history:
        return base_review, "ACTIVE", None, []
    require(isinstance(base_review, dict), "Servicing receipt review history has no base receipt review")
    base_digest = hashlib.sha256(canonical(base_review)).hexdigest()
    previous_digest = base_digest
    prior_reviewers = {base_review.get("verified_by"), event.get("officer")}
    expected_posting_digest = hashlib.sha256(
        canonical({key: value for key, value in event.items() if key not in {"receipt_review", "receipt_review_history"}})
    ).hexdigest()
    effective_review = base_review
    current_state = "ACTIVE"
    statuses = []
    for sequence, item in enumerate(history, start=1):
        if not isinstance(item, dict):
            raise ValueError("Servicing receipt review event is malformed")
        signing_fields = {"review_version", "workspace_id", "reviewer_role", "statement_sha256", "review_attestation", "access_request_id"}
        core = {key: value for key, value in item.items() if key not in signing_fields | {"event_sha256"}}
        event_digest = hashlib.sha256(canonical(core)).hexdigest()
        require(
            item.get("format") == "computecredit-servicing-receipt-review-event/1"
            and item.get("deal_id") == facility_id,
            "Servicing receipt review event has an invalid format or facility binding",
        )
        # The facility reference is checked against the package's facility ID by the caller.
        require(
            item.get("posting_reference") == event.get("reference")
            and item.get("posting_sha256") == expected_posting_digest
            and item.get("sequence") == sequence
            and item.get("previous_event_sha256") == previous_digest
            and item.get("base_receipt_review_sha256") == base_digest
            and item.get("event_sha256") == event_digest
            and item.get("action") in {"dispute", "amend"}
            and item.get("verified_by")
            and item.get("verified_by") not in prior_reviewers
            and isinstance(item.get("reason"), str) and item["reason"].strip(),
            "Servicing receipt review event chain or reviewer binding differs",
        )
        if item.get("review_version") is not None:
            verify_signed_receipt_review_attestation(
                item,
                workspace_id,
                reviewer_trust_bundle,
                "/api/v1/deals/{deal_id}/servicing/{posting_reference}/receipt-review-events",
            )
        if item["action"] == "dispute":
            require(
                item.get("status") == "RECEIPT_DISPUTED_NOT_COLLECTIBLE"
                and item.get("replacement_review") is None,
                "Servicing receipt dispute event is malformed",
            )
            current_state = "DISPUTED"
        else:
            replacement = item.get("replacement_review")
            require(
                isinstance(replacement, dict)
                and replacement.get("status") == "REVIEWER_ATTESTATION_RECORDED"
                and replacement.get("posting_reference") == event.get("reference")
                and replacement.get("posting_sha256") == expected_posting_digest
                and replacement.get("recorded_by") == event.get("officer")
                and replacement.get("verified_by") == item.get("verified_by")
                and replacement.get("verified_by") != event.get("officer")
                and replacement.get("amount_cents") == event.get("amount_cents")
                and replacement.get("receipt_reference")
                and SOURCE_SHA256.fullmatch(replacement.get("evidence_sha256", ""))
                and replacement.get("source_attestation_status") == "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
                "Servicing receipt amendment does not match its posting",
            )
            source_attestation = replacement.get("source_attestation")
            require(source_attestation is not None, "Servicing receipt amendment has no source attestation")
            from packages.servicing.receipt_attestation import receipt_statement, verify_attestation

            try:
                statement = receipt_statement(source_attestation)
            except ValueError as exc:
                raise ValueError("Servicing receipt amendment source attestation is malformed") from exc
            expected = {
                "facility_reference": item.get("deal_id"),
                "posting_reference": event.get("reference"),
                "receipt_reference": replacement.get("receipt_reference"),
                "source_system": replacement.get("source_identity"),
                "source_authority": replacement.get("source_authority"),
                "amount_cents": event.get("amount_cents"),
                "currency": "USD",
                "settled_at": replacement.get("settled_at"),
                "evidence_sha256": replacement.get("evidence_sha256"),
            }
            require(all(statement.get(key) == value for key, value in expected.items()), "Servicing receipt amendment source binding differs")
            if receipt_trust_bundle is not None:
                try:
                    source_result = verify_attestation(
                        source_attestation,
                        receipt_trust_bundle,
                        expected_bundle_sha256=receipt_trust_bundle_sha256,
                        expected=expected,
                    )
                except ValueError as exc:
                    raise ValueError("Servicing receipt amendment source signature is invalid") from exc
                statuses.append(source_result["status"])
            else:
                statuses.append("SOURCE_SIGNATURE_NOT_CHECKED")
            effective_review = replacement
            current_state = "ACTIVE"
        prior_reviewers.add(item["verified_by"])
        previous_digest = event_digest
    return effective_review, current_state, previous_digest, statuses


def statement_provenance_binding(statement):
    manifest = statement.get("conversion_manifest") or {}
    binding = {
        "reference": statement["reference"],
        "status": statement.get("conversion_manifest_status", "NOT_PROVIDED"),
        "evidence_classification": manifest.get("evidence_classification"),
        "facility_reference": manifest.get("facility_reference"),
        "source_system": manifest.get("source_system"),
        "source_snapshot_sha256": manifest.get("source_snapshot_sha256"),
        "included_source_statuses": manifest.get("included_source_statuses", []),
        "reported_unverified_receipt_claims": sum(
            item.get("receipt_status") == "REPORTED_UNVERIFIED"
            for item in [
                *manifest.get("included_records", []),
                *manifest.get("excluded_records", []),
            ]
        ),
        "scope": (
            "CSV_AND_SOURCE_MANIFEST_BINDING_RECOMPUTED; SOURCE_AUTHENTICITY_AND_CASH_UNVERIFIED"
            if manifest
            else "CSV_DIGEST_AND_LEDGER_REPLAYED; SOURCE_AUTHENTICITY_AND_CASH_UNVERIFIED"
        ),
    }
    if manifest.get("authorization_reference") or manifest.get("authorization_sha256"):
        binding.update(
            authorization_reference=manifest.get("authorization_reference"),
            authorization_artifact_sha256=manifest.get("authorization_sha256"),
            authorization_claims=manifest.get("authorization_claims"),
            authorization_artifact_scope=(
                "LEGACY_UNSCOPED_AUTHORIZATION; PARTY_AUTHORITY_AND_APPROVED_SCOPE_NOT_VERIFIED"
                if manifest.get("format") == "computecredit-servicing-conversion/2"
                else (
                    "SIGNED_ATTESTATION_PRESENT; SIGNATURE_REQUIRES_PINNED_SOURCE_TRUST_VERIFICATION"
                    if manifest.get("format") == "computecredit-servicing-conversion/4"
                    else "OPERATOR_DECLARED_SCOPE_MATCHED_TO_FEED; GRANTOR_AND_RECIPIENT_AUTHORITY_AND_CLAIM_TRUTH_NOT_VERIFIED"
                )
            ),
            authorization_verification_record=statement.get(
                "conversion_manifest_verification"
            ),
        )
    return binding


def statement_postings_without_receipt_reviews(events, start, end, through):
    """Replay the posting snapshot before separate receipt reviews were appended."""
    postings = statement_postings(events, start, end, through)
    return {
        reference: {
            key: value for key, value in event.items() if key != "receipt_review"
        }
        for reference, event in postings.items()
    }


def repayment_statement_lineage(record: dict, source_snapshot_checks: list[dict]) -> dict:
    """Join repayment ledger events to their replayed statement rows and source mapping.

    This is a navigation and exception summary. It does not upgrade declared source
    mappings into authenticated evidence or establish settlement.
    """
    snapshot_check_by_statement = {
        item.get("reference"): item for item in source_snapshot_checks
    }
    observations_by_reference = {}
    for statement in record.get("statements", []):
        manifest = statement.get("conversion_manifest") or {}
        source_rows = {}
        for classification, rows in (
            ("included", manifest.get("included_records", [])),
            ("excluded", manifest.get("excluded_records", [])),
        ):
            for item in rows:
                if isinstance(item, dict) and isinstance(
                    item.get("transaction_reference"), str
                ):
                    source_rows.setdefault(item["transaction_reference"], []).append(
                        (classification, item)
                    )
        snapshot_check = snapshot_check_by_statement.get(statement.get("reference"), {})
        for line in statement.get("lines", []):
            reference = line.get("reference")
            if not isinstance(reference, str):
                continue
            source_matches = source_rows.get(reference, [])
            source_classification, source_row = (
                source_matches[0] if len(source_matches) == 1 else (None, {})
            )
            ledger = line.get("ledger") or {}
            statement_row = line.get("statement") or {}
            observations_by_reference.setdefault(reference, []).append({
                "statement_reference": statement.get("reference"),
                "period_start": statement.get("period_start"),
                "period_end": statement.get("period_end"),
                "statement_sha256": statement.get("source_sha256"),
                "conversion_manifest_sha256": (
                    hashlib.sha256(canonical(manifest)).hexdigest()
                    if manifest else None
                ),
                "source_snapshot_sha256": manifest.get("source_snapshot_sha256"),
                "source_snapshot_status": snapshot_check.get(
                    "status", "SOURCE_SNAPSHOT_NOT_SUPPLIED"
                ),
                "source_row_mapping_status": (
                    "SOURCE_ROW_MAPPED_DECLARED"
                    if len(source_matches) == 1
                    else "AMBIGUOUS_SOURCE_ROW_MAPPING"
                    if len(source_matches) > 1
                    else "NO_MATCHING_SOURCE_ROW"
                    if manifest
                    else "NO_CONVERSION_MANIFEST"
                ),
                "source_row_classification": source_classification,
                "source_record_reference": source_row.get("source_record_reference"),
                "source_record_sha256": source_row.get("source_record_sha256"),
                "source_record_status": source_row.get("source_status"),
                "csv_line": statement_row.get("csv_line"),
                "statement_amount_cents": statement_row.get("amount_cents"),
                "ledger_amount_cents": ledger.get("amount_cents"),
                "line_status": line.get("status"),
                "affected_cents": line.get("affected_cents", 0),
                "disposition_outcome": (line.get("disposition") or {}).get("outcome"),
                "recovery_case_id": (line.get("disposition") or {}).get("case_id"),
                "scope": (
                    "STATEMENT_CSV_AND_LEDGER_REPLAYED; SOURCE_MAPPING_DECLARED; "
                    "SOURCE_AUTHORITY_AND_CASH_SETTLEMENT_NOT_ESTABLISHED"
                ),
            })

    result = {}
    for event in record.get("servicing", []):
        if event.get("action") != "repay" or not isinstance(event.get("reference"), str):
            continue
        observations = sorted(
            observations_by_reference.get(event["reference"], []),
            key=lambda item: (item.get("statement_reference") or "", item.get("csv_line") or 0),
        )
        statuses = {item.get("line_status") for item in observations}
        if not observations:
            status = "NO_LINKED_STATEMENT_LINE"
        elif len(observations) > 1:
            status = "MULTIPLE_STATEMENT_OBSERVATIONS"
        elif statuses == {"matched"}:
            status = "MATCHED_DECLARED_STATEMENT_ROW"
        else:
            status = "STATEMENT_EXCEPTION"
        result[event["reference"]] = {
            "status": status,
            "observations": observations,
        }
    return result


def check_authorization_artifacts(statements, supplied_authorizations=None):
    supplied = supplied_authorizations or {}
    known_digests = {
        manifest.get("authorization_sha256")
        for statement in statements
        if (manifest := statement.get("conversion_manifest"))
        and manifest.get("authorization_sha256")
    }
    require(
        set(supplied) <= known_digests,
        "A supplied authorization artifact is not referenced by this facility file",
    )
    checks = []
    for statement in statements:
        manifest = statement.get("conversion_manifest") or {}
        digest = manifest.get("authorization_sha256")
        if not digest:
            continue
        status = "AUTHORIZATION_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            require(
                file_sha256(supplied[digest]) == digest,
                "Authorization artifact digest differs",
            )
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "reference": statement["reference"],
                "authorization_reference": manifest.get("authorization_reference"),
                "authorization_claims": manifest.get("authorization_claims"),
                "sha256": digest,
                "status": status,
                "scope": (
                    "LEGACY_UNSCOPED_ARTIFACT_BYTES_ONLY; PARTY_AUTHORITY_AND_APPROVED_SCOPE_NOT_VERIFIED"
                    if manifest.get("format") == "computecredit-servicing-conversion/2"
                    else "ARTIFACT_BYTES_MATCH_ONLY; DECLARED_SCOPE_CLAIM_TRUTH_AND_PARTY_AUTHORITY_NOT_VERIFIED"
                ),
            }
        )
    return checks


def check_servicing_receipt_artifacts(
    statements, supplied_receipts=None, repayment_events=None
):
    supplied = supplied_receipts or {}
    referenced = []
    for statement in statements:
        manifest = statement.get("conversion_manifest") or {}
        for row_disposition in ("included", "excluded"):
            for record in manifest.get(f"{row_disposition}_records", []):
                if not isinstance(record, dict):
                    continue
                evidence = record.get("receipt_evidence")
                if (
                    record.get("receipt_status") != "REPORTED_UNVERIFIED"
                    or record.get("action") != "repay"
                    or not isinstance(evidence, dict)
                ):
                    continue
                digest = evidence.get("artifact_sha256")
                if isinstance(digest, str) and SOURCE_SHA256.fullmatch(digest):
                    referenced.append(
                        (statement, record, evidence, digest, row_disposition)
                    )
    for event in repayment_events or []:
        if event.get("action") != "repay":
            continue
        receipt_review = event.get("receipt_review") or {}
        if not isinstance(receipt_review, dict):
            continue
        if receipt_review.get("status") != "REVIEWER_ATTESTATION_RECORDED":
            continue
        digest = receipt_review.get("evidence_sha256")
        if isinstance(digest, str) and SOURCE_SHA256.fullmatch(digest):
            referenced.append(
                (
                    None,
                    event,
                    {
                        "evidence_reference": receipt_review.get(
                            "receipt_reference"
                        ),
                        "artifact_sha256": digest,
                    },
                    digest,
                    "servicing_event",
                )
            )
        for review_event in event.get("receipt_review_history") or []:
            if review_event.get("action") != "amend":
                continue
            replacement = review_event.get("replacement_review") or {}
            amended_digest = replacement.get("evidence_sha256")
            if isinstance(amended_digest, str) and SOURCE_SHA256.fullmatch(amended_digest):
                referenced.append(
                    (
                        None,
                        review_event,
                        {
                            "evidence_reference": replacement.get("receipt_reference"),
                            "artifact_sha256": amended_digest,
                        },
                        amended_digest,
                        "servicing_receipt_amendment",
                    )
                )
    known_digests = {digest for _, _, _, digest, _ in referenced}
    require(
        set(supplied) <= known_digests,
        "A supplied servicing receipt artifact is not referenced by this facility file",
    )
    checks = []
    for statement, record, evidence, digest, row_disposition in referenced:
        status = "RECEIPT_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            require(
                file_sha256(supplied[digest]) == digest,
                "Servicing receipt artifact digest differs",
            )
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "statement_reference": (
                    statement.get("reference") if statement is not None else None
                ),
                "transaction_reference": record.get(
                    "transaction_reference", record.get("reference")
                ),
                "evidence_reference": evidence.get("evidence_reference"),
                "source_status": record.get("source_status"),
                "row_disposition": row_disposition,
                "evidence_classification": (
                    (statement.get("conversion_manifest") or {}).get(
                        "evidence_classification"
                    )
                    if statement is not None
                    else None
                ),
                "claim_status": (
                    (record.get("receipt_review") or {}).get("status")
                    if row_disposition == "servicing_event"
                    else record.get("receipt_status")
                ),
                "sha256": digest,
                "status": status,
                "scope": "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_CASH_SETTLEMENT_NOT_VERIFIED",
            }
        )
    return checks


def referenced_servicing_receipt_artifact_digests(statements, repayment_events=None):
    digests = set()
    for statement in statements:
        manifest = statement.get("conversion_manifest") or {}
        for row_disposition in ("included", "excluded"):
            for record in manifest.get(f"{row_disposition}_records", []):
                if not isinstance(record, dict):
                    continue
                evidence = record.get("receipt_evidence")
                digest = evidence.get("artifact_sha256") if isinstance(evidence, dict) else None
                if (
                    record.get("receipt_status") == "REPORTED_UNVERIFIED"
                    and record.get("action") == "repay"
                    and isinstance(digest, str)
                    and SOURCE_SHA256.fullmatch(digest)
                ):
                    digests.add(digest)
    for event in repayment_events or []:
        if event.get("action") != "repay":
            continue
        receipt_review = event.get("receipt_review") or {}
        digest = (
            receipt_review.get("evidence_sha256")
            if isinstance(receipt_review, dict)
            else None
        )
        if (
            isinstance(digest, str)
            and SOURCE_SHA256.fullmatch(digest)
            and receipt_review.get("status") == "REVIEWER_ATTESTATION_RECORDED"
        ):
            digests.add(digest)
        for review_event in event.get("receipt_review_history") or []:
            if review_event.get("action") != "amend":
                continue
            replacement = review_event.get("replacement_review") or {}
            amended_digest = replacement.get("evidence_sha256")
            if isinstance(amended_digest, str) and SOURCE_SHA256.fullmatch(amended_digest):
                digests.add(amended_digest)
    return digests


def referenced_recovery_receipt_artifact_digests(recovery):
    digests = set()
    for case in recovery:
        for event in case.get("history", []):
            review = event.get("receipt_review") or {}
            digest = review.get("evidence_sha256") if isinstance(review, dict) else None
            if (
                event.get("action") == "recovery proceeds receipt reviewed"
                and isinstance(digest, str)
                and SOURCE_SHA256.fullmatch(digest)
                and review.get("status") == "REVIEWER_ATTESTATION_RECORDED"
            ):
                digests.add(digest)
    return digests


def check_recovery_receipt_artifacts(recovery, supplied_receipts=None):
    supplied = supplied_receipts or {}
    referenced = []
    for case in recovery:
        for event in case.get("history", []):
            review = event.get("receipt_review") or {}
            digest = review.get("evidence_sha256") if isinstance(review, dict) else None
            if (
                isinstance(review, dict)
                and event.get("action") == "recovery proceeds receipt reviewed"
                and review.get("status") == "REVIEWER_ATTESTATION_RECORDED"
                and isinstance(digest, str)
                and SOURCE_SHA256.fullmatch(digest)
            ):
                referenced.append((case, review, digest))
    known_digests = {digest for _, _, digest in referenced}
    require(
        set(supplied) <= known_digests,
        "A supplied recovery receipt artifact is not referenced by this facility file",
    )
    checks = []
    for case, review, digest in referenced:
        status = "RECOVERY_RECEIPT_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            require(
                file_sha256(supplied[digest]) == digest,
                "Recovery receipt artifact digest differs",
            )
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append({
            "case_id": case.get("case_id"),
            "receipt_reference": review.get("receipt_reference"),
            "evidence_sha256": digest,
            "status": status,
            "scope": "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_CASH_SETTLEMENT_NOT_VERIFIED",
        })
    return checks


def replay_ledger(record, reviews):
    opening = record["opening"]
    if not opening:
        require(
            not record["servicing"]
            and not record["authorizations"]
            and record["balances"] is None,
            "Ledger has no opening",
        )
        return
    positions = {}
    initial = set(k.casefold() for k in opening["encumbered_racks"])
    revolving = opening.get("redraw_policy") == "revolving"

    def totals():
        reserved = sum(b[0] for b in positions.values())
        booked = sum(b[1] for b in positions.values())
        retired = 0 if revolving else sum(b[2] for b in positions.values())
        all_reserved = opening["external_reserved_cents"] + reserved
        all_booked = opening["outstanding_cents"] + booked
        return dict(
            ledger_reserved_cents=reserved,
            ledger_outstanding_cents=booked,
            total_reserved_cents=all_reserved,
            total_outstanding_cents=all_booked,
            retired_cents=retired,
            available_cents=opening["commitment_cents"]
            - all_reserved
            - all_booked
            - retired,
        )

    timeline = sorted(
        [(a["recorded_at"], 0, i, a) for i, a in enumerate(record["authorizations"])]
        + [(e["recorded_at"], 1, e["sequence"], e) for e in record["servicing"]],
        key=lambda row: row[:3],
    )
    releases = record.get("opening_releases", [])
    auths = {a["review_id"]: a for a in record["authorizations"]}
    seen = set()
    for release in releases:
        key = release["rack"].casefold()
        parent = auths.get(release["parent_review_id"], {})
        require(
            key in initial
            and key not in seen
            and parent.get("recorded_at", "~") <= release["recorded_at"]
            and any(
                l["rack"] == release["rack"] and l["held_cents"]
                for l in parent.get("racks", [])
            )
            and release["opening_source"] == opening["source"]
            and hashlib.sha256(release["text"].encode()).hexdigest()
            == release["source_sha256"],
            "Opening release evidence differs",
        )
        seen.add(key)
    decided = set()
    for _, kind, _, item in timeline:
        before = totals()
        if kind == 0:
            draw = reviews[item["review_id"]]
            require(
                item["packet_sha256"] == draw["packet_sha256"]
                and item["opening"] == opening,
                "Authorization packet differs",
            )
            require(
                item["available_before_cents"] == before["available_cents"]
                and len(item["racks"]) == len(draw["racks"]),
                "Authorization opening balance differs",
            )
            available = before["available_cents"]
            applicable = sorted(
                (r for r in releases if r["recorded_at"] <= item["recorded_at"]),
                key=lambda r: r["rack"].casefold(),
            )
            require(
                item.get("opening_releases", []) == applicable,
                "Opening release chronology differs",
            )
            effective = dict(
                opening,
                encumbered_racks=[
                    k
                    for k in opening["encumbered_racks"]
                    if k.casefold() not in {r["rack"].casefold() for r in applicable}
                ],
            )
            follow = draw.get("follow_up")
            require(item.get("follow_up") == follow, "Authorization lineage differs")
            if follow:
                parent = follow["parent_review_id"]
                require(
                    parent not in decided and item["recorded_at"] <= follow["deadline"],
                    "Duplicate or late redecision",
                )
                decided.add(parent)
            used = {k.casefold() for k in effective["encumbered_racks"]} | {
                key[1].casefold() for key, b in positions.items() if b[0] or b[1]
            }
            proposed_remaining = available
            origins = encumbrance_sources(
                record["facility"]["id"],
                effective,
                {k: (b[0], b[1]) for k, b in positions.items()},
            )
            for call, line in zip(draw["racks"], item["racks"]):
                amount = call["requested_cents"]
                if draw["policy"] == POLICY:
                    # Officer hold-all changes final allocations, but the saved policy preview used its proposed allocation order.
                    attribution = facility_attribution(
                        call,
                        origins.get(call["rack"].casefold(), []),
                        proposed_remaining,
                    )
                    require(
                        all(line.get(k) == v for k, v in attribution.items()),
                        "Authorization source attribution differs",
                    )
                    if not attribution["blockers"]:
                        proposed_remaining -= amount
                qualifies = (
                    call["call"] == "FUND"
                    and call["rack"].casefold() not in used
                    and amount <= available
                    and not item["instruction"]["hold_all"]
                )
                approved = amount if qualifies else 0
                require(
                    (
                        line["rack"],
                        line["order"],
                        line["requested_cents"],
                        line["approved_cents"],
                        line["held_cents"],
                    )
                    == (
                        call["rack"],
                        call["order"],
                        amount,
                        approved,
                        amount - approved,
                    ),
                    "Rack allocation differs",
                )
                available -= approved
                if approved:
                    positions[(draw["id"], call["rack"])] = [approved, 0, 0]
            require(
                item["available_after_cents"] == available
                and item["approved_cents"] == before["available_cents"] - available
                and item["held_cents"]
                == draw["requested_cents"] - item["approved_cents"],
                "Authorization closing balance differs",
            )
            continue
        require(item["facility_before"] == before, "Receipt opening balance differs")
        b = positions[(item["review_id"], item["rack"])]
        fields = ("reserved_cents", "outstanding_cents", "repaid_cents")
        require(
            b == [item["rack_before"][k] for k in fields],
            "Receipt opening rack differs",
        )
        amount = item["amount_cents"]
        require(
            amount > 0 and item["action"] in {"book", "release", "repay"},
            "Unknown posting",
        )
        if item["action"] in ("book", "release"):
            b[0] -= amount
        if item["action"] == "book":
            follow = reviews[item["review_id"]].get("follow_up")
            require(
                not follow or item["recorded_at"] <= follow["deadline"],
                "Booking missed the funding deadline",
            )
            b[1] += amount
        if item["action"] == "repay":
            b[1] -= amount
            b[2] += amount
        require(
            min(b) >= 0
            and b == [item["rack_after"][k] for k in fields]
            and item["facility_after"] == totals(),
            "Receipt closing balance differs",
        )
    require(record["balances"] == totals(), "Facility balance differs")


def verify_independent_replays(
    draw, workspace_id=None, trusted_pubkeys=None, trust_bundle=None
):
    """Recompute each saved second-officer comparison from the frozen packet."""
    seen = set()
    attestation_statuses = []
    rack_inputs = {line["rack"]: line for line in draw["racks"]}
    evidence_by_rack = {}

    def timestamp(value):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed

    for evidence in draw["evidence"]:
        evidence_by_rack.setdefault(evidence.get("rack"), set()).add(evidence["id"])
    for entry in draw.get("independent_replays", []):
        data = entry.get("data") or {}
        if data.get("comparison_version") == 5:
            require(
                isinstance(workspace_id, str)
                and workspace_id
                and data.get("workspace_id") == workspace_id,
                "Signed independent replay workspace binding differs",
            )
            from apps.api.security.access import WRITE_ROLE_POLICIES

            replay_route = (
                "/api/v1/deals/{deal_id}/draws/{review_id}/independent-review"
            )
            require(
                data.get("reviewer_role")
                in WRITE_ROLE_POLICIES.get(replay_route, frozenset()),
                "Signed independent replay role is not authorized for its route",
            )
        reviewer = data.get("reviewer")
        require(
            entry.get("id") and reviewer and reviewer != draw.get("prepared_by")
            and reviewer not in seen and data.get("review_id") == draw["id"]
            and entry.get("row_review_id", data.get("review_id"))
            == data.get("review_id")
            and entry.get("row_reviewer", reviewer) == reviewer
            and data.get("original_packet_sha256") == draw["packet_sha256"],
            "Independent replay identity or packet link differs",
        )
        audit = entry.get("access_audit")
        if audit is not None:
            link = audit.get("resource_link") or {}
            attempt = audit.get("attempt") or {}
            require(
                link.get("request_id")
                and link.get("request_id") == attempt.get("request_id")
                and link.get("principal") == reviewer
                and link.get("workspace_id")
                and (workspace_id is None or link.get("workspace_id") == workspace_id)
                and link.get("action") == "record_independent_draw_review"
                and link.get("resource_type") == "draw_replay_review"
                and link.get("resource_id") == entry["id"]
                and attempt.get("principal") == reviewer
                and attempt.get("workspace_id") == link.get("workspace_id")
                and attempt.get("method") == "POST"
                and attempt.get("resource")
                == "/api/v1/deals/{deal_id}/draws/{review_id}/independent-review"
                and attempt.get("decision") == "ALLOW"
                and attempt.get("policy_version") == "workspace-access/1"
                and timestamp(link["occurred_at"]) >= timestamp(attempt["occurred_at"]),
                "Independent replay access audit attribution differs",
            )
            if outcome := audit.get("outcome"):
                require(
                    outcome.get("request_id") == link.get("request_id")
                    and outcome.get("principal") == reviewer
                    and outcome.get("workspace_id") == link.get("workspace_id")
                    and outcome.get("method") == "POST"
                    and outcome.get("resource")
                    == "/api/v1/deals/{deal_id}/draws/{review_id}/independent-review"
                    and outcome.get("decision") == "ALLOW"
                    and outcome.get("policy_version") == "workspace-access/1"
                    and outcome.get("response_status") == 201
                    and timestamp(outcome["occurred_at"])
                    >= timestamp(link["occurred_at"]),
                    "Independent replay access outcome differs",
                )
        seen.add(reviewer)
        submitted = data.get("racks", [])
        require(
            len(submitted) == len(rack_inputs)
            and {line.get("rack") for line in submitted} == set(rack_inputs),
            "Independent replay rack coverage differs",
        )
        preparer_rationales = {
            rack: line["preparer_rationale"]
            for rack, line in rack_inputs.items()
            if line.get("preparer_rationale")
        }
        if preparer_rationales or "preparer_rationales" in data:
            require(
                data.get("preparer_rationales") == preparer_rationales,
                "Independent replay preparer rationale link differs",
            )
        comparison_version = data.get("comparison_version", 1)
        require(
            isinstance(comparison_version, int)
            and not isinstance(comparison_version, bool)
            and comparison_version in {1, 2, 3, 4, 5},
            "Independent replay comparison version is unsupported",
        )
        review_attestation = data.get("review_attestation")
        if comparison_version >= 5:
            require(
                isinstance(review_attestation, dict),
                "Signed independent replay is missing its officer attestation",
            )
            require(
                trust_bundle is not None,
                "Signed independent replay requires a signing trust bundle",
            )
        if review_attestation is not None:
            from apps.api.security.attestation import verify_attestation

            statement = {
                key: value for key, value in data.items() if key != "review_attestation"
            }
            statement_digest = hashlib.sha256(canonical(statement)).hexdigest()
            verified = verify_attestation(
                statement_digest,
                review_attestation,
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
            )
            require(
                verified.get("signer_role") == "credit_officer"
                and verified.get("signer_subject_hash")
                == hashlib.sha256(reviewer.encode("utf-8")).hexdigest(),
                "Independent replay attestation is not bound to its reviewer",
            )
            trust_status = verified.get("trust_status")
            require(
                trust_status in {"active", "retired"},
                "Independent replay signer key is not trusted",
            )
            attestation_statuses.append(
                "CRYPTOGRAPHICALLY_VALID; "
                + (
                    f"TRUST_BUNDLE_{trust_status.upper()}"
                    if trust_status
                    else "KEY_MATCHED_CALLER_TRUST_SET"
                    if trusted_pubkeys is not None
                    else "KEY_TRUST_UNCHECKED"
                )
            )
        else:
            attestation_statuses.append("NOT_PRESENT_LEGACY_OR_NONPRODUCTION")
        differences = []
        for actual in submitted:
            rack = actual["rack"]
            original = rack_inputs[rack]
            require(actual.get("call") in {"FUND", "HOLD"},
                    "Independent replay contains an invalid rack call")
            cited_ids = actual.get("cited_evidence_ids", [])
            require(
                isinstance(cited_ids, list)
                and all(isinstance(item, str) for item in cited_ids)
                and len(cited_ids) == len(set(cited_ids)),
                "Independent replay citations must be unique source IDs",
            )
            citations = set(cited_ids)
            valid_citations = evidence_by_rack.get(rack, set())
            require(
                citations.issubset(valid_citations)
                and (not valid_citations or citations),
                "Independent replay evidence citations differ",
            )
            if comparison_version >= 3:
                require(
                    isinstance(actual.get("rationale"), str)
                    and bool(actual["rationale"].strip())
                    and len(actual["rationale"]) <= 4000,
                    "Independent replay rationale is missing or invalid",
                )
            if actual.get("call") != original["call"]:
                differences.append((rack, "call"))
            if comparison_version >= 2:
                original_citations = {
                    evidence_id
                    for check in original.get("checks", [])
                    for evidence_id in check.get("evidence_ids", [])
                }
                if citations != original_citations:
                    differences.append((rack, "cited_evidence_ids"))
            expected_actions = sorted(
                check["name"] for check in original["checks"] if not check["passed"]
            )
            if sorted(actual.get("required_actions", [])) != expected_actions:
                differences.append((rack, "required_actions"))
        original_fund = sum(
            line["requested_cents"]
            for line in rack_inputs.values()
            if line["call"] == "FUND"
        )
        expected_total = sum(line["requested_cents"] for line in rack_inputs.values())
        original_hold = expected_total - original_fund
        replay_fund = sum(
            rack_inputs[line["rack"]]["requested_cents"]
            for line in submitted
            if line.get("call") == "FUND"
        )
        replay_hold = expected_total - replay_fund
        require(
            data.get("fund_cents") == replay_fund
            and data.get("hold_cents") == replay_hold,
            "Independent replay exposure does not match its rack calls",
        )
        if replay_fund != original_fund:
            differences.append((None, "fund_cents"))
        if replay_hold != original_hold:
            differences.append((None, "hold_cents"))
        stored_differences = {
            (item.get("rack"), item.get("field"))
            for item in data.get("differences", [])
        }
        require(
            len(stored_differences) == len(data.get("differences", []))
            and stored_differences == set(differences)
            and data.get("matches_original") == (not differences),
            "Independent replay comparison outcome differs",
        )
        submitted_at = timestamp(data["submitted_at"])
        recorded_at = timestamp(entry["created_at"])
        require(recorded_at >= submitted_at, "Independent replay record predates submission")
        require(
            data.get("deadline_at") == draw.get("deadline_at")
            and data.get("deadline_source_status")
            == ("operator_supplied_unverified" if draw.get("deadline_at") else "not_supplied"),
            "Independent replay deadline metadata differs",
        )
        if draw.get("deadline_at"):
            require(
                data.get("completed_before_deadline")
                == (submitted_at <= timestamp(draw["deadline_at"])),
                "Independent replay deadline result differs",
            )
        else:
            require(data.get("completed_before_deadline") is None,
                    "Unexpected independent replay deadline result")
        session = entry.get("session")
        if data.get("session_id"):
            started_at = timestamp(data["session_started_at"])
            require(
                session and session.get("id") == data["session_id"]
                and entry.get("row_session_id", data["session_id"])
                == data["session_id"]
                and session.get("row_review_id", session["data"].get("review_id"))
                == draw["id"]
                and session.get("row_reviewer", session["data"].get("reviewer"))
                == reviewer
                and session.get("data", {}).get("review_id") == draw["id"]
                and session.get("data", {}).get("reviewer") == reviewer
                and timestamp(session["started_at"]) == started_at
                and timestamp(session["created_at"]) == started_at
                and timestamp(session["data"]["started_at"]) == started_at
                and session["data"].get("deadline_at") == draw.get("deadline_at")
                and session["data"].get("timing_source")
                == "server_timestamp_on_first_session_request"
                and data.get("elapsed_seconds")
                == round(max(0.0, (submitted_at - started_at).total_seconds()), 3),
                "Independent replay session differs",
            )
            if comparison_version >= 4:
                viewed_at = timestamp(data["packet_viewed_at"])
                visible_packet = replay_packet_payload(
                    draw["id"], draw["deal_id"], draw, draw["evidence"]
                )
                visible_packet_sha256 = hashlib.sha256(
                    canonical(visible_packet)
                ).hexdigest()
                packet_access = entry.get("packet_access") or {}
                packet_link = packet_access.get("resource_link") or {}
                packet_attempt = packet_access.get("attempt") or {}
                packet_outcome = packet_access.get("outcome") or {}
                require(
                    started_at <= viewed_at <= submitted_at
                    and data.get("review_packet_sha256")
                    == visible_packet_sha256,
                    "Independent replay viewed packet differs",
                )
                require(
                    packet_link.get("request_id")
                    and packet_link.get("request_id") == packet_attempt.get("request_id")
                    and packet_link.get("request_id") == packet_outcome.get("request_id")
                    and packet_link.get("principal") == reviewer
                    and packet_link.get("workspace_id")
                    and (workspace_id is None or packet_link.get("workspace_id") == workspace_id)
                    and packet_link.get("action") == "read_independent_draw_packet"
                    and packet_link.get("resource_type") == "draw_replay_packet"
                    and packet_link.get("resource_id")
                    == f"{draw['id']}:{visible_packet_sha256}"
                    and packet_attempt.get("principal") == reviewer
                    and packet_attempt.get("workspace_id") == packet_link.get("workspace_id")
                    and packet_attempt.get("method") == "GET"
                    and packet_attempt.get("resource")
                    == "/api/v1/deals/{deal_id}/draws/{review_id}/replay-packet"
                    and packet_attempt.get("decision") == "ALLOW"
                    and packet_attempt.get("policy_version") == "workspace-access/1"
                    and packet_outcome.get("principal") == reviewer
                    and packet_outcome.get("workspace_id") == packet_link.get("workspace_id")
                    and packet_outcome.get("method") == "GET"
                    and packet_outcome.get("resource")
                    == "/api/v1/deals/{deal_id}/draws/{review_id}/replay-packet"
                    and packet_outcome.get("decision") == "ALLOW"
                    and packet_outcome.get("response_status") == 200
                    and packet_outcome.get("policy_version") == "workspace-access/1"
                    and timestamp(packet_link["occurred_at"]) == viewed_at
                    and timestamp(packet_link["occurred_at"])
                    >= timestamp(packet_attempt["occurred_at"])
                    and timestamp(packet_outcome["occurred_at"])
                    >= timestamp(packet_link["occurred_at"]),
                    "Independent replay packet-access audit attribution differs",
                )
        else:
            require(
                session is None and entry.get("row_session_id") is None
                and data.get("session_started_at") is None
                and data.get("elapsed_seconds") is None,
                "Unexpected independent replay session data",
            )
    return attestation_statuses


def verify(
    file,
    trusted_pubkeys=None,
    trust_bundle=None,
    require_quorum=False,
    required_roles=None,
    servicing_source_snapshots=None,
    authorization_artifacts=None,
    servicing_authorization_trust_bundle=None,
    servicing_authorization_trust_bundle_sha256=None,
    disbursement_authorization_trust_bundle=None,
    disbursement_authorization_trust_bundle_sha256=None,
    servicing_receipt_artifacts=None,
    require_servicing_receipt_artifacts=True,
    servicing_receipt_trust_bundle=None,
    servicing_receipt_trust_bundle_sha256=None,
    recovery_receipt_artifacts=None,
    require_recovery_receipt_artifacts=True,
    telemetry_source_trust_bundle=None,
    telemetry_source_trust_bundle_sha256=None,
    allow_retired_telemetry_source_keys=False,
):
    require(
        bool(disbursement_authorization_trust_bundle)
        == bool(disbursement_authorization_trust_bundle_sha256),
        "Disbursement authorization trust bundle and SHA-256 pin must be supplied together",
    )
    require(
        bool(servicing_receipt_trust_bundle) == bool(servicing_receipt_trust_bundle_sha256),
        "Servicing receipt trust bundle and SHA-256 pin must be supplied together",
    )
    r = file["record"]
    require(
        file["sha256"] == hashlib.sha256(canonical(r)).hexdigest(),
        "Facility file digest differs",
    )
    require(r["format"] == "computecredit-facility/1", "Unknown file format")
    for d in r["underwriting"]:
        if "text" in d and "digest" in d:
            require(
                hashlib.sha256(d["text"].encode()).hexdigest() == d["text_sha256"],
                "Underwriting source changed",
            )
    reviews = {d["id"]: d for d in r["draws"]}
    auths = {a["review_id"]: a for a in r["authorizations"]}
    from packages.oracle.decision_permission import verify_draw_permission_decision_report

    for authorization in auths.values():
        permission_decision = authorization.get("oracle_permission_decision")
        if permission_decision is None:
            continue
        try:
            checked_permission_decision = verify_draw_permission_decision_report(
                permission_decision, r.get("collateral_remarks", [])
            )
        except ValueError as exc:
            raise ValueError("Draw authorization permission decision is invalid") from exc
        if checked_permission_decision["status"] in {
            "HOLD_PERMISSION_NOT_ESTABLISHED",
            "HOLD_MIXED_EVIDENCE_CLASS",
        }:
            require(
                authorization.get("approved_cents") == 0
                and all(line.get("approved_cents") == 0 for line in authorization.get("racks", [])),
                "Draw approval bypasses a collateral permission hold",
            )
    plans = {p["parent_review_id"]: p for p in r.get("hold_plans", [])}
    independent_replay_attestation_statuses = []
    for parent, plan in plans.items():
        original = auths.get(parent)
        require(
            original
            and (
                not original.get("follow_up")
                or plan["deadline"] <= original["follow_up"]["deadline"]
            )
            and original["recorded_at"] <= plan["recorded_at"] < plan["deadline"]
            and [a["rack"] for a in plan["assignments"]]
            == [l["rack"] for l in original["racks"] if l["held_cents"]]
            and all(a["owner"] and a["condition"] for a in plan["assignments"]),
            "Hold plan differs",
        )
    for d in reviews.values():
        for e in d["evidence"]:
            start, end = e["span"]
            require(
                e["text"][start:end] == e["excerpt"]
                and hashlib.sha256(e["text"].encode()).hexdigest()
                == e["source_sha256"],
                "Draw evidence changed",
            )
        req = DrawRequest(
            reference=d["reference"],
            as_of=d["as_of"],
            racks=[
                {k: line[k] for k in ("rack", "order", "requested_cents")}
                for line in d["racks"]
            ],
        )
        result = evaluate(req, d["evidence"], policy=d["policy"])
        for line in result["racks"]:
            saved = next(
                (item for item in d["racks"] if item["rack"] == line["rack"]), {}
            )
            if "preparer_rationale" in saved:
                rationale = saved["preparer_rationale"]
                require(
                    isinstance(rationale, str)
                    and bool(rationale.strip())
                    and len(rationale) <= 4000,
                    "Preparer rationale is missing or invalid",
                )
                line["preparer_rationale"] = rationale
        core = {k: v for k, v in result.items() if k != "evidence"}
        # Replay timing metadata is part of the persisted packet when present.
        # Preserve compatibility with older packets that predate this field.
        if "deadline_at" in d:
            core["deadline_at"] = d["deadline_at"]
        if follow := d.get("follow_up"):
            parent = follow["parent_review_id"]
            plan = plans.get(parent)
            require(
                plan
                and hashlib.sha256(canonical(plan)).hexdigest() == follow["plan_sha256"]
                and follow["deadline"] == plan["deadline"]
                and [
                    [l[k] for k in ("rack", "order", "requested_cents")]
                    for l in d["racks"]
                ]
                == [
                    [l[k] for k in ("rack", "order", "requested_cents")]
                    for l in auths[parent]["racks"]
                    if l["held_cents"]
                ],
                "Hold plan lineage differs",
            )
            core["follow_up"] = follow
        core.update(
            deal_id=r["facility"]["id"],
            prepared_by=d["prepared_by"],
            evidence_ids=[e["id"] for e in result["evidence"]],
        )
        require(
            hashlib.sha256(canonical(core)).hexdigest() == d["packet_sha256"],
            "Original draw digest differs",
        )
        require(
            all(
                result[k] == d[k]
                for k in (
                    "policy",
                    "racks",
                    "fund_cents",
                    "hold_cents",
                    "requested_cents",
                )
            ),
            "Rack decision differs",
        )
        independent_replay_attestation_statuses.extend(
            verify_independent_replays(
                d,
                r.get("workspace_id"),
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
            )
        )
    replay_ledger(r, reviews)
    funding_instruction_checks = []
    funding_instructions_by_review = {}
    seen_instruction_refs = set()
    for record in r.get("draw_funding_instructions", []):
        instruction = record.get("instruction")
        instruction_id = record.get("id")
        review_id = record.get("review_id")
        authorization = auths.get(review_id)
        require(authorization is not None, "Funding instruction has no recorded draw authorization")
        require(record.get("deal_id") == r["facility"]["id"], "Funding instruction facility differs")
        require((record.get("deal_id"), review_id, record.get("instruction_reference")) not in seen_instruction_refs, "Duplicate funding instruction reference")
        seen_instruction_refs.add((record.get("deal_id"), review_id, record.get("instruction_reference")))
        from packages.servicing.funding_instruction import instruction_statement, verify_funding_instruction
        try:
            statement = instruction_statement(instruction)
        except ValueError as exc:
            raise ValueError("Lender funding instruction is invalid") from exc
        authorization_sha256 = hashlib.sha256(canonical(authorization)).hexdigest()
        instruction_sha256 = hashlib.sha256(canonical(statement)).hexdigest()
        require(record.get("authorization_sha256") == authorization_sha256, "Funding instruction authorization digest differs")
        require(instruction.get("authorization_sha256") == authorization_sha256, "Funding instruction does not bind the recorded decision")
        require(record.get("instruction_reference") == instruction.get("instruction_reference"), "Funding instruction reference differs")
        require(record.get("instruction_sha256") == instruction_sha256, "Funding instruction digest differs")
        expected_racks = {row["rack"]: row["approved_cents"] for row in authorization.get("racks", []) if row.get("approved_cents", 0) > 0}
        declared_racks = {row["rack"]: row["amount_cents"] for row in statement["allocations"]}
        require(expected_racks == declared_racks and statement["amount_cents"] == authorization.get("approved_cents"), "Funding instruction allocations differ from the draw authorization")
        funding_permission = record.get("oracle_permission_decision")
        if authorization.get("oracle_permission_decision") is not None:
            require(
                isinstance(funding_permission, dict),
                "Funding instruction omits its current oracle permission decision",
            )
        if funding_permission is not None:
            try:
                checked_funding_permission = verify_draw_permission_decision_report(
                    funding_permission, r.get("collateral_remarks", [])
                )
            except ValueError as exc:
                raise ValueError("Funding instruction permission decision is invalid") from exc
            require(
                checked_funding_permission["status"] not in {
                    "HOLD_PERMISSION_NOT_ESTABLISHED",
                    "HOLD_MIXED_EVIDENCE_CLASS",
                }
                and record.get("oracle_permission_decision_sha256")
                == checked_funding_permission["sha256"],
                "Funding instruction bypasses or misbinds the oracle permission gate",
            )
        status = "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED"
        if disbursement_authorization_trust_bundle is not None:
            try:
                check = verify_funding_instruction(
                    instruction, disbursement_authorization_trust_bundle,
                    expected_bundle_sha256=disbursement_authorization_trust_bundle_sha256,
                    facility_id=r["facility"]["id"], review_id=review_id,
                    authorization=authorization,
                )
            except ValueError as exc:
                raise ValueError("Lender funding instruction source signature is invalid") from exc
            status = check["status"]
        funding_instruction_checks.append({
            "id": instruction_id,
            "review_id": review_id,
            "instruction_reference": record["instruction_reference"],
            "instruction_sha256": instruction_sha256,
            "authorization_sha256": authorization_sha256,
            "amount_cents": statement["amount_cents"],
            "allocation_count": len(statement["allocations"]),
            "source_authorization_status": status,
        })
        funding_instructions_by_review.setdefault(review_id, []).append({
            "id": instruction_id,
            "instruction_reference": record["instruction_reference"],
            "instruction": instruction,
            "imported_at": record.get("imported_at"),
        })
    disbursement_statement_checks = []
    disbursement_replay_review_checks = []
    disbursement_statements_by_id = {}
    disbursement_booked_by_review = {}
    seen_disbursement_statements = set()
    for statement in r.get("draw_disbursement_statements", []):
        statement_ref = statement.get("statement_reference")
        review_id = statement.get("review_id")
        if (
            not isinstance(statement_ref, str)
            or not statement_ref.strip()
            or not isinstance(review_id, str)
            or not isinstance(statement.get("deal_id"), str)
            or statement["deal_id"] != (r.get("facility") or {}).get("id")
            or not statement.get("source_identity")
            or not statement.get("source_authority")
            or not isinstance(statement.get("csv_text"), str)
            or not isinstance(statement.get("imported_by"), str)
            or not statement.get("imported_by")
            or not isinstance(statement.get("imported_at"), str)
            or statement.get("scope")
            != "DECLARED_SOURCE_AND_ALLOCATION_CLAIMS; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED"
        ):
            raise ValueError("Draw disbursement statement metadata is invalid")
        statement_identity = (review_id, statement_ref)
        require(
            statement_identity not in seen_disbursement_statements,
            "Duplicate draw disbursement statement reference",
        )
        seen_disbursement_statements.add(statement_identity)
        draw = reviews.get(review_id)
        require(draw is not None, "Draw disbursement statement does not link to a facility draw review")
        csv_digest = hashlib.sha256(statement["csv_text"].encode("utf-8")).hexdigest()
        require(statement.get("source_sha256") == csv_digest, "Draw disbursement statement CSV digest differs")
        all_booked_events = [
            event
            for event in r.get("servicing", [])
            if event.get("review_id") == review_id and event.get("action") == "book"
        ]
        if "booked_events_snapshot" in statement:
            try:
                imported_at = datetime.fromisoformat(
                    statement["imported_at"].replace("Z", "+00:00")
                )
                require(
                    imported_at.tzinfo is not None and imported_at.utcoffset() is not None,
                    "Draw disbursement statement import time has no timezone",
                )
                snapshot_events = []
                for event in all_booked_events:
                    recorded_at = datetime.fromisoformat(
                        event["recorded_at"].replace("Z", "+00:00")
                    )
                    if recorded_at <= imported_at:
                        snapshot_events.append(event)
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError("Draw disbursement booking snapshot timestamps are invalid") from exc
            booked_events = booking_events_snapshot(snapshot_events)
            require(
                statement.get("booked_events_snapshot") == booked_events,
                "Draw disbursement booked-event snapshot differs from servicing history",
            )
        else:
            booked_events = all_booked_events
        disbursement_booked_by_review[review_id] = booked_events
        instruction_snapshot = statement.get("funding_instructions_snapshot", [])
        require(isinstance(instruction_snapshot, list), "Draw disbursement funding instruction snapshot is invalid")
        package_instructions = {
            row["id"]: row for row in funding_instructions_by_review.get(review_id, [])
        }
        try:
            statement_imported_at = datetime.fromisoformat(
                statement["imported_at"].replace("Z", "+00:00")
            )
            require(
                statement_imported_at.tzinfo is not None
                and statement_imported_at.utcoffset() is not None,
                "Draw disbursement statement import time has no timezone",
            )
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError("Draw disbursement statement import time is invalid") from exc
        expected_instruction_snapshot = []
        for package_instruction in package_instructions.values():
            imported_at_raw = package_instruction.get("imported_at")
            if imported_at_raw is None:  # Legacy package compatibility.
                continue
            try:
                instruction_imported_at = datetime.fromisoformat(
                    imported_at_raw.replace("Z", "+00:00")
                )
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError("Funding instruction import time is invalid") from exc
            require(
                instruction_imported_at.tzinfo is not None
                and instruction_imported_at.utcoffset() is not None,
                "Funding instruction import time has no timezone",
            )
            if instruction_imported_at <= statement_imported_at:
                expected_instruction_snapshot.append({
                    key: package_instruction[key]
                    for key in ("id", "instruction_reference", "instruction")
                })
        expected_instruction_snapshot.sort(key=lambda item: item["id"])
        require(
            instruction_snapshot == expected_instruction_snapshot,
            "Draw disbursement funding instruction snapshot is incomplete or postdated",
        )
        for snapshot_instruction in instruction_snapshot:
            require(
                isinstance(snapshot_instruction, dict)
                and set(snapshot_instruction) == {"id", "instruction_reference", "instruction"}
                and snapshot_instruction.get("id") in package_instructions
                and {
                    key: package_instructions[snapshot_instruction["id"]][key]
                    for key in snapshot_instruction
                } == snapshot_instruction,
                "Draw disbursement funding instruction snapshot differs from package evidence",
            )
        instructions_for_statement = [row["instruction"] for row in instruction_snapshot]
        try:
            reconciliation = reconcile_draw_disbursements(
                statement["csv_text"], booked_events, instructions_for_statement
            )
        except ValueError as exc:
            raise ValueError("Draw disbursement statement cannot be reconciled") from exc
        require(
            statement.get("reconciliation") == reconciliation,
            "Draw disbursement statement reconciliation differs",
        )
        statement_id = statement.get("id")
        require(
            isinstance(statement_id, str) and statement_id,
            "Draw disbursement statement ID is invalid",
        )
        commitment = disbursement_replay_commitment(
            facility_id=statement["deal_id"],
            review_id=review_id,
            statement_id=statement_id,
            statement=statement,
            booked_events=booked_events,
        )
        disbursement_statements_by_id[statement_id] = statement
        manifest = statement.get("authorization_manifest")
        authorization_verification = None
        authorization_status = "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
        if manifest is not None:
            from packages.servicing.disbursement_authorization import authorization_statement

            try:
                authorized_statement = authorization_statement(manifest)
            except ValueError as exc:
                raise ValueError("Draw disbursement authorization manifest is invalid") from exc
            manifest_bindings = {
                "facility_reference": statement["deal_id"],
                "source_system": statement["source_identity"],
                "statement_reference": statement_ref,
                "statement_csv_sha256": csv_digest,
                "source_snapshot_sha256": csv_digest,
            }
            require(
                all(authorized_statement.get(key) == value for key, value in manifest_bindings.items()),
                "Draw disbursement authorization manifest binding differs",
            )
            authorization_status = "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
            if disbursement_authorization_trust_bundle is not None:
                require(
                    isinstance(disbursement_authorization_trust_bundle_sha256, str),
                    "Pinned disbursement authorization trust bundle digest is required",
                )
                from packages.servicing.disbursement_authorization import verify_attestation as verify_disbursement_authorization

                try:
                    authorization_verification = verify_disbursement_authorization(
                        manifest,
                        disbursement_authorization_trust_bundle,
                        expected_bundle_sha256=disbursement_authorization_trust_bundle_sha256,
                        facility_reference=manifest_bindings["facility_reference"],
                        source_system=manifest_bindings["source_system"],
                        statement_reference=manifest_bindings["statement_reference"],
                        statement_csv_sha256=manifest_bindings["statement_csv_sha256"],
                    )
                except ValueError as exc:
                    raise ValueError("Draw disbursement authorization signature is invalid") from exc
                authorization_status = authorization_verification["status"]
        require(
            statement.get("authorization_manifest_status") == (
                "SOURCE_AUTHORIZATION_NOT_SUPPLIED" if manifest is None
                else "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
            ),
            "Draw disbursement authorization status differs",
        )
        disbursement_statement_checks.append({
            "statement_reference": statement_ref,
            "review_id": review_id,
            "source_sha256": csv_digest,
            "status": reconciliation["status"],
            "booked_cents": reconciliation["booked_cents"],
            "allocated_cents": reconciliation["allocated_cents"],
            "exception_count": sum(
                row.get("status") != "BOOKING_AMOUNT_MATCHED_UNVERIFIED"
                for row in reconciliation["posting_reconciliations"]
            ) + len(reconciliation["unplanned_payment_rows"]),
            "source_authorization_status": authorization_status,
            "source_authorization_verification": authorization_verification,
            "replay_basis_sha256": commitment["replay_basis_sha256"],
            "reconciliation_sha256": commitment["reconciliation_sha256"],
            "scope": reconciliation["scope"],
        })
    replay_review_statement_ids = set()
    for review in r.get("draw_disbursement_replay_reviews", []):
        statement_id = review.get("statement_id")
        statement = disbursement_statements_by_id.get(statement_id)
        require(statement is not None, "Disbursement replay review has no matching statement")
        require(statement_id not in replay_review_statement_ids, "Duplicate disbursement replay review")
        replay_review_statement_ids.add(statement_id)
        data = review
        reviewer = data.get("verified_by")
        require(
            review.get("deal_id") == statement.get("deal_id")
            and review.get("review_id") == statement.get("review_id")
            and review.get("reviewer") == reviewer
            and reviewer != statement.get("imported_by")
            and isinstance(reviewer, str)
            and reviewer.strip(),
            "Disbursement replay review identity or parent binding differs",
        )
        booked_events = disbursement_booked_by_review[statement["review_id"]]
        require(
            reviewer not in {event.get("officer") for event in booked_events},
            "Disbursement replay reviewer also recorded a booked advance",
        )
        commitment = disbursement_replay_commitment(
            facility_id=statement["deal_id"],
            review_id=statement["review_id"],
            statement_id=statement_id,
            statement=statement,
            booked_events=booked_events,
        )
        require(
            data.get("format") == "computecredit-draw-disbursement-replay-review/1"
            and data.get("replay_basis_sha256") == commitment["replay_basis_sha256"]
            and data.get("reconciliation_sha256") == commitment["reconciliation_sha256"],
            "Disbursement replay review does not bind the current offline replay",
        )
        require(
            isinstance(data.get("offline_report_sha256"), str)
            and SOURCE_SHA256.fullmatch(data["offline_report_sha256"])
            and data.get("decision") in {"confirmed", "disputed"}
            and isinstance(data.get("rationale"), str)
            and data["rationale"].strip()
            and data.get("scope")
            == "SECOND_OFFICER_ATTESTATION_OF_REPORTED_OFFLINE_REPLAY; REPORT_BYTES_AND_EXTERNAL_TRUST_AUTHORITY_NOT_ESTABLISHED_BY_API",
            "Disbursement replay review claims are invalid",
        )
        statement_check = next(
            row for row in disbursement_statement_checks
            if row["statement_reference"] == statement["statement_reference"]
            and row["review_id"] == statement["review_id"]
        )
        claimed_auth_status = data.get("source_authorization_status_claim")
        require(
            claimed_auth_status == statement_check["source_authorization_status"],
            "Disbursement replay review source authorization claim differs from offline verification",
        )
        if claimed_auth_status == "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED":
            require(
                isinstance(disbursement_authorization_trust_bundle_sha256, str)
                and data.get("trust_bundle_sha256") == disbursement_authorization_trust_bundle_sha256,
                "Disbursement replay review requires the same pinned source trust bundle",
            )
        else:
            require(
                data.get("trust_bundle_sha256") is None,
                "Disbursement replay review trust-bundle pin conflicts with its source status",
            )
        signed_review_status = "UNSIGNED_REVIEWER_CLAIM"
        if data.get("review_version") is not None:
            attested_review = {
                key: value
                for key, value in data.items()
                if key not in {"id", "deal_id", "review_id", "statement_id", "reviewer"}
            }
            signed_review_status = verify_signed_receipt_review_attestation(
                attested_review,
                r.get("workspace_id"),
                trust_bundle,
                "/api/v1/deals/{deal_id}/draws/{review_id}/disbursement-statements/{statement_id}/replay-review",
            )
        else:
            require(
                "review_attestation" not in data and "statement_sha256" not in data,
                "Unsigned disbursement replay review includes partial signature metadata",
            )
        disbursement_replay_review_checks.append({
            "statement_reference": statement["statement_reference"],
            "reviewer": reviewer,
            "decision": data["decision"],
            "offline_report_sha256": data["offline_report_sha256"],
            "replay_basis_sha256": commitment["replay_basis_sha256"],
            "reconciliation_sha256": commitment["reconciliation_sha256"],
            "source_authorization_status_claim": claimed_auth_status,
            "review_attestation_status": signed_review_status,
            "scope": data["scope"],
        })
    receipts = {e["reference"]: e for e in r["servicing"]}
    linked = set()
    source_snapshot_checks = []
    supplied_snapshots = servicing_source_snapshots or {}
    supplied_authorizations = authorization_artifacts or {}
    reported_unverified_receipt_claims = [
        record
        for statement in r["statements"]
        for disposition in ("included", "excluded")
        for record in (
            (statement.get("conversion_manifest") or {}).get(
                f"{disposition}_records", []
            )
        )
        if isinstance(record, dict)
        and record.get("receipt_status") == "REPORTED_UNVERIFIED"
        and record.get("action") == "repay"
    ]
    authorization_artifact_checks = check_authorization_artifacts(
        r["statements"], supplied_authorizations
    )
    reviewed_repayment_receipts = [
        event
        for event in r["servicing"]
        if (event.get("receipt_review") or {}).get("status")
        == "REVIEWER_ATTESTATION_RECORDED"
    ]
    amended_receipt_count = sum(
        1
        for event in r["servicing"]
        for review_event in event.get("receipt_review_history") or []
        if review_event.get("action") == "amend"
        and isinstance(review_event.get("replacement_review"), dict)
        and review_event["replacement_review"].get("status")
        == "REVIEWER_ATTESTATION_RECORDED"
    )
    servicing_receipt_artifact_checks = check_servicing_receipt_artifacts(
        r["statements"], servicing_receipt_artifacts, r["servicing"]
    )
    recovery_receipt_artifact_checks = check_recovery_receipt_artifacts(
        r.get("recovery", []), recovery_receipt_artifacts
    )
    reviewed_recovery_receipt_count = sum(
        1
        for case in r.get("recovery", [])
        for event in case.get("history", [])
        if event.get("action") == "recovery proceeds receipt reviewed"
        and isinstance(event.get("receipt_review"), dict)
        and event["receipt_review"].get("status")
        == "REVIEWER_ATTESTATION_RECORDED"
    )
    recovery_receipt_artifacts_matched = (
        len(recovery_receipt_artifact_checks) == reviewed_recovery_receipt_count
        and all(
            check["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for check in recovery_receipt_artifact_checks
        )
    )
    if require_recovery_receipt_artifacts and not recovery_receipt_artifacts_matched:
        raise ValueError(
            "Required recovery receipt artifacts must all be supplied and digest-matched"
        )
    servicing_receipt_artifacts_matched = (
        len(servicing_receipt_artifact_checks)
        == len(reported_unverified_receipt_claims)
        + len(reviewed_repayment_receipts)
        + amended_receipt_count
        and all(
            check["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for check in servicing_receipt_artifact_checks
        )
    )
    if (
        require_servicing_receipt_artifacts
        and not servicing_receipt_artifacts_matched
    ):
        raise ValueError(
            "Required servicing receipt artifacts must all be supplied and digest-matched"
        )
    known_snapshot_digests = {
        (statement.get("conversion_manifest") or {}).get("source_snapshot_sha256")
        for statement in r["statements"]
        if statement.get("conversion_manifest")
    }
    require(
        set(supplied_snapshots) <= known_snapshot_digests,
        "A supplied servicing source snapshot is not referenced by this facility file",
    )
    for s in r["statements"]:
        require(
            hashlib.sha256(s["csv_text"].encode()).hexdigest() == s["source_sha256"],
            "Statement source changed",
        )
        external = parse_statement(s["csv_text"])
        manifest_data = s.get("conversion_manifest")
        if manifest_data is None:
            require(
                s.get("conversion_manifest_status") in (None, "NOT_PROVIDED")
                and s.get("source_status") != "CONVERSION_MANIFEST_BOUND_UNVERIFIED",
                "Statement manifest status does not match its evidence",
            )
            source_snapshot_checks.append({
                "reference": s["reference"],
                "status": "NO_CONVERSION_MANIFEST",
                "scope": "CSV_AND_LEDGER_REPLAYED; SOURCE_SNAPSHOT_NOT_AVAILABLE",
            })
        else:
            try:
                manifest = ConversionManifest.model_validate(manifest_data)
                bound_manifest = bind_conversion_manifest(
                    manifest,
                    facility_reference=r["facility"]["id"],
                    statement_reference=s["reference"],
                    period_start=date.fromisoformat(s["period_start"]),
                    period_end=date.fromisoformat(s["period_end"]),
                    csv_text=s["csv_text"],
                    external=external,
                )
            except ValueError as exc:
                raise ValueError("Statement conversion manifest is invalid") from exc
            require(bound_manifest == manifest_data, "Statement conversion manifest binding differs")
            if manifest_data.get("format") == "computecredit-servicing-conversion/4":
                require(
                    servicing_authorization_trust_bundle is not None
                    and isinstance(servicing_authorization_trust_bundle_sha256, str),
                    "A pinned servicing authorization trust bundle is required",
                )
                try:
                    authorization_verification = verify_attestation(
                        manifest_data,
                        servicing_authorization_trust_bundle,
                        expected_bundle_sha256=servicing_authorization_trust_bundle_sha256,
                    )
                except ValueError as exc:
                    raise ValueError("Statement authorization signature is invalid") from exc
                require(
                    s.get("conversion_manifest_status")
                    == "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED"
                    and s.get("conversion_manifest_verification")
                    == authorization_verification
                    and s.get("source_status")
                    == "CONVERSION_MANIFEST_BOUND_UNVERIFIED",
                    "Statement authorization verification record differs",
                )
            else:
                require(
                    s.get("conversion_manifest_status")
                    == "CSV_DIGEST_AND_ROWS_MATCHED_UNVERIFIED"
                    and s.get("source_status")
                    == "CONVERSION_MANIFEST_BOUND_UNVERIFIED",
                    "Statement conversion manifest binding differs",
                )
            snapshot_digest = manifest_data["source_snapshot_sha256"]
            if snapshot_digest in supplied_snapshots:
                snapshot_path = supplied_snapshots[snapshot_digest]
                require(
                    file_sha256(snapshot_path) == snapshot_digest,
                    "Servicing source snapshot digest differs",
                )
                excluded_records = manifest_data.get("excluded_records", [])
                excluded_row_fields = {
                    "source_record_reference", "source_record_sha256", "transaction_reference",
                    "rack_reference", "action", "amount_cents", "currency", "effective_at",
                    "received_at", "source_status",
                }
                complete_excluded_mapping = all(
                    excluded_row_fields <= record.keys()
                    and all(record.get(field) is not None for field in excluded_row_fields)
                    for record in excluded_records
                )
                source_records = [
                    *manifest_data["included_records"],
                    *(excluded_records if complete_excluded_mapping else []),
                ]
                snapshot_row_count = verify_source_rows(
                    snapshot_path,
                    source_records,
                    require_exact=complete_excluded_mapping,
                )
                source_snapshot_checks.append({
                    "reference": s["reference"],
                    "status": (
                        "SNAPSHOT_AND_ALL_ROWS_MATCHED"
                        if complete_excluded_mapping
                        else "SNAPSHOT_AND_INCLUDED_ROWS_MATCHED"
                    ),
                    "scope": (
                        "SOURCE_AUTHORITY_NOT_VERIFIED"
                        if complete_excluded_mapping
                        else "EXCLUDED_ROWS_SOURCE_LINKAGE_AND_SOURCE_AUTHORITY_NOT_VERIFIED"
                    ),
                    "row_counts": {
                        "snapshot_rows": snapshot_row_count,
                        "included_rows_bound": len(manifest_data["included_records"]),
                        "excluded_rows_bound": (
                            len(excluded_records) if complete_excluded_mapping else None
                        ),
                        "all_snapshot_rows_bound": complete_excluded_mapping,
                    },
                })
            else:
                source_snapshot_checks.append({
                    "reference": s["reference"],
                    "status": "SOURCE_SNAPSHOT_NOT_SUPPLIED",
                    "scope": "DECLARED_SNAPSHOT_DIGEST_ONLY",
                })
        postings = statement_postings_without_receipt_reviews(
            r["servicing"], s["period_start"], s["period_end"], s["through_sequence"]
        )
        lines = reconcile(external, postings)
        require(
            lines
            == [
                {k: v for k, v in line.items() if k != "disposition"}
                for line in s["lines"]
            ],
            "Statement reconciliation differs",
        )
        for line in s["lines"]:
            disposition = line["disposition"]
            if disposition and disposition["outcome"] == "corrected":
                original, external = line["ledger"], line["statement"]
                ref = line["reference"]
                receipt_ref = "reconciliation-" + str(
                    uuid5(NAMESPACE_URL, s["id"] + "/" + ref)
                )
                event = receipts.get(receipt_ref)
                require(
                    original
                    and external
                    and line["status"] == "amount_mismatch"
                    and original["action"] == "repay"
                    and external["amount_cents"] > original["amount_cents"]
                    and event
                    and receipt_ref not in linked,
                    "Invalid repayment correction",
                )
                link = dict(
                    statement_id=s["id"],
                    source_sha256=s["source_sha256"],
                    original_reference=ref,
                    original_sequence=original["sequence"],
                    csv_line=external["csv_line"],
                    evidence=disposition["evidence"],
                    confirmation_sha256=hashlib.sha256(
                        disposition["confirmation_text"].encode()
                    ).hexdigest(),
                )
                before = statement_postings_without_receipt_reviews(
                    r["servicing"],
                    s["period_start"],
                    s["period_end"],
                    event["sequence"] - 1,
                )
                require(
                    event.get("correction") == link
                    and before.get(ref) == original
                    and event["sequence"] > s["through_sequence"]
                    and event["recorded_at"] >= s["imported_at"]
                    and event["action"] == "repay"
                    and event["review_id"] == original["review_id"]
                    and event["rack"] == original["rack"]
                    and event["amount_cents"]
                    == line["affected_cents"]
                    == disposition["affected_cents"]
                    and disposition["line_reference"] == ref
                    and disposition["receipt_reference"] == receipt_ref
                    and disposition["receipt_sequence"] == event["sequence"]
                    and disposition["officer"] == event["officer"]
                    and disposition["available_before_cents"]
                    == event["facility_before"]["available_cents"]
                    and disposition["available_after_cents"]
                    == event["facility_after"]["available_cents"],
                    "Repayment correction evidence or receipt differs",
                )
                linked.add(receipt_ref)
            if disposition and disposition["case_id"]:
                require(
                    any(
                        c["case_id"] == disposition["case_id"]
                        and c["statement_exception"]["statement_id"] == s["id"]
                        for c in r["recovery"]
                    ),
                    "Recovery link differs",
                )
    repayment_statement_links = repayment_statement_lineage(r, source_snapshot_checks)
    recovery_sale_observation_reports = verify_recovery_sale_observation_exports(
        r.get("recovery", []), trusted_pubkeys, trust_bundle
    )
    recovery_receipt_reviews = []
    seen_recovery_receipt_references = set()
    for case in r["recovery"]:
        disposition = case.get("disposition")
        receipt_events = [
            event
            for event in case.get("history", [])
            if event.get("action") == "recovery proceeds receipt reviewed"
        ]
        if not disposition:
            require(not receipt_events, "Receipt review exists without a recovery disposition")
            recovery_receipt_reviews.append({
                "case_id": case["case_id"],
                "status": "NO_DISPOSITION",
                "scope": "NO_RECOVERY_PROCEEDS_RECORDED",
            })
            continue
        command = disposition["command"]
        require(
            disposition["case_id"] == case["case_id"]
            and set(command["serials"]) == {a["serial"] for a in r["collateral"]}
            and len(command["serials"]) == len(r["collateral"])
            and disposition["source_sha256"]
            == hashlib.sha256(command["evidence"].encode()).hexdigest()
            and disposition["facility_before"]["available_cents"]
            <= disposition["facility_after"]["available_cents"]
            and disposition["facility_after"]["total_outstanding_cents"]
            == max(
                0,
                disposition["facility_before"]["total_outstanding_cents"]
                - command["proceeds_cents"],
            ),
            "Recovery disposition differs",
        )
        require(len(receipt_events) <= 1, "Multiple receipt reviews exist for one disposition")
        if not receipt_events:
            recovery_receipt_reviews.append({
                "case_id": case["case_id"],
                "status": (
                    "SYNTHETIC_SCENARIO"
                    if disposition.get("synthetic") is True
                    else "REPORTED_UNVERIFIED"
                ),
                "receipt_reference": None,
                "scope": "NO_INDEPENDENT_RECEIPT_REVIEW",
            })
            continue
        event = receipt_events[0]
        review = event.get("receipt_review") or {}
        try:
            if not all(
                isinstance(review.get(field), str)
                for field in ("settled_at", "verified_at")
            ) or not isinstance(event.get("recorded_at"), str):
                raise ValueError("timestamps must be strings")
            settled_at = datetime.fromisoformat(review["settled_at"].replace("Z", "+00:00"))
            verified_at = datetime.fromisoformat(review["verified_at"].replace("Z", "+00:00"))
            event_at = datetime.fromisoformat(event["recorded_at"].replace("Z", "+00:00"))
            if settled_at.tzinfo is None or verified_at.tzinfo is None:
                raise ValueError("settlement and reviewer timestamps must include a timezone")
            settled_at = settled_at.astimezone(timezone.utc)
            verified_at = verified_at.astimezone(timezone.utc)
            # SQLite may serialize the database event timestamp without an
            # offset; the service stores it in UTC, so normalize before compare.
            event_at = (
                event_at.replace(tzinfo=timezone.utc)
                if event_at.tzinfo is None
                else event_at.astimezone(timezone.utc)
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Recovery receipt review timestamps are invalid") from exc
        require(
            disposition.get("synthetic") is False
            and review.get("status") == "REVIEWER_ATTESTATION_RECORDED"
            and type(review.get("amount_cents")) is int
            and review.get("amount_cents") == command["proceeds_cents"]
            and isinstance(review.get("receipt_reference"), str)
            and review["receipt_reference"].strip()
            and isinstance(review.get("source_identity"), str)
            and review["source_identity"].strip()
            and isinstance(review.get("source_authority"), str)
            and review["source_authority"].strip()
            and isinstance(review.get("evidence_sha256"), str)
            and SOURCE_SHA256.fullmatch(review["evidence_sha256"])
            and review.get("recorded_by") == disposition.get("officer")
            and isinstance(review.get("verified_by"), str)
            and review["verified_by"].strip()
            and review.get("verified_by") != disposition.get("officer")
            and review.get("disposition_reference") == disposition["reference"]
            and review.get("disposition_source_sha256") == disposition["source_sha256"]
            and settled_at <= verified_at <= event_at,
            "Recovery receipt review differs from its disposition or authority fields",
        )
        receipt_signature_status = "LEGACY_UNSIGNED_REVIEW"
        if review.get("review_version") is not None:
            receipt_signature_status = verify_recovery_receipt_review_attestation(
                review, r.get("workspace_id"), trust_bundle
            )
        access_request_id = review.get("access_request_id")
        access_audit_status = (
            "LEGACY_OR_UNATTRIBUTED"
            if "access_request_id" not in review
            else "NO_PRODUCTION_REQUEST_ID"
            if access_request_id is None
            else "LINKED_TO_PRODUCTION_ACCESS_JOURNAL"
        )
        if access_request_id is not None:
            def audit_timestamp(value):
                if not isinstance(value, str):
                    raise ValueError("Recovery access audit timestamp is invalid")
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return (
                    parsed.replace(tzinfo=timezone.utc)
                    if parsed.tzinfo is None
                    else parsed.astimezone(timezone.utc)
                )

            audit = review.get("access_audit") or {}
            link = audit.get("resource_link") or {}
            attempt = audit.get("attempt") or {}
            require(
                isinstance(access_request_id, str)
                and access_request_id
                and link.get("request_id") == access_request_id
                and link.get("workspace_id")
                and (
                    r.get("workspace_id") is None
                    or link.get("workspace_id") == r.get("workspace_id")
                )
                and link.get("principal") == review.get("verified_by")
                and link.get("action") == "verify_proceeds_receipt"
                and link.get("resource_type") == "recovery_case"
                and link.get("resource_id") == case["case_id"]
                and attempt.get("request_id") == access_request_id
                and attempt.get("principal") == review.get("verified_by")
                and attempt.get("workspace_id") == link.get("workspace_id")
                and attempt.get("method") == "POST"
                and attempt.get("resource")
                == "/api/v1/recovery/{key}/verify-proceeds-receipt"
                and attempt.get("decision") == "ALLOW"
                and attempt.get("policy_version") == "workspace-access/1"
                and audit_timestamp(link["occurred_at"])
                >= audit_timestamp(attempt["occurred_at"]),
                "Recovery receipt access audit attribution differs",
            )
            if outcome := audit.get("outcome"):
                require(
                    outcome.get("request_id") == access_request_id
                    and outcome.get("principal") == review.get("verified_by")
                    and outcome.get("workspace_id") == link.get("workspace_id")
                    and outcome.get("method") == "POST"
                    and outcome.get("resource")
                    == "/api/v1/recovery/{key}/verify-proceeds-receipt"
                    and outcome.get("decision") == "ALLOW"
                    and outcome.get("response_status") == 201
                    and outcome.get("policy_version") == "workspace-access/1"
                    and audit_timestamp(outcome["occurred_at"])
                    >= audit_timestamp(link["occurred_at"]),
                    "Recovery receipt access outcome differs",
                )
        require(
            review["receipt_reference"] not in seen_recovery_receipt_references,
            "Recovery receipt reference was reused",
        )
        seen_recovery_receipt_references.add(review["receipt_reference"])
        recovery_receipt_reviews.append({
            "case_id": case["case_id"],
            "status": "REVIEWER_ATTESTATION_RECORDED",
            "receipt_status": review["status"],
            "receipt_reference": review["receipt_reference"],
            "amount_cents": review["amount_cents"],
            "source_identity": review["source_identity"],
            "source_authority": review["source_authority"],
            "evidence_sha256": review["evidence_sha256"],
            "settled_at": review["settled_at"],
            "recorded_by": review["recorded_by"],
            "verified_by": review["verified_by"],
            "verified_at": review["verified_at"],
            "signature_status": receipt_signature_status,
            "access_audit_status": access_audit_status,
            "scope": (
                "SIGNED_REVIEW_CLAIM; UNDERLYING_ARTIFACT_NOT_INCLUDED_OR_AUTHENTICATED_BY_THIS_TOOL"
                if review.get("review_version") == 2
                else "REVIEWER_ATTESTED; APPLICATION_AUDIT_TRACE_NOT_REVIEWER_SIGNATURE; UNDERLYING_ARTIFACT_NOT_INCLUDED_OR_AUTHENTICATED_BY_THIS_TOOL"
            ),
        })
    recovery_replay_review_reports = verify_recovery_replay_reviews(
        r.get("recovery", []), r.get("workspace_id"), trust_bundle
    )
    require(
        linked == {e["reference"] for e in r["servicing"] if e.get("correction")},
        "Unlinked repayment correction",
    )
    from apps.api.collateral_lifecycle import evaluate_remark
    from apps.api.draw_gate import evaluate_draw_gate
    from packages.draw_policy.telemetry_freshness import assess_telemetry_freshness

    for rm in r.get("collateral_remarks", []):
        rvi = rm.get("rvi_claim") or {}
        replayed = evaluate_remark(
            oracle_value_usd=rm["oracle_value_usd"],
            oracle_manifest=rm["oracle_manifest"],
            unit_count=rm["unit_count"],
            outstanding_cents=rm["outstanding_cents"],
            ltv_limit_pct=rm["ltv_limit_pct"],
            sale_proceeds_cents=rvi.get("sale_proceeds_cents") if rm.get("rvi_claim") else None,
            rvi_floor_cents=rvi.get("rvi_floor_cents", 0),
            rvi_premium_cents=rvi.get("rvi_premium_cents", 0),
            oem_warranty_active=rvi.get("oem_warranty_active", True),
            has_index_lapse_exclusion=rvi.get("has_index_lapse_exclusion", False),
            decision_permission_evidence=rm.get("decision_permission_evidence"),
        )
        if rm.get("decision_permission_evidence") is not None:
            from packages.oracle.decision_permission import verify_credit_decision_permission_report

            permission_report = verify_credit_decision_permission_report(
                rm["decision_permission_evidence"]
            )
            require(
                permission_report["status"] in {
                    "SYNTHETIC_NOT_APPLICABLE",
                    "PERMITTED_FOR_CREDIT_DECISION",
                },
                "Collateral re-mark carries a held oracle permission decision",
            )
        core = dict(
            deal_id=rm["deal_id"],
            reference=rm["reference"],
            oracle_family=rm["oracle_family"],
            sku=rm["sku"],
            oracle_day=rm["oracle_day"],
            **replayed,
        )
        require(
            rm["oracle_family"] == "resale_ltv"
            and hashlib.sha256(canonical(core)).hexdigest() == rm["remark_sha256"]
            and all(rm[k] == replayed[k] for k in replayed),
            "Collateral re-mark differs",
        )
        receipt_review = rm.get("receipt_review")
        if receipt_review is not None:
            oracle_print = rm.get("oracle_print")
            require(
                receipt_review.get("status") == "REVIEWER_ATTESTATION_RECORDED"
                and receipt_review.get("remark_reference") == rm.get("reference")
                and receipt_review.get("remark_sha256") == rm.get("remark_sha256")
                and receipt_review.get("amount_cents") == rvi.get("rvi_payout_cents")
                and receipt_review.get("recorded_by") == rm.get("recorded_by")
                and receipt_review.get("verified_by")
                and receipt_review.get("verified_by") != rm.get("recorded_by")
                and receipt_review.get("receipt_reference")
                and receipt_review.get("source_identity")
                and receipt_review.get("source_authority")
                and SOURCE_SHA256.fullmatch(receipt_review.get("evidence_sha256", "")),
                "RVI receipt review does not match its immutable collateral re-mark",
            )
            require(
                isinstance(oracle_print, dict)
                and oracle_print.get("family") == "resale_ltv"
                and oracle_print.get("sku") == rm.get("sku")
                and oracle_print.get("day") == rm.get("oracle_day")
                and oracle_print.get("value") == rm.get("oracle_value_usd")
                and oracle_print.get("manifest") == rm.get("oracle_manifest")
                and has_permissioned_review_provenance(oracle_print),
                "RVI receipt review is not linked to a permissioned, independently reviewed oracle print",
            )
    telemetry_source_verifications = {}
    for gate in r.get("draw_gates", []):
        monitoring = gate.get("monitoring", {})
        observation = monitoring.get("telemetry_observation")
        if observation is not None:
            require(
                isinstance(observation, dict)
                and set(observation) == {"claim", "attestation", "verification"},
                "Draw gate telemetry observation is malformed",
            )
            attestation = observation["attestation"]
            verification = observation["verification"]
            facility_reference = observation["claim"].get("facility_reference")
            if facility_reference is not None:
                require(
                    facility_reference == gate.get("deal_id"),
                    "Draw gate telemetry is bound to a different facility",
                )
            if attestation is not None:
                require(
                    telemetry_source_trust_bundle is not None
                    and telemetry_source_trust_bundle_sha256 is not None,
                    "Telemetry source trust bundle is required for offline verification",
                )
                from packages.telemetry.source_attestation import verify_source_attestation

                try:
                    checked_source = verify_source_attestation(
                        observation["claim"],
                        attestation,
                        telemetry_source_trust_bundle,
                        expected_bundle_sha256=telemetry_source_trust_bundle_sha256,
                        allow_retired=allow_retired_telemetry_source_keys,
                    )
                except ValueError as exc:
                    raise ValueError(f"Telemetry source attestation failed: {exc}") from exc
                recorded_trust_digest = verification.get("trust_bundle_sha256") if isinstance(verification, dict) else None
                stable_fields_match = isinstance(verification, dict) and all(
                    verification.get(field) == checked_source[field]
                    for field in ("source_reference", "key_id", "statement_sha256")
                )
                require(
                    stable_fields_match
                    and SOURCE_SHA256.fullmatch(recorded_trust_digest or "")
                    and verification.get("status") == "SOURCE_SIGNATURE_VERIFIED"
                    and verification.get("key_status", "active") == "active"
                    and monitoring.get("telemetry_source_status")
                    == "SOURCE_SIGNATURE_VERIFIED",
                    "Draw gate telemetry source verification differs",
                )
                verification_key = observation["claim"]["source_observation_id"]
                telemetry_source_verifications[verification_key] = {
                    "source_observation_id": verification_key,
                    "source_reference": checked_source["source_reference"],
                    "key_id": checked_source["key_id"],
                    "current_key_status": checked_source["key_status"],
                    "status": (
                        "SOURCE_SIGNATURE_VERIFIED_RETIRED_KEY"
                        if checked_source["key_status"] == "retired"
                        else "SOURCE_SIGNATURE_VERIFIED"
                    ),
                    "ingestion_trust_bundle_sha256_claim": recorded_trust_digest,
                    "verification_trust_bundle_sha256": telemetry_source_trust_bundle_sha256,
                    "statement_sha256": checked_source["statement_sha256"],
                    "scope": (
                        "CURRENT_BUNDLE_ACCEPTS_RETIRED_KEY_BY_EXPLICIT_REVIEWER_POLICY; SIGNATURE_TIME_NOT_INDEPENDENTLY_PROVEN"
                        if checked_source["key_status"] == "retired"
                        else "CURRENT_PINNED_BUNDLE_KEY_STATUS_CHECKED"
                    ),
                }
            else:
                require(
                    isinstance(verification, dict)
                    and verification.get("status")
                    in {"UNVERIFIED_DECLARATION", "UNVERIFIED_NO_TRUST_BUNDLE"}
                    and monitoring.get("telemetry_source_status")
                    == verification.get("status"),
                    "Unsigned telemetry source status differs",
                )
        freshness = gate.get("monitoring", {}).get("telemetry_freshness")
        if freshness is not None:
            require(
                freshness
                == assess_telemetry_freshness(
                    freshness.get("observed_at"),
                    freshness.get("assessed_at"),
                    freshness.get("max_age_seconds"),
                ),
                "Draw gate telemetry freshness status differs",
            )
        replayed = evaluate_draw_gate(gate.get("critical_path"), gate["monitoring"])
        core = dict(
            deal_id=gate["deal_id"],
            reference=gate["reference"],
            critical_path=gate.get("critical_path"),
            monitoring=gate["monitoring"],
            **replayed,
        )
        require(
            hashlib.sha256(canonical(core)).hexdigest() == gate["gate_sha256"]
            and all(gate[k] == replayed[k] for k in replayed),
            "Draw gate snapshot differs",
        )
    attestation_info = None
    verified_attestations = []
    quorum_info = None
    raw_attestations = file.get("attestations")
    if file.get("attestation") is not None or raw_attestations is not None:
        from apps.api.security.attestation import verify_attestation

        if file.get("attestation") is not None:
            attestation_info = verify_attestation(
                file["sha256"],
                file["attestation"],
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
            )
        if raw_attestations is not None:
            verified_attestations = [
                verify_attestation(
                    file["sha256"],
                    att,
                    trusted_pubkeys=trusted_pubkeys,
                    trust_bundle=trust_bundle,
                )
                for att in raw_attestations
            ]
        elif attestation_info is not None:
            verified_attestations = [attestation_info]
    elif trusted_pubkeys is not None or trust_bundle is not None:
        raise ValueError("Missing Ed25519 attestation")

    if require_quorum or file.get("quorum_status") == "ATTESTED_FINAL":
        from apps.api.security.attestation import verify_quorum

        att_list = (
            raw_attestations
            if raw_attestations is not None
            else ([file["attestation"]] if file.get("attestation") is not None else [])
        )
        quorum_info = verify_quorum(
            file["sha256"],
            att_list,
            required_roles=required_roles,
            min_signers=2,
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
        )

    repayment_postings = [
        event for event in r["servicing"] if event.get("action") == "repay"
    ]
    servicing_receipt_signature_statuses = {}
    servicing_receipt_source_signature_statuses = {}
    servicing_receipt_history_statuses = {}
    servicing_receipt_history_heads = {}
    servicing_receipt_history_counts = {}
    servicing_receipt_amendment_source_signature_statuses = {}
    for event in repayment_postings:
        receipt_review = event.get("receipt_review")
        if receipt_review is None:
            require(not event.get("receipt_review_history"), "Servicing receipt event history has no base review")
            continue
        source_event = {
            key: value for key, value in event.items()
            if key not in {"receipt_review", "receipt_review_history"}
        }
        require(
            receipt_review.get("status") == "REVIEWER_ATTESTATION_RECORDED"
            and receipt_review.get("posting_reference") == event.get("reference")
            and receipt_review.get("posting_sha256")
            == hashlib.sha256(canonical(source_event)).hexdigest()
            and receipt_review.get("amount_cents") == event.get("amount_cents")
            and receipt_review.get("recorded_by") == event.get("officer")
            and receipt_review.get("verified_by")
            and receipt_review.get("verified_by") != event.get("officer")
            and receipt_review.get("receipt_reference")
            and receipt_review.get("source_identity")
            and receipt_review.get("source_authority")
            and SOURCE_SHA256.fullmatch(receipt_review.get("evidence_sha256", "")),
            "Servicing receipt review does not match its immutable repayment posting",
        )
        servicing_receipt_signature_statuses[event["reference"]] = (
            verify_signed_receipt_review_attestation(
                receipt_review,
                r.get("workspace_id"),
                trust_bundle,
                "/api/v1/deals/{deal_id}/servicing/{posting_reference}/verify-receipt",
            )
            if receipt_review.get("review_version") is not None
            else "LEGACY_UNSIGNED_REVIEW"
        )
        source_attestation = receipt_review.get("source_attestation")
        if source_attestation is not None:
            from packages.servicing.receipt_attestation import receipt_statement, verify_attestation

            try:
                source_statement = receipt_statement(source_attestation)
            except ValueError as exc:
                raise ValueError("Servicing source receipt attestation is malformed") from exc
            source_expected = {
                "facility_reference": r["facility"]["id"],
                "posting_reference": event["reference"],
                "receipt_reference": receipt_review["receipt_reference"],
                "source_system": receipt_review["source_identity"],
                "source_authority": receipt_review["source_authority"],
                "amount_cents": event["amount_cents"],
                "currency": "USD",
                "settled_at": receipt_review.get("settled_at"),
                "evidence_sha256": receipt_review["evidence_sha256"],
            }
            require(
                all(source_statement.get(key) == value for key, value in source_expected.items()),
                "Servicing source receipt attestation does not match the reviewed receipt",
            )
            if servicing_receipt_trust_bundle is None:
                require(
                    receipt_review.get("source_attestation_status") == "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
                    "Servicing source receipt trust status is inconsistent",
                )
                servicing_receipt_source_signature_statuses[event["reference"]] = "SOURCE_SIGNATURE_NOT_CHECKED"
            else:
                try:
                    source_result = verify_attestation(
                        source_attestation,
                        servicing_receipt_trust_bundle,
                        expected_bundle_sha256=servicing_receipt_trust_bundle_sha256,
                        expected=source_expected,
                    )
                except ValueError as exc:
                    raise ValueError("Servicing source receipt signature is invalid") from exc
                require(
                    receipt_review.get("source_attestation_status") == "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
                    "Servicing source receipt trust status is inconsistent",
                )
                servicing_receipt_source_signature_statuses[event["reference"]] = source_result["status"]
        else:
            require(
                receipt_review.get("source_attestation_status") is None,
                "Servicing source receipt attestation status has no attestation",
            )
            servicing_receipt_source_signature_statuses[event["reference"]] = "SOURCE_SIGNATURE_NOT_SUPPLIED"
        effective_review, history_state, history_head, amendment_source_statuses = (
            verify_servicing_receipt_review_history(
                event,
                r["facility"]["id"],
                receipt_review,
                r.get("workspace_id"),
                trust_bundle,
                servicing_receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256,
            )
        )
        servicing_receipt_history_statuses[event["reference"]] = history_state
        servicing_receipt_history_counts[event["reference"]] = len(event.get("receipt_review_history") or [])
        if history_head:
            servicing_receipt_history_heads[event["reference"]] = history_head
        if amendment_source_statuses:
            servicing_receipt_amendment_source_signature_statuses[event["reference"]] = amendment_source_statuses
        if effective_review is not receipt_review:
            servicing_receipt_source_signature_statuses[event["reference"]] = (
                amendment_source_statuses[-1]
                if amendment_source_statuses
                else "SOURCE_SIGNATURE_NOT_CHECKED"
            )
    repayment_statuses = [event.get("receipt_status") for event in repayment_postings]
    receipt_review_statuses = [
        (event.get("receipt_review") or {}).get("status")
        for event in repayment_postings
        if event.get("receipt_review") is not None
    ]
    if not repayment_statuses:
        cash_evidence_status = "NO_REPAYMENT_POSTINGS"
    elif all(status == "POSTED_UNVERIFIED" for status in repayment_statuses):
        cash_evidence_status = "ALL_REPAYMENT_POSTINGS_UNVERIFIED"
    elif all(status is None for status in repayment_statuses):
        cash_evidence_status = "REPAYMENT_RECEIPT_STATUS_UNKNOWN"
    else:
        cash_evidence_status = "MIXED_OR_REVIEW_REQUIRED"
    has_verified_signature = bool(verified_attestations or attestation_info)
    if not has_verified_signature:
        signature_status = "NOT_PRESENT"
    elif trusted_pubkeys is None:
        signature_status = "CRYPTOGRAPHICALLY_VALID; KEY_TRUST_UNCHECKED"
    else:
        signature_status = "CRYPTOGRAPHICALLY_VALID; KEY_MATCHED_CALLER_TRUST_SET"
    independent_replay_count = sum(
        len(draw.get("independent_replays", [])) for draw in reviews.values()
    )
    replay_audit_trace_count = sum(
        1
        for draw in reviews.values()
        for replay in draw.get("independent_replays", [])
        if replay.get("access_audit") is not None
    )
    if independent_replay_count == 0:
        replay_audit_coverage = "NO_INDEPENDENT_REPLAYS"
    elif replay_audit_trace_count == independent_replay_count:
        replay_audit_coverage = "ALL_LINKED_TO_APPLICATION_AUDIT"
    elif replay_audit_trace_count == 0:
        replay_audit_coverage = "NO_AUDIT_ATTRIBUTION"
    else:
        replay_audit_coverage = "PARTIAL_AUDIT_ATTRIBUTION"

    draw_availability_claims = []
    for draw in reviews.values():
        evidence = draw.get("evidence", [])
        synthetic_count = sum(item.get("synthetic", False) is True for item in evidence)
        asserted_count = len(evidence) - synthetic_count
        if not evidence:
            status = "NO_SOURCE_EVIDENCE"
        elif synthetic_count == len(evidence):
            status = "SYNTHETIC_SCENARIO_ONLY"
        elif synthetic_count:
            status = "MIXED_SYNTHETIC_AND_OPERATOR_ASSERTED_UNVERIFIED"
        else:
            status = "OPERATOR_ASSERTED_UNVERIFIED"
        draw_availability_claims.append({
            "review_reference": draw["reference"],
            "decision_date": draw["as_of"],
            "status": status,
            "synthetic_source_count": synthetic_count,
            "operator_asserted_source_count": asserted_count,
            "reported_available_on_dates": sorted({item["available_on"] for item in evidence}),
            "scope": (
                "POLICY_REPLAY_CHECKS_AVAILABLE_ON_NOT_AFTER_DECISION_DATE; "
                "DOES_NOT_AUTHENTICATE_LENDER_RECEIPT_TIME"
            ),
        })

    result = dict(
        facility=r["facility"]["name"],
        workspace_id=r.get("workspace_id"),
        record_integrity_status="DIGEST_AND_REPLAY_VERIFIED",
        signature_status=signature_status,
        signer_authority_status="NOT_ESTABLISHED_BY_SIGNATURE",
        source_authenticity_status="NOT_VERIFIED_BY_THIS_TOOL",
        draws=len(reviews),
        independent_replays=independent_replay_count,
        independent_replay_attestation_statuses={
            status: independent_replay_attestation_statuses.count(status)
            for status in sorted(set(independent_replay_attestation_statuses))
        },
        independent_replay_matches=sum(
            1
            for draw in reviews.values()
            for replay in draw.get("independent_replays", [])
            if replay.get("data", {}).get("matches_original") is True
        ),
        independent_replays_with_audit_trace=replay_audit_trace_count,
        independent_replay_audit_coverage=replay_audit_coverage,
        independent_replay_audit_interpretation=(
            "APPLICATION_AUDIT_RECORD; NOT A REVIEWER SIGNATURE"
        ),
        draw_evidence_availability_claims=draw_availability_claims,
        statements=len(r["statements"]),
        statement_source_claims=[
            {
                "reference": statement["reference"],
                "status": statement.get("source_status", "LEGACY_STATUS_UNKNOWN"),
            }
            for statement in r["statements"]
        ],
        statement_provenance_bindings=[
            statement_provenance_binding(statement) for statement in r["statements"]
        ],
        statement_source_snapshot_checks=source_snapshot_checks,
        draw_disbursement_statement_checks=disbursement_statement_checks,
        draw_funding_instruction_checks=funding_instruction_checks,
        draw_disbursement_replay_review_checks=disbursement_replay_review_checks,
        statement_evidence_statuses=sorted(
            {
                line["disposition"].get(
                    "evidence_status", "LEGACY_EVIDENCE_STATUS_UNKNOWN"
                )
                for statement in r["statements"]
                for line in statement["lines"]
                if line.get("disposition")
            }
        ),
        repayment_cash_evidence_status=cash_evidence_status,
        repayment_receipt_review_status=(
            "NO_SEPARATE_RECEIPT_REVIEWS"
            if not receipt_review_statuses
            else "ALL_REPAYMENTS_REVIEWER_ATTESTED"
            if len(receipt_review_statuses) == len(repayment_postings)
            else "PARTIAL_REPAYMENT_REVIEW_COVERAGE"
        ),
        repayment_posting_count=len(repayment_postings),
        repayment_posted_cents=sum(
            event.get("amount_cents", 0) for event in repayment_postings
        ),
        repayment_postings=[
            {
                "reference": event.get("reference"),
                "amount_cents": event.get("amount_cents"),
                "receipt_status": event.get("receipt_status"),
                "receipt_review_status": (
                    event.get("receipt_review") or {}
                ).get("status"),
                "receipt_review_signature_status": servicing_receipt_signature_statuses.get(
                    event.get("reference")
                ),
                "source_receipt_signature_status": servicing_receipt_source_signature_statuses.get(
                    event.get("reference")
                ),
                "receipt_review_history_status": servicing_receipt_history_statuses.get(
                    event.get("reference"), "NO_REVIEW_HISTORY"
                ),
                "receipt_review_history_count": servicing_receipt_history_counts.get(
                    event.get("reference"), 0
                ),
                "receipt_review_history_head_sha256": servicing_receipt_history_heads.get(
                    event.get("reference")
                ),
                "sequence": event.get("sequence"),
                "statement_reconciliation_status": repayment_statement_links.get(
                    event.get("reference"), {}
                ).get("status", "NO_LINKED_STATEMENT_LINE"),
                "statement_reconciliation_observations": repayment_statement_links.get(
                    event.get("reference"), {}
                ).get("observations", []),
            }
            for event in repayment_postings
        ],
        repayment_receipt_review_signature_statuses={
            status: list(servicing_receipt_signature_statuses.values()).count(status)
            for status in sorted(set(servicing_receipt_signature_statuses.values()))
        },
        servicing_receipt_source_signature_statuses=servicing_receipt_source_signature_statuses,
        servicing_receipt_review_history_statuses=servicing_receipt_history_statuses,
        servicing_receipt_review_history_heads=servicing_receipt_history_heads,
        servicing_receipt_review_history_counts=servicing_receipt_history_counts,
        servicing_receipt_amendment_source_signature_statuses=servicing_receipt_amendment_source_signature_statuses,
        reported_unverified_receipt_claim_count=len(
            reported_unverified_receipt_claims
        ),
        reported_unverified_receipt_claim_cents=sum(
            record.get("amount_cents", 0)
            for record in reported_unverified_receipt_claims
        ),
        ledger_balance_interpretation=(
            "INTERNAL_LEDGER_REPLAY; DOES NOT AUTHENTICATE CASH SETTLEMENT"
        ),
        collateral_remarks=len(r.get("collateral_remarks", [])),
        rvi_receipt_review_statuses=[
            (remark.get("receipt_review") or {}).get("status")
            for remark in r.get("collateral_remarks", [])
            if remark.get("rvi_claim")
        ],
        recovery_proceeds_receipt_reviews=recovery_receipt_reviews,
        **(
            {"recovery_replay_reviews": recovery_replay_review_reports}
            if recovery_replay_review_reports
            else {}
        ),
        draw_gates=len(r.get("draw_gates", [])),
        telemetry_source_verifications=list(telemetry_source_verifications.values()),
        attestation=attestation_info,
        attestations=verified_attestations,
        quorum_status=file.get("quorum_status"),
        quorum_verification_status=(
            "VERIFIED" if quorum_info and quorum_info.get("quorum_met") else "NOT_CHECKED"
        ),
        quorum_trust_status=(
            "NOT_CHECKED"
            if quorum_info is None
            else "TRUST_BUNDLE_CHECKED"
            if trust_bundle is not None
            else "CALLER_TRUST_SET_CHECKED"
            if trusted_pubkeys is not None
            else "KEY_TRUST_UNCHECKED"
        ),
        quorum=quorum_info,
        available_cents=r["balances"]["available_cents"] if r["balances"] else None,
        servicing_receipt_artifact_bytes_status=(
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
            if (
                (reported_unverified_receipt_claims or reviewed_repayment_receipts)
                and servicing_receipt_artifacts_matched
            )
            else "NOT_SUPPLIED_OR_INCOMPLETE"
            if reported_unverified_receipt_claims or reviewed_repayment_receipts
            else "NO_RECEIPT_ARTIFACTS_REQUIRED"
        ),
        recovery_receipt_artifact_bytes_status=(
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
            if recovery_receipt_artifacts_matched
            and reviewed_recovery_receipt_count > 0
            else "NOT_SUPPLIED_OR_INCOMPLETE"
            if recovery_receipt_artifact_checks
            else "NO_RECOVERY_RECEIPT_ARTIFACTS_REQUIRED"
        ),
    )
    if authorization_artifact_checks:
        result["statement_authorization_artifact_checks"] = authorization_artifact_checks
    if servicing_receipt_artifact_checks:
        result["statement_receipt_artifact_checks"] = servicing_receipt_artifact_checks
    if recovery_receipt_artifact_checks:
        result["recovery_receipt_artifact_checks"] = recovery_receipt_artifact_checks
    if recovery_sale_observation_reports:
        result["recovery_sale_observation_reports"] = recovery_sale_observation_reports
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--trust-bundle", type=Path)
    parser.add_argument("--trust-bundle-sha256")
    parser.add_argument(
        "--telemetry-source-trust-bundle",
        type=Path,
        help="Supply the pinned public-key bundle used to verify signed telemetry observations.",
    )
    parser.add_argument("--telemetry-source-trust-bundle-sha256")
    parser.add_argument(
        "--allow-retired-telemetry-source-keys",
        action="store_true",
        help="Inspection policy: permit signatures from retired keys in the currently pinned telemetry trust bundle; revoked keys remain rejected.",
    )
    parser.add_argument(
        "--servicing-source",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply an original servicing source CSV for offline digest and included-row verification; repeat as needed.",
    )
    parser.add_argument(
        "--authorization-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply an authorization artifact for digest verification; this does not validate authority or scope.",
    )
    parser.add_argument(
        "--servicing-authorization-trust-bundle",
        type=Path,
        help="Supply the source-scoped servicing authorization public-key bundle for offline signature verification.",
    )
    parser.add_argument("--servicing-authorization-trust-bundle-sha256")
    parser.add_argument(
        "--disbursement-authorization-trust-bundle",
        type=Path,
        help="Supply a source-scoped lender disbursement authorization key bundle for offline signature verification.",
    )
    parser.add_argument("--disbursement-authorization-trust-bundle-sha256")
    parser.add_argument(
        "--servicing-receipt-trust-bundle",
        type=Path,
        help="Supply a separately pinned source-key bundle to verify signed servicing receipt facts.",
    )
    parser.add_argument("--servicing-receipt-trust-bundle-sha256")
    parser.add_argument(
        "--receipt-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply reported repayment receipt bytes for digest comparison; this does not verify source or settlement.",
    )
    parser.add_argument(
        "--recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held recovery proceeds receipt bytes for digest comparison; this does not verify source authority or cash settlement.",
    )
    parser.add_argument(
        "--allow-missing-receipt-records",
        action="store_true",
        help="Inspection only: permit reported repayment receipt artifacts to be absent",
    )
    args = parser.parse_args(argv)
    if bool(args.trust_bundle) != bool(args.trust_bundle_sha256):
        parser.error("--trust-bundle and --trust-bundle-sha256 must be supplied together")
    trust_bundle = None
    trust_bundle_digest = None
    if args.trust_bundle:
        from packages.reviewer.signing_trust import load_pinned_bundle

        trust_bundle, trust_bundle_digest = load_pinned_bundle(
            args.trust_bundle, args.trust_bundle_sha256
        )
    if bool(args.telemetry_source_trust_bundle) != bool(
        args.telemetry_source_trust_bundle_sha256
    ):
        parser.error(
            "--telemetry-source-trust-bundle and its SHA-256 pin must be supplied together"
        )
    telemetry_source_trust = None
    telemetry_source_trust_digest = None
    if args.telemetry_source_trust_bundle:
        from packages.telemetry.source_attestation import load_pinned_trust_bundle

        telemetry_source_trust, telemetry_source_trust_digest = load_pinned_trust_bundle(
            args.telemetry_source_trust_bundle,
            args.telemetry_source_trust_bundle_sha256,
        )
    if bool(args.servicing_authorization_trust_bundle) != bool(
        args.servicing_authorization_trust_bundle_sha256
    ):
        parser.error(
            "--servicing-authorization-trust-bundle and its SHA-256 pin must be supplied together"
        )
    servicing_authorization_trust = None
    servicing_authorization_trust_digest = None
    if args.servicing_authorization_trust_bundle:
        from packages.servicing.authorization import load_pinned_trust_bundle

        servicing_authorization_trust = load_pinned_trust_bundle(
            args.servicing_authorization_trust_bundle,
            args.servicing_authorization_trust_bundle_sha256,
        )
        servicing_authorization_trust_digest = (
            args.servicing_authorization_trust_bundle_sha256
        )
    if bool(args.disbursement_authorization_trust_bundle) != bool(
        args.disbursement_authorization_trust_bundle_sha256
    ):
        parser.error(
            "--disbursement-authorization-trust-bundle and its SHA-256 pin must be supplied together"
        )
    disbursement_authorization_trust = None
    disbursement_authorization_trust_digest = None
    if args.disbursement_authorization_trust_bundle:
        from packages.servicing.disbursement_authorization import load_pinned_trust_bundle

        disbursement_authorization_trust = load_pinned_trust_bundle(
            args.disbursement_authorization_trust_bundle,
            args.disbursement_authorization_trust_bundle_sha256,
        )
        disbursement_authorization_trust_digest = (
            args.disbursement_authorization_trust_bundle_sha256
        )
    if bool(args.servicing_receipt_trust_bundle) != bool(args.servicing_receipt_trust_bundle_sha256):
        parser.error("--servicing-receipt-trust-bundle and its SHA-256 pin must be supplied together")
    servicing_receipt_trust = None
    servicing_receipt_trust_digest = None
    if args.servicing_receipt_trust_bundle:
        from packages.servicing.receipt_attestation import load_pinned_trust_bundle

        servicing_receipt_trust = load_pinned_trust_bundle(
            args.servicing_receipt_trust_bundle,
            args.servicing_receipt_trust_bundle_sha256,
        )
        servicing_receipt_trust_digest = args.servicing_receipt_trust_bundle_sha256
    snapshots = {}
    for value in args.servicing_source:
        digest, separator, path = value.partition("=")
        if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
            parser.error("--servicing-source must use SHA256=PATH")
        if digest in snapshots:
            parser.error("Each servicing source digest may be supplied only once")
        snapshots[digest] = Path(path)
    authorizations = {}
    for value in args.authorization_record:
        digest, separator, path = value.partition("=")
        if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
            parser.error("--authorization-record must use SHA256=PATH")
        if digest in authorizations:
            parser.error("Each authorization digest may be supplied only once")
        authorizations[digest] = Path(path)
    receipt_artifacts = {}
    for value in args.receipt_record:
        digest, separator, path = value.partition("=")
        if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
            parser.error("--receipt-record must use SHA256=PATH")
        if digest in receipt_artifacts:
            parser.error("Each receipt digest may be supplied only once")
        receipt_artifacts[digest] = Path(path)
    recovery_receipt_artifacts = {}
    for value in args.recovery_receipt:
        digest, separator, path = value.partition("=")
        if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
            parser.error("--recovery-receipt must use SHA256=PATH")
        if digest in recovery_receipt_artifacts:
            parser.error("Each recovery receipt digest may be supplied only once")
        recovery_receipt_artifacts[digest] = Path(path)
    result = verify(
        strict_json_loads(args.file.read_text(encoding="utf-8")),
        trust_bundle=trust_bundle,
        servicing_source_snapshots=snapshots,
        authorization_artifacts=authorizations,
        servicing_authorization_trust_bundle=servicing_authorization_trust,
        servicing_authorization_trust_bundle_sha256=servicing_authorization_trust_digest,
        disbursement_authorization_trust_bundle=disbursement_authorization_trust,
        disbursement_authorization_trust_bundle_sha256=disbursement_authorization_trust_digest,
        servicing_receipt_trust_bundle=servicing_receipt_trust,
        servicing_receipt_trust_bundle_sha256=servicing_receipt_trust_digest,
        servicing_receipt_artifacts=receipt_artifacts,
        require_servicing_receipt_artifacts=not args.allow_missing_receipt_records,
        recovery_receipt_artifacts=recovery_receipt_artifacts,
        telemetry_source_trust_bundle=telemetry_source_trust,
        telemetry_source_trust_bundle_sha256=telemetry_source_trust_digest,
        allow_retired_telemetry_source_keys=args.allow_retired_telemetry_source_keys,
    )
    if trust_bundle_digest:
        result["trust_bundle_sha256"] = trust_bundle_digest
        result["signer_trust_status"] = "PINNED_TRUST_BUNDLE_CHECKED"
    if servicing_authorization_trust_digest:
        result["servicing_authorization_trust_bundle_sha256"] = (
            servicing_authorization_trust_digest
        )
    if disbursement_authorization_trust_digest:
        result["disbursement_authorization_trust_bundle_sha256"] = (
            disbursement_authorization_trust_digest
        )
    if servicing_receipt_trust_digest:
        result["servicing_receipt_trust_bundle_sha256"] = servicing_receipt_trust_digest
    if telemetry_source_trust_digest:
        result["telemetry_source_trust_bundle_sha256"] = telemetry_source_trust_digest
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
