"""Validate structure of an offline recovery-tabletop evidence packet.

The verifier checks declared fields and byte digests only. It cannot authenticate
participants, permissions, evidence sources, or institutional acceptance.
"""

import argparse
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from packages.reviewer.strict_json import loads as strict_json_loads
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from apps.api.draws import canonical

FORMAT = "computecredit-recovery-tabletop/2"
LEGACY_FORMAT = "computecredit-recovery-tabletop/1"
REPLAY_CUSTODY_FORMAT = "computecredit-recovery-tabletop/3"
API_CUSTODY_FORMAT = "computecredit-recovery-tabletop/4"
CUSTODY_FORMATS = {REPLAY_CUSTODY_FORMAT, API_CUSTODY_FORMAT}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_EVIDENCE_BYTES = 32 * 1024 * 1024
MAX_EVIDENCE_TOTAL_BYTES = 256 * 1024 * 1024
REQUIRED_ROLES = {
    "lender_incident_lead",
    "site_representative",
    "collateral_agent",
    "backup_operator",
    "recorder",
}
REQUIRED_GATES = {
    "site_access",
    "power_continuity",
    "custody",
    "notice_and_cure",
    "sale_authority",
    "disposition",
    "cash_posting",
}
REPLAY_CUSTODY_ROLES = {
    "recovery_replay_operator",
    "independent_replay_reviewer",
    "evidence_custodian",
    "retention_reviewer",
}
REPLAY_CUSTODY_GATES = {
    "replay_intake",
    "independent_reproduction",
    "case_registration",
    "access_audit",
    "retention_disposition",
}


class EvidenceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1, max_length=500)
    sha256: str

    @field_validator("reference")
    @classmethod
    def opaque_reference(cls, value):
        if not (value.startswith("protected://") or value.startswith("ref:")):
            raise ValueError("evidence references must use protected:// or ref: identifiers")
        if ".." in value.split("/") or "\\" in value:
            raise ValueError("evidence references cannot contain filesystem paths")
        return value

    @field_validator("sha256")
    @classmethod
    def valid_sha256(cls, value):
        if not SHA256.fullmatch(value):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        return value


class Participant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    participant_id: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=80)
    authority_evidence: EvidenceReference


class Handoff(BaseModel):
    model_config = ConfigDict(extra="forbid")

    handoff_id: str = Field(min_length=1, max_length=100)
    gate: str | None = Field(default=None, min_length=1, max_length=80)
    occurred_at: datetime
    from_participant: str = Field(min_length=1, max_length=100)
    to_participant: str = Field(min_length=1, max_length=100)
    decision: str = Field(min_length=1, max_length=1000)
    acknowledged_at: datetime
    acknowledged_by: str = Field(min_length=1, max_length=100)
    evidence: list[EvidenceReference] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def ordered_acknowledgement(self):
        if self.occurred_at.tzinfo is None or self.acknowledged_at.tzinfo is None:
            raise ValueError("handoff timestamps must include a timezone")
        if self.acknowledged_at < self.occurred_at:
            raise ValueError("handoff acknowledgement precedes the handoff")
        if self.acknowledged_by != self.to_participant:
            raise ValueError("handoff must be acknowledged by its receiving participant")
        return self


class RecoveryGate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gate: str = Field(min_length=1, max_length=80)
    handoff_id: str | None = Field(default=None, max_length=100)
    outcome: Literal["CONFIRMED", "BLOCKED", "NOT_TESTED"]
    accountable_participant: str = Field(min_length=1, max_length=100)
    decided_at: datetime
    evidence: list[EvidenceReference] = Field(default_factory=list, max_length=20)
    blocker_id: str | None = Field(default=None, max_length=100)
    rationale: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def evidence_matches_outcome(self):
        if self.decided_at.tzinfo is None:
            raise ValueError("recovery gate decision time must include a timezone")
        if self.outcome == "CONFIRMED" and not self.evidence:
            raise ValueError("confirmed recovery gates require evidence references")
        if self.outcome == "BLOCKED" and not self.blocker_id:
            raise ValueError("blocked recovery gates require a blocker_id")
        return self


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    blocker_id: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=1000)
    owner_participant: str = Field(min_length=1, max_length=100)
    due_date: str = Field(min_length=10, max_length=10)
    status: Literal["OPEN", "CLOSED"]
    closure_evidence: EvidenceReference | None = None
    closed_by: str | None = Field(default=None, max_length=100)

    @field_validator("due_date")
    @classmethod
    def valid_due_date(cls, value):
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("due_date must be a real ISO date") from exc
        return value

    @model_validator(mode="after")
    def closed_findings_need_separate_evidence(self):
        if self.status == "CLOSED":
            if self.closure_evidence is None or not self.closed_by:
                raise ValueError("closed blockers require closure evidence and a reviewer")
            if self.closed_by == self.owner_participant:
                raise ValueError("blocker owner cannot independently verify its closure")
        return self


