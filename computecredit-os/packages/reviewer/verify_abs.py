"""Offline verifier for sealed computecredit-abs-trustee investor packages.

Without an independent trust bundle, the CLI reports structural integrity but
does not claim signer trust. Supply one with --trusted-public-keys to verify it.
"""

import hashlib
import argparse
import json
import sys
from pathlib import Path

from apps.api.abs_trustee import CASH_SOURCE_RECEIPT_STATUSES, verify_remittance_chain
from apps.api.draws import canonical
from apps.api.securitization import verify_abs_pool
from packages.servicing.convert_feed import file_sha256
from packages.reviewer.strict_json import loads as strict_json_loads


def check_cash_receipt_artifacts(pkg: dict, supplied_artifacts=None) -> list[dict]:
    supplied = supplied_artifacts or {}
    referenced = []
    for remit in pkg.get("record", {}).get("remittances", []):
        for source in remit.get("cash_sources") or []:
            digest = source.get("evidence_sha256")
            if isinstance(digest, str):
                referenced.append((remit.get("period_index"), source, digest))
    known_digests = {
        digest
        for _, _, digest in referenced
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
    }
    if set(supplied) - known_digests:
        raise ValueError("A supplied cash receipt is not referenced by this package")
    checks = []
    for period_index, source, digest in referenced:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            continue
        status = "CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            if file_sha256(supplied[digest]) != digest:
                raise ValueError("Cash receipt artifact digest differs")
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "period_index": period_index,
                "deal_id": source.get("deal_id"),
                "source_type": source.get("source_type"),
                "reference": source.get("reference"),
                "sha256": digest,
                "status": status,
                "scope": "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_VERIFIED",
            }
        )
    return checks


def verify_cash_allocation_witness(record: dict) -> dict:
    """Check signer-bound pseudonymous allocation commitments against this pool's sources.

    The witness is an exported database snapshot. Its signature binds the export, but
    completeness of the database query still depends on the exporter's controls.
    """
    witness = record.get("cash_allocation_witness")
    if not isinstance(witness, dict):
        raise ValueError("ABS v2 package is missing its cash allocation witness")
    core = {key: value for key, value in witness.items() if key != "sha256"}
    if witness.get("format") != "computecredit-abs-cash-allocation-witness/1":
        raise ValueError("Unknown ABS cash allocation witness format")
    if witness.get("sha256") != hashlib.sha256(canonical(core)).hexdigest():
        raise ValueError("ABS cash allocation witness digest differs")
    pool = record.get("pool") or {}
    scope = sorted(member["deal_id"] for member in pool.get("members", []))
    scope_set = set(scope)
    if witness.get("scope_deal_ids") != scope:
        raise ValueError("ABS cash allocation witness scope differs from pool membership")
    entries = witness.get("entries")
    if not isinstance(entries, list) or witness.get("entry_count") != len(entries):
        raise ValueError("ABS cash allocation witness entry count differs")
    by_source = {}
    for entry in entries:
        source_hash = entry.get("source_sha256") if isinstance(entry, dict) else None
        owner_hash = entry.get("owner_sha256") if isinstance(entry, dict) else None
        if not all(
            isinstance(value, str)
            and len(value) == 64
            and all(char in "0123456789abcdef" for char in value)
            for value in (source_hash, owner_hash)
        ):
            raise ValueError("Malformed ABS cash allocation witness entry")
        if source_hash in by_source:
            raise ValueError("Duplicate source in ABS cash allocation witness")
        by_source[source_hash] = owner_hash
    if entries != sorted(entries, key=lambda item: (item["source_sha256"], item["owner_sha256"])):
        raise ValueError("ABS cash allocation witness entries are not canonically ordered")

    pool_id = pool.get("id")
    own_sources = 0
    for remit in record.get("remittances", []):
        remit_id = remit.get("id")
        if not isinstance(remit_id, str) or not remit_id:
            raise ValueError("ABS v2 remittance is missing its allocation identity")
        for source in remit.get("cash_sources") or []:
            if source.get("deal_id") not in scope_set:
                raise ValueError("ABS cash source is outside the committed pool scope")
            identity = {
                "deal_id": source["deal_id"],
                "source_type": source["source_type"],
                "reference": source["reference"],
            }
            source_hash = hashlib.sha256(canonical(identity)).hexdigest()
            owner = {
                "pool_id": pool_id,
                "remittance_id": remit_id,
                "amount_cents": source["amount_cents"],
            }
            owner_hash = hashlib.sha256(canonical(owner)).hexdigest()
            if by_source.get(source_hash) != owner_hash:
                raise ValueError(
                    "ABS cash source is missing or misallocated in global witness "
                    f"(source={source_hash}, expected_owner={owner_hash}, "
                    f"witness_owner={by_source.get(source_hash)})"
                )
            own_sources += 1
    return {"entries_verified": len(entries), "pool_sources_verified": own_sources}


