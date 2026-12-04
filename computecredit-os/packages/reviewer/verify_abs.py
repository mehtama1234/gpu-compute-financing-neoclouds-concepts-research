"""Offline verifier for sealed computecredit-abs-trustee/1 investor packages.

Without an independent trust bundle, the CLI reports structural integrity but
does not claim signer trust. Supply one with --trusted-public-keys to verify it.
"""

import hashlib
import argparse
import json
from pathlib import Path

from apps.api.abs_trustee import verify_remittance_chain
from apps.api.draws import canonical
from apps.api.securitization import verify_abs_pool


def verify_abs_package(
    pkg: dict,
    trusted_pubkeys: set[str] | None = None,
    require_quorum: bool = False,
    required_roles: set[str] | None = None,
) -> dict:
    if (
        require_quorum or pkg.get("quorum_status") == "ATTESTED_FINAL"
    ) and trusted_pubkeys is None:
        raise ValueError("Trusted public keys are required to verify signer quorum")
    record = pkg["record"]
    if pkg["sha256"] != hashlib.sha256(canonical(record)).hexdigest():
        raise ValueError("ABS investor package digest differs")
    if record.get("format") != "computecredit-abs-trustee/1":
        raise ValueError("Unknown ABS investor package format")

    pool_check = verify_abs_pool(record["pool"])
    seen_receipt_keys = set()
    receipt_status_counts = {}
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
                if src.get("receipt_status") not in {
                    "INDEPENDENTLY_VERIFIED",
                    "PAID_VERIFIED",
                    "REVIEWER_ATTESTATION_RECORDED",
                }:
                    raise ValueError(f"Cash receipt status is not admissible: {key}")
                seen_receipt_keys.add(key)
                status = src["receipt_status"]
                receipt_status_counts[status] = receipt_status_counts.get(status, 0) + 1
                source_sum += src["amount_cents"]
            if source_sum != remit["collected_cash_cents"]:
                raise ValueError(
                    f"Remittance period {remit['period_index']} collected cash differs from underlying facility receipts"
                )

    chain_check = verify_remittance_chain(record["pool"], record["remittances"])
    attestation_info = None
    verified_attestations = []
    quorum_info = None
    raw_attestations = pkg.get("attestations")
    if pkg.get("attestation") is not None or raw_attestations is not None:
        from apps.api.security.attestation import verify_attestation

        if pkg.get("attestation") is not None:
            attestation_info = verify_attestation(
                pkg["sha256"], pkg["attestation"], trusted_pubkeys=trusted_pubkeys
            )
        if raw_attestations is not None:
            verified_attestations = [
                verify_attestation(
                    pkg["sha256"], att, trusted_pubkeys=trusted_pubkeys
                )
                for att in raw_attestations
            ]
        elif attestation_info is not None:
            verified_attestations = [attestation_info]
    elif trusted_pubkeys is not None:
        raise ValueError("Missing Ed25519 attestation")

    integrity_verified = True
    signature_verified = bool(verified_attestations)
    trust_established = signature_verified and trusted_pubkeys is not None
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
        )

    return dict(
        verified=verification_complete,
        integrity_verified=integrity_verified,
        signature_verified=signature_verified,
        signer_trust_established=trust_established,
        format=record["format"],
        pool=pool_check["reference"],
        periods_verified=chain_check["periods_verified"],
        receipts_reconciled=len(seen_receipt_keys),
        receipt_status_counts=receipt_status_counts,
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify an ABS investor package")
    parser.add_argument("package", type=Path)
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
    args = parser.parse_args()
    trusted_pubkeys = None
    if args.trusted_public_keys:
        trust_bundle = json.loads(
            args.trusted_public_keys.read_text(encoding="utf-8")
        )
        keys = (
            trust_bundle.get("keys", [])
            if isinstance(trust_bundle, dict)
            else trust_bundle
        )
        if not isinstance(keys, list) or not keys:
            raise ValueError("Trusted public key bundle must contain a nonempty keys list")
        trusted_pubkeys = {
            item if isinstance(item, str) else item["public_key_hex"] for item in keys
        }
    print(
        json.dumps(
            verify_abs_package(
                json.loads(args.package.read_text(encoding="utf-8")),
                trusted_pubkeys=trusted_pubkeys,
                require_quorum=args.require_quorum,
            ),
            indent=2,
        )
    )