class ReplayCustody(BaseModel):
    """Hash references and accountable roles for the replay-to-retention handoff."""

    model_config = ConfigDict(extra="forbid")

    replay_record: EvidenceReference
    offline_review: EvidenceReference
    reviewer_trust_bundle: EvidenceReference
    facility_package: EvidenceReference
    facility_signer_trust_bundle: EvidenceReference
    access_audit_export: EvidenceReference
    runtime_manifest: EvidenceReference
    retention_manifest: EvidenceReference
    retention_copy_artifact: EvidenceReference
    api_registration_claim: EvidenceReference | None = None
    api_signer_trust_bundle: EvidenceReference | None = None
    api_access_audit_export: EvidenceReference | None = None
    api_access_request_id: str | None = Field(default=None, min_length=1, max_length=160)
    operator_reference: str = Field(min_length=1, max_length=160)
    reviewer_reference: str = Field(min_length=1, max_length=160)
    operator_participant_id: str = Field(min_length=1, max_length=100)
    reviewer_participant_id: str = Field(min_length=1, max_length=100)
    custodian_participant_id: str = Field(min_length=1, max_length=100)
    retention_reviewer_participant_id: str = Field(min_length=1, max_length=100)
    record_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    disposition_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    access_request_id: str = Field(min_length=1, max_length=160)
    retention_copy_reference: str = Field(min_length=1, max_length=220)
    decision: Literal["confirmed", "disputed"]

    @field_validator("retention_copy_reference")
    @classmethod
    def opaque_retention_reference(cls, value):
        if not value.startswith("ref:") or ".." in value.split("/") or "\\" in value:
            raise ValueError("retention copy reference must be an opaque ref: identifier")
        return value

    @model_validator(mode="after")
    def distinct_people_and_artifacts(self):
        if self.operator_reference == self.reviewer_reference:
            raise ValueError("replay operator and independent reviewer references must differ")
        if len({
            self.operator_participant_id,
            self.reviewer_participant_id,
            self.custodian_participant_id,
            self.retention_reviewer_participant_id,
        }) != 4:
            raise ValueError("replay operator, reviewer, custodian, and retention reviewer must be distinct participants")
        if self.retention_copy_artifact.reference != self.retention_copy_reference:
            raise ValueError("retained replay bytes must use the declared retention copy reference")
        if self.retention_copy_artifact.sha256 != self.replay_record.sha256:
            raise ValueError("retained replay bytes must match the replay record digest")
        api_fields = (
            self.api_registration_claim,
            self.api_signer_trust_bundle,
            self.api_access_audit_export,
            self.api_access_request_id,
        )
        if any(item is not None for item in api_fields) and not all(
            item is not None for item in api_fields
        ):
            raise ValueError("API registration custody requires claim, signer trust, audit export, and request ID")
        return self


