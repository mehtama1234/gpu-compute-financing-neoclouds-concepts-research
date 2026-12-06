"""Validate structure of an offline recovery-tabletop evidence packet.

The verifier checks declared fields and byte digests only. It cannot authenticate
participants, permissions, evidence sources, or institutional acceptance.
"""

import argparse
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from packages.reviewer.strict_json import loads as strict_json_loads
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FORMAT = "computecredit-recovery-tabletop/2"
LEGACY_FORMAT = "computecredit-recovery-tabletop/1"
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


class RecoveryTabletopPacket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["computecredit-recovery-tabletop/1", "computecredit-recovery-tabletop/2"]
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
        if missing := REQUIRED_ROLES - roles:
            raise ValueError(f"required exercise roles are missing: {', '.join(sorted(missing))}")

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
            if handoff.gate is not None and handoff.gate not in REQUIRED_GATES:
                raise ValueError(f"handoff {handoff.handoff_id} names an unknown recovery gate")

        gates = {item.gate: item for item in self.gates}
        if len(gates) != len(self.gates):
            raise ValueError("each recovery gate must appear once")
        if missing := REQUIRED_GATES - set(gates):
            raise ValueError(f"required recovery gates are missing: {', '.join(sorted(missing))}")
        for gate in self.gates:
            if gate.accountable_participant not in participants:
                raise ValueError(
                    f"gate {gate.gate} must name a listed accountable participant"
                )
            if gate.outcome == "BLOCKED" and gate.blocker_id not in finding_ids:
                raise ValueError(f"gate {gate.gate} references an unknown blocker")
        binding_required = self.format == FORMAT or any(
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
    return {item.sha256 for item in refs}


def _check_evidence_artifacts(digests: set[str], values: list[str]) -> tuple[int, int]:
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
    return len(supplied), len(digests - set(supplied))


def verify(value: object, evidence_artifacts: list[str] | None = None) -> dict:
    """Check structure and optional evidence bytes, never authority or acceptance."""
    packet = RecoveryTabletopPacket.model_validate(value)
    digests = _evidence_digests(packet)
    verified_artifacts, missing_artifacts = _check_evidence_artifacts(
        digests, evidence_artifacts or []
    )
    unresolved = sorted(
        item.blocker_id for item in packet.findings if item.status != "CLOSED"
    )
    incomplete_gates = sorted(
        item.gate for item in packet.gates if item.outcome != "CONFIRMED"
    )
    ready = not unresolved and not incomplete_gates and missing_artifacts == 0
    return {
        "format": packet.format,
        "exercise_id": packet.exercise_id,
        "evidence_classification": packet.evidence_classification,
        "structure_valid": True,
        "required_roles_present": True,
        "timed_handoff_gate_binding": (
            "VERIFIED"
            if packet.format == FORMAT or any(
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
        "required_gate_count": len(REQUIRED_GATES),
        "evidence_artifact_count": len(digests),
        "evidence_artifacts_verified": verified_artifacts,
        "evidence_artifacts_missing": missing_artifacts,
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
    args = parser.parse_args(argv)
    try:
        raw = args.packet.read_bytes()
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("recovery tabletop packet exceeds 4 MiB")
        report = verify(
            strict_json_loads(raw.decode("utf-8")), evidence_artifacts=args.evidence_artifact
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"structure_valid": False, "error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] != "INCOMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
