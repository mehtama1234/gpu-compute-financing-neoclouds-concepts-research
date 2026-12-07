"""Offline cryptographic verifier for sealed computecredit-oracle-index/1 settlement bundles."""

from hashlib import sha256
import math
import re
from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from apps.api.draws import canonical
from apps.api.security.attestation import verify_attestation
from packages.oracle.recovery import (
    observation_packet_sha256,
    reconciliation_sha256,
    recovery_review_statement_sha256,
)
from packages.servicing.convert_feed import file_sha256

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_CENTS = 9_000_000_000_000_000


def _finite_number(value) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def permission_covers_recovery_window(
    effective_on: date,
    expires_on: date,
    sale_day: date,
    publication_day: date,
) -> bool:
    """Require declared rights to cover both the underlying sale and the print."""
    return (
        effective_on <= expires_on
        and effective_on <= sale_day <= expires_on
        and effective_on <= publication_day <= expires_on
    )


def is_real_recovery_disposition(disposition: dict) -> bool:
    """Require explicit real status plus a valid commitment to source evidence."""
    data = disposition.get("data") if isinstance(disposition, dict) else None
    return (
        isinstance(data, dict)
        and data.get("synthetic") is False
        and data.get("proceeds_status") == "REPORTED_UNVERIFIED"
        and isinstance(data.get("source_sha256"), str)
        and bool(_SHA256.fullmatch(data["source_sha256"]))
    )


def observation_evidence_metadata_matches(data: dict, evidence_input: dict) -> bool:
    """Require duplicated evidence and eligibility claims to agree exactly."""
    evidence_reference = data.get("evidence_reference")
    evidence_digest = data.get("evidence_sha256")
    return (
        isinstance(evidence_reference, str)
        and bool(evidence_reference)
        and evidence_reference == evidence_input.get("evidence_reference")
        and isinstance(evidence_digest, str)
        and bool(_SHA256.fullmatch(evidence_digest))
        and evidence_digest == evidence_input.get("evidence_sha256")
        and data.get("buyer_independent") is True
        and evidence_input.get("buyer_independent") is True
        and data.get("share_permission") is True
        and evidence_input.get("share_permission") is True
    )


