"""Evaluate recorded oracle permission claims at a credit decision date.

This report is a reproducible declared-rights gate. A verified signature proves
key control over claim bytes only; it does not establish authority or legal effect.
"""

from __future__ import annotations

from datetime import date
import base64
from hashlib import sha256
import json

from packages.oracle.permission import (
    canonical_permission_bytes,
    verify_permission_attestation,
)
from packages.oracle.permission_revocation import (
    canonical_revocation_bytes,
    revocation_applies,
    verify_permission_revocation,
)
from packages.reviewer.strict_json import loads as strict_json_loads


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _pinned_trust_bytes(verification: object) -> tuple[dict, str] | None:
    if not isinstance(verification, dict):
        return None
    encoded = verification.get("trust_bundle_bytes_b64")
    try:
        raw = base64.b64decode(encoded, validate=True)
        digest = sha256(raw).hexdigest()
        if digest != verification.get("trust_bundle_sha256"):
            return None
        bundle = strict_json_loads(raw.decode("utf-8"))
        if not isinstance(bundle, dict):
            return None
        return bundle, digest
    except (ValueError, TypeError, UnicodeDecodeError):
        return None


def _permission_verifies(permission: object, verification: object) -> bool:
    pinned = _pinned_trust_bytes(verification)
    if pinned is None:
        return False
    bundle, digest = pinned
    try:
        actual = verify_permission_attestation(
            permission, bundle, expected_bundle_sha256=digest
        )
    except (TypeError, ValueError):
        return False
    return all(
        isinstance(verification, dict) and verification.get(key) == value
        for key, value in actual.items()
    )


def _revocation_verifies(claim: object, verification: object) -> bool:
    pinned = _pinned_trust_bytes(verification)
    if pinned is None:
        return False
    bundle, digest = pinned
    try:
        actual = verify_permission_revocation(
            claim, bundle, expected_bundle_sha256=digest
        )
    except (TypeError, ValueError):
        return False
    return all(
        isinstance(verification, dict) and verification.get(key) == value
        for key, value in actual.items()
    )


def evaluate_credit_decision_permission(
    sources: list[dict], revocations: list[dict], decision_date: date
) -> dict:
    """Re-evaluate source permission claims for the declared credit-decision use."""
    if not sources:
        return _sealed_report(decision_date, "HOLD_MISSING_ORACLE_SOURCES", [], ["NO_SOURCE_OBSERVATIONS"])
    synthetic = {bool(item.get("synthetic")) for item in sources}
    if len(synthetic) != 1:
        return _sealed_report(decision_date, "HOLD_MIXED_EVIDENCE_CLASS", [], ["MIXED_SYNTHETIC_AND_REPORTED_SOURCES"])
    if synthetic == {True}:
        entries = [{
            "observation_id": item.get("id"),
            "synthetic": True,
            "status": "NOT_APPLICABLE_SYNTHETIC",
        } for item in sources]
        return _sealed_report(decision_date, "SYNTHETIC_NOT_APPLICABLE", entries, [])

    source_entries = []
    blockers = []
    for source in sorted(sources, key=lambda item: str(item.get("id", ""))):
        observation_id = source.get("id")
        permission = source.get("permission")
        verification = source.get("permission_verification")
        stored_digest = source.get("permission_sha256")
        reasons = []
        claim_digest = permission.get("permission_sha256") if isinstance(permission, dict) else None
        evidence_digest = source.get("evidence_sha256")
        if not isinstance(permission, dict):
            reasons.append("MISSING_PERMISSION_CLAIM")
        else:
            if claim_digest != stored_digest:
                reasons.append("PERMISSION_DIGEST_MISMATCH")
            if permission.get("covers_evidence_sha256") != evidence_digest:
                reasons.append("EVIDENCE_DIGEST_MISMATCH")
            if "credit_decision" not in permission.get("allowed_uses", []):
                reasons.append("CREDIT_DECISION_USE_NOT_DECLARED")
            try:
                if date.fromisoformat(permission["effective_on"]) > decision_date:
                    reasons.append("PERMISSION_NOT_YET_EFFECTIVE")
                if date.fromisoformat(permission["expires_on"]) < decision_date:
                    reasons.append("PERMISSION_EXPIRED")
                statement_digest = sha256(canonical_permission_bytes(permission)).hexdigest()
            except (KeyError, TypeError, ValueError):
                statement_digest = None
                reasons.append("PERMISSION_CLAIM_INVALID")
            if (
                not isinstance(verification, dict)
                or verification.get("statement_sha256") != statement_digest
                or not isinstance(verification.get("trust_bundle_sha256"), str)
                or not _permission_verifies(permission, verification)
            ):
                reasons.append("PERMISSION_SIGNATURE_OR_ARCHIVED_TRUST_INVALID")

        applicable = []
        withdrawal_history = []
        if isinstance(permission, dict):
            for stored in revocations:
                claim = stored.get("claim")
                attestation_verification = stored.get("attestation_verification")
                if not isinstance(claim, dict):
                    continue
                if claim.get("permission_sha256") != claim_digest:
                    continue
                try:
                    statement_digest = sha256(canonical_revocation_bytes(claim)).hexdigest()
                except (TypeError, ValueError):
                    statement_digest = None
                signature_verified = statement_digest is not None and not (
                    not isinstance(attestation_verification, dict)
                    or attestation_verification.get("statement_sha256") != statement_digest
                    or not isinstance(attestation_verification.get("trust_bundle_sha256"), str)
                    or not _revocation_verifies(claim, attestation_verification)
                )
                try:
                    applies = revocation_applies(
                        claim,
                        grantor=permission.get("grantor"),
                        permission_sha256=claim_digest,
                        use="credit_decision",
                        as_of=decision_date,
                    )
                except (TypeError, ValueError):
                    applies = False
                history_entry = {
                    "claim": claim,
                    "attestation_verification": attestation_verification,
                    "signature_verified": signature_verified,
                    "effective_for_credit_decision": bool(signature_verified and applies),
                }
                withdrawal_history.append(history_entry)
                if not signature_verified:
                    reasons.append("WITHDRAWAL_SIGNATURE_OR_ARCHIVED_TRUST_INVALID")
                if applies:
                    applicable.append(history_entry)
            if applicable:
                reasons.append("CREDIT_DECISION_USE_WITHDRAWN")

        entry = {
            "observation_id": observation_id,
            "synthetic": False,
            "permission_sha256": claim_digest,
            "evidence_sha256": evidence_digest,
            "permission_claim": permission,
            "permission_verification": verification,
            "withdrawal_history": withdrawal_history,
            "applicable_withdrawals": applicable,
            "status": "PERMITTED_FOR_CREDIT_DECISION" if not reasons else "HELD",
            "reasons": sorted(set(reasons)),
        }
        source_entries.append(entry)
        blockers.extend(f"{observation_id}:{reason}" for reason in reasons)

    status = "PERMITTED_FOR_CREDIT_DECISION" if not blockers else "HOLD_PERMISSION_NOT_ESTABLISHED"
    return _sealed_report(decision_date, status, source_entries, blockers)


def verify_credit_decision_permission_report(report: object) -> dict:
    """Rebuild a sealed permission report from its embedded claims and date."""
    if not isinstance(report, dict) or report.get("format") != "computecredit-credit-decision-permission/1":
        raise ValueError("Unsupported credit-decision permission report")
    recorded = dict(report)
    digest = recorded.pop("sha256", None)
    if not isinstance(digest, str) or sha256(_canonical(recorded)).hexdigest() != digest:
        raise ValueError("Credit-decision permission report digest differs")
    try:
        decision_date = date.fromisoformat(report["decision_date"])
        if decision_date.isoformat() != report["decision_date"]:
            raise ValueError
        entries = report["sources"]
        if not isinstance(entries, list):
            raise ValueError
        sources = []
        revocations = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError
            if entry.get("synthetic") is True:
                sources.append({"id": entry.get("observation_id"), "synthetic": True})
                continue
            sources.append({
                "id": entry.get("observation_id"),
                "synthetic": False,
                "permission_sha256": entry.get("permission_sha256"),
                "evidence_sha256": entry.get("evidence_sha256"),
                "permission": entry.get("permission_claim"),
                "permission_verification": entry.get("permission_verification"),
            })
            revocations.extend(entry.get("withdrawal_history", []))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Credit-decision permission report is malformed") from exc
    unique_revocations = {}
    for item in revocations:
        claim = item.get("claim") if isinstance(item, dict) else None
        if not isinstance(claim, dict):
            continue
        try:
            identity = sha256(canonical_revocation_bytes(claim)).hexdigest()
        except (TypeError, ValueError):
            identity = sha256(_canonical(item)).hexdigest()
        unique_revocations[identity] = item
    rebuilt = evaluate_credit_decision_permission(
        sources, list(unique_revocations.values()), decision_date
    )
    if rebuilt != report:
        raise ValueError("Credit-decision permission report does not match its archived claims")
    return rebuilt


def reevaluate_credit_decision_permission_report(
    report: object, decision_date: date, additional_withdrawals: list[dict]
) -> dict:
    """Re-evaluate archived source claims at a later draw/funding date."""
    archived = verify_credit_decision_permission_report(report)
    sources = []
    withdrawals = []
    for entry in archived["sources"]:
        if entry.get("synthetic") is True:
            sources.append({"id": entry.get("observation_id"), "synthetic": True})
        else:
            sources.append({
                "id": entry.get("observation_id"),
                "synthetic": False,
                "permission_sha256": entry.get("permission_sha256"),
                "evidence_sha256": entry.get("evidence_sha256"),
                "permission": entry.get("permission_claim"),
                "permission_verification": entry.get("permission_verification"),
            })
            withdrawals.extend(entry.get("withdrawal_history", []))
    seen = set()
    unique_withdrawals = []
    for item in [*withdrawals, *additional_withdrawals]:
        claim = item.get("claim") if isinstance(item, dict) else None
        if not isinstance(claim, dict):
            continue
        try:
            identity = sha256(canonical_revocation_bytes(claim)).hexdigest()
        except (TypeError, ValueError):
            identity = sha256(_canonical(item)).hexdigest()
        if identity not in seen:
            seen.add(identity)
            unique_withdrawals.append(item)
    return evaluate_credit_decision_permission(
        sources, unique_withdrawals, decision_date
    )


