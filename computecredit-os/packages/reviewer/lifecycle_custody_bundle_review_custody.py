"""Replay a lifecycle custody bundle review and its audit/retention envelope."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.api.draws import canonical
from packages.reviewer.lifecycle_custody_bundle_review import verify_review
from packages.reviewer.runtime_retention_bundle import evaluate as evaluate_runtime_retention
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.reviewer.verify import verify_signed_receipt_review_attestation

FORMAT = "computecredit-lifecycle-custody-bundle-review-custody/1"
REVIEW_ROUTE = "/api/v1/recovery/lifecycle-custody-bundle-reviews"
AUDIT_ACTION = "review_lifecycle_custody_bundle"
AUDIT_RESOURCE = "lifecycle_custody_bundle_review"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024


class EvidenceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1, max_length=500)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReviewCustody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["computecredit-lifecycle-custody-bundle-review-custody/1"]
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED"]
    bundle: EvidenceReference
    replay_report: EvidenceReference
    review_attestation: EvidenceReference
    reviewer_trust_bundle: EvidenceReference
    api_registration_claim: EvidenceReference
    api_signer_trust_bundle: EvidenceReference
    access_audit_export: EvidenceReference
    runtime_manifest: EvidenceReference
    retention_manifest: EvidenceReference
    retained_review_copy: EvidenceReference
    operator_reference: str = Field(min_length=1, max_length=160)
    reviewer_reference: str = Field(min_length=1, max_length=160)
    decision: Literal["confirmed", "disputed"]
    access_request_id: str = Field(min_length=1, max_length=160)
    retention_copy_reference: str = Field(min_length=5, max_length=220)

    @model_validator(mode="after")
    def role_and_copy_bindings(self):
        if self.operator_reference == self.reviewer_reference:
            raise ValueError("Bundle operator and independent reviewer must differ")
        if not self.retention_copy_reference.startswith(("ref:", "synthetic:")):
            raise ValueError("Retention copy reference must use an opaque ref: or synthetic: identifier")
        if ".." in self.retention_copy_reference.split("/") or "\\" in self.retention_copy_reference:
            raise ValueError("Retention copy reference contains an unsafe path")
        if self.retained_review_copy.reference != self.retention_copy_reference:
            raise ValueError("Retained copy artifact must use the declared inventory reference")
        return self


def _read_artifacts(packet: ReviewCustody, values: list[str]) -> dict[str, bytes]:
    refs = [
        packet.bundle, packet.replay_report, packet.review_attestation,
        packet.reviewer_trust_bundle, packet.api_registration_claim,
        packet.api_signer_trust_bundle, packet.access_audit_export,
        packet.runtime_manifest, packet.retention_manifest, packet.retained_review_copy,
    ]
    expected = {ref.sha256 for ref in refs}
    supplied, total = {}, 0
    for item in values:
        digest, separator, path = item.partition("=")
        if not separator or not SHA256.fullmatch(digest) or not path or digest not in expected:
            raise ValueError("Review custody artifacts must be declared SHA256=PATH files")
        if digest in supplied:
            raise ValueError("Review custody artifact digest was supplied more than once")
        raw = Path(path).read_bytes()
        if len(raw) > MAX_MEMBER_BYTES:
            raise ValueError("Review custody artifact exceeds the per-file size limit")
        total += len(raw)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("Review custody artifacts exceed the total size limit")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Review custody artifact bytes differ from the declared digest")
        supplied[digest] = raw
    if expected != supplied.keys():
        raise ValueError(f"Review custody evidence bytes are missing: {len(expected - supplied.keys())} digest(s)")
    return supplied


def _verify_audit(raw: bytes, packet: ReviewCustody, claim: dict) -> dict:
    audit = strict_json_loads(raw.decode("utf-8"))
    if not isinstance(audit, dict) or not isinstance(audit.get("records"), list):
        raise ValueError("Access-audit export must contain a records array")
    matches = [row for row in audit["records"] if isinstance(row, dict) and row.get("request_id") == packet.access_request_id]
    if len(matches) != 1:
        raise ValueError("Access-audit export must contain exactly one matching request")
    row = matches[0]
    reviewer = packet.reviewer_reference
    if (
        row.get("principal") != reviewer or row.get("method") != "POST"
        or row.get("resource") != REVIEW_ROUTE or row.get("decision") != "ALLOW"
        or row.get("outcome_decision") != "ALLOW" or row.get("response_status") != 201
    ):
        raise ValueError("Access-audit attempt/outcome does not match the review registration")
    trace = row.get("outcome_trace") or {}
    if (
        trace.get("principal") != reviewer or trace.get("method") != "POST"
        or trace.get("resource") != REVIEW_ROUTE or trace.get("workspace_id") != row.get("workspace_id")
    ):
        raise ValueError("Access-audit outcome trace differs from the reviewer request")
    resource_id = f"{packet.bundle.sha256}:{packet.review_attestation.sha256}"
    links = [link for link in row.get("resource_links", []) if isinstance(link, dict) and (
        link.get("action") == AUDIT_ACTION and link.get("resource_type") == AUDIT_RESOURCE
        and link.get("resource_id") == resource_id and link.get("principal") == reviewer
        and link.get("workspace_id") == row.get("workspace_id")
    )]
    if len(links) != 1:
        raise ValueError("Access-audit export lacks the unique custody review resource link")
    try:
        attempted = datetime.fromisoformat(str(row["attempted_at"]).replace("Z", "+00:00"))
        completed = datetime.fromisoformat(str(row["completed_at"]).replace("Z", "+00:00"))
        linked = datetime.fromisoformat(str(links[0]["occurred_at"]).replace("Z", "+00:00"))
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Access-audit timestamps must be valid ISO date-times") from exc
    if any(value.tzinfo is None for value in (attempted, completed, linked)) or not attempted <= linked <= completed:
        raise ValueError("Access-audit link timestamp is outside its timezone-aware request interval")
    if claim.get("access_request_id") != packet.access_request_id:
        raise ValueError("API registration claim request ID differs from access-audit export")
    return {
        "status": "REVIEW_REQUEST_AND_RESOURCE_LINK_MATCHED",
        "request_id": packet.access_request_id,
        "reviewer_reference": reviewer,
        "resource_id": resource_id,
        "resource_link_count": 1,
    }


def _verify_retention(runtime_raw: bytes, retention_raw: bytes, retained: bytes, packet: ReviewCustody):
    runtime_text, retention_text = runtime_raw.decode("utf-8"), retention_raw.decode("utf-8")
    report = evaluate_runtime_retention(runtime_text, retention_text)
    runtime, retention = strict_json_loads(runtime_text), strict_json_loads(retention_text)
    expected_kind = "synthetic" if packet.evidence_classification == "SYNTHETIC_SCENARIO" else "institutional"
    if runtime.get("evidence_kind") != expected_kind or retention.get("evidence_kind") != expected_kind:
        raise ValueError("Custody classification differs from runtime/retention evidence kind")
    ref = packet.retention_copy_reference.removeprefix("ref:")
    copies = [copy for category in retention.get("classes", []) for copy in category.get("copies", []) if copy.get("inventory_ref") == ref]
    if len(copies) != 1:
        raise ValueError("Retention inventory must contain exactly one selected signed review copy")
    if copies[0].get("artifact_sha256") != packet.review_attestation.sha256:
        raise ValueError("Retention inventory digest differs from the signed review bytes")
    if hashlib.sha256(retained).hexdigest() != packet.review_attestation.sha256:
        raise ValueError("Retained review copy bytes differ from the signed attestation")
    return {
        "status": report.get("status"),
        "review_copy_reference": packet.retention_copy_reference,
        "review_copy_artifact_sha256": packet.review_attestation.sha256,
        "review_copy_bytes_match": True,
        "institutional_retention_performance": False,
    }


def verify(value: object, evidence_artifacts: list[str]) -> dict:
    packet = ReviewCustody.model_validate(value)
    files = _read_artifacts(packet, evidence_artifacts)
    api_claim = strict_json_loads(files[packet.api_registration_claim.sha256].decode("utf-8"))
    api_trust = strict_json_loads(files[packet.api_signer_trust_bundle.sha256].decode("utf-8"))
    api_status = verify_signed_receipt_review_attestation(
        api_claim, api_claim.get("workspace_id"), api_trust, REVIEW_ROUTE
    )
    with tempfile.TemporaryDirectory(prefix="cc-lifecycle-review-custody-") as directory:
        root = Path(directory)
        paths = {}
        for name, ref in (("bundle", packet.bundle), ("report", packet.replay_report), ("review", packet.review_attestation), ("trust", packet.reviewer_trust_bundle)):
            path = root / f"{name}.json"
            path.write_bytes(files[ref.sha256])
            paths[name] = path
        review_status = verify_review(
            paths["bundle"], paths["report"], paths["review"], paths["trust"], packet.reviewer_trust_bundle.sha256
        )
    if any(review_status.get(key) != value for key, value in {
        "decision": packet.decision,
        "reviewer_reference": packet.reviewer_reference,
        "operator_reference": packet.operator_reference,
    }.items()):
        raise ValueError("Signed offline review differs from custody packet roles or decision")
    expected_claim = {
        "status": "OFFLINE_CUSTODY_BUNDLE_REVIEW_REGISTERED",
        "bundle_sha256": packet.bundle.sha256,
        "replay_report_sha256": review_status["replay_report_sha256"],
        "manifest_sha256": review_status["manifest_sha256"],
        "custody_report_sha256": review_status["custody_report_sha256"],
        "review_attestation_sha256": packet.review_attestation.sha256,
        "reviewer_trust_bundle_sha256": packet.reviewer_trust_bundle.sha256,
        "operator_reference": packet.operator_reference,
        "reviewer_reference": packet.reviewer_reference,
        "verified_by": packet.reviewer_reference,
        "decision": packet.decision,
        "access_request_id": packet.access_request_id,
    }
    if any(api_claim.get(key) != expected for key, expected in expected_claim.items()):
        raise ValueError("Signed API registration claim differs from the offline review evidence")
    audit_status = _verify_audit(files[packet.access_audit_export.sha256], packet, api_claim)
    retention_status = _verify_retention(
        files[packet.runtime_manifest.sha256], files[packet.retention_manifest.sha256],
        files[packet.retained_review_copy.sha256], packet,
    )
    return {
        "format": FORMAT,
        "status": "LIFECYCLE_CUSTODY_BUNDLE_REVIEW_CUSTODY_VERIFIED",
        "evidence_classification": packet.evidence_classification,
        "offline_review": review_status,
        "api_registration_signature": api_status,
        "access_audit": audit_status,
        "retention": retention_status,
        "institutional_acceptance": False,
        "scope": "EXACT_BUNDLE_REPLAY_REVIEW_AUDIT_AND_DECLARED_RETAINED_BYTES_VERIFIED; HUMAN_IDENTITY_AUTHORITY_STORAGE_TRUTH_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("--artifact", action="append", default=[], metavar="SHA256=PATH")
    args = parser.parse_args(argv)
    try:
        value = strict_json_loads(args.packet.read_text(encoding="utf-8"))
        report = verify(value, args.artifact)
    except (OSError, UnicodeDecodeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        print(json.dumps({"format": FORMAT, "status": "INCOMPLETE", "error": str(exc)}, indent=2, sort_keys=True))
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