def cross_reconcile_recovery_witness_facilities(
    witness: dict, facility_packages: list[dict]
) -> dict:
    """Join a verified recovery witness to exact facility disposition and serial records.

    Facility package digests and internal links are checked here. Callers must run
    the facility verifier separately to establish signature/key trust; neither this
    join nor a digest match establishes source authority or sale truth.
    """
    if not isinstance(witness, dict) or witness.get("format") not in {
        "computecredit-recovery-witness/1",
        "computecredit-recovery-witness/2",
    }:
        raise ValueError("Unsupported recovery witness format for facility linkage")
    reconciliation = witness.get("reconciliation")
    if not isinstance(reconciliation, dict):
        raise ValueError("Recovery witness lacks its reconciliation packet")
    observations = reconciliation.get("observations")
    dispositions = reconciliation.get("dispositions")
    selected_ids = witness.get("source_observation_ids")
    if (
        not isinstance(observations, list)
        or not isinstance(dispositions, list)
        or not isinstance(selected_ids, list)
        or not selected_ids
        or any(not isinstance(item, str) or not item for item in selected_ids)
        or len(set(selected_ids)) != len(selected_ids)
    ):
        raise ValueError("Recovery witness facility linkage inputs are invalid")

    facilities_by_deal = {}
    cases_by_id = {}
    sale_observations_by_case = {}
    collateral_by_deal = {}
    for package in facility_packages:
        if not isinstance(package, dict) or not isinstance(package.get("record"), dict):
            raise ValueError("Facility package is malformed")
        record = package["record"]
        if record.get("format") != "computecredit-facility/1":
            raise ValueError("Facility package has an unsupported format")
        if package.get("sha256") != sha256(canonical(record)).hexdigest():
            raise ValueError("Facility package digest differs")
        deal_id = (record.get("facility") or {}).get("id")
        if not isinstance(deal_id, str) or not deal_id or deal_id in facilities_by_deal:
            raise ValueError("Facility packages have a missing or duplicate deal ID")
        facilities_by_deal[deal_id] = record
        serials = {}
        for asset in record.get("collateral", []):
            if not isinstance(asset, dict):
                raise ValueError("Facility collateral entry is malformed")
            serial = asset.get("serial")
            sku = asset.get("sku")
            if not isinstance(serial, str) or not serial or serial in serials:
                raise ValueError("Facility collateral serial is missing or duplicated")
            serials[serial] = sku
        collateral_by_deal[deal_id] = serials
        for case in record.get("recovery", []):
            if not isinstance(case, dict):
                raise ValueError("Facility recovery case is malformed")
            case_id = case.get("case_id")
            if not isinstance(case_id, str) or not case_id or case_id in cases_by_id:
                raise ValueError("Facility recovery case ID is missing or duplicated")
            cases_by_id[case_id] = (deal_id, case)
            exported_observations = {}
            for exported in case.get("sale_observations", []):
                packet = exported.get("observation") if isinstance(exported, dict) else None
                observation_id = packet.get("id") if isinstance(packet, dict) else None
                if not isinstance(observation_id, str) or observation_id in exported_observations:
                    raise ValueError("Facility sale observations are malformed or duplicated")
                exported_observations[observation_id] = exported
            sale_observations_by_case[case_id] = exported_observations

    dispositions_by_id = {}
    for disposition in dispositions:
        if not isinstance(disposition, dict):
            raise ValueError("Recovery witness disposition is malformed")
        disposition_id = disposition.get("id")
        if not isinstance(disposition_id, str) or not disposition_id or disposition_id in dispositions_by_id:
            raise ValueError("Recovery witness disposition ID is missing or duplicated")
        dispositions_by_id[disposition_id] = disposition

    observations_by_id = {}
    for observation in observations:
        if not isinstance(observation, dict):
            raise ValueError("Recovery witness observation is malformed")
        observation_id = observation.get("id")
        if not isinstance(observation_id, str) or not observation_id or observation_id in observations_by_id:
            raise ValueError("Recovery witness observation ID is missing or duplicated")
        observations_by_id[observation_id] = observation
    if not set(selected_ids).issubset(observations_by_id):
        raise ValueError("Recovery witness facility linkage is missing selected observations")

    links = {}
    for observation_id in selected_ids:
        observation = observations_by_id[observation_id]
        disposition_id = observation.get("disposition_id")
        disposition = dispositions_by_id.get(disposition_id)
        data = (disposition or {}).get("data")
        if not isinstance(data, dict):
            raise ValueError("Selected recovery observation has no matching disposition")
        case_id = data.get("case_id")
        deal_id = data.get("deal_id")
        facility_link = cases_by_id.get(case_id)
        if facility_link is None:
            raise ValueError("Recovery disposition case is absent from supplied facilities")
        facility_deal_id, case = facility_link
        if (
            deal_id != facility_deal_id
            or deal_id not in facilities_by_deal
            or case.get("deal_id") != facility_deal_id
        ):
            raise ValueError("Recovery disposition deal differs from its facility case")
        if not is_real_recovery_disposition(disposition):
            raise ValueError("Recovery witness disposition is not explicitly real and source-bound")
        expected_disposition_id = str(
            uuid5(NAMESPACE_URL, "recovery-disposition/" + case_id)
        )
        facility_disposition = case.get("disposition")
        facility_disposition_data = (
            {
                key: value
                for key, value in facility_disposition.items()
                if key not in {"id", "reference"}
            }
            if isinstance(facility_disposition, dict)
            else None
        )
        if (
            disposition_id != expected_disposition_id
            or not isinstance(facility_disposition, dict)
            or canonical(data) != canonical(facility_disposition_data)
            or facility_disposition.get("id", disposition_id) != disposition_id
            or disposition.get("reference")
            != (facility_disposition.get("command") or {}).get("reference")
        ):
            raise ValueError("Recovery witness disposition differs from facility disposition")
        exported_sale = sale_observations_by_case.get(case_id, {}).get(observation_id)
        exported_packet = (
            exported_sale.get("observation") if isinstance(exported_sale, dict) else None
        )
        if not isinstance(exported_packet, dict) or canonical(observation) != canonical(exported_packet):
            raise ValueError("Recovery witness observation differs from facility sale observation")
        witness_reviews = [
            review
            for review in (witness.get("reviews") or [])
            if isinstance(review, dict) and review.get("observation_id") == observation_id
        ]
        facility_reviews = exported_sale.get("reviews", [])
        project_reviews = lambda items: sorted(
            [
                {
                    key: item.get(key)
                    for key in ("id", "observation_id", "reviewer", "decision", "data")
                }
                for item in items
                if isinstance(item, dict)
            ],
            key=lambda item: (item["observation_id"], item["reviewer"]),
        )
        if project_reviews(witness_reviews) != project_reviews(facility_reviews):
            raise ValueError("Recovery witness reviews differ from facility sale reviews")
        serial_map = collateral_by_deal[deal_id]
        serial_list = observation.get("serials")
        if (
            observation.get("synthetic") is not False
            or not isinstance(serial_list, list)
            or not serial_list
            or len(serial_list) != len(set(serial_list))
            or any(
                serial not in serial_map or serial_map[serial] != observation.get("sku")
                for serial in serial_list
            )
        ):
            raise ValueError("Recovery observation serials do not match facility collateral SKU")
        key = (deal_id, case_id, disposition_id)
        links.setdefault(key, set()).add(observation_id)

    result_links = []
    for (deal_id, case_id, disposition_id), observation_ids in sorted(links.items()):
        _facility_deal_id, linked_case = cases_by_id[case_id]
        replay_reviews = [
            {
                "replay_record_sha256": (event.get("replay_review") or {}).get("replay_record_sha256"),
                "replay_report_sha256": (event.get("replay_review") or {}).get("replay_report_sha256"),
                "review_attestation_sha256": (event.get("replay_review") or {}).get("review_attestation_sha256"),
                "reviewer_trust_bundle_sha256": (event.get("replay_review") or {}).get("reviewer_trust_bundle_sha256"),
                "reviewer_reference": (event.get("replay_review") or {}).get("reviewer_reference"),
                "decision": (event.get("replay_review") or {}).get("decision"),
            }
            for event in linked_case.get("history", [])
            if event.get("action") == "offline recovery replay review registered"
            and isinstance(event.get("replay_review"), dict)
        ]
        link = {
            "deal_id": deal_id,
            "case_id": case_id,
            "disposition_id": disposition_id,
            "disposition_source_sha256": (
                dispositions_by_id[disposition_id].get("data", {}).get("source_sha256")
            ),
            "observation_ids": sorted(observation_ids),
            "status": "FACILITY_DISPOSITION_AND_COLLATERAL_LINKED",
        }
        if replay_reviews:
            link["recovery_replay_reviews"] = sorted(
                replay_reviews,
                key=lambda item: (item["replay_record_sha256"] or "", item["reviewer_reference"] or ""),
            )
        result_links.append(link)
    return {
        "facility_packages_supplied": len(facility_packages),
        "recovery_disposition_count": len(result_links),
        "observation_count": len(selected_ids),
        "links": result_links,
        "scope": (
            "FACILITY_PACKAGE_DIGEST_AND_CASE_DISPOSITION_SERIAL_SKU_LINKS_ONLY; "
            "FACILITY_SIGNATURE_TRUST_SOURCE_AUTHORITY_AND_SALE_TRUTH_NOT_ESTABLISHED_BY_THIS_JOIN"
        ),
    }