def verify_draw_permission_decision_report(report: object, collateral_remarks: list[dict]) -> dict:
    """Verify a draw decision's permission snapshot against facility marks."""
    if not isinstance(report, dict) or report.get("format") != "computecredit-draw-permission-decision/1":
        raise ValueError("Unsupported draw permission decision report")
    recorded = dict(report)
    digest = recorded.pop("sha256", None)
    if not isinstance(digest, str) or sha256(_canonical(recorded)).hexdigest() != digest:
        raise ValueError("Draw permission decision digest differs")
    try:
        decision_date = date.fromisoformat(report["decision_date"])
        if decision_date.isoformat() != report["decision_date"]:
            raise ValueError
        latest_by_sku = {}
        for mark in collateral_remarks:
            sku = mark.get("sku")
            previous = latest_by_sku.get(sku)
            if sku is not None and (
                previous is None
                or (mark.get("recorded_at", ""), mark.get("id", ""))
                > (previous.get("recorded_at", ""), previous.get("id", ""))
            ):
                latest_by_sku[sku] = mark
        expected = {
            (mark.get("reference"), mark.get("remark_sha256")): mark
            for mark in latest_by_sku.values()
        }
        entries = report.get("remarks")
        if not isinstance(entries, list) or len(entries) != len(expected):
            raise ValueError
        blockers = []
        statuses = []
        seen = set()
        for entry in entries:
            key = (entry.get("remark_reference"), entry.get("remark_sha256"))
            if key not in expected or key in seen:
                raise ValueError
            seen.add(key)
            mark = expected[key]
            archived = mark.get("decision_permission_evidence")
            if not isinstance(archived, dict):
                if entry.get("status") != "HOLD_PERMISSION_NOT_ESTABLISHED" or entry.get("blockers") != ["PERMISSION_REPORT_MISSING"]:
                    raise ValueError
            else:
                if entry.get("decision_permission_report_sha256") != archived.get("sha256"):
                    raise ValueError
                current = entry.get("report")
                if not isinstance(current, dict):
                    raise ValueError
                current = verify_credit_decision_permission_report(current)
                if current.get("decision_date") != decision_date.isoformat() or entry.get("decision_date") != current.get("decision_date"):
                    raise ValueError
                if entry.get("status") != current.get("status") or entry.get("blockers") != current.get("blockers"):
                    raise ValueError
                if current.get("status") not in {
                    "PERMITTED_FOR_CREDIT_DECISION",
                    "SYNTHETIC_NOT_APPLICABLE",
                    "HOLD_PERMISSION_NOT_ESTABLISHED",
                }:
                    raise ValueError
            statuses.append(entry.get("status"))
            blockers.extend(
                f"{entry['remark_reference']}:{reason}"
                for reason in entry.get("blockers", [])
            )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Draw permission decision report is malformed") from exc
    status_set = set(statuses)
    if (
        "SYNTHETIC_NOT_APPLICABLE" in status_set
        and "PERMITTED_FOR_CREDIT_DECISION" in status_set
    ):
        blockers.append("MIXED_SYNTHETIC_AND_REPORTED_COLLATERAL_MARKS")
    rebuilt_status = (
        "HOLD_MIXED_EVIDENCE_CLASS"
        if "MIXED_SYNTHETIC_AND_REPORTED_COLLATERAL_MARKS" in blockers
        else "HOLD_PERMISSION_NOT_ESTABLISHED"
        if blockers
        else "SYNTHETIC_NOT_APPLICABLE"
        if statuses and all(status == "SYNTHETIC_NOT_APPLICABLE" for status in statuses)
        else "PERMITTED_FOR_CREDIT_DECISION"
    )
    if report.get("status") != rebuilt_status or report.get("blockers") != sorted(blockers):
        raise ValueError("Draw permission decision differs from linked collateral reports")
    return report


def _sealed_report(decision_date: date, status: str, sources: list[dict], blockers: list[str]) -> dict:
    report = {
        "format": "computecredit-credit-decision-permission/1",
        "decision_date": decision_date.isoformat(),
        "intended_use": "credit_decision",
        "status": status,
        "source_count": len(sources),
        "sources": sources,
        "blockers": sorted(blockers),
        "authority_and_legal_effect": "NOT_ESTABLISHED_BY_SIGNATURE",
        "scope": "DECLARED_PERMISSION_CLAIMS_REEVALUATED_AT_DECISION_DATE; DOES_NOT_ESTABLISH_SOURCE_TRUTH_OR_LEGAL_AUTHORITY",
    }
    report["sha256"] = sha256(_canonical(report)).hexdigest()
    return report