def cross_reconcile_cash_sources(
    abs_record: dict, facility_packages: list[dict]
) -> dict:
    """Match ABS cash sources to facility events by deal, reference, cents, digest, and status.

    This checks byte-integrity-protected internal links only. It does not establish
    who produced a record, whether a receipt settled, or whether a source was authorized.
    """
    facilities = {}
    for package in facility_packages:
        record = package["record"]
        deal_id = (record.get("facility") or {}).get("id")
        if not deal_id:
            deal_id = record.get("deal_id") or package.get("deal_id")
        if not isinstance(deal_id, str) or not deal_id:
            raise ValueError("Facility package is missing its deal ID")
        if deal_id in facilities:
            raise ValueError("Duplicate facility package supplied for cash linkage")
        facilities[deal_id] = record

    links = []
    used_targets = set()
    for remittance in abs_record.get("remittances", []):
        for source in remittance.get("cash_sources") or []:
            deal_id = source.get("deal_id")
            source_type = source.get("source_type")
            if source_type not in {
                "servicing_repay",
                "recovery_proceeds",
                "rvi_payout",
            }:
                status = "SOURCE_TYPE_NOT_LINKED"
                match = None
            elif deal_id not in facilities:
                status = "FACILITY_PACKAGE_NOT_SUPPLIED"
                match = None
            else:
                reference_field, target_amount, target_records = {
                    "servicing_repay": (
                        "posting_reference",
                        lambda item: item.get("amount_cents"),
                        [
                            event
                            for event in facilities[deal_id].get("servicing", [])
                            if event.get("action") == "repay"
                        ],
                    ),
                    "recovery_proceeds": (
                        "disposition_reference",
                        lambda item: (item.get("command") or {}).get("proceeds_cents"),
                        [
                            {
                                **case["disposition"],
                                "_receipt_evidence_sha256": next(
                                    (
                                        (event.get("receipt_review") or {}).get(
                                            "evidence_sha256"
                                        )
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                                "_receipt_status": next(
                                    (
                                        (event.get("receipt_review") or {}).get("status")
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                                "_receipt_reference": next(
                                    (
                                        (event.get("receipt_review") or {}).get(
                                            "receipt_reference"
                                        )
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                                "_receipt_review_count": sum(
                                    1
                                    for event in case.get("history", [])
                                    if event.get("action")
                                    == "recovery proceeds receipt reviewed"
                                ),
                                "_receipt_disposition_sha256": next(
                                    (
                                        (event.get("receipt_review") or {}).get(
                                            "disposition_source_sha256"
                                        )
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                            }
                            for case in facilities[deal_id].get("recovery", [])
                            if isinstance(case.get("disposition"), dict)
                        ],
                    ),
                    "rvi_payout": (
                        "remark_reference",
                        lambda item: (item.get("rvi_claim") or {}).get("rvi_payout_cents"),
                        facilities[deal_id].get("collateral_remarks", []),
                    ),
                }[source_type]
                source_reference = source.get(reference_field)
                if not isinstance(source_reference, str) or not source_reference:
                    status = "SOURCE_REFERENCE_MISSING"
                    match = None
                else:
                    matches = [
                        item for item in target_records
                        if (
                            ((item.get("command") or {}).get("reference"))
                            if source_type == "recovery_proceeds"
                            else item.get("reference")
                        ) == source_reference
                    ]
                    if not matches:
                        status = "NO_MATCHING_FACILITY_EVENT"
                        match = None
                    elif len(matches) > 1:
                        status = "AMBIGUOUS_FACILITY_EVENT"
                        match = None
                    else:
                        match = matches[0]
                        target = (deal_id, source_type, source_reference)
                        if target in used_targets:
                            status = "FACILITY_EVENT_LINK_REUSED"
                        else:
                            used_targets.add(target)
                            if source.get("amount_cents") != target_amount(match):
                                status = "EVENT_AMOUNT_MISMATCH"
                            else:
                                source_digest = source.get("evidence_sha256")
                                facility_digest = _facility_receipt_digest(
                                    source_type, match
                                )
                                if not _is_sha256(source_digest):
                                    status = "ABS_RECEIPT_DIGEST_MISSING"
                                elif not _is_sha256(facility_digest):
                                    status = "FACILITY_RECEIPT_DIGEST_MISSING"
                                elif source_digest != facility_digest:
                                    status = "RECEIPT_DIGEST_MISMATCH"
                                elif not _facility_receipt_status(source_type, match):
                                    status = "FACILITY_RECEIPT_STATUS_MISSING"
                                elif source.get("receipt_status") != _facility_receipt_status(
                                    source_type, match
                                ):
                                    status = "RECEIPT_STATUS_MISMATCH"
                                elif source.get("reference") != _facility_receipt_reference(
                                    source_type, match
                                ):
                                    status = "RECEIPT_REFERENCE_MISMATCH"
                                elif (
                                    source_type == "recovery_proceeds"
                                    and match.get("_receipt_review_count") != 1
                                ):
                                    status = "FACILITY_RECEIPT_REVIEW_COUNT_MISMATCH"
                                elif (
                                    source_type == "recovery_proceeds"
                                    and match.get("_receipt_disposition_sha256")
                                    != match.get("source_sha256")
                                ):
                                    status = "DISPOSITION_DIGEST_MISMATCH"
                                else:
                                    status = (
                                        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
                                    )
            links.append(
                {
                    "deal_id": deal_id,
                    "source_type": source.get("source_type"),
                    "receipt_reference": source.get("reference"),
                    "facility_event_reference": next(
                        (
                            source.get(field)
                            for field in (
                                "posting_reference",
                                "disposition_reference",
                                "remark_reference",
                            )
                            if source.get(field)
                        ),
                        None,
                    ),
                    "amount_cents": source.get("amount_cents"),
                    "evidence_sha256": source.get("evidence_sha256"),
                    "facility_evidence_sha256": (
                        _facility_receipt_digest(source_type, match)
                        if match is not None
                        else None
                    ),
                    "receipt_status": source.get("receipt_status"),
                    "facility_receipt_status": (
                        _facility_receipt_status(source_type, match)
                        if match is not None
                        else None
                    ),
                    "facility_event_cents": (
                        (
                            match.get("amount_cents")
                            if source_type == "servicing_repay"
                            else (match.get("command") or {}).get("proceeds_cents")
                            if source_type == "recovery_proceeds"
                            else (match.get("rvi_claim") or {}).get("rvi_payout_cents")
                        )
                        if match is not None
                        else None
                    ),
                    "status": status,
                }
            )
    counts = {}
    for link in links:
        counts[link["status"]] = counts.get(link["status"], 0) + 1
    return {
        "facility_packages_supplied": len(facility_packages),
        "cash_source_count": len(links),
        "status_counts": counts,
        "links": links,
        "scope": (
            "PACKAGE_INTEGRITY_AND_INTERNAL_REFERENCE/CENT/RECEIPT_DIGEST/STATUS_MATCHES_ONLY; "
            "SOURCE_AUTHORITY_SETTLEMENT_AND_CASH_CUSTODY_NOT_ESTABLISHED"
        ),
    }


def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value
    )


def _facility_receipt_digest(source_type: str, event: dict) -> str | None:
    if source_type == "servicing_repay":
        review = event.get("receipt_review") or {}
        receipt_evidence = event.get("receipt_evidence") or {}
        return (
            review.get("evidence_sha256")
            or event.get("receipt_source_sha256")
            or event.get("evidence_sha256")
            or receipt_evidence.get("artifact_sha256")
        )
    if source_type == "recovery_proceeds":
        return event.get("_receipt_evidence_sha256")
    if source_type == "rvi_payout":
        review = event.get("receipt_review") or {}
        claim = event.get("rvi_claim") or {}
        return (
            review.get("evidence_sha256")
            or claim.get("receipt_source_sha256")
            or claim.get("evidence_sha256")
        )
    return None


def _facility_receipt_reference(source_type: str, event: dict) -> str | None:
    if source_type == "recovery_proceeds":
        return event.get("_receipt_reference")
    if source_type == "servicing_repay":
        return (event.get("receipt_review") or {}).get("receipt_reference") or event.get(
            "receipt_reference"
        )
    if source_type == "rvi_payout":
        return (event.get("receipt_review") or {}).get("receipt_reference") or (
            event.get("rvi_claim") or {}
        ).get("receipt_reference")
    return None


def _facility_receipt_status(source_type: str, event: dict) -> str | None:
    if source_type == "servicing_repay":
        review = event.get("receipt_review") or {}
        if review.get("evidence_sha256"):
            return review.get("status")
        return event.get("receipt_status")
    if source_type == "recovery_proceeds":
        return event.get("_receipt_status")
    if source_type == "rvi_payout":
        review = event.get("receipt_review") or {}
        claim = event.get("rvi_claim") or {}
        if review.get("evidence_sha256"):
            return review.get("status")
        return claim.get("payment_status")
    return None


def verify_abs_package(
    pkg: dict,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
    require_quorum: bool = False,
    required_roles: set[str] | None = None,
    cash_receipt_artifacts: dict[str, object] | None = None,
    facility_packages: list[dict] | None = None,
    require_cash_receipt_artifacts: bool = True,
    facility_receipt_artifacts: dict[str, object] | None = None,
    require_facility_receipt_artifacts: bool = True,
    facility_recovery_receipt_artifacts: dict[str, object] | None = None,
    require_facility_recovery_receipt_artifacts: bool = True,
) -> dict:
    if (
        require_quorum or pkg.get("quorum_status") == "ATTESTED_FINAL"
    ) and trusted_pubkeys is None and trust_bundle is None:
        raise ValueError("Trusted public keys are required to verify signer quorum")
    record = pkg["record"]
    if pkg["sha256"] != hashlib.sha256(canonical(record)).hexdigest():
        raise ValueError("ABS investor package digest differs")
    package_format = record.get("format")
    if package_format not in {
        "computecredit-abs-trustee/1",
        "computecredit-abs-trustee/2",
    }:
        raise ValueError("Unknown ABS investor package format")
    allocation_witness = (
        verify_cash_allocation_witness(record)
        if package_format == "computecredit-abs-trustee/2"
        else None
    )

    pool_check = verify_abs_pool(record["pool"])
    seen_receipt_keys = set()
    receipt_status_counts = {}
    receipt_status_cents = {}
    collected_cash_cents = 0
    for remit in record["remittances"]:
        sources = remit.get("cash_sources")
        if (
            remit.get("collected_cash_cents", 0) > 0 or sources
        ) and remit.get("cash_source_binding_version") != 1:
            raise ValueError(
                f"Remittance period {remit['period_index']} has cash sources not bound by its hash chain"
            )
        if sources is not None:
            source_sum = 0
            for src in sources:
                key = (src["deal_id"], src["source_type"], src["reference"])
                if key in seen_receipt_keys:
                    raise ValueError(f"Duplicate cash receipt across periods: {key}")
                if src.get("receipt_status") not in CASH_SOURCE_RECEIPT_STATUSES.get(
                    src["source_type"], ()
                ):
                    raise ValueError(f"Cash receipt status is not admissible for source type: {key}")
                seen_receipt_keys.add(key)
                status = src["receipt_status"]
                receipt_status_counts[status] = receipt_status_counts.get(status, 0) + 1
                receipt_status_cents[status] = (
                    receipt_status_cents.get(status, 0) + src["amount_cents"]
                )
                source_sum += src["amount_cents"]
            if source_sum != remit["collected_cash_cents"]:
                raise ValueError(
                    f"Remittance period {remit['period_index']} collected cash differs from underlying facility receipts"
                )
        collected_cash_cents += remit["collected_cash_cents"]

    chain_check = verify_remittance_chain(record["pool"], record["remittances"])
    receipt_artifact_checks = check_cash_receipt_artifacts(
        pkg, cash_receipt_artifacts
    )
    cash_sources = [
        source
        for remit in record["remittances"]
        for source in (remit.get("cash_sources") or [])
    ]
    cash_artifact_bytes_matched = (
        len(receipt_artifact_checks) == len(cash_sources)
        and all(
            item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for item in receipt_artifact_checks
        )
    )
    if require_cash_receipt_artifacts and not cash_artifact_bytes_matched:
        raise ValueError(
            "Required cash receipt artifacts must all be supplied and digest-matched"
        )
    attestation_info = None
    verified_attestations = []
    quorum_info = None
    raw_attestations = pkg.get("attestations")
    if pkg.get("attestation") is not None or raw_attestations is not None:
        from apps.api.security.attestation import verify_attestation

        if pkg.get("attestation") is not None:
            attestation_info = verify_attestation(
                pkg["sha256"],
                pkg["attestation"],
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
            )
        if raw_attestations is not None:
            verified_attestations = [
                verify_attestation(
                    pkg["sha256"],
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

    integrity_verified = True
    signature_verified = bool(verified_attestations)
    trust_established = signature_verified and (
        trusted_pubkeys is not None or trust_bundle is not None
    )
    verification_complete = integrity_verified and trust_established

    if require_quorum or pkg.get("quorum_status") == "ATTESTED_FINAL":
        from apps.api.security.attestation import verify_quorum

        att_list = (
            raw_attestations
            if raw_attestations is not None
            else ([pkg["attestation"]] if pkg.get("attestation") is not None else [])
        )
        quorum_info = verify_quorum(
            pkg["sha256"],
            att_list,
            required_roles=required_roles,
            min_signers=2,
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
        )

    result = dict(
        verified=verification_complete,
        integrity_verified=integrity_verified,
        signature_verified=signature_verified,
        signer_trust_established=trust_established,
        trust_bundle_status=(
            "TRUST_BUNDLE_CHECKED" if trust_bundle is not None else None
        ),
        format=record["format"],
        cash_allocation_witness=allocation_witness,
        pool=pool_check["reference"],
        periods_verified=chain_check["periods_verified"],
        receipts_reconciled=len(seen_receipt_keys),
        receipt_status_counts=receipt_status_counts,
        receipt_status_cents=receipt_status_cents,
        collected_cash_cents=collected_cash_cents,
        cash_source_manifests_bound=chain_check["cash_source_manifests_bound"],
        legacy_unbound_source_manifests=chain_check[
            "legacy_unbound_source_manifests"
        ],
        final_balances=chain_check["final_balances"],
        chain_head_sha256=chain_check["chain_head_sha256"],
        attestation=attestation_info,
        attestations=verified_attestations,
        quorum_status=pkg.get("quorum_status"),
        quorum=quorum_info,
        cash_receipt_artifact_bytes_status=(
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
            if cash_sources and cash_artifact_bytes_matched
            else "NOT_SUPPLIED_OR_INCOMPLETE"
            if cash_sources
            else "NO_CASH_RECEIPT_ARTIFACTS_REQUIRED"
        ),
    )
    if receipt_artifact_checks:
        result["cash_receipt_artifact_checks"] = receipt_artifact_checks
    if facility_packages is None and facility_recovery_receipt_artifacts:
        raise ValueError(
            "Facility recovery receipt artifacts require included facility files"
        )
    if facility_packages is not None:
        from packages.reviewer.verify import (
            check_recovery_receipt_artifacts,
            referenced_servicing_receipt_artifact_digests,
            verify as verify_facility,
        )

        receipt_digests_by_facility = [
            referenced_servicing_receipt_artifact_digests(
                (facility_package.get("record") or {}).get("statements", []),
                (facility_package.get("record") or {}).get("servicing", []),
            )
            for facility_package in facility_packages
        ]
        referenced_facility_receipt_digests = set().union(
            *receipt_digests_by_facility
        )
        if set(facility_receipt_artifacts or {}) - referenced_facility_receipt_digests:
            raise ValueError(
                "A supplied facility receipt artifact is not referenced by the included facility files"
            )
        recovery_receipt_digests_by_facility = [
            {
                item["evidence_sha256"]
                for item in check_recovery_receipt_artifacts(
                    (facility_package.get("record") or {}).get("recovery", [])
                )
            }
            for facility_package in facility_packages
        ]
        referenced_facility_recovery_receipt_digests = set().union(
            *recovery_receipt_digests_by_facility
        )
        if set(facility_recovery_receipt_artifacts or {}) - referenced_facility_recovery_receipt_digests:
            raise ValueError(
                "A supplied facility recovery receipt artifact is not referenced by the included facility files"
            )
        facility_verifications = []
        for facility_package, referenced_digests, referenced_recovery_digests in zip(
            facility_packages,
            receipt_digests_by_facility,
            recovery_receipt_digests_by_facility,
            strict=True,
        ):
            facility_artifacts = {
                digest: artifact
                for digest, artifact in (facility_receipt_artifacts or {}).items()
                if digest in referenced_digests
            }
            facility_report = verify_facility(
                facility_package,
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
                servicing_receipt_artifacts=facility_artifacts,
                require_servicing_receipt_artifacts=(
                    require_facility_receipt_artifacts
                ),
                recovery_receipt_artifacts={
                    digest: artifact
                    for digest, artifact in (
                        facility_recovery_receipt_artifacts or {}
                    ).items()
                    if digest in referenced_recovery_digests
                },
                require_recovery_receipt_artifacts=(
                    require_facility_recovery_receipt_artifacts
                ),
            )
            facility_verifications.append(
                {
                    "deal_id": (
                        ((facility_package.get("record") or {}).get("facility") or {}).get(
                            "id"
                        )
                    ),
                    "receipt_artifact_bytes_status": facility_report.get(
                        "servicing_receipt_artifact_bytes_status"
                    ),
                    "receipt_artifact_checks": facility_report.get(
                        "statement_receipt_artifact_checks", []
                    ),
                    "servicing_receipt_review_signature_statuses": sorted(
                        {
                            posting["receipt_review_signature_status"]
                            for posting in facility_report.get(
                                "repayment_postings", []
                            )
                            if posting.get("receipt_review_signature_status")
                        }
                    ),
                    "recovery_receipt_artifact_bytes_status": facility_report.get(
                        "recovery_receipt_artifact_bytes_status"
                    ),
                    "recovery_receipt_artifact_checks": facility_report.get(
                        "recovery_receipt_artifact_checks", []
                    ),
                    "recovery_receipt_review_signature_statuses": sorted(
                        {
                            review.get("signature_status", "LEGACY_UNSIGNED_REVIEW")
                            for review in facility_report.get(
                                "recovery_proceeds_receipt_reviews", []
                            )
                        }
                    ),
                }
            )
        result["cross_component_cash_links"] = cross_reconcile_cash_sources(
            record, facility_packages
        )
        result["facility_package_verifications"] = facility_verifications
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify an ABS investor package")
    parser.add_argument("package", type=Path)
    parser.add_argument("--trust-bundle", type=Path)
    parser.add_argument("--trust-bundle-sha256")
    parser.add_argument(
        "--trusted-public-keys",
        type=Path,
        help="JSON trust bundle containing public_key_hex values from an independent source",
    )
    parser.add_argument(
        "--require-quorum",
        action="store_true",
        help="Require a trusted multi-signer quorum",
    )
    parser.add_argument(
        "--cash-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Compare private cash receipt bytes with receipt digests in the package; required by default when cash receipts are referenced",
    )
    parser.add_argument(
        "--allow-missing-cash-receipts",
        action="store_true",
        help="Inspection only: permit referenced receipt bytes to be absent",
    )
    parser.add_argument(
        "--facility-file",
        action="append",
        default=[],
        type=Path,
        help="Optionally include and verify facility exports for cross-component servicing, recovery, and RVI reference/cents checks; repeat as needed",
    )
    parser.add_argument(
        "--facility-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held receipt bytes referenced by included facility files; repeat as needed",
    )
    parser.add_argument(
        "--facility-recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held recovery proceeds receipt bytes referenced by included facility files; repeat as needed",
    )
    parser.add_argument(
        "--allow-missing-facility-receipts",
        action="store_true",
        help="Inspection only: permit receipt bytes referenced by facility files to be absent",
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
    trusted_pubkeys = None
    if args.trusted_public_keys:
        legacy_key_export = strict_json_loads(
            args.trusted_public_keys.read_text(encoding="utf-8")
        )
        keys = (
            legacy_key_export.get("keys", [])
            if isinstance(legacy_key_export, dict)
            else legacy_key_export
        )
        if not isinstance(keys, list) or not keys:
            raise ValueError("Trusted public key bundle must contain a nonempty keys list")
        trusted_pubkeys = {
            item if isinstance(item, str) else item["public_key_hex"] for item in keys
        }
    cash_receipt_artifacts = {}
    for value in args.cash_receipt:
        digest, separator, path = value.partition("=")
        if not separator or not path:
            parser.error("--cash-receipt must use SHA256=PATH")
        if digest in cash_receipt_artifacts:
            parser.error("Each cash-receipt digest may be supplied only once")
        cash_receipt_artifacts[digest] = Path(path)
    facility_receipt_artifacts = {}
    for value in args.facility_receipt:
        digest, separator, path = value.partition("=")
        if not separator or not path:
            parser.error("--facility-receipt must use SHA256=PATH")
        if digest in facility_receipt_artifacts:
            parser.error("Each facility-receipt digest may be supplied only once")
        facility_receipt_artifacts[digest] = Path(path)
    facility_recovery_receipt_artifacts = {}
    for value in args.facility_recovery_receipt:
        digest, separator, path = value.partition("=")
        if (
            not separator
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            or not path
        ):
            parser.error("--facility-recovery-receipt must use SHA256=PATH")
        if digest in facility_recovery_receipt_artifacts:
            parser.error("Each facility-recovery-receipt digest may be supplied only once")
        facility_recovery_receipt_artifacts[digest] = Path(path)
    facility_packages = [
        strict_json_loads(path.read_text(encoding="utf-8")) for path in args.facility_file
    ]
    if facility_recovery_receipt_artifacts and not facility_packages:
        parser.error("--facility-recovery-receipt requires --facility-file")
    try:
        result = verify_abs_package(
            strict_json_loads(args.package.read_text(encoding="utf-8")),
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
            require_quorum=args.require_quorum,
            cash_receipt_artifacts=cash_receipt_artifacts,
            facility_packages=facility_packages if args.facility_file else None,
            require_cash_receipt_artifacts=not args.allow_missing_cash_receipts,
            facility_receipt_artifacts=facility_receipt_artifacts,
            require_facility_receipt_artifacts=(
                not args.allow_missing_facility_receipts
            ),
            facility_recovery_receipt_artifacts=facility_recovery_receipt_artifacts,
            require_facility_recovery_receipt_artifacts=(
                not args.allow_missing_facility_receipts
            ),
        )
        if trust_bundle_digest:
            result["trust_bundle_sha256"] = trust_bundle_digest
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
