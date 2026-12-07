"""Deterministically replay signed permission claims at an explicit date."""

from __future__ import annotations

from datetime import date

from packages.oracle.permission import verify_permission_attestation
from packages.oracle.permission_revocation import (
    revocation_applies,
    verify_permission_revocation,
)

_USES = {"retain", "anonymize", "index", "credit_decision"}


def replay_permission_history(
    witness: object,
    trust_bundle: object,
    trust_bundle_sha256: str,
    revocation_artifacts: list[dict],
    evaluated_on: date,
) -> dict:
    """Verify archived claims and report declared states without altering prints.

    An absent withdrawal artifact is never interpreted as proof that no withdrawal
    exists. Permission and withdrawal signatures establish key control over bytes,
    not authority, instrument completeness, or legal effect.
    """
    if not isinstance(witness, dict) or witness.get("format") not in {
        "computecredit-recovery-witness/1",
        "computecredit-recovery-witness/2",
        "computecredit-rental-oracle-witness/1",
    }:
        raise ValueError("Unsupported witness for permission-history replay")
    is_rental = witness.get("format") == "computecredit-rental-oracle-witness/1"
    if is_rental:
        observations = witness.get("observations")
    else:
        reconciliation = witness.get("reconciliation")
        observations = reconciliation.get("observations") if isinstance(reconciliation, dict) else None
    if not isinstance(observations, list) or not isinstance(evaluated_on, date):
        raise ValueError("Permission-history replay inputs are invalid")

    referenced: dict[str, list[tuple[dict, dict]]] = {}
    result_claims = []
    for observation in observations:
        if not isinstance(observation, dict) or not isinstance(observation.get("id"), str):
            raise ValueError("Witness permission observation is malformed")
        data = observation.get("data")
        claim = ((data.get("input") or {}).get("permission_evidence")
                 if isinstance(data, dict) else None)
        base_entry = (
            {
                "observation_id": observation["id"],
                "observed_on": observation.get("observed_on"),
                "source_reference": observation.get("source_reference"),
            }
            if is_rental
            else {
                "observation_id": observation["id"],
                "sale_day": observation.get("sale_day"),
            }
        )
        if observation.get("synthetic") is True:
            result_claims.append({
                **base_entry,
                "permission_sha256": None,
                "permission_state": "NOT_APPLICABLE_SYNTHETIC",
                "withdrawal_state": "NOT_APPLICABLE_SYNTHETIC",
            })
            continue
        if not isinstance(claim, dict):
            result_claims.append({
                **base_entry,
                "permission_sha256": None,
                "permission_state": "MISSING_PERMISSION_CLAIM",
                "withdrawal_state": "NOT_EVALUABLE_WITHOUT_PERMISSION_CLAIM",
            })
            continue
        verification = verify_permission_attestation(
            claim, trust_bundle, expected_bundle_sha256=trust_bundle_sha256
        )
        digest = claim["permission_sha256"]
        referenced.setdefault(digest, []).append((observation, claim))
        effective_on = date.fromisoformat(claim["effective_on"])
        expires_on = date.fromisoformat(claim["expires_on"])
        permission_state = (
            "FUTURE_PERMISSION_CLAIM" if evaluated_on < effective_on
            else "EXPIRED_PERMISSION_CLAIM" if evaluated_on > expires_on
            else "ACTIVE_PERMISSION_CLAIM"
        )
        result_claims.append({
            **base_entry,
            "permission_sha256": digest,
            "grantor": claim["grantor"],
            "permission_reference": claim["permission_reference"],
            "allowed_uses": sorted(claim["allowed_uses"]),
            "effective_on": claim["effective_on"],
            "expires_on": claim["expires_on"],
            "permission_state": permission_state,
            "signature_verification": verification,
            "withdrawal_state": "NO_MATCHING_WITHDRAWAL_CLAIM_ARCHIVED",
            "effective_withdrawn_uses": [],
        })

    supplied_revocations = []
    seen_artifacts = set()
    for artifact in revocation_artifacts:
        if not isinstance(artifact, dict) or set(artifact) != {"sha256", "claim"}:
            raise ValueError("Permission withdrawal artifact entry is malformed")
        digest = artifact["sha256"]
        claim = artifact["claim"]
        if not isinstance(digest, str) or digest in seen_artifacts:
            raise ValueError("Permission withdrawal artifact digest is invalid or duplicated")
        seen_artifacts.add(digest)
        verification = verify_permission_revocation(
            claim, trust_bundle, expected_bundle_sha256=trust_bundle_sha256
        )
        targets = referenced.get(claim["permission_sha256"])
        if not targets:
            raise ValueError("Permission withdrawal does not reference this witness")
        grantors = {permission["grantor"] for _, permission in targets}
        grantor_matches = claim["grantor"] in grantors
        withdrawal_date = date.fromisoformat(claim["effective_on"])
        applicable_uses = sorted(
            use for use in claim["revoked_uses"]
            if grantor_matches and evaluated_on >= withdrawal_date and any(
                revocation_applies(
                    claim,
                    grantor=permission["grantor"],
                    permission_sha256=permission["permission_sha256"],
                    use=use,
                    as_of=evaluated_on,
                )
                for _, permission in targets
            )
        )
        state = (
            "GRANTOR_MISMATCHED_WITH_PERMISSION" if not grantor_matches
            else "FUTURE_SIGNED_WITHDRAWAL_CLAIM" if evaluated_on < withdrawal_date
            else "EFFECTIVE_SIGNED_WITHDRAWAL_CLAIM"
        )
        supplied_revocations.append({
            "artifact_sha256": digest,
            "permission_sha256": claim["permission_sha256"],
            "grantor": claim["grantor"],
            "revocation_reference": claim["revocation_reference"],
            "revoked_uses": sorted(claim["revoked_uses"]),
            "effective_on": claim["effective_on"],
            "current_state": state,
            "effective_uses_as_of_evaluation": applicable_uses,
            "signature_verification": verification,
            "authority_and_legal_effect": "NOT_ESTABLISHED_BY_SIGNATURE",
        })
        for item in result_claims:
            if (
                item.get("permission_sha256") == claim["permission_sha256"]
                and item.get("grantor") == claim["grantor"]
                and applicable_uses
            ):
                uses = sorted(set(item["effective_withdrawn_uses"]) | set(applicable_uses))
                item["effective_withdrawn_uses"] = uses
                item["withdrawal_state"] = "EFFECTIVE_SIGNED_WITHDRAWAL_CLAIM"

    tick_sha256 = witness.get("tick_sha256")
    print_link = {
        "family": witness.get("family"),
        "sku": witness.get("sku"),
        "day": witness.get("day"),
        "tick_sha256": tick_sha256,
        "historical_print_bytes_rewritten": False,
    }
    for item in result_claims:
        item["sealed_print_link"] = print_link

    return {
        "format": "computecredit-oracle-permission-history-replay/1",
        "evaluation_date": evaluated_on.isoformat(),
        "permission_trust_bundle_sha256": trust_bundle_sha256,
        "permission_claim_count": sum(item["permission_sha256"] is not None for item in result_claims),
        "permission_document_digests": sorted(referenced),
        "permission_claims": result_claims,
        "withdrawal_claim_count": len(supplied_revocations),
        "withdrawal_claims": supplied_revocations,
        "withdrawal_coverage": (
            "SUPPLIED_CLAIMS_REPLAYED; COMPLETENESS_NOT_ESTABLISHED"
            if supplied_revocations else "NO_CLAIMS_SUPPLIED; ABSENCE_NOT_ESTABLISHED"
        ),
        "historical_witness_bytes_rewritten": False,
        "institutional_acceptance": False,
        "scope": "SIGNATURES_ESTABLISH_KEY_CONTROL_ONLY; SOURCE_COMPLETENESS_AUTHORITY_LEGAL_EFFECT_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }
