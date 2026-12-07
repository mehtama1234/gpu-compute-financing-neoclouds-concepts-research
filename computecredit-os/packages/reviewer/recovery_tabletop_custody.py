"""Verify signed tabletop replay custody, access-audit, and retention links."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from apps.api.draws import canonical
from packages.reviewer.recovery_replay_review import load_record, verify_review
from packages.reviewer.recovery_tabletop import (
    EvidenceReference,
    verify_replay_record,
)
from packages.reviewer.runtime_retention_bundle import evaluate as evaluate_runtime_retention
from packages.reviewer.strict_json import loads as strict_json_loads

SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_ARTIFACT_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
AUDIT_ACTION = "review_recovery_tabletop"
AUDIT_RESOURCE_TYPE = "recovery_tabletop_replay_record"
AUDIT_RESOURCE_PATH = "/api/v1/recovery/tabletop-replay-reviews"


class TabletopReplayCustody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["computecredit-recovery-tabletop-custody/1"]
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED"]
    replay_record: EvidenceReference
    tabletop_packet: EvidenceReference
    supporting_artifacts: list[EvidenceReference] = Field(default_factory=list, max_length=500)
    review_attestation: EvidenceReference
    reviewer_trust_bundle: EvidenceReference
    api_registration_claim: EvidenceReference
    api_signer_trust_bundle: EvidenceReference
    access_audit_export: EvidenceReference
    runtime_manifest: EvidenceReference
    retention_manifest: EvidenceReference
    retained_replay_copy: EvidenceReference
    operator_reference: str = Field(min_length=1, max_length=160)
    reviewer_reference: str = Field(min_length=1, max_length=160)
    decision: Literal["confirmed", "disputed"]
    access_request_id: str = Field(min_length=1, max_length=160)
    retention_copy_reference: str = Field(min_length=1, max_length=220)

    @field_validator("retention_copy_reference")
    @classmethod
    def opaque_copy_reference(cls, value):
        if not value.startswith("ref:") or ".." in value.split("/") or "\\" in value:
            raise ValueError("Retention copy reference must be an opaque ref: identifier")
        return value

    @model_validator(mode="after")
    def reviewer_roles_and_copy(self):
        if self.operator_reference == self.reviewer_reference:
            raise ValueError("Replay operator and independent reviewer references must differ")
        if self.retained_replay_copy.reference != self.retention_copy_reference:
            raise ValueError("Retained copy artifact must use the declared inventory reference")
        return self


def _artifact_bytes(packet: TabletopReplayCustody, values: list[str]) -> dict[str, bytes]:
    refs = [
        packet.replay_record, packet.tabletop_packet, *packet.supporting_artifacts,
        packet.review_attestation, packet.reviewer_trust_bundle,
        packet.api_registration_claim, packet.api_signer_trust_bundle,
        packet.access_audit_export, packet.runtime_manifest, packet.retention_manifest,
        packet.retained_replay_copy,
    ]
    expected = {ref.sha256 for ref in refs}
    supplied = {}
    total = 0
    for value in values:
        digest, separator, path = value.partition("=")
        if not separator or not SHA256.fullmatch(digest) or not path:
            raise ValueError("Evidence artifacts must use SHA256=PATH")
        if digest not in expected:
            raise ValueError("Evidence artifact is not declared by the custody packet")
        if digest in supplied:
            raise ValueError("An evidence digest was supplied more than once")
        raw = Path(path).read_bytes()
        if len(raw) > MAX_ARTIFACT_BYTES:
            raise ValueError("An evidence artifact exceeds the 32 MiB per-file limit")
        total += len(raw)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("Evidence artifacts exceed the 256 MiB total limit")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Evidence artifact digest mismatch")
        supplied[digest] = raw
    missing = expected - supplied.keys()
    if missing:
        raise ValueError(f"Custody evidence bytes are missing: {len(missing)} digest(s)")
    return supplied


def _verify_access_audit(raw: bytes, packet: TabletopReplayCustody, record: dict) -> dict:
    audit = strict_json_loads(raw.decode("utf-8"))
    if not isinstance(audit, dict) or not isinstance(audit.get("records"), list):
        raise ValueError("Access-audit export must contain a records array")
    matches = [
        row for row in audit["records"]
        if isinstance(row, dict) and row.get("request_id") == packet.access_request_id
    ]
    if len(matches) != 1:
        observed = [
            row.get("request_id") for row in audit["records"] if isinstance(row, dict)
        ]
        raise ValueError(
            "Access-audit export must contain exactly one matching request "
            f"({packet.access_request_id}); observed {observed}"
        )
    row = matches[0]
    if (
        row.get("principal") != packet.reviewer_reference
        or row.get("method") != "POST"
        or row.get("resource") != AUDIT_RESOURCE_PATH
        or row.get("decision") != "ALLOW"
        or row.get("outcome_decision") != "ALLOW"
        or row.get("response_status") != 201
    ):
        raise ValueError("Access-audit attempt/outcome does not match the authorized review claim")
    trace = row.get("outcome_trace") or {}
    if (
        trace.get("principal") != packet.reviewer_reference
        or trace.get("method") != "POST"
        or trace.get("resource") != AUDIT_RESOURCE_PATH
        or trace.get("workspace_id") != row.get("workspace_id")
    ):
        raise ValueError("Access-audit outcome trace differs from the reviewer")
    review_sha256 = packet.review_attestation.sha256
    expected_resource_id = f"{record['record_sha256']}:{review_sha256}"
    links = [
        link for link in row.get("resource_links", [])
        if isinstance(link, dict)
        and link.get("action") == AUDIT_ACTION
        and link.get("resource_type") == AUDIT_RESOURCE_TYPE
        and link.get("resource_id") == expected_resource_id
        and link.get("principal") == packet.reviewer_reference
        and link.get("workspace_id") == row.get("workspace_id")
    ]
    if len(links) != 1:
        raise ValueError("Access-audit export lacks the unique tabletop replay resource link")
    try:
        attempted = datetime.fromisoformat(str(row["attempted_at"]).replace("Z", "+00:00"))
        completed = datetime.fromisoformat(str(row["completed_at"]).replace("Z", "+00:00"))
        linked = datetime.fromisoformat(str(links[0]["occurred_at"]).replace("Z", "+00:00"))
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Access-audit timestamps must be valid ISO date-times") from exc
    if any(stamp.tzinfo is None for stamp in (attempted, completed, linked)):
        raise ValueError("Access-audit timestamps must include a timezone")
    if not (attempted <= linked <= completed):
        raise ValueError("Access-audit resource link is outside the attempt/outcome interval")
    return {
        "status": "REVIEW_REQUEST_AND_RESOURCE_LINK_MATCHED",
        "request_id": packet.access_request_id,
        "reviewer_reference": packet.reviewer_reference,
        "record_sha256": record["record_sha256"],
        "resource_link_count": 1,
    }


def _verify_retention(raw_runtime: bytes, raw_retention: bytes, retained: bytes, packet, record) -> dict:
    runtime_text = raw_runtime.decode("utf-8")
    retention_text = raw_retention.decode("utf-8")
    report = evaluate_runtime_retention(runtime_text, retention_text)
    runtime = strict_json_loads(runtime_text)
    retention = strict_json_loads(retention_text)
    expected_kind = (
        "synthetic"
        if packet.evidence_classification == "SYNTHETIC_SCENARIO"
        else "institutional"
    )
    if runtime.get("evidence_kind") != expected_kind or retention.get("evidence_kind") != expected_kind:
        raise ValueError("Custody classification differs from runtime/retention evidence kind")
    inventory_ref = packet.retention_copy_reference.removeprefix("ref:")
    copies = [
        copy
        for category in retention.get("classes", [])
        for copy in category.get("copies", [])
        if copy.get("inventory_ref") == inventory_ref
    ]
    if len(copies) != 1:
        raise ValueError("Retention inventory must contain exactly one selected replay copy")
    record_file_sha256 = packet.replay_record.sha256
    if copies[0].get("artifact_sha256") != record_file_sha256:
        raise ValueError("Retention inventory digest differs from the signed replay record bytes")
    if hashlib.sha256(retained).hexdigest() != record_file_sha256:
        raise ValueError("Retained replay copy bytes differ from the signed replay record")
    if record.get("record_sha256") == "":
        raise ValueError("Replay record has no record digest")
    return {
        "status": report.get("status"),
        "replay_copy_reference": packet.retention_copy_reference,
        "replay_copy_artifact_sha256": record_file_sha256,
        "replay_copy_bytes_match": True,
        "institutional_retention_performance": False,
    }


def verify(value: object, evidence_artifacts: list[str]) -> dict:
    packet = TabletopReplayCustody.model_validate(value)
    supplied = _artifact_bytes(packet, evidence_artifacts)
    api_claim = strict_json_loads(
        supplied[packet.api_registration_claim.sha256].decode("utf-8")
    )
    api_trust = strict_json_loads(
        supplied[packet.api_signer_trust_bundle.sha256].decode("utf-8")
    )
    from packages.reviewer.verify import verify_signed_receipt_review_attestation

    api_signature_status = verify_signed_receipt_review_attestation(
        api_claim, api_claim.get("workspace_id"), api_trust,
        "/api/v1/recovery/tabletop-replay-reviews",
    )
    record_path_data = supplied[packet.replay_record.sha256]
    # Reuse the replay-review verifier's record schema and digest checks without writing evidence bytes.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="cc-tabletop-custody-") as directory:
        root = Path(directory)
        record_path = root / "replay-record.json"
        review_path = root / "review-attestation.json"
        trust_path = root / "reviewer-trust.json"
        record_path.write_bytes(record_path_data)
        review_path.write_bytes(supplied[packet.review_attestation.sha256])
        trust_path.write_bytes(supplied[packet.reviewer_trust_bundle.sha256])
        record, record_sha256 = load_record(record_path)
        review = verify_review(
            record_path, review_path, trust_path, packet.reviewer_trust_bundle.sha256
        )
        tabletop_packet_raw = supplied[packet.tabletop_packet.sha256]
        artifact_paths = []
        for digest in sorted({item.sha256 for item in packet.supporting_artifacts}):
            artifact_path = root / f"input-{digest}"
            artifact_path.write_bytes(supplied[digest])
            artifact_paths.append(f"{digest}={artifact_path}")
        replayed = verify_replay_record(record_path, tabletop_packet_raw, artifact_paths)
    if (
        replayed["replay_report_sha256"] != record["replay_report_sha256"]
        or replayed["record_sha256"] != record_sha256
    ):
        raise ValueError("Reproduced tabletop packet and evidence do not match the signed record")
    if (
        review["operator_reference"] != packet.operator_reference
        or review["reviewer_reference"] != packet.reviewer_reference
        or review["decision"] != packet.decision
        or record["operator_reference"] != packet.operator_reference
    ):
        raise ValueError("Signed replay review differs from custody roles or decision")
    expected_api_fields = {
        "status": "OFFLINE_TABLETOP_REVIEW_REGISTERED",
        "replay_record_sha256": record_sha256,
        "replay_report_sha256": record["replay_report_sha256"],
        "review_attestation_sha256": packet.review_attestation.sha256,
        "reviewer_trust_bundle_sha256": packet.reviewer_trust_bundle.sha256,
        "operator_reference": packet.operator_reference,
        "reviewer_reference": packet.reviewer_reference,
        "verified_by": packet.reviewer_reference,
        "decision": packet.decision,
        "access_request_id": packet.access_request_id,
    }
    if any(api_claim.get(key) != expected for key, expected in expected_api_fields.items()):
        raise ValueError("Signed API registration claim differs from custody evidence")
    audit = _verify_access_audit(
        supplied[packet.access_audit_export.sha256], packet, record
    )
    retention = _verify_retention(
        supplied[packet.runtime_manifest.sha256],
        supplied[packet.retention_manifest.sha256],
        supplied[packet.retained_replay_copy.sha256],
        packet,
        record,
    )
    return {
        "format": packet.format,
        "evidence_classification": packet.evidence_classification,
        "status": "TABLETOP_SIGNED_REVIEW_AUDIT_AND_RETENTION_LINKS_MATCHED",
        "record_sha256": record_sha256,
        "replay_report_sha256": record["replay_report_sha256"],
        "review_signature_status": "PINNED_REVIEWER_SIGNATURE_VERIFIED",
        "api_registration_signature_status": api_signature_status,
        "review_decision": review["decision"],
        "access_audit_verification": audit,
        "runtime_retention_verification": retention,
        "institutional_authority_verified": False,
        "institutional_acceptance": False,
        "scope": "SUPPLIED_RECORD_SIGNATURE_AUDIT_AND_RETENTION_LINKS_MATCHED; HUMAN_IDENTITY_SOURCE_AUTHORITY_AND_INSTITUTIONAL_PERFORMANCE_UNVERIFIED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="path to custody-envelope JSON")
    parser.add_argument("--evidence-artifact", action="append", default=[], metavar="SHA256=PATH")
    args = parser.parse_args(argv)
    try:
        raw = args.packet.read_bytes()
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("recovery tabletop custody packet exceeds 4 MiB")
        report = verify(strict_json_loads(raw.decode("utf-8")), args.evidence_artifact)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(json.dumps({"status": "INVALID", "error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
