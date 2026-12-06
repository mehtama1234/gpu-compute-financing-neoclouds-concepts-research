"""Verify a signed index bundle against its private recovery witness offline."""

import argparse
import json
import sys
from packages.reviewer.strict_json import loads as strict_json_loads
from pathlib import Path

from packages.reviewer.verify_oracle import (
    cross_reconcile_recovery_witness_facilities,
    verify_recovery_witness,
)
from packages.reviewer.verify import (
    SOURCE_SHA256,
    check_recovery_receipt_artifacts,
    referenced_servicing_receipt_artifact_digests,
    verify as verify_facility_package,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="JSON from the signed-index endpoint")
    parser.add_argument("witness", type=Path, help="Custodian-only recovery witness JSON")
    parser.add_argument(
        "--trusted-keys",
        type=Path,
        help="Legacy JSON key allowlist from /api/v1/attestations/public-keys",
    )
    parser.add_argument("--trust-bundle", type=Path)
    parser.add_argument("--trust-bundle-sha256")
    parser.add_argument("--permission-trust-bundle", type=Path)
    parser.add_argument("--permission-trust-bundle-sha256")
    parser.add_argument(
        "--facility-package",
        action="append",
        default=[],
        type=Path,
        help="Optionally verify and bind selected recovery sales to signed facility dispositions and serial/SKU records; requires the pinned role trust bundle.",
    )
    parser.add_argument(
        "--servicing-source",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Original servicing source snapshot for facility package verification; repeat as needed.",
    )
    parser.add_argument(
        "--receipt-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Servicing receipt bytes for facility package verification; repeat as needed.",
    )
    parser.add_argument(
        "--recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Recovery proceeds receipt bytes for facility package verification; repeat as needed.",
    )
    parser.add_argument(
        "--allow-missing-facility-receipt-records",
        action="store_true",
        help="Inspection only: permit required servicing or recovery receipt bytes to be absent; facility report remains incomplete.",
    )
    parser.add_argument(
        "--permission-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Optionally check external permission-record bytes against a witness digest; this does not validate legal authority or scope.",
    )
    parser.add_argument(
        "--sale-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Optionally check private sale-record bytes against a witness digest; this does not verify source authority or sale terms.",
    )
    parser.add_argument(
        "--allow-missing-source-artifacts",
        action="store_true",
        help="Inspection only: report a reconstruction even when permission or sale bytes are missing. This does not make the result evidence-ready.",
    )
    args = parser.parse_args(argv)
    try:
        if bool(args.trust_bundle) != bool(args.trust_bundle_sha256):
            parser.error("--trust-bundle and --trust-bundle-sha256 must be supplied together")
        if not args.trusted_keys and not args.trust_bundle:
            parser.error("Supply a pinned --trust-bundle or legacy --trusted-keys file")
        if args.facility_package and not args.trust_bundle:
            parser.error("--facility-package requires a pinned --trust-bundle and --trust-bundle-sha256")
        if bool(args.permission_trust_bundle) != bool(args.permission_trust_bundle_sha256):
            parser.error(
                "--permission-trust-bundle and --permission-trust-bundle-sha256 must be supplied together"
            )
        bundle = strict_json_loads(args.bundle.read_text(encoding="utf-8"))
        witness = strict_json_loads(args.witness.read_text(encoding="utf-8"))
        trusted = None
        if args.trusted_keys:
            key_data = strict_json_loads(args.trusted_keys.read_text(encoding="utf-8"))
            trusted = {item["public_key_hex"] for item in key_data["keys"]}
        trust_bundle = None
        trust_bundle_digest = None
        if args.trust_bundle:
            from packages.reviewer.signing_trust import load_pinned_bundle

            trust_bundle, trust_bundle_digest = load_pinned_bundle(
                args.trust_bundle, args.trust_bundle_sha256
            )
        permission_trust_bundle = None
        permission_trust_bundle_digest = None
        if args.permission_trust_bundle:
            from packages.oracle.permission import load_pinned_trust_bundle

            permission_trust_bundle, permission_trust_bundle_digest = (
                load_pinned_trust_bundle(
                    args.permission_trust_bundle,
                    args.permission_trust_bundle_sha256,
                )
            )
        permission_artifacts = {}
        for value in args.permission_record:
            digest, separator, path = value.partition("=")
            if not separator or not path:
                parser.error("--permission-record must use SHA256=PATH")
            if digest in permission_artifacts:
                parser.error("Each permission-record digest may be supplied only once")
            permission_artifacts[digest] = Path(path)
        sale_artifacts = {}
        for value in args.sale_record:
            digest, separator, path = value.partition("=")
            if not separator or not path:
                parser.error("--sale-record must use SHA256=PATH")
            if digest in sale_artifacts:
                parser.error("Each sale-record digest may be supplied only once")
            sale_artifacts[digest] = Path(path)
        facility_snapshots = {}
        for value in args.servicing_source:
            digest, separator, path = value.partition("=")
            if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
                parser.error("--servicing-source must use SHA256=PATH")
            if digest in facility_snapshots:
                parser.error("Each servicing source digest may be supplied only once")
            facility_snapshots[digest] = Path(path)
        facility_receipts = {}
        for value in args.receipt_record:
            digest, separator, path = value.partition("=")
            if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
                parser.error("--receipt-record must use SHA256=PATH")
            if digest in facility_receipts:
                parser.error("Each receipt digest may be supplied only once")
            facility_receipts[digest] = Path(path)
        recovery_receipts = {}
        for value in args.recovery_receipt:
            digest, separator, path = value.partition("=")
            if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
                parser.error("--recovery-receipt must use SHA256=PATH")
            if digest in recovery_receipts:
                parser.error("Each recovery receipt digest may be supplied only once")
            recovery_receipts[digest] = Path(path)
        result = verify_recovery_witness(
            bundle,
            witness,
            trusted_pubkeys=trusted,
            trust_bundle=trust_bundle,
            permission_artifacts=permission_artifacts,
            sale_artifacts=sale_artifacts,
            require_source_artifacts=not args.allow_missing_source_artifacts,
            permission_trust_bundle=permission_trust_bundle,
            permission_trust_bundle_sha256=permission_trust_bundle_digest,
        )
        if permission_trust_bundle_digest:
            result["permission_trust_bundle_sha256"] = (
                permission_trust_bundle_digest
            )
        if args.facility_package:
            facility_packages = [
                strict_json_loads(path.read_text(encoding="utf-8"))
                for path in args.facility_package
            ]
            facility_verifications = []
            all_source_digests = set()
            all_receipt_digests = set()
            all_recovery_receipt_digests = set()
            for package in facility_packages:
                record = package["record"]
                source_digests = {
                    (statement.get("conversion_manifest") or {}).get(
                        "source_snapshot_sha256"
                    )
                    for statement in record.get("statements", [])
                    if statement.get("conversion_manifest")
                }
                source_digests.discard(None)
                receipt_digests = referenced_servicing_receipt_artifact_digests(
                    record.get("statements", []), record.get("servicing", [])
                )
                recovery_receipt_digests = {
                    item["evidence_sha256"]
                    for item in check_recovery_receipt_artifacts(
                        record.get("recovery", [])
                    )
                }
                all_source_digests.update(source_digests)
                all_receipt_digests.update(receipt_digests)
                all_recovery_receipt_digests.update(recovery_receipt_digests)
                facility_verifications.append(
                    verify_facility_package(
                        package,
                        trust_bundle=trust_bundle,
                        servicing_source_snapshots={
                            digest: path
                            for digest, path in facility_snapshots.items()
                            if digest in source_digests
                        },
                        servicing_receipt_artifacts={
                            digest: path
                            for digest, path in facility_receipts.items()
                            if digest in receipt_digests
                        },
                        recovery_receipt_artifacts={
                            digest: path
                            for digest, path in recovery_receipts.items()
                            if digest in recovery_receipt_digests
                        },
                        require_servicing_receipt_artifacts=(
                            not args.allow_missing_facility_receipt_records
                        ),
                        require_recovery_receipt_artifacts=(
                            not args.allow_missing_facility_receipt_records
                        ),
                    )
                )
            if set(facility_snapshots) - all_source_digests:
                raise ValueError(
                    "A supplied servicing source snapshot is not referenced by any facility package"
                )
            if set(facility_receipts) - all_receipt_digests:
                raise ValueError(
                    "A supplied servicing receipt artifact is not referenced by any facility package"
                )
            if set(recovery_receipts) - all_recovery_receipt_digests:
                raise ValueError(
                    "A supplied recovery receipt artifact is not referenced by any facility package"
                )
            result["facility_recovery_links"] = (
                cross_reconcile_recovery_witness_facilities(
                    witness, facility_packages
                )
            )
            result["facility_package_verifications"] = [
                {
                    "facility": report["facility"],
                    "record_integrity_status": report["record_integrity_status"],
                    "attestation": report["attestation"],
                    "attestations": report["attestations"],
                    "signer_authority_status": report["signer_authority_status"],
                    "source_authenticity_status": report["source_authenticity_status"],
                    "servicing_source_snapshot_checks": report[
                        "statement_source_snapshot_checks"
                    ],
                    "servicing_receipt_artifact_bytes_status": report[
                        "servicing_receipt_artifact_bytes_status"
                    ],
                    "recovery_receipt_artifact_bytes_status": report[
                        "recovery_receipt_artifact_bytes_status"
                    ],
                    "scope": (
                        "FACILITY_DIGEST_REPLAY_AND_PINNED_SIGNER_ROLE_TRUST_CHECKED; "
                        "SIGNER_AUTHORITY_SOURCE_AUTHENTICITY_SETTLEMENT_AND_HUMAN_IDENTITY_NOT_ESTABLISHED"
                    ),
                }
                for report in facility_verifications
            ]
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    if trust_bundle_digest:
        result["trust_bundle_sha256"] = trust_bundle_digest
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
