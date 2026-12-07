"""Cross-check runtime-copy inventory against its retention/disposition review."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

from pydantic import ValidationError

from packages.reviewer.retention_disposition import REQUIRED_DATA_DOMAINS, ReviewManifest as RetentionManifest
from packages.reviewer.runtime_deployment_review import ReviewManifest as RuntimeManifest
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-runtime-retention-review-bundle/1"


def _load_model(raw: str, model):
    return model.model_validate_json(json.dumps(strict_json_loads(raw), allow_nan=False))


def evaluate(runtime_raw: str, retention_raw: str) -> dict:
    runtime = _load_model(runtime_raw, RuntimeManifest)
    retention = _load_model(retention_raw, RetentionManifest)
    if (runtime.institution_ref, runtime.deployment_ref, runtime.reviewed_on) != (
        retention.institution_ref, retention.deployment_ref, retention.reviewed_on
    ):
        raise ValueError("runtime and retention reviews must identify the same institution, deployment, and review date")
    if (runtime.evidence_kind, runtime.review_decision) != (retention.evidence_kind, retention.review_decision):
        raise ValueError("runtime and retention review evidence kinds and decisions must agree")

    runtime_domains: dict[str, list[tuple[str, str, str, date | None, str | None]]] = {domain: [] for domain in REQUIRED_DATA_DOMAINS}
    for surface in runtime.surfaces:
        dispositions = {item.domain_id: item for item in surface.domains}
        copies_by_domain: dict[str, list] = {domain: [] for domain in dispositions}
        for copy in surface.copies:
            for domain in copy.domain_ids:
                copies_by_domain[domain].append(copy)
        for domain, disposition in dispositions.items():
            if disposition.inventory_status == "present":
                for copy in copies_by_domain[domain]:
                    runtime_domains.setdefault(domain, []).append((copy.inventory_ref, copy.legal_hold_status, copy.legal_hold_ref or "", copy.next_review_on, None))
            else:
                runtime_domains.setdefault(domain, []).append((disposition.inventory_status, "", disposition.scope_evidence_ref or "", None, None))
    for surface in runtime.deployment_specific_surfaces:
        dispositions = {item.domain_id: item for item in surface.domains}
        copies_by_domain: dict[str, list] = {domain: [] for domain in dispositions}
        for copy in surface.copies:
            for domain in copy.domain_ids:
                copies_by_domain[domain].append(copy)
        for domain, disposition in dispositions.items():
            if disposition.inventory_status == "present":
                for copy in copies_by_domain[domain]:
                    runtime_domains.setdefault(domain, []).append((copy.inventory_ref, copy.legal_hold_status, copy.legal_hold_ref or "", copy.next_review_on, surface.surface_ref))
            else:
                runtime_domains.setdefault(domain, []).append((disposition.inventory_status, "", disposition.scope_evidence_ref or "", None, surface.surface_ref))

    retention_by_domain = {item.domain_id: item for item in retention.classes}
    if set(runtime_domains) != set(retention_by_domain):
        raise ValueError("runtime and retention manifests must cover the same lifecycle domains")
    checked_domain_count = 0
    checked_copy_count = 0
    for domain in sorted(set(runtime_domains) - set(REQUIRED_DATA_DOMAINS)):
        # Deployment-specific domains must be backed by at least one explicitly
        # inventoried deployment surface; they have no repository-known source map.
        if not any(item[4] is not None for item in runtime_domains[domain]):
            raise ValueError("deployment-specific domain has no external surface reference: " + domain)

    for domain, declared in retention_by_domain.items():
        observations = runtime_domains[domain]
        present = [item for item in observations if item[1] in {"none", "active", "pending"}]
        external_refs = {item[4] for item in observations if item[4] is not None}
        if set(declared.additional_surface_refs) != external_refs:
            raise ValueError("retention external surface references differ for " + domain)
        present_refs = {item[0] for item in present}
        if present_refs:
            if len(present_refs) != len(present):
                raise ValueError("runtime copy references must be unique within a lifecycle domain")
            if declared.inventory_status != "present":
                raise ValueError("retention inventory status disagrees with runtime copy inventory for " + domain)
            disposition_refs = {copy.inventory_ref for copy in declared.copies}
            if disposition_refs != present_refs:
                raise ValueError("runtime and retention copy references differ for " + domain)
            by_ref = {copy.inventory_ref: copy for copy in declared.copies}
            for ref, hold_status, hold_ref, next_review_on, _external_ref in present:
                copy_record = by_ref[ref]
                decision = copy_record.decision
                if hold_status in {"active", "pending"} and decision != "legal_hold":
                    raise ValueError("runtime hold status lacks a matching retention hold for " + domain)
                if hold_status in {"active", "pending"} and copy_record.decision_ref != hold_ref:
                    raise ValueError("runtime and retention hold references differ for " + domain)
                if hold_status == "none" and decision == "legal_hold":
                    raise ValueError("retention hold is absent from runtime inventory for " + domain)
                if decision in {"retain", "legal_hold"} and copy_record.expiry_or_review_on != next_review_on:
                    raise ValueError("runtime and retention copy review dates differ for " + domain)
            checked_copy_count += len(present_refs)
        else:
            statuses = {item[0] for item in observations}
            if len(statuses) != 1:
                raise ValueError("runtime surfaces disagree on absent/out-of-scope status for " + domain)
            expected_status = next(iter(statuses))
            if declared.inventory_status != expected_status or declared.copies:
                raise ValueError("retention absence status disagrees with runtime inventory for " + domain)
            supporting_refs = {item[2] for item in observations}
            if declared.scope_basis_ref not in supporting_refs:
                raise ValueError("retention scope evidence is not linked to runtime scope evidence for " + domain)
        checked_domain_count += 1

    bundle_status = (
        "BUNDLE_RECONCILED_OPEN" if runtime.review_decision == "open" else
        "DECLARED_ACCEPTANCE_REQUIRES_EXTERNAL_VALIDATION" if runtime.review_decision == "accepted" else
        "DECLARED_REJECTION_REQUIRES_EXTERNAL_VALIDATION"
    )
    return {
        "format": FORMAT,
        "status": bundle_status,
        "evidence_kind": "synthetic" if "synthetic" in {runtime.evidence_kind, retention.evidence_kind} else "institutional",
        "institution_ref": runtime.institution_ref,
        "deployment_ref": runtime.deployment_ref,
        "reviewed_on": runtime.reviewed_on.isoformat(),
        "review_decision": runtime.review_decision,
        "domain_count_reconciled": checked_domain_count,
        "copy_reference_count_reconciled": checked_copy_count,
        "deployment_specific_surface_count": len(runtime.deployment_specific_surfaces),
        "deployment_specific_domain_count": len(set(runtime_domains) - set(REQUIRED_DATA_DOMAINS)),
        "scope": "DECLARED_MANIFESTS_CROSS_CHECKED; SOURCE_AUTHORITY_INVENTORY_COMPLETENESS_AND_ACCEPTANCE_NOT_AUTHENTICATED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime_manifest", type=Path)
    parser.add_argument("retention_manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        report = evaluate(
            args.runtime_manifest.read_text(encoding="utf-8"),
            args.retention_manifest.read_text(encoding="utf-8"),
        )
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"] != "DECLARED_REJECTION_REQUIRES_EXTERNAL_VALIDATION" else 1
    except (OSError, UnicodeDecodeError, ValueError, ValidationError):
        print(json.dumps({
            "format": FORMAT,
            "status": "INVALID_OR_UNRECONCILED",
            "error": "review manifests could not be reconciled; inspect them in the authorized local environment",
            "scope": "NO_DEPLOYMENT_EVIDENCE_AUTHENTICATED",
        }, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