class RecoveryTabletopPacket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal[
        "computecredit-recovery-tabletop/1",
        "computecredit-recovery-tabletop/2",
        "computecredit-recovery-tabletop/3",
        API_CUSTODY_FORMAT,
    ]
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED"]
    exercise_id: str = Field(min_length=1, max_length=120)
    institution_reference: str = Field(min_length=1, max_length=120)
    facility_reference: str = Field(min_length=1, max_length=160)
    recovery_case_reference: str = Field(min_length=1, max_length=160)
    servicing_trigger_evidence: EvidenceReference
    sealed_facility_snapshot: EvidenceReference
    affected_collateral: list[EvidenceReference] = Field(min_length=1, max_length=500)
    exercise_date: datetime
    authorization_evidence: EvidenceReference | None = None
    participants: list[Participant] = Field(min_length=1, max_length=30)
    handoffs: list[Handoff] = Field(min_length=1, max_length=500)
    gates: list[RecoveryGate] = Field(min_length=1, max_length=30)
    findings: list[Finding] = Field(default_factory=list, max_length=200)
    replay_custody: ReplayCustody | None = None

    @field_validator("facility_reference", "recovery_case_reference")
    @classmethod
    def opaque_workflow_reference(cls, value):
        if not (value.startswith("ref:") or value.startswith("protected://")):
            raise ValueError("workflow references must use ref: or protected:// identifiers")
        if ".." in value.split("/") or "\\" in value:
            raise ValueError("workflow references cannot contain filesystem paths")
        return value

    @model_validator(mode="after")
    def linked_workflow_records(self):
        if self.facility_reference == self.recovery_case_reference:
            raise ValueError("facility and recovery case references must be distinct")
        return self

    @model_validator(mode="after")
    def validate_recovery_chain(self):
        if self.exercise_date.tzinfo is None:
            raise ValueError("exercise_date must include a timezone")
        if (
            self.evidence_classification == "PARTNER_AUTHORIZED"
            and self.authorization_evidence is None
        ):
            raise ValueError("partner-authorized packets require an authorization evidence reference")

        participants = {item.participant_id: item for item in self.participants}
        if len(participants) != len(self.participants):
            raise ValueError("participant_id values must be unique")
        roles = {item.role for item in self.participants}
        required_roles = REQUIRED_ROLES | (
            REPLAY_CUSTODY_ROLES if self.format in CUSTODY_FORMATS else set()
        )
        if missing := required_roles - roles:
            raise ValueError(f"required exercise roles are missing: {', '.join(sorted(missing))}")
        if self.format in {REPLAY_CUSTODY_FORMAT, API_CUSTODY_FORMAT}:
            if self.replay_custody is None:
                raise ValueError("format /3 and /4 packets require the complete replay custody block")
            custody_roles = (
                (self.replay_custody.operator_participant_id, "recovery_replay_operator"),
                (self.replay_custody.reviewer_participant_id, "independent_replay_reviewer"),
                (self.replay_custody.custodian_participant_id, "evidence_custodian"),
                (self.replay_custody.retention_reviewer_participant_id, "retention_reviewer"),
            )
            if any(
                participant_id not in participants
                or participants[participant_id].role != expected_role
                for participant_id, expected_role in custody_roles
            ):
                raise ValueError("replay custody participant IDs must have their required roles")
            if self.format == API_CUSTODY_FORMAT and any(
                item is None for item in (
                    self.replay_custody.api_registration_claim,
                    self.replay_custody.api_signer_trust_bundle,
                    self.replay_custody.api_access_audit_export,
                    self.replay_custody.api_access_request_id,
                )
            ):
                raise ValueError("format /4 requires the signed API registration and its audit evidence")
        elif self.replay_custody is not None:
            raise ValueError("replay custody block is supported only by format /3 and /4")

        finding_ids = {item.blocker_id for item in self.findings}
        if len(finding_ids) != len(self.findings):
            raise ValueError("blocker_id values must be unique")
        for finding in self.findings:
            if finding.owner_participant not in participants:
                raise ValueError("finding owner must name a listed participant")
            if finding.closed_by and finding.closed_by not in participants:
                raise ValueError("blocker closure reviewer must be a listed participant")

        handoff_ids = set()
        for handoff in self.handoffs:
            if handoff.handoff_id in handoff_ids:
                raise ValueError("handoff_id values must be unique")
            handoff_ids.add(handoff.handoff_id)
            if handoff.from_participant not in participants or handoff.to_participant not in participants:
                raise ValueError("handoff participants must be listed exercise participants")
            if handoff.from_participant == handoff.to_participant:
                raise ValueError("handoff sender and receiver must be different participants")
            allowed_gates = REQUIRED_GATES | (
                REPLAY_CUSTODY_GATES if self.format in CUSTODY_FORMATS else set()
            )
            if handoff.gate is not None and handoff.gate not in allowed_gates:
                raise ValueError(f"handoff {handoff.handoff_id} names an unknown recovery gate")

        gates = {item.gate: item for item in self.gates}
        if len(gates) != len(self.gates):
            raise ValueError("each recovery gate must appear once")
        required_gates = REQUIRED_GATES | (
            REPLAY_CUSTODY_GATES if self.format in CUSTODY_FORMATS else set()
        )
        if self.format == API_CUSTODY_FORMAT:
            required_gates |= REPLAY_CUSTODY_GATES
        if missing := required_gates - set(gates):
            raise ValueError(f"required recovery gates are missing: {', '.join(sorted(missing))}")
        for gate in self.gates:
            if gate.accountable_participant not in participants:
                raise ValueError(
                    f"gate {gate.gate} must name a listed accountable participant"
                )
            if gate.outcome == "BLOCKED" and gate.blocker_id not in finding_ids:
                raise ValueError(f"gate {gate.gate} references an unknown blocker")
        binding_required = self.format in {FORMAT, *CUSTODY_FORMATS} or any(
            handoff.gate is not None for handoff in self.handoffs
        ) or any(gate.handoff_id is not None for gate in self.gates)
        if not binding_required:
            return self
        handoffs_by_id = {handoff.handoff_id: handoff for handoff in self.handoffs}
        linked_handoff_ids = set()
        for gate in self.gates:
            if gate.outcome == "NOT_TESTED":
                if gate.handoff_id is not None:
                    raise ValueError("not-tested gates cannot claim a timed handoff")
                continue
            handoff = handoffs_by_id.get(gate.handoff_id)
            if handoff is None:
                raise ValueError(f"tested gate {gate.gate} must link its timed handoff")
            if handoff.gate != gate.gate:
                raise ValueError(f"gate {gate.gate} links a handoff for {handoff.gate}")
            if not ({item.sha256 for item in gate.evidence} & {item.sha256 for item in handoff.evidence}):
                raise ValueError(f"gate {gate.gate} and its handoff must share evidence")
            if gate.accountable_participant not in {
                handoff.from_participant,
                handoff.to_participant,
            }:
                raise ValueError(f"gate {gate.gate} owner must participate in its handoff")
            linked_handoff_ids.add(handoff.handoff_id)
        if linked_handoff_ids != set(handoffs_by_id):
            raise ValueError("every timed handoff must be bound to exactly one tested gate")
        return self


def _evidence_digests(packet: RecoveryTabletopPacket) -> set[str]:
    refs = [
        item.authority_evidence for item in packet.participants
    ] + [packet.servicing_trigger_evidence, packet.sealed_facility_snapshot]
    refs.extend(packet.affected_collateral)
    if packet.authorization_evidence:
        refs.append(packet.authorization_evidence)
    for handoff in packet.handoffs:
        refs.extend(handoff.evidence)
    for gate in packet.gates:
        refs.extend(gate.evidence)
    for finding in packet.findings:
        if finding.closure_evidence:
            refs.append(finding.closure_evidence)
    if packet.replay_custody:
        refs.extend(
            getattr(packet.replay_custody, field)
            for field in (
                "replay_record", "offline_review", "reviewer_trust_bundle",
                "facility_package", "facility_signer_trust_bundle",
                "access_audit_export", "runtime_manifest", "retention_manifest",
                "retention_copy_artifact",
            )
        )
        if packet.format == API_CUSTODY_FORMAT:
            refs_list = [
                packet.replay_custody.api_registration_claim,
                packet.replay_custody.api_signer_trust_bundle,
                packet.replay_custody.api_access_audit_export,
            ]
            refs.extend(item for item in refs_list if item is not None)
    return {item.sha256 for item in refs}


