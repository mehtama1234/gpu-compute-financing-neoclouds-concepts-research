"""Verify a signed index bundle against its private recovery witness offline."""

import argparse
import json
import sys
from pathlib import Path

from packages.reviewer.verify_oracle import (
    cross_reconcile_recovery_witness_facilities,
    verify_recovery_witness,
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
    parser.add_argument(
        "--facility-package",
        action="append",
        default=[],
        type=Path,
        help="Optionally bind selected recovery sales to exact facility dispositions and serial/SKU records; package signature trust must be checked separately.",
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
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
        witness = json.loads(args.witness.read_text(encoding="utf-8"))
        trusted = None
        if args.trusted_keys:
            key_data = json.loads(args.trusted_keys.read_text(encoding="utf-8"))
            trusted = {item["public_key_hex"] for item in key_data["keys"]}
        trust_bundle = None
        trust_bundle_digest = None
        if args.trust_bundle:
            from packages.reviewer.signing_trust import load_pinned_bundle

            trust_bundle, trust_bundle_digest = load_pinned_bundle(
                args.trust_bundle, args.trust_bundle_sha256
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
        result = verify_recovery_witness(
            bundle,
            witness,
            trusted_pubkeys=trusted,
            trust_bundle=trust_bundle,
            permission_artifacts=permission_artifacts,
            sale_artifacts=sale_artifacts,
            require_source_artifacts=not args.allow_missing_source_artifacts,
        )
        if args.facility_package:
            facility_packages = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in args.facility_package
            ]
            result["facility_recovery_links"] = (
                cross_reconcile_recovery_witness_facilities(
                    witness, facility_packages
                )
            )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    if trust_bundle_digest:
        result["trust_bundle_sha256"] = trust_bundle_digest
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