def check_permission_artifacts(observations, supplied_permission_artifacts=None):
    supplied = supplied_permission_artifacts or {}
    referenced = []
    for observation in observations:
        data = observation.get("data", {}) if isinstance(observation, dict) else {}
        evidence_input = data.get("input", {}) if isinstance(data, dict) else {}
        permission = evidence_input.get("permission_evidence") if isinstance(evidence_input, dict) else None
        if isinstance(permission, dict) and isinstance(permission.get("permission_sha256"), str):
            referenced.append((observation.get("id"), permission))
    known_digests = {
        permission["permission_sha256"]
        for _, permission in referenced
        if _SHA256.fullmatch(permission["permission_sha256"])
    }
    if set(supplied) - known_digests:
        raise ValueError("A supplied permission artifact is not referenced by this witness")
    checks = []
    for observation_id, permission in referenced:
        digest = permission["permission_sha256"]
        if not _SHA256.fullmatch(digest):
            continue
        status = "PERMISSION_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            if file_sha256(supplied[digest]) != digest:
                raise ValueError("Permission artifact digest differs")
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "observation_id": observation_id,
                "permission_reference": permission.get("permission_reference"),
                "sha256": digest,
                "status": status,
                "scope": "ARTIFACT_BYTES_ONLY; GRANTOR_AUTHORITY_AND_APPROVED_SCOPE_NOT_VERIFIED",
            }
        )
    return checks


def check_sale_evidence_artifacts(observations, supplied_sale_artifacts=None):
    supplied = supplied_sale_artifacts or {}
    referenced = []
    for observation in observations:
        data = observation.get("data", {}) if isinstance(observation, dict) else {}
        if isinstance(data, dict) and isinstance(data.get("evidence_sha256"), str):
            evidence_input = data.get("input", {})
            reference = (
                evidence_input.get("evidence_reference")
                if isinstance(evidence_input, dict)
                else None
            )
            referenced.append((observation.get("id"), reference, data["evidence_sha256"]))
    known_digests = {digest for _, _, digest in referenced if _SHA256.fullmatch(digest)}
    if set(supplied) - known_digests:
        raise ValueError("A supplied sale-evidence artifact is not referenced by this witness")
    checks = []
    for observation_id, reference, digest in referenced:
        if not _SHA256.fullmatch(digest):
            continue
        status = "SALE_EVIDENCE_NOT_SUPPLIED"
        if digest in supplied:
            if file_sha256(supplied[digest]) != digest:
                raise ValueError("Sale-evidence artifact digest differs")
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "observation_id": observation_id,
                "evidence_reference": reference,
                "sha256": digest,
                "status": status,
                "scope": "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_SALE_TERMS_NOT_VERIFIED",
            }
        )
    return checks


def _validate_recovery_provenance(tick: dict, idx: int) -> None:
    if not any(key in tick for key in ("source_observation_ids", "source_reviews")):
        return
    observations = tick.get("source_observation_ids")
    reviews = tick.get("source_reviews")
    if (
        not isinstance(observations, list)
        or not observations
        or any(not isinstance(item, str) or not item for item in observations)
        or len(set(observations)) != len(observations)
        or not isinstance(tick.get("synthetic"), bool)
    ):
        raise ValueError(f"Oracle tick {idx} has invalid recovery observation references")
    if tick["synthetic"]:
        if reviews != []:
            raise ValueError(f"Oracle tick {idx} synthetic recovery print contains review evidence")
        if tick.get("permission_status") not in (
            None,
            "NOT_APPLICABLE_SYNTHETIC",
        ):
            raise ValueError(f"Oracle tick {idx} has invalid synthetic permission status")
        return
    permission_status = tick.get("permission_status")
    if permission_status not in (
        None,
        "REVIEWED_PERMISSION_CLAIM",
        "UNVERIFIED_LEGACY_PERMISSION",
    ):
        raise ValueError(f"Oracle tick {idx} has invalid permission status")
    if not isinstance(tick.get("source_reconciliation_sha256"), str) or not _SHA256.fullmatch(
        tick["source_reconciliation_sha256"]
    ):
        raise ValueError(f"Oracle tick {idx} is missing its reconciliation commitment")
    if not isinstance(reviews, list):
        raise ValueError(f"Oracle tick {idx} is missing recovery review provenance")

    by_observation = {observation_id: [] for observation_id in observations}
    review_ids = set()
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError(f"Oracle tick {idx} has invalid recovery review provenance")
        observation_id = review.get("observation_id")
        if not isinstance(observation_id, str):
            raise ValueError(f"Oracle tick {idx} has a review for an unknown observation")
        if observation_id not in by_observation:
            raise ValueError(f"Oracle tick {idx} has a review for an unknown observation")
        review_id = review.get("review_id")
        reviewer = review.get("reviewer")
        digest = review.get("observation_sha256")
        if (
            not isinstance(review_id, str)
            or not review_id
            or review_id in review_ids
            or not isinstance(reviewer, str)
            or not reviewer
            or review.get("decision") != "accept"
            or not isinstance(review.get("evidence_reference"), str)
            or not review["evidence_reference"]
            or not isinstance(digest, str)
            or not _SHA256.fullmatch(digest)
        ):
            raise ValueError(f"Oracle tick {idx} has invalid recovery review provenance")
        review_ids.add(review_id)
        by_observation[observation_id].append((reviewer, digest))

    for observation_id, observation_reviews in by_observation.items():
        if (
            len(observation_reviews) != 2
            or len({reviewer for reviewer, _ in observation_reviews}) != 2
            or len({digest for _, digest in observation_reviews}) != 1
        ):
            raise ValueError(
                f"Oracle tick {idx} observation {observation_id} lacks two matching independent reviews"
            )


