"""End-to-end offline trust bundle creation, rotation and revocation checks."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from datetime import date, timedelta
import zipfile
import pytest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from apps.api.security.attestation import ROLES
from packages.reviewer.signing_trust import (
    FORMAT,
    create_bundle,
    load_pinned_bundle,
    revoke_key,
    rotate_bundle,
    trust_for_attestation,
    validate_bundle,
)
from packages.reviewer.verify import verify
from packages.reviewer.verify_abs import verify_abs_package
from packages.reviewer.verify_oracle import verify_oracle_bundle
from packages.reviewer.lifecycle_dossier import verify_dossier
from test_facility import reserved_draw


ROOT = Path(__file__).resolve().parents[1]


def _export(seed):
    keys = []
    private = {}
    for index, role in enumerate(ROLES):
        key = Ed25519PrivateKey.from_private_bytes(bytes([seed + index]) * 32)
        pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        key_id = hashlib.sha256(pub).hexdigest()[:16]
        private[role] = key
        keys.append(
            {
                "role": role,
                "algorithm": "Ed25519",
                "key_id": key_id,
                "public_key_hex": pub.hex(),
            }
        )
    return {"keys": keys}, private


def _attest(key, role, digest):
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return {
        "algorithm": "Ed25519",
        "key_id": hashlib.sha256(pub).hexdigest()[:16],
        "public_key_hex": pub.hex(),
        "signer_role": role,
        "signed_digest": digest,
        "signature_hex": key.sign(f"{role}:{digest}".encode()).hex(),
    }


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "packages.reviewer.signing_trust", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _write(path, value):
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def _offline_verify(artifact_path, trust_path, trust_digest):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.verify",
            str(artifact_path),
            "--trust-bundle",
            str(trust_path),
            "--trust-bundle-sha256",
            trust_digest,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_carries_signed_artifact_across_rotation_and_revocation(tmp_path, client):
    old_export, old_private = _export(1)
    new_export, new_private = _export(11)
    old_export_path = tmp_path / "old-public-keys.json"
    new_export_path = tmp_path / "new-public-keys.json"
    initial_path = tmp_path / "initial-trust.json"
    rotated_path = tmp_path / "rotated-trust.json"
    revoked_path = tmp_path / "revoked-trust.json"
    _write(old_export_path, old_export)
    _write(new_export_path, new_export)

    created = _cli("create", old_export_path, "--output", initial_path)
    assert created.returncode == 0, created.stderr
    initial_digest = hashlib.sha256(initial_path.read_bytes()).hexdigest()

    base, _, _, _ = reserved_draw(client)
    facility_id = client.post(base + "/facility-files", json={}).json()["id"]
    artifact = client.get(base + "/facility-files/" + facility_id).json()
    artifact.pop("attestations", None)
    artifact_path = tmp_path / "facility.json"
    artifact["attestation"] = _attest(
        old_private["credit_officer"], "credit_officer", artifact["sha256"]
    )
    _write(artifact_path, artifact)

    before_rotation = _offline_verify(artifact_path, initial_path, initial_digest)
    assert before_rotation.returncode == 0, before_rotation.stderr
    assert json.loads(before_rotation.stdout)["attestation"]["trust_status"] == "active"

    rotated_process = _cli(
        "rotate", initial_path, new_export_path, "--output", rotated_path
    )
    assert rotated_process.returncode == 0, rotated_process.stderr
    rotated_digest = hashlib.sha256(rotated_path.read_bytes()).hexdigest()
    rotated, _ = load_pinned_bundle(rotated_path, rotated_digest)

    before = _offline_verify(artifact_path, rotated_path, rotated_digest)
    assert before.returncode == 0, before.stderr
    before_report = json.loads(before.stdout)
    assert before_report["attestation"]["trust_status"] == "retired"
    assert before_report["trust_bundle_sha256"] == rotated_digest
    assert verify(artifact, trust_bundle=rotated)["attestation"]["verified"] is True

    artifact["attestation"] = _attest(
        new_private["credit_officer"], "credit_officer", artifact["sha256"]
    )
    _write(artifact_path, artifact)
    after = _offline_verify(artifact_path, rotated_path, rotated_digest)
    assert after.returncode == 0, after.stderr
    assert json.loads(after.stdout)["attestation"]["trust_status"] == "active"

    deals = [
        client.post(
            "/api/v1/deals",
            json={
                "name": f"Trust rotation facility {index}",
                "principal": 1000,
                "annual_revenue": 1000,
                "tenor_months": 12,
                "rate": 0.1,
            },
        ).json()["id"]
        for index in range(2)
    ]
    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json={
            "reference": "Trust-Rotation-ABS",
            "deal_ids": deals,
            "super_senior_pct": 25.0,
            "mezzanine_pct": 55.0,
            "equity_pct": 20.0,
            "rvi_floor_pct": 25.0,
            "stress_loss_pct": 80.0,
        },
    ).json()
    package = client.get(
        f"/api/v1/portfolio/abs-pools/{pool['id']}/remittances/investor-package"
    ).json()
    package.pop("attestations", None)
    package["attestation"] = _attest(
        old_private["trustee"], "trustee", package["sha256"]
    )
    assert verify_abs_package(package, trust_bundle=rotated)["attestation"][
        "trust_status"
    ] == "retired"

    day = date.today() - timedelta(days=5)
    trades = [
        {
            "reference": f"TR-ROT-{index}",
            "participant": f"participant-{index}",
            "day": (day - timedelta(days=index % 2)).isoformat(),
            "price": "4.20",
            "volume": "12",
            "arm_length": True,
            "family": "rental_dscr",
            "sku": "ROTATION-SKU",
        }
        for index in range(10)
    ]
    tick = client.post(
        "/api/v1/oracle/ticks",
        json={
            "family": "rental_dscr",
            "sku": "ROTATION-SKU",
            "day": day.isoformat(),
            "trades": trades,
            "synthetic": True,
        },
    )
    assert tick.status_code == 201, tick.text
    oracle = client.get(
        "/api/v1/oracle/indices/rental_dscr/ROTATION-SKU/signed-bundle"
    ).json()
    oracle["attestation"] = _attest(
        old_private["trustee"], "trustee", oracle["sha256"]
    )
    assert verify_oracle_bundle(oracle, trust_bundle=rotated)["attestation"][
        "trust_status"
    ] == "retired"

    old_key_id = old_export["keys"][0]["key_id"]
    revoke_process = _cli(
        "revoke", rotated_path, old_key_id, "--output", revoked_path
    )
    assert revoke_process.returncode == 0, revoke_process.stderr
    revoked_digest = hashlib.sha256(revoked_path.read_bytes()).hexdigest()
    artifact["attestation"] = _attest(
        old_private["credit_officer"], "credit_officer", artifact["sha256"]
    )
    _write(artifact_path, artifact)
    rejected = _offline_verify(artifact_path, revoked_path, revoked_digest)
    assert rejected.returncode == 1
    assert "revoked signing key" in rejected.stderr
    artifact["attestation"] = _attest(
        new_private["credit_officer"], "credit_officer", artifact["sha256"]
    )
    _write(artifact_path, artifact)
    replacement = _offline_verify(artifact_path, revoked_path, revoked_digest)
    assert replacement.returncode == 0, replacement.stderr
    assert json.loads(replacement.stdout)["attestation"]["trust_status"] == "active"


def test_pinned_trust_bundle_rejects_tampering_unknown_keys_and_role_confusion(tmp_path):
    first_export, first_private = _export(31)
    second_export, _ = _export(41)
    bundle = rotate_bundle(create_bundle(first_export), second_export)
    path = tmp_path / "trust.json"
    _write(path, bundle)
    exact_digest = hashlib.sha256(path.read_bytes()).hexdigest()
    loaded, _ = load_pinned_bundle(path, exact_digest)

    key = first_private["credit_officer"]
    digest = hashlib.sha256(b"synthetic facility artifact").hexdigest()
    attestation = _attest(key, "credit_officer", digest)
    assert trust_for_attestation(attestation, loaded) == "retired"

    unknown = dict(attestation, key_id="0" * 16)
    try:
        trust_for_attestation(unknown, loaded)
    except ValueError as exc:
        assert "not in the signing trust bundle" in str(exc)
    else:
        raise AssertionError("unknown key must be rejected")

    wrong_role = dict(attestation, signer_role="trustee")
    try:
        trust_for_attestation(wrong_role, loaded)
    except ValueError as exc:
        assert "does not match trusted key role" in str(exc)
    else:
        raise AssertionError("role mismatch must be rejected")

    changed = json.loads(path.read_text(encoding="utf-8"))
    next(item for item in changed["keys"] if item["key_id"] == attestation["key_id"])[
        "status"
    ] = "active"
    _write(path, changed)
    try:
        load_pinned_bundle(path, exact_digest)
    except ValueError as exc:
        assert "digest differs" in str(exc)
    else:
        raise AssertionError("modified trust policy must fail its digest pin")


def test_pinned_trust_bundle_rejects_duplicate_json_keys(tmp_path):
    bundle = create_bundle(_export(61)[0])
    encoded = json.dumps(bundle, separators=(",", ":"))
    encoded = encoded.replace(
        '"format":"computecredit-signing-trust-bundle/1"',
        '"format":"computecredit-signing-trust-bundle/1",'
        '"format":"computecredit-signing-trust-bundle/1"',
    )
    path = tmp_path / "duplicate-trust.json"
    path.write_text(encoded, encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        load_pinned_bundle(path, hashlib.sha256(path.read_bytes()).hexdigest())


def test_trust_bundle_rejects_malformed_key_registry():
    export, _ = _export(51)
    bundle = create_bundle(export)
    malformed = json.loads(json.dumps(bundle))
    malformed["keys"][0]["key_id"] = "f" * 16
    try:
        validate_bundle(malformed)
    except ValueError as exc:
        assert "key_id does not match" in str(exc)
    else:
        raise AssertionError("key ID mismatch must be rejected")

    malformed = json.loads(json.dumps(bundle))
    malformed["keys"][0]["status"] = "disabled"
    try:
        validate_bundle(malformed)
    except ValueError as exc:
        assert "status must be active" in str(exc)
    else:
        raise AssertionError("unknown key status must be rejected")


def test_lifecycle_dossier_replays_components_against_rotatable_trust_bundle():
    fixture = ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v2.zip"
    entries = {}
    with zipfile.ZipFile(fixture) as archive:
        for name in archive.namelist():
            if not name.startswith("components/") or not name.endswith(".json"):
                continue
            component = json.loads(archive.read(name))
            attestations = [component.get("attestation"), *component.get("attestations", [])]
            for attestation in attestations:
                if attestation:
                    entries.setdefault(
                        attestation["signer_role"],
                        {
                            "role": attestation["signer_role"],
                            "algorithm": attestation["algorithm"],
                            "key_id": attestation["key_id"],
                            "public_key_hex": attestation["public_key_hex"],
                            "status": "active",
                        },
                    )
    spare_export, _ = _export(61)
    for item in spare_export["keys"]:
        entries.setdefault(
            item["role"], {**item, "status": "active"}
        )
    bundle = {"format": FORMAT, "keys": [entries[role] for role in ROLES]}
    result = verify_dossier(fixture, trust_bundle=bundle)
    assert result["integrity_verified"] is True
    assert result["signer_trust"] == "TRUST_BUNDLE_CHECKED"
    assert all(
        report["verification"].get("attestation", {}).get("trust_status")
        in {"active", "retired"}
        for report in result["verification"]
    )