def _check_evidence_artifacts(digests: set[str], values: list[str]) -> tuple[int, int, dict[str, Path]]:
    supplied = {}
    for value in values:
        digest, separator, path = value.partition("=")
        if not separator or not SHA256.fullmatch(digest) or not path:
            raise ValueError("Evidence artifacts must use SHA256=PATH")
        if digest in supplied:
            raise ValueError("An evidence digest was supplied more than once")
        if digest not in digests:
            raise ValueError("A supplied evidence artifact is not referenced by this packet")
        supplied[digest] = Path(path)
    total_bytes = 0
    for digest, path in supplied.items():
        hasher = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                total_bytes += len(chunk)
                if size > MAX_EVIDENCE_BYTES:
                    raise ValueError("An evidence artifact exceeds the 32 MiB per-file limit")
                if total_bytes > MAX_EVIDENCE_TOTAL_BYTES:
                    raise ValueError("Evidence artifacts exceed the 256 MiB total limit")
                hasher.update(chunk)
        if hasher.hexdigest() != digest:
            raise ValueError("Evidence artifact digest mismatch")
    return len(supplied), len(digests - set(supplied)), supplied


def _verify_replay_retention_link(custody: ReplayCustody, supplied: dict[str, Path]) -> dict:
    """Reconcile the declared runtime/retention pair and selected replay copy."""
    runtime_path = supplied[custody.runtime_manifest.sha256]
    retention_path = supplied[custody.retention_manifest.sha256]
    copy_path = supplied[custody.retention_copy_artifact.sha256]
    from packages.reviewer.runtime_retention_bundle import evaluate
    from packages.reviewer.strict_json import loads as strict_json_loads

    runtime_raw = runtime_path.read_text(encoding="utf-8")
    retention_raw = retention_path.read_text(encoding="utf-8")
    report = evaluate(runtime_raw, retention_raw)
    retention = strict_json_loads(retention_raw)
    copies = [
        item.get("inventory_ref")
        for category in retention.get("classes", [])
        for item in category.get("copies", [])
    ]
    declared_copy = custody.retention_copy_reference.removeprefix("ref:")
    matches = [
        item for item in copies
        if item == declared_copy
    ]
    retention_copies = [
        item for category in retention.get("classes", [])
        for item in category.get("copies", [])
        if item.get("inventory_ref") == declared_copy
    ]
    if len(matches) != 1 or len(retention_copies) != 1:
        raise ValueError("replay retention copy reference is absent from the reconciled retention manifest")
    if retention_copies[0].get("artifact_sha256") != custody.replay_record.sha256:
        raise ValueError("retention manifest digest does not match the replay record")
    if hashlib.sha256(copy_path.read_bytes()).hexdigest() != custody.replay_record.sha256:
        raise ValueError("retained replay bytes differ from the replay record")
    report["replay_copy_reference_matched"] = True
    report["replay_copy_reference"] = custody.retention_copy_reference
    report["retention_copy_artifact_sha256"] = custody.retention_copy_artifact.sha256
    return report


def _verify_signed_replay_link(custody: ReplayCustody, supplied: dict[str, Path]) -> dict:
    """Verify the actual replay record, report, reviewer signature, and pinned trust."""
    from packages.reviewer.recovery_replay_review import load_record, verify_review

    record_path = supplied[custody.replay_record.sha256]
    review_path = supplied[custody.offline_review.sha256]
    trust_path = supplied[custody.reviewer_trust_bundle.sha256]
    record, record_sha256 = load_record(record_path)
    if record_sha256 != custody.record_sha256:
        raise ValueError("replay record digest differs from the tabletop custody claim")
    if record.get("replay_report_sha256") != custody.report_sha256:
        raise ValueError("replay report digest differs from the tabletop custody claim")
    verified = verify_review(
        record_path,
        review_path,
        trust_path,
        custody.reviewer_trust_bundle.sha256,
    )
    if (
        verified["operator_reference"] != custody.operator_reference
        or verified["reviewer_reference"] != custody.reviewer_reference
        or verified["decision"] != custody.decision
    ):
        raise ValueError("signed replay review differs from the tabletop role or decision claims")
    return {
        "status": "REPLAY_RECORD_AND_REVIEW_SIGNATURE_VERIFIED",
        "record_sha256": record_sha256,
        "report_sha256": verified["replay_report_sha256"],
        "reviewer_trust_bundle_sha256": verified["trust_bundle_sha256"],
        "decision": verified["decision"],
        "scope": verified["scope"],
    }