def verify_oracle_bundle(
    bundle: dict,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
) -> dict:
    record = bundle.get("record")
    if not isinstance(record, dict):
        raise ValueError("Missing oracle bundle record")
    if record.get("format") != "computecredit-oracle-index/1":
        raise ValueError("Unsupported oracle bundle format")

    expected = sha256(canonical(record)).hexdigest()
    if bundle.get("sha256") != expected:
        raise ValueError("Oracle bundle digest mismatch")

    ticks = record.get("ticks", [])
    if not isinstance(ticks, list):
        raise ValueError("Invalid oracle ticks list")
    if record.get("tick_count") != len(ticks):
        raise ValueError("Oracle tick count does not match the record")
    for idx, tick in enumerate(ticks):
        if not isinstance(tick, dict):
            raise ValueError(f"Invalid oracle tick {idx}")
        if "synthetic" in tick and not isinstance(tick["synthetic"], bool):
            raise ValueError(f"Oracle tick {idx} has an invalid synthetic status")
        if tick.get("synthetic") is False and "source_observation_ids" not in tick:
            raise ValueError(
                f"Oracle tick {idx} claims observed data without reviewed source observations"
            )
        _validate_recovery_provenance(tick, idx)
        if not tick.get("locked"):
            raise ValueError(f"Oracle tick {idx} is not first-print locked")
        value = tick.get("value")
        volume = tick.get("volume")
        participants = tick.get("participants")
        max_share = tick.get("max_share_pct")
        if (
            not _finite_number(value)
            or value <= 0
            or not _finite_number(volume)
            or volume < 100
            or not isinstance(participants, int)
            or isinstance(participants, bool)
            or participants < 10
            or not _finite_number(max_share)
            or max_share <= 0
            or max_share > 10.0001
        ):
            raise ValueError(
                f"Oracle tick {idx} has invalid value, volume, participant count, or contributor share"
            )

    attestation = bundle.get("attestation")
    if not isinstance(attestation, dict):
        raise ValueError("Missing Ed25519 attestation on oracle bundle")
    att_result = verify_attestation(
        expected,
        attestation,
        trusted_pubkeys=trusted_pubkeys,
        trust_bundle=trust_bundle,
    )
    statuses = [tick.get("synthetic") for tick in ticks]
    observed_source_ticks = [
        tick
        for tick in ticks
        if tick.get("synthetic") is False and "source_observation_ids" in tick
    ]
    if not observed_source_ticks:
        permission_status = "NOT_APPLICABLE"
    elif all(
        tick.get("permission_status") == "REVIEWED_PERMISSION_CLAIM"
        for tick in observed_source_ticks
    ):
        permission_status = "REVIEWED_PERMISSION_CLAIM"
    else:
        permission_status = "UNVERIFIED_LEGACY_PERMISSION"
    if not observed_source_ticks:
        credit_decision_use_status = "NOT_APPLICABLE"
    elif all(
        tick.get("credit_decision_use_status") == "DECLARED_FOR_ALL_SOURCES"
        for tick in observed_source_ticks
    ):
        credit_decision_use_status = "DECLARED_FOR_ALL_SOURCES"
    else:
        credit_decision_use_status = "NOT_ESTABLISHED_LEGACY_PERMISSION"
    if not observed_source_ticks:
        anonymize_use_status = "NOT_APPLICABLE"
    elif all(
        tick.get("anonymize_use_status") == "DECLARED_FOR_ALL_SOURCES"
        for tick in observed_source_ticks
    ):
        anonymize_use_status = "DECLARED_FOR_ALL_SOURCES"
    else:
        anonymize_use_status = "NOT_ESTABLISHED_LEGACY_PERMISSION"
    if not observed_source_ticks:
        permission_attestation_status = "NOT_APPLICABLE"
    elif all(
        tick.get("permission_attestation_status") == "VERIFIED_FOR_ALL_SOURCES"
        for tick in observed_source_ticks
    ):
        permission_attestation_status = "VERIFIED_FOR_ALL_SOURCES"
    else:
        permission_attestation_status = "NOT_ESTABLISHED_LEGACY_PERMISSION"
    if not ticks:
        data_status = "NO_TICKS"
    elif any(status is None for status in statuses):
        data_status = "UNCLASSIFIED_LEGACY_DATA"
    elif all(status is True for status in statuses):
        data_status = "SYNTHETIC_SCENARIO"
    elif all(status is False for status in statuses) and record.get("family") == "rental_dscr" and all(
        tick.get("source_observation_ids") for tick in ticks
    ):
        data_status = "REVIEWED_RENTAL_OBSERVATIONS"
    elif all(status is False for status in statuses) and all(
        tick.get("source_observation_ids") for tick in ticks
    ):
        data_status = "REVIEWED_RECOVERY_OBSERVATIONS"
    elif all(status is False for status in statuses):
        data_status = "UNVERIFIED_OBSERVED_DATA"
    else:
        data_status = "MIXED_DATA"
    return {
        "family": record["family"],
        "sku": record["sku"],
        "tick_count": len(ticks),
        "data_status": data_status,
        "permission_status": permission_status,
        "credit_decision_use_status": credit_decision_use_status,
        "anonymize_use_status": anonymize_use_status,
        "permission_attestation_status": permission_attestation_status,
        "sha256": expected,
        "attestation": att_result,
    }


