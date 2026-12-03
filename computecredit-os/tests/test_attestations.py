"""Cryptographic non-repudiation tests for Ed25519 attestations on sealed facility & ABS packages."""

from copy import deepcopy
from hashlib import sha256
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from apps.api.draws import canonical
from packages.reviewer.verify import verify
from packages.reviewer.verify_abs import verify_abs_package
from test_facility import facility, reserved_draw


def test_ed25519_attestation_blocks_recomputed_sha256_forgery_and_rogue_keys(client):
    # 1. Fetch clearinghouse trusted public keys
    keys = client.get("/api/v1/attestations/public-keys").json()["keys"]
    assert len(keys) == 3
    trusted = {k["public_key_hex"] for k in keys}

    # 2. Seal a facility file and verify Ed25519 credit_officer attestation
    base, _, _, _ = reserved_draw(client)
    fid = client.post(base + "/facility-files", json={}).json()["id"]
    packet = client.get(base + "/facility-files/" + fid).json()

    verified = verify(packet, trusted_pubkeys=trusted)
    assert verified["attestation"]["verified"] is True
    assert verified["attestation"]["signer_role"] == "credit_officer"

    # 3. Forgery test: attacker mutates a metadata field AND recomputes sha256 -> Ed25519 MUST reject!
    forged = deepcopy(packet)
    forged["record"]["sealed_by"] = "attacker"
    forged["sha256"] = sha256(canonical(forged["record"])).hexdigest()
    with pytest.raises(ValueError, match="Attestation digest mismatch"):
        verify(forged, trusted_pubkeys=trusted)

    # 4. Rogue-key substitution test: attacker re-signs forged digest with their own Ed25519 key -> MUST reject!
    rogue = Ed25519PrivateKey.generate()
    rogue_pub = rogue.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    rogue_sig = rogue.sign(f"credit_officer:{forged['sha256']}".encode()).hex()
    forged["attestation"] = dict(
        algorithm="Ed25519",
        key_id=sha256(rogue_pub).hexdigest()[:16],
        public_key_hex=rogue_pub.hex(),
        signer_role="credit_officer",
        signed_digest=forged["sha256"],
        signature_hex=rogue_sig,
    )
    with pytest.raises(ValueError, match="trusted key set"):
        verify(forged, trusted_pubkeys=trusted)

    # 5. ABS Investor Package Ed25519 trustee attestation test
    b1 = facility(client)
    b2 = facility(client)
    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-Signed-2026",
            deal_ids=[b1.split("/")[-1], b2.split("/")[-1]],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    ).json()
    pkg = client.get(
        f"/api/v1/portfolio/abs-pools/{pool['id']}/remittances/investor-package"
    ).json()
    abs_verified = verify_abs_package(pkg, trusted_pubkeys=trusted)
    assert abs_verified["attestation"]["verified"] is True
    assert abs_verified["attestation"]["signer_role"] == "trustee"

    # Forged ABS package with recomputed sha256 MUST fail Ed25519 check
    forged_pkg = deepcopy(pkg)
    forged_pkg["record"]["sealed_by"] = "attacker"
    forged_pkg["sha256"] = sha256(canonical(forged_pkg["record"])).hexdigest()
    with pytest.raises(ValueError, match="Attestation digest mismatch"):
        verify_abs_package(forged_pkg, trusted_pubkeys=trusted)


def test_production_signing_requires_configured_role_keys(monkeypatch):
    from apps.api.security.attestation import (
        _signing_key,
        validate_signing_key_config,
    )

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    for role in ("credit_officer", "collateral_agent", "trustee"):
        monkeypatch.delenv(f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX", raising=False)
    monkeypatch.delenv("ATTESTATION_PRIVATE_KEY_HEX", raising=False)
    _signing_key.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="required in production"):
            validate_signing_key_config()
        for role in ("credit_officer", "collateral_agent", "trustee"):
            with pytest.raises(RuntimeError, match="required in production"):
                _signing_key(role)
    finally:
        _signing_key.cache_clear()


def test_production_signing_roles_require_distinct_keys(monkeypatch):
    from apps.api.security.attestation import (
        _signing_key,
        validate_signing_key_config,
    )

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    same_key = bytes(range(32)).hex()
    for role in ("credit_officer", "collateral_agent", "trustee"):
        monkeypatch.setenv(f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX", same_key)
    monkeypatch.delenv("ATTESTATION_PRIVATE_KEY_HEX", raising=False)
    _signing_key.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="distinct signing keys"):
            validate_signing_key_config()
        for index, role in enumerate(("credit_officer", "collateral_agent", "trustee")):
            monkeypatch.setenv(
                f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX",
                bytes(range(index, index + 32)).hex(),
            )
        _signing_key.cache_clear()
        validate_signing_key_config()
    finally:
        _signing_key.cache_clear()


def test_nonproduction_signing_can_generate_demo_role_keys(monkeypatch):
    from apps.api.security.attestation import _signing_key

    monkeypatch.setenv("COMPUTECREDIT_MODE", "demo")
    for role in ("credit_officer", "collateral_agent", "trustee"):
        monkeypatch.delenv(f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX", raising=False)
    monkeypatch.delenv("ATTESTATION_PRIVATE_KEY_HEX", raising=False)
    _signing_key.cache_clear()
    try:
        assert _signing_key("credit_officer") is not None
        assert _signing_key("collateral_agent") is not None
        assert _signing_key("trustee") is not None
    finally:
        _signing_key.cache_clear()