def _verify_facility_access_link(
    packet: RecoveryTabletopPacket,
    custody: ReplayCustody,
    supplied: dict[str, Path],
) -> dict:
    """Replay the facility package and bind its disposition and access event."""
    from apps.api.draws import canonical
    from packages.reviewer.strict_json import loads as strict_json_loads
    from packages.reviewer.verify import verify as verify_facility_package
    from packages.reviewer.verify import verify_recovery_replay_reviews
    from packages.reviewer.recovery_replay_review import load_record

    facility_path = supplied[custody.facility_package.sha256]
    trust_path = supplied[custody.facility_signer_trust_bundle.sha256]
    audit_path = supplied[custody.access_audit_export.sha256]
    replay_record_path = supplied[custody.replay_record.sha256]
    replay_record, replay_record_sha256 = load_record(replay_record_path)
    facility_package = strict_json_loads(facility_path.read_text(encoding="utf-8"))
    trust_bundle = strict_json_loads(trust_path.read_text(encoding="utf-8"))
    audit_export = strict_json_loads(audit_path.read_text(encoding="utf-8"))
    facility_result = verify_facility_package(
        facility_package,
        trust_bundle=trust_bundle,
        require_servicing_receipt_artifacts=False,
        require_recovery_receipt_artifacts=False,
    )
    if facility_result.get("record_integrity_status") != "DIGEST_AND_REPLAY_VERIFIED":
        raise ValueError("facility package did not pass its offline replay verifier")
    record = facility_package["record"]
    facility_id = record.get("facility", {}).get("id")
    case_id_ref = packet.recovery_case_reference.split("/")[-1].removeprefix("ref:")
    facility_id_ref = packet.facility_reference.split("/")[-1].removeprefix("ref:")
    if facility_id_ref != facility_id:
        raise ValueError("tabletop facility reference differs from the facility package")
    cases = [case for case in record.get("recovery", []) if case.get("case_id") == case_id_ref]
    if len(cases) != 1:
        raise ValueError("tabletop recovery-case reference does not select one facility case")
    case = cases[0]
    disposition = case.get("disposition") or {}
    disposition_core = {
        key: value for key, value in disposition.items() if key not in {"id", "reference"}
    }
    disposition_sha256 = hashlib.sha256(canonical(disposition_core)).hexdigest()
    if disposition_sha256 != custody.disposition_sha256:
        raise ValueError("facility disposition digest differs from the tabletop custody claim")
    trace = replay_record["replay_report"].get("recovery_to_cash_trace", {})
    trace_case = (trace.get("abs_cash_exception_recovery_trace") or {})
    if (
        trace_case.get("case_id") != case.get("case_id")
        or trace_case.get("deal_id") != case.get("deal_id")
        or trace_case.get("disposition_id") != disposition.get("id")
    ):
        raise ValueError("offline replay trace does not identify the selected facility disposition")
    events = [
        event for event in case.get("history", [])
        if event.get("action") == "offline recovery replay review registered"
        and event.get("access_request_id") == custody.access_request_id
    ]
    if len(events) != 1:
        raise ValueError("facility package does not contain one matching replay-review access event")
    event = events[0]
    review = event.get("replay_review") or {}
    expected_review_digest = custody.offline_review.sha256
    if (
        replay_record_sha256 != custody.record_sha256
        or review.get("disposition_id") != disposition.get("id")
        or review.get("disposition_sha256") != custody.disposition_sha256
        or review.get("replay_record_sha256") != custody.record_sha256
        or review.get("replay_report_sha256") != custody.report_sha256
        or review.get("review_attestation_sha256") != expected_review_digest
        or review.get("reviewer_trust_bundle_sha256") != custody.reviewer_trust_bundle.sha256
        or review.get("operator_reference") != custody.operator_reference
        or review.get("reviewer_reference") != custody.reviewer_reference
        or review.get("decision") != custody.decision
    ):
        raise ValueError("facility replay-review event differs from the signed tabletop claims")
    if event.get("access_audit") != audit_export:
        raise ValueError("access-audit export bytes differ from the facility event")
    summaries = verify_recovery_replay_reviews(
        [case], record.get("workspace_id"), trust_bundle
    )
    summary = next((item for item in summaries if item.get("record_sha256") == custody.record_sha256), None)
    if (
        summary is None
        or summary.get("reviewer_reference") != custody.reviewer_reference
        or summary.get("decision") != custody.decision
        or summary.get("access_audit_status") != "LINKED_TO_PRODUCTION_ACCESS_JOURNAL"
    ):
        raise ValueError("facility review or access-audit verifier did not confirm the claimed event")
    return {
        "status": "FACILITY_DISPOSITION_AND_ACCESS_AUDIT_LINK_VERIFIED",
        "facility_record_integrity": facility_result["record_integrity_status"],
        "facility_id": facility_id,
        "case_id": case["case_id"],
        "disposition_id": disposition["id"],
        "disposition_sha256": disposition_sha256,
        "access_request_id": custody.access_request_id,
        "access_audit_status": summary["access_audit_status"],
        "evidence_classification": summary.get("evidence_classification"),
        "institutional_acceptance": False,
    }