def verify_recovery_witness(
    bundle: dict,
    witness: dict,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
    permission_artifacts: dict[str, object] | None = None,
    sale_artifacts: dict[str, object] | None = None,
    require_source_artifacts: bool = True,
    permission_trust_bundle: dict | None = None,
    permission_trust_bundle_sha256: str | None = None,
) -> dict:
    """Recompute a private recovery print witness against its signed public bundle."""
    verified_bundle = verify_oracle_bundle(
        bundle,
        trusted_pubkeys=trusted_pubkeys,
        trust_bundle=trust_bundle,
    )
    if not isinstance(witness, dict) or witness.get("format") not in {
        "computecredit-recovery-witness/1",
        "computecredit-recovery-witness/2",
    }:
        raise ValueError("Unsupported recovery witness format")
    signed_reviews = witness["format"] == "computecredit-recovery-witness/2"
    if signed_reviews and trust_bundle is None:
        raise ValueError(
            "A pinned signing trust bundle is required for signed recovery reviews"
        )
    if bool(permission_trust_bundle) != bool(permission_trust_bundle_sha256):
        raise ValueError("Oracle permission trust bundle and SHA-256 must be supplied together")
    record = bundle["record"]
    if witness.get("family") != "resale_ltv" or witness.get("sku") != record.get("sku"):
        raise ValueError("Recovery witness does not match the signed index")
    source_ids = witness.get("source_observation_ids")
    reconciliation = witness.get("reconciliation")
    if (
        not isinstance(source_ids, list)
        or not source_ids
        or any(not isinstance(item, str) for item in source_ids)
        or len(set(source_ids)) != len(source_ids)
    ):
        raise ValueError("Invalid recovery witness observation list")
    matching_ticks = [
        tick
        for tick in record["ticks"]
        if tick.get("day") == witness.get("day")
        and tick.get("source_observation_ids") == source_ids
    ]
    if len(matching_ticks) != 1:
        raise ValueError("Recovery witness does not identify exactly one signed tick")
    if (
        not isinstance(reconciliation, dict)
        or reconciliation.get("format") != "computecredit-recovery-reconciliation/1"
    ):
        raise ValueError("Invalid recovery witness observation list")
    if (
        reconciliation_sha256(reconciliation)
        != matching_ticks[0].get("source_reconciliation_sha256")
    ):
        raise ValueError("Recovery reconciliation digest mismatch")
    observations = reconciliation.get("observations")
    dispositions = reconciliation.get("dispositions")
    if not isinstance(observations, list) or not isinstance(dispositions, list):
        raise ValueError("Invalid recovery reconciliation packet")
    by_id = {item.get("id"): item for item in observations if isinstance(item, dict)}
    if len(by_id) != len(observations) or not set(source_ids).issubset(by_id):
        raise ValueError("Recovery witness observation records are incomplete or duplicated")
    tick = matching_ticks[0]
    if witness.get("tick_sha256") != sha256(canonical(tick)).hexdigest():
        raise ValueError("Recovery witness tick digest mismatch")
    if tick.get("synthetic") is not False:
        raise ValueError("Recovery witness can verify only real-evidence prints")
    permission_status = tick.get(
        "permission_status", "UNVERIFIED_LEGACY_PERMISSION"
    )
    if permission_status not in (
        "REVIEWED_PERMISSION_CLAIM",
        "UNVERIFIED_LEGACY_PERMISSION",
    ):
        raise ValueError("Recovery witness has an invalid permission status")

    disposition_by_id = {
        item.get("id"): item for item in dispositions if isinstance(item, dict)
    }
    if len(disposition_by_id) != len(dispositions):
        raise ValueError("Recovery witness contains duplicate dispositions")
    by_disposition = {}
    for observation in observations:
        if not isinstance(observation, dict):
            raise ValueError("Invalid recovery witness observation")
        if observation.get("id") not in by_id:
            raise ValueError("Recovery witness observation ID is missing")
        disposition_id = observation.get("disposition_id")
        by_disposition.setdefault(disposition_id, []).append(observation)
    for disposition_id, linked in by_disposition.items():
        disposition = disposition_by_id.get(disposition_id)
        disposition_data = (
            disposition.get("data")
            if isinstance(disposition, dict)
            and isinstance(disposition.get("data"), dict)
            else {}
        )
        command = disposition_data.get("command", {})
        command_proceeds = command.get("proceeds_cents")
        linked_proceeds = [item.get("proceeds_cents") for item in linked]
        serials = [
            serial
            for observation in linked
            for serial in observation.get("serials", [])
        ]
        if (
            not is_real_recovery_disposition(disposition)
            or not isinstance(command.get("serials"), list)
            or not isinstance(command_proceeds, int)
            or isinstance(command_proceeds, bool)
            or not 0 < command_proceeds <= _MAX_CENTS
            or any(
                not isinstance(amount, int)
                or isinstance(amount, bool)
                or not 0 < amount <= _MAX_CENTS
                for amount in linked_proceeds
            )
            or len(command["serials"]) != len(set(command["serials"]))
            or len(serials) != len(set(serials))
            or set(serials) != set(command["serials"])
            or sum(linked_proceeds) != command_proceeds
        ):
            raise ValueError(
                f"Recovery witness disposition {disposition_id} is not real or does not reconcile"
            )
    if set(disposition_by_id) != set(by_disposition):
        raise ValueError("Recovery witness includes unrelated dispositions")

    selected = [by_id[observation_id] for observation_id in source_ids]
    permission_artifact_checks = check_permission_artifacts(
        selected, permission_artifacts
    )
    sale_evidence_artifact_checks = check_sale_evidence_artifacts(
        selected, sale_artifacts
    )
    source_artifacts_matched = (
        permission_status == "REVIEWED_PERMISSION_CLAIM"
        and len(permission_artifact_checks) == len(selected)
        and len(sale_evidence_artifact_checks) == len(selected)
        and all(
            item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for item in [*permission_artifact_checks, *sale_evidence_artifact_checks]
        )
    )
    if require_source_artifacts and not source_artifacts_matched:
        raise ValueError(
            "Required permission and sale source artifacts must all be supplied and digest-matched"
        )
    sale_day = date.fromisoformat(witness["day"])
    participants = set()
    days = set()
    groups = {}
    all_costs_reconciled = True
    credit_decision_use_declared = permission_status == "REVIEWED_PERMISSION_CLAIM"
    anonymize_use_declared = permission_status == "REVIEWED_PERMISSION_CLAIM"
    permission_attestations_verified = permission_status == "REVIEWED_PERMISSION_CLAIM"
    for observation in selected:
        data = observation.get("data", {})
        evidence_input = data.get("input", {})
        permission = evidence_input.get("permission_evidence")
        serials = observation.get("serials")
        input_serials = evidence_input.get("serials")
        observation_day = date.fromisoformat(observation["sale_day"])
        if (
            observation.get("synthetic") is not False
            or observation.get("sku") != witness["sku"]
            or not sale_day - timedelta(days=2) <= observation_day <= sale_day
            or not observation_evidence_metadata_matches(data, evidence_input)
            or not isinstance(serials, list)
            or not serials
            or any(not isinstance(serial, str) or not serial for serial in serials)
            or len(serials) != len(set(serials))
            or not isinstance(input_serials, list)
            or any(not isinstance(serial, str) or not serial for serial in input_serials)
            or len(input_serials) != len(set(input_serials))
        ):
            raise ValueError("Recovery witness contains an ineligible sale observation")
        if permission_status == "REVIEWED_PERMISSION_CLAIM":
            if (
                data.get("permission_status") != "REPORTED_PERMISSION_CLAIM"
                or not isinstance(permission, dict)
                or not isinstance(permission.get("grantor"), str)
                or not permission["grantor"]
                or not isinstance(permission.get("permission_reference"), str)
                or not permission["permission_reference"]
                or not isinstance(permission.get("permission_sha256"), str)
                or not _SHA256.fullmatch(permission["permission_sha256"])
                or not isinstance(permission.get("covers_evidence_sha256"), str)
                or not _SHA256.fullmatch(permission["covers_evidence_sha256"])
                or permission["covers_evidence_sha256"]
                != data.get("evidence_sha256")
                or not isinstance(permission.get("allowed_uses"), list)
                or not {"retain", "index"}.issubset(permission["allowed_uses"])
                or len(set(permission["allowed_uses"]))
                != len(permission["allowed_uses"])
                or not set(permission["allowed_uses"]).issubset(
                    {"retain", "anonymize", "index", "credit_decision"}
                )
                or not isinstance(permission.get("effective_on"), str)
                or not isinstance(permission.get("expires_on"), str)
            ):
                raise ValueError("Recovery witness lacks structured permission evidence")
            if "credit_decision" not in permission["allowed_uses"]:
                credit_decision_use_declared = False
            if "anonymize" not in permission["allowed_uses"]:
                anonymize_use_declared = False
            attestation = permission.get("attestation")
            if attestation is None:
                permission_attestations_verified = False
            elif permission_trust_bundle is None:
                permission_attestations_verified = False
            else:
                from packages.oracle.permission import verify_permission_attestation

                try:
                    verified_permission = verify_permission_attestation(
                        permission,
                        permission_trust_bundle,
                        expected_bundle_sha256=permission_trust_bundle_sha256,
                    )
                except ValueError as exc:
                    raise ValueError("Recovery witness oracle permission signature is invalid") from exc
                saved_verification = data.get("permission_attestation_verification")
                if not isinstance(saved_verification, dict) or any(
                    saved_verification.get(field) != verified_permission[field]
                    for field in ("key_id", "statement_sha256")
                ):
                    raise ValueError("Recovery witness permission verification record differs")
                if not isinstance(saved_verification.get("trust_bundle_sha256"), str) or not _SHA256.fullmatch(
                    saved_verification["trust_bundle_sha256"]
                ):
                    raise ValueError("Recovery witness permission verification record differs")
            effective_on = date.fromisoformat(permission["effective_on"])
            expires_on = date.fromisoformat(permission["expires_on"])
            if not permission_covers_recovery_window(
                effective_on,
                expires_on,
                observation_day,
                sale_day,
            ):
                raise ValueError(
                    "Recovery witness permission did not cover the sale and print dates"
                )
        participant = observation.get("participant")
        quantity = observation.get("quantity")
        proceeds_cents = observation.get("proceeds_cents")
        unit_proceeds_cents = evidence_input.get("unit_proceeds_cents")
        unit_gross_proceeds_cents = evidence_input.get("unit_gross_proceeds_cents")
        unit_costs_cents = evidence_input.get("unit_costs_cents")
        if unit_gross_proceeds_cents is None and unit_costs_cents is None:
            all_costs_reconciled = False
            if permission_status == "REVIEWED_PERMISSION_CLAIM":
                raise ValueError(
                    "Recovery witness is missing gross proceeds and transaction costs"
                )
        elif (
            not isinstance(unit_proceeds_cents, int)
            or isinstance(unit_proceeds_cents, bool)
            or not 0 < unit_proceeds_cents <= _MAX_CENTS
            or not isinstance(unit_gross_proceeds_cents, int)
            or isinstance(unit_gross_proceeds_cents, bool)
            or not 0 < unit_gross_proceeds_cents <= _MAX_CENTS
            or not isinstance(unit_costs_cents, int)
            or isinstance(unit_costs_cents, bool)
            or not 0 <= unit_costs_cents <= _MAX_CENTS
            or unit_gross_proceeds_cents - unit_costs_cents != unit_proceeds_cents
        ):
            raise ValueError(
                "Recovery witness net proceeds do not equal gross proceeds less costs"
            )
        if (
            not isinstance(participant, str)
            or not participant
            or participant in participants
            or not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or not 0 < quantity <= 10000
            or not isinstance(proceeds_cents, int)
            or isinstance(proceeds_cents, bool)
            or not 0 < proceeds_cents <= _MAX_CENTS
            or not isinstance(unit_proceeds_cents, int)
            or isinstance(unit_proceeds_cents, bool)
            or not 0 < unit_proceeds_cents <= _MAX_CENTS
            or quantity != len(serials)
            or set(serials) != set(input_serials)
            or evidence_input.get("sku") != observation.get("sku")
            or evidence_input.get("participant") != participant
            or evidence_input.get("sale_day") != observation.get("sale_day")
            or unit_proceeds_cents * quantity != proceeds_cents
        ):
            raise ValueError("Recovery witness contains invalid or duplicate participant data")
        participants.add(participant)
        days.add(observation_day)
        volume = Decimal(quantity)
        proceeds = Decimal(proceeds_cents) / Decimal(100)
        groups[participant] = [volume, proceeds]
    total_volume = sum(volume for volume, _ in groups.values())
    if len(groups) < 10 or total_volume < 100 or len(days) < 2:
        raise ValueError("Recovery witness does not meet oracle liquidity rules")

    remaining = dict(groups)
    weights = {}
    budget = Decimal(1)
    cap = Decimal("0.1")
    while remaining:
        volume = sum(item[0] for item in remaining.values())
        overweight = [
            participant
            for participant, (participant_volume, _) in remaining.items()
            if budget * participant_volume > cap * volume
        ]
        if not overweight:
            weights.update(
                {
                    participant: budget * participant_volume / volume
                    for participant, (participant_volume, _) in remaining.items()
                }
            )
            break
        for participant in overweight:
            weights[participant] = cap
            budget -= cap
            del remaining[participant]
    value = sum(
        weights[participant] * proceeds / volume
        for participant, (volume, proceeds) in groups.items()
    )
    max_share_pct = max(weights.values()) * Decimal(100)
    tolerance = Decimal("0.0000001")
    if (
        abs(Decimal(str(tick.get("value"))) - value) > tolerance
        or abs(Decimal(str(tick.get("volume"))) - total_volume) > tolerance
        or tick.get("participants") != len(groups)
        or abs(Decimal(str(tick.get("max_share_pct"))) - max_share_pct) > tolerance
    ):
        raise ValueError("Recovery witness calculation does not match the signed tick")

    reviews = witness.get("reviews")
    if not isinstance(reviews, list):
        raise ValueError("Recovery witness is missing source reviews")
    review_refs = []
    by_observation = {observation_id: [] for observation_id in source_ids}
    missing_submitter_identity = False
    for review in reviews:
        if not isinstance(review, dict) or review.get("observation_id") not in by_observation:
            raise ValueError("Recovery witness contains an unrelated review")
        reviewer = review.get("reviewer")
        decision = review.get("decision")
        data = review.get("data", {})
        observation_id = review["observation_id"]
        observation_data = by_id[observation_id].get("data", {})
        recorded_by = observation_data.get("recorded_by")
        if recorded_by is None:
            missing_submitter_identity = True
        elif not isinstance(recorded_by, str) or not recorded_by:
            raise ValueError("Recovery observation submitter identity is invalid")
        elif recorded_by == reviewer:
            raise ValueError("Recovery observation submitter reviewed their own observation")
        packet_sha256 = observation_packet_sha256(by_id[observation_id])
        if (
            not isinstance(reviewer, str)
            or not reviewer
            or decision != "accept"
            or data.get("reviewer") != reviewer
            or data.get("decision") != decision
            or data.get("observation_sha256") != packet_sha256
        ):
            raise ValueError("Recovery witness review does not match its observation")
        statement_fields = {
            "review_id": review.get("id"),
            "observation_id": observation_id,
            "reviewer": reviewer,
            "decision": decision,
            "evidence_reference": data.get("evidence_reference"),
            "observation_sha256": packet_sha256,
        }
        review_digest = recovery_review_statement_sha256(**statement_fields)
        attestation = data.get("attestation")
        signer_subject_hash = (
            attestation.get("signer_subject_hash")
            if isinstance(attestation, dict)
            else None
        )
        if signed_reviews:
            if (
                data.get("statement_sha256") != review_digest
                or not isinstance(attestation, dict)
                or attestation.get("signer_role") != "credit_officer"
                or signer_subject_hash != sha256(reviewer.encode("utf-8")).hexdigest()
            ):
                raise ValueError("Recovery witness review signature binding is invalid")
            try:
                verify_attestation(
                    review_digest,
                    attestation,
                    trusted_pubkeys=trusted_pubkeys,
                    trust_bundle=trust_bundle,
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("Recovery witness review signature is invalid") from exc
        elif attestation is not None:
            # A v1 packet must not smuggle unsigned-format review data past the v2 path.
            raise ValueError("Legacy recovery witness contains signed review claims")
        by_observation[observation_id].append(
            (
                review["id"],
                reviewer,
                packet_sha256,
                data.get("evidence_reference"),
                signer_subject_hash,
            )
        )
        review_refs.append(
            {
                "observation_id": observation_id,
                "review_id": review["id"],
                "reviewer": reviewer,
                "decision": decision,
                "observation_sha256": packet_sha256,
                "evidence_reference": data.get("evidence_reference"),
                **(
                    {
                        "statement_sha256": review_digest,
                        "attestation": attestation,
                    }
                    if signed_reviews
                    else {}
                ),
            }
        )
    for observation_id, observation_reviews in by_observation.items():
        if (
            len(observation_reviews) != 2
            or len({item[1] for item in observation_reviews}) != 2
            or (signed_reviews and len({item[4] for item in observation_reviews}) != 2)
        ):
            raise ValueError(f"Recovery witness observation {observation_id} lacks independent reviews")
    review_refs.sort(key=lambda item: (item["observation_id"], item["reviewer"]))
    if review_refs != tick.get("source_reviews"):
        raise ValueError("Recovery witness reviews do not match the signed tick")

    credit_decision_use_declared = credit_decision_use_declared and (
        verified_bundle.get("credit_decision_use_status")
        == "DECLARED_FOR_ALL_SOURCES"
    )
    anonymize_use_declared = anonymize_use_declared and (
        verified_bundle.get("anonymize_use_status") == "DECLARED_FOR_ALL_SOURCES"
    )
    tick_attestation_status = verified_bundle.get("permission_attestation_status")
    if tick_attestation_status == "VERIFIED_FOR_ALL_SOURCES":
        if permission_trust_bundle is None:
            raise ValueError("A pinned oracle permission trust bundle is required")
        if permission_trust_bundle_sha256 != tick.get("permission_trust_bundle_sha256"):
            raise ValueError("Oracle permission trust bundle does not match the signed print")
    permission_attestations_verified = permission_attestations_verified and (
        permission_trust_bundle is not None
        and tick_attestation_status == "VERIFIED_FOR_ALL_SOURCES"
        and permission_trust_bundle_sha256 == tick.get("permission_trust_bundle_sha256")
    )
    result = {
        **verified_bundle,
        "recovery_witness_verified": True,
        "permission_status": permission_status,
        "credit_decision_use_status": (
            "DECLARED_FOR_ALL_SOURCES"
            if credit_decision_use_declared
            else "NOT_ESTABLISHED_LEGACY_PERMISSION"
        ),
        "anonymize_use_status": (
            "DECLARED_FOR_ALL_SOURCES"
            if anonymize_use_declared
            else "NOT_ESTABLISHED_LEGACY_PERMISSION"
        ),
        "permission_attestation_status": (
            "VERIFIED_FOR_ALL_SOURCES"
            if permission_attestations_verified
            else "NOT_ESTABLISHED_LEGACY_PERMISSION"
        ),
        "proceeds_cost_status": (
            "GROSS_COSTS_RECONCILED"
            if all_costs_reconciled
            else "LEGACY_NET_ONLY"
        ),
        "reviewer_separation_status": (
            "REVIEWER_DISTINCT_FROM_SUBMITTER"
            if not missing_submitter_identity
            else "UNVERIFIED_LEGACY_SUBMITTER_IDENTITY"
        ),
        "review_signature_status": (
            "TWO_DISTINCT_SUBJECT_BOUND_SIGNATURES_VERIFIED_PER_OBSERVATION"
            if signed_reviews
            else "UNSIGNED_LEGACY_REVIEW_CLAIMS"
        ),
        "day": witness["day"],
        "recomputed_value": float(value),
        "observation_count": len(source_ids),
        "source_artifact_bytes_status": (
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
            if source_artifacts_matched
            else "NOT_SUPPLIED_OR_INCOMPLETE"
        ),
    }
    if permission_artifact_checks:
        result["permission_artifact_checks"] = permission_artifact_checks
    if sale_evidence_artifact_checks:
        result["sale_evidence_artifact_checks"] = sale_evidence_artifact_checks
    return result
