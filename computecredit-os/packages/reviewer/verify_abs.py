"""Offline verifier for sealed computecredit-abs-trustee/1 investor packages.

Without an independent trust bundle, the CLI reports structural integrity but
does not claim signer trust. Supply one with --trusted-public-keys to verify it.
"""

import hashlib
import argparse
import json
from pathlib import Path

from apps.api.abs_trustee import CASH_SOURCE_RECEIPT_STATUSES, verify_remittance_chain
from apps.api.draws import canonical
from apps.api.securitization import verify_abs_pool
from packages.servicing.convert_feed import file_sha256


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


def verify_abs_package(
    pkg: dict,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
    require_quorum: bool = False,
    required_roles: set[str] | None = None,
    cash_receipt_artifacts: dict[str, object] | None = None,
) -> dict:
    if (
        require_quorum or pkg.get("quorum_status") == "ATTESTED_FINAL"
    ) and trusted_pubkeys is None and trust_bundle is None:
        raise ValueError("Trusted public keys are required to verify signer quorum")
    record = pkg["record"]
    if pkg["sha256"] != hashlib.sha256(canonical(record)).hexdigest():
        raise ValueError("ABS investor package digest differs")
    if record.get("format") != "computecredit-abs-trustee/1":
        raise ValueError("Unknown ABS investor package format")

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
    )
    if receipt_artifact_checks:
        result["cash_receipt_artifact_checks"] = receipt_artifact_checks
    return result


if __name__ == "__main__":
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
        help="Optionally compare private cash receipt bytes with receipt digests in the package",
    )
    args = parser.parse_args()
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
        legacy_key_export = json.loads(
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
    result = verify_abs_package(
        json.loads(args.package.read_text(encoding="utf-8")),
        trusted_pubkeys=trusted_pubkeys,
        trust_bundle=trust_bundle,
        require_quorum=args.require_quorum,
        cash_receipt_artifacts=cash_receipt_artifacts,
    )
    if trust_bundle_digest:
        result["trust_bundle_sha256"] = trust_bundle_digest
    print(json.dumps(result, indent=2))