def _verify_api_registration_link(
    packet: RecoveryTabletopPacket,
    custody: ReplayCustody,
    supplied: dict[str, Path],
) -> dict:
    """Verify the separately signed API registration claim and its request audit row."""
    from packages.reviewer.verify import verify_signed_receipt_review_attestation

    claim = strict_json_loads(
        supplied[custody.api_registration_claim.sha256].read_text(encoding="utf-8")
    )
    trust = strict_json_loads(
        supplied[custody.api_signer_trust_bundle.sha256].read_text(encoding="utf-8")
    )
    signature_status = verify_signed_receipt_review_attestation(
        claim, claim.get("workspace_id"), trust,
        "/api/v1/recovery/tabletop-replay-reviews",
    )
    expected = {
        "status": "OFFLINE_TABLETOP_REVIEW_REGISTERED",
        "replay_record_sha256": custody.record_sha256,
        "replay_report_sha256": custody.report_sha256,
        "review_attestation_sha256": custody.offline_review.sha256,
        "reviewer_trust_bundle_sha256": custody.reviewer_trust_bundle.sha256,
        "operator_reference": custody.operator_reference,
        "reviewer_reference": custody.reviewer_reference,
        "verified_by": custody.reviewer_reference,
        "decision": custody.decision,
        "access_request_id": custody.api_access_request_id,
    }
    if any(claim.get(key) != value for key, value in expected.items()):
        raise ValueError("signed API registration claim differs from tabletop replay custody")
    audit = strict_json_loads(
        supplied[custody.api_access_audit_export.sha256].read_text(encoding="utf-8")
    )
    if not isinstance(audit, dict) or not isinstance(audit.get("records"), list):
        raise ValueError("API registration access-audit export must contain a records array")
    matches = [
        row for row in audit["records"]
        if isinstance(row, dict) and row.get("request_id") == custody.api_access_request_id
    ]
    if len(matches) != 1:
        raise ValueError("API access-audit export must contain one matching registration request")
    row = matches[0]
    if (
        row.get("principal") != custody.reviewer_reference
        or row.get("workspace_id") != claim.get("workspace_id")
        or row.get("method") != "POST"
        or row.get("resource") != "/api/v1/recovery/tabletop-replay-reviews"
        or row.get("decision") != "ALLOW"
        or row.get("outcome_decision") != "ALLOW"
        or row.get("response_status") != 201
    ):
        raise ValueError("API registration audit attempt/outcome differs from the signed claim")
    trace = row.get("outcome_trace") or {}
    if (
        trace.get("principal") != custody.reviewer_reference
        or trace.get("workspace_id") != claim.get("workspace_id")
        or trace.get("method") != "POST"
        or trace.get("resource") != "/api/v1/recovery/tabletop-replay-reviews"
    ):
        raise ValueError("API registration audit outcome trace differs from the signed reviewer")
    expected_resource_id = f"{custody.record_sha256}:{custody.offline_review.sha256}"
    resource_links = [
        link for link in row.get("resource_links", [])
        if isinstance(link, dict)
        and link.get("action") == "review_recovery_tabletop"
        and link.get("resource_type") == "recovery_tabletop_replay_record"
        and link.get("resource_id") == expected_resource_id
        and link.get("principal") == custody.reviewer_reference
        and link.get("workspace_id") == claim.get("workspace_id")
    ]
    if len(resource_links) != 1:
        raise ValueError("API registration audit lacks its unique replay/review resource link")
    return {
        "status": "API_REGISTRATION_SIGNATURE_AND_AUDIT_LINK_VERIFIED",
        "signature_status": signature_status,
        "access_request_id": custody.api_access_request_id,
        "record_sha256": custody.record_sha256,
        "resource_link_count": 1,
        "institutional_acceptance": False,
    }


def verify(value: object, evidence_artifacts: list[str] | None = None) -> dict:
    """Check structure and optional evidence bytes, never authority or acceptance."""
    packet = RecoveryTabletopPacket.model_validate(value)
    digests = _evidence_digests(packet)
    verified_artifacts, missing_artifacts, supplied_artifacts = _check_evidence_artifacts(
        digests, evidence_artifacts or []
    )
    unresolved = sorted(
        item.blocker_id for item in packet.findings if item.status != "CLOSED"
    )
    incomplete_gates = sorted(
        item.gate for item in packet.gates if item.outcome != "CONFIRMED"
    )
    required_gates = REQUIRED_GATES | (
        REPLAY_CUSTODY_GATES if packet.format in CUSTODY_FORMATS else set()
    )
    replay_custody_status = None
    replay_custody_link_status = None
    runtime_retention_reconciliation = None
    replay_record_review_verification = None
    facility_access_verification = None
    api_registration_verification = None
    if packet.replay_custody:
        custody_digests = {
            getattr(packet.replay_custody, field).sha256
            for field in (
                "replay_record", "offline_review", "reviewer_trust_bundle",
                "facility_package", "facility_signer_trust_bundle",
                "access_audit_export", "runtime_manifest", "retention_manifest",
            )
        }
        replay_custody_status = (
            "REPLAY_CUSTODY_BYTES_MATCHED"
            if custody_digests <= set(supplied_artifacts)
            else "REPLAY_CUSTODY_BYTES_INCOMPLETE"
        )
        replay_custody_link_status = "NOT_REPLAYED"
        record_review_digests = {
            packet.replay_custody.replay_record.sha256,
            packet.replay_custody.offline_review.sha256,
            packet.replay_custody.reviewer_trust_bundle.sha256,
        }
        if record_review_digests <= set(supplied_artifacts):
            try:
                replay_record_review_verification = _verify_signed_replay_link(
                    packet.replay_custody, supplied_artifacts
                )
            except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
                replay_record_review_verification = {
                    "status": "REPLAY_RECORD_OR_REVIEW_INVALID",
                    "error": str(exc),
                }
        facility_access_digests = record_review_digests | {
            packet.replay_custody.facility_package.sha256,
            packet.replay_custody.facility_signer_trust_bundle.sha256,
            packet.replay_custody.access_audit_export.sha256,
        }
        if facility_access_digests <= set(supplied_artifacts):
            try:
                facility_access_verification = _verify_facility_access_link(
                    packet, packet.replay_custody, supplied_artifacts
                )
            except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
                facility_access_verification = {
                    "status": "FACILITY_ACCESS_LINK_INVALID",
                    "error": str(exc),
                }
        runtime_and_retention = {
            packet.replay_custody.runtime_manifest.sha256,
            packet.replay_custody.retention_manifest.sha256,
            packet.replay_custody.retention_copy_artifact.sha256,
        }
        if runtime_and_retention <= set(supplied_artifacts):
            try:
                runtime_retention_reconciliation = _verify_replay_retention_link(
                    packet.replay_custody, supplied_artifacts
                )
                replay_custody_link_status = "RUNTIME_RETENTION_AND_COPY_REFERENCE_MATCHED"
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                replay_custody_link_status = "RUNTIME_RETENTION_LINK_INVALID"
                runtime_retention_reconciliation = {"error": str(exc)}
        if packet.format == API_CUSTODY_FORMAT:
            api_digests = {
                packet.replay_custody.api_registration_claim.sha256,
                packet.replay_custody.api_signer_trust_bundle.sha256,
                packet.replay_custody.api_access_audit_export.sha256,
            }
            if api_digests <= set(supplied_artifacts):
                try:
                    api_registration_verification = _verify_api_registration_link(
                        packet, packet.replay_custody, supplied_artifacts
                    )
                except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
                    api_registration_verification = {
                        "status": "API_REGISTRATION_LINK_INVALID",
                        "error": str(exc),
                    }
            else:
                api_registration_verification = {
                    "status": "API_REGISTRATION_EVIDENCE_INCOMPLETE",
                    "missing_artifact_count": len(api_digests - set(supplied_artifacts)),
                    "institutional_acceptance": False,
                }
    ready = (
        not unresolved
        and not incomplete_gates
        and missing_artifacts == 0
        and replay_custody_link_status != "RUNTIME_RETENTION_LINK_INVALID"
        and not (
            replay_record_review_verification
            and replay_record_review_verification.get("status") == "REPLAY_RECORD_OR_REVIEW_INVALID"
        )
        and not (
            facility_access_verification
            and facility_access_verification.get("status") == "FACILITY_ACCESS_LINK_INVALID"
        )
        and not (
            api_registration_verification
            and api_registration_verification.get("status") == "API_REGISTRATION_LINK_INVALID"
        )
    )
    return {
        "format": packet.format,
        "exercise_id": packet.exercise_id,
        "evidence_classification": packet.evidence_classification,
        "structure_valid": True,
        "required_roles_present": True,
        "timed_handoff_gate_binding": (
            "VERIFIED"
            if packet.format in {FORMAT, *CUSTODY_FORMATS} or any(
                handoff.gate is not None for handoff in packet.handoffs
            )
            else "LEGACY_UNBOUND"
        ),
        "handoff_count": len(packet.handoffs),
        "handoff_elapsed_seconds": [
            {
                "handoff_id": handoff.handoff_id,
                "seconds": int(
                    (handoff.acknowledged_at - handoff.occurred_at).total_seconds()
                ),
            }
            for handoff in packet.handoffs
        ],
        "confirmed_gate_count": sum(g.outcome == "CONFIRMED" for g in packet.gates),
        "required_gate_count": len(required_gates),
        "evidence_artifact_count": len(digests),
        "evidence_artifacts_verified": verified_artifacts,
        "evidence_artifacts_missing": missing_artifacts,
        "replay_custody_status": replay_custody_status,
        "replay_custody_link_status": replay_custody_link_status,
        "runtime_retention_reconciliation": runtime_retention_reconciliation,
        "replay_record_review_verification": replay_record_review_verification,
        "facility_access_verification": facility_access_verification,
        "api_registration_verification": api_registration_verification,
        "open_blockers": unresolved,
        "incomplete_gates": incomplete_gates,
        "status": (
            "SYNTHETIC_ONLY"
            if packet.evidence_classification == "SYNTHETIC_SCENARIO"
            else "READY_FOR_HUMAN_REVIEW"
            if ready
            else "INCOMPLETE"
        ),
        "institutional_authority_verified": False,
        "institutional_acceptance": False,
        "scope": "DECLARED_FIELDS_AND_EVIDENCE_REFERENCES_ONLY; AUTHORITY_SOURCE_TRUTH_AND_HUMAN_ACCEPTANCE_UNVERIFIED",
    }


def _tabletop_replay_inputs(packet_value: dict, supplied: dict[str, Path]) -> list[dict]:
    """Return path-free references for supplied packet evidence bytes."""
    inputs = []

    def visit(value, path="packet"):
        if isinstance(value, dict):
            if set(value) >= {"reference", "sha256"} and isinstance(value.get("sha256"), str):
                digest = value["sha256"]
                if digest in supplied:
                    inputs.append({
                        "role": path,
                        "reference": value["reference"],
                        "sha256": digest,
                    })
                return
            for key, child in value.items():
                visit(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]")

    visit(packet_value)
    return sorted(inputs, key=lambda item: (item["role"], item["sha256"], item["reference"]))


def _write_replay_record(
    path: Path, packet_raw: bytes, report: dict, inputs: list[dict], operator_reference: str
) -> dict:
    report_sha256 = hashlib.sha256(canonical(report)).hexdigest()
    record = {
        "format": "computecredit-recovery-tabletop-replay-record/1",
        "packet_sha256": hashlib.sha256(packet_raw).hexdigest(),
        "input_artifacts": inputs,
        "replay_report": report,
        "replay_report_sha256": report_sha256,
        "operator_reference": operator_reference,
        "independent_reproduction": "PENDING",
        "retention_status": "INSTITUTION_POLICY_AND_STORAGE_CONTROLS_REQUIRED",
        "scope": (
            "TABLETOP_PACKET_AND_INPUT_BYTE_DIGESTS_ONLY; LOCAL_OUTPUT_IS_NOT_WORM_STORAGE, "
            "AN ACCESS AUDIT, IDENTITY PROOF, AUTHORITY, SETTLEMENT, OR INSTITUTIONAL ACCEPTANCE"
        ),
    }
    record["record_sha256"] = hashlib.sha256(canonical(record)).hexdigest()
    raw = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return {
        "path": str(path),
        "record_sha256": record["record_sha256"],
        "replay_report_sha256": report_sha256,
    }


