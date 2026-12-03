"""Offline cryptographic verifier for sealed computecredit-oracle-index/1 settlement bundles."""

from hashlib import sha256

from apps.api.draws import canonical
from apps.api.security.attestation import verify_attestation


def verify_oracle_bundle(
    bundle: dict,
    trusted_pubkeys: set[str] | None = None,
) -> dict:
    record = bundle.get("record")
    if not isinstance(record, dict):
        raise ValueError("Missing oracle bundle record")
    if record.get("format") != "computecredit-oracle-index/1":
        raise ValueError("Unsupported oracle bundle format")

    expected = sha256(canonical(record)).hexdigest()
    if bundle.get("sha256") != expected:
        raise ValueError("Oracle bundle digest mismatch")

    ticks = record.get("ticks", [])
    if not isinstance(ticks, list):
        raise ValueError("Invalid oracle ticks list")
    for idx, tick in enumerate(ticks):
        if not tick.get("locked"):
            raise ValueError(f"Oracle tick {idx} is not first-print locked")
        max_share = float(tick.get("max_share_pct", 100.0))
        if max_share > 10.0001:
            raise ValueError(
                f"Oracle tick {idx} violates 10% single-contributor cap ({max_share}%)"
            )
        if int(tick.get("participants", 0)) < 10:
            raise ValueError(
                f"Oracle tick {idx} violates 10-participant minimum liquidity rule"
            )

    attestation = bundle.get("attestation")
    if not isinstance(attestation, dict):
        raise ValueError("Missing Ed25519 attestation on oracle bundle")
    att_result = verify_attestation(
        expected, attestation, trusted_pubkeys=trusted_pubkeys
    )
    return {
        "family": record["family"],
        "sku": record["sku"],
        "tick_count": len(ticks),
        "sha256": expected,
        "attestation": att_result,
    }