def verify_replay_record(record_path: Path, packet_raw: bytes, evidence_artifacts: list[str]) -> dict:
    """Verify record hashes and reproduce its report from the supplied original bytes."""
    if len(packet_raw) > 4 * 1024 * 1024:
        raise ValueError("recovery tabletop packet exceeds 4 MiB")
    record_raw = record_path.read_bytes()
    if len(record_raw) > 16 * 1024 * 1024:
        raise ValueError("recovery tabletop replay record exceeds 16 MiB")
    record = strict_json_loads(record_raw.decode("utf-8"))
    expected_fields = {
        "format", "packet_sha256", "input_artifacts", "replay_report",
        "replay_report_sha256", "operator_reference", "independent_reproduction",
        "retention_status", "scope", "record_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_fields:
        raise ValueError("Replay record has missing or unsupported fields")
    if record["format"] != "computecredit-recovery-tabletop-replay-record/1":
        raise ValueError("Unsupported recovery tabletop replay record")
    record_core = {key: value for key, value in record.items() if key != "record_sha256"}
    if hashlib.sha256(canonical(record_core)).hexdigest() != record["record_sha256"]:
        raise ValueError("Recovery tabletop replay record digest is invalid")
    if hashlib.sha256(packet_raw).hexdigest() != record["packet_sha256"]:
        raise ValueError("Tabletop packet bytes differ from the replay record")
    if record["independent_reproduction"] != "PENDING":
        raise ValueError("Replay record has an unsupported reproduction status")
    packet_value = strict_json_loads(packet_raw.decode("utf-8"))
    packet = RecoveryTabletopPacket.model_validate(packet_value)
    digests = _evidence_digests(packet)
    _, _, supplied = _check_evidence_artifacts(digests, evidence_artifacts)
    inputs = _tabletop_replay_inputs(packet_value, supplied)
    if record["input_artifacts"] != inputs:
        raise ValueError("Supplied input bytes do not match the replay record inventory")
    report = verify(packet_value, evidence_artifacts=evidence_artifacts)
    report_sha256 = hashlib.sha256(canonical(report)).hexdigest()
    if report != record["replay_report"] or report_sha256 != record["replay_report_sha256"]:
        raise ValueError("Reproduced tabletop report differs from the replay record")
    return {
        "status": "TABLETOP_REPLAY_RECORD_REPRODUCED",
        "record_sha256": record["record_sha256"],
        "replay_report_sha256": report_sha256,
        "input_artifact_count": len(inputs),
        "evidence_classification": report["evidence_classification"],
        "replay_status": report["status"],
        "institutional_acceptance": False,
        "scope": "RECORD_HASHES_AND_REPORT_REPRODUCED_FROM_SUPPLIED_BYTES; AUTHORITY_AND_HUMAN_IDENTITY_NOT_ESTABLISHED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="path to a JSON tabletop packet")
    parser.add_argument(
        "--evidence-artifact",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="hash an evidence file in place; may be repeated",
    )
    parser.add_argument(
        "--report-output", type=Path,
        help="create a mode-0600, no-overwrite replay record containing packet and evidence digests",
    )
    parser.add_argument(
        "--operator-reference",
        help="record an operator reference claim in the replay record; identity is not verified",
    )
    parser.add_argument(
        "--expect-report-sha256",
        help="require this report digest for independent reproduction",
    )
    parser.add_argument(
        "--verify-record", type=Path,
        help="verify a prior composite tabletop replay record against this packet and supplied evidence bytes",
    )
    args = parser.parse_args(argv)
    try:
        if args.verify_record and (args.report_output or args.expect_report_sha256):
            parser.error("--verify-record cannot be combined with record creation or expected-report options")
        if args.expect_report_sha256 and not SHA256.fullmatch(args.expect_report_sha256):
            parser.error("--expect-report-sha256 must be a lowercase 64-character SHA-256")
        if args.expect_report_sha256 and not args.report_output:
            parser.error("--expect-report-sha256 requires --report-output")
        if args.report_output and not args.operator_reference:
            parser.error("--report-output requires --operator-reference")
        if args.operator_reference is not None and not args.operator_reference.strip():
            parser.error("--operator-reference must not be empty")
        raw = args.packet.read_bytes()
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("recovery tabletop packet exceeds 4 MiB")
        packet_value = strict_json_loads(raw.decode("utf-8"))
        if args.verify_record:
            result = verify_replay_record(args.verify_record, raw, args.evidence_artifact)
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0
        report = verify(
            packet_value, evidence_artifacts=args.evidence_artifact
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"structure_valid": False, "error": str(exc)}), file=sys.stderr)
        return 2
    if args.report_output or args.expect_report_sha256:
        replay_report_sha256 = hashlib.sha256(canonical(report)).hexdigest()
        if args.expect_report_sha256 and replay_report_sha256 != args.expect_report_sha256:
            print("INVALID: independently reproduced tabletop report digest differs from the expected digest", file=sys.stderr)
            return 1
        if args.report_output:
            try:
                digests = _evidence_digests(RecoveryTabletopPacket.model_validate(packet_value))
                _, _, supplied = _check_evidence_artifacts(digests, args.evidence_artifact)
                report["replay_record"] = _write_replay_record(
                    args.report_output,
                    raw,
                    {key: value for key, value in report.items() if key != "replay_record"},
                    _tabletop_replay_inputs(packet_value, supplied),
                    args.operator_reference,
                )
            except (OSError, ValueError) as exc:
                print(f"INVALID: could not write tabletop replay record: {exc}", file=sys.stderr)
                return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] != "INCOMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
